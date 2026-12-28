"""Tests for initial history creation and its private storage."""

import json
import stat
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

import arcane.history
from arcane.history import HistoryEntry, create_history
from arcane.history._storage import read_entry, verify_snapshot, write_entry
from arcane.security import sha256


def test_history_public_api():
    assert set(arcane.history.__all__) == {
        "HistoryEntry",
        "create_history",
        "revert_history",
        "update_history",
    }


def test_initial_snapshot_and_json_round_trip(tmp_path):
    folder = tmp_path / "nested"
    folder.mkdir()
    (folder / "empty").mkdir()
    binary = folder / "data.bin"
    binary.write_bytes(b"\x00\xff\x80")
    text = tmp_path / "résumé.txt"
    text.write_text("hello", encoding="utf-8")
    (tmp_path / "empty.txt").touch()
    original_mtime = binary.stat().st_mtime_ns

    entry = create_history(str(tmp_path))

    assert isinstance(entry, HistoryEntry)
    assert UUID(entry.entry_id).hex == entry.entry_id
    assert entry.timestamp.tzinfo is timezone.utc
    assert entry.action == "create"
    assert entry.status == "success"
    assert entry.root_dir == tmp_path.resolve()
    assert entry.folders == [".", "nested", "nested/empty"]
    assert entry.files == ["empty.txt", "nested/data.bin", "résumé.txt"]
    assert entry.changes == {"added": entry.files}
    assert entry.hashes == {name: sha256(tmp_path / name) for name in entry.files}
    assert binary.stat().st_mtime_ns == original_mtime
    assert binary.read_bytes() == b"\x00\xff\x80"

    history = tmp_path / ".arcane_history"
    metadata = history / "entries" / f"{entry.entry_id}.json"
    data = json.loads(metadata.read_text(encoding="utf-8"))
    assert datetime.fromisoformat(data["timestamp"]) == entry.timestamp
    assert data["root_dir"] == str(tmp_path.resolve())
    assert data["hashes"] == entry.hashes
    assert read_entry(history, entry.entry_id) == entry

    snapshot = history / "snapshots" / entry.entry_id
    assert (snapshot / "nested/empty").is_dir()
    assert (snapshot / "empty.txt").read_bytes() == b""
    assert (snapshot / "résumé.txt").read_text(encoding="utf-8") == "hello"
    binary.write_bytes(b"changed")
    assert (snapshot / "nested/data.bin").read_bytes() == b"\x00\xff\x80"
    verify_snapshot(snapshot, read_entry(history, entry.entry_id))


def test_empty_roots_have_distinct_entries(tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()

    entry = create_history(first)
    other = create_history(second)

    assert entry.entry_id != other.entry_id
    assert entry.files == []
    assert entry.folders == ["."]
    assert entry.changes == {"added": []}
    assert entry.hashes == {}
    snapshot = first / ".arcane_history" / "snapshots" / entry.entry_id
    assert list(snapshot.iterdir()) == []


def test_excludes_history_at_every_depth(tmp_path):
    nested = tmp_path / "child" / ".arcane_history"
    nested.mkdir(parents=True)
    (nested / "old.json").write_text("protected", encoding="utf-8")
    (nested.parent / "notes.txt").touch()

    entry = create_history(tmp_path)

    assert entry.files == ["child/notes.txt"]
    assert entry.folders == [".", "child"]
    snapshot = tmp_path / ".arcane_history" / "snapshots" / entry.entry_id
    assert not list(snapshot.rglob(".arcane_history"))
    assert (nested / "old.json").read_text(encoding="utf-8") == "protected"


def test_preserves_a_nested_regular_file_named_arcane_history(tmp_path):
    relative = "child/.arcane_history"
    original = tmp_path / relative
    original.parent.mkdir()
    original.write_bytes(b"ordinary user data")

    entry = create_history(tmp_path)

    assert entry.files == [relative]
    assert entry.hashes == {relative: sha256(original)}
    snapshot = tmp_path / ".arcane_history" / "snapshots" / entry.entry_id
    assert (snapshot / relative).read_bytes() == original.read_bytes()


def test_rejects_an_existing_history_without_overwriting_it(tmp_path):
    original = tmp_path / "notes.txt"
    original.write_bytes(b"before")
    entry = create_history(tmp_path)
    history = tmp_path / ".arcane_history"
    original.write_bytes(b"after")

    with pytest.raises(FileExistsError):
        create_history(tmp_path)
    with pytest.raises(FileExistsError):
        write_entry(history, entry)

    assert read_entry(history, entry.entry_id) == entry
    assert (
        history / "snapshots" / entry.entry_id / "notes.txt"
    ).read_bytes() == b"before"
    assert original.read_bytes() == b"after"


def test_rejects_a_file_at_the_history_location(tmp_path):
    conflict = tmp_path / ".arcane_history"
    conflict.write_bytes(b"keep")

    with pytest.raises(FileExistsError):
        create_history(tmp_path)

    assert conflict.read_bytes() == b"keep"


def test_rejects_invalid_roots(tmp_path):
    with pytest.raises(FileNotFoundError):
        create_history(tmp_path / "missing")
    file = tmp_path / "file"
    file.touch()
    with pytest.raises(NotADirectoryError):
        create_history(file)
    nested = tmp_path / ".arcane_history" / "snapshots"
    nested.mkdir(parents=True)
    with pytest.raises(ValueError, match="inside a history"):
        create_history(nested)
    assert list(nested.iterdir()) == []


@pytest.mark.parametrize("name", ["unsupported", ".arcane_history"])
@pytest.mark.parametrize(
    ("mode", "attributes"),
    [
        (stat.S_IFLNK, 0),
        (stat.S_IFIFO, 0),
        (stat.S_IFDIR, stat.FILE_ATTRIBUTE_REPARSE_POINT),
    ],
)
def test_rejects_unsupported_entries_before_copying(
    tmp_path, monkeypatch, mode, attributes, name
):
    item = tmp_path / "child" / name
    item.parent.mkdir()
    item.touch()
    original_lstat = Path.lstat

    def fake_lstat(path):
        if path == item:
            return SimpleNamespace(st_mode=mode, st_file_attributes=attributes)
        return original_lstat(path)

    monkeypatch.setattr(Path, "lstat", fake_lstat)
    with pytest.raises(ValueError, match="Unsupported filesystem entry"):
        create_history(tmp_path)

    assert item.exists()
    assert not (tmp_path / ".arcane_history").exists()


def test_rejects_a_junction_as_the_root(tmp_path, monkeypatch):
    def fake_lstat(path):
        return SimpleNamespace(
            st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT
        )

    monkeypatch.setattr(Path, "lstat", fake_lstat)
    with pytest.raises(NotADirectoryError):
        create_history(tmp_path)


def test_rolls_back_after_a_copy_error(tmp_path, monkeypatch):
    original = tmp_path / "original.txt"
    original.write_bytes(b"keep")

    def fail_copy(source, destination):
        destination.write_bytes(b"partial")
        raise PermissionError("copy failed")

    monkeypatch.setattr("arcane.history._storage.shutil.copyfile", fail_copy)
    with pytest.raises(PermissionError, match="copy failed"):
        create_history(tmp_path)

    assert original.read_bytes() == b"keep"
    assert not (tmp_path / ".arcane_history").exists()


def test_rolls_back_when_the_copy_is_corrupt(tmp_path, monkeypatch):
    original = tmp_path / "original.txt"
    original.write_bytes(b"keep")

    def corrupt_copy(source, destination):
        destination.write_bytes(b"corrupt")

    monkeypatch.setattr("arcane.history._storage.shutil.copyfile", corrupt_copy)
    with pytest.raises(ValueError, match="integrity check failed"):
        create_history(tmp_path)

    assert original.read_bytes() == b"keep"
    assert not (tmp_path / ".arcane_history").exists()


def _fail_partial_json_write(data, stream, **kwargs):
    stream.write("{")
    raise OSError("metadata write failed")


def test_partial_write_preserves_initialized_history(tmp_path, monkeypatch):
    (tmp_path / "original.txt").write_bytes(b"keep")
    initial = create_history(tmp_path)
    history = tmp_path / ".arcane_history"
    entries = history / "entries"
    metadata = entries / f"{initial.entry_id}.json"
    original_json = metadata.read_bytes()
    candidate = replace(initial, entry_id=uuid4().hex)

    monkeypatch.setattr("arcane.history._storage.json.dump", _fail_partial_json_write)
    with pytest.raises(OSError, match="metadata write failed"):
        write_entry(history, candidate)

    assert list(entries.iterdir()) == [metadata]
    assert metadata.read_bytes() == original_json
    assert read_entry(history, initial.entry_id) == initial
    verify_snapshot(history / "snapshots" / initial.entry_id, initial)


def test_initialization_commits_when_temporary_cleanup_fails(tmp_path, monkeypatch):
    original = tmp_path / "original.txt"
    original.write_bytes(b"keep")
    real_unlink = Path.unlink

    def fail_temporary_cleanup(path, *args, **kwargs):
        if path.suffix == ".tmp":
            raise PermissionError("temporary cleanup failed")
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_temporary_cleanup)

    entry = create_history(tmp_path)

    history = tmp_path / ".arcane_history"
    metadata = history / "entries" / f"{entry.entry_id}.json"
    snapshot = history / "snapshots" / entry.entry_id
    assert read_entry(history, entry.entry_id) == entry
    assert metadata.is_file()
    assert len(list((history / "entries").glob("*.tmp"))) == 1
    assert (snapshot / "original.txt").read_bytes() == b"keep"
    verify_snapshot(snapshot, entry)


def test_rolls_back_on_partial_json_write(tmp_path, monkeypatch):
    original = tmp_path / "original.txt"
    original.write_bytes(b"keep")

    monkeypatch.setattr("arcane.history._storage.json.dump", _fail_partial_json_write)
    with pytest.raises(OSError, match="metadata write failed"):
        create_history(tmp_path)

    assert original.read_bytes() == b"keep"
    assert not (tmp_path / ".arcane_history").exists()


def test_initialization_preserves_prepublication_error_if_cleanup_fails(
    tmp_path, monkeypatch
):
    original = tmp_path / "original.txt"
    original.write_bytes(b"keep")
    real_unlink = Path.unlink

    def fail_temporary_cleanup(path, *args, **kwargs):
        if path.suffix == ".tmp":
            raise PermissionError("temporary cleanup failed")
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr("arcane.history._storage.json.dump", _fail_partial_json_write)
    monkeypatch.setattr(Path, "unlink", fail_temporary_cleanup)

    with pytest.raises(OSError, match="metadata write failed"):
        create_history(tmp_path)

    assert original.read_bytes() == b"keep"
    assert not (tmp_path / ".arcane_history").exists()


@pytest.mark.parametrize("change", ["modified", "missing", "extra", "empty_folder"])
def test_verify_rejects_snapshot_changes(tmp_path, change):
    (tmp_path / "file.txt").write_bytes(b"original")
    entry = create_history(tmp_path)
    history = tmp_path / ".arcane_history"
    snapshot = history / "snapshots" / entry.entry_id
    if change == "modified":
        (snapshot / "file.txt").write_bytes(b"changed")
    elif change == "missing":
        (snapshot / "file.txt").unlink()
    elif change == "extra":
        (snapshot / ".arcane_history").touch()
    else:
        (snapshot / "empty").mkdir()

    with pytest.raises(ValueError, match="integrity check failed"):
        verify_snapshot(snapshot, read_entry(history, entry.entry_id))


def test_rejects_invalid_or_mismatched_metadata_ids(tmp_path):
    entry = create_history(tmp_path)
    history = tmp_path / ".arcane_history"
    with pytest.raises(ValueError):
        read_entry(history, "../outside")
    with pytest.raises(ValueError, match="Invalid history entry ID"):
        read_entry(history, str(UUID(entry.entry_id)))

    path = history / "entries" / f"{entry.entry_id}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["entry_id"] = "different"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="ID mismatch"):
        read_entry(history, entry.entry_id)

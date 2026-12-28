"""Tests for updating an existing directory history."""

import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest

import arcane.history._update_history as update_module
from arcane.history import HistoryEntry, create_history, update_history
from arcane.history._storage import read_entry, verify_snapshot, write_entry
from arcane.security import sha256


def _history(root: Path) -> Path:
    return root / ".arcane_history"


def _entries(root: Path) -> list[HistoryEntry]:
    history = _history(root)
    return [
        read_entry(history, path.stem)
        for path in sorted((history / "entries").glob("*.json"))
    ]


def _snapshot_ids(root: Path) -> set[str]:
    return {path.name for path in (_history(root) / "snapshots").iterdir()}


def test_records_all_file_changes_and_snapshot_folders(tmp_path):
    (tmp_path / "nested").mkdir()
    (tmp_path / "old-empty").mkdir()
    (tmp_path / "move").mkdir()
    (tmp_path / "deleted.txt").write_text("delete", encoding="utf-8")
    (tmp_path / "modified.txt").write_text("before", encoding="utf-8")
    (tmp_path / "move/from.txt").write_text("move me", encoding="utf-8")
    (tmp_path / "unchanged.txt").write_text("same", encoding="utf-8")
    initial = create_history(tmp_path)

    (tmp_path / "deleted.txt").unlink()
    (tmp_path / "modified.txt").write_text("after", encoding="utf-8")
    (tmp_path / "renamed").mkdir()
    (tmp_path / "move/from.txt").rename(tmp_path / "renamed/to.txt")
    (tmp_path / "move").rmdir()
    (tmp_path / "nested/new.txt").write_text("new", encoding="utf-8")
    (tmp_path / "nested/new-empty").mkdir()
    (tmp_path / "old-empty").rmdir()

    updated = update_history(str(tmp_path), action="manual-update")

    assert isinstance(updated, HistoryEntry)
    assert updated.action == "manual-update"
    assert updated.status == "success"
    assert updated.root_dir == tmp_path.resolve()
    assert updated.changes == {
        "added": ["nested/new.txt"],
        "deleted": ["deleted.txt"],
        "modified": ["modified.txt"],
        "moved": [["move/from.txt", "renamed/to.txt"]],
    }
    assert updated.files == [
        "deleted.txt",
        "modified.txt",
        "move/from.txt",
        "nested/new.txt",
        "renamed/to.txt",
    ]
    assert updated.folders == [".", "nested", "nested/new-empty", "renamed"]
    assert updated.hashes == {
        name: sha256(tmp_path / name)
        for name in [
            "modified.txt",
            "nested/new.txt",
            "renamed/to.txt",
            "unchanged.txt",
        ]
    }

    history = _history(tmp_path)
    initial_snapshot = history / "snapshots" / initial.entry_id
    updated_snapshot = history / "snapshots" / updated.entry_id
    assert (initial_snapshot / "deleted.txt").read_text(encoding="utf-8") == "delete"
    assert (initial_snapshot / "move/from.txt").read_text(encoding="utf-8") == (
        "move me"
    )
    assert (updated_snapshot / "nested/new-empty").is_dir()
    assert not (updated_snapshot / "deleted.txt").exists()
    verify_snapshot(updated_snapshot, updated)

    stored = read_entry(history, updated.entry_id)
    assert stored == updated
    assert stored.changes["moved"] == [["move/from.txt", "renamed/to.txt"]]
    metadata = json.loads(
        (history / "entries" / f"{updated.entry_id}.json").read_text(encoding="utf-8")
    )
    assert metadata["changes"]["moved"] == [["move/from.txt", "renamed/to.txt"]]


def test_unchanged_update_creates_a_distinct_verified_snapshot(tmp_path):
    (tmp_path / "empty").mkdir()
    (tmp_path / "file.txt").write_bytes(b"same")
    initial = create_history(tmp_path)

    updated = update_history(tmp_path)

    assert updated.entry_id != initial.entry_id
    assert updated.action == "update"
    assert updated.files == []
    assert updated.changes == {
        "added": [],
        "deleted": [],
        "modified": [],
        "moved": [],
    }
    assert updated.folders == initial.folders
    assert updated.hashes == initial.hashes
    assert _snapshot_ids(tmp_path) == {initial.entry_id, updated.entry_id}
    verify_snapshot(_history(tmp_path) / "snapshots" / updated.entry_id, updated)


def test_successive_updates_compare_with_the_latest_success(tmp_path):
    initial = create_history(tmp_path)
    (tmp_path / "one.txt").write_text("one", encoding="utf-8")
    first = update_history(tmp_path)
    (tmp_path / "one.txt").write_text("changed", encoding="utf-8")
    (tmp_path / "two.txt").write_text("two", encoding="utf-8")

    second = update_history(tmp_path)

    assert first.changes["added"] == ["one.txt"]
    assert second.changes == {
        "added": ["two.txt"],
        "deleted": [],
        "modified": ["one.txt"],
        "moved": [],
    }
    assert _snapshot_ids(tmp_path) == {
        initial.entry_id,
        first.entry_id,
        second.entry_id,
    }


def test_excludes_history_directories_but_preserves_same_named_files(tmp_path):
    ignored = tmp_path / "ignored/.arcane_history"
    ignored.mkdir(parents=True)
    (ignored / "private.txt").write_text("before", encoding="utf-8")
    ordinary = tmp_path / "ordinary/.arcane_history"
    ordinary.parent.mkdir()
    ordinary.write_text("before", encoding="utf-8")
    initial = create_history(tmp_path)

    (ignored / "private.txt").write_text("after", encoding="utf-8")
    (ignored / "new.txt").write_text("ignored", encoding="utf-8")
    ordinary.write_text("after", encoding="utf-8")
    (tmp_path / "visible.txt").write_text("visible", encoding="utf-8")
    updated = update_history(tmp_path)

    assert updated.changes == {
        "added": ["visible.txt"],
        "deleted": [],
        "modified": ["ordinary/.arcane_history"],
        "moved": [],
    }
    assert "ignored/.arcane_history" not in updated.folders
    assert "ignored/.arcane_history/private.txt" not in updated.hashes
    assert updated.hashes["ordinary/.arcane_history"] == sha256(ordinary)
    snapshot = _history(tmp_path) / "snapshots" / updated.entry_id
    assert (snapshot / "ordinary/.arcane_history").is_file()
    assert not (snapshot / "ignored/.arcane_history").exists()
    assert _snapshot_ids(tmp_path) == {initial.entry_id, updated.entry_id}


def test_rejects_missing_or_invalid_histories_without_changing_user_data(tmp_path):
    original = tmp_path / "original.txt"
    original.write_bytes(b"keep")

    with pytest.raises(FileNotFoundError):
        update_history(tmp_path)
    assert original.read_bytes() == b"keep"
    assert not _history(tmp_path).exists()

    conflict = _history(tmp_path)
    conflict.write_bytes(b"ordinary file")
    with pytest.raises(NotADirectoryError):
        update_history(tmp_path)
    assert conflict.read_bytes() == b"ordinary file"
    assert original.read_bytes() == b"keep"


def test_corrupt_metadata_is_reported_as_a_failure(tmp_path):
    initial = create_history(tmp_path)
    history = _history(tmp_path)
    metadata = history / "entries" / f"{initial.entry_id}.json"
    metadata.write_text("{", encoding="utf-8")

    with pytest.raises(json.JSONDecodeError):
        update_history(tmp_path, action="scan")

    valid_metadata = [
        path for path in (history / "entries").glob("*.json") if path != metadata
    ]
    assert len(valid_metadata) == 1
    failure = read_entry(history, valid_metadata[0].stem)
    assert failure.action == "scan"
    assert failure.status == "failure"
    assert failure.files == []
    assert _snapshot_ids(tmp_path) == {initial.entry_id}


def test_rejects_metadata_for_a_different_root(tmp_path):
    initial = create_history(tmp_path)
    history = _history(tmp_path)
    metadata = history / "entries" / f"{initial.entry_id}.json"
    data = json.loads(metadata.read_text(encoding="utf-8"))
    data["root_dir"] = str(tmp_path / "other")
    metadata.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(ValueError, match="root mismatch"):
        update_history(tmp_path)

    assert _snapshot_ids(tmp_path) == {initial.entry_id}
    assert len(list((history / "entries").glob("*.json"))) == 2


def test_rejects_history_without_a_successful_entry(tmp_path):
    initial = create_history(tmp_path)
    history = _history(tmp_path)
    metadata = history / "entries" / f"{initial.entry_id}.json"
    metadata.unlink()
    failure = replace(initial, status="failure")
    write_entry(history, failure)

    with pytest.raises(ValueError, match="no successful entry"):
        update_history(tmp_path)

    assert _snapshot_ids(tmp_path) == {initial.entry_id}
    assert all(entry.status == "failure" for entry in _entries(tmp_path))


def test_copy_error_records_failure_and_removes_only_candidate(tmp_path, monkeypatch):
    original = tmp_path / "original.txt"
    original.write_bytes(b"before")
    initial = create_history(tmp_path)
    original.write_bytes(b"after")

    def fail_copy(source, destination):
        destination.write_bytes(b"partial")
        raise PermissionError("copy failed")

    monkeypatch.setattr("arcane.history._storage.shutil.copyfile", fail_copy)
    with pytest.raises(PermissionError, match="copy failed"):
        update_history(tmp_path, action="copy")

    entries = _entries(tmp_path)
    failure = next(entry for entry in entries if entry.status == "failure")
    assert failure.action == "copy"
    assert failure.root_dir == tmp_path.resolve()
    assert _snapshot_ids(tmp_path) == {initial.entry_id}
    assert (
        _history(tmp_path) / "snapshots" / initial.entry_id / "original.txt"
    ).read_bytes() == b"before"
    assert original.read_bytes() == b"after"


def test_write_error_records_failure_and_does_not_advance_baseline(
    tmp_path, monkeypatch
):
    initial = create_history(tmp_path)
    pending = tmp_path / "pending.txt"
    pending.write_text("pending", encoding="utf-8")
    real_write = update_module.write_entry

    def fail_success(history, entry):
        if entry.status == "success":
            raise OSError("success metadata failed")
        real_write(history, entry)

    monkeypatch.setattr(update_module, "write_entry", fail_success)
    with pytest.raises(OSError, match="success metadata failed"):
        update_history(tmp_path)

    entries = _entries(tmp_path)
    failure = next(entry for entry in entries if entry.status == "failure")
    assert failure.changes["added"] == ["pending.txt"]
    assert _snapshot_ids(tmp_path) == {initial.entry_id}

    monkeypatch.setattr(update_module, "write_entry", real_write)
    updated = update_history(tmp_path)
    assert updated.changes["added"] == ["pending.txt"]
    assert updated.status == "success"


def test_update_commits_when_temporary_cleanup_fails(tmp_path, monkeypatch):
    tracked = tmp_path / "tracked.txt"
    tracked.write_text("before", encoding="utf-8")
    initial = create_history(tmp_path)
    tracked.write_text("after", encoding="utf-8")
    real_unlink = Path.unlink

    def fail_temporary_cleanup(path, *args, **kwargs):
        if path.suffix == ".tmp":
            raise PermissionError("temporary cleanup failed")
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_temporary_cleanup)

    updated = update_history(tmp_path)

    history = _history(tmp_path)
    snapshot = history / "snapshots" / updated.entry_id
    assert updated.changes["modified"] == ["tracked.txt"]
    assert read_entry(history, updated.entry_id) == updated
    assert {entry.status for entry in _entries(tmp_path)} == {"success"}
    assert len(_entries(tmp_path)) == 2
    assert len(list((history / "entries").glob("*.tmp"))) == 1
    assert snapshot.is_dir()
    verify_snapshot(snapshot, updated)

    monkeypatch.setattr(Path, "unlink", real_unlink)
    (tmp_path / "next.txt").write_text("next", encoding="utf-8")
    following = update_history(tmp_path)
    assert following.changes == {
        "added": ["next.txt"],
        "deleted": [],
        "modified": [],
        "moved": [],
    }
    assert _snapshot_ids(tmp_path) == {
        initial.entry_id,
        updated.entry_id,
        following.entry_id,
    }


def test_prepublication_error_remains_a_failure_if_cleanup_fails(tmp_path, monkeypatch):
    tracked = tmp_path / "tracked.txt"
    tracked.write_text("before", encoding="utf-8")
    initial = create_history(tmp_path)
    tracked.write_text("after", encoding="utf-8")
    real_dump = json.dump
    real_unlink = Path.unlink

    def fail_successful_entry(data, stream, **kwargs):
        if data["status"] == "success":
            stream.write("{")
            raise OSError("metadata publication failed")
        return real_dump(data, stream, **kwargs)

    def fail_temporary_cleanup(path, *args, **kwargs):
        if path.suffix == ".tmp":
            raise PermissionError("temporary cleanup failed")
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr("arcane.history._storage.json.dump", fail_successful_entry)
    monkeypatch.setattr(Path, "unlink", fail_temporary_cleanup)

    with pytest.raises(OSError, match="metadata publication failed"):
        update_history(tmp_path)

    history = _history(tmp_path)
    entries = _entries(tmp_path)
    assert [entry.status for entry in entries].count("success") == 1
    assert [entry.status for entry in entries].count("failure") == 1
    assert _snapshot_ids(tmp_path) == {initial.entry_id}
    assert len(list((history / "entries").glob("*.tmp"))) == 2
    verify_snapshot(history / "snapshots" / initial.entry_id, initial)


def test_unwritable_metadata_keeps_all_previous_backups(tmp_path, monkeypatch):
    original = tmp_path / "original.txt"
    original.write_text("before", encoding="utf-8")
    initial = create_history(tmp_path)
    original.write_text("after", encoding="utf-8")

    def fail_dump(data, stream, **kwargs):
        stream.write("{")
        raise OSError("metadata unavailable")

    monkeypatch.setattr("arcane.history._storage.json.dump", fail_dump)
    with pytest.raises(OSError, match="metadata unavailable"):
        update_history(tmp_path)

    history = _history(tmp_path)
    assert list((history / "entries").glob("*.tmp")) == []
    assert [path.stem for path in (history / "entries").glob("*.json")] == [
        initial.entry_id
    ]
    assert _snapshot_ids(tmp_path) == {initial.entry_id}
    assert read_entry(history, initial.entry_id) == initial


def test_rejects_a_corrupt_previous_snapshot_without_removing_it(tmp_path):
    original = tmp_path / "original.txt"
    original.write_text("before", encoding="utf-8")
    initial = create_history(tmp_path)
    snapshot_file = _history(tmp_path) / "snapshots" / initial.entry_id / "original.txt"
    snapshot_file.write_text("corrupt", encoding="utf-8")
    original.write_text("after", encoding="utf-8")

    with pytest.raises(ValueError, match="integrity check failed"):
        update_history(tmp_path)

    assert snapshot_file.read_text(encoding="utf-8") == "corrupt"
    assert original.read_text(encoding="utf-8") == "after"
    assert _snapshot_ids(tmp_path) == {initial.entry_id}
    assert any(entry.status == "failure" for entry in _entries(tmp_path))


@pytest.mark.parametrize("stage", ["copy", "comparison", "comparison_error", "json"])
def test_redirected_snapshot_storage_is_never_published_or_cleaned(
    tmp_path, monkeypatch, stage
):
    root = tmp_path / "tracked"
    root.mkdir()
    data = root / "data"
    data.write_bytes(b"before")
    initial = create_history(root)
    data.write_bytes(b"after")
    snapshots = _history(root) / "snapshots"
    external = tmp_path / "external"
    external.mkdir()
    compare = update_module.compare_snapshots
    dump = json.dump

    def redirect(candidate_id):
        snapshots.rename(tmp_path / "original")
        decoy = external / candidate_id
        decoy.mkdir()
        (decoy / "keep").write_bytes(b"external")
        try:
            snapshots.symlink_to(external, target_is_directory=True)
        except OSError as error:
            pytest.skip(f"Symlinks unavailable: {error}")

    def fail_copy(source, destination):
        redirect(destination.parent.name)
        raise OSError("copy failed")

    def redirect_after_comparison(before, after):
        changes = compare(before, after)
        redirect(after.name)
        if stage == "comparison_error":
            raise OSError("comparison failed")
        return changes

    def redirect_during_json(entry, stream, **kwargs):
        dump(entry, stream, **kwargs)
        if entry["status"] == "success":
            redirect(entry["entry_id"])

    if stage == "copy":
        monkeypatch.setattr("arcane.history._storage.shutil.copyfile", fail_copy)
    elif stage == "json":
        monkeypatch.setattr(json, "dump", redirect_during_json)
    else:
        monkeypatch.setattr(
            update_module, "compare_snapshots", redirect_after_comparison
        )

    with pytest.raises(OSError) as exc:
        update_history(root)
    if stage in {"copy", "comparison_error"}:
        assert str(exc.value) == f"{stage.split('_')[0]} failed"
    else:
        assert isinstance(exc.value, NotADirectoryError)
    assert [entry.status for entry in _entries(root) if entry != initial] == ["failure"]
    assert (tmp_path / "original" / initial.entry_id / "data").read_bytes() == b"before"
    assert data.read_bytes() == b"after"
    (marker,) = external.glob("*/keep")
    assert marker.read_bytes() == b"external"


def test_update_rechecks_snapshot_integrity_after_comparison(tmp_path, monkeypatch):
    (tmp_path / "data").write_bytes(b"before")
    initial = create_history(tmp_path)
    (tmp_path / "data").write_bytes(b"after")
    compare = update_module.compare_snapshots

    def corrupt_candidate(before, after):
        changes = compare(before, after)
        (after / "data").write_bytes(b"corrupt")
        return changes

    monkeypatch.setattr(update_module, "compare_snapshots", corrupt_candidate)
    with pytest.raises(ValueError, match="integrity check failed"):
        update_history(tmp_path)
    assert _snapshot_ids(tmp_path) == {initial.entry_id}
    assert [entry.status for entry in _entries(tmp_path) if entry != initial] == [
        "failure"
    ]


def test_candidate_verification_failure_removes_candidate(tmp_path, monkeypatch):
    (tmp_path / "file.txt").write_text("before", encoding="utf-8")
    initial = create_history(tmp_path)
    (tmp_path / "file.txt").write_text("after", encoding="utf-8")
    real_verify = update_module.verify_snapshot

    def fail_new_snapshot(snapshot, entry):
        if entry.entry_id == initial.entry_id:
            real_verify(snapshot, entry)
            return
        raise ValueError("candidate verification failed")

    monkeypatch.setattr(update_module, "verify_snapshot", fail_new_snapshot)
    with pytest.raises(ValueError, match="candidate verification failed"):
        update_history(tmp_path)

    assert _snapshot_ids(tmp_path) == {initial.entry_id}
    assert any(entry.status == "failure" for entry in _entries(tmp_path))


def test_ignores_newer_failure_entry_when_selecting_snapshot(tmp_path):
    (tmp_path / "kept.txt").write_text("kept", encoding="utf-8")
    initial = create_history(tmp_path)
    failure = replace(
        initial,
        entry_id=uuid4().hex,
        timestamp=initial.timestamp + timedelta(days=1),
        action="failed-future-operation",
        files=[],
        status="failure",
        changes={"added": [], "deleted": [], "modified": [], "moved": []},
    )
    write_entry(_history(tmp_path), failure)
    (tmp_path / "new.txt").write_text("new", encoding="utf-8")

    updated = update_history(tmp_path)

    assert updated.status == "success"
    assert updated.changes["added"] == ["new.txt"]
    assert _snapshot_ids(tmp_path) == {initial.entry_id, updated.entry_id}


def test_rejects_roots_inside_history(tmp_path):
    initial = create_history(tmp_path)
    snapshot = _history(tmp_path) / "snapshots" / initial.entry_id

    with pytest.raises(ValueError, match="inside a history"):
        update_history(snapshot)

    assert _snapshot_ids(tmp_path) == {initial.entry_id}


def test_previous_backups_remain_byte_for_byte_unchanged(tmp_path):
    tracked = tmp_path / "tracked.txt"
    tracked.write_bytes(b"version one")
    initial = create_history(tmp_path)
    history = _history(tmp_path)
    metadata = history / "entries" / f"{initial.entry_id}.json"
    snapshot = history / "snapshots" / initial.entry_id / "tracked.txt"
    metadata_before = metadata.read_bytes()
    snapshot_before = snapshot.read_bytes()
    tracked.write_bytes(b"version two")

    updated = update_history(tmp_path)

    assert updated.changes["modified"] == ["tracked.txt"]
    assert metadata.read_bytes() == metadata_before
    assert snapshot.read_bytes() == snapshot_before
    assert tracked.read_bytes() == b"version two"


def test_copy_error_does_not_remove_unrelated_snapshot_directory(tmp_path, monkeypatch):
    initial = create_history(tmp_path)
    unrelated = _history(tmp_path) / "snapshots" / "unrelated"
    unrelated.mkdir()
    marker = unrelated / "marker.txt"
    marker.write_text("keep", encoding="utf-8")
    (tmp_path / "new.txt").write_text("new", encoding="utf-8")

    def fail_copy(source, destination):
        raise OSError("copy failed")

    monkeypatch.setattr("arcane.history._storage.shutil.copyfile", fail_copy)
    with pytest.raises(OSError, match="copy failed"):
        update_history(tmp_path)

    assert marker.read_text(encoding="utf-8") == "keep"
    assert initial.entry_id in _snapshot_ids(tmp_path)
    assert "unrelated" in _snapshot_ids(tmp_path)


def test_identifier_collision_never_removes_an_existing_snapshot(tmp_path, monkeypatch):
    (tmp_path / "file.txt").write_text("before", encoding="utf-8")
    initial = create_history(tmp_path)
    snapshot = _history(tmp_path) / "snapshots" / initial.entry_id
    marker = snapshot / "file.txt"
    snapshot_before = marker.read_bytes()
    (tmp_path / "file.txt").write_text("after", encoding="utf-8")
    colliding_id = initial.entry_id

    class CollidingId:
        hex = colliding_id

    monkeypatch.setattr(update_module, "uuid4", CollidingId)
    with pytest.raises(FileExistsError):
        update_history(tmp_path)

    assert snapshot.is_dir()
    assert marker.read_bytes() == snapshot_before

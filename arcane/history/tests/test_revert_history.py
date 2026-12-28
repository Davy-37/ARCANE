"""Tests for verified history restoration and failure recovery."""

import json
import shutil
import stat
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

import arcane.history._revert_history as revert_module
from arcane.history import create_history, revert_history, update_history
from arcane.history._storage import read_entry, verify_snapshot


@pytest.fixture
def tracked(tmp_path):
    """Provide an initial snapshot and a different, unrecorded live state."""
    root = tmp_path / "tracked"
    root.mkdir()
    (root / "data").write_bytes(b"original")
    initial = create_history(root)
    (root / "data").write_bytes(b"current")
    (root / "extra").write_bytes(b"unrecorded")
    return root, root / ".arcane_history", initial


def _failure(history, initial, *, check_snapshot=True):
    entries = [
        read_entry(history, path.stem)
        for path in (history / "entries").glob("*.json")
        if path.stem != initial.entry_id
    ]
    assert len(entries) == 1
    failure = entries[0]
    assert failure.action == "revert"
    assert failure.status == "failure"
    assert failure.error
    if check_snapshot:
        assert not (history / "snapshots" / failure.entry_id).exists()
    return failure


def _assert_current(root):
    assert (root / "data").read_bytes() == b"current"
    assert (root / "extra").read_bytes() == b"unrecorded"


def test_revert_creates_a_new_baseline_and_preserves_old_entries(tmp_path):
    root = tmp_path
    (root / "nested/empty").mkdir(parents=True)
    (root / "nested/old").write_bytes(b"move")
    (root / "removed").write_bytes(b"deleted")
    (root / "stable").write_bytes(b"same")
    (root / "modified").write_bytes(b"one")
    initial = create_history(root)
    (root / "nested/old").rename(root / "renamed")
    (root / "removed").unlink()
    (root / "nested/empty").rmdir()
    (root / "modified").write_bytes(b"two")
    updated = update_history(root)
    (root / "new/empty").mkdir(parents=True)
    (root / "new/file").write_bytes(b"untracked")
    history = root / ".arcane_history"
    old_metadata = {path: path.read_bytes() for path in (history / "entries").iterdir()}

    result = revert_history(str(root), initial.entry_id)

    assert result.action == "revert"
    assert result.status == "success"
    assert result.target_entry_id == initial.entry_id
    assert result.entry_id not in {initial.entry_id, updated.entry_id}
    assert result.changes == {
        "added": ["removed"],
        "deleted": ["new/file"],
        "modified": ["modified"],
        "moved": [["renamed", "nested/old"]],
    }
    assert result.files == ["modified", "nested/old", "new/file", "removed", "renamed"]
    assert result.folders == initial.folders
    assert result.hashes == initial.hashes
    assert read_entry(history, result.entry_id) == result
    assert all(path.read_bytes() == content for path, content in old_metadata.items())
    for entry in (initial, updated, result):
        verify_snapshot(history / "snapshots" / entry.entry_id, entry)
    verify_snapshot(root, initial, exclude_history=True)
    assert not (root / "new").exists()
    assert not (history / "backups" / result.entry_id).exists()
    assert update_history(root).files == []
    assert revert_history(root, updated.entry_id).hashes == updated.hashes
    assert revert_history(root, updated.entry_id).files == []


def test_restore_empty_tree_preserves_history(tmp_path):
    initial = create_history(tmp_path)
    (tmp_path / "nested").mkdir()
    (tmp_path / "nested/file").touch()
    result = revert_history(tmp_path, initial.entry_id)
    assert result.files == ["nested/file"]
    assert result.hashes == {}
    assert result.folders == ["."]
    assert list(tmp_path.iterdir()) == [tmp_path / ".arcane_history"]
    assert read_entry(tmp_path / ".arcane_history", result.entry_id) == result


def test_revert_handles_type_changes_and_protects_nested_history(tmp_path):
    protected = tmp_path / "nested/.arcane_history/keep"
    protected.parent.mkdir(parents=True)
    protected.write_bytes(b"private")
    ordinary = tmp_path / "ordinary/.arcane_history"
    ordinary.parent.mkdir()
    ordinary.write_bytes(b"tracked")
    (tmp_path / "folder/empty").mkdir(parents=True)
    (tmp_path / "file").write_bytes(b"file")
    initial = create_history(tmp_path)
    ordinary.unlink()
    (tmp_path / "folder/empty").rmdir()
    (tmp_path / "folder").rmdir()
    (tmp_path / "folder").touch()
    (tmp_path / "file").unlink()
    (tmp_path / "file/child").mkdir(parents=True)

    revert_history(tmp_path, initial.entry_id)

    assert protected.read_bytes() == b"private"
    assert ordinary.read_bytes() == b"tracked"
    assert (tmp_path / "folder/empty").is_dir()
    assert (tmp_path / "file").read_bytes() == b"file"


def test_revert_never_writes_through_hard_links(tracked, tmp_path):
    root, history, initial = tracked
    external = tmp_path / "outside"
    external.hardlink_to(root / "data")
    revert_history(root, initial.entry_id)
    assert external.read_bytes() == b"current"
    assert (root / "data").read_bytes() == b"original"


def test_nested_history_prevents_removing_its_parent(tracked):
    root, history, initial = tracked
    protected = root / "new/.arcane_history/keep"
    protected.parent.mkdir(parents=True)
    protected.write_bytes(b"untouched")
    with pytest.raises(OSError):
        revert_history(root, initial.entry_id)
    assert protected.read_bytes() == b"untouched"
    _assert_current(root)
    _failure(history, initial)


@pytest.mark.parametrize("invalid", ["", "../outside", "A" * 32, str(uuid4()), None])
def test_invalid_identifier_is_recorded_without_touching_files(tracked, invalid):
    root, history, initial = tracked
    with pytest.raises(ValueError):
        revert_history(root, invalid)
    _assert_current(root)
    assert _failure(history, initial).target_entry_id == invalid


def test_missing_and_failed_entries_are_not_restorable(tracked):
    root, history, initial = tracked
    with pytest.raises(FileNotFoundError):
        revert_history(root, uuid4().hex)
    failure = _failure(history, initial)
    with pytest.raises(ValueError, match="unsuccessful"):
        revert_history(root, failure.entry_id)
    _assert_current(root)


def test_invalid_roots_and_uninitialized_storage(tmp_path):
    with pytest.raises(FileNotFoundError):
        revert_history(tmp_path, uuid4().hex)
    file = tmp_path / "ordinary"
    file.touch()
    with pytest.raises(NotADirectoryError):
        revert_history(file, uuid4().hex)
    root = tmp_path / ".arcane_history" / "subdir"
    root.mkdir(parents=True)
    with pytest.raises(ValueError, match="inside a history"):
        revert_history(root, uuid4().hex)


@pytest.mark.parametrize(
    "damage", ["root", "id", "missing", "invalid", "traversal", "folders", "item"]
)
def test_corrupt_metadata_is_rejected(tracked, damage):
    root, history, initial = tracked
    metadata = history / "entries" / f"{initial.entry_id}.json"
    data = json.loads(metadata.read_text(encoding="utf-8"))
    if damage == "root":
        data["root_dir"] = str(root.parent)
    elif damage == "id":
        data["entry_id"] = uuid4().hex
    elif damage == "missing":
        del data["folders"]
    elif damage == "invalid":
        data = []
    elif damage == "folders":
        data["folders"] = None
    elif damage == "item":
        data["folders"] = [42]
    else:
        data["hashes"]["../outside"] = data["hashes"].pop("data")
    metadata.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        revert_history(root, initial.entry_id)
    _assert_current(root)
    assert not (root.parent / "outside").exists()
    _failure(history, initial)


@pytest.mark.parametrize("damage", ["modified", "missing", "extra", "folder", "absent"])
def test_corrupt_snapshot_is_rejected_before_backup(tracked, damage):
    root, history, initial = tracked
    snapshot = history / "snapshots" / initial.entry_id
    if damage == "modified":
        (snapshot / "data").write_bytes(b"corrupt")
    elif damage == "missing":
        (snapshot / "data").unlink()
    elif damage == "extra":
        (snapshot / "extra").touch()
    elif damage == "folder":
        (snapshot / "empty").mkdir()
    else:
        shutil.rmtree(snapshot)
    with pytest.raises(FileNotFoundError if damage == "absent" else ValueError):
        revert_history(root, initial.entry_id)
    _assert_current(root)
    _failure(history, initial)
    assert not (history / "backups").exists()


@pytest.mark.parametrize(
    "location",
    [
        "root",
        "history",
        "entries",
        "snapshots",
        "backups",
        "entry",
        "snapshot",
        "live",
        "saved",
    ],
)
def test_rejects_reparse_points_before_reading_or_writing(
    tracked, monkeypatch, location
):
    root, history, initial = tracked
    snapshot = history / "snapshots" / initial.entry_id
    path = {
        "root": root,
        "history": history,
        "entries": history / "entries",
        "snapshots": history / "snapshots",
        "backups": history / "backups",
        "entry": history / "entries" / f"{initial.entry_id}.json",
        "snapshot": snapshot,
        "live": root / "data",
        "saved": snapshot / "data",
    }[location]
    if location == "backups":
        path.mkdir()
    original = Path.lstat

    def fake_lstat(item):
        info = original(item)
        if item == path:
            return SimpleNamespace(
                st_mode=info.st_mode,
                st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT,
            )
        return info

    monkeypatch.setattr(Path, "lstat", fake_lstat)
    with pytest.raises(
        ValueError if location in {"entry", "live", "saved"} else NotADirectoryError
    ):
        revert_history(root, initial.entry_id)
    _assert_current(root)
    if location in {"root", "history", "entries"}:
        assert len(list((history / "entries").iterdir())) == 1
    else:
        _failure(history, initial)


def test_all_history_functions_accept_a_symlinked_parent(tmp_path):
    parent = tmp_path / "real"
    root = parent / "tracked"
    root.mkdir(parents=True)
    alias = tmp_path / "alias"
    try:
        alias.symlink_to(parent, target_is_directory=True)
    except OSError as error:
        pytest.skip(f"Symlinks unavailable: {error}")

    via_parent = alias / root.name
    (root / "data").write_bytes(b"first")
    initial = create_history(via_parent)
    (root / "data").write_bytes(b"second")
    updated = update_history(via_parent)
    restored = revert_history(via_parent, initial.entry_id)
    assert initial.root_dir == updated.root_dir == restored.root_dir == root.resolve()
    assert (root / "data").read_bytes() == b"first"


def test_all_history_functions_reject_a_symlinked_root(tmp_path):
    root = tmp_path / "tracked"
    root.mkdir()
    alias = tmp_path / "alias"
    try:
        alias.symlink_to(root, target_is_directory=True)
    except OSError as error:
        pytest.skip(f"Symlinks unavailable: {error}")

    with pytest.raises(NotADirectoryError):
        create_history(alias)
    initial = create_history(root)
    with pytest.raises(NotADirectoryError):
        update_history(alias)
    with pytest.raises(NotADirectoryError):
        revert_history(alias, initial.entry_id)
    assert list((root / ".arcane_history/entries").iterdir()) == [
        root / ".arcane_history/entries" / f"{initial.entry_id}.json"
    ]


@pytest.mark.parametrize("location", ["live", "snapshot", "backups"])
def test_real_symlinks_cannot_redirect_restoration(tracked, tmp_path, location):
    root, history, initial = tracked
    external = tmp_path / "external"
    external.mkdir()
    (external / "keep").write_bytes(b"external")
    link = {
        "live": root / "link",
        "snapshot": history / "snapshots" / initial.entry_id / "link",
        "backups": history / "backups",
    }[location]
    try:
        link.symlink_to(external, target_is_directory=True)
    except OSError as error:
        pytest.skip(f"Symlinks unavailable: {error}")
    with pytest.raises((NotADirectoryError, ValueError)):
        revert_history(root, initial.entry_id)
    assert list(external.iterdir()) == [external / "keep"]
    assert (external / "keep").read_bytes() == b"external"
    _assert_current(root)


@pytest.mark.parametrize("stage", ["backups", "snapshots"])
def test_existing_storage_is_never_replaced_or_deleted(tracked, monkeypatch, stage):
    root, history, initial = tracked
    collision = uuid4()
    existing = history / stage / collision.hex
    existing.mkdir(parents=True)
    (existing / "keep").touch()
    monkeypatch.setattr(revert_module, "uuid4", lambda: collision)
    with pytest.raises(FileExistsError):
        revert_history(root, initial.entry_id)
    assert (existing / "keep").is_file()
    _assert_current(root)


@pytest.mark.parametrize("stage", ["backups", "snapshots"])
def test_corrupt_copy_never_reaches_live_tree(tracked, monkeypatch, stage):
    root, history, initial = tracked
    copy = shutil.copyfile

    def corrupt(src, dst):
        copy(src, dst)
        if dst.parent.parent.name == stage:
            dst.write_bytes(b"corrupted")

    monkeypatch.setattr(shutil, "copyfile", corrupt)
    with pytest.raises(ValueError, match="integrity check failed"):
        revert_history(root, initial.entry_id)
    _assert_current(root)
    _failure(history, initial)
    verify_snapshot(history / "snapshots" / initial.entry_id, initial)


@pytest.mark.parametrize("stage", ["copy", "verification", "publication"])
def test_failure_recovers_unrecorded_changes(tracked, monkeypatch, stage):
    root, history, initial = tracked
    copy = shutil.copyfileobj
    publish = revert_module.write_entry

    def fail_once(src, dst):
        monkeypatch.setattr(shutil, "copyfileobj", copy)
        dst.write(b"partial")
        if stage == "copy":
            raise OSError("copy failed")

    def fail_publication(storage, entry):
        if entry.status == "success":
            raise OSError("publication failed")
        publish(storage, entry)

    if stage == "publication":
        monkeypatch.setattr(revert_module, "write_entry", fail_publication)
    else:
        monkeypatch.setattr(shutil, "copyfileobj", fail_once)
    with pytest.raises((OSError, ValueError), match="failed"):
        revert_history(root, initial.entry_id)
    _assert_current(root)
    failure = _failure(history, initial)
    assert failure.target_entry_id == initial.entry_id
    verify_snapshot(root, failure, exclude_history=True)
    verify_snapshot(history / "snapshots" / initial.entry_id, initial)


@pytest.mark.parametrize("corrupt_backup", [False, True])
def test_failed_recovery_reports_and_retains_backup(
    tracked, monkeypatch, corrupt_backup
):
    root, history, initial = tracked

    def fail_copy(src, dst):
        if corrupt_backup:
            backup = next((history / "backups").iterdir())
            (backup / "data").write_bytes(b"damaged")
        raise OSError("write failed")

    monkeypatch.setattr(shutil, "copyfileobj", fail_copy)
    with pytest.raises(RuntimeError, match="recovery failed") as error:
        revert_history(root, initial.entry_id)
    failure = _failure(history, initial)
    backup = history / "backups" / failure.entry_id
    assert str(backup) in str(error.value)
    assert failure.error == str(error.value)
    assert (backup / "extra").read_bytes() == b"unrecorded"
    if corrupt_backup:
        assert "integrity check failed" in failure.error
    else:
        verify_snapshot(backup, failure)


@pytest.mark.parametrize("stage", ["backups", "snapshots"])
def test_storage_redirection_after_comparison_is_rejected(
    tracked, tmp_path, monkeypatch, stage
):
    root, history, initial = tracked
    external = tmp_path / "external"
    external.mkdir()
    compare = revert_module.compare_snapshots

    def redirect(before, after):
        changes = compare(before, after)
        storage = history / stage
        storage.rename(tmp_path / "original")
        decoy = external / after.name
        decoy.mkdir()
        (decoy / "keep").touch()
        try:
            storage.symlink_to(external, target_is_directory=True)
        except OSError as error:
            pytest.skip(f"Symlinks unavailable: {error}")
        return changes

    monkeypatch.setattr(revert_module, "compare_snapshots", redirect)
    with pytest.raises(NotADirectoryError):
        revert_history(root, initial.entry_id)
    _assert_current(root)
    failure = _failure(history, initial, check_snapshot=False)
    assert (external / failure.entry_id / "keep").is_file()


def test_live_changes_after_backup_are_not_overwritten(tracked, monkeypatch):
    root, history, initial = tracked
    compare = revert_module.compare_snapshots

    def change_live_file(before, after):
        result = compare(before, after)
        (root / "data").write_bytes(b"new edit")
        return result

    monkeypatch.setattr(revert_module, "compare_snapshots", change_live_file)
    with pytest.raises(ValueError, match="integrity check failed"):
        revert_history(root, initial.entry_id)
    assert (root / "data").read_bytes() == b"new edit"
    assert (root / "extra").read_bytes() == b"unrecorded"
    failure = _failure(history, initial)
    verify_snapshot(history / "backups" / failure.entry_id, failure)


def test_rejects_a_history_directory_even_if_included_in_the_manifest(tracked):
    root, history, initial = tracked
    snapshot = history / "snapshots" / initial.entry_id
    (snapshot / ".arcane_history").mkdir()
    metadata = history / "entries" / f"{initial.entry_id}.json"
    data = json.loads(metadata.read_text(encoding="utf-8"))
    data["folders"].append(".arcane_history")
    metadata.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="History directory in snapshot"):
        revert_history(root, initial.entry_id)
    _assert_current(root)
    _failure(history, initial)
    assert not (history / "backups").exists()


def test_unwritable_audit_log_does_not_mask_original_error(tracked, monkeypatch):
    root, history, initial = tracked

    def fail_write(*args):
        raise PermissionError("metadata unavailable")

    monkeypatch.setattr(revert_module, "write_entry", fail_write)
    with pytest.raises(PermissionError, match="metadata unavailable"):
        revert_history(root, initial.entry_id)
    _assert_current(root)
    assert len(list((history / "entries").iterdir())) == 1

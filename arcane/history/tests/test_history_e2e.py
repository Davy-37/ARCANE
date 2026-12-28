"""End-to-end tests for the public history workflow."""

import json
from pathlib import Path

import pytest

import arcane.history as history_api
from arcane.history import (
    HistoryEntry,
    create_history,
    revert_history,
    update_history,
)
from arcane.security import sha256

HISTORY_DIR = ".arcane_history"
TreeState = tuple[list[str], dict[str, bytes]]


def _tree_state(root: Path, *, exclude_history: bool = False) -> TreeState:
    """Return the folders and file contents below a real directory."""
    folders = ["."]
    files = {}
    pending = [root]
    while pending:
        directory = pending.pop()
        for path in sorted(directory.iterdir(), key=lambda item: item.name):
            relative = path.relative_to(root).as_posix()
            if path.is_dir():
                if exclude_history and path.name.casefold() == HISTORY_DIR:
                    continue
                folders.append(relative)
                pending.append(path)
            else:
                files[relative] = path.read_bytes()
    return sorted(folders), dict(sorted(files.items()))


def _stored_state(root: Path, entry: HistoryEntry) -> tuple[bytes, TreeState]:
    """Capture immutable metadata and snapshot contents for an entry."""
    history = root / HISTORY_DIR
    metadata = history / "entries" / f"{entry.entry_id}.json"
    snapshot = history / "snapshots" / entry.entry_id
    return metadata.read_bytes(), _tree_state(snapshot)


def _assert_snapshot_integrity(root: Path, entry: HistoryEntry) -> None:
    """Assert that a stored snapshot matches its public entry manifest."""
    snapshot = root / HISTORY_DIR / "snapshots" / entry.entry_id
    folders, files = _tree_state(snapshot)
    assert folders == entry.folders
    assert list(files) == list(entry.hashes)
    assert {name: sha256(snapshot / name) for name in files} == entry.hashes


def test_public_api_exports_are_complete():
    expected = [
        "HistoryEntry",
        "create_history",
        "revert_history",
        "update_history",
    ]

    assert history_api.__all__ == expected
    assert history_api.HistoryEntry is HistoryEntry
    assert history_api.create_history is create_history
    assert history_api.revert_history is revert_history
    assert history_api.update_history is update_history


def test_complete_multi_version_history_workflow(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "config").mkdir()
    (root / "docs/empty").mkdir(parents=True)
    (root / "src").mkdir()
    protected = root / "vendor/.arcane_history/private.txt"
    protected.parent.mkdir(parents=True)
    protected.write_bytes(b"private-v1")
    ordinary = root / "config/.arcane_history"
    ordinary.write_bytes(b"ordinary-v1")
    (root / "delete.txt").write_bytes(b"delete-v1")
    (root / "modify.txt").write_bytes(b"modify-v1")
    (root / "src/rename.txt").write_bytes(b"move-me")
    (root / "stable.bin").write_bytes(b"\x00stable")
    version_one_state = _tree_state(root, exclude_history=True)

    version_one = create_history(root)

    assert version_one.files == [
        "config/.arcane_history",
        "delete.txt",
        "modify.txt",
        "src/rename.txt",
        "stable.bin",
    ]
    assert version_one.folders == [
        ".",
        "config",
        "docs",
        "docs/empty",
        "src",
        "vendor",
    ]
    _assert_snapshot_integrity(root, version_one)
    version_one_stored = _stored_state(root, version_one)
    version_one_snapshot = root / HISTORY_DIR / "snapshots" / version_one.entry_id
    assert not (version_one_snapshot / "vendor/.arcane_history").exists()
    assert (version_one_snapshot / "config/.arcane_history").is_file()

    (root / "delete.txt").unlink()
    (root / "modify.txt").write_bytes(b"modify-v2")
    ordinary.write_bytes(b"ordinary-v2")
    (root / "archive").mkdir()
    (root / "src/rename.txt").rename(root / "archive/renamed.txt")
    (root / "src").rmdir()
    (root / "docs/empty").rmdir()
    (root / "docs/new.txt").write_bytes(b"added-v2")
    (root / "archive/empty").mkdir()
    protected.write_bytes(b"private-v2")
    version_two_state = _tree_state(root, exclude_history=True)

    version_two = update_history(root)

    assert version_two.changes == {
        "added": ["docs/new.txt"],
        "deleted": ["delete.txt"],
        "modified": ["config/.arcane_history", "modify.txt"],
        "moved": [["src/rename.txt", "archive/renamed.txt"]],
    }
    assert _stored_state(root, version_one) == version_one_stored
    _assert_snapshot_integrity(root, version_two)
    version_two_stored = _stored_state(root, version_two)

    (root / "modify.txt").write_bytes(b"modify-v3")
    (root / "release").mkdir()
    (root / "archive/renamed.txt").rename(root / "release/final.txt")
    (root / "archive/empty").rmdir()
    (root / "archive").rmdir()
    (root / "docs/new.txt").unlink()
    (root / "deep/empty").mkdir(parents=True)
    (root / "version-three.txt").write_bytes(b"added-v3")
    version_three_state = _tree_state(root, exclude_history=True)

    version_three = update_history(root)

    assert version_three.changes == {
        "added": ["version-three.txt"],
        "deleted": ["docs/new.txt"],
        "modified": ["modify.txt"],
        "moved": [["archive/renamed.txt", "release/final.txt"]],
    }
    _assert_snapshot_integrity(root, version_three)
    version_three_stored = _stored_state(root, version_three)

    (root / "stable.bin").write_bytes(b"unrecorded edit")
    (root / "scratch/empty").mkdir(parents=True)
    (root / "scratch/draft.txt").write_bytes(b"unrecorded file")

    restored_one = revert_history(root, version_one.entry_id)

    assert restored_one.action == "revert"
    assert restored_one.status == "success"
    assert restored_one.target_entry_id == version_one.entry_id
    assert _tree_state(root, exclude_history=True) == version_one_state
    assert protected.read_bytes() == b"private-v2"
    _assert_snapshot_integrity(root, restored_one)

    (root / "after-restore.txt").write_bytes(b"new baseline change")
    (root / "stable.bin").write_bytes(b"changed after restoration")
    after_restore = update_history(root)

    assert after_restore.changes == {
        "added": ["after-restore.txt"],
        "deleted": [],
        "modified": ["stable.bin"],
        "moved": [],
    }
    _assert_snapshot_integrity(root, after_restore)
    after_restore_stored = _stored_state(root, after_restore)

    restored_two = revert_history(root, version_two.entry_id)
    assert restored_two.target_entry_id == version_two.entry_id
    assert _tree_state(root, exclude_history=True) == version_two_state
    assert protected.read_bytes() == b"private-v2"

    restored_three = revert_history(root, version_three.entry_id)
    assert restored_three.target_entry_id == version_three.entry_id
    assert _tree_state(root, exclude_history=True) == version_three_state
    assert protected.read_bytes() == b"private-v2"

    preserved = {
        version_one.entry_id: version_one_stored,
        version_two.entry_id: version_two_stored,
        version_three.entry_id: version_three_stored,
        after_restore.entry_id: after_restore_stored,
    }
    entries = [version_one, version_two, version_three, after_restore]
    assert {entry.entry_id for entry in entries} == set(preserved)
    for entry in entries:
        assert _stored_state(root, entry) == preserved[entry.entry_id]
        _assert_snapshot_integrity(root, entry)


def test_restoration_failure_recovers_the_live_tree(tmp_path):
    root = tmp_path / "recovery"
    root.mkdir()
    tracked = root / "tracked.txt"
    tracked.write_bytes(b"recorded")
    initial = create_history(root)
    initial_stored = _stored_state(root, initial)

    tracked.write_bytes(b"unrecorded edit")
    unrecorded = root / "new/unrecorded.txt"
    unrecorded.parent.mkdir()
    unrecorded.write_bytes(b"unrecorded file")
    protected = root / "new/.arcane_history/keep.txt"
    protected.parent.mkdir()
    protected.write_bytes(b"protected")
    before_failure = _tree_state(root, exclude_history=True)

    with pytest.raises(OSError):
        revert_history(root, initial.entry_id)

    assert _tree_state(root, exclude_history=True) == before_failure
    assert protected.read_bytes() == b"protected"
    assert _stored_state(root, initial) == initial_stored

    history = root / HISTORY_DIR
    failure_paths = [
        path
        for path in (history / "entries").glob("*.json")
        if path.stem != initial.entry_id
    ]
    assert len(failure_paths) == 1
    failure = json.loads(failure_paths[0].read_text(encoding="utf-8"))
    assert failure["action"] == "revert"
    assert failure["status"] == "failure"
    assert failure["target_entry_id"] == initial.entry_id
    assert failure["error"]
    assert not (history / "snapshots" / failure["entry_id"]).exists()
    backup = history / "backups" / failure["entry_id"]
    assert _tree_state(backup) == before_failure

    protected.unlink()
    protected.parent.rmdir()
    restored = revert_history(root, initial.entry_id)

    assert restored.status == "success"
    assert _tree_state(root, exclude_history=True) == (
        ["."],
        {"tracked.txt": b"recorded"},
    )
    _assert_snapshot_integrity(root, restored)


def test_metadata_cleanup_failure_keeps_the_published_update(tmp_path, monkeypatch):
    root = tmp_path / "cleanup"
    root.mkdir()
    tracked = root / "tracked.txt"
    tracked.write_bytes(b"version one")
    initial = create_history(root)
    tracked.write_bytes(b"version two")
    real_unlink = Path.unlink

    def fail_temporary_cleanup(path, *args, **kwargs):
        if path.suffix == ".tmp":
            raise PermissionError("temporary cleanup failed")
        return real_unlink(path, *args, **kwargs)

    with monkeypatch.context() as cleanup_failure:
        cleanup_failure.setattr(Path, "unlink", fail_temporary_cleanup)
        published = update_history(root)

    history = root / HISTORY_DIR
    assert published.status == "success"
    assert published.changes["modified"] == ["tracked.txt"]
    assert (history / "entries" / f"{published.entry_id}.json").is_file()
    assert len(list((history / "entries").glob("*.tmp"))) == 1
    assert len(list((history / "entries").glob("*.json"))) == 2
    _assert_snapshot_integrity(root, published)

    tracked.write_bytes(b"version three")
    following = update_history(root)

    assert following.changes == {
        "added": [],
        "deleted": [],
        "modified": ["tracked.txt"],
        "moved": [],
    }
    assert len(list((history / "entries").glob("*.json"))) == 3
    assert (history / "snapshots" / initial.entry_id).is_dir()
    assert (history / "snapshots" / published.entry_id).is_dir()
    _assert_snapshot_integrity(root, following)

    restored = revert_history(root, published.entry_id)
    assert restored.status == "success"
    assert tracked.read_bytes() == b"version two"

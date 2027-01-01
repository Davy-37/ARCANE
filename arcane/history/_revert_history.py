"""Restore a tracked tree to a verified history entry."""

import shutil
from contextlib import suppress
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from ._changes import compare_snapshots
from ._models import HistoryEntry
from ._storage import (
    HISTORY_DIR,
    _manifest,
    create_snapshot,
    discard_copy,
    ensure_directory,
    read_entry,
    require_copy,
    require_directory,
    resolve_root,
    verify_snapshot,
    write_entry,
)


def _load_target(history: Path, root: Path, entry_id: str) -> HistoryEntry:
    """Validate the requested metadata and its complete snapshot."""
    try:
        target = read_entry(history, entry_id)
    except (KeyError, TypeError) as error:
        raise ValueError(f"Invalid history metadata: {entry_id}") from error
    if target.status != "success":
        raise ValueError(f"Cannot restore an unsuccessful entry: {entry_id}")
    if target.root_dir != root:
        raise ValueError(f"History root mismatch: {entry_id}")
    if not isinstance(target.folders, list) or not all(
        isinstance(folder, str) for folder in target.folders
    ):
        raise ValueError(f"Invalid folder manifest: {entry_id}")
    if any(Path(folder).name.casefold() == HISTORY_DIR for folder in target.folders):
        raise ValueError(f"History directory in snapshot: {entry_id}")
    snapshot = history / "snapshots" / target.entry_id
    require_copy(snapshot)
    verify_snapshot(snapshot, target)
    return target


def _restore(
    source: Path, entry: HistoryEntry, current: tuple[list[str], dict[str, str]]
) -> None:
    """Apply a verified manifest, leaving protected history directories intact."""
    root = entry.root_dir
    folders, hashes = current
    for name, digest in hashes.items():
        if entry.hashes.get(name) != digest:
            (root / name).unlink()

    # Remove children first. A protected directory prevents removal of its parent.
    for name in sorted(set(folders) - set(entry.folders), reverse=True):
        (root / name).rmdir()
    for name in sorted(set(entry.folders) - set(folders)):
        (root / name).mkdir()

    for name, digest in entry.hashes.items():
        if hashes.get(name) != digest:
            # Exclusive creation also avoids writing through an existing hard link.
            with (source / name).open("rb") as src, (root / name).open("xb") as dst:
                shutil.copyfileobj(src, dst)
    verify_snapshot(root, entry, exclude_history=True)


def _publish(
    history: Path,
    candidate: Path,
    result: HistoryEntry,
    backup: Path,
    before: HistoryEntry,
) -> None:
    """Commit the restoration or recover the verified pre-operation state."""
    root = result.root_dir
    # Recheck storage after comparison and before the first live mutation.
    require_directory(history)
    require_directory(history / "entries")
    require_copy(candidate)
    require_copy(backup)
    verify_snapshot(backup, before)
    verify_snapshot(candidate, result)
    # Abort without rolling back if the live tree changed during preparation.
    verify_snapshot(root, before, exclude_history=True)
    try:
        _restore(candidate, result, (before.folders, before.hashes))
        write_entry(history, result)
    except BaseException as original:
        try:
            require_copy(backup)
            verify_snapshot(backup, before)
            _restore(backup, before, _manifest(root, exclude_history=True))
        except BaseException as recovery:
            raise RuntimeError(
                f"Restoration failed ({original}) and recovery failed ({recovery}). "
                f"Backup retained at {backup}"
            ) from recovery
        raise


def revert_history(root_dir: str | Path, entry_id: str) -> HistoryEntry:
    """Restore a tracked directory to a previous successful history entry.

    Parameters
    ----------
    root_dir : str or pathlib.Path
        Existing tracked directory with an initialized history.
    entry_id : str
        Canonical lowercase hexadecimal UUID of the entry to restore.

    Returns
    -------
    HistoryEntry
        New successful "revert" entry with its own full snapshot, the target
        identifier and the changes from the live tree to the restored state.

    Raises
    ------
    FileNotFoundError
        If the root, history, requested entry or snapshot is missing.
    NotADirectoryError
        If a required directory is a file, symbolic link or junction.
    ValueError
        If the identifier, metadata, filesystem entries or manifests are invalid.
    OSError
        If a filesystem operation fails.
    RuntimeError
        If restoration and recovery both fail. The error identifies the
        retained backup for manual recovery.

    Notes
    -----
    A verified backup includes unrecorded changes. Restoration preserves
    existing entries, snapshots and nested ``.arcane_history`` directories.
    It restores file contents and empty folders, without restoring timestamps,
    permissions or hard link relationships. Keep the tree and storage stable
    throughout the operation. Failed attempts are recorded when possible.
    After verification, the backup is retained on failure under
    ``.arcane_history/backups/<operation_id>``.

    Examples
    --------
    >>> from tempfile import TemporaryDirectory
    >>> from arcane.history import create_history
    >>> with TemporaryDirectory() as folder:
    ...     path = Path(folder) / "notes.txt"
    ...     _ = path.write_bytes(b"first")
    ...     initial = create_history(folder)
    ...     _ = path.write_bytes(b"second")
    ...     restored = revert_history(folder, initial.entry_id)
    ...     print(restored.action, path.read_bytes())
    revert b'first'
    """
    root = resolve_root(root_dir)

    history = root / HISTORY_DIR
    require_directory(history)
    require_directory(history / "entries")
    before = HistoryEntry(
        entry_id=uuid4().hex,
        timestamp=datetime.now(timezone.utc),
        action="revert",
        root_dir=root,
        folders=[],
        files=[],
        status="failure",
        changes={},
        hashes={},
        target_entry_id=entry_id if isinstance(entry_id, str) else None,
    )
    candidate = None
    try:
        target = _load_target(history, root, entry_id)
        backups = history / "backups"
        ensure_directory(backups)
        backup = backups / before.entry_id
        before.folders, before.hashes = create_snapshot(root, backup)
        try:
            verify_snapshot(backup, before)
        except BaseException:
            discard_copy(backup)
            raise

        snapshots = history / "snapshots"
        new_snapshot = snapshots / before.entry_id
        create_snapshot(snapshots / target.entry_id, new_snapshot)
        candidate = new_snapshot
        verify_snapshot(candidate, target)
        changes, files = compare_snapshots(backup, candidate)
        result = replace(
            before,
            timestamp=datetime.now(timezone.utc),
            status="success",
            folders=target.folders,
            hashes=target.hashes,
            files=files,
            changes=changes,
        )
        _publish(history, candidate, result, backup, before)
    except BaseException as error:
        if candidate is not None:
            discard_copy(candidate)
        before.error = str(error)
        with suppress(BaseException):
            write_entry(history, before)
        raise
    discard_copy(backup)
    return result

"""Record changes since the latest successful directory snapshot."""

import shutil
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from arcane.comparison import compare_folders

from ._models import HistoryEntry
from ._storage import (
    HISTORY_DIR,
    create_snapshot,
    read_entry,
    require_directory,
    verify_snapshot,
    write_entry,
)


def _empty_changes() -> dict[str, list[str] | list[list[str]]]:
    """Return the complete, empty update change structure."""
    return {"added": [], "deleted": [], "modified": [], "moved": []}


def _latest_successful_entry(history: Path, root: Path) -> HistoryEntry:
    """Load the latest successful entry using a deterministic ordering."""
    entries_dir = history / "entries"
    require_directory(entries_dir)
    successful = []
    for path in sorted(entries_dir.glob("*.json"), key=lambda item: item.name):
        entry = read_entry(history, path.stem)
        if entry.root_dir != root:
            raise ValueError(f"History root mismatch: {path}")
        if entry.status == "success":
            successful.append(entry)
    if not successful:
        raise ValueError(f"History contains no successful entry: {history}")
    return max(successful, key=lambda entry: (entry.timestamp, entry.entry_id))


def _normalise_changes(
    comparison: dict[str, list[str] | list[tuple[str, str]]],
) -> dict[str, list[str] | list[list[str]]]:
    """Convert comparison results to the stable JSON metadata representation."""
    return {
        "added": list(comparison["added"]),
        "deleted": list(comparison["deleted"]),
        "modified": list(comparison["modified"]),
        "moved": [[old, new] for old, new in comparison["moved"]],
    }


def _affected_files(
    changes: dict[str, list[str] | list[list[str]]],
) -> list[str]:
    """Collect every original and destination path affected by an update."""
    files = set(changes["added"])
    files.update(changes["deleted"])
    files.update(changes["modified"])
    for old, new in changes["moved"]:
        files.add(old)
        files.add(new)
    return sorted(files)


def _record_failure(
    history: Path,
    root: Path,
    action: str,
    folders: list[str],
    files: list[str],
    changes: dict[str, list[str] | list[list[str]]],
    hashes: dict[str, str],
) -> None:
    """Best-effort record an operation failure without masking its exception."""
    failure = HistoryEntry(
        entry_id=uuid4().hex,
        timestamp=datetime.now(timezone.utc),
        action=action,
        root_dir=root,
        folders=folders.copy(),
        files=files.copy(),
        status="failure",
        changes={name: values.copy() for name, values in changes.items()},
        hashes=hashes.copy(),
    )
    with suppress(BaseException):
        write_entry(history, failure)


def update_history(root_dir: str | Path, *, action: str = "update") -> HistoryEntry:
    """Record changes since the latest successful snapshot.

    Parameters
    ----------
    root_dir : str or pathlib.Path
        Existing tracked directory whose current state should be recorded.
    action : str, optional
        Operation label stored in the metadata. The default is ``"update"``.

    Returns
    -------
    HistoryEntry
        Successful update entry containing a verified full snapshot and the
        added, deleted, modified and moved file paths.

    Raises
    ------
    FileNotFoundError
        If the root, history, metadata directory or latest snapshot is absent.
    NotADirectoryError
        If a required directory is a file, symbolic link or junction.
    ValueError
        If the root is inside a history, metadata is inconsistent, no
        successful entry exists or either snapshot fails verification.
    OSError
        If copying, comparing or storing the update fails.

    Notes
    -----
    The latest successful entry is selected by UTC timestamp and then entry
    identifier. Its snapshot is verified before use. A new snapshot is also
    verified before comparison with ``recursive=True`` and ``moved=True``.
    Failed operations are recorded on a best-effort basis and never become the
    baseline for a later update. Only the candidate snapshot created by a
    failed call is removed; previous metadata and snapshots are preserved.
    The tracked files are never modified.

    Examples
    --------
    >>> from tempfile import TemporaryDirectory
    >>> from arcane.history import create_history
    >>> with TemporaryDirectory() as folder:
    ...     root = Path(folder)
    ...     _ = create_history(root)
    ...     _ = (root / "notes.txt").write_text("hello", encoding="utf-8")
    ...     entry = update_history(root)
    ...     entry.changes["added"]
    ['notes.txt']
    """
    root = Path(root_dir)
    require_directory(root)
    root = root.resolve(strict=True)
    if any(part.casefold() == HISTORY_DIR for part in root.parts):
        raise ValueError(f"Cannot update history inside a history: {root}")

    history = root / HISTORY_DIR
    require_directory(history)
    candidate = None
    folders: list[str] = []
    hashes: dict[str, str] = {}
    files: list[str] = []
    changes = _empty_changes()

    try:
        previous = _latest_successful_entry(history, root)
        folders = previous.folders.copy()
        hashes = previous.hashes.copy()
        previous_snapshot = history / "snapshots" / previous.entry_id
        verify_snapshot(previous_snapshot, previous)

        entry_id = uuid4().hex
        candidate_path = history / "snapshots" / entry_id
        if candidate_path.exists():
            raise FileExistsError(f"Snapshot already exists: {candidate_path}")
        candidate = candidate_path
        folders, hashes = create_snapshot(root, candidate)
        entry = HistoryEntry(
            entry_id=entry_id,
            timestamp=datetime.now(timezone.utc),
            action=action,
            root_dir=root,
            folders=folders,
            files=files,
            status="success",
            changes=changes,
            hashes=hashes,
        )
        verify_snapshot(candidate, entry)
        comparison = compare_folders(
            previous_snapshot, candidate, recursive=True, moved=True
        )
        changes = _normalise_changes(comparison)
        files = _affected_files(changes)
        entry.files = files
        entry.changes = changes
        write_entry(history, entry)
        return entry
    except BaseException:
        if candidate is not None:
            shutil.rmtree(candidate, ignore_errors=True)
        _record_failure(history, root, action, folders, files, changes, hashes)
        raise

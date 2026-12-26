"""Initialize a directory history with a verified snapshot."""

import shutil
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from ._models import HistoryEntry
from ._storage import (
    HISTORY_DIR,
    create_snapshot,
    require_directory,
    verify_snapshot,
    write_entry,
)


def create_history(root_dir: str | Path) -> HistoryEntry:
    """Initialize a directory history and save its first snapshot.

    Parameters
    ----------
    root_dir : str or pathlib.Path
        Existing directory to track.

    Returns
    -------
    HistoryEntry
        Successful creation entry with the initial files, folders and hashes.

    Raises
    ------
    FileNotFoundError
        If the root directory does not exist.
    NotADirectoryError
        If the root is a file, symbolic link or junction.
    FileExistsError
        If the root already contains a history directory or a conflicting
        filesystem entry.
    ValueError
        If the root is inside a history, a tracked item is unsupported,
        or the snapshot fails verification.
    OSError
        If a filesystem operation fails.

    Notes
    -----
    The snapshot contains file contents and empty folders. All directories
    named ``.arcane_history`` are excluded. Metadata is written last to
    ``.arcane_history/entries/<id>.json`` and files are copied to
    ``.arcane_history/snapshots/<id>/``. Failed initialization removes
    the storage created by this call. Keep the tree stable during copying.

    Examples
    --------
    >>> from tempfile import TemporaryDirectory
    >>> with TemporaryDirectory() as folder:
    ...     _ = (Path(folder) / "notes.txt").write_text("hello", encoding="utf-8")
    ...     entry = create_history(folder)
    ...     print(entry.action, entry.status, entry.files)
    create success ['notes.txt']
    """
    root = Path(root_dir)
    require_directory(root)
    root = root.resolve(strict=True)
    if any(part.casefold() == HISTORY_DIR for part in root.parts):
        raise ValueError(f"Cannot initialize history inside a history: {root}")

    history = root / HISTORY_DIR
    history.mkdir(mode=0o700)
    try:
        entry_id = uuid4().hex
        snapshot = history / "snapshots" / entry_id
        folders, hashes = create_snapshot(root, snapshot)
        files = list(hashes)
        entry = HistoryEntry(
            entry_id=entry_id,
            timestamp=datetime.now(timezone.utc),
            action="create",
            root_dir=root,
            folders=folders,
            files=files,
            status="success",
            changes={"added": files.copy()},
            hashes=hashes,
        )
        verify_snapshot(snapshot, entry)
        write_entry(history, entry)
        return entry
    except BaseException:
        shutil.rmtree(history)
        raise

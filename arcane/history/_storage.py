"""Private JSON and snapshot storage for directory histories."""

import json
import shutil
import stat
from contextlib import suppress
from dataclasses import asdict
from datetime import datetime
from os import fsync
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from arcane.security import sha256

from ._models import HistoryEntry

HISTORY_DIR = ".arcane_history"


def _is_reparse_point(info) -> bool:
    """Identify Windows reparse points, including directory junctions."""
    return bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def require_directory(path: Path) -> None:
    """Require a real directory and reject links and junctions."""
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or _is_reparse_point(info):
        raise NotADirectoryError(f"Expected a regular directory: {path}")


def _entry_path(history: Path, entry_id: str) -> Path:
    """Build the metadata path for a canonical entry identifier."""
    if UUID(entry_id).hex != entry_id:
        raise ValueError(f"Invalid history entry ID: {entry_id}")
    return history / "entries" / f"{entry_id}.json"


def write_entry(history: Path, entry: HistoryEntry) -> None:
    """Publish a complete UTF-8 JSON entry without replacing an existing one.

    The temporary file lives alongside the entries. Creating the hard link
    publishes the finished file under its ID only if that name is still
    available and constitutes the operation's commit point. Temporary-file
    cleanup is best effort after success or failure; if removal fails, the
    temporary file may remain alongside the published entry.

    Raises
    ------
    FileExistsError
        If the entry ID already exists.
    OSError
        If writing, syncing or linking fails, including on filesystems
        without hard-link support. Temporary-file cleanup errors are ignored.
    """
    path = _entry_path(history, entry.entry_id)
    path.parent.mkdir(exist_ok=True)
    data = asdict(entry)
    data["timestamp"] = entry.timestamp.isoformat()
    data["root_dir"] = str(entry.root_dir)
    temporary = NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
    )
    try:
        with temporary:
            json.dump(data, temporary, indent=2, sort_keys=True)
            temporary.flush()
            fsync(temporary.fileno())
        path.hardlink_to(temporary.name)
    finally:
        with suppress(OSError):
            Path(temporary.name).unlink(missing_ok=True)


def read_entry(history: Path, entry_id: str) -> HistoryEntry:
    """Load an entry from its JSON metadata."""
    with _entry_path(history, entry_id).open(encoding="utf-8") as stream:
        data = json.load(stream)
    if data["entry_id"] != entry_id:
        raise ValueError(f"History entry ID mismatch: {entry_id}")
    data["timestamp"] = datetime.fromisoformat(data["timestamp"])
    data["root_dir"] = Path(data["root_dir"])
    return HistoryEntry(**data)


def _manifest(
    root: Path, destination: Path | None = None
) -> tuple[list[str], dict[str, str]]:
    """Collect folders and file hashes, optionally copying the source tree.

    Copying skips history directories at every depth. Verification inventories
    the entire snapshot so that unexpected files and folders are detected.
    """
    require_directory(root)
    folders = ["."]
    hashes = {}
    pending = [root]
    while pending:
        for path in pending.pop().iterdir():
            info = path.lstat()
            relative = path.relative_to(root)
            if _is_reparse_point(info):
                raise ValueError(f"Unsupported filesystem entry: {path}")
            if stat.S_ISDIR(info.st_mode):
                if destination is not None and path.name.casefold() == HISTORY_DIR:
                    continue
                folders.append(relative.as_posix())
                pending.append(path)
                if destination is not None:
                    (destination / relative).mkdir()
            elif stat.S_ISREG(info.st_mode):
                if destination is not None:
                    shutil.copyfile(path, destination / relative)
                hashes[relative.as_posix()] = sha256(path)
            else:
                raise ValueError(f"Unsupported filesystem entry: {path}")
    return sorted(folders), dict(sorted(hashes.items()))


def create_snapshot(root: Path, snapshot: Path) -> tuple[list[str], dict[str, str]]:
    """Copy a tracked tree and return the full folder and file hash manifest.

    The manifest covers every tracked item in the snapshot, including
    unchanged files and empty folders.
    """
    snapshot.mkdir(parents=True)
    return _manifest(root, destination=snapshot)


def verify_snapshot(snapshot: Path, entry: HistoryEntry) -> None:
    """Check all snapshot folders and file hashes against the full manifest.

    Raises
    ------
    ValueError
        If the snapshot differs from the recorded folders or hashes.
    """
    folders, hashes = _manifest(snapshot)
    if folders != entry.folders or hashes != entry.hashes:
        raise ValueError(f"Snapshot integrity check failed: {entry.entry_id}")

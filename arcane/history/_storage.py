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


def resolve_root(root_dir: str | Path) -> Path:
    """Reject links at the tracked root while resolving valid parent aliases."""
    root = Path(root_dir)
    require_directory(root)
    root = root.resolve(strict=True)
    if any(part.casefold() == HISTORY_DIR for part in root.parts):
        raise ValueError(f"Cannot track a directory inside a history: {root}")
    return root


def _require_history(history: Path) -> None:
    """Check the tracked root and its storage before accessing descendants."""
    require_directory(history.parent)
    require_directory(history)


def require_copy(path: Path) -> None:
    """Validate a snapshot or backup and its storage parents from the root."""
    _require_history(path.parent.parent)
    require_directory(path.parent)
    require_directory(path)


def discard_copy(path: Path) -> None:
    """Remove an owned copy only while its storage path remains safe."""
    with suppress(OSError):
        require_copy(path)
        shutil.rmtree(path)


def ensure_directory(path: Path) -> None:
    """Create a missing storage directory without following existing links."""
    try:
        require_directory(path)
    except FileNotFoundError:
        path.mkdir(mode=0o700)


def _entry_path(history: Path, entry_id: str) -> Path:
    """Build the metadata path for a canonical entry identifier."""
    if not isinstance(entry_id, str) or UUID(entry_id).hex != entry_id:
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
    _require_history(history)
    ensure_directory(path.parent)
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
        _require_history(history)
        require_directory(path.parent)
        if entry.status == "success":
            require_copy(history / "snapshots" / entry.entry_id)
        path.hardlink_to(temporary.name)
    finally:
        with suppress(OSError):
            _require_history(history)
            require_directory(path.parent)
            Path(temporary.name).unlink(missing_ok=True)


def read_entry(history: Path, entry_id: str) -> HistoryEntry:
    """Load an entry from its JSON metadata."""
    path = _entry_path(history, entry_id)
    _require_history(history)
    require_directory(path.parent)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or _is_reparse_point(info):
        raise ValueError(f"Expected a regular history entry: {path}")
    with path.open(encoding="utf-8") as stream:
        data = json.load(stream)
    if data["entry_id"] != entry_id:
        raise ValueError(f"History entry ID mismatch: {entry_id}")
    data["timestamp"] = datetime.fromisoformat(data["timestamp"])
    data["root_dir"] = Path(data["root_dir"])
    return HistoryEntry(**data)


def _manifest(
    root: Path, destination: Path | None = None, *, exclude_history: bool = False
) -> tuple[list[str], dict[str, str]]:
    """Collect folders and file hashes, optionally copying the source tree.

    Copying and live tree checks skip history directories at every depth.
    Snapshot verification inventories the entire snapshot so that unexpected
    files and folders are detected.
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
                if (destination is not None or exclude_history) and (
                    path.name.casefold() == HISTORY_DIR
                ):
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
    _require_history(snapshot.parent.parent)
    ensure_directory(snapshot.parent)
    snapshot.mkdir()
    try:
        return _manifest(root, destination=snapshot)
    except BaseException:
        discard_copy(snapshot)
        raise


def verify_snapshot(
    snapshot: Path, entry: HistoryEntry, *, exclude_history: bool = False
) -> None:
    """Check all snapshot folders and file hashes against the full manifest.

    Set exclude_history only for a live tree. Stored snapshots must match
    the manifest in full, including any unexpected history directories.

    Raises
    ------
    ValueError
        If the snapshot differs from the recorded folders or hashes.
    """
    folders, hashes = _manifest(snapshot, exclude_history=exclude_history)
    if folders != entry.folders or hashes != entry.hashes:
        raise ValueError(f"Snapshot integrity check failed: {entry.entry_id}")

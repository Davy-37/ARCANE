"""History entry metadata."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass
class HistoryEntry:
    """Describe one recorded operation and, when successful, its snapshot.

    The snapshot manifest consists of ``folders`` and ``hashes``. It describes
    the complete saved tree. The ``files`` and ``changes`` fields describe the
    operation that produced the entry.

    Attributes
    ----------
    entry_id : str
        Unique hexadecimal UUID shared by the metadata and snapshot.
    timestamp : datetime.datetime
        Time of the operation, expressed as an aware UTC datetime.
    action : str
        Operation that produced the entry.
    root_dir : pathlib.Path
        Absolute path of the tracked directory.
    folders : list of str
        All relative folder paths in the snapshot, sorted and including
        "." for the root and any empty directories.
    files : list of str
        Sorted relative paths of the files affected by the operation.
        A removed file can appear here even though it has no snapshot hash.
    status : str
        Outcome of the operation.
    changes : dict
        Changes grouped by kind. The initial entry records all tracked
        files under "added" because it establishes the baseline.
    hashes : dict of str to str
        SHA-256 digests keyed by relative path for every file in the
        snapshot, including files whose contents are unchanged.

    target_entry_id : str or None
        Requested entry identifier for a restoration, if available.
    error : str or None
        Description of a restoration failure, if recorded.

    Notes
    -----
    Relative paths use forward slashes on every platform.
    Entries whose status is ``"failure"`` are audit records and do not
    publish a restorable snapshot under their identifier.
    """

    entry_id: str
    timestamp: datetime
    action: str
    root_dir: Path
    folders: list[str]
    files: list[str]
    status: str
    changes: dict[str, list[str] | list[list[str]]]
    hashes: dict[str, str]
    target_entry_id: str | None = None
    error: str | None = None

# ARCANE

![License](https://img.shields.io/badge/license-MIT-green)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Status](https://img.shields.io/badge/status-in%20development-orange)

A Python library to analyze, compare, search, secure, visualize,
and version files and folders.
It only relies on the standard library.

> **Status:** early development. Analysis, comparison, history,
> search, security, and visualization features are available;
> the API may still change.

## Features

The library is organized in submodules.

| Submodule | Purpose | Status |
|---|---|---|
| `arcane.analysis` | Classify files into folders by extension, size or date | Available |
| `arcane.comparison` | Detect added, deleted, modified and moved files between folders | Available |
| `arcane.history` | Record verified snapshots and restore historical directory versions | Available |
| `arcane.search` | Search files by extension or text content | Available |
| `arcane.security` | Calculate SHA-256 hashes and verify file integrity | Available |
| `arcane.visualization` | Visualize directory trees and export SVG images | Available |

### Analysis

#### File classification

`File_classify` copies files into one folder per category. The originals are
never modified, and file metadata is kept.

| Criterion | Category | Example |
|---|---|---|
| `"extension"` | Lowercase extension, or `sans_extension` | `pdf`, `jpg` |
| `"size"` | Size range (1 KB = 1024 bytes, upper bounds included) | `minuscule` up to 10 KB, `petit` up to 100 KB, `moyen` up to 1 MB, `grand` up to 16 MB, `énorme` up to 128 MB, `gigantesque` above; `vide` for an empty file |
| `"date"` | Modification month in UTC | `2024-03` |

- A different file with the same name is renamed with a numeric suffix
  (`report_1.pdf`). An identical file is skipped.
- A problem on one file (missing file, permission error) is reported in the
  result and does not stop the others.
- An unknown criterion raises `ValueError` before anything is touched.

### Comparison

The `arcane.comparison` module provides functions to compare two folders
and detect added, deleted, modified and moved files.

| Function | Description |
|---|---|
| `find_added_files()` | Identify files present in the new folder but not in the old folder |
| `find_deleted_files()` | Identify files present in the old folder but not in the new folder |
| `find_modified_files()` | Identify files with the same relative path but different contents using SHA-256 |
| `find_moved_files()` | Identify files with different relative paths but identical contents using SHA-256 |
| `compare_folders()` | Combine the four comparison operations |

- All comparison functions support the optional `recursive` parameter.
- By default, only files directly contained in the folders are compared,
  except for `find_moved_files()`, which is recursive by default.
- When `recursive=True`, files in nested subdirectories are also compared.
- Relative paths are used to distinguish files with identical names
  in different subdirectories.
- Added, deleted and modified files are returned as alphabetically sorted
  lists of relative file paths.
- Moved files are returned as sorted lists of tuples containing the original
  and new relative paths.
- Only unambiguous SHA-256 matches between added and deleted files
  are reported as moves.
- `compare_folders()` returns a dictionary containing the selected
  comparison results.
- Comparisons can be enabled or disabled using the `added`, `deleted`,
  `modified` and `moved` parameters. Disabled comparisons are omitted
  from the result.
- Detected moves are excluded from added and deleted files when
  `moved=True`.
- All functions support the optional `display` parameter, which is
  disabled by default.
- Invalid folder paths raise `FileNotFoundError` or `NotADirectoryError`.

**Example:**

```python
from arcane.comparison import (
    find_added_files,
    find_deleted_files,
    find_modified_files,
    find_moved_files,
    compare_folders,
)

old_folder = "old"
new_folder = "new"

# Individual comparisons
added_files = find_added_files(old_folder, new_folder)
deleted_files = find_deleted_files(old_folder, new_folder)
modified_files = find_modified_files(old_folder, new_folder)
moved_files = find_moved_files(old_folder, new_folder)

# Compare all differences
result = compare_folders(old_folder, new_folder, display=True)

# Compare only added and modified files
partial_result = compare_folders(
    old_folder, new_folder, deleted=False, moved=False
)

# Detect added files recursively
recursive_added = find_added_files(old_folder, new_folder, recursive=True)

# Compare folders recursively
recursive_result = compare_folders(old_folder, new_folder, recursive=True)
```
For example, a complete comparison may return:

```python
{
    "added": ["new.txt"],
    "deleted": ["removed.txt"],
    "modified": ["document.txt"],
    "moved": [("report.txt", "renamed_report.txt")],
}
```
Relative paths use forward slashes (`/`) across operating systems.

When `recursive=True`, a comparison may return:

```python
{
    "added": ["documents/new.txt"],
    "deleted": ["archives/removed.txt"],
    "modified": ["documents/reports/document.txt"],
    "moved": [
        ("images/photo.jpg", "backup/photo.jpg"),
        ("report.txt", "archives/report.txt"),
    ],
}
```

When `display=True`, differences are displayed using the following symbols:

- `+`: added file
- `-`: deleted file
- `~`: modified file
- `>`: moved file, displayed as `original_path -> new_path`

### History

The `arcane.history` module records complete, verified versions of a directory
and can restore an earlier version. Each successful operation returns a
`HistoryEntry`.

> **Warning:** `revert_history()` modifies the live directory. It can delete
> unrecorded files and empty folders, replace modified files, and move the tree
> back to an older layout. Confirm the target entry and keep an independent
> backup of important data before restoration.

| Public API | Description |
|---|---|
| `HistoryEntry` | Metadata and the complete folder/hash manifest for one operation |
| `create_history(root_dir)` | Initialize storage and publish the first verified snapshot |
| `update_history(root_dir, *, action="update")` | Compare the live tree with the latest successful entry and publish a new snapshot |
| `revert_history(root_dir, entry_id)` | Restore a successful entry and publish the restored state as a new entry |

`HistoryEntry` exposes these fields:

| Field | Meaning |
|---|---|
| `entry_id` | Unique lowercase hexadecimal UUID; successful entries use it for both metadata and the snapshot |
| `timestamp` | Aware UTC time of the operation |
| `action` | Operation label: `create`, `update`, `revert`, or a custom update label |
| `root_dir` | Absolute tracked directory path |
| `folders` | Sorted relative folder manifest, including `.` and empty folders |
| `files` | Sorted paths affected by the operation |
| `status` | `success` for a restorable entry or `failure` for an audit record |
| `changes` | Paths grouped under `added`, `deleted`, `modified`, and `moved` |
| `hashes` | SHA-256 digests for the operation's complete file manifest; on success, they match the stored snapshot |
| `target_entry_id` | Entry requested by a restoration, when applicable |
| `error` | Restoration error recorded for a failed attempt, when available |

The following example creates two versions, restores the first one, and then
records a new update from the restored state:

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from arcane.history import create_history, revert_history, update_history

with TemporaryDirectory() as folder:
    root = Path(folder)
    notes = root / "notes.txt"
    notes.write_text("version one", encoding="utf-8")

    created = create_history(root)

    notes.write_text("version two", encoding="utf-8")
    (root / "new.txt").write_text("new file", encoding="utf-8")
    updated = update_history(root)
    assert updated.changes == {
        "added": ["new.txt"],
        "deleted": [],
        "modified": ["notes.txt"],
        "moved": [],
    }

    restored = revert_history(root, created.entry_id)
    assert restored.target_entry_id == created.entry_id
    assert notes.read_text(encoding="utf-8") == "version one"
    assert not (root / "new.txt").exists()

    notes.write_text("version three", encoding="utf-8")
    following = update_history(root)
    assert following.changes["modified"] == ["notes.txt"]
```

#### Storage and integrity

History data is stored inside the tracked root:

```text
.arcane_history/
├── entries/<entry_id>.json
├── snapshots/<entry_id>/
└── backups/<operation_id>/
```

- An entry JSON file records the operation and full manifest. Each successful
  entry has a matching snapshot: a complete content copy that includes nested
  and empty directories. Failure entries are audit records without restorable
  snapshots.
- Every file is verified against its SHA-256 digest before a stored snapshot is
  used. Restoration also verifies the backup, target copy, and final live tree.
- Existing entries and snapshots are never rewritten by later updates or
  restorations. A restoration creates a new successful entry and snapshot.
- Directories named `.arcane_history` are excluded at every tracked depth and
  preserved during restoration. An ordinary file with that exact name is still
  tracked. The root-level name is reserved for ARCANE storage.

#### Failure recovery and limitations

Updates publish metadata only after the new snapshot has been copied and
verified. A failed update removes only its candidate snapshot and records a
best-effort failure entry. Temporary metadata cleanup happens after publication,
so a stale `.tmp` file does not invalidate an already published entry.

Before changing live files, restoration creates and verifies a backup that
includes unrecorded changes. If restoration or metadata publication fails,
ARCANE attempts to recover that exact pre-operation state. The backup is kept
under `backups/<operation_id>` after failure for inspection or manual recovery;
if both restoration and recovery fail, `RuntimeError` reports its location.

Known limitations:

- Operations are not locked or atomic for the whole tree. Keep the live tree
  and `.arcane_history` storage unchanged while a call is running.
- Only regular files and directories are supported. Symbolic links, junctions,
  reparse points, and other special filesystem entries are rejected.
- Restoration does not preserve timestamps, permissions, ownership, or hard
  link relationships.
- Snapshots are full copies, storage grows with every successful operation,
  and there is no pruning API.
- Metadata publication requires a filesystem with hard-link support.
- A preserved nested `.arcane_history` directory can prevent restoration from
  removing its parent; ARCANE then rolls back and retains the backup.

### Search

The `arcane.search` module provides functions to search files by extension
or by literal words and phrases in their contents.

| Function | Description |
|---|---|
| `by_extension()` | Find files matching one or more extensions |
| `contains_word()` | Check whether a text file contains a keyword |
| `find_lines()` | Return matching line numbers and contents |
| `count_occurrences()` | Count non-overlapping occurrences |
| `get_context()` | Return matching lines and their surrounding context |
| `search_word()` | Find files containing a keyword, with optional extension filtering |

#### Search by extension

`by_extension()` finds files matching one or more extensions in a directory.

| Parameter | Type | Description |
|---|---|---|
| `root_dir` | `str` or `Path` | Starting directory path |
| `extensions` | `str` or `list[str]` | Target file extension(s) |
| `recursive` | `bool` | Include subdirectories (default: `True`) |

The function returns a list of `Path` objects representing matching files.

- Extensions can be provided with or without a leading dot.
- Multiple extensions can be searched at the same time.
- Extension matching is case-sensitive.
- Directory searches are recursive by default.
- Only files are returned, not directories.
- An empty list is returned if the root path is not a directory
  or no files match.

**Example:**

```python
from arcane.search import by_extension

# Search for a single extension
text_files = by_extension("documents", ".txt")

# Search for multiple extensions
files = by_extension("documents", ["txt", ".pdf", "csv"])

# Search without including subdirectories
local_files = by_extension("documents", "txt", recursive=False)

print(files)
```

#### Search by word

Text searches are case-insensitive by default and support `whole_word=True`
for word-boundary matching. Files are read line by line as UTF-8, ignoring
invalid bytes. This is a plain-text search, not a PDF or Office document parser.

Blank keywords raise `ValueError`; non-string keywords raise `TypeError`.
Invalid directories return an empty list and file access errors are propagated.

Keyword searches only include direct files by default; use `recursive=True`
to include subdirectories. Matching paths are returned in sorted order.

Use `display=True` to print paths, with optional `show_occurrences=True`
and `show_lines=True` for details.

**Example:**

```python
from arcane.search import count_occurrences, find_lines, search_word

files = search_word("documents", "python", extensions=["txt", "md"])

for file in files:
    print(file, count_occurrences(file, "python"))
    print(find_lines(file, "python"))

# Display detailed results, including subdirectories
search_word(
    "documents",
    "python",
    recursive=True,
    display=True,
    show_occurrences=True,
    show_lines=True,
)
```

### Security

The `arcane.security` module provides functions to calculate SHA-256 hashes and detect file modifications by comparing a file's current hash with a reference hash.

- `sha256(path_file)`: Returns the SHA-256 hash of a file as a hexadecimal string.
- `verify_file_integrity(path_file, original_sha256)`: Returns `True` if the file has been modified and `False` if the hashes match.

Files are read in chunks to support large files without loading their entire contents into memory.

Invalid file paths raise appropriate exceptions, such as `FileNotFoundError` or `IsADirectoryError`.

### Visualization

The `arcane.visualization` module provides `visualize_tree()` to export a
directory hierarchy as an SVG graph, with files and directories represented
as distinct nodes connected by parent-child edges.

| Parameter | Type | Description |
|---|---|---|
| `folder_path` | `str` or `Path` | Root directory |
| `output_path` | `str` or `Path` | SVG destination (default: `directory_tree.svg`) |
| `show_size` | `bool` | Display file sizes and total directory sizes in bytes (default: `False`) |
| `show_type` | `bool` | Display directory types and file extensions (default: `False`) |
| `show_file_count` | `bool` | Display the total file count of each directory subtree (default: `False`) |
| `max_depth` | `int` or `None` | Maximum displayed depth, with the root at depth zero (default: `None`) |
| `show_files` | `bool` | Display files as well as directories (default: `True`) |

- The function returns the path of the generated SVG file.
- Empty directories are represented by a node. Invalid directories raise
  `FileNotFoundError` or `NotADirectoryError`.
- Directory statistics include all descendants, even when the displayed depth
  is limited or files are hidden with `show_files=False`.
- Symbolic links and special filesystem entries are ignored during directory traversal.
- An existing destination SVG inside the directory is excluded from the graph.
- The output parent directory must exist.
- An existing regular destination file is overwritten.
- Symbolic links are rejected as output destinations with a `ValueError`
  to prevent unintended data loss.
- No external libraries are required.

**Example:**

```python
from arcane.visualization import visualize_tree

svg = visualize_tree(
    "documents",
    output_path="directory_tree.svg",
    show_size=True,
    show_type=True,
    show_file_count=True,
    max_depth=3,
)
print(svg)

# Show only directories while keeping file statistics
visualize_tree(
    "documents",
    "folders.svg",
    show_files=False,
    show_size=True,
    show_file_count=True,
)
```

Open the generated SVG in a web browser or vector image viewer.

## Installation

Install from PyPI:

```bash
pip install arcane-filetools
```

Alternatively, install directly from the repository:

```bash
pip install git+https://github.com/Davy-37/ARCANE.git
```

For development:

```bash
git clone https://github.com/Davy-37/ARCANE.git
cd ARCANE
pip install -e ".[dev]"
pre-commit install
```

Python 3.10 or newer is required.

## Usage

The following examples demonstrate how to use the main features of ARCANE.

### File classification

Organize files into folders according to their extension, size or date.

```python
from pathlib import Path

from arcane.analysis import File_classify

files = [path for path in Path("downloads").iterdir() if path.is_file()]
result = File_classify(files, "extension", Path("sorted"))

for entry in result.copied:
    print(entry.source.name, "->", entry.destination)
print(f"{len(result.skipped)} skipped, {len(result.failed)} failed")
```

With `budget.csv`, `Photo.JPG` and `README` in `downloads/`, the files end up
in `sorted/csv/`, `sorted/jpg/` and `sorted/sans_extension/`.

The result is a `ClassifyResult` with three lists:

- `copied`: entries with `source` and `destination`
- `skipped`: files already present at the destination
- `failed`: entries with `path` and `reason`

The classifiers `by_extension`, `by_size` and `by_date` are also available on
their own, each taking a `Path` and returning the category name.

### Duplicate file detection

Detect, display and optionally remove duplicate files in a folder.

```python
from arcane.analysis import duplicates

# Detect duplicate files
result = duplicates("downloads")
print(result)

# Detect and display duplicate files
duplicates("downloads", display=True)

# Detect, display and remove duplicate files
duplicates("downloads", delete=True, display=True)
```

For example, if `file1.txt` and `file2.txt` have identical contents,
the result is:

```python
[["file1.txt", "file2.txt"]]
```

When `delete=True`, `file1.txt` is kept and `file2.txt` is removed.

> **Warning:** By default, no files are deleted. Use `delete=True` with
> caution, as duplicate files are permanently removed.

### File integrity verification

Calculate the SHA-256 hash of a file and verify whether its contents
have been modified.

```python
from arcane.security import sha256, verify_file_integrity

file_path = "document.txt"

# Calculate the original hash
original_hash = sha256(file_path)
print(original_hash)

# Verify the file's integrity later
is_modified = verify_file_integrity(file_path, original_hash)

if is_modified:
    print("The file has been modified.")
else:
    print("The file has not been modified.")
```

The original hash can be stored as a reference for future integrity checks.

## Contributing

Contributions, bug reports, and suggestions are welcome. `main` is protected:
every change goes through a pull request linked to an issue. See
[CONTRIBUTING.md](https://github.com/Davy-37/ARCANE/blob/main/CONTRIBUTING.md) for the workflow.

## License

Distributed under the MIT License. See [LICENSE](https://github.com/Davy-37/ARCANE/blob/main/LICENSE) for details.

## Authors

- Davy Nziengui
- Emilie Théotime
- Jean Novello

# Changelog

All notable changes to this project are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/) and the
project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.2.0] - 2027-01-01

### Added
- The `arcane.history` module with `create_history()`, `update_history()`,
  `revert_history()` and the `HistoryEntry` class to track directory changes,
  store verified snapshots and restore previous directory states.
- End-to-end coverage and user documentation for the `arcane.history` public
  API, including verified create, update and restoration workflows, snapshot
  preservation, failure recovery and filesystem limitations.
- `visualize_tree()` in `arcane.visualization` to export directory trees as SVG
  graphs, with optional file sizes, types, subtree statistics, maximum depth
  and a directory-only display option.
- Optional recursive folder comparison through the `recursive` parameter
  in all comparison functions, using relative file paths while preserving
  the default non-recursive behavior for added, deleted and modified
  file detection and global folder comparison.
- `find_moved_files()` to detect moved or renamed files using SHA-256
  hashes, with recursive comparison enabled by default, sorted relative
  path pairs, optional display and handling of ambiguous duplicate matches.

### Changed
- `compare_folders()` now includes moved file detection by default and
  excludes detected moves from added and deleted results. The new
  `moved` parameter allows this behavior to be disabled.

## [0.1.0] - 2026-12-09

### Added
- The `arcane` package, with `arcane.__version__` read from the package
  metadata, and the `analysis`, `comparison`, `search` and `security`
  submodules, each with its own `tests/` folder.
- `File_classify()` to copy files into category folders by extension, size or
  modification month, with the `by_extension()`, `by_size()`, `by_date()` and
  `resolve_destination()` helpers and the `ClassifyResult`, `CopiedEntry` and
  `FailedEntry` result types.
- `duplicates()` to detect files with identical SHA-256 hashes in a folder,
  display duplicate groups, and optionally remove duplicates while keeping one
  copy of each file.
- `find_added_files()`, `find_deleted_files()`, `find_modified_files()`
  and `compare_folders()` to detect added, deleted and modified files
  between directories.
- `sha256()` to compute the SHA-256 hash of a file, and
  `verify_file_integrity()` to check whether a file was modified.
- `arcane.search.by_extension()` to find files matching one or more extensions
  in a directory, with optional recursive search.
- `contains_word()`, `find_lines()`, `count_occurrences()`, `get_context()`
  and `search_word()` to search text files by keyword, with case and
  whole-word options, contextual lines, sorted results, optional extension
  filtering, opt-in recursion, and customizable result display.
- Pre-commit with Black, Ruff and file checks.
- Issue and pull request templates, and a contributing guide.
- A README describing the features, the installation and a usage example.

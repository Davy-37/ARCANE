"""Shared file change reporting for snapshots."""

from pathlib import Path

from arcane.comparison import compare_folders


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
    """Collect every original and destination path affected by an operation."""
    files = set(changes["added"])
    files.update(changes["deleted"])
    files.update(changes["modified"])
    for old, new in changes["moved"]:
        files.add(old)
        files.add(new)
    return sorted(files)


def compare_snapshots(
    before: Path, after: Path
) -> tuple[dict[str, list[str] | list[list[str]]], list[str]]:
    """Compare two verified trees, including moves, in operation order."""
    comparison = compare_folders(before, after, recursive=True, moved=True)
    changes = _normalise_changes(comparison)
    return changes, _affected_files(changes)

"""Search for keywords in files within a directory."""

from pathlib import Path
from typing import List, Optional, Union

from ._build_pattern import _build_pattern
from ._count_occurrences import count_occurrences
from ._extension import by_extension
from ._find_lines import find_lines


def search_word(
    folder_path: Union[str, Path],
    keyword: str,
    extensions: Optional[Union[str, List[str]]] = None,
    recursive: bool = False,
    ignore_case: bool = True,
    whole_word: bool = False,
    display: bool = False,
    show_occurrences: bool = False,
    show_lines: bool = False,
) -> List[Path]:
    """
    Find files containing a keyword in a directory.

    Parameters
    ----------
    folder_path : Union[str, Path]
        Directory to search.
    keyword : str
        Literal word or phrase to search for.
    extensions : Optional[Union[str, List[str]]]
        Extensions to filter by, or None to search all files.
        An empty extension filter also searches all files.
    recursive : bool
        Whether to include nested directories (default: False).
    ignore_case : bool
        Whether to ignore case.
    whole_word : bool
        Whether to require word boundaries.
    display : bool
        Whether to print matching file paths (default: False).
    show_occurrences : bool
        Print occurrence counts when display is True.
    show_lines : bool
        Print matching line numbers and text when display is True.

    Returns
    -------
    List[Path]
        Sorted paths of matching files, or an empty list for an invalid directory.

    Raises
    ------
    TypeError
        If the keyword is not a string.
    ValueError
        If the keyword is blank.
    OSError
        If a candidate file cannot be opened or read.
    """
    pattern = _build_pattern(keyword, ignore_case, whole_word)
    root = Path(folder_path)
    if not root.is_dir():
        return []

    if extensions:
        files = by_extension(root, extensions, recursive=recursive)
    else:
        entries = root.rglob("*") if recursive else root.iterdir()
        files = [entry for entry in entries if entry.is_file()]

    matching_files = []
    for path in files:
        with path.open(encoding="utf-8", errors="ignore") as file:
            if any(pattern.search(line) for line in file):
                matching_files.append(path)

    if display:
        for path in sorted(matching_files):
            print(path)
            if show_occurrences:
                occurrences = count_occurrences(path, keyword, ignore_case, whole_word)
                print(f"Occurrences: {occurrences}")
            if show_lines:
                for number, line in find_lines(path, keyword, ignore_case, whole_word):
                    print(f"{number}: {line}")

    return sorted(matching_files)

from pathlib import Path

from ._find_added_files import find_added_files
from ._find_deleted_files import find_deleted_files
from ._find_modified_files import find_modified_files
from ._find_moved_files import find_moved_files


def compare_folders(
    path_old_folder,
    path_new_folder,
    added=True,
    deleted=True,
    modified=True,
    display=False,
    recursive=False,
    moved=True,
):
    """
    Compare two folders and return the selected differences.

    By default, only files directly contained in the folders are compared.
    If recursive is True, files in subdirectories are also compared.
    Modified and moved files are detected using SHA-256 hashes.
    Detected moves are excluded from added and deleted files.

    Parameters
    ----------
    path_old_folder : str or pathlib.Path
        Path to the old folder.
    path_new_folder : str or pathlib.Path
        Path to the new folder.
    added : bool, optional
        If True, detect added files.
        Default is True.
    deleted : bool, optional
        If True, detect deleted files.
        Default is True.
    modified : bool, optional
        If True, detect modified files.
        Default is True.
    display : bool, optional
        If True, display the selected differences.
        Default is False.
    recursive : bool, optional
        If True, include files located in subdirectories.
        Default is False.
    moved : bool, optional
        If True, detect moved files and exclude them from
        added and deleted files.
        Default is True.

    Returns
    -------
    dict
        Comparison results with the keys "added", "deleted",
        "modified", and "moved", depending on the selected comparisons.
        Added, deleted and modified files are returned as sorted
        lists of relative paths.
        Moved files are returned as sorted lists of tuples containing
        the original and new relative paths.
        Disabled comparisons are omitted.

    Raises
    ------
    FileNotFoundError
        If either folder does not exist.
    NotADirectoryError
        If either path is not a directory.
    """
    old_folder = Path(path_old_folder)
    new_folder = Path(path_new_folder)

    for folder in (old_folder, new_folder):
        if not folder.exists():
            raise FileNotFoundError(f"Folder does not exist: {folder}")

        if not folder.is_dir():
            raise NotADirectoryError(f"Path is not a directory: {folder}")

    result = {}

    moved_old = set()
    moved_new = set()

    if moved:
        result_moved = find_moved_files(
            path_old_folder, path_new_folder, display, recursive
        )
        result["moved"] = result_moved

        moved_old = {old_file for old_file, new_file in result_moved}
        moved_new = {new_file for old_file, new_file in result_moved}

    if added:
        result_added = find_added_files(
            path_old_folder, path_new_folder, False, recursive
        )

        result["added"] = [file for file in result_added if file not in moved_new]

        if display:
            for file in result["added"]:
                print("+", file)

    if deleted:
        result_deleted = find_deleted_files(
            path_old_folder, path_new_folder, False, recursive
        )
        result["deleted"] = [file for file in result_deleted if file not in moved_old]

        if display:
            for file in result["deleted"]:
                print("-", file)

    if modified:
        result_modified = find_modified_files(
            path_old_folder, path_new_folder, display, recursive
        )
        result["modified"] = result_modified

    return result

from pathlib import Path

from arcane.security import sha256

from ._find_added_files import find_added_files
from ._find_deleted_files import find_deleted_files


def find_moved_files(path_old_folder, path_new_folder, display=False, recursive=True):
    """
    Identify files moved between two folders using SHA-256 hashes.

    Only unambiguous matches between added and deleted files
    with identical contents are reported.
    By default, files in subdirectories are included.

    Parameters
    ----------
    path_old_folder : str or pathlib.Path
        Path to the old folder.
    path_new_folder : str or pathlib.Path
        Path to the new folder.
    display : bool, optional
        If True, display the moved files.
        Default is False.
    recursive : bool, optional
        If True, include files located in subdirectories.
        Default is True.

    Returns
    -------
    list of tuple of str
        Pairs of original and new relative paths, sorted
        alphabetically by original path.

    Raises
    ------
    FileNotFoundError
        If either folder does not exist.
    NotADirectoryError
        If either path is not a directory.
    """
    old_folder = Path(path_old_folder)
    new_folder = Path(path_new_folder)

    added_files = find_added_files(old_folder, new_folder, recursive=recursive)

    deleted_files = find_deleted_files(old_folder, new_folder, recursive=recursive)

    deleted_hashes = {}

    for file in deleted_files:
        file_hash = sha256(old_folder / file)
        deleted_hashes.setdefault(file_hash, []).append(file)

    added_hashes = {}

    for file in added_files:
        file_hash = sha256(new_folder / file)
        added_hashes.setdefault(file_hash, []).append(file)

    common_hashes = deleted_hashes.keys() & added_hashes.keys()

    result = []

    for file_hash in common_hashes:
        old_files = deleted_hashes[file_hash]
        new_files = added_hashes[file_hash]

        if len(old_files) == 1 and len(new_files) == 1:
            result.append((old_files[0], new_files[0]))

    sort_result = sorted(result)

    if display:
        for old_file, new_file in sort_result:
            print(f"> {old_file} -> {new_file}")

    return sort_result

import pytest

from arcane.comparison import compare_folders


@pytest.fixture
def folders(tmp_path):
    old_folder = tmp_path / "old"
    new_folder = tmp_path / "new"

    old_folder.mkdir()
    new_folder.mkdir()

    return old_folder, new_folder


def create_differences(old_folder, new_folder):
    (old_folder / "deleted.txt").write_text("Deleted content")
    (new_folder / "added.txt").write_text("Added content")

    (old_folder / "modified.txt").write_text("Hello")
    (new_folder / "modified.txt").write_text("World")

    (old_folder / "unchanged.txt").write_text("Unchanged")
    (new_folder / "unchanged.txt").write_text("Unchanged")

    (old_folder / "moved.txt").write_text("Moved content")
    (new_folder / "renamed.txt").write_text("Moved content")


def test_compare_folders(folders):
    old_folder, new_folder = folders
    create_differences(old_folder, new_folder)

    result = compare_folders(old_folder, new_folder)

    assert result == {
        "added": ["added.txt"],
        "deleted": ["deleted.txt"],
        "modified": ["modified.txt"],
        "moved": [("moved.txt", "renamed.txt")],
    }


def test_no_differences(folders):
    old_folder, new_folder = folders

    (old_folder / "file1.txt").write_text("Hello")
    (new_folder / "file1.txt").write_text("Hello")

    result = compare_folders(old_folder, new_folder)

    assert result == {
        "added": [],
        "deleted": [],
        "modified": [],
        "moved": [],
    }


def test_empty_folders(folders):
    old_folder, new_folder = folders

    assert compare_folders(old_folder, new_folder) == {
        "added": [],
        "deleted": [],
        "modified": [],
        "moved": [],
    }


@pytest.mark.parametrize(
    "added, deleted, modified, moved, expected",
    [
        (
            True,
            False,
            False,
            False,
            {"added": ["added.txt", "renamed.txt"]},
        ),
        (
            False,
            True,
            False,
            False,
            {"deleted": ["deleted.txt", "moved.txt"]},
        ),
        (
            False,
            False,
            True,
            False,
            {"modified": ["modified.txt"]},
        ),
        (
            False,
            False,
            False,
            True,
            {"moved": [("moved.txt", "renamed.txt")]},
        ),
        (
            False,
            False,
            False,
            False,
            {},
        ),
    ],
)
def test_selected_comparisons(folders, added, deleted, modified, moved, expected):
    old_folder, new_folder = folders
    create_differences(old_folder, new_folder)

    result = compare_folders(
        old_folder,
        new_folder,
        added=added,
        deleted=deleted,
        modified=modified,
        moved=moved,
    )

    assert result == expected


def test_moved_disabled(folders):
    old_folder, new_folder = folders
    create_differences(old_folder, new_folder)

    result = compare_folders(old_folder, new_folder, moved=False)

    assert result == {
        "added": ["added.txt", "renamed.txt"],
        "deleted": ["deleted.txt", "moved.txt"],
        "modified": ["modified.txt"],
    }


def test_display(folders, capsys):
    old_folder, new_folder = folders
    create_differences(old_folder, new_folder)

    result = compare_folders(old_folder, new_folder, display=True)

    assert result == {
        "added": ["added.txt"],
        "deleted": ["deleted.txt"],
        "modified": ["modified.txt"],
        "moved": [("moved.txt", "renamed.txt")],
    }

    captured = capsys.readouterr()

    assert "+ added.txt" in captured.out
    assert "- deleted.txt" in captured.out
    assert "~ modified.txt" in captured.out
    assert "> moved.txt -> renamed.txt" in captured.out

    assert "+ renamed.txt" not in captured.out
    assert "- moved.txt" not in captured.out


def test_no_display(folders, capsys):
    old_folder, new_folder = folders
    create_differences(old_folder, new_folder)

    result = compare_folders(old_folder, new_folder)

    assert result == {
        "added": ["added.txt"],
        "deleted": ["deleted.txt"],
        "modified": ["modified.txt"],
        "moved": [("moved.txt", "renamed.txt")],
    }

    captured = capsys.readouterr()

    assert captured.out == ""


def test_old_folder_not_found(tmp_path):
    old_folder = tmp_path / "old"
    new_folder = tmp_path / "new"
    new_folder.mkdir()

    with pytest.raises(FileNotFoundError):
        compare_folders(old_folder, new_folder)


def test_new_folder_not_found(tmp_path):
    old_folder = tmp_path / "old"
    new_folder = tmp_path / "new"
    old_folder.mkdir()

    with pytest.raises(FileNotFoundError):
        compare_folders(old_folder, new_folder)


def test_old_folder_not_a_directory(tmp_path):
    old_folder = tmp_path / "old.txt"
    new_folder = tmp_path / "new"

    old_folder.write_text("Hello")
    new_folder.mkdir()

    with pytest.raises(NotADirectoryError):
        compare_folders(old_folder, new_folder)


def test_new_folder_not_a_directory(tmp_path):
    old_folder = tmp_path / "old"
    new_folder = tmp_path / "new.txt"

    old_folder.mkdir()
    new_folder.write_text("Hello")

    with pytest.raises(NotADirectoryError):
        compare_folders(old_folder, new_folder)


def test_invalid_folder_all_disabled(tmp_path):
    old_folder = tmp_path / "old"
    new_folder = tmp_path / "new"
    new_folder.mkdir()

    with pytest.raises(FileNotFoundError):
        compare_folders(
            old_folder,
            new_folder,
            added=False,
            deleted=False,
            modified=False,
            moved=False,
        )


def test_recursive_compare_folders(folders):
    old_folder, new_folder = folders

    (old_folder / "sub" / "nested").mkdir(parents=True)
    (new_folder / "sub" / "nested").mkdir(parents=True)

    (old_folder / "sub" / "deleted.txt").write_text("Deleted content")
    (new_folder / "sub" / "added.txt").write_text("Added content")

    (old_folder / "sub" / "nested" / "modified.txt").write_text("Hello")
    (new_folder / "sub" / "nested" / "modified.txt").write_text("World")

    (old_folder / "sub" / "unchanged.txt").write_text("Unchanged")
    (new_folder / "sub" / "unchanged.txt").write_text("Unchanged")

    (old_folder / "moved.txt").write_text("Moved content")
    (new_folder / "sub" / "moved.txt").write_text("Moved content")

    result = compare_folders(old_folder, new_folder, recursive=True)

    assert result == {
        "added": ["sub/added.txt"],
        "deleted": ["sub/deleted.txt"],
        "modified": ["sub/nested/modified.txt"],
        "moved": [("moved.txt", "sub/moved.txt")],
    }


def test_ignore_subdirectories(folders):
    old_folder, new_folder = folders

    (old_folder / "sub").mkdir()
    (new_folder / "sub").mkdir()

    create_differences(old_folder / "sub", new_folder / "sub")

    result = compare_folders(old_folder, new_folder)

    assert result == {
        "added": [],
        "deleted": [],
        "modified": [],
        "moved": [],
    }


def test_recursive_selected_comparisons(folders):
    old_folder, new_folder = folders

    (old_folder / "sub").mkdir()
    (new_folder / "sub").mkdir()

    create_differences(old_folder / "sub", new_folder / "sub")

    result = compare_folders(
        old_folder,
        new_folder,
        added=True,
        deleted=False,
        modified=True,
        recursive=True,
        moved=True,
    )

    assert result == {
        "added": ["sub/added.txt"],
        "modified": ["sub/modified.txt"],
        "moved": [("sub/moved.txt", "sub/renamed.txt")],
    }


def test_recursive_empty_folders(folders):
    old_folder, new_folder = folders

    result = compare_folders(old_folder, new_folder, recursive=True)

    assert result == {
        "added": [],
        "deleted": [],
        "modified": [],
        "moved": [],
    }


def test_recursive_identical_filenames(folders):
    old_folder, new_folder = folders

    (old_folder / "sub1").mkdir()
    (old_folder / "sub2").mkdir()

    (new_folder / "sub2").mkdir()
    (new_folder / "sub3").mkdir()

    (old_folder / "sub1" / "file1.txt").write_text("Hello")
    (old_folder / "sub2" / "file1.txt").write_text("Hello")

    (new_folder / "sub2" / "file1.txt").write_text("World")
    (new_folder / "sub3" / "file1.txt").write_text("Hello")

    result = compare_folders(old_folder, new_folder, recursive=True)

    assert result == {
        "added": [],
        "deleted": [],
        "modified": ["sub2/file1.txt"],
        "moved": [("sub1/file1.txt", "sub3/file1.txt")],
    }


def test_recursive_display(folders, capsys):
    old_folder, new_folder = folders

    (old_folder / "sub").mkdir()
    (new_folder / "sub").mkdir()

    create_differences(old_folder / "sub", new_folder / "sub")

    result = compare_folders(
        old_folder,
        new_folder,
        display=True,
        recursive=True,
    )

    assert result == {
        "added": ["sub/added.txt"],
        "deleted": ["sub/deleted.txt"],
        "modified": ["sub/modified.txt"],
        "moved": [("sub/moved.txt", "sub/renamed.txt")],
    }

    captured = capsys.readouterr()

    assert "+ sub/added.txt" in captured.out
    assert "- sub/deleted.txt" in captured.out
    assert "~ sub/modified.txt" in captured.out
    assert "> sub/moved.txt -> sub/renamed.txt" in captured.out

    assert "+ sub/renamed.txt" not in captured.out
    assert "- sub/moved.txt" not in captured.out

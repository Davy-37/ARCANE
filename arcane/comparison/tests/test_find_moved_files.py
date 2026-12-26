import pytest

from arcane.comparison import find_moved_files


@pytest.fixture
def folders(tmp_path):
    old_folder = tmp_path / "old"
    new_folder = tmp_path / "new"

    old_folder.mkdir()
    new_folder.mkdir()

    return old_folder, new_folder


@pytest.mark.parametrize(
    "old_path, new_path",
    [
        ("file.txt", "sub/file.txt"),
        ("sub/file.txt", "file.txt"),
        ("sub1/file.txt", "sub2/file.txt"),
        ("sub/file.txt", "sub/nested/file.txt"),
        ("file.txt", "renamed.txt"),
    ],
)
def test_moved_files(folders, old_path, new_path):
    old_folder, new_folder = folders

    old_file = old_folder / old_path
    new_file = new_folder / new_path

    old_file.parent.mkdir(parents=True, exist_ok=True)
    new_file.parent.mkdir(parents=True, exist_ok=True)

    old_file.write_text("Same content")
    new_file.write_text("Same content")

    result = find_moved_files(old_folder, new_folder)

    assert result == [(old_path, new_path)]


def test_unchanged_files(folders):
    old_folder, new_folder = folders

    (old_folder / "file.txt").write_text("Hello")
    (new_folder / "file.txt").write_text("Hello")

    assert find_moved_files(old_folder, new_folder) == []


def test_modified_files(folders):
    old_folder, new_folder = folders

    (old_folder / "file.txt").write_text("Hello")
    (new_folder / "file.txt").write_text("World")

    assert find_moved_files(old_folder, new_folder) == []


def test_different_contents(folders):
    old_folder, new_folder = folders

    (old_folder / "deleted.txt").write_text("Hello")
    (new_folder / "added.txt").write_text("World")

    assert find_moved_files(old_folder, new_folder) == []


@pytest.mark.parametrize(
    "old_count, new_count",
    [
        (1, 2),
        (2, 1),
        (2, 2),
    ],
)
def test_ambiguous_duplicates(folders, old_count, new_count):
    old_folder, new_folder = folders

    for i in range(old_count):
        (old_folder / f"old{i}.txt").write_text("Same content")

    for i in range(new_count):
        (new_folder / f"new{i}.txt").write_text("Same content")

    assert find_moved_files(old_folder, new_folder) == []


def test_ambiguous_and_unambiguous_moves(folders):
    old_folder, new_folder = folders

    (old_folder / "duplicate1.txt").write_text("Duplicate")
    (old_folder / "duplicate2.txt").write_text("Duplicate")
    (new_folder / "duplicate3.txt").write_text("Duplicate")

    (old_folder / "unique.txt").write_text("Unique")
    (new_folder / "renamed.txt").write_text("Unique")

    result = find_moved_files(old_folder, new_folder)

    assert result == [("unique.txt", "renamed.txt")]


def test_empty_folders(folders):
    old_folder, new_folder = folders

    assert find_moved_files(old_folder, new_folder) == []


def test_sorted_results(folders):
    old_folder, new_folder = folders

    (old_folder / "z.txt").write_text("Content Z")
    (old_folder / "a.txt").write_text("Content A")
    (old_folder / "b.txt").write_text("Content B")

    (new_folder / "new_z.txt").write_text("Content Z")
    (new_folder / "new_a.txt").write_text("Content A")
    (new_folder / "new_b.txt").write_text("Content B")

    result = find_moved_files(old_folder, new_folder)

    assert result == [
        ("a.txt", "new_a.txt"),
        ("b.txt", "new_b.txt"),
        ("z.txt", "new_z.txt"),
    ]


def test_non_recursive_mode(folders):
    old_folder, new_folder = folders

    (old_folder / "file.txt").write_text("Hello")
    (new_folder / "sub").mkdir()
    (new_folder / "sub" / "file.txt").write_text("Hello")

    result = find_moved_files(old_folder, new_folder, recursive=False)

    assert result == []


def test_non_recursive_renamed_file(folders):
    old_folder, new_folder = folders

    (old_folder / "file.txt").write_text("Hello")
    (new_folder / "renamed.txt").write_text("Hello")

    result = find_moved_files(old_folder, new_folder, recursive=False)

    assert result == [("file.txt", "renamed.txt")]


def test_display(folders, capsys):
    old_folder, new_folder = folders

    (old_folder / "file.txt").write_text("Hello")
    (new_folder / "sub").mkdir()
    (new_folder / "sub" / "file.txt").write_text("Hello")

    result = find_moved_files(old_folder, new_folder, display=True)

    assert result == [("file.txt", "sub/file.txt")]

    captured = capsys.readouterr()

    assert captured.out == "> file.txt -> sub/file.txt\n"


def test_no_display(folders, capsys):
    old_folder, new_folder = folders

    (old_folder / "file.txt").write_text("Hello")
    (new_folder / "renamed.txt").write_text("Hello")

    result = find_moved_files(old_folder, new_folder)

    assert result == [("file.txt", "renamed.txt")]

    captured = capsys.readouterr()

    assert captured.out == ""


def test_old_folder_not_found(tmp_path):
    old_folder = tmp_path / "old"
    new_folder = tmp_path / "new"
    new_folder.mkdir()

    with pytest.raises(FileNotFoundError):
        find_moved_files(old_folder, new_folder)


def test_new_folder_not_found(tmp_path):
    old_folder = tmp_path / "old"
    new_folder = tmp_path / "new"
    old_folder.mkdir()

    with pytest.raises(FileNotFoundError):
        find_moved_files(old_folder, new_folder)


def test_old_folder_not_a_directory(tmp_path):
    old_folder = tmp_path / "old.txt"
    new_folder = tmp_path / "new"

    old_folder.write_text("Hello")
    new_folder.mkdir()

    with pytest.raises(NotADirectoryError):
        find_moved_files(old_folder, new_folder)


def test_new_folder_not_a_directory(tmp_path):
    old_folder = tmp_path / "old"
    new_folder = tmp_path / "new.txt"

    old_folder.mkdir()
    new_folder.write_text("Hello")

    with pytest.raises(NotADirectoryError):
        find_moved_files(old_folder, new_folder)

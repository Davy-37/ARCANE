import pytest

from arcane.search import find_lines


def test_find_lines_returns_matching_line_numbers_and_contents(tmp_path):
    path = tmp_path / "sample.txt"
    path.write_text("First fox\nno match\nFOX again\n", encoding="utf-8")

    assert find_lines(path, "fox") == [(1, "First fox"), (3, "FOX again")]
    assert find_lines(path, "fox", ignore_case=False) == [(1, "First fox")]
    assert find_lines(path, "missing") == []


@pytest.mark.parametrize("keyword", ["", "   "])
def test_find_lines_rejects_blank_keyword(tmp_path, keyword):
    path = tmp_path / "sample.txt"
    path.touch()
    with pytest.raises(ValueError):
        find_lines(path, keyword)


@pytest.mark.parametrize("keyword", [None, 123, []])
def test_find_lines_rejects_invalid_keyword(tmp_path, keyword):
    path = tmp_path / "sample.txt"
    path.touch()
    with pytest.raises(TypeError):
        find_lines(path, keyword)


def test_find_lines_rejects_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        find_lines(tmp_path / "missing.txt", "needle")

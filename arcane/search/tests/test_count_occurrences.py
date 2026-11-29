import pytest

from arcane.search import count_occurrences


def test_count_occurrences_counts_repeated_matches(tmp_path):
    path = tmp_path / "sample.txt"
    path.write_text("cat CAT caterpillar\n", encoding="utf-8")

    assert count_occurrences(path, "cat") == 3
    assert count_occurrences(path, "cat", whole_word=True) == 2
    assert count_occurrences(path, "cat", ignore_case=False) == 2
    assert count_occurrences(path, "missing") == 0


@pytest.mark.parametrize("keyword", ["", "   "])
def test_count_occurrences_rejects_blank_keyword(tmp_path, keyword):
    path = tmp_path / "sample.txt"
    path.touch()
    with pytest.raises(ValueError):
        count_occurrences(path, keyword)


@pytest.mark.parametrize("keyword", [None, 123, []])
def test_count_occurrences_rejects_invalid_keyword(tmp_path, keyword):
    path = tmp_path / "sample.txt"
    path.touch()
    with pytest.raises(TypeError):
        count_occurrences(path, keyword)


def test_count_occurrences_rejects_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        count_occurrences(tmp_path / "missing.txt", "needle")

import pytest

from arcane.search import contains_word


@pytest.mark.parametrize(
    ("content", "keyword", "options", "expected"),
    [
        ("A quick FOX", "fox", {}, True),
        ("A quick FOX", "fox", {"ignore_case": False}, False),
        ("the foxes", "fox", {"whole_word": True}, False),
        ("the fox!", "fox", {"whole_word": True}, True),
        ("a.b", "a.b", {}, True),
        ("axb", "a.b", {}, False),
        ("", "fox", {}, False),
    ],
)
def test_contains_word_options(tmp_path, content, keyword, options, expected):
    path = tmp_path / "sample.txt"
    path.write_text(content, encoding="utf-8")

    assert contains_word(str(path), keyword, **options) is expected


@pytest.mark.parametrize("keyword", ["", "   "])
def test_contains_word_rejects_blank_keyword(tmp_path, keyword):
    path = tmp_path / "sample.txt"
    path.touch()
    with pytest.raises(ValueError):
        contains_word(path, keyword)


@pytest.mark.parametrize("keyword", [None, 123, []])
def test_contains_word_rejects_invalid_keyword(tmp_path, keyword):
    path = tmp_path / "sample.txt"
    path.touch()
    with pytest.raises(TypeError):
        contains_word(path, keyword)


def test_contains_word_rejects_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        contains_word(tmp_path / "missing.txt", "needle")

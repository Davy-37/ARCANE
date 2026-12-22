import pytest

from arcane.search import get_context


def test_get_context_returns_lines_before_and_after_match(tmp_path):
    path = tmp_path / "sample.txt"
    path.write_text("one\ntwo\nneedle\nfour\nfive\n", encoding="utf-8")

    assert get_context(path, "needle", lines_around=1) == [
        {"line_num": 3, "context": ["two", "needle", "four"]}
    ]


def test_get_context_returns_partial_context_at_end_of_file(tmp_path):
    path = tmp_path / "sample.txt"
    path.write_text("one\nneedle\nthree\n", encoding="utf-8")

    assert get_context(path, "needle", lines_around=2) == [
        {"line_num": 2, "context": ["one", "needle", "three"]}
    ]


def test_get_context_handles_overlapping_matches(tmp_path):
    path = tmp_path / "sample.txt"
    path.write_text("needle 1\nneedle 2\nend\nneedle 3\n", encoding="utf-8")

    assert get_context(path, "needle", lines_around=1) == [
        {"line_num": 1, "context": ["needle 1", "needle 2"]},
        {"line_num": 2, "context": ["needle 1", "needle 2", "end"]},
        {"line_num": 4, "context": ["end", "needle 3"]},
    ]


def test_get_context_with_zero_lines_and_no_match(tmp_path):
    path = tmp_path / "sample.txt"
    path.write_text("needle\nNEEDLE\nother\n", encoding="utf-8")

    assert get_context(path, "needle", lines_around=0) == [
        {"line_num": 1, "context": ["needle"]},
        {"line_num": 2, "context": ["NEEDLE"]},
    ]
    assert get_context(path, "missing") == []
    with pytest.raises(ValueError):
        get_context(path, "needle", lines_around=-1)


@pytest.mark.parametrize("keyword", ["", "   "])
def test_get_context_rejects_blank_keyword(tmp_path, keyword):
    path = tmp_path / "sample.txt"
    path.touch()
    with pytest.raises(ValueError):
        get_context(path, keyword)


@pytest.mark.parametrize("keyword", [None, 123, []])
def test_get_context_rejects_invalid_keyword(tmp_path, keyword):
    path = tmp_path / "sample.txt"
    path.touch()
    with pytest.raises(TypeError):
        get_context(path, keyword)


def test_get_context_rejects_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        get_context(tmp_path / "missing.txt", "needle")

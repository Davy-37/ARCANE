import pytest

from arcane.search._build_pattern import _build_pattern


@pytest.mark.parametrize("keyword", ["", "   "])
def test_build_pattern_rejects_blank_keyword(keyword):
    with pytest.raises(ValueError):
        _build_pattern(keyword, True, False)


@pytest.mark.parametrize("keyword", [None, 123, []])
def test_build_pattern_rejects_invalid_keyword(keyword):
    with pytest.raises(TypeError):
        _build_pattern(keyword, True, False)


def test_build_pattern_matches_literal_text():
    pattern = _build_pattern("a.b", True, False)
    assert pattern.search("A.B")
    assert not pattern.search("axb")

import pytest

from arcane.search import search_word


def test_search_word_filters_extensions_and_searches_recursively(tmp_path):
    nested = tmp_path / "nested"
    nested.mkdir()
    matching = nested / "match.txt"
    csv = tmp_path / "other.csv"
    no_extension = tmp_path / "README"
    (tmp_path / "empty.txt").touch()
    matching.write_text("find this needle", encoding="utf-8")
    csv.write_text("find this NEEDLE", encoding="utf-8")
    no_extension.write_text("needles", encoding="utf-8")

    assert search_word(tmp_path, "needle", extensions="txt", recursive=True) == [
        matching
    ]
    assert set(
        search_word(tmp_path, "needle", extensions=[".txt", "csv"], recursive=True)
    ) == {
        matching,
        csv,
    }
    assert set(search_word(tmp_path, "needle", recursive=False)) == {
        csv,
        no_extension,
    }
    assert set(search_word(tmp_path, "needle", recursive=True)) == {
        matching,
        csv,
        no_extension,
    }
    assert set(search_word(tmp_path, "needle", extensions=[], recursive=True)) == {
        matching,
        csv,
        no_extension,
    }
    assert set(search_word(tmp_path, "needle", whole_word=True, recursive=True)) == {
        matching,
        csv,
    }
    assert set(search_word(tmp_path, "needle", ignore_case=False, recursive=True)) == {
        matching,
        no_extension,
    }
    assert search_word(tmp_path, "missing") == []
    assert search_word(tmp_path / "missing", "needle") == []
    assert search_word(matching, "needle") == []


def test_folder_search_rejects_empty_keyword(tmp_path):
    with pytest.raises(ValueError):
        search_word(tmp_path, "")


@pytest.mark.parametrize("keyword", [None, 123, []])
def test_search_word_rejects_invalid_keyword(tmp_path, keyword):
    with pytest.raises(TypeError):
        search_word(tmp_path, keyword)


def test_search_word_rejects_blank_keyword(tmp_path):
    with pytest.raises(ValueError):
        search_word(tmp_path, "   ")


def test_search_word_empty_folder(tmp_path):
    assert search_word(tmp_path, "python") == []


def test_search_word_returns_sorted_files(tmp_path, monkeypatch):
    paths = [tmp_path / name for name in ("c.txt", "a.txt", "b.txt")]
    for path in paths:
        path.write_text("python", encoding="utf-8")
    monkeypatch.setattr(type(tmp_path), "iterdir", lambda self: iter(paths))
    assert search_word(tmp_path, "python") == sorted(paths)


def test_search_word_is_not_recursive_by_default(tmp_path):
    direct = tmp_path / "direct.txt"
    nested = tmp_path / "nested"
    nested.mkdir()
    nested_file = nested / "nested.txt"
    for path in (direct, nested_file):
        path.write_text("python", encoding="utf-8")
    assert search_word(tmp_path, "python") == [direct]
    assert search_word(tmp_path, "python", recursive=True) == [
        direct,
        nested_file,
    ]


@pytest.mark.parametrize(
    ("display", "show_occurrences", "show_lines"),
    [
        (False, False, False),
        (False, True, True),
        (True, False, False),
        (True, True, False),
        (True, False, True),
        (True, True, True),
    ],
)
def test_search_word_display_options(
    tmp_path, capsys, display, show_occurrences, show_lines
):
    path = tmp_path / "sample.txt"
    path.write_text("python Python\nother\nPython\n", encoding="utf-8")
    assert search_word(
        tmp_path,
        "python",
        display=display,
        show_occurrences=show_occurrences,
        show_lines=show_lines,
    ) == [path]
    expected = []
    if display:
        expected.append(str(path))
        if show_occurrences:
            expected.append("Occurrences: 3")
        if show_lines:
            expected.extend(["1: python Python", "3: Python"])
    assert capsys.readouterr().out.splitlines() == expected


def test_search_word_matches_phrase(tmp_path):
    path = tmp_path / "sample.txt"
    path.write_text("Hello World", encoding="utf-8")
    assert search_word(tmp_path, "hello world") == [path]

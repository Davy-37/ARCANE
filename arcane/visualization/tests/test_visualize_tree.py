from xml.etree import ElementTree as ET

import pytest

from arcane.visualization import visualize_tree

NS = {"svg": "http://www.w3.org/2000/svg"}


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "documents"
    root.mkdir()
    return root


@pytest.fixture
def output(tmp_path):
    return tmp_path / "tree.svg"


@pytest.fixture
def sample_tree(root):
    sub = root / "sub"
    sub.mkdir()
    (sub / "nested.txt").write_bytes(b"abc")
    (root / "README").write_bytes(b"de")
    return sub


def _render(root, output, **options):
    result = visualize_tree(root, output, **options)
    assert result == output
    return ET.parse(output).getroot()


def _labels(svg):
    return [text.text for text in svg.findall(".//svg:text", NS)]


def test_hierarchy_and_parent_child_edges(root, output, sample_tree):
    svg = _render(root, output)

    assert svg.tag == "{http://www.w3.org/2000/svg}svg"
    assert _labels(svg) == ["documents", "sub", "nested.txt", "README"]
    edges = svg.findall(".//svg:path", NS)
    assert [(edge.get("data-parent"), edge.get("data-child")) for edge in edges] == [
        ("0", "1"),
        ("1", "2"),
        ("0", "3"),
    ]


def test_files_and_directories_look_different(root, output, sample_tree):
    svg = _render(root, output)
    groups = [group for group in svg.findall(".//svg:g", NS) if group.get("data-kind")]

    assert [group.get("data-kind") for group in groups] == [
        "directory",
        "directory",
        "file",
        "file",
    ]
    assert groups[0].find("svg:rect", NS).get("fill") != groups[2].find(
        "svg:rect", NS
    ).get("fill")


def test_statistics_and_types(root, output, sample_tree):
    svg = _render(root, output, show_size=True, show_type=True, show_file_count=True)

    assert _labels(svg) == [
        "documents | Directory | 5 B | 2 file(s)",
        "sub | Directory | 3 B | 1 file(s)",
        "nested.txt | .txt | 3 B",
        "README | No extension | 2 B",
    ]


@pytest.mark.parametrize(
    ("options", "label"),
    [
        ({"show_size": True}, "documents | 5 B"),
        ({"show_type": True}, "documents | Directory"),
        ({"show_file_count": True}, "documents | 2 file(s)"),
    ],
)
def test_metadata_options_are_independent(root, output, sample_tree, options, label):
    assert _labels(_render(root, output, **options))[0] == label


def test_maximum_depth(root, output, sample_tree):
    assert _labels(_render(root, output, max_depth=1)) == [
        "documents",
        "sub",
        "README",
    ]

    svg = _render(root, output, max_depth=0)

    assert _labels(svg) == ["documents"]
    assert svg.findall(".//svg:path", NS) == []


def test_statistics_include_hidden_descendants(root, output, sample_tree):
    svg = _render(root, output, max_depth=0, show_size=True, show_file_count=True)

    assert _labels(svg) == ["documents | 5 B | 2 file(s)"]


def test_empty_directory(root, output):
    svg = _render(root, output, show_size=True, show_file_count=True)

    assert _labels(svg) == ["documents | 0 B | 0 file(s)"]
    assert svg.findall(".//svg:path", NS) == []


def test_invalid_directory(root, output):
    with pytest.raises(FileNotFoundError):
        visualize_tree(root / "missing", output)

    file = root / "file.txt"
    file.touch()
    with pytest.raises(NotADirectoryError):
        visualize_tree(file, output)

    assert not output.exists()


@pytest.mark.parametrize(
    ("depth", "error"),
    [
        (-1, ValueError),
        (True, TypeError),
        (1.5, TypeError),
        ("1", TypeError),
    ],
)
def test_invalid_maximum_depth(root, output, depth, error):
    with pytest.raises(error):
        visualize_tree(root, output, max_depth=depth)


def test_invalid_output(root, tmp_path):
    with pytest.raises(ValueError):
        visualize_tree(root, tmp_path / "tree.txt")

    with pytest.raises(FileNotFoundError):
        visualize_tree(root, tmp_path / "missing" / "tree.svg")


def test_string_paths_and_sorted_files(root, output):
    for name in ("z.txt", "b.txt", "a.txt"):
        (root / name).touch()

    visualize_tree(str(root), str(output))

    assert _labels(ET.parse(output).getroot()) == [
        "documents",
        "a.txt",
        "b.txt",
        "z.txt",
    ]


def test_xml_special_characters(root, output):
    (root / "a & b.txt").touch()

    assert "a & b.txt" in _labels(_render(root, output))
    assert "a &amp; b.txt" in output.read_text(encoding="utf-8")


def test_existing_output_is_not_part_of_the_tree(root):
    output = root / "tree.svg"
    output.write_bytes(b"old")

    svg = _render(root, output, show_size=True, show_file_count=True)

    assert _labels(svg) == ["documents | 0 B | 0 file(s)"]


def test_symbolic_links_are_ignored(root, output):
    try:
        (root / "loop").symlink_to(root, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic links are not available")

    assert _labels(_render(root, output)) == ["documents"]


def test_show_files_false_displays_only_directories(root, output, sample_tree):
    svg = _render(root, output, show_files=False, show_type=True)

    assert _labels(svg) == ["documents | Directory", "sub | Directory"]
    assert svg.findall(".//svg:g[@data-kind='file']", NS) == []
    edges = svg.findall(".//svg:path", NS)
    assert [(edge.get("data-parent"), edge.get("data-child")) for edge in edges] == [
        ("0", "1")
    ]


def test_hidden_files_contribute_to_directory_statistics(root, output, sample_tree):
    svg = _render(root, output, show_files=False, show_size=True, show_file_count=True)

    assert _labels(svg) == [
        "documents | 5 B | 2 file(s)",
        "sub | 3 B | 1 file(s)",
    ]


def test_show_files_false_with_depth_limit(root, output, sample_tree):
    (sample_tree / "deep").mkdir()
    (sample_tree / "deep" / "hidden.txt").write_bytes(b"f")

    svg = _render(root, output, show_files=False, max_depth=1, show_file_count=True)

    assert _labels(svg) == ["documents | 3 file(s)", "sub | 2 file(s)"]


def test_show_files_true_matches_default(root, output, sample_tree):
    expected = _labels(_render(root, output))

    assert _labels(_render(root, output, show_files=True)) == expected


def test_symbolic_link_output_is_rejected(root, output, tmp_path):
    target = tmp_path / "important.txt"
    original_content = b"Important data that must be preserved"
    target.write_bytes(original_content)

    try:
        output.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic links are not available")

    with pytest.raises(ValueError, match="symbolic link"):
        visualize_tree(root, output)

    assert target.read_bytes() == original_content
    assert output.is_symlink()

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from xml.etree import ElementTree as ET

from arcane.visualization import visualize_tree

NS = {"svg": "http://www.w3.org/2000/svg"}


class TestVisualizeTree(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.root = self.directory / "documents"
        self.root.mkdir()
        self.output = self.directory / "tree.svg"

    def _render(self, **options):
        result = visualize_tree(self.root, self.output, **options)
        self.assertEqual(result, self.output)
        return ET.parse(self.output).getroot()

    def _labels(self, svg):
        return [text.text for text in svg.findall(".//svg:text", NS)]

    def _sample_tree(self):
        sub = self.root / "sub"
        sub.mkdir()
        (sub / "nested.txt").write_bytes(b"abc")
        (self.root / "README").write_bytes(b"de")
        return sub

    def test_hierarchy_and_parent_child_edges(self):
        self._sample_tree()
        svg = self._render()
        self.assertEqual(svg.tag, "{http://www.w3.org/2000/svg}svg")
        self.assertEqual(
            self._labels(svg), ["documents", "sub", "nested.txt", "README"]
        )
        edges = svg.findall(".//svg:path", NS)
        self.assertEqual(
            [(edge.get("data-parent"), edge.get("data-child")) for edge in edges],
            [("0", "1"), ("1", "2"), ("0", "3")],
        )

    def test_files_and_directories_look_different(self):
        self._sample_tree()
        svg = self._render()
        groups = [
            group for group in svg.findall(".//svg:g", NS) if group.get("data-kind")
        ]
        self.assertEqual(
            [group.get("data-kind") for group in groups],
            ["directory", "directory", "file", "file"],
        )
        self.assertNotEqual(
            groups[0].find("svg:rect", NS).get("fill"),
            groups[2].find("svg:rect", NS).get("fill"),
        )

    def test_statistics_and_types(self):
        self._sample_tree()
        svg = self._render(show_size=True, show_type=True, show_file_count=True)
        self.assertEqual(
            self._labels(svg),
            [
                "documents | Directory | 5 B | 2 file(s)",
                "sub | Directory | 3 B | 1 file(s)",
                "nested.txt | .txt | 3 B",
                "README | No extension | 2 B",
            ],
        )

    def test_metadata_options_are_independent(self):
        self._sample_tree()
        for options, label in [
            ({"show_size": True}, "documents | 5 B"),
            ({"show_type": True}, "documents | Directory"),
            ({"show_file_count": True}, "documents | 2 file(s)"),
        ]:
            with self.subTest(options=options):
                self.assertEqual(self._labels(self._render(**options))[0], label)

    def test_maximum_depth(self):
        self._sample_tree()
        self.assertEqual(
            self._labels(self._render(max_depth=1)),
            ["documents", "sub", "README"],
        )
        svg = self._render(max_depth=0)
        self.assertEqual(self._labels(svg), ["documents"])
        self.assertEqual(svg.findall(".//svg:path", NS), [])

    def test_statistics_include_hidden_descendants(self):
        self._sample_tree()
        svg = self._render(max_depth=0, show_size=True, show_file_count=True)
        self.assertEqual(self._labels(svg), ["documents | 5 B | 2 file(s)"])

    def test_empty_directory(self):
        svg = self._render(show_size=True, show_file_count=True)
        self.assertEqual(self._labels(svg), ["documents | 0 B | 0 file(s)"])
        self.assertEqual(svg.findall(".//svg:path", NS), [])

    def test_invalid_directory(self):
        with self.assertRaises(FileNotFoundError):
            visualize_tree(self.root / "missing", self.output)
        file = self.root / "file.txt"
        file.touch()
        with self.assertRaises(NotADirectoryError):
            visualize_tree(file, self.output)
        self.assertFalse(self.output.exists())

    def test_invalid_maximum_depth(self):
        with self.assertRaises(ValueError):
            self._render(max_depth=-1)
        for depth in (True, 1.5, "1"):
            with self.subTest(depth=depth), self.assertRaises(TypeError):
                self._render(max_depth=depth)

    def test_invalid_output(self):
        with self.assertRaises(ValueError):
            visualize_tree(self.root, self.directory / "tree.txt")
        with self.assertRaises(FileNotFoundError):
            visualize_tree(self.root, self.directory / "missing" / "tree.svg")

    def test_string_paths_and_sorted_files(self):
        for name in ("z.txt", "b.txt", "a.txt"):
            (self.root / name).touch()
        visualize_tree(str(self.root), str(self.output))
        self.assertEqual(
            self._labels(ET.parse(self.output).getroot()),
            ["documents", "a.txt", "b.txt", "z.txt"],
        )

    def test_xml_special_characters(self):
        (self.root / "a & b.txt").touch()
        self.assertIn("a & b.txt", self._labels(self._render()))
        self.assertIn("a &amp; b.txt", self.output.read_text(encoding="utf-8"))

    def test_existing_output_is_not_part_of_the_tree(self):
        output = self.root / "tree.svg"
        output.write_bytes(b"old")
        visualize_tree(self.root, output, show_size=True, show_file_count=True)
        self.assertEqual(
            self._labels(ET.parse(output).getroot()),
            ["documents | 0 B | 0 file(s)"],
        )

    def test_symbolic_links_are_ignored(self):
        try:
            (self.root / "loop").symlink_to(self.root, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symbolic links are not available")
        self.assertEqual(self._labels(self._render()), ["documents"])

    def test_show_files_false_displays_only_directories(self):
        self._sample_tree()
        svg = self._render(show_files=False, show_type=True)
        self.assertEqual(
            self._labels(svg), ["documents | Directory", "sub | Directory"]
        )
        self.assertEqual(svg.findall(".//svg:g[@data-kind='file']", NS), [])
        edges = svg.findall(".//svg:path", NS)
        self.assertEqual(
            [(edge.get("data-parent"), edge.get("data-child")) for edge in edges],
            [("0", "1")],
        )

    def test_hidden_files_contribute_to_directory_statistics(self):
        self._sample_tree()
        svg = self._render(show_files=False, show_size=True, show_file_count=True)
        self.assertEqual(
            self._labels(svg),
            ["documents | 5 B | 2 file(s)", "sub | 3 B | 1 file(s)"],
        )

    def test_show_files_false_with_depth_limit(self):
        sub = self._sample_tree()
        (sub / "deep").mkdir()
        (sub / "deep" / "hidden.txt").write_bytes(b"f")
        svg = self._render(show_files=False, max_depth=1, show_file_count=True)
        self.assertEqual(
            self._labels(svg),
            ["documents | 3 file(s)", "sub | 2 file(s)"],
        )

    def test_show_files_true_matches_default(self):
        self._sample_tree()
        expected = self._labels(self._render())
        self.assertEqual(self._labels(self._render(show_files=True)), expected)

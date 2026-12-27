"""Export a directory hierarchy as an SVG graph."""

from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET


@dataclass
class _Node:
    """Store the hierarchy position and statistics of a filesystem entry."""

    path: Path
    parent: int | None
    depth: int
    directory: bool
    size: int = 0
    file_count: int = 0


def _xml_text(value: str) -> str:
    """Replace characters that XML 1.0 does not allow."""
    sanitized = "".join(
        (
            char
            if (
                char in "\t\n\r"
                or 0x20 <= ord(char) <= 0xD7FF
                or 0xE000 <= ord(char) <= 0xFFFD
                or 0x10000 <= ord(char) <= 0x10FFFF
            )
            else "\ufffd"
        )
        for char in value
    )
    return sanitized.replace("\n", " ").replace("\r", " ").replace("\t", " ")


def _collect_nodes(
    root: Path,
    output: Path,
    max_depth: int | None,
    show_size: bool,
    show_file_count: bool,
) -> list[_Node]:
    """Collect nodes in sorted depth-first order and aggregate statistics."""
    nodes: list[_Node] = []
    pending = [(root, None, 0)]
    while pending:
        path, parent, depth = pending.pop()
        directory = path.is_dir()
        node = _Node(path, parent, depth, directory)
        index = len(nodes)
        nodes.append(node)
        if directory:
            if (
                max_depth is not None
                and depth >= max_depth
                and not (show_size or show_file_count)
            ):
                continue
            children = [
                child
                for child in path.iterdir()
                if not child.is_symlink()
                and child != output
                and (child.is_dir() or child.is_file())
            ]
            children.sort(key=lambda child: (not child.is_dir(), child.name))
            pending.extend((child, index, depth + 1) for child in reversed(children))
        else:
            node.size = path.stat().st_size if show_size else 0
            node.file_count = 1

    for node in reversed(nodes):
        if node.parent is not None:
            parent_node = nodes[node.parent]
            parent_node.size += node.size
            parent_node.file_count += node.file_count

    return nodes


def _node_label(
    node: _Node, show_size: bool, show_type: bool, show_file_count: bool
) -> str:
    """Build the displayed label for a node."""
    label = node.path.name or str(node.path)
    details = []
    if show_type:
        if node.directory:
            details.append("Directory")
        else:
            details.append(node.path.suffix or "No extension")
    if show_size:
        details.append(f"{node.size} B")
    if show_file_count and node.directory:
        details.append(f"{node.file_count} file(s)")
    if details:
        label += " | " + " | ".join(details)
    return _xml_text(label)


def _render_svg(
    nodes: list[_Node],
    output: Path,
    max_depth: int | None,
    show_size: bool,
    show_type: bool,
    show_file_count: bool,
    show_files: bool,
) -> None:
    """Draw the visible nodes and parent-child edges and write the SVG."""
    visible = [
        (index, node)
        for index, node in enumerate(nodes)
        if (max_depth is None or node.depth <= max_depth)
        and (show_files or node.directory)
    ]
    labels = {
        index: _node_label(node, show_size, show_type, show_file_count)
        for index, node in visible
    }
    positions = {
        index: (24 + node.depth * 32, 24 + row * 42)
        for row, (index, node) in enumerate(visible)
    }
    widths = {index: 32 + 14 * len(label) for index, label in labels.items()}
    width = max(positions[index][0] + widths[index] for index, _ in visible) + 24
    height = 48 + (len(visible) - 1) * 42 + 30
    svg = ET.Element(
        "svg",
        {
            "xmlns": "http://www.w3.org/2000/svg",
            "width": str(width),
            "height": str(height),
            "viewBox": f"0 0 {width} {height}",
            "role": "img",
            "aria-label": "Directory tree",
        },
    )
    ET.SubElement(svg, "rect", {"width": "100%", "height": "100%", "fill": "#fff"})
    edges = ET.SubElement(svg, "g", {"fill": "none", "stroke": "#64748b"})
    for index, node in visible:
        if node.parent is None:
            continue
        px, py = positions[node.parent]
        x, y = positions[index]
        ET.SubElement(
            edges,
            "path",
            {
                "d": f"M {px + 12} {py + 30} V {y + 15} H {x}",
                "data-parent": str(node.parent),
                "data-child": str(index),
            },
        )

    for index, node in visible:
        x, y = positions[index]
        group = ET.SubElement(
            svg,
            "g",
            {
                "data-node": str(index),
                "data-kind": "directory" if node.directory else "file",
            },
        )
        color = "#dbeafe" if node.directory else "#f1f5f9"
        stroke = "#2563eb" if node.directory else "#64748b"
        ET.SubElement(
            group,
            "rect",
            {
                "x": str(x),
                "y": str(y),
                "width": str(widths[index]),
                "height": "30",
                "rx": "6" if node.directory else "2",
                "fill": color,
                "stroke": stroke,
            },
        )
        ET.SubElement(
            group,
            "text",
            {
                "x": str(x + 12),
                "y": str(y + 19),
                "font-family": "monospace",
                "font-size": "13",
                "fill": "#172033",
            },
        ).text = labels[index]

    ET.ElementTree(svg).write(output, encoding="utf-8", xml_declaration=True)


def visualize_tree(
    folder_path: str | Path,
    output_path: str | Path = "directory_tree.svg",
    show_size: bool = False,
    show_type: bool = False,
    show_file_count: bool = False,
    max_depth: int | None = None,
    show_files: bool = True,
) -> Path:
    """
    Export a hierarchical graph of a directory to an SVG file.

    Parameters
    ----------
    folder_path : str or Path
        Root directory to visualize.
    output_path : str or Path
        Destination SVG file. An existing regular file is overwritten.
        Symbolic links are rejected. The parent directory must exist.
    show_size : bool
        Display file sizes and total directory sizes in bytes.
    show_type : bool
        Display directory types and file extensions.
    show_file_count : bool
        Display the total number of files in each directory subtree.
    max_depth : int or None
        Maximum displayed depth, with the root at depth zero.
        None displays the complete hierarchy. Statistics, when requested,
        include descendants beyond the displayed depth.
    show_files : bool
        Include file nodes (default: True). If False, display directories
        only. Hidden files still contribute to directory statistics.

    Returns
    -------
    Path
        Path of the generated SVG file.

    Raises
    ------
    FileNotFoundError
        If the input directory or output parent does not exist.
    NotADirectoryError
        If the input path is not a directory.
    TypeError
        If max_depth is neither an integer nor None.
    ValueError
        If max_depth is negative or output_path is not an SVG path.
    OSError
        If the filesystem cannot be read or the SVG cannot be written.

    Notes
    -----
    Symbolic links and special filesystem entries are ignored. An existing
    output file inside the source directory is also excluded from the graph.
    The directory hierarchy is sorted with folders before files.

    Examples
    --------
    >>> from arcane.visualization import visualize_tree
    >>> visualize_tree("documents", "tree.svg", show_size=True)  # doctest: +SKIP
    PosixPath('tree.svg')
    """
    if max_depth is not None:
        if isinstance(max_depth, bool) or not isinstance(max_depth, int):
            raise TypeError("max_depth must be an integer or None")
        if max_depth < 0:
            raise ValueError("max_depth must be non-negative")

    root = Path(folder_path)
    if not root.exists():
        raise FileNotFoundError(root)
    if not root.is_dir():
        raise NotADirectoryError(root)

    output = Path(output_path)

    if output.is_symlink():
        raise ValueError("output_path must not be a symbolic link")

    if output.suffix.lower() != ".svg":
        raise ValueError("output_path must have an .svg extension")

    nodes = _collect_nodes(
        root.resolve(), output.resolve(), max_depth, show_size, show_file_count
    )
    _render_svg(
        nodes, output, max_depth, show_size, show_type, show_file_count, show_files
    )
    return output

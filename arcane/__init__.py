"""Tools to analyze, compare, search, secure, and visualize files and folders."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("arcane-filetools")
except PackageNotFoundError:  # pragma: no cover - source tree that is not installed
    __version__ = "unknown"

__all__: list[str] = []

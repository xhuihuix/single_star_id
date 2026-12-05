"""Discover local binary catalogs without reading tensor data."""

from pathlib import Path
from typing import Any

from single_star_id.core import inspect_catalog_header


_DATA_DIR = Path(__file__).resolve().parents[3] / "data"
DEFAULT_CATALOG_DIRS = (_DATA_DIR / "catalogs", _DATA_DIR)
_FILE_TYPES = {".scat": ("star_catalog", "catalogs"), ".sidx": ("star_pair_index", "indexes")}


def scan_catalog_library(directories: tuple[Path, ...]) -> dict[str, list[dict[str, Any]]]:
    library: dict[str, list[dict[str, Any]]] = {"catalogs": [], "indexes": []}
    seen = set()
    for directory in directories:
        try:
            paths = sorted(directory.iterdir(), key=lambda path: path.name.casefold())
        except OSError:
            continue
        for path in paths:
            file_type = _FILE_TYPES.get(path.suffix.lower())
            if file_type is None or not path.is_file():
                continue
            expected_format, group = file_type
            try:
                path = path.resolve()
                if path in seen:
                    continue
                header = inspect_catalog_header(path)
            except (OSError, ValueError, OverflowError, RecursionError):
                continue
            if header["format"] != expected_format:
                continue
            seen.add(path)
            entry = {"path": str(path), "name": path.name}
            if group == "indexes":
                entry["build_params"] = header["build_params"]
            library[group].append(entry)
    return library

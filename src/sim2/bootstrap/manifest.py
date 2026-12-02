"""Manifest source and asset lists shared by package compilation and authoring.

Format version 2 separates authored YAML (``sources``) from binary assets
(``files``).  Format version 1 kept both in ``files``; the helpers below keep
old packages readable while giving new packages one declaration per path.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

from .snapshot import package_bytes


def format_version(manifest: dict[str, Any] | None) -> int:
    value = manifest.get("format_version", 1) if isinstance(manifest, dict) else 1
    return value if type(value) is int else 1


def _paths(values: Any) -> list[str]:
    if not isinstance(values, list):
        return []
    return [value for value in values if isinstance(value, str) and value]


def _unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(values))


def yaml_sources(manifest: dict[str, Any] | None, root: Path | None = None) -> list[str]:
    """Return the authored YAML files declared by a package manifest."""

    if not isinstance(manifest, dict):
        return []
    if format_version(manifest) >= 2:
        values = _paths(manifest.get("sources"))
    else:
        values = _paths(manifest.get("files"))
    return _unique(name for entry in values for name in expand_source(entry, root))


def expand_source(entry: str, root: Path | None) -> list[str]:
    path = Path(entry)
    if path.is_absolute() or ".." in path.parts or path.as_posix() == ".":
        return []
    if path.suffix in {".yaml", ".yml"}:
        return [path.as_posix()]
    if root is not None and entry.endswith("/") and (root / path).is_dir():
        return sorted(
            file.relative_to(root).as_posix()
            for file in (root / path).rglob("*")
            if file.suffix in {".yaml", ".yml"} and file.is_file()
        )
    return []


def declared_document(root: Path, manifest: dict, name: str) -> bool:
    return format_version(manifest) == 1 or name in yaml_sources(manifest, root)


def asset_files(manifest: dict[str, Any] | None) -> list[str]:
    """Return declared binary assets; format 2 keeps them in ``files``."""

    if not isinstance(manifest, dict):
        return []
    values = _paths(manifest.get("files"))
    return _unique(name for name in values if Path(name).suffix not in {".yaml", ".yml"})


def declared_files(manifest: dict[str, Any] | None, root: Path | None = None) -> list[str]:
    """Return every path the package declares, without duplicates."""

    return _unique([*yaml_sources(manifest, root), *asset_files(manifest)])



def package_sources(root: Path, manifest: dict[str, Any] | None) -> list[str]:
    files = yaml_sources(manifest, root)
    if format_version(manifest) == 1:
        files = sorted(set(files) | {
            path.relative_to(root).as_posix() for path in root.rglob("*.yaml")
            if path != root / "manifest.yaml" and path.is_file() and path.resolve().is_relative_to(root.resolve())
        })
    return files


def source_hash(config_dir: Path, manifest: dict[str, Any] | None) -> str:
    """Hash the manifest and every declared file in a stable order."""

    import hashlib

    digest = hashlib.sha256()
    files = set(package_sources(Path(config_dir), manifest)) | set(asset_files(manifest))
    for name in ("manifest.yaml", *sorted(files)):
        path = Path(config_dir) / name
        if not path.resolve().is_relative_to(Path(config_dir).resolve()) or not path.is_file():
            continue
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(package_bytes(config_dir, name))
        digest.update(b"\0")
    return digest.hexdigest()

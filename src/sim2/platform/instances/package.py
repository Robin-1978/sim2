"""Single compilation and provenance boundary for world packages.

The YAML files remain the authoring format.  This module gives every caller a
small immutable description of the same compiled package, including source
locations, content hashes and an ID-aware semantic diff. Instance lifecycle
operations consume the same compiled definitions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from typing import Any, Iterable

import yaml

from .manifest import asset_files, source_hash as manifest_source_hash, yaml_sources
from .people import People, package_people
from .snapshot import generated_origins, package_bytes, package_snapshot


@dataclass(frozen=True)
class SourceRef:
    """Location of one authored value or generated definition."""

    file: str
    line: int
    column: int
    path: str
    id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "line": self.line,
            "column": self.column,
            "path": self.path,
            **({"id": self.id} if self.id is not None else {}),
        }


@dataclass(frozen=True)
class PackageDiagnostic:
    code: str
    message: str
    source: SourceRef | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            **({"source": self.source.as_dict()} if self.source else {}),
        }


COMPILER_VERSION = 2


_UNORDERED_COLLECTIONS = {
    "actions", "attributes", "behavior_trees", "bt_templates", "capabilities", "factions",
    "locations", "objects", "recipes", "resources",
}


def _stable(value: Any, *, field: str = "") -> Any:
    """Normalize a package snapshot without changing ordered execution data."""

    if isinstance(value, dict):
        return {key: _stable(value[key], field=f"{field}.{key}".strip(".")) for key in sorted(value)}
    if isinstance(value, list):
        values = [_stable(item, field=field) for item in value]
        if field in _UNORDERED_COLLECTIONS and all(
            isinstance(item, dict) and isinstance(item.get("id"), str) for item in values
        ):
            return sorted(values, key=lambda item: item["id"])
        return values
    return value


def _digest(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _source_index(config_dir: Path, files: Iterable[str]) -> dict[str, SourceRef]:
    index: dict[str, SourceRef] = {}
    marks: dict[tuple[str, tuple], SourceRef] = {}

    def walk(node: yaml.Node, file: str, path: tuple) -> None:
        if isinstance(node, yaml.MappingNode):
            pairs = [(key, value) for key, value in node.value if isinstance(key, yaml.ScalarNode)]
            mapping = {key.value: value for key, value in pairs}
            if path and path[-1] in {"positions", "cast", "contracts"}:
                for key, _ in pairs:
                    index.setdefault(f"{path[-1]}/{key.value}", source(file, key, (*path, key.value), key.value))
            item_id = mapping.get("id")
            if isinstance(item_id, yaml.ScalarNode) and "${" not in item_id.value:
                collection = path[-2] if path and isinstance(path[-1], int) else (path[-1] if path else "document")
                ref = source(file, item_id, (*path, "id"), item_id.value)
                index.setdefault(f"{collection}/{item_id.value}", ref)
            for key, value in pairs:
                child = (*path, key.value)
                marks[file, child] = source(file, key, child, key.value)
                if key.value == "id" and isinstance(value, yaml.ScalarNode):
                    marks[file, child] = source(file, value, child, value.value)
                if path and path[-1] == "rows":
                    ref = marks[file, child]
                    index[f"rows/{file}/{ref.path}"] = ref
                    if isinstance(value, yaml.MappingNode):
                        for field, _ in value.value:
                            if isinstance(field, yaml.ScalarNode):
                                location = (*child, field.value)
                                ref = source(file, field, location, key.value)
                                index[f"fields/{file}/{ref.path}"] = ref
                walk(value, file, child)
        elif isinstance(node, yaml.SequenceNode):
            for offset, value in enumerate(node.value):
                child = (*path, offset)
                marks[file, child] = source(file, value, child)
                walk(value, file, child)

    def source(file: str, node: yaml.Node, path: tuple, item_id: str | None = None) -> SourceRef:
        return SourceRef(file, node.start_mark.line + 1, node.start_mark.column + 1, ".".join(map(str, path)), item_id)

    for name in ("manifest.yaml", *files):
        path = config_dir / name
        if not path.resolve().is_relative_to(config_dir) or not path.is_file():
            continue
        try:
            document = yaml.compose(package_bytes(config_dir, name), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
        except (OSError, yaml.YAMLError):
            continue
        if document is not None:
            walk(document, name, ())
    for key, origin in generated_origins(config_dir).items():
        if ref := marks.get(origin):
            index[key] = ref
    return index


@dataclass(frozen=True)
class RuntimePackage:
    setting: dict[str, Any]
    artwork: dict[str, bytes]
    behaviors: list[dict[str, Any]]
    people: People
    player_template: dict[str, Any]
    evolution: dict[str, Any]


@dataclass(frozen=True)
class CompiledWorldPackage:
    config_dir: Path
    manifest: dict[str, Any]
    validation: dict[str, Any]
    template: dict[str, Any] | None
    source_files: tuple[str, ...]
    source_index: dict[str, SourceRef]
    source_hash: str
    semantic_hash: str | None
    runtime: RuntimePackage | None = None
    asset_hashes: dict[str, str] = field(default_factory=dict)

    @property
    def valid(self) -> bool:
        return bool(self.validation.get("valid"))

    def source_for(self, collection: str, item_id: str) -> dict[str, Any] | None:
        source = self.source_index.get(f"{collection}/{item_id}")
        return source.as_dict() if source else None

    def as_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "manifest": self.manifest,
            "compiler_version": COMPILER_VERSION,
            "validation": self.validation,
            "source_files": list(self.source_files),
            "source_hash": self.source_hash,
            "semantic_hash": self.semantic_hash,
            "source_index": {key: value.as_dict() for key, value in self.source_index.items()},
        }


class WorldPackageCompiler:
    """Public compiler facade used by CLI, authoring and package tooling."""

    def compile(self, config_dir: Path, *, include_artwork: bool = False) -> CompiledWorldPackage:
        return compile_package(config_dir, include_artwork=include_artwork)

    def plan(self, before_dir: Path, after_dir: Path) -> dict[str, Any]:
        return compile_plan(before_dir, after_dir)


def _collection_diff(before: Any, after: Any) -> dict[str, list[str]]:
    if not isinstance(before, list) and not isinstance(after, list):
        return {"added": [], "removed": [], "changed": []}
    before = before if isinstance(before, list) else []
    after = after if isinstance(after, list) else []
    left = {item["id"]: item for item in before if isinstance(item, dict) and isinstance(item.get("id"), str)}
    right = {item["id"]: item for item in after if isinstance(item, dict) and isinstance(item.get("id"), str)}
    return {
        "added": sorted(set(right) - set(left)),
        "removed": sorted(set(left) - set(right)),
        "changed": sorted(key for key in set(left) & set(right) if _stable(left[key]) != _stable(right[key])),
    }


def _changed_paths(before: Any, after: Any, path: tuple[str, ...] = ()) -> list[str]:
    if isinstance(before, dict) and isinstance(after, dict):
        return [
            changed
            for key in sorted(before.keys() | after.keys())
            for changed in (
                _changed_paths(before[key], after[key], (*path, key))
                if key in before and key in after else [".".join((*path, key))]
            )
        ]
    if isinstance(before, list) and isinstance(after, list) and all(
        isinstance(row, dict) and isinstance(row.get("id"), str) for row in [*before, *after]
    ):
        left = {row["id"]: row for row in before}
        right = {row["id"]: row for row in after}
        changes = _changed_paths(left, right, path)
        if [key for key in left if key in right] != [key for key in right if key in left]:
            changes.append(".".join((*path, "$order")))
        if changes or before == after:
            return changes
    if _digest(before) == _digest(after):
        return []
    return [".".join(path)]


def semantic_plan(before: dict[str, Any] | None, after: dict[str, Any] | None) -> dict[str, Any]:
    """Return an ID-aware plan suitable for a publish preview."""

    if before is None or after is None:
        return {"status": "unavailable", "collections": {}}
    collections: dict[str, dict[str, list[str]]] = {}
    keys = sorted(set(before) | set(after))
    for key in keys:
        diff = _collection_diff(before.get(key), after.get(key))
        if any(diff.values()):
            collections[key] = diff
    changes = _changed_paths(_stable(before), _stable(after))
    return {
        "status": "changed" if changes else "unchanged",
        "changes": changes,
        "collections": collections,
        "before_hash": _digest(_stable(before)),
        "after_hash": _digest(_stable(after)),
    }


@package_snapshot
def compile_package(config_dir: Path, *, include_artwork: bool = False) -> CompiledWorldPackage:
    """Compile one package through the same validation/template boundary.

    Imports are deliberately local to avoid making the long-lived bootstrap
    service depend on this reporting layer during module initialization.
    """

    from ...world.evolution.config import normalize_evolution_config
    from ...world.player_template import parse_player_template
    from .artwork import read_package_artwork
    from .service import _package_behavior_definitions, load_yaml, validate_config, world_package_template

    root = Path(config_dir).resolve()
    try:
        manifest = load_yaml(root, "manifest.yaml", {}) or {}
    except Exception as exc:  # validation below turns this into a user report
        manifest = {}
        validation = {"valid": False, "errors": [str(exc)], "manifest": {}}
    else:
        validation = validate_config(root)
    files = yaml_sources(manifest, root)
    template = None
    runtime = None
    if validation.get("valid"):
        try:
            template = world_package_template(root)
            if not include_artwork and "artwork" in template["world"]:
                template = {**template, "world": {key: value for key, value in template["world"].items() if key != "artwork"}}
            setting = load_yaml(root, "setting.yaml", {})
            runtime = RuntimePackage(
                setting=setting,
                artwork=read_package_artwork(root, setting.get("ui")),
                behaviors=_package_behavior_definitions(root, template["actions"], raw=True),
                people=package_people(root, "people.yaml"),
                player_template=parse_player_template(template["player_template"]),
                evolution=normalize_evolution_config(template["evolution"]),
            )
        except (OSError, TypeError, ValueError) as exc:
            validation = {**validation, "valid": False, "errors": [*validation.get("errors", []), str(exc)]}
            template = None
    snapshot = (
        {**template, "world": {key: value for key, value in template["world"].items() if key != "artwork"}}
        if template is not None else None
    )
    semantic_hash = _digest(_stable(snapshot)) if snapshot is not None else None
    return CompiledWorldPackage(
        config_dir=root,
        manifest=dict(manifest) if isinstance(manifest, dict) else {},
        validation=validation,
        template=template,
        source_files=tuple(files),
        source_index=_source_index(root, files) if validation.get("valid") else {},
        source_hash=manifest_source_hash(root, manifest if isinstance(manifest, dict) else {}),
        semantic_hash=semantic_hash,
        runtime=runtime,
        asset_hashes={
            name: hashlib.sha256(package_bytes(root, name)).hexdigest() for name in asset_files(manifest)
        } if validation.get("valid") else {},
    )


def compile_plan(before_dir: Path, after_dir: Path) -> dict[str, Any]:
    """Compile two packages and return a publish preview with source hashes."""

    before = compile_package(before_dir)
    after = compile_package(after_dir)
    plan = semantic_plan(before.template, after.template)
    if before.valid and after.valid:
        changes = _changed_paths(before.asset_hashes, after.asset_hashes, ("artwork",))
        if changes:
            plan["status"] = "changed"
            plan["changes"].extend(changes)
    return {
        **plan,
        "status": "invalid" if not before.valid or not after.valid else plan["status"],
        "before": {
            "valid": before.valid,
            "source_hash": before.source_hash,
            "semantic_hash": before.semantic_hash,
            "errors": before.validation.get("errors", []),
        },
        "after": {
            "valid": after.valid,
            "source_hash": after.source_hash,
            "semantic_hash": after.semantic_hash,
            "errors": after.validation.get("errors", []),
        },
    }


def convert_legacy_package(source: Path, destination: Path) -> Path:
    source = source.resolve()
    destination = destination.resolve()
    if destination.exists():
        raise FileExistsError(f"destination already exists: {destination}")
    manifest = yaml.safe_load((source / "manifest.yaml").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("format_version", 1) != 1:
        raise ValueError("conversion expects format_version 1")
    if not (content_version := manifest.get("content_version") or manifest.get("config_version")):
        raise ValueError("conversion requires a content version")
    manifest["format_version"] = 2
    manifest["content_version"] = content_version
    manifest["sources"] = sorted(
        path.relative_to(source).as_posix()
        for path in source.rglob("*")
        if path.is_file() and path.suffix in {".yaml", ".yml"} and path != source / "manifest.yaml"
    )
    manifest["files"] = asset_files(manifest)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="sim2-convert-", dir=destination.parent) as staging:
        package = Path(staging) / "package"
        shutil.copytree(source, package, symlinks=True)
        (package / "manifest.yaml").unlink()
        (package / "manifest.yaml").write_text(yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True), encoding="utf-8")
        after = compile_package(package)
        if not after.valid:
            raise ValueError("; ".join(after.validation["errors"]))
        package.rename(destination)
    return destination

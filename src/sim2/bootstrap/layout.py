"""Resolve the logical documents used by the compiler from one or more YAML files."""

from pathlib import Path

from .manifest import declared_document, yaml_sources


def document_reference(root: Path, manifest: dict, name: str) -> str | None:
    if manifest.get("layout") == "domains":
        if reference := manifest.get("documents", {}).get(name):
            return reference
    return name if declared_document(root, manifest, name) else None


def validate_layout(root: Path, manifest: dict) -> list[str]:
    layout = manifest.get("layout")
    documents = manifest.get("documents", {})
    if layout is None and not documents:
        return []
    if layout != "domains" or not isinstance(documents, dict):
        return ["manifest layout must be domains with a documents mapping"]
    declared = set(yaml_sources(manifest, root))
    errors = []
    used = set()
    for name, reference in documents.items():
        if not isinstance(name, str) or not isinstance(reference, str):
            errors.append("manifest.documents must map logical YAML names to source references")
            continue
        relative = Path(name)
        source, marker, section = reference.partition("#")
        if (
            relative.suffix != ".yaml" or relative.is_absolute() or ".." in relative.parts
            or name != relative.as_posix() or name == "manifest.yaml" or source not in declared
            or (marker and not section)
        ):
            errors.append(f"manifest.documents.{name}: invalid source reference {reference!r}")
        elif reference in used:
            errors.append(f"manifest.documents.{name}: duplicate source reference {reference}")
        used.add(reference)
    return errors

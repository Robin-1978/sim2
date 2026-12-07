"""Compile explicitly authored family objects, resources, grants and labels."""

from .families import Family, bind_row
from .manifest import yaml_sources
from .snapshot import package_document, record_generated
from .upgrade_guards import parse_upgrade_guards


@package_document
def family_support(root, _name, manifest):
    from .content import Sources, _read_fragment

    sources = Sources.model_validate(manifest.get("content", {}))
    declared = yaml_sources(manifest, root)
    support = {"objects": [], "resources": [], "grants": [], "result_labels": {}, "upgrade_guards": []}
    for reference in sources.support:
        family = Family.model_validate(_read_fragment(root, reference, declared))
        if family.support is None:
            raise ValueError(f"{reference} has no family support templates")
        templates = family.support.model_dump()
        for key, row in family.rows.items():
            try:
                generated = bind_row(templates, family.arguments(key, row))
                for target in ("objects", "resources", "grants"):
                    for item in generated[target]:
                        identifier = item if target == "grants" else item.get("id")
                        if not isinstance(identifier, str) or not identifier:
                            raise ValueError(f"{target} requires a nonempty identifier")
                        record_generated(root, reference, ("rows", key), target, identifier)
                        support[target].append(item)
                support["upgrade_guards"].extend(generated["upgrade_guards"])
                labels = generated["result_labels"]
                if labels.keys() & support["result_labels"].keys():
                    raise ValueError("duplicate result label identifier")
                support["result_labels"].update(labels)
            except (KeyError, ValueError) as exc:
                raise ValueError(f"{reference} rows.{key}: {exc}") from exc
    parse_upgrade_guards(support["upgrade_guards"])
    return support


def append_family_rows(body, key, rows):
    current = body.setdefault(key, [])
    existing = {item["id"] for item in current if isinstance(item, dict) and "id" in item}
    for row in rows:
        identifier = row["id"]
        if identifier in existing:
            raise ValueError(f"duplicate generated {key}: {identifier}")
        existing.add(identifier)
        current.append(row)

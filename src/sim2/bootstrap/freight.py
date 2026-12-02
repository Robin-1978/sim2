"""Derive the persistent support declarations for a package freight family."""

from .families import Family
from .manifest import yaml_sources
from .snapshot import package_document, record_generated


@package_document
def freight_support(root, _name, manifest):
    from .content import Sources, _read_fragment

    sources = Sources.model_validate(manifest.get("content", {}))
    declared = yaml_sources(manifest, root)
    support = {"objects": [], "resources": [], "initial_bt_ids": [], "shared_result_labels": {}}
    ids = set()
    for reference in sources.freight:
        family = Family.model_validate(_read_fragment(root, reference, declared))
        for key, row in family.rows.items():
            try:
                terms = family.arguments(key, row)
                parcel = terms["parcel"]
                parcel_name = terms["parcel_name"]
                load = f"carry_{key}"
                escrow = f"{load}_escrow"
                if parcel in ids or escrow in ids:
                    raise ValueError("duplicate generated parcel or escrow ID")
                ids.update((parcel, escrow))
                support["objects"].append({"id": parcel, "name": parcel_name, "type": "item", "initial_state": {}})
                support["resources"].append({
                    "id": escrow, "name": f"{parcel_name.removeprefix('在途')}的运单托管",
                    "at": terms["destination"], "initial": 0, "limits": {"min": 0, "max": terms["escrow_limit"]},
                    "project": True,
                })
                if terms["payment"] > terms["escrow_limit"]:
                    raise ValueError("payment exceeds escrow capacity")
                grants = [load, f"{load}_resume", f"{load}_return"]
                support["initial_bt_ids"].extend(grants)
                record_generated(root, reference, ("rows", key), "objects", parcel)
                record_generated(root, reference, ("rows", key), "resources", escrow)
                for grant in grants:
                    record_generated(root, reference, ("rows", key), "grants", grant)
                support["shared_result_labels"].update({
                    f"{load}_load": f"{terms['label']} · 预留一笔运单",
                    f"{load}_receive": f"{terms['label']} · 入仓结清",
                    f"{load}_return": f"撤回{parcel_name}并退款",
                })
            except (KeyError, ValueError) as exc:
                raise ValueError(f"{reference} rows.{key}: {exc}") from exc
    return support


def append_freight_rows(body, key, rows):
    current = body.setdefault(key, [])
    existing = {item["id"] for item in current if isinstance(item, dict) and "id" in item}
    if collision := existing.intersection(row["id"] for row in rows):
        raise ValueError(f"duplicate generated {key}: {', '.join(sorted(collision))}")
    current.extend(rows)

"""Derive the persistent support declarations for a package freight family."""

from .families import Family
from .manifest import yaml_sources
from .snapshot import package_document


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
                support["initial_bt_ids"].extend([load, f"{load}_resume", f"{load}_return"])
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


def preserve_in_transit_terms(store, next_actions):
    """Keep the recorded loading terms available to carriers across upgrades."""

    from copy import deepcopy
    from hashlib import sha256
    import json

    entities = store.repositories.entities
    current = {row["id"]: row for row in entities.get_definitions("action_def")}
    proposed = {row["id"]: row for row in next_actions}
    checkout = ("freight_receive", "freight_return")
    if not all(action in current and action in proposed for action in (*checkout, "freight_load")):
        return
    offers = {row["id"]: row for row in entities.get_definitions("offer_def")}
    agents = entities.list_agents()
    pending = store.repositories.activity.active_action_kinds({*checkout, "freight_load"})
    previous_guards = store.repositories.metadata.get("package_freight_checkout", {}) or {}
    guards = {}
    for kind, load in (current["freight_load"].get("variants") or {}).items():
        if not all(kind in (source[action].get("variants") or {}) for source in (current, proposed) for action in checkout):
            continue
        field = f"package_freight_{kind}"
        guarded_kinds = set(previous_guards.get(kind, []))
        regular = [current[action]["variants"][kind] for action in checkout]
        desired = [proposed[action]["variants"][kind] for action in checkout]
        stripped = [
            {**row, "requires": [
                rule for rule in row.get("requires", []) if not rule.startswith(f"actor.state.{field} !=")
            ]}
            for row in regular
        ]
        if stripped != desired:
            parcel = next((effect["item"] for effect in load.get("effects", []) if effect.get("type") == "inventory_add"), None)
            carriers = [
                actor for actor in agents
                if parcel and not actor["initial_state"].get(field) and (
                    actor.get("inventory", {}).get(parcel, 0) > 0
                    or any(pending_kind == kind for _, pending_kind in pending.get(actor["id"], ()))
                )
            ]
            if carriers:
                digest = sha256(json.dumps(stripped, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]
                version = f"{kind}_prior_{digest}"
                guarded_kinds.add(version)
                grants = []
                for action, terms, suffix in zip(checkout, stripped, ("resume", "return")):
                    prior_offer = offers.get(f"carry_{kind}_{suffix}")
                    if prior_offer is None:
                        raise ValueError(f"missing freight continuation for in-transit cargo {kind}")
                    variant = deepcopy(terms)
                    variant["requires"].append(f"actor.state.{field} == '{version}'")
                    variant.setdefault("effects", []).append({"type": "attribute_set", "attribute": field, "value": ""})
                    proposed[action]["variants"][version] = variant
                    offer = deepcopy(prior_offer)
                    offer["id"] = f"{prior_offer['id']}_prior_{digest}"
                    offer["args"]["operation"]["params"]["kind"] = version
                    offer.setdefault("entry_conditions", []).append(f"actor.state.{field} == '{version}'")
                    entities.put_definition("offer_def", offer["id"], offer)
                    grants.append(offer["id"])
                for actor in carriers:
                    actor["initial_state"][field] = version
                    actor["initial_bt_ids"] = list(dict.fromkeys([*actor.get("initial_bt_ids", []), *grants]))
                    entities.put_agent(actor["id"], actor, actor["name"])
        if guarded_kinds:
            guards[kind] = sorted(guarded_kinds)
            next_load = proposed["freight_load"].get("variants", {}).get(kind)
            if next_load is not None:
                next_load.setdefault("effects", []).append({
                    "type": "attribute_set", "attribute": field, "value": "", "only_if_present": True,
                })
            for action in checkout:
                variants = proposed[action]["variants"]
                for version in guards[kind]:
                    if version not in variants:
                        variants[version] = current[action]["variants"][version]
                    variants[kind].setdefault("requires", []).append(f"actor.state.{field} != '{version}'")
    if guards:
        store.repositories.metadata.set("package_freight_checkout", guards)

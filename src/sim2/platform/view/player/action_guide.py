"""Player-facing purposes and quotes for world-authored action guides."""

from __future__ import annotations

from typing import Any

from ....infra.storage.store import WorldStore
from ....world.actions.conditions import ConditionEngine
from ....world.action_variants import resolve_action_reference
from ...navigation import route_minutes, travel_minutes_for_distance
from ....world.reservation_amounts import reserve_amount


def _bundle(action: dict[str, Any], world: dict[str, Any], items: dict[str, str] | None = None) -> dict[str, float]:
    bundle = {}
    for item, amount in (action.get("costs", {}).get("reserve") or {}).items():
        if isinstance(amount, str) and amount.startswith("world."):
            amount = world.get(amount.removeprefix("world."))
        elif isinstance(amount, dict) and "formula" in amount:
            amount = reserve_amount(amount["formula"], world, action.get("parameter_defaults"), action.get("parameters"))
        if (items is None or item in items) and isinstance(amount, (int, float)) and not isinstance(amount, bool) and amount > 0:
            bundle[item] = amount
    return bundle


def _receives(action: dict[str, Any], world: dict[str, Any]) -> dict[str, float]:
    bundle: dict[str, float] = {}
    for effect in action.get("effects") or []:
        item, amount = effect.get("item"), effect.get("quantity")
        if isinstance(amount, str) and amount.startswith("reserved."):
            amount = _bundle(action, world).get(amount.removeprefix("reserved."))
        if effect.get("type") == "inventory_add" and item and isinstance(amount, (int, float)):
            bundle[item] = bundle.get(item, 0) + amount
    return bundle


def _production_quote(
    craft: dict[str, Any], spec: dict[str, Any], actions: dict[str, dict[str, Any]],
    world: dict[str, Any], items: dict[str, str], money: str, unit: str | None,
) -> dict[str, Any]:
    sale = resolve_action_reference(actions, spec["sale"])
    stock = spec["stock"]
    sale_cost = _bundle(sale, world)
    sale_units, sale_payment = sale_cost.get(stock), sale_cost.get(money)
    output = sum(
        effect["delta"] for effect in craft.get("effects", [])
        if effect.get("type") == "world_resource_delta" and effect.get("resource_id") == stock
        and isinstance(effect.get("delta"), (int, float))
    )
    if not (sale_units and sale_payment and output > 0):
        return {}
    purchases = {}
    for ref in spec["purchases"]:
        purchase = resolve_action_reference(actions, ref)
        price = _bundle(purchase, world).get(money)
        delivered = _receives(purchase, world)
        if price and len(delivered) == 1:
            item, quantity = next(iter(delivered.items()))
            if quantity > 0:
                purchases[item] = (price, quantity)
    for ref in spec.get("material_sales", []):
        material_sale = resolve_action_reference(actions, ref)
        payout = _receives(material_sale, world).get(money)
        outgoing = _bundle(material_sale, world, items)
        if payout and len(outgoing) == 1:
            item, quantity = next(iter(outgoing.items()))
            purchases[item] = (payout, quantity)
    materials = _bundle(craft, world, items)
    if not materials or any(item not in purchases for item in materials):
        return {}
    breakdown = []
    allocated = 0.0
    for item, used in materials.items():
        price, pack = purchases[item]
        cost = price * (used / pack)
        breakdown.append({"item": item, "label": items[item], "used": used, "pack": pack,
                          "pack_price": price, "allocated_cost": round(cost, 2)})
        allocated += cost
    revenue = output * sale_payment / sale_units
    return {
        "units": output, "unit": unit, "unit_price": round(sale_payment / sale_units, 2),
        "material_cost": round(allocated, 2), "revenue": round(revenue, 2),
        "gross_profit": round(revenue - allocated, 2),
        "gross_margin_pct": round(100 * (revenue - allocated) / revenue, 1), "materials": breakdown,
    }


def build_action_guide(
    store: WorldStore, conditions: ConditionEngine, config: dict[str, Any], player: dict[str, Any], world: dict[str, Any],
    items: dict[str, str], currency: dict[str, Any], visible_places: dict[str, Any],
    actions: list[dict[str, Any]], unavailable: list[dict[str, Any]],
) -> dict[str, Any]:
    if not config:
        return {}
    definitions = {row["id"]: row for row in store.repositories.entities.get_definitions("action_def")}
    ready = {row["ref"]: row for row in actions}
    reasons = {row["ref"]: row["reasons"] for row in unavailable}
    money = currency.get("item")
    unit = currency.get("label")

    def bundle_text(bundle: dict[str, float]) -> str:
        return "、".join(f"{n:g} {unit if item == money and unit else items.get(item, item)}"
                        for item, n in bundle.items())

    def select_action(default: str | dict, variant: dict[str, Any] | None) -> str | dict:
        if variant and conditions.evaluate(variant["when"], agent=player, world=world):
            return variant["action"]
        return default

    entries = []
    for spec in config.get("entries", []):
        if any(place not in visible_places for place in spec["places"]):
            continue
        ref = f"behavior:{spec['behavior']}"
        step_ids = spec["actions"]
        if spec.get("action_variant"):
            step_ids = [select_action(step_ids[0], spec["action_variant"]), *step_ids[1:]]
        steps = [resolve_action_reference(definitions, step) for step in step_ids]
        done = bool(spec.get("done_when")) and conditions.evaluate(spec["done_when"], agent=player, world=world)
        row = {
            "ref": ref, "group": spec["group"], "label": spec["label"], "button": spec["button"],
            "purpose": spec["purpose"], "receipt": spec.get("receipt", ""),
            "places": [visible_places[place]["name"] for place in spec["places"]],
            **({"parameters": spec["parameters"]} if "parameters" in spec else {}),
            "terms": [], "related": [f"behavior:{key}" for key in spec.get("related", [])],
            "reasons": reasons.get(ref, [])[:3], "done": done,
            "time": ready.get(ref, {}).get("time", ""),
        }
        given = [_bundle(step, world, items) for step in steps]
        taken = [_receives(step, world) for step in steps]
        for index, (cost, payment) in enumerate(zip(given, taken)):
            row["terms"].append({
                "place": row["places"][index] if len(steps) > 1 else "",
                "give": bundle_text(cost), "get": bundle_text(payment),
            })
        if spec.get("purchase") and len(steps) == 1:
            purchase = resolve_action_reference(definitions, select_action(spec["purchase"], spec.get("purchase_variant")))
            purchase_price = _bundle(purchase, world, items).get(money)
            purchase_yield = _receives(purchase, world)
            allocated = spec.get("allocate_batch_cost") is True
            for item, sale_amount in given[0].items():
                units = purchase_yield.get(item)
                if units and (allocated or sale_amount % units == 0) and purchase_price and money in taken[0]:
                    cost = purchase_price * (sale_amount / units)
                    revenue = taken[0][money]
                    row["resale"] = {"cost": cost, "revenue": revenue, "margin": revenue - cost, "unit": unit}
                    if allocated:
                        row["resale"].update(cost=round(cost, 2), margin=round(revenue - cost, 2), allocated=True)
                    break
        if len(steps) == 2 and money in given[0] and money in taken[1]:
            row["resale"] = {"cost": given[0][money], "revenue": taken[1][money],
                             "margin": taken[1][money] - given[0][money], "unit": unit}
        if spec.get("production_quote") and money:
            quote = _production_quote(steps[0], spec["production_quote"], definitions, world, items, money, unit)
            if quote:
                row["production_quote"] = quote
        edit = next((effect for effect in steps[-1].get("effects", [])
                     if effect.get("type") == "route_edit" and effect.get("distance")), None)
        crossing = resolve_action_reference(definitions, spec["crossing"]) if spec.get("crossing") else {}
        if edit or crossing:
            origin = edit["from"] if edit else spec["places"][0]
            destination = edit["to"] if edit else next(
                (effect.get("location_id") for effect in crossing.get("effects", [])
                 if effect.get("type") == "location_set"), None,
            )
            if origin in visible_places and destination in visible_places:
                old = route_minutes(store, origin, destination, agent=player)
                new = (min(old, travel_minutes_for_distance(store, edit["distance"], agent=player))
                       if edit else crossing["duration"]["minutes"])
                row["route"] = {"from": visible_places[origin]["name"], "to": visible_places[destination]["name"],
                                "before": old, "after": new, "fee": bundle_text(_bundle(crossing, world, items))}
                if crossing:
                    row["route"].update({"usual_label": spec.get("usual_label", "普通路线"),
                                         "crossing_label": spec.get("crossing_label", "捷径")})
        entries.append(row)
    return {"groups": config.get("groups", {}), "entries": entries}

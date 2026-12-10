"""Build legal drafts for preparing, staffing and trading a crossing."""

from __future__ import annotations


def road_service_orders(view: dict) -> dict:
    faction, now = view["faction"], view["world_second"]
    definition = view["factions"][faction]
    operations = {}
    for edge, opportunity in view.get("gate_logistics", {}).items():
        site, owner = opportunity["site"], opportunity["owner"]
        preferred = site == definition["preferred_gate"]
        rival = view["factions"].get(owner, {})
        likely_market = owner and owner != faction and (opportunity["mode"] != "open" or rival.get("policy") == "trade")
        future_market = any(spec["preferred_gate"] == site and spec["policy"] == "trade" and other != faction
                            for other, spec in view["factions"].items())
        drafts = {}
        operating = owner == faction or preferred and not owner and definition["policy"] == "trade"
        if operating and not opportunity["own_post"]:
            posts = [u["id"] for u in view["units"].values() if u["faction"] == faction and u["kind"] == "guard"
                     and not (u["leg"] or u["replacement"] or u["job"] or u["hungry"])
                     and (u["cargo"].get("grain") or u["node"] == definition["home"] and
                          view["stocks"][definition["home"]].get("grain", 0))]
            if posts:
                drafts["garrison"] = command("guard", posts[0], target=site)
        if operating or likely_market or future_market and definition["policy"] == "cooperation":
            if quote := choose_carrier(view, opportunity["wood_quotes"]):
                unit, terms = quote
                drafts["stage_toll_wood"] = freight(view, unit, terms, site, "wood", return_node=definition["home"])
        for guard, quotes in opportunity["grain_quotes"].items():
            if quote := choose_carrier(view, quotes):
                unit, terms = quote
                shortage = view["units"][guard]["supply"]["shortage_at"]
                drafts.setdefault("relief", {})[guard] = {
                    "arrives": now + terms["seconds"], "shortage_at": shortage,
                    "draft": freight(view, unit, terms, site, "grain", recipient=guard, return_node=definition["home"]),
                }
        if owner == faction:
            if opportunity["mode"] == "open":
                drafts["require_permits"] = command("set_gate", edge, mode="restricted")
            buyers = [u for u in opportunity["traffic"] if u["faction"] not in opportunity["permits_by_party"]]
            if buyers and opportunity["escrow_ready"]:
                drafts["offer"] = [command("offer_permit", edge, partner=u["faction"], units=[u["unit"]],
                                           fee=view["permit_fee"], duration=view["permit_seconds"])
                                   for u in buyers]
        if opportunity["buyer_trips"] and opportunity["escrow_ready"]:
            requests = {}
            for wagon, quote in opportunity["buyer_trips"].items():
                unit = view["units"][wagon]
                crossing = quote["outbound"] or quote["return"]
                if not crossing or not crossing["covered"]:
                    continue
                job = unit.get("job") or {}
                condition = {}
                if job.get("kind") == "delivery" and job["details"]["phase"] in {"load", "outbound"}:
                    if not (delivery := quote.get("delivery")):
                        continue
                    condition["delivery_order"] = delivery["order"]
                requests[wagon] = command("offer_permit", edge, partner=owner, units=[wagon], fee=view["permit_fee"],
                                          duration=view["permit_seconds"], **condition)
            if requests:
                drafts["request"] = requests
        if drafts or opportunity["wood_in_transit"] or opportunity["buyer_trips"]:
            operations[edge] = {key: opportunity[key] for key in (
                "site", "owner", "mode", "contested", "wood", "escrow_required", "escrow_ready",
                "wood_in_transit", "traffic", "buyer_trips", "own_post", "own_post_fed_until")}
            operations[edge]["drafts"] = drafts
    return operations


def command(action: str, object_id: str, **parameters: object) -> dict:
    return {"action": action, "object_id": object_id, "parameters": parameters}


def choose_carrier(view: dict, quotes: dict) -> tuple[str, dict] | None:
    if not quotes:
        return None
    return min(quotes.items(), key=lambda entry: (view["units"][entry[0]]["kind"] != "worker", entry[1]["seconds"], entry[0]))


def freight(view: dict, unit: str, terms: dict, target: str, resource: str, *,
            recipient: str = "", return_node: str = "") -> dict:
    if terms["source"] == target:
        result = (command("transfer", unit, recipient=recipient, resource=resource, amount=terms["amount"])
                  if recipient else command("unload", unit, resource=resource, amount=terms["amount"]))
    else:
        result = command("haul", unit, source=terms["source"], target=target, resource=resource, amount=terms["amount"],
                         already_loaded=terms["already_loaded"], recipient=recipient, return_node=return_node)
    if active := view["units"][unit]["job"]:
        result["replaces"] = active["command_id"]
    return result

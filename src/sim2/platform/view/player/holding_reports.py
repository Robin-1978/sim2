"""Operating notes and cash receipts for configured player businesses."""

from __future__ import annotations

from typing import Any

from ....infra.storage.store import WorldStore
from ....world.actions.conditions import ConditionEngine
from ...action_catalogs import catalog_entries, entry_location
from ...navigation import generic_player_travel_enabled, route_minutes


def market_travel(destination: str, minutes: int) -> dict[str, Any] | None:
    if minutes <= 0:
        return None
    return {
        "ref": "behavior:travel", "kind": "travel",
        "parameters": {"location_id": destination},
    }


def market_report(
    store: WorldStore, conditions: ConditionEngine, spec: dict[str, Any], player: dict[str, Any], world: dict[str, Any],
    clock: dict[str, Any], visible_places: dict[str, Any],
) -> list[dict[str, Any]]:
    results = []
    origin = (player.get("initial_state") or {}).get("location_id")
    inventory = player.get("inventory") or {}
    minute = int(clock.get("minute_of_day", 0))
    context = {**clock, "calendar_day": clock.get("day"), "location_id": origin, "inventory": inventory}
    wanted = set(spec.get("entries") or [])
    travel_enabled = generic_player_travel_enabled(store)
    for entry in catalog_entries(store, spec["catalog"]):
        if entry["id"] not in wanted:
            continue
        place = entry_location(entry)
        if place not in visible_places:
            continue
        quote = entry["quote"]
        reserves = entry["costs"]["reserve"]
        units = reserves[quote["item"]]
        paid = reserves[quote["account"]]
        carried = inventory.get(quote["item"], 0)
        travel = route_minutes(store, origin, place, agent=player)
        if minute < quote["from_minute"]:
            status = "pending"
        elif minute + travel + spec["settlement_minutes"] >= quote["until_minute"]:
            status = "closed"
        elif world.get(quote["stock"], 0) > quote["stock_limit"]:
            status = "stocked"
        elif world.get(quote["account"], 0) < paid:
            status = "no_budget"
        elif carried < units:
            status = "need_goods"
        elif place != origin and travel <= 0:
            status = "unreachable"
        elif any(not conditions.evaluate(requirement, agent=player, world=world, context=context)
                 for requirement in entry.get("requires", [])):
            status = "busy"
        else:
            status = "ready" if place == origin else "travel"
        results.append({
            "id": entry["id"], "label": entry["label"], "item": quote["item"], "purpose": quote["purpose"],
            "location_id": place, "units": units, "paid": paid, "carried": carried, "status": status,
            "buyer": store.repositories.entities.get_entity(quote["buyer"])["name"],
            "travel_minutes": travel, "settlement_minutes": spec["settlement_minutes"],
            "travel_action": market_travel(place, travel) if travel_enabled and status == "travel" else None,
            "from_minute": quote["from_minute"], "until_minute": quote["until_minute"],
        })
    return results


def holding_reports(
    store: WorldStore, conditions: ConditionEngine, holdings: dict[str, Any], player: dict[str, Any],
    world: dict[str, Any], clock: dict[str, Any], visible_places: dict[str, Any],
) -> dict[str, Any]:
    reports = {}
    repositories = store.repositories
    for plot in holdings.get("plots", []):
        desk = plot.get("desk")
        if not desk or not world.get(plot["opened"]) or plot["location"] not in visible_places:
            continue
        if plot.get("owner_property") and world.get(plot["owner_property"]) != player["id"]:
            continue
        notes = [
            note["text"] for note in desk.get("notes", [])
            if conditions.evaluate(note["when"], agent=player, world=world, context=clock)
        ]
        ledger = desk.get("ledger", {})
        receipts = []
        since = world.get(plot["receipt_after_property"]) if plot.get("receipt_after_property") else None
        for event in repositories.events.recent_events_by_types(list(ledger), limit=16, since_minute=since):
            spec = ledger[event["event_type"]]
            selectors = spec.get("actions") or []
            action_ref = {"action": event.get("action_id"), "kind": (event.get("parameters") or {}).get("kind")}
            if selectors and event.get("action_id") not in selectors and action_ref not in selectors:
                continue
            if any(event.get(key) != value for key, value in (spec.get("match") or {}).items()):
                continue
            audience = event.get("audience") or []
            if audience and player["id"] not in audience and "player" not in audience:
                continue
            amount = event.get(spec["amount"])
            if not isinstance(amount, (int, float)) or isinstance(amount, bool) or amount <= 0:
                continue
            actor = ""
            actor_id = event.get(spec.get("buyer")) or event.get("actor_id")
            if actor_id:
                try:
                    actor = repositories.entities.get_entity(actor_id)["name"]
                except KeyError:
                    pass
            receipts.append({
                "event_id": event["event_id"], "minute": event["world_minute"], "actor": actor, "label": spec["label"],
                "amount": -amount if spec.get("expense") else amount,
                **({"sale": True, "units": event.get("units"), "item": event.get("item_id")}
                   if spec.get("sale") else {}),
            })
            if len(receipts) == 4:
                break
        milestones = []
        for step in desk.get("milestones", [])[:4]:
            if step.get("event"):
                done = bool(repositories.events.recent_events_by_types(
                    [step["event"]], action_ids=step.get("actions") or (), limit=1,
                ))
            else:
                done = conditions.evaluate(step["when"], agent=player, world=world, context=clock)
            milestones.append({"label": step["label"], "done": done, "next": step.get("next", "")})
        reports[plot["id"]] = {"notes": notes[:3], "receipts": receipts, "milestones": milestones}
        if counter := plot.get("scene_counter"):
            closed = counter.get("closed_when")
            reports[plot["id"]]["counter_closed"] = bool(closed and conditions.evaluate(
                closed, agent=player, world=world, context={**clock, "world_minute": clock.get("minute", 0)},
            ))
            sale_types = [kind for kind, spec in ledger.items() if spec.get("sale")]
            for report_key, oldest in (("first_sale", True), ("latest_sale", False)):
                candidates = repositories.events.recent_events_by_types(
                    sale_types, location_id=plot["location"], since_minute=since, public_only=True,
                    oldest_first=oldest, limit=8,
                )
                sale = next((row for row in candidates if row.get("seller_id") in (None, player["id"])
                             and type(row.get(ledger[row["event_type"]]["amount"])) in (int, float)
                             and row[ledger[row["event_type"]]["amount"]] > 0), None)
                if sale is None:
                    continue
                buyer = sale.get("buyer_id") or sale.get("actor_id")
                try:
                    buyer_name = repositories.entities.get_entity(buyer)["name"] if buyer else ""
                except KeyError:
                    buyer_name = ""
                reports[plot["id"]][report_key] = {
                    "event_id": sale["event_id"], "minute": sale["world_minute"], "amount": sale[ledger[sale["event_type"]]["amount"]],
                    "actor": buyer_name, "label": ledger[sale["event_type"]]["label"],
                    "units": sale.get("units"), "item": sale.get("item_id"),
                }
            reports[plot["id"]]["counter_notes"] = [
                note["text"] for note in counter.get("notes", [])
                if conditions.evaluate(note["when"], agent=player, world=world, context=clock)
            ]
        if plot.get("stations") and generic_player_travel_enabled(store):
            origin = player["initial_state"]["location_id"]
            reports[plot["id"]]["return_travel"] = market_travel(
                plot["location"], route_minutes(store, origin, plot["location"], agent=player),
            )
        if market := plot.get("market"):
            report = reports[plot["id"]]
            report["market"] = market_report(store, conditions, market, player, world, clock, visible_places)
            prepare = (market.get("prepare") or {}).get("location")
            if prepare in visible_places and generic_player_travel_enabled(store):
                origin = (player.get("initial_state") or {}).get("location_id")
                report["market_prepare_travel"] = market_travel(prepare, route_minutes(store, origin, prepare, agent=player))
    return reports

"""Operating notes and cash receipts for configured player businesses."""

from __future__ import annotations

from typing import Any


def holding_reports(
    platform: Any, holdings: dict[str, Any], player: dict[str, Any],
    world: dict[str, Any], clock: dict[str, Any], visible_places: dict[str, Any],
) -> dict[str, Any]:
    reports = {}
    repositories = platform.store.repositories
    for plot in holdings.get("plots", []):
        desk = plot.get("desk")
        if not desk or not world.get(plot["opened"]) or plot["location"] not in visible_places:
            continue
        if plot.get("owner_property") and world.get(plot["owner_property"]) != player["id"]:
            continue
        notes = [
            note["text"] for note in desk.get("notes", [])
            if platform.conditions.evaluate(note["when"], agent=player, world=world, context=clock)
        ]
        ledger = desk.get("ledger", {})
        receipts = []
        since = world.get(plot["receipt_after_property"]) if plot.get("receipt_after_property") else None
        for event in repositories.events.recent_events_by_types(list(ledger), limit=16, since_minute=since):
            spec = ledger[event["event_type"]]
            if spec.get("actions") and event.get("action_id") not in spec["actions"]:
                continue
            audience = event.get("audience") or []
            if audience and player["id"] not in audience and "player" not in audience:
                continue
            amount = event.get(spec["amount"])
            if not isinstance(amount, (int, float)) or isinstance(amount, bool) or amount <= 0:
                continue
            actor = ""
            if event["actor_id"]:
                try:
                    actor = repositories.entities.get_entity(event["actor_id"])["name"]
                except KeyError:
                    pass
            receipts.append({
                "minute": event["world_minute"], "actor": actor, "label": spec["label"],
                "amount": -amount if spec.get("expense") else amount,
            })
            if len(receipts) == 4:
                break
        reports[plot["id"]] = {"notes": notes[:3], "receipts": receipts}
    return reports

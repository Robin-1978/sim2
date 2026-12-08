"""Player-facing encounters assembled from committed public events."""

from __future__ import annotations

from ....infra.storage.store import WorldStore
from ....world.actions.conditions import ConditionEngine

def player_encounters(store: WorldStore, conditions: ConditionEngine, specs: dict, player: dict, clock: dict, world: dict,
                      places: dict, watch: dict) -> list[dict]:
    repo = store.repositories
    rows = []
    for key, spec in specs.items():
        history = {}
        executions = {}
        current = None
        evidence = set()
        for stage in spec["stages"]:
            if stage["location"] not in places:
                continue
            receipt = None
            if stage.get("event"):
                match = dict(stage.get("match") or {})
                receipt = next(iter(repo.events.recent_events_by_types(
                    [stage["event"]], actor_id=match.pop("actor_id", None),
                    payload_fields=match, public_only=True,
                    through_minute=clock["minute"], limit=1,
                )), None)
                if not receipt:
                    continue
                evidence.add(receipt["event_id"])
                if receipt["event_id"] not in history and receipt.get("execution_id") and receipt.get("actor_id"):
                    execution = next(iter(repo.events.recent_events_by_types(
                        ["behavior.started"], actor_id=receipt["actor_id"],
                        payload_fields={"execution_id": receipt["execution_id"]}, limit=1,
                    )), {})
                    executions[receipt["event_id"]] = (execution.get("decision") or {}).get("source")
                history.setdefault(receipt["event_id"], {
                    "id": receipt["event_id"], "minute": receipt["world_minute"],
                    "title": stage["title"], "text": receipt.get("summary") or stage["text"],
                    "place_id": receipt.get("location_id") if receipt.get("location_id") in places else stage["location"],
                    "mine": bool(stage.get("player_field") and receipt.get(stage["player_field"]) == player["id"]),
                    "model_decision": executions.get(receipt["event_id"]) == "llm",
                })
            if stage.get("history_only"):
                continue
            if stage.get("when") and not conditions.evaluate(
                stage["when"], agent=player, world=world, context=clock,
            ):
                continue
            current = stage
        if current is None:
            continue

        directions = [direction for direction in watch.get("directions", [])
                      if evidence.intersection(direction.get("linked_evidence_ids", []))]
        direction_ids = {direction["id"] for direction in directions}
        chapters = [chapter for chapter in watch.get("story_chapters", [])
                    if chapter["event_type"].startswith("story.")
                    and (chapter.get("direction_id") in direction_ids
                         or any(item["id"] in evidence for item in chapter["evidence"]))]
        related = [
            item for item in watch.get("role_receipts", [])
            if item.get("source_id") in evidence
            or evidence.intersection(item["evidence_ids"])
        ]
        chapter_ids = {chapter["event_id"] for chapter in chapters}
        related = [item for item in related if item["id"] not in chapter_ids]
        related.extend({"id": chapter["event_id"], "role": "story", "title": chapter["title"],
                        "summary": chapter["summary"], "direction_id": chapter.get("direction_id")}
                       for chapter in chapters)
        related.sort(key=lambda item: item["id"], reverse=True)
        deadline = current.get("deadline")
        place_id = current["location"]
        people = [{"id": actor_id, "name": repo.entities.get_entity(actor_id)["name"]}
                  for actor_id in current.get("residents", [])]
        rows.append({
            "id": key, "title": spec["title"], "headline": current["title"], "text": current["text"],
            "notice_at": [location for location in spec["notice_at"] if location in places],
            "place_id": place_id, "place": places[place_id]["name"], "people": people,
            "choices": [{**choice, "place": places[choice["location"]]["name"]}
                        for choice in current.get("choices", []) if choice["location"] in places],
            "deadline": world[deadline["property"]] + deadline["minutes"] if deadline else None,
            "finished": bool(current.get("finished")),
            "history": [{**item, "place": places[item["place_id"]]["name"]}
                        for item in sorted(history.values(), key=lambda item: item["id"])],
            "directions": [{field: direction[field] for field in
                            ("id", "objective", "status", "stage", "choice") if field in direction}
                           for direction in directions[:2]],
            "changes": [{**item, "place": places.get(item.get("place_id"), {}).get("name", "")}
                        for item in related[:6]],
        })
    return rows

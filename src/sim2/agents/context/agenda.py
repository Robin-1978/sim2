"""Build the Director’s bounded briefing from public world evidence."""

from collections import Counter
import re
from typing import Any

from ...world.evolution.observation import bind_observation_match

LIVE_RECEIPTS = (
    "behavior.completed", "behavior.failed", "behavior.denied", "relationship.changed", "trade.accepted",
    "resource.transferred", "entity.created", "world.change.route", "world.rule.followed",
)
EVENT_FIELDS = (
    "event_id", "event_type", "world_minute", "actor_id", "location_id", "target_id",
    "buyer_id", "seller_id", "resource_id", "account_id", "item_id", "units", "paid", "amount", "behavior_id",
    "execution_id", "correlation_id", "project_id", "order_id", "session_id", "stall", "repair_cost", "sales",
    "delta", "before", "after",
    "action_id", "entity_id", "rule_id", "status", "result", "summary", "fact", "reason", "failure_reason",
)
SIMPLE_GUARD = re.compile(r"precondition failed: (world\.[a-zA-Z_]\w*)\s*(<=|>=|==|!=|<|>)\s*(-?\d+(?:\.\d+)?)$")
INVERSE_COMPARISON = {"<": ">=", "<=": ">", ">": "<=", ">=": "<", "==": "!=", "!=": "=="}
def public_evidence(event: dict) -> bool:
    return event.get("visibility") in (None, "public") and not any(
        event.get(key) for key in ("audience", "private", "recipient_id", "target_agent_id")
    ) and not event["event_type"].startswith(("memory.", "agent.", "interaction.", "director.issue."))


def project_event(event: dict) -> dict:
    projected = {key: (event[key][:260] if isinstance(event[key], str) else event[key])
                 for key in EVENT_FIELDS if type(event.get(key)) in (str, int, float)}
    outcome = event.get("outcome") or {}
    if "location_id" not in projected and isinstance(outcome, dict):
        actual = outcome.get("actual") or {}
        if isinstance(actual, dict) and isinstance(actual.get("location"), str):
            projected["location_id"] = actual["location"]
    if failure := SIMPLE_GUARD.fullmatch(str(event.get("result") or "")):
        field, comparator, value = failure.groups()
        projected["failure_implies"] = f"At the failed check, {field} {INVERSE_COMPARISON[comparator]} {value}"
    return projected


def _declared_receipts(repo: Any, field_types: dict[str, dict], watched: set[str]) -> dict[str, list[str]]:
    """Expose receipt field types and declared locations before their first occurrence."""
    effects = []
    actions = repo.entities.get_definitions("action_def")
    for action in actions:
        variants = (action.get("variants") or {}).values()
        for spec in [action, *variants]:
            effects.extend(spec.get("effects") or [])
    world = repo.metadata.world_properties()
    locations: dict[str, set[str]] = {}
    for effect in effects:
        if not isinstance(effect, dict) or (effect.get("type") or effect.get("op")) != "public_event":
            continue
        name = effect.get("event")
        if not isinstance(name, str) or name not in watched:
            continue
        known = field_types.setdefault(name, {"actor_id": "str"})
        for key in ("actor_id", "location_id", "execution_id", "correlation_id"):
            known.setdefault(key, "str")
        data = effect.get("data") or {}
        place = data.get("location_id")
        if isinstance(place, str) and place.isidentifier():
            locations.setdefault(name, set()).add(place)
        for field, value in data.items():
            if field.isidentifier() and type(value) in (str, int, float):
                if isinstance(value, str) and value.startswith("world."):
                    value = world.get(value.removeprefix("world."), value)
                kind = "int" if isinstance(value, str) and value.startswith("reserved.") else type(value).__name__
                known.setdefault(field, kind)
    return {event: sorted(places)[:6] for event, places in locations.items()}


def director_briefing(repo: Any, config: dict, state: dict, minute: int, latest: int, active: set[str]) -> tuple[dict, dict, dict]:
    cursor = state.get("review_cursor", 0)
    types = list(dict.fromkeys([*config.get("context_events", []), *repo.events.recent_event_types(minute), *LIVE_RECEIPTS]))
    types = [name for name in types if not name.startswith((
        "memory.", "agent.", "interaction.", "director.", "story.", "action.", "tick.", "world_minute.",
    )) and name not in {"behavior.started", "world.tick", "world.clock"}]
    # Read by type so an abundant event cannot crowd out a scarce one.
    by_type = {}
    fields: dict[str, dict] = {}
    trends = []
    for name in types:
        recent = repo.events.recent_events_by_types(
            [name], limit=18, since_minute=max(0, minute - config["window_minutes"]),
            before_event_id=latest + 1, through_minute=minute, public_only=True,
        )
        visible = [event for event in recent if public_evidence(event)]
        if visible:
            fresh = [event for event in visible if event["event_id"] > cursor]
            if fresh:
                trends.append({"event": name, "recent_samples": len(visible), "new_samples": len(fresh),
                               "locations": dict(Counter(x.get("location_id") or "unspecified" for x in visible))})
            distinct = {}
            for event in visible:
                distinct.setdefault((event.get("location_id"), event.get("actor_id")), event)
            by_type[name] = list(distinct.values())[:4]
            fields[name] = {key: type(value).__name__ for event in visible for key, value in project_event(event).items()
                            if key not in {"event_id", "event_type", "world_minute", "summary", "fact", "reason",
                                           "result", "failure_implies"}}
    for name in LIVE_RECEIPTS:
        standard = fields.setdefault(name, {})
        known_keys = ["actor_id", "location_id"]
        if name.startswith("behavior."):
            known_keys.extend(("behavior_id", "action_id"))
        for key in known_keys:
            standard.setdefault(key, "str")
    declared_locations = _declared_receipts(repo, fields, set(config.get("context_events", [])) | set(fields))
    urgent = set(config.get("replan_on", []))
    sampled = []
    for rank in range(4):
        round_events = [group[rank] for group in by_type.values() if rank < len(group)]
        sampled.extend(sorted(round_events, key=lambda x: (x["event_type"] in urgent, x["event_id"] > cursor,
                                                          x["event_id"]), reverse=True))
    by_id = {row["event_id"]: row for row in sampled[:36]}
    issues = state.get("issues", {})
    pending = sorted((x for x in issues.values() if x["status"] in active),
                     key=lambda x: (not bool(x.get("candidates")), x["expires"], x.get("review_at", x["created"]), x["id"]))
    closed = sorted((x for x in issues.values() if x["status"] not in active), key=lambda x: x["created"], reverse=True)
    shown = [*pending[:12], *closed[:4]]
    subject_ids = {value for event in by_id.values() for key, value in project_event(event).items()
                   if key.endswith("_id") and isinstance(value, str)}
    entities = {}
    for identifier in sorted(subject_ids):
        try:
            entity = repo.entities.get_entity(identifier)
        except KeyError:
            continue
        entities[identifier] = {"name": entity["name"], "type": entity["entity_type"]}
    review_issues = []
    for issue in shown:
        view = {key: issue[key] for key in (
            "id", "version", "question", "status", "subjects", "priority", "receipt_ids", "evidence_ids",
            "observations", "observation_feedback", "outcome_kind", "result", "god_result", "obstacle", "expires",
            "topic_key", "scope_id", "progress", "expiry_reason",
        ) if key in issue}
        if issue.get("candidates") and issue["status"] in active:
            view["candidates"] = [
                {**candidate, "candidate_id": key, "receipts": [project_event(row) for row in repo.events.events_by_ids(candidate["receipt_ids"])
                                           if public_evidence(row)]}
                for key, candidate in issue["candidates"].items()
            ]
        review_issues.append(view)
    briefing = {"minute": minute, "events": [project_event(x) for x in sorted(by_id.values(), key=lambda x: x["event_id"])],
                "trends": trends[:24], "omitted_samples": max(0, len(sampled) - 36),
                "issues": review_issues,
                "world_conditions": {key: val for key, val in repo.metadata.world_properties().items()
                                     if key in config.get("context_properties", [])},
                "previous_world_conditions": state.get("previous_world_conditions") or {},
                "entities": entities, "receipt_fields": fields, "declared_receipt_locations": declared_locations}
    if feedback := state.get("validation_error"):
        briefing["previous_review_feedback"] = feedback
    return briefing, by_id, fields


def receipt_links(gaps: list[dict], evidence: dict[int, dict], fields: dict) -> list[dict]:
    """Show eligible observation paths bound to actual receipts in this briefing."""
    links = []
    for gap in gaps:
        if not (observation := gap.get("observe")):
            continue
        for source in gap["events"]:
            source_id = source["event_id"]
            if source_id not in evidence:
                continue
            stages = []
            for stage in [observation, *observation.get("then", [])]:
                event = stage["event"]
                match = bind_observation_match(stage, source)
                if event not in fields or match is None or not match.keys() <= fields[event].keys():
                    break
                stages.append({"event": event, "match": match, "count": stage.get("count", 1)})
            else:
                links.append({"source_event_id": source_id, "label": gap["label"], "expected_receipts": stages})
                if len(links) >= 8:
                    return links
    return links

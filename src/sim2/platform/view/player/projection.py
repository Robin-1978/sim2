"""Build the authorized player scene and its world-facing choices."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from ....infra.storage.store import WorldStore
from ....world.player_template import PlayerTemplateError, parse_player_template
from ....world.ui_text import UiText
from ...map_view import build_map_view
from ...navigation import generic_player_travel_enabled, route_distance
from ...perception.service import PerceptionService
from ...projects import ProjectService
from ...rule_runtime import RuntimeRules
from ...timeline import build_timeline, chronicle_event_types
from ..compiler import AgentViewCompiler
from .action_guide import build_action_guide
from .encounters import player_encounters
from .holding_reports import holding_reports
from .player_requirements import explain_requirement, player_goal_blocker
from .scene_life import city_watch, player_return_visits, player_pursuits, portrait_url, scene_opportunities, scene_people, street_scene


def _player_chapter(player_view: PlayerViewService, player_id: str) -> dict[str, Any] | None:
    """Prefer a configured ending, then an emergent Story beat, then an anchor.

    A situation anchor is not a plot branch.  It is a fixed, read-only
    narration of a validated public fact used when no model-driven Story beat
    exists.  It never mutates world state or gates behavior.  A configured
    season ending stays visible after the final route opens; Story beats take
    precedence over opening anchors for the audience they were addressed to.
    """

    events_repo = player_view.store.repositories.events
    event = events_repo.latest_chapter_for_player(player_id)
    ending = _configured_ending(player_view, player_id, event)
    if ending is not None:
        return ending

    if event:
        title = str(event.get("title") or event.get("summary") or event.get("beat_id") or "当前篇章")
        return {
            "id": str(event.get("beat_id") or title),
            "title": title,
            "summary": str(event.get("summary") or event.get("fact") or ""),
            "goal_hint": str(event.get("goal_hint") or ""),
            "event_type": "story.beat.activated",
            "event_id": int(event.get("event_id", 0) or 0),
            "world_minute": int(event.get("world_minute", 0) or 0),
            "kind": "story",
        }

    story = player_view.store.repositories.metadata.get("story", {}) or {}
    root = story.get("story", story) if isinstance(story, dict) else {}
    window = root.get("situation_anchor_window_minutes")
    if isinstance(window, (int, float)) and not isinstance(window, bool):
        current_minute = int(player_view.store.repositories.metadata.get("world_minute", 0) or 0)
        if current_minute > int(window):
            return None
    anchors = root.get("situation_anchors") or root.get("fallback_chapters") or []
    anchors = [
        item for item in anchors
        if isinstance(item, dict) and item.get("id")
    ]
    if not anchors:
        return None
    triggers: dict[str, list[dict[str, Any]]] = {}
    for anchor in anchors:
        event_types = anchor.get("trigger_events") or []
        if isinstance(event_types, str):
            event_types = [event_types]
        if anchor.get("trigger_event"):
            event_types = list(event_types) + [anchor["trigger_event"]]
        for event_type in event_types:
            triggers.setdefault(str(event_type), []).append(anchor)
    if not triggers:
        return None
    for event in events_repo.recent_events_by_types(list(triggers), limit=40):
        for anchor in triggers.get(str(event.get("event_type") or ""), []):
            return {
                "id": str(anchor["id"]),
                "title": str(anchor.get("title") or anchor["id"]),
                "summary": str(anchor.get("summary") or ""),
                "goal_hint": str(anchor.get("goal_hint") or ""),
                "event_type": str(event.get("event_type") or ""),
                "event_id": int(event.get("event_id", 0) or 0),
                "world_minute": int(event.get("world_minute", 0) or 0),
                "kind": "situation",
            }
    return None


def _configured_ending(player_view: PlayerViewService, player_id: str, chapter: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return the first configured season ending whose condition is true."""

    story = player_view.store.repositories.metadata.get("story", {}) or {}
    root = story.get("story", story) if isinstance(story, dict) else {}
    endings = root.get("endings") or []
    if not isinstance(endings, list) or not endings:
        return None
    try:
        agent = player_view.store.repositories.entities.get_agent(player_id)
    except KeyError:
        agent = {}
    world = player_view.store.repositories.metadata.get("world_properties", {}) or {}
    for ending in endings:
        if not isinstance(ending, dict) or not ending.get("id"):
            continue
        condition = str(ending.get("condition") or "").strip()
        try:
            visible = not condition or player_view.decision.conditions.evaluate(
                condition, agent=agent, target={}, world=world, context={},
            )
        except Exception:
            visible = False
        if not visible:
            continue
        trigger_event = str(ending.get("trigger_event") or "").strip()
        trigger_id = 0
        if trigger_event:
            trigger_rows = player_view.store.repositories.events.recent_events_by_types([trigger_event], limit=1)
            trigger_id = int((trigger_rows[0].get("event_id", 0) if trigger_rows else 0) or 0)
            if trigger_id and chapter and chapter["event_id"] > trigger_id:
                return None
        return {
            "id": str(ending["id"]),
            "title": str(ending.get("title") or ending["id"]),
            "summary": str(ending.get("summary") or ""),
            "goal_hint": str(ending.get("goal_hint") or ""),
            "stats": [
                {
                    "property": str(item.get("property")),
                    "label": str(item.get("label") or ""),
                }
                for item in (ending.get("stats") or [])
                if isinstance(item, dict) and item.get("property")
            ],
            "event_type": "story.ending",
            "event_id": trigger_id,
            "world_minute": int(player_view.store.repositories.metadata.get("world_minute", 0) or 0),
            "kind": str(ending.get("kind") or "ending"),
            "ended": ending.get("kind") != "stage",
        }
    return None


def _condition_holds(player_view: PlayerViewService, agent: dict[str, Any], condition: str, *, world: dict[str, Any]) -> bool:
    text = str(condition or "").strip()
    if not text:
        return True
    try:
        return bool(player_view.decision.conditions.evaluate(
            text, agent=agent, target={}, world=world, context={},
        ))
    except Exception:
        return False


def _onboarding_contract_done(player_view: PlayerViewService, agent: dict[str, Any], step: dict[str, Any], *, world: dict[str, Any]) -> bool:
    """Evaluate one onboarding step's declarative completion contract."""

    contract = step.get("complete_when")
    if isinstance(contract, dict):
        condition = str(contract.get("condition") or "").strip()
        if condition and _condition_holds(player_view, agent, condition, world=world):
            return True
        event_type = str(contract.get("event_type") or "").strip()
        if event_type:
            count = max(1, int(contract.get("count", 1) or 1))
            match = contract.get("match") if isinstance(contract.get("match"), dict) else None
            distinct_by = contract.get("distinct_by") if isinstance(contract.get("distinct_by"), list) else None
            actor_id = str(agent.get("id") or "") if contract.get("self_only") else ""
            return player_view.store.repositories.events.matching_event_count(
                event_type=event_type,
                match=match,
                distinct_by=distinct_by,
                actor_id=actor_id,
            ) >= count
    done_when = str(step.get("done_when") or "").strip()
    return bool(done_when) and _condition_holds(player_view, agent, done_when, world=world)


def _onboarding_checklist(player_view: PlayerViewService, agent: dict[str, Any]) -> list[dict[str, Any]]:
    """Project the current three onboarding steps with done/current state.

    The selection is intentionally small: the current pending step plus the
    next pending steps.  Completion is declared by the world package through
    ``complete_when`` or ``done_when``; the player_view only evaluates it.
    """

    rules = player_view.store.repositories.metadata.get("rules", {}) or {}
    steps = rules.get("onboarding") if isinstance(rules, dict) else []
    if not isinstance(steps, list) or not steps:
        return []
    window = rules.get("onboarding_window_minutes") if isinstance(rules, dict) else None
    if isinstance(window, (int, float)) and not isinstance(window, bool):
        current_minute = int(player_view.store.repositories.metadata.get("world_minute", 0) or 0)
        if current_minute > int(window):
            return []
    world = player_view.store.repositories.metadata.get("world_properties", {}) or {}
    configured = [item for item in steps if isinstance(item, dict) and item.get("id")]
    if not configured:
        return []
    rows: list[dict[str, Any]] = []
    current_index = None
    for index, raw in enumerate(configured):
        done = _onboarding_contract_done(player_view, agent, raw, world=world)
        visible = _condition_holds(player_view, agent, str(raw.get("when") or ""), world=world)
        if not done and visible and current_index is None:
            current_index = index
        rows.append({"raw": raw, "done": done, "visible": visible, "index": index})
    pending = [row for row in rows if not row["done"]]
    if not pending or current_index is None:
        return []
    current_pending = next(
        (position for position, row in enumerate(pending) if row["index"] == current_index),
        0,
    )
    start = max(0, min(current_pending, len(pending) - 3))
    selected = pending[start:start + 3]
    result = []
    for row in selected:
        raw = row["raw"]
        override = raw.get("origin_overrides") if isinstance(raw.get("origin_overrides"), dict) else {}
        origin_id = str(agent.get("origin_id") or "")
        chosen = override.get(origin_id) if isinstance(override.get(origin_id), dict) else {}
        payload = {**raw, **chosen}
        status = "done" if row["done"] else ("current" if row["index"] == current_index else "upcoming")
        result.append({
            "id": str(payload["id"]),
            "title": str(payload.get("title") or payload["id"]),
            "body": str(payload.get("body") or ""),
            "action_ref": str(payload.get("action_ref") or ""),
            "goal_id": str(payload.get("goal_id") or ""),
            "step": row["index"] + 1,
            "total": len(configured),
            "status": status,
            "locked": not row["visible"] and not row["done"],
        })
    return result


def _onboarding_progress(player_view: PlayerViewService, agent: dict[str, Any]) -> dict[str, int]:
    rules = player_view.store.repositories.metadata.get("rules", {}) or {}
    steps = rules.get("onboarding") if isinstance(rules, dict) else []
    configured = [item for item in steps if isinstance(item, dict) and item.get("id")] if isinstance(steps, list) else []
    if not configured:
        return {"done": 0, "total": 0}
    world = player_view.store.repositories.metadata.get("world_properties", {}) or {}
    done = sum(1 for step in configured if _onboarding_contract_done(player_view, agent, step, world=world))
    return {"done": done, "total": len(configured)}


def _onboarding_step(player_view: PlayerViewService, agent: dict[str, Any]) -> dict[str, Any] | None:
    """Project the first matching, not-yet-complete onboarding step."""

    checklist = _onboarding_checklist(player_view, agent)
    for item in checklist:
        if item["status"] == "current":
            return item
    return None


def _item_entities(player_view: PlayerViewService) -> dict[str, dict[str, Any]]:
    """Return God-created item entities keyed by id.

    A living world may grow a new item at runtime without editing the package's
    static ``item_labels`` map.  The entity is the source of truth for its
    visible name and authored uses, so the player inventory stays readable.
    """

    result: dict[str, dict[str, Any]] = {}
    for entity_type in ("item", "artifact", "relic"):
        for summary in player_view.store.repositories.entities.entities_of_type(entity_type):
            entity_id = str(summary.get("id") or "").strip()
            if not entity_id:
                continue
            try:
                result[entity_id] = player_view.store.repositories.entities.get_entity(entity_id)
            except KeyError:
                result[entity_id] = summary
    return result


def _player_item_uses(player_view: PlayerViewService) -> dict[str, list[str]]:
    """Return world-authored item purposes for the inventory sheet."""

    rules = player_view.store.repositories.metadata.get("rules", {}) or {}
    configured = rules.get("item_uses") if isinstance(rules, dict) else None
    result: dict[str, list[str]] = {}
    if isinstance(configured, dict):
        for key, values in configured.items():
            if isinstance(values, str):
                values = [values]
            uses = [str(item) for item in (values or []) if str(item).strip()]
            if uses:
                result[str(key)] = uses
    for entity_id, entity in _item_entities(player_view).items():
        state = entity.get("initial_state") if isinstance(entity.get("initial_state"), dict) else {}
        uses = state.get("uses")
        if isinstance(uses, str):
            uses = [uses]
        if isinstance(uses, list):
            cleaned = [str(item) for item in uses if str(item).strip()]
            if cleaned:
                result[entity_id] = cleaned
    return result


def _player_relationships(player_view: PlayerViewService, agent_id: str) -> list[dict[str, Any]]:
    """Expose the player's configured social relationships as UI data."""

    try:
        relationships = player_view.store.repositories.entities.get_related_relationships(agent_id, limit=12)
    except Exception:
        return []
    result = []
    for relationship in relationships:
        person_id = str(relationship.get("person") or "")
        if not person_id or str(relationship.get("relation") or "") == "stewardship":
            continue
        try:
            person = player_view.store.repositories.entities.get_agent(person_id)
            name = str(person.get("name") or person_id)
            role = str(person.get("role") or "")
        except KeyError:
            try:
                person = player_view.store.repositories.entities.get_entity(person_id)
                name = str(person.get("name") or person_id)
                role = str(person.get("entity_type") or "")
            except KeyError:
                name, role = person_id, ""
        result.append({
            "person": person_id,
            "name": name,
            "role": role,
            "relation": str(relationship.get("relation") or "trust"),
            "direction": str(relationship.get("direction") or "outgoing"),
            "strength": float(relationship.get("relation_strength", 0) or 0),
            "description": str(relationship.get("description") or relationship.get("last_description") or ""),
            "last_changed_minute": int(relationship.get("last_changed_minute", 0) or 0),
        })
    return result


def _player_recap(player_view: PlayerViewService) -> dict[str, Any]:
    """Return the last day's public events as a compact return-session recap."""

    current = int(player_view.store.repositories.metadata.get("world_minute", 0) or 0)
    timeline = build_timeline(player_view.store, limit=80, latest=True, event_types=chronicle_event_types(player_view.store),
                              public_only=True)
    events = [
        item for item in timeline.get("events", [])
        if current - 1440 <= int(item.get("world_minute", 0) or 0) <= current
    ][-6:]
    return {
        "since_minute": max(0, current - 1440),
        "world_minute": current,
        "latest_event_id": max([int(item.get("event_id", 0) or 0) for item in events] or [0]),
        "events": [
            {
                "event_id": int(item.get("event_id", 0) or 0),
                "world_minute": int(item.get("world_minute", 0) or 0),
                "event_type": str(item.get("event_type") or ""),
                "narrative": str(item.get("narrative") or ""),
            }
            for item in events
        ],
    }


def _player_recipes(player_view: PlayerViewService, agent: dict[str, Any]) -> list[dict[str, Any]]:
    """Project configured recipes for the player's ledger/codex."""

    rules = player_view.store.repositories.metadata.get("rules", {}) or {}
    labels = {str(key): str(value) for key, value in (rules.get("item_labels") or {}).items()}
    inventory = agent.get("inventory", {}) or {}
    result = []
    for recipe in player_view.store.repositories.entities.get_definitions("recipe_def"):
        outputs = []
        for item in recipe.get("outputs") or []:
            if not isinstance(item, dict):
                continue
            item_id = str(item.get("item") or "")
            outputs.append({
                "item": item_id,
                "label": labels.get(item_id, item_id.replace("_", " ")),
                "quantity": float(item.get("quantity", 1) or 1),
            })
        inputs = []
        for item in recipe.get("inputs") or []:
            if not isinstance(item, dict):
                continue
            item_id = str(item.get("item") or "")
            inputs.append({
                "item": item_id,
                "label": labels.get(item_id, item_id.replace("_", " ")),
                "quantity": float(item.get("quantity", 1) or 1),
            })
        produced = any(
            float(inventory.get(output["item"], 0) or 0) >= output["quantity"]
            for output in outputs
        )
        result.append({
            "id": str(recipe.get("id") or ""),
            "name": str(recipe.get("name") or recipe.get("id") or ""),
            "station_tags": [str(item) for item in (recipe.get("station_tags") or [])],
            "duration_minutes": int(recipe.get("duration_minutes", 0) or 0),
            "inputs": inputs,
            "outputs": outputs,
            "produced": produced,
        })
    return result


def _facility_cards(
    player_view: PlayerViewService,
    location_names: dict[str, str],
    world_properties: dict[str, Any],
    world_property_labels: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Project configured public facilities for the player scene.

    A facility is declared by world data, not by an entity-id branch in the
    client.  Each card carries its location, readable status, and the world
    properties the world chose to expose with it.
    """

    cards: list[dict[str, Any]] = []
    for entity in player_view.store.repositories.entities.list_facilities():
        facility = entity.get("facility") if isinstance(entity.get("facility"), dict) else {}
        state = entity.get("initial_state") if isinstance(entity.get("initial_state"), dict) else {}
        location_id = str(state.get("location_id") or "")
        properties: list[dict[str, Any]] = []
        for item in (facility.get("properties") or []):
            if isinstance(item, str):
                key = item
                override = ""
            elif isinstance(item, dict):
                key = str(item.get("key") or "")
                override = str(item.get("label") or "")
            else:
                continue
            if not key or key not in world_properties:
                continue
            meta = dict(world_property_labels.get(key) or {})
            if override:
                meta["label"] = override
            properties.append({
                "property": key,
                "label": str(meta.get("label") or key),
                "value": world_properties.get(key),
                "unit": meta.get("unit"),
                "max": meta.get("max"),
                "true_label": meta.get("true_label"),
                "false_label": meta.get("false_label"),
            })
        quantity = state.get("quantity", entity.get("amount"))
        if not isinstance(quantity, (int, float)) or isinstance(quantity, bool):
            quantity = None
        status = str(state.get("status") or "")
        if entity.get("entity_type") == "resource":
            status = "stocked" if (quantity or 0) > 0 else "empty"
        cards.append({
            "id": str(entity.get("id") or ""),
            "name": str(entity.get("name") or entity.get("id") or ""),
            "type": str(entity.get("entity_type") or ""),
            "description": str(entity.get("description") or ""),
            "location_id": location_id,
            "location": location_names.get(location_id, location_id),
            "status": status,
            "stock": quantity,
            "properties": properties[:4],
            "order": int(facility.get("order") or 999),
        })
    cards.sort(key=lambda item: (item["order"], item["name"]))
    return cards[:12]


def _build_player_view(player_view: PlayerViewService, player_id: str) -> dict[str, Any]:
    """Build a compact, playable projection for one player.

    The projection is shared by every client that needs the scene, exits and
    executable actions.  It is read-only and never bypasses a Platform
    visibility boundary.
    """

    player_id = str(player_id or "").strip()
    if not player_id:
        return {"status": "rejected", "message": "player_id is required"}
    try:
        decision = player_view.decision.build_decision_view(player_id, role="agent_decision", include_diagnostics=True)
    except KeyError:
        return {"status": "rejected", "message": "player does not exist", "failed_check": "player_id"}
    agent = player_view.store.repositories.entities.get_agent(player_id)
    map_view = build_map_view(player_view.store, viewer_id=player_id, observer=False)
    current_id = str((agent.get("initial_state") or {}).get("location_id") or "")
    nodes = {str(item.get("id")): item for item in map_view.get("nodes", []) if isinstance(item, dict)}
    current = nodes.get(current_id, {})
    try:
        location_entity = player_view.store.repositories.entities.get_entity(current_id) if current_id else {}
    except KeyError:
        location_entity = {}
    routes = []
    for destination in current.get("routes", []) or []:
        target = nodes.get(str(destination))
        if not target:
            continue
        if not target.get("open", True):
            continue
        edge = next((item for item in map_view.get("edges", []) if {str(item.get("from")), str(item.get("to"))} == {current_id, str(destination)}), {})
        routes.append({
            "id": str(destination),
            "name": str(target.get("name") or destination),
            "distance": edge.get("distance", 1),
            "minutes": edge.get("minutes", 1),
            "safe": bool(target.get("safe", False)),
        })
    active_task = decision.get("active_task", {}) or {}
    actions = list(decision.get("executable_behaviors", []) or [])
    # Basic recovery is not optional bookkeeping: a low need must keep its
    # drink/eat/rest action inside the client's compact action window even
    # when the world has many shop and crafting choices.
    needs = decision.get("needs") or {}
    state = agent.get("initial_state") or {}
    needs_recovery = any(
        float(needs.get(key, 100) or 100) < 45
        for key in ("hydration", "satiety")
    ) or float(state.get("stamina", 100) or 100) < 55
    if needs_recovery:
        actions.sort(key=lambda action: 0 if "recovery" in (action.get("goal_tags") or []) else 1)
    # Travel is a generic player affordance. The decision projection hides
    # a travel BT when its destination is not selected yet; clients supply
    # each known route as an explicit, validated intent instead.
    setting = player_view.store.repositories.metadata.get("setting", {}) or {}
    ui = UiText.from_setting(setting)
    generic_travel = generic_player_travel_enabled(player_view.store)
    if not generic_travel:
        routes = []
        for action in actions if not active_task.get("bt") else []:
            destination_id = action.get("destination_id")
            if not destination_id or any(route["id"] == destination_id for route in routes):
                continue
            destination = player_view.store.repositories.entities.get_entity(destination_id)
            routes.append({
                "id": destination_id,
                "name": str(destination.get("name") or destination_id),
                "distance": route_distance(player_view.store, current_id, destination_id),
                "minutes": action["duration_minutes"],
                "safe": bool(destination.get("safe", False)),
                "behavior_ref": action["ref"],
            })
    for route in routes if generic_travel else []:
        if active_task.get("action") or active_task.get("bt"):
            break
        actions.insert(0, {
            "ref": "behavior:travel",
            "choice": ui.text("travel_choice", name=route["name"]),
            "name": ui.text("travel_choice", name=route["name"]),
            "summary": ui.text("travel_summary", name=route["name"]),
            "purpose": ui.text("travel_purpose"),
            "parameters": {"location_id": route["id"]},
            "time": ui.text("travel_time", minutes=route["minutes"]),
            "cost": [],
            "impact": [ui.text("travel_impact")],
            "target_required": False,
            "kind": "travel",
        })
    player_projection = dict(decision.get("self", {}) or {})
    origin_id = agent.get("origin_id")
    if origin_id:
        template = player_view.store.repositories.metadata.get("player_template", {}) or {}
        player_projection["origin_name"] = next(
            (origin["name"] for origin in template.get("origins", [])
             if origin.get("id") == origin_id and origin.get("name")), ""
        )
    player_projection["portrait"] = portrait_url(player_view.store.repositories, player_id)
    player_projection["location_id"] = current_id
    player_projection["location_safe"] = bool(current.get("safe", False))
    player_projection["location_tags"] = list(current.get("tags") or [])
    # Dialogue and trade target living participants only.  The raw nearby
    # projection also contains resources and objects for scene context; those
    # ids are not valid listeners and used to surface as "participant does not
    # exist" when a player picked them from the target dropdown.
    nearby = list(decision.get("nearby_entities", []) or [])
    bt_defs = player_view.store.repositories.entities.behavior_catalog()

    rules = player_view.store.repositories.metadata.get("rules", {}) or {}
    world_properties = player_view.store.repositories.metadata.get("world_properties", {}) or {}
    ui_settings = dict(setting.get("ui") or {})
    encounter_specs = ui_settings.pop("encounters", {})
    pursuits = player_pursuits(player_view.store, player_view.rules.conditions, ui_settings.pop("pursuits", {}), agent, world_properties)
    return_visit_specs = ui_settings.pop("return_visits", [])
    street_config = ui_settings.pop("street_scene", {})
    street_view = street_scene(player_view.store, player_view.rules.conditions, agent, current_id, decision.get("world_time") or {}, world_properties, street_config, nodes)
    guide_config = ui_settings.pop("action_guide", {})
    if ui_settings.get("city_watch") and current_id:
        nearby = player_view.perception.nearby_entities(player_id, current_id)
    resident_count, participants = scene_people(player_view.store, player_view.rules.conditions, agent, nearby, nodes, rules, ui_settings)
    projects = player_view.projects.public_projects()
    by_actor = {}
    for project in projects:
        if project["actor"]:
            by_actor.setdefault(project["actor"], project)
    participants = [{**person, "project": by_actor[person["id"]]} if person["id"] in by_actor else person
                    for person in participants]
    stock_ids = street_view.get("stock_ids")
    nearby = [
        item for item in nearby if item["id"] != player_id
        and item.get("type") not in {"agent", "player"}
        and (item.get("type") != "resource" or stock_ids is None or item["id"] in stock_ids)
    ] + participants
    unavailable_actions = []
    behavior_failures: dict[str, list[str]] = {}
    for item in (decision.get("unavailable_behavior_diagnostics") or []):
        behavior_id = str(item.get("behavior_id") or "")
        if not behavior_id or behavior_id == "travel":
            continue
        behavior = bt_defs.get(behavior_id, {})
        reasons = [str(reason) for reason in (item.get("failed") or [])][:4]
        behavior_failures[behavior_id] = reasons
        goal_tags = [str(tag) for tag in (behavior.get("goal_tags") or [])]
        # Keep the construction/crafting/recovery verbs visible even when a
        # world also has many gated travel and exploration choices.  A blocked
        # build is actionable information ("bring 5 wood"), while another
        # locked island is not.
        if "building" in goal_tags:
            priority = 0
        elif "crafting" in goal_tags:
            priority = 1
        elif any(tag in {"recovery", "food", "water"} for tag in goal_tags):
            priority = 2
        else:
            priority = 3
        unavailable_actions.append({
            "ref": f"behavior:{behavior_id}",
            "label": behavior.get("agent_label") or behavior.get("summary") or behavior_id,
            "reasons": reasons,
            "priority": priority,
        })
    unavailable_actions.sort(key=lambda row: (int(row.get("priority", 1)), str(row.get("label") or "")))
    item_labels = {
        str(key): str(value)
        for key, value in (rules.get("item_labels") or {}).items()
        if str(key) and str(value)
    }
    for entity_id, entity in _item_entities(player_view).items():
        name = str(entity.get("name") or "").strip()
        if name:
            item_labels[entity_id] = name
    world_property_labels = {
        str(key): dict(value) if isinstance(value, dict) else {"label": value}
        for key, value in (rules.get("world_property_labels") or {}).items()
        if str(key) and isinstance(value, (dict, str))
    }
    location_names = {
        str(key): str((node or {}).get("name") or key)
        for key, node in nodes.items()
    }
    inventory = decision.get("inventory") or {}
    localize_requirements = str(setting.get("locale") or "").startswith("zh")
    hints = rules.get("player_requirement_hints") or {}

    def requirement(reason: str) -> str:
        return explain_requirement(
            reason, nodes, item_labels, hints, inventory=inventory,
            world_properties=world_properties, world_labels=world_property_labels,
        )

    alert_thresholds = {
        str(key): float(value)
        for key, value in (rules.get("context_values") or {}).items()
        if str(key).endswith("_threshold") and isinstance(value, (int, float)) and not isinstance(value, bool)
    }
    capability_names = {
        str(item.get("id")): str(item.get("name") or item.get("label") or item.get("id"))
        for item in player_view.store.repositories.entities.get_definitions("capability_def")
    }
    capabilities = [
        {
            "id": str(key),
            "label": capability_names.get(str(key), str(key).replace("_", " ")),
            "value": float(value),
        }
        for key, value in (agent.get("capabilities") or {}).items()
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    ]
    capabilities.sort(key=lambda item: (-item["value"], item["id"]))
    location = {
        "id": current_id,
        "name": str(nodes.get(current_id, {}).get("name") or location_entity.get("name") or current.get("name") or current_id),
        "description": str(location_entity.get("description") or ""),
        "tags": [str(item) for item in (location_entity.get("tags") or current.get("tags") or [])],
        "safe": bool(location_entity.get("safe", current.get("safe", False))),
    }
    last_result = state.get("last_platform_result") or {}
    last_action_outcome = None
    if last_result.get("status") in {"completed", "failed", "interrupted"}:
        message = str(last_result.get("result") or last_result.get("message") or "")
        if localize_requirements:
            message = requirement(message)
        last_action_outcome = {"status": last_result["status"], "message": message}
    scene = player_view.store.repositories.artwork.generated_for(current_id)
    if scene:
        location["artwork"] = f"/world-art/{scene}.webp"
    goals = decision.get("progression_goals", [])[:8]
    if localize_requirements:
        target_ids_by_goal = {
            str(row["id"]): row.get("target_behaviors") or []
            for row in rules.get("progression") or []
            if isinstance(row, dict) and row.get("id")
        }
        for goal in goals:
            options = []
            for behavior_id in target_ids_by_goal.get(goal["id"], []):
                reasons = list(dict.fromkeys(
                    message for reason in behavior_failures.get(str(behavior_id), [])
                    if player_goal_blocker(message := requirement(reason))
                ))
                if reasons:
                    definition = bt_defs.get(str(behavior_id), {})
                    label = definition.get("agent_label") or definition.get("summary") or str(behavior_id)
                    options.append({"label": label, "reasons": reasons})
            goal["blocked_options"] = options
            goal["missing_requirements"] = list(dict.fromkeys(
                reason for option in options for reason in option["reasons"]
            ))[:6]
        for action in unavailable_actions:
            action["reasons"] = list(dict.fromkeys(requirement(reason) for reason in action["reasons"]))
    holdings = ui_settings.get("holdings") or {}
    holding_choices = list(holdings.get("treasury_actions") or [])
    for plot in holdings.get("plots") or []:
        holding_choices.extend([plot.get("build") or {}, *(plot.get("alternatives") or []), *(plot.get("actions") or [])])
        holding_choices.extend({"id": behavior_id} for behavior_id in (plot.get("brief_actions") or []))
        market = plot.get("market") or {}
        if market:
            holding_choices.append({"id": market["ref"]})
    holding_refs = {f"behavior:{choice['id']}" for choice in holding_choices if choice.get("id")}
    action_guide = build_action_guide(
        player_view.store, player_view.rules.conditions, guide_config, agent, world_properties, item_labels, rules.get("currency") or {}, nodes,
        actions, unavailable_actions,
    )
    guide_refs = {row["ref"] for row in action_guide.get("entries", [])}
    request_refs = {
        f"behavior:{choice['behavior']}" for person in participants
        for choice in person.get("personal_request", {}).get("choices", [])
    }
    goal_refs = {
        ref for goal in goals for key in ("ready_behavior_refs", "support_behavior_refs")
        for ref in goal.get(key, [])
    }
    pursuit_refs = {ref for pursuit in pursuits for ref in pursuit["refs"]}
    stalls = street_view.get("gathering", {}).get("stalls", [])
    fair_refs = {stall[key] for stall in stalls for key in ("ref", "source")}
    repeat_refs = {f"behavior:{key}" for key in ui_settings.get("repeat_actions") or []}
    quantity_refs = {f"behavior:{key}" for key in holdings.get("quantities") or {}}
    worksite_refs = {f"behavior:{row['ref']}" for row in (street_view.get("worksite") or {}).get("actions", [])}
    opening_refs = {row["ref"] for row in (ui_settings.get("opening_choices") or {}).get("choices", [])}
    diagnostic_refs = holding_refs | pursuit_refs | fair_refs | repeat_refs | quantity_refs | worksite_refs
    encounter_refs = {choice["ref"] for spec in encounter_specs.values() for stage in spec["stages"]
                      for choice in stage.get("choices", [])}
    visible_refs = diagnostic_refs | goal_refs | guide_refs | request_refs | opening_refs | encounter_refs
    visible_actions = actions[:64] + [row for row in actions[64:] if row["ref"] in visible_refs]
    visible_unavailable = unavailable_actions[:24] + [
        row for row in unavailable_actions[24:] if row["ref"] in diagnostic_refs
    ]
    reports = holding_reports(player_view.store, player_view.rules.conditions, holdings, agent, world_properties, decision.get("world_time") or {}, nodes)
    watch = city_watch(player_view.store, player_view.rules.conditions, agent, world_properties, ui_settings, nodes, participants)
    return {
        "status": "ok",
        "revision": int(player_view.store.repositories.metadata.get("world_revision", 0) or 0),
        "last_event_id": player_view.store.repositories.events.latest_event_id(),
        "server_minute": int(player_view.store.repositories.metadata.get("world_minute", 0) or 0),
        "world_id": map_view.get("world_id"),
        "world_time": decision.get("world_time"),
        "player": player_projection,
        "inventory": inventory,
        "item_labels": item_labels,
        "needs": decision.get("needs", {}),
        "capabilities": capabilities,
        "goals": goals,
        "pursuits": pursuits,
        "return_visits": player_return_visits(player_view.store, return_visit_specs, agent, decision["world_time"], nodes) if return_visit_specs else [],
        "scene_opportunities": scene_opportunities(
            ui_settings, goals, pursuits, visible_actions, visible_unavailable, reports, world_properties, current_id,
        ),
        "chapter": _player_chapter(player_view, player_id),
        "onboarding": _onboarding_step(player_view, agent),
        "onboarding_checklist": _onboarding_checklist(player_view, agent),
        "onboarding_progress": _onboarding_progress(player_view, agent),
        "relationships": _player_relationships(player_view, player_id),
        "recap": _player_recap(player_view),
        "recipes": _player_recipes(player_view, agent),
        "item_uses": _player_item_uses(player_view),
        "active_task": active_task,
        "last_action_outcome": last_action_outcome,
        "actions": visible_actions,
        "unavailable_actions": visible_unavailable,
        "location": location,
        "world_properties": world_properties,
        "world_property_labels": world_property_labels,
        "facilities": _facility_cards(player_view, location_names, world_properties, world_property_labels),
        "ui": ui_settings,
        "street_scene": street_view,
        "action_guide": action_guide,
        "holding_reports": reports,
        "city_watch": watch,
        "encounters": player_encounters(player_view.store, player_view.rules.conditions, encounter_specs, agent, decision["world_time"], world_properties, nodes, watch),
        "resident_count": resident_count,
        "alert_thresholds": alert_thresholds,
        "routes": routes,
        "map": map_view,
        "recent_outcomes": decision.get("recent_outcomes", [])[:6],
        "nearby_entities": nearby[:12],
        "nearby_participants": participants[:12],
        "public_projects": [project for project in projects if not project["actor"]],
        "recent_dialogue": player_view.store.repositories.social.list_dialogue_exchanges(player_id, limit=4),
    }


class PlayerViewService:
    def __init__(
        self,
        store: WorldStore,
        *,
        decision: AgentViewCompiler,
        perception: PerceptionService,
        projects: ProjectService,
        rules: RuntimeRules,
    ) -> None:
        self.store = store
        self.decision = decision
        self.perception = perception
        self.projects = projects
        self.rules = rules
        self._cache: dict[tuple[str, int], dict[str, Any]] = {}

    def view(self, player_id: str) -> dict[str, Any]:
        """Cache authorized projections only within their committed world revision."""

        with self.store.read_snapshot():
            revision = self.store.cache_revision()
            if revision is None:
                return _build_player_view(self, player_id)
            key = (str(player_id), revision)
            if key in self._cache:
                return deepcopy(self._cache[key])
            view = _build_player_view(self, player_id)
            if view.get("status") == "ok":
                if len(self._cache) >= 128:
                    self._cache.pop(next(iter(self._cache)))
                self._cache[key] = deepcopy(view)
            return view

    def world_info(self) -> dict[str, Any]:
        """Return the presentation facts a game client needs before entry."""

        with self.store.read_snapshot():
            metadata = self.store.repositories.metadata
            setting = metadata.get("setting", {}) or {}
            rules = metadata.get("rules", {}) or {}
            world_id = str(metadata.get("world_id") or "")
            property_labels = {
                str(key): dict(value)
                for key, value in (rules.get("world_property_labels") or {}).items()
                if str(key) and isinstance(value, dict)
            }
            cast_order = [
                str(item) for item in ((setting.get("ui") or {}).get("cast_order") or [])
                if str(item)
            ]
            entities = self.store.repositories.entities
            agents: list[dict[str, Any]] = []
            if cast_order:
                for agent_id in cast_order:
                    try:
                        agents.append(entities.get_agent(agent_id))
                    except KeyError:
                        continue
                    if len(agents) >= 6:
                        break
            else:
                agents = entities.list_agents()[:6]
            cast = [
                {
                    "id": str(agent.get("id") or ""),
                    "name": str(agent.get("name") or agent.get("id") or ""),
                    "portrait": portrait_url(self.store.repositories, agent["id"]),
                    "role": str(agent.get("role") or ""),
                }
                for agent in agents
                if str(agent.get("role") or "").casefold() != "player" and agent.get("name")
            ]
            return {
                "status": "ok",
                "world_id": world_id,
                "instance_id": str(metadata.get("instance_id") or ""),
                "title": str(setting.get("name") or world_id),
                "premise": str(setting.get("premise") or ""),
                "genre": str(setting.get("genre") or ""),
                "locale": str(setting.get("locale") or "en"),
                "season": str((setting.get("world_clock") or {}).get("season") or ""),
                "calendar": dict(setting.get("calendar") or {}),
                "world_clock": dict(setting.get("world_clock") or {}),
                "world_minute": int(metadata.get("world_minute", 0) or 0),
                "ui": dict(setting.get("ui") or {}),
                "world_properties": dict(metadata.get("world_properties", {}) or {}),
                "world_property_labels": property_labels,
                "cast": cast,
            }

    def entry(self) -> dict[str, Any]:
        """Return generic player creation choices from the loaded world pack."""

        with self.store.read_snapshot():
            try:
                player = parse_player_template(self.store.repositories.metadata.get("player_template", {}))
            except PlayerTemplateError as exc:
                return {"status": "rejected", "message": str(exc), "failed_check": "player_template"}
            entry_id = player["entry_location_id"]
            try:
                entry = self.store.repositories.entities.get_entity(entry_id)
            except KeyError:
                entry = {}
            rules = self.store.repositories.metadata.get("rules", {}) or {}
            item_labels = {str(key): str(value) for key, value in (rules.get("item_labels") or {}).items()}
            origins = [
                {
                    "id": str(item["id"]),
                    "name": str(item.get("name") or item["id"]),
                    "description": str(item.get("description") or ""),
                    "goal": str(item.get("starting_goal") or ""),
                    "first_task": str((item.get("opening") or {}).get("summary") or ""),
                    "traits": dict(item.get("traits") or {}),
                    "capabilities": dict(item.get("capabilities") or {}),
                    "inventory": dict(item.get("inventory") or {}),
                    "starting_items": [
                        {
                            "item": str(key),
                            "label": item_labels.get(str(key), str(key).replace("_", " ")),
                            "quantity": float(value),
                        }
                        for key, value in (item.get("inventory") or {}).items()
                        if isinstance(value, (int, float)) and not isinstance(value, bool) and float(value) > 0
                    ],
                }
                for item in player.get("origins", [])
                if item.get("id")
            ]
            players = []
            for agent in self.store.repositories.entities.list_agents():
                if str(agent.get("role") or "").casefold() != "player":
                    continue
                state = agent.get("initial_state") if isinstance(agent.get("initial_state"), dict) else {}
                location_id = str(state.get("location_id") or "")
                try:
                    location_name = str(
                        self.store.repositories.entities.get_entity(location_id).get("name") or location_id
                    ) if location_id else ""
                except KeyError:
                    location_name = location_id
                players.append(
                    {
                        "id": str(agent.get("id") or ""),
                        "name": str(agent.get("name") or agent.get("id") or ""),
                        "location_id": location_id,
                        "location": location_name,
                        "status": str(state.get("status") or "idle"),
                    }
                )
            return {
                "status": "ok",
                "world_id": self.store.repositories.metadata.get("world_id"),
                "entry_location": {"id": entry_id, "name": str(entry.get("name") or entry_id)},
                "origins": origins,
                "players": players,
                "can_create_player": not players,
            }

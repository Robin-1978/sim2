"""Bounded player projections of visible residents and public developments."""

from __future__ import annotations

from collections import deque
from typing import Any

from ..behavior.controllers import controller_mode
from ..platform.resident_conversations import resident_conversation
from ..world.context import calendar_context
from ..world.lifecycle import is_inactive
from ..world.navigation import generic_player_travel_enabled, route_minutes
from ..world.ui_text import resident_action_label
from .holding_reports import market_travel

_LIVING_TYPES = {"agent", "player"}


def portrait_url(repositories: Any, actor_id: str) -> str:
    digest = repositories.artwork.generated_for(actor_id)
    return f"/world-art/{digest}.webp" if digest else ""


def _person_name(repositories: Any, actor_id: str | None) -> str:
    if actor_id:
        try:
            return str(repositories.entities.get_entity(actor_id)["name"])
        except KeyError:
            pass
    return ""


def player_pursuits(platform: Any, config: dict[str, Any], player: dict[str, Any],
                    world: dict[str, Any]) -> list[dict[str, Any]]:
    if not config:
        return []
    context = calendar_context(platform.store)

    def matches(condition: str) -> bool:
        return platform.conditions.evaluate(condition, agent=player, world=world, context=context)

    rows = []
    for key, pursuit in config.items():
        stage = next(row for row in pursuit["stages"] if not row.get("when") or matches(row["when"]))
        rows.append({
            "id": key, "label": pursuit["label"], "title": stage["title"], "text": stage["text"],
            "preview": stage.get("preview", ""),
            "refs": [f"behavior:{action}" for action in stage["actions"]],
            "preferred": bool(pursuit.get("prefer_when") and matches(pursuit["prefer_when"])),
        })
    return rows


def _personal_request(platform: Any, spec: dict[str, Any], player: dict[str, Any], can_talk: bool) -> dict[str, Any]:
    if not spec:
        return {}
    store = platform.store
    world = store.repositories.metadata.get("world_properties", {}) or {}
    value = world.get(spec["state_property"], 0)
    for outcome in spec["outcomes"]:
        if outcome["value"] == value:
            return {"reply": outcome["reply"]}
    if can_talk and platform.conditions.evaluate(spec["when"], agent=player, world=world, context=calendar_context(store)):
        return {key: spec[key] for key in ("invitation", "prompt", "choices")}
    return {}


def gathering_report(platform: Any, spec: dict[str, Any], player: dict[str, Any], clock: dict[str, Any],
                     world: dict[str, Any], visible_places: dict[str, Any]) -> dict[str, Any]:
    destination = spec.get("location")
    if destination not in visible_places:
        return {}
    now = clock["minute_of_day"]
    start, end = world[spec["start_property"]], world[spec["end_property"]]
    today_start = clock["minute"] - now + start
    status = "upcoming" if now < start else "open" if now < end else "closed"
    stalls = []
    for stall in spec["stalls"]:
        wanted = platform.conditions.evaluate(stall["want"], agent=player, world=world, context=clock)
        settled = now >= start and world[stall["last_property"]] >= today_start
        stalls.append({
            "label": stall["label"], "offer": stall["offer"], "ref": f"behavior:{stall['ref']}",
            "source": f"behavior:{stall['source']}", "closed": stall["closed"],
            "status": "settled" if settled else "wanted" if wanted else "stocked",
            **({"art_point": stall["art_point"]} if "art_point" in stall else {}),
        })
    repo = platform.store.repositories
    receipts = []
    if now >= start:
        for event in repo.events.recent_events_by_types(
            spec["receipts"], location_id=destination, since_minute=today_start, limit=8,
        ):
            audience = event.get("audience") or []
            if audience and player["id"] not in audience and "player" not in audience:
                continue
            receipts.append({"text": event["summary"], "actor": _person_name(repo, event.get("actor_id"))})
            if len(receipts) == 3:
                break
    origin = player["initial_state"]["location_id"]
    travel = None
    if origin != destination and generic_player_travel_enabled(platform.store):
        travel = market_travel(destination, route_minutes(platform.store, origin, destination, agent=player))
    return {
        "title": spec["title"], "location": destination, "place": visible_places[destination]["name"],
        "start": start, "end": end, "status": status, "count": world[spec["count_property"]] if now >= start else 0,
        "stalls": stalls, "receipts": receipts, "travel": travel,
    }


def street_scene(platform: Any, player: dict[str, Any], location_id: str, clock: dict[str, Any],
                 world: dict[str, Any], config: dict[str, Any], visible_places: dict[str, Any]) -> dict[str, Any]:
    if not config:
        return {}
    player_id = player["id"]
    place = (config.get("places") or {}).get(location_id, {})
    phase = clock.get("day_phase", "")
    repositories = platform.store.repositories
    reaction = {}
    for receipt in place.get("receipts", []):
        events = repositories.events.recent_events_by_types(
            [receipt["type"]], actor_id=player_id, location_id=location_id,
            action_ids=receipt.get("actions") or (), limit=1,
        )
        if events and events[0]["event_id"] > reaction.get("event_id", 0):
            reaction = {"event_id": events[0]["event_id"], "text": receipt["text"]}
    moments = []
    for event in repositories.events.recent_events_by_types(
        config.get("local_events") or (), location_id=location_id, limit=8,
    ):
        audience = event.get("audience") or []
        if audience and player_id not in audience and "player" not in audience:
            continue
        if event.get("actor_id") == player_id or clock.get("minute", 0) - event["world_minute"] > 1440 or not event.get("summary"):
            continue
        actor_id = event.get("buyer_id") or event.get("actor_id")
        moments.append({
            "event_id": event["event_id"], "minute": event["world_minute"],
            "actor_id": actor_id, "actor": _person_name(repositories, actor_id), "text": str(event["summary"])[:180],
        })
        if len(moments) == 2:
            break
    stocks = place.get("stocks", config.get("default_stocks"))
    if isinstance(stocks, list):
        stocks = [
            item["id"] if isinstance(item, dict) else item
            for item in stocks
            if not isinstance(item, dict) or platform.conditions.evaluate(
                item["when"], agent=player, world=world, context=clock,
            )
        ]
    return {
        "phase": phase,
        "description": (place.get("at") or {}).get(phase, place.get("description", "")),
        "host": place.get("host", ""),
        "theme": place.get("theme", ""),
        "stock_ids": stocks,
        "worksite": place.get("worksite"),
        "highlights": [
            {"label": str(world.get(row.get("name_property")) or row["label"]),
             "detail": row.get("detail", ""), "visual": row.get("visual", ""),
             "choices": row.get("choices", [])}
            for row in place.get("highlights", [])
            if platform.conditions.evaluate(row["when"], agent=player, world=world, context=clock)
        ][:3],
        "reaction": reaction,
        "local_moments": moments,
        "offers": config.get("offers") or {},
        "wallet": config.get("wallet") or {},
        "gathering": gathering_report(platform, config.get("gathering", {}), player, clock, world, visible_places),
    }


def scene_people(platform: Any, player: dict[str, Any], entities: list[dict[str, Any]],
                 nodes: dict[str, Any], rules: dict[str, Any], ui: dict[str, Any]) -> tuple[int, list[dict[str, Any]]]:
    repo = platform.store.repositories
    social = platform._services["social"]
    actions = {item["id"]: item for item in repo.entities.get_definitions("action_def")}
    labels = ui.get("resident_actions") or {}
    requires_model = (rules.get("decision_policy") or {}).get("resident_requires_model", False)
    residents = []
    for item in entities:
        if item.get("type") in _LIVING_TYPES and item["id"] != player["id"]:
            actor = repo.entities.get_agent(item["id"])
            if not is_inactive(actor.get("initial_state")):
                residents.append((item, actor))
    conversations = rules.get("resident_conversations") or {}
    profiles = conversations.get("residents") or {}
    residents.sort(key=lambda pair: (
        pair[0]["id"] not in profiles,
        (pair[1].get("initial_state") or {}).get("active_action") in {None, "wait"},
        str(pair[0].get("name") or pair[0]["id"]),
    ))
    player_available = social._available_for_instant_interaction(player, actions)
    people = []
    for item, actor in residents[:12]:
        actor_id = item["id"]
        state = actor.get("initial_state") or {}
        status = str(state.get("status") or "")
        action = state.get("active_action_definition") or actions.get(state.get("active_action"), {})
        active = status in {"executing", "paused"}
        label = ""
        if active:
            label = resident_action_label(state, labels) or action.get("description", "")
            parameters = state.get("active_action_parameters") or {}
            destination = parameters.get("location_id") or parameters.get("destination_id")
            if destination in nodes and action.get("verb") in {"move", "travel"} and labels:
                label = f"正在前往{nodes[destination]['name']}"
        can_talk = player_available and social._available_for_instant_interaction(actor, actions)
        controller = controller_mode(actor)
        if requires_model and controller == "llm" and not active:
            label = "等待模型决策"
        has_topics = controller == "bt" or (conversations.get("llm_offline_topics") and actor_id in profiles)
        profile = resident_conversation(rules, actor_id) if has_topics else {}
        request = (profiles.get(actor_id) or {}).get("personal_request") or {}
        people.append({
            "id": actor_id,
            "name": item["name"],
            "type": item["type"],
            "role": item.get("role"),
            "controller": controller,
            "status": status,
            "active_behavior": state.get("active_behavior_id") or "",
            "location": nodes.get(state.get("location_id"), {}).get("name"),
            "can_talk": can_talk,
            "active_behavior_label": label or "",
            "initial_state": {key: state[key] for key in ("remaining_minutes", "action_progress") if key in state},
            "portrait": portrait_url(repo, actor_id),
            "profile": profile.get("intro", ""),
            "topics": [
                {"id": key, "question": entry["question"]}
                for key, entry in profile.get("topics", {}).items()
                if entry.get("question")
            ],
            "help_behavior": profile.get("help_behavior", ""),
            "personal_request": _personal_request(platform, request, player, can_talk),
        })
    return len(residents), people


ROLE_RECEIPT_TYPES = {
    "god": ("entity.created", "behavior.registered", "definition.registered", "world.change.route",
            "world.change.rule", "world.change.event", "world.change.relationship",
            "world.change.faction", "world.change.world_property"),
    "story": ("story.beat.activated", "story.ending"),
}

WATCH_EVENT_TYPES = frozenset((*ROLE_RECEIPT_TYPES["god"], *ROLE_RECEIPT_TYPES["story"],
                               "director.plan.started", "director.plan.completed", "director.issue.opened",
                               "director.issue.resolved", "director.issue.expired", "director.issue.closed",
                               "director.issue.merged", "director.issue.intervention", "director.issue.progress"))


def _role_receipts(repo: Any, player_id: str) -> list[dict[str, Any]]:
    receipts = []
    for role, event_types in ROLE_RECEIPT_TYPES.items():
        for event in repo.events.player_actor_receipts((role,), event_types, player_id):
            public_only = event.get("audience") and player_id not in event["audience"] and "player" not in event["audience"]
            title = event.get("public_title") if public_only else event.get("title") or event.get("name") or event.get("summary")
            if title:
                receipts.append({"id": event["event_id"], "role": role, "minute": event["world_minute"],
                                 "event_type": event["event_type"], "source_id": event.get("source_event_id"),
                                 "place_id": event.get("entity_id") if event.get("entity_type") == "location" else event.get("location_id"),
                                 "agenda_id": event.get("agenda_id"), "previous_chapter_id": event.get("previous_chapter_id"),
                                 "evidence_ids": event.get("evidence_ids") or [],
                                 "title": str(title)[:160], "summary": str((event.get("public_summary") if public_only
                                                                           else event.get("summary")) or "")[:240]})
    return sorted(receipts, key=lambda item: item["id"], reverse=True)


def city_watch(platform: Any, player: dict[str, Any], world: dict[str, Any], ui: dict[str, Any],
               visible_locations: dict[str, Any], participants: list[dict[str, Any]]) -> dict[str, Any]:
    config = ui.get("city_watch") or {}
    origin = (player.get("initial_state") or {}).get("location_id")

    def place_link(place_id: str | None) -> dict[str, Any]:
        if place_id not in visible_locations:
            return {}
        return {
            "place_id": place_id,
            "place": visible_locations[place_id]["name"],
            "next_location_id": _next_visit_stop(visible_locations, origin, place_id) if place_id != origin else None,
        }

    signals = [
        {"place": signal["place"], "text": signal["text"], **place_link(signal.get("location_id"))}
        for signal in (config.get("signals") or [])
        if platform.conditions.evaluate(str(signal["when"]), agent=player, world=world)
    ]
    types = config.get("events") or {}
    event_actions = config.get("event_actions") or {}
    repo = platform.store.repositories
    district_ids = config.get("districts")
    districts = {
        location_id: {"place": visible_locations[location_id]["name"], "count": 0, "activity": ""}
        for location_id in (district_ids[:6] if isinstance(district_ids, list) else [])
        if isinstance(location_id, str) and location_id in visible_locations
    }
    if districts:
        labels = ui.get("resident_actions") or {}
        for resident in repo.entities.list_agents():
            state = resident.get("initial_state") or {}
            district = districts.get(state.get("location_id"))
            if district is None or resident["id"] == player["id"] or is_inactive(state):
                continue
            district["count"] += 1
            if not district["activity"] and state.get("status") == "executing":
                action = resident_action_label(state, labels)
                if action:
                    district["activity"] = f"{resident['name']} · {action}"
    milestones = []
    if types:
        for event in repo.events.timeline_events(
            after_event_id=0, limit=5, latest=True, event_types=tuple(types),
        ):
            audience = event.get("audience") or []
            if (event.get("visibility") not in {None, "public"}
                    or audience and player["id"] not in audience and "player" not in audience):
                continue
            label = str(event.get("title") or types[event["event_type"]])
            summary = str(event.get("summary") or label)
            milestones.append({
                "id": event["event_id"], "minute": event["world_minute"], "title": label, "event_type": event["event_type"],
                "actor_id": event.get("actor_id"),
                "summary": summary[:180], "actor": _person_name(repo, event.get("buyer_id") or event.get("actor_id")),
                **{key: event[key] for key in ("paid", "units") if type(event.get(key)) in (int, float)},
                "action_ref": event_actions.get(event["event_type"]),
                **place_link(event.get("location_id")),
            })
    report = None
    presentation = ui.get("decision_report") or {}
    if world.get(presentation.get("show_when")) and not world.get(presentation.get("hide_when")):
        events = presentation.get("event_types") or []
        if events:
            report = next(iter(repo.events.recent_events_by_types(events, limit=1)), None)
    names = {person["id"]: person["name"] for person in participants if person.get("type") == "agent"}
    decisions = []
    if names:
        recent = repo.events.player_actor_receipts(tuple(names), ("behavior.started", "behavior.completed",
                                                                   "behavior.failed", "behavior.interrupted"), player["id"])
        for event in recent:
            behavior = repo.entities.behavior_definition(event.get("behavior_id")) or {}
            title = behavior.get("agent_label") or behavior.get("summary") or behavior.get("description")
            if title:
                decisions.append({"id": event["event_id"], "minute": event["world_minute"], "actor": names[event["actor_id"]],
                                  "status": event["event_type"], "title": title, "summary": str(event.get("result") or "")[:180],
                                  "source": (event.get("decision") or {}).get("source")})
    directions = _public_agenda(repo, visible_locations)
    return {
        "decisions": decisions, "role_receipts": _role_receipts(repo, player["id"]),
        "signals": signals[:4], "milestones": list(reversed(milestones)),
        "districts": [district for district in districts.values() if district["count"]],
        "report": {"summary": str(report.get("summary") or "")[:180]} if report else None,
        "directions": directions,
        "agenda_chapters": _public_agenda_chapters(repo, player["id"], visible_locations),
        "direction": next(iter(directions), None) or _public_direction(repo, player["id"], visible_locations, config.get("direction") or {}),
    }


def _public_agenda_chapters(repo: Any, player_id: str, locations: dict) -> list[dict]:
    from ..agent_view.director_view import public_evidence

    from ..evolution.agenda_evidence import verified_agenda_resolution

    chapters = repo.events.player_agenda_chapters(player_id)
    issues = (repo.metadata.get("director_agenda", {}) or {}).get("issues", {})
    source_ids = {chapter.get("source_event_id") for chapter in chapters} - {None}
    unconfirmed = {event["event_id"] for event in repo.events.events_by_ids(sorted(source_ids))
                   if event["event_type"] == "director.issue.resolved"
                   and not verified_agenda_resolution(repo, event, issues.get(event.get("agenda_id"), {}))}
    chapters = [chapter for chapter in chapters if chapter.get("source_event_id") not in unconfirmed]
    visible_chapters = {chapter["event_id"] for chapter in chapters}
    for chapter in chapters:
        if chapter.get("previous_chapter_id") not in visible_chapters:
            chapter["previous_chapter_id"] = None
        audience = chapter.get("audience") or []
        if audience and player_id not in audience and "player" not in audience:
            chapter.update(title=chapter.get("public_title"), summary=chapter.get("public_summary"))
    narrated = {chapter.get("source_event_id") for chapter in chapters}
    notices = repo.events.recent_events_by_types(["director.issue.progress", "director.issue.resolved"], public_only=True, limit=20)
    for notice in notices:
        if notice["event_id"] in narrated or (notice["event_type"] == "director.issue.resolved"
                and not verified_agenda_resolution(repo, notice, issues.get(notice.get("agenda_id"), {}))):
            continue
        chapters.append({**notice, "title": notice.get("question"), "agenda_status": notice.get("status"),
                         "evidence_ids": notice.get("source_event_ids") or [],
                         "summary": notice.get("result") or " ".join(row["fact"] for row in notice.get("progress", []))})
    chapters.sort(key=lambda item: item["event_id"], reverse=True)
    ids = sorted({receipt for chapter in chapters for receipt in chapter.get("evidence_ids", [])})
    receipts = {event["event_id"]: event for event in repo.events.events_by_ids(ids) if public_evidence(event)}
    fields = ("event_id", "world_minute", "title", "summary", "question", "agenda_id", "agenda_status", "previous_chapter_id")
    return [{**{key: chapter.get(key) for key in fields},
             "event_type": chapter.get("event_type") or "story.beat.activated", "evidence": [{
        "id": event["event_id"], "minute": event["world_minute"],
        "summary": str(event.get("summary") or event.get("fact") or event.get("result") or event["event_type"])[:240],
        "place": locations.get(event.get("location_id"), {}).get("name", ""),
        "place_id": event["location_id"] if event.get("location_id") in locations else None,
        "player_participated": any(event.get(key) == player_id for key in ("actor_id", "seller_id", "buyer_id")),
    } for key in chapter.get("evidence_ids", []) if (event := receipts.get(key))]} for chapter in chapters]


def _public_agenda(repo: Any, locations: dict) -> list[dict]:
    from ..agent_view.director_view import public_evidence
    from ..evolution.agenda_evidence import verified_agenda_resolution

    state = repo.metadata.get("director_agenda", {}) or {}
    issues = [x for x in (state.get("issues") or {}).values() if not x.get("legacy") and x.get("event_id")]
    issues.sort(key=lambda x: (x["status"] not in {"expired", "closed", "merged"}, x["event_id"], x["priority"]), reverse=True)
    rows = []
    updates = {event["event_id"]: event for event in repo.events.events_by_ids(
        [issue["event_id"] for issue in issues[:12]])}
    for issue in issues[:12]:
        status = issue["status"]
        latest = updates.get(issue["event_id"], {})
        if status == "resolved" and not verified_agenda_resolution(repo, latest, issue):
            status = "archive_unverified"
        evidence = (issue.get("receipt_ids") if status == "resolved" else None) or issue["evidence_ids"]
        events = repo.events.events_by_ids(evidence)
        if len(events) != len(evidence) or not all(public_evidence(event) for event in events):
            continue
        place_id = issue.get("location_id")
        intervention = issue.get("god_result") or {}
        progress = issue.get("progress") or {}
        opening = events if evidence == issue["evidence_ids"] else repo.events.events_by_ids(issue["evidence_ids"])
        origin = next((event.get("summary") or event.get("fact") or event.get("title")
                       for event in opening if public_evidence(event)
                       and (event.get("summary") or event.get("fact") or event.get("title"))), "")
        rows.append({"id": issue["id"], "objective": issue["question"], "status": status,
                     "updated_minute": latest.get("world_minute", issue.get("created", 0)),
                     "origin": str(origin)[:240],
                     "stage": {"resolved": "已有结果", "expired": "观察期结束", "closed": "已结束关注",
                               "merged": "已并入其他议题", "waiting_god": "待核查",
                               "waiting_world": "等待当事人的行动", "archive_unverified": "旧记录待核实"}.get(status, "观察中"),
                     "evidence": issue.get("result", "") if status == "resolved" else "", "evidence_ids": evidence,
                     "linked_evidence_ids": sorted({event["event_id"] for event in (*opening, *events)
                                                    if public_evidence(event)}),
                     "expiry_reason": issue.get("expiry_reason"),
                     "progress": list(progress.values()),
                     "pending": [stage["label"] for index, stage in enumerate(issue["observations"])
                                 if not progress.get(str(index), {}).get("complete")],
                     "god_event_id": intervention.get("event_id"),
                     "god_status": intervention.get("status"),
                     "god_assessment": (intervention.get("assessment") or {}).get("state"),
                     "place_id": place_id if place_id in locations else None,
                     "place": locations.get(place_id, {}).get("name", "")})
    return rows


def _public_direction(repo: Any, player_id: str, visible_locations: dict[str, Any], labels: dict[str, str]) -> dict[str, Any] | None:
    if not labels:
        return None
    plan = repo.metadata.get("season_plan", {}) or {}
    if plan.get("status") != "active":
        plan = repo.metadata.get("last_completed_season_plan", {}) or {}
    mainline = plan.get("mainline") or {}
    if not mainline.get("objective") or not mainline.get("source_event_id"):
        return None
    stage = "completed" if plan.get("status") == "completed" else "observing" if plan.get("first_use_event_id") else "active"
    evidence_id = plan.get("outcome_event_id") if stage == "completed" else plan.get("first_use_event_id")
    receipts = {event["event_id"]: event for event in repo.events.events_by_ids(
        [event_id for event_id in (mainline["source_event_id"], evidence_id) if event_id]
    )}
    source = receipts.get(mainline["source_event_id"])
    receipt = receipts.get(evidence_id) if evidence_id else source
    for event in (source, receipt):
        if not event:
            return None
        audience = event.get("audience") or []
        if (event.get("visibility") not in {None, "public"}
                or audience and player_id not in audience and "player" not in audience):
            return None
    return {
        "stage": labels.get(stage, ""),
        "status": stage,
        "objective": str(mainline["objective"])[:240],
        "choice": str(mainline.get("player_choice") or "")[:320],
        "evidence": str(receipt.get("summary") or "")[:180],
        "origin": str(source.get("summary") or "")[:180],
        "actor": _person_name(repo, receipt.get("buyer_id") or receipt.get("actor_id")),
        "place": visible_locations.get(receipt.get("location_id"), {}).get("name", ""),
    }


def _next_visit_stop(places: dict, origin: str, destination: str) -> str | None:
    seen = {origin}
    queue = deque((node, node) for node in places.get(origin, {}).get("routes", []))
    while queue:
        node, first = queue.popleft()
        if node in seen or node not in places or not places[node].get("open", True):
            continue
        if node == destination:
            return first
        seen.add(node)
        queue.extend((neighbor, first) for neighbor in places[node].get("routes", []))
    return None


def player_return_visits(platform: Any, specs: list[dict], player: dict, clock: dict, places: dict) -> list[dict]:
    """Offer a return visit only from an event the player participated in."""
    repo = platform.store.repositories
    calendar = repo.metadata.config_fields("setting", "calendar").get("calendar", {})
    day_minutes = max(1, int(calendar.get("minutes_per_day", 1440) or 1440))
    today = clock["minute"] - clock["minute_of_day"]
    origin = player["initial_state"].get("location_id")
    visits = []
    for spec in specs:
        location = spec["location"]
        if location not in places or is_inactive(repo.entities.get_agent(spec["resident"]).get("initial_state") or {}):
            continue
        filters = {**spec.get("match", {}), spec["player_field"]: player["id"]}
        events = repo.events.recent_events_by_types(
            [spec["event"]], since_minute=max(0, today - 3 * day_minutes),
            actor_id=spec["resident"], payload_fields=filters, limit=1,
        )
        if not events:
            continue
        event = events[0]
        audience = event.get("audience") or []
        if event["world_minute"] >= today or audience and player["id"] not in audience and "player" not in audience:
            continue
        stop = _next_visit_stop(places, origin, location) if origin != location else None
        visits.append({
            "event_id": event["event_id"], "resident_id": spec["resident"],
            "next_location_id": stop, "next_location_name": places[stop]["name"] if stop else "",
            "location_id": location, "location_name": places[location]["name"],
            "text": spec["text"],
        })
    return sorted(visits, key=lambda item: item["event_id"], reverse=True)


def scene_opportunities(ui: dict, goals: list[dict], pursuits: list[dict], actions: list[dict],
                        unavailable: list[dict], reports: dict, world: dict, location: str) -> dict:
    available = {action["ref"] for action in actions}
    paths = {
        row["id"]: {
            "goal": {"id": row["id"], "label": row["title"], "summary": row["text"]},
            "refs": [ref for ref in row["refs"] if ref in available],
            "presentation": {"pursuit": True, "blocked": [item for item in unavailable if item["ref"] in row["refs"]]},
        }
        for row in pursuits
    }
    venture = ui.get("venture")
    spotlights = ui.get("spotlights", {})
    plots = [plot for plot in (ui.get("holdings") or {}).get("plots", []) if plot["id"] in reports]

    def focus(goal: dict) -> int:
        spec = spotlights.get(goal["id"], {})
        if world.get(spec.get("pending_property")):
            return 2
        return int(location in spec.get("locations", []))

    main = None
    for goal in sorted(goals, key=focus, reverse=True):
        if goal["id"] not in spotlights:
            continue
        spec = spotlights[goal["id"]]
        locations = spec.get("locations", [])
        refs = list(goal.get("ready_behavior_refs", []))
        if venture and (not plots or locations):
            refs.extend(goal.get("support_behavior_refs", []))
        refs = [ref for ref in dict.fromkeys(refs) if ref in available]
        if refs:
            if venture:
                refs = refs[:4 if spec.get("desk") or spec.get("compare") else 3]
            main = {"goal": goal, "refs": refs, "presentation": spec}
            break
        if spec.get("blocker") and not any(
            plot["location"] in locations and reports[plot["id"]].get("notes") for plot in plots
        ):
            if locations:
                main = {"goal": goal, "refs": [], "presentation": spec}
                break
            if venture and main is None:
                main = {"goal": goal, "refs": [], "presentation": spec}
    if main is None and pursuits:
        main = {"goal": {"label": (venture or {}).get("portfolio_title", "镇上机会"),
                         "summary": (venture or {}).get("purpose", "")}, "refs": [], "presentation": {}}

    opening = ui.get("opening_choices") or {}
    choices = [item for item in opening.get("choices", []) if item["ref"] in available]
    return {"main": main, "pursuits": paths, "opening": choices if location == opening.get("location") and not plots else []}

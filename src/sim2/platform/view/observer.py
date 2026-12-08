"""Authorize and project public history and participant-specific receipts."""

from __future__ import annotations

from typing import Any

from ...infra.storage.store import WorldStore
from ...world.behavior.controllers import controller_mode
from ...world.ui_text import UiText
from ...world.visibility import public_event
from ..timeline import WATCH_EVENT_TYPES, build_timeline, chronicle_event_types

_SCENE_EVENTS = WATCH_EVENT_TYPES | {"artwork.ready", "story.beat.completed"}
_PARTICIPANT_EVENTS = ("dialogue.completed", "trade.offer_created", "trade.countered", "trade.completed", "trade.rejected")


class ObserverViewService:
    def __init__(self, store: WorldStore):
        self._store = store

    def timeline(self, event_limit: int = 100, after_event_id: int = 0, include_ticks: bool = False, latest: bool = False) -> dict[str, Any]:
        with self._store.read_transaction():
            return build_timeline(self._store, limit=event_limit, after_event_id=after_event_id,
                                  include_ticks=include_ticks, latest=latest, public_only=True)

    def player_chronicle(self, limit: int, after: int, latest: bool, player_ids: tuple[str, ...] = ()) -> dict[str, Any]:
        store = self._store
        with store.read_transaction():
            public_types = chronicle_event_types(store)
            event_types = public_types
            if public_types is not None and player_ids:
                event_types = (*public_types, *_SCENE_EVENTS, *_PARTICIPANT_EVENTS)
            timeline = build_timeline(store, limit=limit, after_event_id=after, latest=latest,
                                      event_types=event_types, player_ids=player_ids, public_only=True)
            if player_ids:
                timeline["revision"] = int(store.repositories.metadata.get("world_revision", 0) or 0)
                timeline["public_types"] = public_types
                timeline["world_changed"] = any(
                    public_types is None or item["event_type"] in public_types or item["event_type"] in _SCENE_EVENTS
                    for item in timeline["events"]
                )
                if len(timeline["events"]) < limit:
                    timeline["next_after_event_id"] = store.repositories.events.latest_event_id()
            return timeline

    @staticmethod
    def _clip(text: Any, size: int = 140) -> str:
        words = " ".join(str(text or "").split())
        return words if len(words) <= size else words[: max(0, size - 1)] + "…"

    def _world_label(self) -> str:
        """What the world calls itself as the actor of an event nobody caused."""

        setting = self._store.repositories.metadata.get("setting", {})
        return UiText.from_setting(setting).text("world_label")

    def _public_name(self, agent_id: str | None, world_label: str) -> str:
        if not agent_id:
            return world_label
        try:
            return str(self._store.repositories.entities.get_entity(str(agent_id)).get("name") or agent_id)
        except KeyError:
            return str(agent_id)

    def observer_dialogue(self, limit: int = 20) -> dict[str, Any]:
        """Return the newest world-wide dialogue for the observer NPC feed.

        Only the public transcript fields are projected: speaker/listener
        names, topic, message and minute. Testimony metadata, memories and
        credibility internals stay out, matching the public timeline which
        already renders dialogue messages.
        """

        with self._store.read_transaction():
            world_label = self._world_label()
            exchanges = self._store.repositories.social.list_recent_dialogue_exchanges(limit=max(1, min(int(limit), 100)))
            items = [
                {
                    "dialogue_id": item.get("dialogue_id"),
                    "world_minute": item.get("world_minute"),
                    "topic": item.get("topic") or "general",
                    "message": item.get("message") or "",
                    "speaker_id": item.get("speaker_id"),
                    "speaker": self._public_name(item.get("speaker_id"), world_label),
                    "listener_id": item.get("listener_id"),
                    "listener": self._public_name(item.get("listener_id"), world_label),
                }
                for item in exchanges
            ]
        return {"status": "ok", "exchanges": items}

    def observer_decisions(self, limit: int = 20) -> dict[str, Any]:
        """Return recent NPC behavior decisions for the observer feed.

        Sourced from the same public behavior events the timeline renders
        (started with reason, completed/failed with result). Prompts, full
        decision payloads and private memories are never included.
        """

        wanted = ("behavior.started", "behavior.completed", "behavior.failed", "behavior.interrupted")
        with self._store.read_transaction():
            world_label = self._world_label()
            events = self._store.repositories.events.recent_events_by_types(
                wanted, limit=max(1, min(int(limit), 100)), public_only=True,
            )
            labels = {
                str(item.get("id")): str(item.get("agent_label") or item.get("summary") or item.get("description") or item.get("id"))
                for item in self._store.repositories.entities.get_definitions("bt_def")
            }
            items = []
            for event in events:
                behavior_id = str(event.get("behavior_id") or "")
                detail: str | None = None
                if event.get("event_type") == "behavior.started":
                    decision = event.get("decision") if isinstance(event.get("decision"), dict) else {}
                    detail = str(decision.get("reason") or "") or None
                else:
                    detail = str(event.get("result") or "") or None
                items.append({
                    "event_id": event.get("event_id"),
                    "world_minute": event.get("world_minute"),
                    "event_type": event.get("event_type"),
                    "actor_id": event.get("actor_id"),
                    "actor": self._public_name(event.get("actor_id"), world_label),
                    "behavior_id": behavior_id or None,
                    "behavior": labels.get(behavior_id, behavior_id or None),
                    "detail": self._clip(detail, 140) if detail else None,
                })
        return {"status": "ok", "decisions": items}

    def _public_event(self, event: dict[str, Any], world_label: str) -> dict[str, Any]:
        """Project one event for observer drill-down without private payloads."""

        decision = event.get("decision") if isinstance(event.get("decision"), dict) else {}
        reason = str(decision.get("reason") or "") or None
        summary = event.get("summary") or event.get("result") or reason
        return {
            "event_id": event.get("event_id"),
            "world_minute": event.get("world_minute"),
            "event_type": event.get("event_type"),
            "actor_id": event.get("actor_id"),
            "actor": self._public_name(event.get("actor_id"), world_label),
            "topic": event.get("topic"),
            "summary": self._clip(summary, 160) if summary else None,
        }

    def event_related(self, event_id: int) -> dict[str, Any]:
        """Return one public event plus the events sharing its causal links.

        Links are the intent/correlation/causation identifiers the Platform
        already stamps on events, so a decision can be traced back to its
        trigger and forward to its committed outcome without exposing
        prompts, full decision payloads or private memories.
        """

        try:
            target_id = int(event_id)
        except (TypeError, ValueError):
            return {"status": "rejected", "message": "event_id must be an integer", "failed_check": "event_id"}
        with self._store.read_transaction():
            found = self._store.repositories.events.events_by_ids([target_id])
            if not found or not public_event(found[0]):
                return {"status": "rejected", "message": f"event does not exist: {target_id}", "failed_check": "event_id"}
            event = found[0]
            world_label = self._world_label()
            links = {str(event.get(key)) for key in ("causation_id", "correlation_id", "intent_id") if event.get(key)}
            related = []
            if links:
                for item in self._store.repositories.events.recent_events(limit=500, public_only=True):
                    if int(item.get("event_id", -1)) == target_id:
                        continue
                    item_links = {str(item.get(key)) for key in ("causation_id", "correlation_id", "intent_id") if item.get(key)}
                    if links & item_links:
                        related.append(self._public_event(item, world_label))
                        if len(related) >= 50:
                            break
            return {"status": "ok", "event": self._public_event(event, world_label), "related": related}

    def dialogue_history(self, actor_id: str, *, counterpart: str = "", after_id: int = 0, limit: int = 30) -> list[dict[str, Any]]:
        with self._store.read_transaction():
            return self._store.repositories.social.list_dialogue_exchanges(actor_id, counterpart=counterpart, after_id=after_id, limit=limit)

    def dialogue_listener_controller(self, dialogue_id: int) -> str | None:
        with self._store.read_transaction():
            repo = self._store.repositories
            exchange = repo.social.get_dialogue_exchange(dialogue_id)
            return controller_mode(repo.entities.get_agent(exchange["listener_id"])) if exchange else None

    def trade_offers(self, actor_id: str, *, include_closed: bool = False) -> list[dict[str, Any]]:
        with self._store.read_transaction():
            return self._store.repositories.social.list_trade_offers(str(actor_id), include_closed=bool(include_closed))

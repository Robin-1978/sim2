"""Persist scheduler state and commit interactions at the world boundary."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ..world.behavior.controllers import controller_mode
from ..world.evolution.agent_roles import actor_workflow
from .time import minutes_until_next_day_phase
from .service import PlatformService


@dataclass
class DecisionSchedule:
    decision_not_before: dict[str, int] = field(default_factory=dict)
    llm_error_count: dict[str, int] = field(default_factory=dict)
    llm_retry_until: dict[str, int] = field(default_factory=dict)
    failure_seen: dict[str, int] = field(default_factory=dict)
    wait_streak: dict[str, int] = field(default_factory=dict)
    decision_event_cursor: int = 0
    provider_retry_pending: bool = False


@dataclass(frozen=True)
class InteractionSchedule:
    not_before: dict[str, int]
    rounds: dict[tuple[str, ...], tuple[int, int]]
    messages: dict[tuple[str, ...], list[tuple[int, str]]]


@dataclass(frozen=True)
class InteractionTurn:
    event_id: int
    recipient_id: str
    role: str | None
    thread: tuple[str, str, str]
    task_type: str
    message: str
    player_message: bool
    context: dict[str, Any]


@dataclass(frozen=True)
class InteractionReply:
    thread: tuple[str, str, str]
    rounds: int
    message: str = ""
    cooldown_until: int | None = None


if TYPE_CHECKING:
    from .targets import TargetResolver


@dataclass(eq=False, repr=False)
class SchedulingService(PlatformService):
    def _scheduler_state(self) -> dict[str, Any]:
        return self.store.repositories.metadata.get("runtime_scheduler_state", {}) or {}

    targets: TargetResolver

    def decision_policy(self) -> dict[str, Any]:
        return self.store.repositories.metadata.config_fields("rules", "decision_policy").get("decision_policy") or {}

    def interaction_policy(self) -> dict[str, Any]:
        return self.store.repositories.metadata.config_fields("rules", "interaction_policy").get("interaction_policy") or {}

    def empty_catalog_delay(self, minute: int) -> int:
        maximum = max(1, int(self.decision_policy().get("empty_catalog_retry_minutes", 360) or 360))
        phase_change = minutes_until_next_day_phase(self.store, minute)
        return min(maximum, phase_change) if phase_change is not None else maximum

    def decision_schedule(self) -> DecisionSchedule:
        state = self._scheduler_state()
        decisions = DecisionSchedule()
        for name, default in vars(decisions).items():
            if isinstance(default, dict):
                setattr(decisions, name, {str(key): int(value) for key, value in (state.get(name) or {}).items()})
        decisions.decision_event_cursor = int(state.get("decision_event_cursor", 0) or 0)
        decisions.provider_retry_pending = bool(state.get("provider_retry_pending", False))
        return decisions

    def interaction_schedule(self) -> InteractionSchedule:
        state = self._scheduler_state()
        return InteractionSchedule(
            {str(key): int(value) for key, value in (state.get("interaction_not_before") or {}).items()},
            {tuple(map(str, item["key"])): (int(item.get("last_minute", 0)), int(item.get("rounds", 0)))
             for item in (state.get("interaction_rounds") or []) if isinstance(item, dict) and item.get("key")},
            {tuple(map(str, item["key"])): [(int(row[0]), str(row[1])) for row in (item.get("messages") or [])
                                           if isinstance(row, list) and len(row) == 2]
             for item in (state.get("interaction_messages") or []) if isinstance(item, dict) and item.get("key")},
        )

    def save_decision_schedule(self, schedule: DecisionSchedule) -> None:
        with self.store.transaction():
            state = self._scheduler_state()
            self.store.repositories.metadata.set("runtime_scheduler_state", {**state, **vars(schedule)})

    def set_interaction_cooldown(self, actor_id: str, until: int) -> None:
        with self.store.transaction():
            state = self._scheduler_state()
            state["interaction_not_before"] = {**(state.get("interaction_not_before") or {}), actor_id: until}
            self.store.repositories.metadata.set("runtime_scheduler_state", state)

    def simulation_statistics(self) -> dict[str, Any]:
        with self.store.read_transaction():
            repo = self.store.repositories
            agents = repo.entities.list_agents()
            vital = repo.metadata.config_fields("rules", "vital_attribute").get("vital_attribute")
            locations = {(actor.get("initial_state") or {}).get("location_id") for actor in agents}
            return {
                "event_types": repo.events.event_type_counts(),
                "behavior_starts": repo.events.behavior_start_counts(),
                "locations": len(locations - {None}),
                "memories": self.store.connection.execute("SELECT COUNT(*) FROM memory_item").fetchone()[0],
                "relationships": self.store.connection.execute("SELECT COUNT(*) FROM relationship").fetchone()[0],
                "agents": len(agents),
                "depleted_vitals": [actor["id"] for actor in agents
                                    if vital and float((actor.get("initial_state") or {}).get(str(vital), 0) or 0) <= 0],
            }

    def pending_interaction_ids(self, *, after: int = 0, limit: int = 100) -> list[int]:
        with self.store.read_transaction():
            events = self.store.repositories.events
            events.migrate_interaction_consumption()
            return [row["event_id"] for row in events.pending_interactions(after=after, limit=limit)]

    def interaction_turn(self, event_id: int) -> InteractionTurn | None:
        with self.store.read_transaction():
            repo = self.store.repositories
            rows = repo.events.pending_interactions(after=event_id - 1, limit=1)
            if not rows or rows[0]["event_id"] != event_id:
                return None
            return self._interaction_turn(rows[0], repo.metadata.get("evolution", {}) or {})

    def _interaction_turn(self, event: dict, evolution: dict) -> InteractionTurn:
        repo = self.store.repositories
        event_type = event["event_type"]
        kind = "dialogue" if event_type == "dialogue.completed" else "trade"
        sender = str(event.get("actor_id") or "")
        recipient = str(event.get("target_id") or event.get("recipient_id") or "")
        first, second = sorted((sender, recipient))
        thread = (kind, first, second)
        role = None
        if sender and recipient and sender != recipient:
            try:
                actor = repo.entities.get_agent(recipient)
            except KeyError:
                pass
            else:
                if controller_mode(actor) == "llm":
                    role = actor_workflow(evolution, actor, "resident_turn")
        if role is None:
            return InteractionTurn(event["event_id"], recipient, None, thread, "", "", False, {})
        data = event.get("data") if isinstance(event.get("data"), dict) else event
        dialogue_id = data.get("dialogue_id")
        dialogue = repo.social.get_dialogue_exchange(dialogue_id) if dialogue_id is not None else None
        offer_id = data.get("offer_id") if kind == "trade" else None
        if kind == "trade":
            offer = repo.social.get_trade_offer(str(offer_id or ""))
            if not offer or offer["status"] != "open" or offer["recipient_id"] != recipient:
                return InteractionTurn(event["event_id"], recipient, None, thread, "", "", False, {})
        message = str((dialogue or {}).get("message") or "").strip()
        player_message = kind == "dialogue" and bool(dialogue and dialogue.get("origin") == "player")
        try:
            name = str(repo.entities.get_entity(sender).get("name", sender))
        except KeyError:
            name = sender
        context = {
            "from": name, "topic": str((dialogue or {}).get("topic") or data.get("topic") or "general"),
            "message": message or "The other participant opened this topic without a written message.",
            "origin": "player" if player_message else "agent",
            "sender_id": sender, "offer_id": offer_id,
        }
        task_type = "instant:player_dialogue.completed" if player_message else f"instant:{event_type}"
        return InteractionTurn(event["event_id"], recipient, role, thread, task_type, message, player_message, context)

    @contextmanager
    def interaction_consumer(self) -> Iterator[bool]:
        """Keep one reply dispatcher per instance without holding a database transaction."""

        import fcntl

        path = self.store.db_path.resolve()
        with path.with_name(path.name + ".interactions.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                yield False
            else:
                yield True

    def finish_interaction(
        self, event_id: int, minute: int, reply: InteractionReply | None = None,
        *, submit: Callable[[], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Record consumption in the same transaction as its accepted effects."""

        with self.store.transaction():
            repo = self.store.repositories
            if submit is not None:
                pending = repo.events.pending_interactions(after=event_id - 1, limit=1)
                if not pending or pending[0]["event_id"] != event_id:
                    return {"status": "rejected", "failed_check": "stale_interaction", "retryable": True}
                result = submit()
                if result.get("status") != "accepted":
                    return result
            else:
                result = {"status": "accepted"}
            repo.events.complete_interaction(event_id, minute)
            pending = repo.events.pending_interactions(limit=1)
            cursor = min(event_id, pending[0]["event_id"] - 1) if pending else event_id
            repo.metadata.set("interaction_event_cursor", cursor)
            if reply is not None:
                self._record_reply(minute, reply)
            return result

    def _record_reply(self, minute: int, reply: InteractionReply) -> None:
        state = self._scheduler_state()
        thread = list(reply.thread)
        rounds = [row for row in state.get("interaction_rounds", []) if row.get("key") != thread]
        state["interaction_rounds"] = [*rounds, {"key": thread, "last_minute": minute, "rounds": reply.rounds}]
        pair = thread[1:]
        if reply.message:
            messages = {tuple(row["key"]): row["messages"] for row in state.get("interaction_messages", [])}
            messages[tuple(pair)] = [*(messages.get(tuple(pair)) or [])[-7:], [minute, reply.message]]
            state["interaction_messages"] = [{"key": list(key), "messages": rows} for key, rows in messages.items()]
        if reply.cooldown_until is not None:
            deadlines = dict(state.get("interaction_not_before") or {})
            deadlines.update(dict.fromkeys(pair, reply.cooldown_until))
            state["interaction_not_before"] = deadlines
        self.store.repositories.metadata.set("runtime_scheduler_state", state)

    def decision_wakes(self, cursor: int) -> tuple[int, set[str]]:
        """Return only resident identities whose decision backoff may be released."""

        repo = self.store.repositories
        with self.store.read_transaction():
            policy = (repo.metadata.rules().get("decision_policy") or {})
            wake_events = {str(value) for value in (policy.get("wake_events") or []) if str(value)}
            if not wake_events:
                return cursor, set()
            rows = self.store.connection.execute(
                "SELECT event_id,event_type,actor_id,data_json FROM event_log WHERE event_id>? ORDER BY event_id LIMIT 2000",
                (cursor,),
            ).fetchall()
            if not rows:
                return cursor, set()
            known = {str(item["id"]) for item in repo.entities.list_agents()}
            woken = set()
            for row in rows:
                if row["event_type"] not in wake_events:
                    continue
                try:
                    data = json.loads(row["data_json"] or "{}")
                except (TypeError, ValueError):
                    data = {}
                if not isinstance(data, dict):
                    data = {}
                candidates = [row["actor_id"], *(data.get(key) for key in (
                    "target_id", "recipient_id", "listener_id", "patient_id", "counterparty_id",
                ))]
                for key in ("audience", "assigned_to"):
                    if isinstance(data.get(key), list):
                        candidates.extend(data[key])
                for value in candidates:
                    if value is None:
                        continue
                    actor_id = str(value)
                    actor_id = self.targets.canonical_id(actor_id) or actor_id
                    if actor_id in known:
                        woken.add(actor_id)
            return int(rows[-1]["event_id"]), woken

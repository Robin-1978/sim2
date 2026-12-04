"""Unified server-sent event stream with role filtering and resume support."""

from __future__ import annotations

import json
import queue
import threading
import time
from collections import deque
from contextlib import nullcontext
from typing import Any


from ..scene_life import WATCH_EVENT_TYPES


_OBSERVER_TYPES = {"ready", "timeline", "runtime", "dialogue", "decisions"}
_RESET_TYPES = {"world.restored", "stream.reset"}
_HISTORY_LIMIT = 1200
_PLAYER_TYPES = {
    "ready",
    "timeline",
    "runtime",
    "player.view.changed",
    "feed.append",
    "dialogue",
    "dialogue.append",
    "trade.changed",
    "chapter.changed",
    "task.progress",
    "task.completed",
}


class Subscription:
    def __init__(self, role: str, player_id: str, ticks: bool, *, compact: bool = False, instance_id: str | None = None):
        self.role = role
        self.player_id = player_id
        self.ticks = ticks
        self.compact = compact and role == "player"
        self.instance_id = instance_id
        self.queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=_HISTORY_LIMIT + 1)
        self.closed = False

    def put(self, envelope: dict[str, Any]) -> None:
        if self.closed:
            return
        try:
            self.queue.put_nowait(envelope)
        except queue.Full:
            # The transport reconnects using the last cursor actually received.
            self.closed = True

    def accepts(self, envelope: dict[str, Any]) -> bool:
        kind = str(envelope.get("type") or "")
        if kind in _RESET_TYPES:
            return True
        audience = envelope.get("audience")
        if kind == "timeline" and self.compact:
            return False
        if (audience == "compact" and not self.compact) or (audience == "standard" and self.compact):
            return False
        if self.role == "operator":
            return True
        data = envelope.get("data") if isinstance(envelope.get("data"), dict) else {}
        owner = str(data.get("player_id") or "")
        if self.role == "player":
            if owner and owner != self.player_id:
                return False
            return kind in _PLAYER_TYPES
        if owner:
            return False
        return kind in _OBSERVER_TYPES


class StreamHub:
    """Poll world state once and fan deltas out to every subscription."""

    POLL_SECONDS = 0.45
    HEARTBEAT_SECONDS = 15.0

    def __init__(self, server: Any):
        self.server = server
        self._lock = threading.RLock()
        self._subs: set[Subscription] = set()
        self._history: deque[dict[str, Any]] = deque(maxlen=_HISTORY_LIMIT)
        self._history_floor = 0
        self._world_reset_after = 0
        self._seq = 0
        self._after_event = 0
        self._after_chronicle = 0
        self._primed = False
        self._last_runtime = ""
        self._last_dialogue = 0
        self._last_decision = 0
        self._instance_id = server.instance_id
        self._stop = threading.Event()
        try:
            self._prime()
        except Exception:
            self._primed = False
        self._thread = threading.Thread(target=self._run, name="sim2-stream-hub", daemon=True)
        self._thread.start()

    # ---- publishing ---------------------------------------------------------

    def publish(
        self,
        kind: str,
        data: dict[str, Any],
        *,
        event_id: int = 0,
        revision: int = 0,
        world_minute: int = 0,
        audience: str = "",
    ) -> dict[str, Any]:
        with self._lock:
            self._seq += 1
            envelope = {
                "cursor": self._seq,
                "event_id": int(event_id or 0),
                "revision": int(revision or 0),
                "type": str(kind),
                "world_minute": int(world_minute or 0),
                "data": dict(data or {}),
            }
            if audience:
                envelope["audience"] = audience
            instance_id = self.server.instance_id
            if instance_id != self._instance_id:
                return envelope
            if len(self._history) == _HISTORY_LIMIT:
                self._history_floor = self._history[0]["cursor"]
            self._history.append(envelope)
            for sub in self._subs:
                if self._is_current(sub) and sub.accepts(envelope):
                    sub.put(envelope)
        return envelope

    def _is_current(self, sub: Subscription) -> bool:
        return sub.instance_id is None or sub.instance_id == self.server.instance_id

    def subscribe(
        self, role: str, player_id: str, after: int, ticks: bool = False, *,
        compact: bool = False, instance_id: str | None = None,
    ) -> Subscription:
        role = role if role in {"operator", "player"} else "observer"
        sub = Subscription(role, player_id, ticks, compact=compact, instance_id=instance_id)
        with self._lock:
            after = max(0, int(after))
            latest = self._seq
            sub.put({
                "cursor": min(after, latest),
                "event_id": 0,
                "revision": 0,
                "type": "ready",
                "world_minute": 0,
                "data": {"after": after, "cursor": latest},
            })
            if self._is_current(sub) and self._instance_id == self.server.instance_id:
                if after < self._history_floor or after > latest:
                    sub.put({"cursor": latest, "type": "stream.reset", "data": {}})
                else:
                    for envelope in self._history:
                        if envelope["cursor"] > after and sub.accepts(envelope):
                            sub.put(envelope)
            self._subs.add(sub)
        return sub

    def reset_after_restore(self, event_id: int) -> None:
        self._reset_world(event_id, "world.restored")

    def reset_after_activation(self, event_id: int) -> None:
        self._reset_world(event_id, "stream.reset")

    def _reset_world(self, event_id: int, kind: str) -> None:
        with self._lock:
            self._instance_id = self.server.instance_id
            self._history.clear()
            self._history_floor = self._seq
            self._world_reset_after = self._seq
            for sub in self._subs:
                while True:
                    try:
                        sub.queue.get_nowait()
                    except queue.Empty:
                        break
                if not self._is_current(sub):
                    sub.put({"cursor": self._seq, "type": "instance.changed", "data": {"instance_id": self._instance_id}})
            self._after_event = self._after_chronicle = event_id
            self._last_runtime = ""
            self._last_dialogue = self._last_decision = 0
            self._primed = True
            self.publish(kind, {})

    def unsubscribe(self, sub: Subscription) -> None:
        sub.closed = True
        with self._lock:
            self._subs.discard(sub)

    # ---- SSE transport ------------------------------------------------------

    def serve(self, handler: Any, sub: Subscription) -> None:
        try:
            handler.send_response(200)
            handler.send_header("content-type", "text/event-stream; charset=utf-8")
            handler.send_header("cache-control", "no-cache")
            handler.send_header("connection", "keep-alive")
            handler.send_header("x-accel-buffering", "no")
            handler.end_headers()
            last_beat = time.monotonic()
            while not self._stop.is_set() and not sub.closed:
                if not self._is_current(sub):
                    _emit(handler, {
                        "cursor": self._seq, "type": "instance.changed",
                        "data": {"instance_id": self.server.instance_id},
                    })
                    return
                try:
                    envelope = sub.queue.get(timeout=1.0)
                except queue.Empty:
                    envelope = None
                if not self._is_current(sub):
                    continue
                if envelope is not None and (envelope["type"] == "ready" or envelope["cursor"] > self._world_reset_after):
                    if not _emit(handler, envelope):
                        return
                if time.monotonic() - last_beat >= self.HEARTBEAT_SECONDS:
                    last_beat = time.monotonic()
                    try:
                        handler.wfile.write(b": ping\n\n")
                        handler.wfile.flush()
                    except ValueError:
                        return
        except ConnectionError:
            return
        finally:
            handler.close_connection = True
            self.unsubscribe(sub)

    # ---- poll loop ----------------------------------------------------------

    def _run(self) -> None:
        while not self._stop.wait(self.POLL_SECONDS):
            try:
                self._poll_once()
            except Exception:
                # A transient DB or instance switch error must not kill the hub.
                continue

    def _poll_once(self) -> None:
        # Keep a poll and its cursor updates on the same side of restore/activation.
        with getattr(self.server, "_control_lock", nullcontext()):
            self._poll_current_world()

    def _poll_current_world(self) -> None:
        with self._lock:
            instance_id = self.server.instance_id
            if instance_id != self._instance_id:
                self._instance_id = instance_id
                self._history.clear()
                self._history_floor = self._seq
                self._primed = False
                self._last_runtime = ""
                self._last_dialogue = self._last_decision = 0
            subs = [sub for sub in self._subs if not sub.closed and self._is_current(sub)]
            if not subs:
                return
            standard = any(not sub.compact for sub in subs)
            players = tuple(sorted({sub.player_id for sub in subs if sub.compact and sub.player_id}))
        if not self.server.has_world:
            self._runtime_changed()
            return
        if not self._primed:
            self._prime()
        if standard:
            self._poll_standard()
        if players:
            self._poll_chronicle(players)
        if not standard:
            self._after_event = self._after_chronicle
        if not players:
            self._after_chronicle = self._after_event
        self._runtime_changed()

    def _poll_standard(self) -> None:
        timeline = self.server.service_call("timeline", 200, self._after_event, False, False)
        events = timeline.get("events", []) if isinstance(timeline, dict) else []
        if events:
            self._after_event = max(self._after_event, int(timeline.get("next_after_event_id", self._after_event) or self._after_event))
            max_event = max(int(item.get("event_id", 0) or 0) for item in events)
            revision = self.server.world_revision()
            minute = max(int(item.get("world_minute", 0) or 0) for item in events)
            self.publish(
                "timeline",
                {"events": events, "next_after_event_id": self._after_event},
                event_id=max_event,
                revision=revision,
                world_minute=minute,
            )
            kinds = {str(item.get("event_type") or "") for item in events}
            if kinds & {"dialogue.completed"}:
                self._publish_dialogue()
            if any(kind.startswith("behavior.") for kind in kinds):
                self._publish_decisions()
            if any(kind.startswith("trade.") for kind in kinds):
                self.publish("trade.changed", {}, event_id=max_event, revision=revision, world_minute=minute, audience="standard")
            if kinds & {"story.beat.activated", "story.ending"}:
                self.publish("chapter.changed", {}, event_id=max_event, revision=revision, world_minute=minute, audience="standard")
            # Any committed event can change a player's scene, needs or goals.
            self.publish(
                "player.view.changed",
                {"reason": "world.changed"},
                event_id=max_event,
                revision=revision,
                world_minute=minute,
                audience="standard",
            )
            self.publish(
                "feed.append",
                {"events": events},
                event_id=max_event,
                revision=revision,
                world_minute=minute,
                audience="standard",
            )

    def _poll_chronicle(self, players: tuple[str, ...]) -> None:
        timeline = self.server.service_call("player_chronicle", 80, self._after_chronicle, False, players)
        events = timeline["events"]
        self._after_chronicle = max(self._after_chronicle, timeline["next_after_event_id"])
        if not events:
            return
        public_types = timeline["public_types"]
        public = [item for item in events if public_types is None or item["event_type"] in public_types]
        envelope = {
            "revision": timeline["revision"], "world_minute": timeline["world_minute"],
            "event_id": events[-1]["event_id"], "audience": "compact",
        }
        kinds = {item["event_type"] for item in events}
        if "dialogue.completed" in kinds:
            self._publish_dialogue()
        if any(kind.startswith("trade.") for kind in kinds):
            self.publish("trade.changed", {}, **envelope)
        if kinds & {"story.beat.activated", "story.beat.completed", "story.ending"}:
            self.publish("chapter.changed", {}, **envelope)
        if public:
            self.publish("feed.append", {"events": public}, **envelope)
        if public or kinds & WATCH_EVENT_TYPES or kinds & {"artwork.ready", "story.beat.activated", "story.beat.completed", "story.ending"}:
            self.publish("player.view.changed", {"reason": "world.changed"}, **envelope)
        else:
            changed_actors = {item.get("actor_id") for item in events if item["event_type"].startswith("behavior.")}
            for player_id in changed_actors.intersection(players):
                self.publish("player.view.changed", {"reason": "player.activity", "player_id": player_id}, **envelope)

    def _prime(self) -> None:
        latest = self.server.service_call("timeline", 1, 0, False, True)
        events = latest.get("events", []) if isinstance(latest, dict) else []
        self._after_event = max([int(item.get("event_id", 0) or 0) for item in events] + [0])
        self._after_chronicle = self._after_event
        self._primed = True

    def _runtime_changed(self) -> None:
        try:
            runtime = self.server.runtime_status()
        except Exception:
            return
        signature = json.dumps(runtime, ensure_ascii=False, sort_keys=True, default=str)
        if signature == self._last_runtime:
            return
        self._last_runtime = signature
        self.publish(
            "runtime",
            runtime,
            revision=int(runtime.get("world_revision", 0) or 0),
            world_minute=int(runtime.get("world_minute", 0) or 0),
        )

    def _publish_dialogue(self) -> None:
        try:
            dialogue = self.server.service_call("observer_dialogue", 20)
        except Exception:
            return
        exchanges = dialogue.get("exchanges", []) if isinstance(dialogue, dict) else []
        fresh = [item for item in exchanges if int(item.get("dialogue_id", -1) or -1) > self._last_dialogue]
        if not fresh:
            return
        self._last_dialogue = max([self._last_dialogue] + [int(item.get("dialogue_id", -1) or -1) for item in exchanges])
        self.publish("dialogue", {"exchanges": fresh})

    def _publish_decisions(self) -> None:
        try:
            decisions = self.server.service_call("observer_decisions", 20)
        except Exception:
            return
        items = decisions.get("decisions", []) if isinstance(decisions, dict) else []
        fresh = [item for item in items if int(item.get("event_id", -1) or -1) > self._last_decision]
        if not fresh:
            return
        self._last_decision = max([self._last_decision] + [int(item.get("event_id", -1) or -1) for item in items])
        self.publish("decisions", {"decisions": fresh})

    def close(self) -> None:
        self._stop.set()
        with self._lock:
            subs = list(self._subs)
            self._subs.clear()
        for sub in subs:
            sub.closed = True
        self._thread.join(timeout=2.0)


def _emit(handler: Any, envelope: dict[str, Any]) -> bool:
    try:
        body = json.dumps(envelope, ensure_ascii=False)
        event_id = "" if envelope["type"] == "ready" else f"id: {envelope['cursor']}\n"
        handler.wfile.write(f"{event_id}event: {envelope['type']}\ndata: {body}\n\n".encode("utf-8"))
        handler.wfile.flush()
        return True
    except (ConnectionError, ValueError):
        return False

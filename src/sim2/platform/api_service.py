from __future__ import annotations

from dataclasses import dataclass

import hashlib
import re
import secrets
import sqlite3
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable
from uuid import uuid4

from ..world.player_template import PlayerTemplateError, parse_player_template
from .time import world_time_view
from .map_view import build_map_view
from .timeline import build_timeline
from .model_quota import model_request_usage
from .rule_runtime import RuntimeRules
from .service import PlatformService


if TYPE_CHECKING:
    from .events import EventService
    from .memory.service import MemoryService
    from .projects import ProjectService
    from ..infra.storage.snapshots import SnapshotRepository
    from .targets import TargetResolver
    from .view.compiler import AgentViewCompiler


@dataclass(eq=False, repr=False)
class RuntimeApiService(PlatformService):
    """Public runtime commands and projections."""

    events: EventService
    memory: MemoryService
    projects: ProjectService
    rules: RuntimeRules
    snapshots: SnapshotRepository
    targets: TargetResolver
    view: AgentViewCompiler

    def status(self) -> dict[str, Any]:
        with self.store.read_transaction():
            try:
                identity = self.store.current_instance_identity()
            except (OSError, ValueError, sqlite3.DatabaseError) as exc:
                return {"status": "unavailable", "world_minute": None, "instance_id": None, "error": str(exc)}
            return {"status": self.store.repositories.metadata.get("runtime_status", "running"),
                    "world_minute": identity["world_minute"], "instance_id": identity["instance_id"]}

    def health(self) -> dict[str, Any]:
        """Return a read-only liveness check for external process probes."""

        with self.store.read_transaction():
            status = self.status()
            if status["status"] == "unavailable":
                return {**status, "status": "degraded", "database": "unavailable", "runtime": "unavailable"}
            database = self.store.integrity_status()
            return {"status": "ok" if database == "ok" else "degraded", "database": database,
                    "runtime": status["status"], "world_minute": status["world_minute"], "instance_id": status["instance_id"],
                    "memory_retrieval": self.memory.status()}

    def world_revision(self) -> int:
        with self.store.read_transaction():
            return self.store.repositories.metadata.world_revision()

    def latest_event_id(self) -> int:
        with self.store.read_transaction():
            return self.store.repositories.events.latest_event_id()

    def config_version(self) -> str:
        with self.store.read_transaction():
            return str(self.store.repositories.metadata.get("config_version", "") or "")

    def source_directory(self) -> str | None:
        with self.store.read_transaction():
            report = self.store.repositories.metadata.get("bootstrap_report", {}) or {}
            path = report.get("config_dir") if isinstance(report, dict) else None
            return path if isinstance(path, str) and path.strip() else None

    def world_artwork(self, digest: str) -> bytes | None:
        with self.store.read_transaction():
            return self.store.repositories.artwork.get(digest)

    def actor_name(self, actor_id: str) -> str:
        with self.store.read_transaction():
            try:
                return str(self.store.repositories.entities.get_agent(actor_id).get("name") or actor_id)
            except KeyError:
                return actor_id

    def resolve_agent_id(self, value: str | None) -> str:
        """Resolve an exact name for a client while preserving an unknown input."""

        raw = str(value or "").strip()
        if not raw:
            return ""
        with self.store.read_transaction():
            try:
                candidate = self.targets.canonical_id(raw) or raw
                return str(self.store.repositories.entities.get_agent(candidate).get("id") or candidate)
            except KeyError:
                return raw

    def player_state(self, actor_id: str) -> dict[str, Any]:
        with self.store.read_transaction():
            repo = self.store.repositories
            try:
                agent = repo.entities.get_agent(actor_id)
            except KeyError:
                return {"exists": False, "active": False, "world_minute": 0, "world_revision": 0}
            state = agent.get("initial_state") or {}
            active = bool(state.get("status") in {"executing", "paused"} or state.get("active_action") or state.get("active_bt_instance"))
            return {"exists": True, "active": active, "world_minute": repo.metadata.world_minute(),
                    "world_revision": repo.metadata.world_revision()}

    def model_usage(self) -> dict[str, Any]:
        with self.store.read_transaction():
            return self.store.repositories.llm.llm_cache_metrics()

    def model_budget_usage(self) -> dict[str, Any]:
        with self.store.read_transaction():
            return model_request_usage(self.store)

    def pause(self, reason: str = "operator") -> dict[str, Any]:
        with self.store.transaction():
            self.store.repositories.metadata.set("runtime_status", "paused")
            minute = int(self.store.repositories.metadata.get("world_minute", 0))
            self.events.append("runtime.paused", None, minute, {"reason": reason})
        return self.status()

    def resume(self, reason: str = "operator") -> dict[str, Any]:
        with self.store.transaction():
            self.store.repositories.metadata.set("runtime_status", "running")
            minute = int(self.store.repositories.metadata.get("world_minute", 0))
            self.events.append("runtime.resumed", None, minute, {"reason": reason})
        return self.status()

    def inject_event(self, event_type: str, payload: dict[str, Any], actor_id: str | None = None) -> dict[str, Any]:
        if not event_type.strip():
            raise ValueError("event_type is required")
        minute = int(self.store.repositories.metadata.get("world_minute", 0))
        with self.store.transaction():
            event_id = self.events.append(event_type, actor_id, minute, payload, project_evidence=False)
        return {"status": "accepted", "event_id": event_id, "world_minute": minute}

    def enter_owned_player(self, player_id: str, origin_id: str, name: str | None, *,
                           resume_token: str, authorized: bool) -> dict[str, Any]:
        """Claim a new browser character or prove ownership before resuming a save."""
        metadata = self.store.repositories.metadata
        browser_claim = not player_id and re.fullmatch(r"[0-9a-f]{64}", resume_token) is not None
        if browser_claim:
            # The same browser can retry creation even before it learns the generated id.
            player_id = "player_" + hashlib.sha256(f"player:{resume_token}".encode()).hexdigest()[:32]
        with self.store.transaction():
            try:
                existing = self.store.repositories.entities.get_agent(player_id) if player_id else None
            except KeyError:
                existing = None
            verified = False
            if existing and existing.get("role") == "player":
                digest = hashlib.sha256(resume_token.encode()).hexdigest()
                verified = secrets.compare_digest(metadata.get(f"player_resume_hash:{player_id}", ""), digest)
                if not verified and not authorized:
                    raise PermissionError("请从创建角色的浏览器继续，或由存档管理者恢复角色。")
            if browser_claim and existing and (existing.get("name") != name or existing.get("origin_id") != origin_id):
                return {"status": "rejected", "failed_check": "entry_changed",
                        "message": "这个浏览器已经建过角色。请刷新入口后继续原角色。"}
            result = self.enter_player(player_id, origin_id, name=name)
            if result.get("status") != "accepted":
                return result
            if not verified:
                if not browser_claim:
                    resume_token = secrets.token_urlsafe(32)
                digest = hashlib.sha256(resume_token.encode()).hexdigest()
                metadata.set(f"player_resume_hash:{result['player_id']}", digest)
            return {**result, "resume_token": resume_token}

    def enter_player(self, player_id: str, origin_id: str, *, name: str | None = None) -> dict[str, Any]:
        """Instantiate a configured origin or resume the saved character."""

        player_id = str(player_id or "").strip()
        if not player_id:
            player_id = self._new_player_id()
        try:
            existing = self.store.repositories.entities.get_agent(player_id)
        except KeyError:
            existing = None
        if existing is not None:
            if existing.get("role") != "player":
                return {"status": "rejected", "message": "That id belongs to a world character, not a player.", "failed_check": "player_id"}
            return {
                "status": "accepted", "player_id": player_id, "origin_id": existing["origin_id"], "name": existing["name"],
                "location_id": (existing.get("initial_state") or {}).get("location_id"), "resumed": True,
            }
        players = [
            agent for agent in self.store.repositories.entities.list_agents()
            if str(agent.get("role") or "").casefold() == "player"
        ]
        if players:
            current = players[0]
            return {
                "status": "rejected",
                "message": f"This world instance already has one player: {current.get('name') or current.get('id')}. Resume that player instead of creating a second uncontrolled character.",
                "failed_check": "player_limit",
                "player_id": str(current.get("id") or ""),
            }
        try:
            template = parse_player_template(
                self.store.repositories.metadata.get("player_template", {}),
                require_entry=True,
            )
        except PlayerTemplateError as exc:
            return {
                "status": "rejected",
                "message": str(exc),
                "failed_check": "player_template",
                "retryable": False,
            }
        origins = template["origins"]
        origin = next((item for item in origins if item.get("id") == str(origin_id or "").strip()), None)
        if origin is None:
            return {
                "status": "rejected",
                "message": "The selected origin is not configured.",
                "failed_check": "origin_id",
                "retryable": True,
                "allowed_values": [str(item["id"]) for item in origins],
            }
        location_id = template["entry_location_id"]
        if not location_id:
            return {"status": "rejected", "message": "The player template does not configure an entry location.", "failed_check": "entry_location_id", "retryable": False}
        try:
            self.store.repositories.entities.get_entity(location_id)
        except KeyError:
            return {"status": "rejected", "message": "The configured player entry location does not exist.", "failed_check": "entry_location_id", "retryable": False}
        state_defaults = self.rules.attribute_schema.state_defaults()
        state_defaults.update({"location_id": location_id, "status": "idle", "injuries": [], "conditions": [], "active_bt_instance": None, "active_action": None, "remaining_minutes": 0})
        needs = self.rules.attribute_schema.need_defaults()
        for item in ((self.store.repositories.metadata.get("rules", {}) or {}).get("needs", []) or []):
            if isinstance(item, dict) and item.get("id"):
                needs.setdefault(str(item["id"]), float(item.get("target", 100)))
        state_defaults["reputation"] = template["initial_reputation"]
        origin_id = str((origin or {}).get("id") or origin_id or "")
        base_knowledge = list(template.get("knowledge_seed") or [])
        knowledge_seed = base_knowledge + [
            str(item) for item in ((origin or {}).get("knowledge_seed") or [])
            if str(item) not in base_knowledge
        ]
        agent = {
            "id": player_id,
            "name": name or player_id,
            "role": "player",
            "controller": template["controller"],
            "origin_id": origin_id,
            "faction_ids": list(template["initial_faction_ids"]),
            "traits": dict(origin.get("traits") or {}),
            "ultimate_goal": origin.get("starting_goal") or "Find a meaningful place in this world.",
            "beliefs": [],
            "needs": needs,
            "knowledge_seed": knowledge_seed,
            "initial_bt_ids": list(template.get("initial_bt_ids") or []),
            "capabilities": self._player_capabilities(template, origin),
            "initial_state": state_defaults,
            "inventory": self._player_inventory(template, origin),
        }
        minute = int(self.store.repositories.metadata.get("world_minute", 0))
        with self.store.transaction():
            self.store.repositories.entities.put_agent(player_id, agent, agent["name"])
            for fact in agent["knowledge_seed"]:
                self.store.repositories.memory.put_knowledge_fact(player_id, str(fact), {"fact": str(fact), "source_type": "player_template", "confidence": 1.0})
            self.events.append("player.entered", player_id, minute, {"origin_id": origin_id, "location_id": location_id})
            opening = dict((origin or {}).get("opening") or {})
            if opening.get("summary"):
                self.events.append(
                    str(opening.get("event_type") or "origin.opening"),
                    player_id,
                    minute,
                    {
                        "origin_id": origin_id,
                        "origin_name": str((origin or {}).get("name") or origin_id),
                        "location_id": location_id,
                        "summary": str(opening["summary"]),
                    },
                )
        return {
            "status": "accepted",
            "player_id": player_id,
            "name": str(agent["name"]),
            "origin_id": origin_id,
            "location_id": location_id,
            "resumed": False,
        }

    def _new_player_id(self) -> str:
        """Return an unused stable id for a newly created character."""

        for _ in range(16):
            candidate = f"player_{uuid4().hex[:12]}"
            try:
                self.store.repositories.entities.get_agent(candidate)
            except KeyError:
                return candidate
        return f"player_{uuid4().hex}"

    @staticmethod
    def _player_capabilities(template: dict[str, Any], origin: dict[str, Any] | None) -> dict[str, float]:
        values = {str(key): float(value) for key, value in (template.get("capabilities") or {}).items()}
        values.update({str(key): float(value) for key, value in ((origin or {}).get("capabilities") or {}).items()})
        return values

    @staticmethod
    def _player_inventory(template: dict[str, Any], origin: dict[str, Any] | None) -> dict[str, float]:
        values = {str(key): float(value) for key, value in (template.get("inventory") or {}).items()}
        values.update({str(key): float(value) for key, value in ((origin or {}).get("inventory") or {}).items()})
        return values

    def decision_view(self, agent_id: str, role: str = "agent_decision", *, include_diagnostics: bool = False) -> dict[str, Any]:
        return self.view.build_decision_view(agent_id, role=role, include_diagnostics=include_diagnostics)

    def observer_view(self, *, event_limit: int = 20) -> dict[str, Any]:
        """Return public whole-world telemetry without private memories."""

        with self.store.read_transaction():
            behavior_defs = {
                str(item.get("id")): item for item in self.store.repositories.entities.get_definitions("bt_def")
            }
            agents = []
            for agent in self.store.repositories.entities.list_agents():
                state = agent.get("initial_state", {}) or {}
                location_id = str(state.get("location_id") or "")
                try:
                    location_name = str(self.store.repositories.entities.get_entity(location_id).get("name") or location_id)
                except KeyError:
                    location_name = location_id or "unknown"
                behavior_id = str(state.get("active_behavior_id") or "")
                behavior = behavior_defs.get(behavior_id, {})
                agents.append({
                    "id": agent["id"],
                    "name": agent.get("name", agent["id"]),
                    "role": agent.get("role", "agent"),
                    "location_id": location_id,
                    "location": location_name,
                    "status": state.get("status", "idle"),
                    "attributes": self.rules.attribute_schema.values(state, agent.get("needs", {}) or {}, agent.get("inventory", {}) or {}),
                    "active_behavior_id": behavior_id or None,
                    "active_behavior": (
                        behavior.get("agent_label")
                        or behavior.get("summary")
                        or behavior.get("description")
                        or behavior_id
                        or None
                    ),
                    "remaining_minutes": state.get("remaining_minutes", 0),
                })
            public_events = []
            for event in self.store.repositories.events.recent_observer_events(limit=event_limit):
                public = {key: event.get(key) for key in ("event_id", "event_type", "actor_id", "world_minute")}
                for key in ("summary", "behavior_id", "action_id", "result", "change_type", "effect", "activation"):
                    if event.get(key) is not None:
                        public[key] = event[key]
                public_events.append(public)
            return {
                "status": "ok",
                "world_time": int(self.store.repositories.metadata.get("world_minute", 0)),
                "world_clock": world_time_view(self.store),
                "world_id": self.store.repositories.metadata.get("world_id"),
                "world_properties": self.store.repositories.metadata.get("world_properties", {}) or {},
                "agents": agents,
                "entity_counts": {entity_type: len(self.store.repositories.entities.entities_of_type(entity_type)) for entity_type in ("location", "agent", "faction", "resource", "object")},
                "recent_events": public_events,
                "projects": self.projects.public_projects(),
                "private_data": "excluded",
            }

    def map_view(self, *, viewer_id: str | None = None, observer: bool = False) -> dict[str, Any]:
        """Return the visible location topology for text, TUI or HTTP clients."""

        with self.store.read_transaction():
            return build_map_view(self.store, viewer_id=viewer_id, observer=observer)

    def timeline(self, *, limit: int = 100, after_event_id: int = 0, include_ticks: bool = False, latest: bool = False) -> dict[str, Any]:
        with self.store.read_transaction():
            return build_timeline(self.store, limit=limit, after_event_id=after_event_id, include_ticks=include_ticks, latest=latest)

    def tick_snapshot(self) -> dict[str, Any]:
        """Expose the current read-only boundary for schedulers and audits."""

        return self.store.world_snapshot()

    def metrics(self) -> dict[str, Any]:
        with self.store.read_transaction():
            return self.snapshots.metrics()

    def export_audit(self) -> dict[str, Any]:
        with self.store.read_transaction():
            return self.snapshots.export_audit()

    def snapshot(self, destination: Path) -> Path:
        return self.snapshots.snapshot(destination)

    def restore_snapshot(self, source: Path, *, before_apply: Callable[[], None] | None = None) -> dict[str, Any]:
        with self.snapshots.prepare_restore(source) as staged:
            try:
                compiled = RuntimeRules.load(staged, self.targets)
            except (AttributeError, TypeError, ValueError) as exc:
                raise ValueError(f"snapshot contains invalid runtime configuration: {exc}") from exc
            if before_apply:
                before_apply()
            with self.store.read_transaction():
                self.snapshots.apply_restore(staged)
                self.rules.replace(compiled)
                return self.status()

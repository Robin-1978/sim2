from __future__ import annotations

from pathlib import Path
from typing import Any

from ..bridge.simulation.runner import run_simulation
from ..platform.runtime import Platform
from ..world.intents.models import BehaviorIntent
from .authoring import AuthoringService


class ControlService:
    """Small transport-neutral control API for CLI, HTTP or a future UI."""

    def __init__(self, db_path: Path, *, authoring_root: Path | None = None):
        self.platform = Platform(db_path)
        resolved = Path(db_path).resolve()
        container = resolved.parent.parent
        runtime_root = container.parent if container.name == "instances" else container
        if authoring_root is None:
            source = self.platform.source_directory()
            if source:
                candidate = Path(str(source)).resolve().parent
                if candidate.is_dir():
                    authoring_root = candidate
        self.authoring = AuthoringService(authoring_root, runtime_root=runtime_root)

    def close(self) -> None:
        self.platform.close()

    def status(self) -> dict[str, Any]:
        return self.platform.status()

    def health(self) -> dict[str, Any]:
        return self.platform.health()

    def pause(self, reason: str = "operator") -> dict[str, Any]:
        return self.platform.pause(reason)

    def resume(self, reason: str = "operator") -> dict[str, Any]:
        return self.platform.resume(reason)

    def step(self) -> dict[str, Any]:
        return self.platform.step()

    def inject(self, event_type: str, payload: dict[str, Any], actor_id: str | None = None) -> dict[str, Any]:
        return self.platform.inject_event(event_type, payload, actor_id)

    def enter_player(self, player_id: str, origin_id: str, name: str | None = None) -> dict[str, Any]:
        return self.platform.enter_player(player_id, origin_id, name=name)

    def world_artwork(self, digest: str) -> bytes | None:
        return self.platform.world_artwork(digest)

    def world_info(self) -> dict[str, Any]:
        return self.platform.players.world_info()

    def player_entry(self) -> dict[str, Any]:
        return self.platform.players.entry()

    def player_view(self, player_id: str) -> dict[str, Any]:
        return self.platform.players.view(player_id)

    def player_act(self, body: dict[str, Any]) -> dict[str, Any]:
        player_id = str(body.get("player_id") or "").strip()
        if not player_id:
            return {"status": "rejected", "message": "player_id is required"}
        intent = BehaviorIntent.from_json(dict(body), actor_id=player_id)
        return self.platform.submit_behavior(intent)

    def player_wait(self, player_id: str, *, minutes: int = 1) -> dict[str, Any]:
        return self.platform.player_wait(player_id, minutes=minutes)

    def metrics(self) -> dict[str, Any]:
        return self.platform.metrics()

    def observer(self, event_limit: int = 20) -> dict[str, Any]:
        return self.platform.observer_view(event_limit=event_limit)

    def map(self, *, viewer_id: str | None = None, observer: bool = False) -> dict[str, Any]:
        return self.platform.map_view(viewer_id=viewer_id, observer=observer)

    def timeline(self, event_limit: int = 100, after_event_id: int = 0, include_ticks: bool = False, latest: bool = False) -> dict[str, Any]:
        return self.platform.observations.timeline(event_limit, after_event_id, include_ticks, latest)

    def player_chronicle(self, limit: int, after: int, latest: bool, player_ids: tuple[str, ...] = ()) -> dict[str, Any]:
        return self.platform.observations.player_chronicle(limit, after, latest, player_ids)

    def observer_dialogue(self, limit: int = 20) -> dict[str, Any]:
        return self.platform.observations.observer_dialogue(limit)

    def observer_decisions(self, limit: int = 20) -> dict[str, Any]:
        return self.platform.observations.observer_decisions(limit)

    def event_related(self, event_id: int) -> dict[str, Any]:
        return self.platform.observations.event_related(event_id)

    def player_dialogue_history(self, player_id: str, other_id: str = "") -> dict[str, Any]:
        return {"status": "ok", "exchanges": self.platform.observations.dialogue_history(player_id, counterpart=other_id)}

    def dialogue(self, speaker_id: str, listener_id: str, topic: str, message: str, *, offline: bool = False) -> dict[str, Any]:
        result = self.platform.submit_dialogue(speaker_id, listener_id, topic, message, offline=offline)
        if result.get("status") == "accepted" and "reply" not in result:
            if offline or self.platform.observations.dialogue_listener_controller(result["dialogue_id"]) in {"bt", "manual"}:
                return {**result, "reply": {"status": "recorded"}}
        return result

    def trade_offer(self, offerer_id: str, recipient_id: str, give: dict[str, Any], want: dict[str, Any]) -> dict[str, Any]:
        return self.platform.create_trade_offer(offerer_id, recipient_id, give, want)

    def trade_accept(self, recipient_id: str, offer_id: str) -> dict[str, Any]:
        return self.platform.accept_trade_offer(recipient_id, offer_id)

    def trade_counter(self, counterparty_id: str, offer_id: str, give: dict[str, Any], want: dict[str, Any]) -> dict[str, Any]:
        return self.platform.counter_trade_offer(counterparty_id, offer_id, give, want)

    def trade_reject(self, recipient_id: str, offer_id: str) -> dict[str, Any]:
        return self.platform.reject_trade_offer(recipient_id, offer_id)

    def trade_offers(self, agent_id: str, *, include_closed: bool = False) -> list[dict[str, Any]]:
        return self.platform.observations.trade_offers(agent_id, include_closed=include_closed)

    def decide(self, agent_id: str, role: str = "agent_decision", provider: Any | None = None) -> dict[str, Any]:
        """Run one Agent turn for any CLI `decide` equivalent."""

        from ..bridge.agent import AgentBridge
        from ..infra.models.gateway import LLMRouter

        actor = str(agent_id or "").strip()
        if not actor:
            return {"status": "rejected", "message": "agent_id is required", "failed_check": "agent_id"}
        chosen = str(role or "agent_decision").strip() or "agent_decision"
        try:
            active = provider if provider is not None else LLMRouter.from_default_config().provider_for_role(chosen)
        except Exception as exc:
            return {"status": "rejected", "message": str(exc), "failed_check": "provider"}
        try:
            turn = AgentBridge(self.platform, active).run(role=chosen, actor_id=actor)
        except (KeyError, ValueError) as exc:
            return {"status": "rejected", "message": str(exc), "failed_check": "agent_id"}
        return {"response": turn.response, "result": turn.result, "iterations": turn.iterations}

    def simulate(
        self,
        minutes: int,
        *,
        wait_cooldown_minutes: int = 30,
        llm_error_cooldown_minutes: int = 60,
        provider_name: str | None = None,
        providers: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Run the synchronous CLI `simulate` loop without the background supervisor."""

        total = int(minutes)
        if total < 1:
            return {"status": "rejected", "message": "minutes must be at least 1", "failed_check": "minutes"}
        try:
            report = run_simulation(
                self.platform,
                total,
                providers=providers,
                provider_name=provider_name,
                wait_cooldown_minutes=int(wait_cooldown_minutes),
                llm_error_cooldown_minutes=int(llm_error_cooldown_minutes),
            )
        except Exception as exc:
            return {"status": "rejected", "message": str(exc), "failed_check": "simulate"}
        metrics = self.platform.metrics()
        return {"status": "ok", "report": report.as_dict(), "metrics": metrics}

    def audit(self) -> dict[str, Any]:
        return self.platform.export_audit()

    def evolution_tasks(self) -> list[dict[str, Any]]:
        return self.platform.ready_evolution_tasks()

    def snapshot(self, destination: Path) -> str:
        return str(self.platform.snapshot(destination))

    def restore(self, source: Path, **kwargs: Any) -> dict[str, Any]:
        return self.platform.restore_snapshot(source, **kwargs)

    def authoring_schema(self) -> dict[str, Any]:
        return self.authoring.schema()

    def authoring_catalog(self) -> dict[str, Any]:
        return self.authoring.list_packages()

    def authoring_create(self, body: dict[str, Any]) -> dict[str, Any]:
        return self.authoring.create_instance(
            str(body.get("package_id") or ""),
            str(body.get("instance_id") or ""),
        )

    def authoring_compile(self, body: dict[str, Any]) -> dict[str, Any]:
        return self.authoring.compile(body.get("template"), source=body.get("source"), source_path=body.get("source_path"), draft_revision=body.get("draft_revision", 0))

    def authoring_plan(self, body: dict[str, Any]) -> dict[str, Any]:
        return self.authoring.plan(body.get("template"), source=body.get("source"), source_path=body.get("source_path"))

    def authoring_smoke(self, body: dict[str, Any]) -> dict[str, Any]:
        return self.authoring.smoke(
            body.get("template"),
            source=body.get("source"),
            source_path=body.get("source_path"),
            draft_revision=body.get("draft_revision", 0),
            minutes=int(body.get("minutes", 1)),
        )

    def authoring_export(self, body: dict[str, Any]) -> dict[str, Any]:
        return self.authoring.export(body.get("template"), source=body.get("source"), source_path=body.get("source_path"), draft_revision=body.get("draft_revision", 0))

    def authoring_open(self, body: dict[str, Any] | None = None) -> dict[str, Any]:
        body = body or {}
        requested = body.get("path")
        if requested:
            try:
                return self.authoring.open_package(Path(str(requested)))
            except (TypeError, ValueError, OSError) as exc:
                return {"status": "rejected", "errors": [str(exc)], "diagnostics": self.authoring.diagnostics([str(exc)])}
        source = self.platform.source_directory()
        if not source:
            return {"status": "rejected", "errors": ["this instance has no readable source package"]}
        try:
            return self.authoring.open_package(Path(str(source)), trusted=True)
        except (TypeError, ValueError, OSError) as exc:
            return {"status": "rejected", "errors": [str(exc)], "diagnostics": self.authoring.diagnostics([str(exc)])}

    def _authoring_package_target(self, body: dict[str, Any] | None) -> dict[str, Any]:
        body = body or {}
        if body.get("path") or body.get("package_id"):
            return {"package_id": body.get("package_id"), "path": body.get("path")}
        return {"path": self.platform.source_directory(), "trusted": True}

    def authoring_validate(self, body: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.authoring.validate_package(**self._authoring_package_target(body))

    def authoring_describe(self, body: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.authoring.describe_package(**self._authoring_package_target(body))

    def authoring_build_world(self, body: dict[str, Any] | None = None) -> dict[str, Any]:
        body = dict(body or {})
        return self.authoring.build_world_package(
            body.get("template"),
            output=body.get("output"),
            overwrite=bool(body.get("overwrite", False)),
            instance_id=body.get("instance_id"),
            source_path=body.get("source_path"),
        )

    def authoring_build(self, body: dict[str, Any]) -> dict[str, Any]:
        return self.authoring.build_from_brief(str(body.get("brief") or ""), provider_name=body.get("provider"))

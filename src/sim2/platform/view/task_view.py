"""Project the world facts and evidence for a single role turn."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ...world.evolution.agent_roles import workflow_profile
from ...world.visibility import visible_evidence


@dataclass(frozen=True)
class TaskInputs:
    view: dict[str, Any]
    state_attributes: list[str]
    source_event_type: str
    event_ids: list[int]


class TaskViewMixin:
    def task_inputs(
        self, actor_id: str, role: str, *, source_event_id: int | None = None,
        source_event_ids: list[int] | None = None, interaction: dict[str, Any] | None = None,
        trade: bool = False,
    ) -> TaskInputs:
        with self.store.read_transaction():
            evolution = self.store.repositories.metadata.get("evolution", {}) or {}
            _, profile = workflow_profile(evolution, role)
            story_source = profile.get("source_policy") == "eligible_story_event"
            event_ids = list(source_event_ids or [])
            if story_source and source_event_id is None:
                if event_ids:
                    source_event_id = max(event_ids)
                else:
                    story = self.store.repositories.metadata.get("story", {}) or {}
                    source = self._story_source_event(self.events_repo.recent_events(limit=80, public_only=True),
                                                      None, story.get("story", story), actor_id)
                    source_event_id = source["event_id"] if source else None
            if interaction is not None:
                context = self.build_interaction_view(actor_id, interaction, trade=trade)
            else:
                planning = (profile.get("planning") or {}).get("scope") == "actor"
                context = self.build_decision_view(actor_id, role=role, source_event_id=source_event_id,
                                                   include_diagnostics=planning)
            if source_event_id is not None and source_event_id not in event_ids:
                event_ids.append(source_event_id)
            policy = profile.get("evidence", {})
            events = [event for row in self.events_repo.events_by_ids(event_ids)
                      if (event := visible_evidence(row, actor_id, chapter_notice=policy.get("chapter_notices", False)))]
            if event_ids:
                self._project_task_evidence(context, events, policy)
            source = next((event for event in events if event["event_id"] == source_event_id), {})
            visible_ids = [event["event_id"] for event in events]
            if story_source and source_event_id is not None:
                visible_ids = [source_event_id] if source else []
            return TaskInputs(context, self._attribute_schema().state_ids(), str(source.get("event_type", "")), visible_ids)

    def _project_task_evidence(self, context: dict, events: list[dict], policy: dict) -> None:
        shown = events[-policy.get("trigger_limit", 16):]
        if "recent_history" in context:
            presented = {event["event_id"] for event in shown}
            context["recent_history"] = [item for item in context["recent_history"]
                                         if int(item.get("event_id", 0) or 0) not in presented]
        evidence = []
        for event in shown:
            summary = {
                "event_type": event.get("event_type"), "world_minute": event.get("world_minute"),
                "actor": self._evidence_name(event.get("actor_id")) or "the world",
                "summary": event.get("summary") or event.get("result") or event.get("fact") or "validated event recorded",
            }
            if event.get("source_id"):
                summary["research_source"] = self._evidence_name(event["source_id"])
            if event.get("stage_id"):
                summary["research_stage"] = event["stage_id"]
            if (policy.get("relationship_receipts") and event.get("relationship_created")
                    and event.get("event_type") in {"world.change.relationship", "relationship.changed"}):
                relation = (event.get("effect") or {}).get("relationship") or {}
                source = relation.get("from") or event.get("actor_id")
                target = relation.get("to") or event.get("target_id")
                kind = relation.get("type") or event.get("relation")
                if source and target and kind:
                    summary["registered_relationship"] = {
                        "from": self._evidence_name(source), "to": self._evidence_name(target),
                        "type": kind, "strength": relation.get("relation_strength", event.get("relation_strength")),
                    }
            evidence.append(summary)
        context["triggering_evidence"] = evidence
        if events:
            context["last_platform_result"] = events[-1]

    def _evidence_name(self, value: Any) -> str:
        if not value:
            return ""
        identifier = str(value)
        try:
            return str(self.entities_repo.get_entity(identifier).get("name") or identifier)
        except KeyError:
            return identifier

    def agent_prompt(self) -> dict:
        return self.memory_repo.get_prompt("agent", {}) or {}

    def agent_context_limits(self) -> dict:
        limits = self.store.repositories.metadata.config_fields("rules", "context_limits").get("context_limits")
        return limits if isinstance(limits, dict) else {}

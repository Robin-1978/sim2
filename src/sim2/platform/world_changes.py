"""World change commit: apply an admitted change, publish its event and store the proposal.

``submit_world_change`` validates through ``WorldChangeValidationMixin`` and
commits the change in one transaction.
"""

from __future__ import annotations

from dataclasses import dataclass

import json
from math import isfinite
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from ..world.actions.conditions import ConditionEngine
from ..world.evolution.agent_roles import actor_workflow, execution_mode, role_has_workflow, role_tools
from .properties import set_world_property
from .rule_runtime import compile_rules
from .world_change_validation import WorldChangeSubmission
from .service import PlatformService
from .world_change_validation import WorldChangeValidationMixin


class _ChangeRejected(Exception):
    """A change found unusable while it is applied, before anything was written."""

    def __init__(self, result: dict[str, Any]) -> None:
        super().__init__(result["message"])
        self.result = result


if TYPE_CHECKING:
    from .events import EventService
    from .rule_runtime import RuleConsumers
    from .rule_runtime import RuntimeRules
    from .targets import TargetResolver


@dataclass(eq=False, repr=False)
class WorldChangesService(PlatformService, WorldChangeValidationMixin):
    """Validate and apply world changes."""

    consumers: RuleConsumers
    events: EventService
    rules: RuntimeRules
    targets: TargetResolver

    @staticmethod
    def _normalize_rule_proposal(proposal: dict[str, Any]) -> dict[str, Any]:
        """Lift a signal's event/wake into the rule's top-level fields.

        God models often describe a signal as ``effect: {type: signal,
        signal: ..., wake: [...]}``.  Runtime rule dispatch reads the
        top-level fields, so accepting the nested spelling unchanged creates a
        rule that silently never wakes anyone.  Normalize before validation.
        """

        if not isinstance(proposal, dict) or str(proposal.get("change_type") or "") != "rule":
            return proposal
        rule = proposal.get("rule")
        if not isinstance(rule, dict):
            return proposal
        effect = rule.get("effect")
        if not isinstance(effect, dict):
            return proposal
        normalized = dict(rule)
        signal = effect.get("signal") or effect.get("event_type")
        if signal and not str(normalized.get("event_type") or "").strip():
            normalized["event_type"] = str(signal)
        wake = effect.get("wake")
        if wake and not normalized.get("wake"):
            normalized["wake"] = [wake] if isinstance(wake, str) else list(wake)
        return {**proposal, "rule": normalized}

    def submit_world_change(
        self, actor_id: str, proposal: dict[str, Any], *, origin_role: str | None = None,
        task_type: str = "", model_call_id: int | None = None,
    ) -> dict[str, Any]:
        proposal = self._normalize_rule_proposal(proposal)
        submission = WorldChangeSubmission(str(uuid4()), actor_id, proposal, origin_role, model_call_id=model_call_id)
        with self.store.transaction():
            submission.role_id = self._world_change_role(actor_id, origin_role)
            rejection = self._validate_world_change(submission)
            if rejection is not None:
                return rejection
            if (origin_role is not None or submission.role_id is not None) and (
                not submission.role_id or "propose_world_change" not in role_tools(
                    self.store.repositories.metadata.get("evolution", {}) or {}, submission.role_id, task_type,
                )
            ):
                return self._reject(submission, "This actor and task do not hold the proposing role.", "world_change_origin")
            return self._commit_world_change(submission)

    def _world_change_role(self, actor_id: str, origin_role: str | None) -> str | None:
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        roles = evolution.get("evolution", evolution).get("agent_roles", {})
        if origin_role is None and actor_id in roles and execution_mode(evolution, actor_id) == "service":
            return actor_id
        if origin_role is not None:
            if origin_role not in roles:
                return None
            if execution_mode(evolution, origin_role) == "service":
                return origin_role if actor_id == origin_role else None
        try:
            actor = self.store.repositories.entities.get_agent(actor_id)
        except KeyError:
            return None
        if origin_role is None:
            role = actor_workflow(evolution, actor, "resident_turn")
            return role if role in roles else None
        workflow = "resident_review" if role_has_workflow(evolution, origin_role, "reflection") else "resident_turn"
        return origin_role if actor_workflow(evolution, actor, workflow) == origin_role else None

    def _commit_world_change(self, submission: WorldChangeSubmission) -> dict[str, Any]:
        proposal = submission.proposal
        intent_id = submission.intent_id
        world_minute = int(self.store.repositories.metadata.get("world_minute", 0))
        evaluation_window = max(1, min(int(proposal.get("evaluation_window_minutes", 1440) or 1440), 43200))
        evaluation_due_minute = world_minute + evaluation_window
        with self.store.transaction():
            self.store.repositories.evolution.create_intent(
                intent_id, submission.actor_id, "propose_world_change", {**proposal, **submission.provenance()}, world_minute,
            )
            try:
                effect = self._apply_change(submission)
            except _ChangeRejected as rejected:
                # Nothing was written yet: keep the intent and its rejection together.
                self.store.repositories.evolution.finish_intent(intent_id, "rejected", rejected.result)
                return rejected.result
            event_id, expected_effects = self._record_world_proposal(submission, effect, world_minute, evaluation_due_minute)
            result = {
                "status": "accepted", "intent_id": intent_id, "proposal_id": intent_id, "event_id": event_id,
                "evaluation_status": "pending_evaluation", "evaluation_due_minute": evaluation_due_minute,
                "applied": True, "applied_effects": bool(effect.get("state_changed", True)),
                "change_type": submission.change_type, "effect": effect, "expected_effects": expected_effects,
            }
            self.store.repositories.evolution.finish_intent(intent_id, "accepted", result)
        return result

    def _apply_change(self, submission: WorldChangeSubmission) -> dict[str, Any]:
        """Write the change and return its effect summary."""

        change_type = submission.change_type
        proposal = submission.proposal
        if change_type == "rule":
            return self._apply_rule(submission)
        if change_type == "route":
            return self._apply_route(proposal)
        if change_type == "relationship":
            return self._apply_relationship(submission)
        if change_type == "faction":
            return self._apply_faction(proposal)
        if self._changes_property(submission):
            return set_world_property(self.store, str(proposal["property"]), proposal.get("value"))
        return {"event_recorded": True, "state_changed": False}

    def _apply_rule(self, submission: WorldChangeSubmission) -> dict[str, Any]:
        proposal = submission.proposal
        rules = dict(self.store.repositories.metadata.get("rules", {}) or {})
        world_rules = list(rules.get("world_rules", []))
        rule = dict(proposal["rule"])
        rule.pop("registered_origin", None)
        if submission.role_id:
            rule["registered_origin"] = [submission.role_id, submission.actor_id]
        world_rules.append(rule)
        rules["world_rules"] = world_rules
        self.store.repositories.metadata.set("rules", rules)
        conditions = ConditionEngine(rules)
        compiler = compile_rules(self.store, conditions)

        def refresh_rules() -> None:
            self.rules.conditions = conditions
            self.rules.rule_compiler = compiler

        self.store.after_commit(refresh_rules)
        return {"rule_added": dict(proposal["rule"]), "rule_count": len(world_rules)}

    def _apply_route(self, proposal: dict[str, Any]) -> dict[str, Any]:
        route = dict(proposal["route"])
        source = str(route["from"])
        target = str(route["to"])
        distance = float(route["distance"])
        source_data = self.store.repositories.entities.get_entity(source)
        target_data = self.store.repositories.entities.get_entity(target)
        source_routes = list(source_data.get("routes") or [])
        target_routes = list(target_data.get("routes") or [])
        if target not in source_routes:
            source_routes.append(target)
        if source not in target_routes:
            target_routes.append(source)
        source_distances = dict(source_data.get("route_distances") or {})
        target_distances = dict(target_data.get("route_distances") or {})
        source_distances[target] = distance
        target_distances[source] = distance
        source_data["routes"] = source_routes
        source_data["route_distances"] = source_distances
        target_data["routes"] = target_routes
        target_data["route_distances"] = target_distances
        self.store.repositories.entities.put_entity(source, "location", source_data.get("name", source), {key: value for key, value in source_data.items() if key not in {"id", "entity_type", "name"}})
        self.store.repositories.entities.put_entity(target, "location", target_data.get("name", target), {key: value for key, value in target_data.items() if key not in {"id", "entity_type", "name"}})
        return {"route_added": {"from": source, "to": target, "distance": distance}}

    def edit_route_from_action(self, effect: dict[str, Any], actor_id: str, minute: int) -> str | None:
        source = self.targets.named_entity(effect["from"])
        target = self.targets.named_entity(effect["to"])
        if (not source or not target or source["id"] == target["id"]
                or any(entity["entity_type"] != "location" for entity in (source, target))):
            return "route endpoints must be two existing locations"
        already_linked = target["id"] in source.get("routes", ()) or source["id"] in target.get("routes", ())
        if effect.get("mode", "link") == "link":
            if already_linked:
                return "route already exists"
            self._apply_route({"route": {"from": source["id"], "to": target["id"], "distance": effect["distance"]}})
            event = "route.opened"
        else:
            if not already_linked:
                return "route is already closed"
            for location, neighbor in ((source, target), (target, source)):
                location["routes"] = [item for item in location.get("routes", ()) if item != neighbor["id"]]
                location["route_distances"] = {
                    key: value for key, value in (location.get("route_distances") or {}).items() if key != neighbor["id"]
                }
                data = {key: value for key, value in location.items() if key not in {"id", "entity_type", "name"}}
                self.store.repositories.entities.put_entity(location["id"], "location", location["name"], data)
            event = "route.closed"
        self.events.publish(
            event, actor_id, minute, {"from": source["id"], "to": target["id"]}, wake="configured",
        )
        return None

    def _apply_relationship(self, submission: WorldChangeSubmission) -> dict[str, Any]:
        relation = dict(submission.proposal["relationship"])
        source = relation.pop("from", relation.pop("from_id", ""))
        target = relation.pop("to", relation.pop("to_id", ""))
        # God and Story use visible names at the model boundary. Keep
        # the persisted relationship graph canonical so later views
        # and effects can resolve both directions reliably.
        participants = relation.pop("participants", None)
        if (not source or not target) and isinstance(participants, list) and len(participants) >= 2:
            source, target = participants[0], participants[1]
        source = self.targets.canonical_id(str(source)) if source else None
        target = self.targets.canonical_id(str(target)) if target else None
        relation_type = str(relation.pop("type", "related"))
        if not source or not target:
            raise _ChangeRejected({"status": "rejected", "message": "relationship from and to are required.", "failed_check": "relationship", "retryable": True})
        existing = self.store.connection.execute(
            "SELECT data_json FROM relationship WHERE from_id=? AND to_id=? AND relation_type=?",
            (source, target, relation_type),
        ).fetchone()
        submission.relationship_created = existing is None
        current = json.loads(existing["data_json"]) if existing else {}
        if "delta" in relation:
            delta = relation.pop("delta")
            before = current.get("relation_strength", current.get("strength", current.get("value", 0)))
            if (type(before) not in (int, float) or type(delta) not in (int, float)
                    or not isfinite(before) or not isfinite(delta) or "relation_strength" in relation or "strength" in relation):
                raise _ChangeRejected({"status": "rejected", "failed_check": "relationship.delta", "retryable": True,
                                       "message": "Use a finite relationship delta with a numeric baseline, or set an absolute strength."})
            relation["relation_strength"] = max(-1.0, min(1.0, before + delta))
            current.pop("delta", None)
        self.store.repositories.entities.put_relationship(str(source), str(target), relation_type, {**current, **relation})
        return {"relationship": {"from": str(source), "to": str(target), "type": relation_type, **relation}}

    def _apply_faction(self, proposal: dict[str, Any]) -> dict[str, Any]:
        faction = dict(proposal["faction"])
        faction_id = str(faction.pop("id", faction.pop("faction_id", "")))
        if not faction_id:
            raise _ChangeRejected({"status": "rejected", "message": "faction id is required.", "failed_check": "faction.id", "retryable": True})
        try:
            current = self.store.repositories.entities.get_entity(faction_id)
        except KeyError:
            raise _ChangeRejected({"status": "rejected", "message": "faction does not exist.", "failed_check": "faction.id", "retryable": True}) from None
        current.update(faction)
        self.store.repositories.entities.put_entity(faction_id, "faction", current.get("name", faction_id), {key: value for key, value in current.items() if key not in {"id", "entity_type", "name"}})
        return {"faction_id": faction_id, "changed_fields": sorted(faction), "after": {key: current.get(key) for key in faction}}

    def _record_world_proposal(self, submission: WorldChangeSubmission, effect: dict[str, Any], world_minute: int, evaluation_due_minute: int) -> tuple[int, list[Any]]:
        """Publish ``world.change.*``, store the pending proposal and, for God, remember it."""

        proposal = submission.proposal
        change_type = submission.change_type
        intent_id = submission.intent_id
        actor_id = submission.actor_id
        event_data = {
            **submission.provenance(),
            "intent_id": intent_id,
            "change_type": change_type,
            "summary": str(proposal.get("summary", "")),
            "scope": str(proposal.get("scope", "world")),
            "conditions": list(proposal.get("conditions") or []),
            "effects": list(proposal.get("effects") or []),
            "expected_effects": list(proposal.get("expected_effects") or proposal.get("effects") or []),
            "effect": effect,
            "proposal_id": intent_id,
            "evaluation_due_minute": evaluation_due_minute,
        }
        expected = self._world_proposal_expectation(change_type, proposal, effect)
        if change_type == "relationship":
            event_data["relationship_created"] = submission.relationship_created
        event_data["expected_state"] = expected
        event_id = self.events.publish(f"world.change.{change_type}", actor_id, world_minute, event_data, wake="configured")
        self.store.repositories.evolution.put_world_proposal(intent_id, intent_id, actor_id, change_type, "pending_evaluation", world_minute, evaluation_due_minute, {"effects": event_data["expected_effects"], "summary": event_data["summary"], "state": expected}, {"event_id": event_id, "effect": effect, **submission.provenance()})
        if role_has_workflow(
            self.store.repositories.metadata.get("evolution", {}) or {},
            actor_id,
            "structure",
        ):
            self.store.repositories.memory.remember_role(actor_id, "world_proposal", {
                "summary": str(proposal.get("summary", "")),
                "change_type": change_type,
                "expected_effects": list(event_data["expected_effects"]),
                "status": "pending_evaluation",
                "evaluation_due_minute": evaluation_due_minute,
            }, memory_key=f"{actor_id}:proposal:{intent_id}", source_event_id=event_id)
        return event_id, event_data["expected_effects"]

    def _world_proposal_expectation(self, change_type: str, proposal: dict[str, Any], effect: dict[str, Any]) -> dict[str, Any]:
        """Compile the small machine-checkable expectation for God review.

        Free-form prose remains an explanation for the model.  Evaluation
        uses typed fields or a configured follow-up event, so unrelated events
        cannot make a proposal look successful merely because something
        happened during its observation window.
        """

        expected: dict[str, Any] = {"change_type": str(change_type), "mode": "signal_only"}
        if change_type in {"world_property", "event"} and proposal.get("property"):
            expected.update({"mode": "property_value", "property": str(proposal["property"]), "target_value": proposal.get("value")})
        elif change_type == "rule":
            rule = proposal.get("rule") if isinstance(proposal.get("rule"), dict) else {}
            expected.update({
                "mode": "followup_event",
                "rule_id": str(rule.get("id") or rule.get("name") or ""),
                "followup_behaviors": list(rule.get("behavior_names") or rule.get("behavior_ids") or rule.get("action_names") or []),
            })
        elif change_type == "route":
            expected.update({"mode": "route_topology", "route": dict(effect.get("route_added") or proposal.get("route") or {})})
        elif change_type == "relationship":
            expected.update({"mode": "relationship_state", "relationship": dict(effect.get("relationship") or proposal.get("relationship") or {})})
        elif change_type == "faction":
            expected.update({"mode": "faction_state", "faction_id": effect.get("faction_id"), "fields": dict(effect.get("after") or {})})
        return expected

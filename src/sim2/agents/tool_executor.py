from __future__ import annotations

import copy
import json
import re
from typing import Any, TYPE_CHECKING
from uuid import uuid4

from ..intents.models import BehaviorIntent
from ..agent_view.action_text import choice_key
from ..agent_view.tool_registry import ROLE_TOOLS, TOOL_DEFINITIONS, validate_tool_arguments
from ..world.index import inspect_definition, query_world_index
from .reflection_policy import MEANINGFUL_REFLECTION_EVENTS

if TYPE_CHECKING:  # pragma: no cover
    from ..platform.runtime import Platform


def _message_sentences(text: str) -> list[str]:
    """Split short messages without treating a decimal point as a sentence."""

    return [
        part
        for part in re.split(r"(?<=[。！？])|(?<=[.!?])(?=\s|$)", str(text or ""))
        if part.strip()
    ]


class AgentToolExecutor:
    """Execute role-allowed tools and route every mutation to Platform."""

    def __init__(
        self,
        platform: "Platform",
        *,
        role: str,
        actor_id: str,
        source_event_ids: list[int] | None = None,
        observed_world_revision: int | None = None,
        observed_agent_revision: int | None = None,
        evolution_contract: dict[str, Any] | None = None,
        visible_choices: list[dict] | None = None,
    ):
        self.platform = platform
        self.role = role
        self.actor_id = actor_id
        self.source_event_ids = [int(value) for value in (source_event_ids or []) if int(value) > 0]
        self.observed_world_revision = observed_world_revision
        self.observed_agent_revision = observed_agent_revision
        self.evolution_contract = dict(evolution_contract or {})
        self.choices_by_ref = None if visible_choices is None else self._choices_by_ref(visible_choices)
        self.choice_refs = {choice_key(choice): ref for ref, choice in (self.choices_by_ref or {}).items()}
        self.behavior_submission: dict[str, Any] | None = None
        self.allowed = set(ROLE_TOOLS.get(role, []))
        task_tools = self.evolution_contract.get("allowed_tools", self.evolution_contract.get("tools"))
        if isinstance(task_tools, list):
            self.allowed.intersection_update(task_tools)

    @staticmethod
    def _choices_by_ref(rows: list[dict[str, Any]]) -> dict[str, str]:
        return {item["ref"]: item["choice"] for item in rows if item.get("choice") and item.get("ref")}

    def execute(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        self.behavior_submission = None
        if name not in self.allowed:
            return {"status": "rejected", "tool": name, "message": "This tool is not allowed for this role."}
        if name not in TOOL_DEFINITIONS:
            return {"status": "rejected", "tool": name, "message": "Unknown tool."}
        args = dict(arguments or {})
        validation_errors = validate_tool_arguments(name, args)
        if validation_errors:
            return {
                "status": "rejected",
                "tool": name,
                "failed_check": "tool_arguments",
                "retryable": True,
                "message": "; ".join(validation_errors),
            }
        try:
            result = getattr(self, f"_{name}")(**args)
        except (KeyError, TypeError, ValueError) as exc:
            return {"status": "rejected", "tool": name, "message": str(exc)}
        if not isinstance(result, dict):
            return {"status": "ok", "tool": name, "result": result}
        result.setdefault("tool", name)
        public = self._publicize(result)
        if name == "propose_entity" and result.get("registered_intents"):
            entries = self.platform.store.repositories.entities.behavior_catalog().entries
            public["registered_intents"] = [entries[key]["agent_label"] for key in result["registered_intents"]]
        # The model must not see implementation identifiers, but the
        # scheduler still needs a stable signal that a zero-minute interaction
        # committed successfully so it can apply the configured cooldown.
        if public.get("status") == "accepted" and name == "send_message":
            public["interaction_committed"] = True
        if public.get("status") == "accepted" and name in {
            "create_trade_offer", "accept_trade_offer", "counter_trade_offer", "reject_trade_offer",
        }:
            public["trade_committed"] = True
        return public

    @classmethod
    def _publicize(cls, value: Any) -> Any:
        if isinstance(value, dict):
            internal_fields = {
                "active_bt_instance", "active_behavior_id", "active_action_instance",
                "active_action_parameters", "active_action_reservation", "active_parameters",
                "active_parallel_actions", "execution_id", "action_instance_id",
            }
            return {
                key: cls._publicize(item)
                for key, item in value.items()
                if key not in {"id", "ref", "behavior_ref", "intent_id", "event_id"} and key not in internal_fields
                and key != "tags"
                and not key.endswith("_id")
            }
        if isinstance(value, list):
            return [cls._publicize(item) for item in value]
        return value

    def _agent(self) -> dict[str, Any]:
        return self.platform.store.repositories.entities.get_agent(self.actor_id)

    def _observe_nearby(self, question: str = "") -> dict[str, Any]:
        return self.platform.perception.observe_nearby(self.actor_id, question)

    def _resolve_entity(self, value: str) -> tuple[str | None, dict[str, Any] | None]:
        resolved = self.platform.targets.canonical_id(value)
        if resolved:
            return resolved, None
        return None, {"status": "rejected", "failed_check": "entity_name", "retryable": True, "message": "Choose an exact visible or known entity name."}

    def _inspect_entity(self, entity: str, question: str = "") -> dict[str, Any]:
        entity_id, error = self._resolve_entity(entity)
        return error or self.platform.perception.inspect_entity(self.actor_id, str(entity_id), question, global_scope=self.role in {"god", "world_builder"})

    def _listen(self, question: str = "", limit: int = 5) -> dict[str, Any]:
        return self.platform.perception.listen(self.actor_id, question, limit)

    def _send_message(self, recipient: str, topic: str, message: str) -> dict[str, Any]:
        # Keep instant testimony compact enough that the model does not turn a
        # short reply into a second narrative scene. The prompt still carries
        # the evidence-grounding rule; this boundary only enforces the length
        # contract advertised to every instant interaction.
        text = str(message or "")
        sentences = _message_sentences(text)
        if len(sentences) > 2 or len(text) > 240:
            return {
                "status": "rejected",
                "failed_check": "message_too_long",
                "retryable": True,
                "message": "Send at most two sentences and 240 characters. Keep only facts visible in this turn and say when a detail is unknown.",
            }
        return self.platform.submit_dialogue(self.actor_id, recipient, topic, message)

    def _wait(self, reason: str = "") -> dict[str, Any]:
        """End the bounded session without creating a world-side effect."""

        return {
            "status": "wait",
            "reason": str(reason or "No response or world change is needed now."),
        }

    def _create_trade_offer(self, recipient: str, give: dict[str, Any], want: dict[str, Any]) -> dict[str, Any]:
        result = self.platform.create_trade_offer(self.actor_id, recipient, give, want)
        return self._trade_result_with_choice(result)

    def _resolve_offer(self, offer: str) -> tuple[str | None, dict[str, Any] | None]:
        resolved, error = self.platform.view.resolve_trade_offer_choice(self.actor_id, offer)
        return (str(resolved["offer_id"]), None) if resolved else (None, error)

    def _accept_trade_offer(self, offer: str) -> dict[str, Any]:
        offer_id, error = self._resolve_offer(offer)
        return error or self.platform.accept_trade_offer(self.actor_id, str(offer_id))

    def _counter_trade_offer(self, offer: str, give: dict[str, Any], want: dict[str, Any]) -> dict[str, Any]:
        offer_id, error = self._resolve_offer(offer)
        if error:
            return error
        return self._trade_result_with_choice(self.platform.counter_trade_offer(self.actor_id, str(offer_id), give, want))

    def _reject_trade_offer(self, offer: str) -> dict[str, Any]:
        offer_id, error = self._resolve_offer(offer)
        return error or self.platform.reject_trade_offer(self.actor_id, str(offer_id))

    def _trade_result_with_choice(self, result: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(result, dict) or not result.get("offer_id"):
            return result
        offer_view = next((item for item in self.platform.view._trade_offer_view(self.actor_id) if item.get("offer_id") == result.get("offer_id")), None)
        public = dict(result)
        if offer_view:
            public["offer"] = offer_view.get("choice")
        public.pop("offer_id", None)
        return public

    def _read_public_record(self, record: str, question: str = "") -> dict[str, Any]:
        entity_id, error = self._resolve_entity(record)
        return error or self.platform.perception.read_public_record(self.actor_id, str(entity_id), question, global_scope=self.role == "god")

    def _query_known_fact(self, query: str = "", limit: int = 8) -> dict[str, Any]:
        return self.platform.perception.query_known_fact(self.actor_id, query, limit)

    def _query_history(
        self,
        event_type: str = "",
        actor: str = "",
        contains: str = "",
        since_minute: int | None = None,
        until_minute: int | None = None,
        limit: int = 8,
    ) -> dict[str, Any]:
        return self.platform.perception.query_history(
            self.actor_id,
            event_type=event_type,
            actor=actor,
            contains=contains,
            since_minute=since_minute,
            until_minute=until_minute,
            limit=limit,
            global_scope=self.role in {"god", "story"},
        )

    def _query_knowledge_gaps(self, status: str = "active", contains: str = "", limit: int = 8) -> dict[str, Any]:
        return self.platform.perception.query_knowledge_gaps(
            self.actor_id,
            status=status,
            contains=contains,
            limit=limit,
            global_scope=self.role in {"god", "story"},
        )

    def _query_world_index(self, cell: str = "", query: str = "", limit: int = 12, offset: int = 0) -> dict[str, Any]:
        if self.role != "god":
            return {
                "status": "rejected",
                "failed_check": "world_index_scope",
                "retryable": False,
                "message": "Only a world-level God session may query the structural index.",
            }
        return query_world_index(self.platform.store, cell=cell, query=query, limit=limit, offset=offset)

    def _inspect_definition(self, name: str, kind: str = "any", variant: str = "", variant_offset: int = 0) -> dict[str, Any]:
        if self.role != "god":
            return {
                "status": "rejected",
                "failed_check": "definition_scope",
                "retryable": False,
                "message": "Only a world-level God session may inspect registered definitions.",
            }
        return inspect_definition(self.platform.store, name=name, kind=kind, variant=variant, variant_offset=variant_offset)

    def _recall_memory(self, question: str = "", limit: int = 8, scope: str = "all") -> dict[str, Any]:
        return self.platform.memory.recall(self.actor_id, question, limit, scope=scope)

    def _query_behavior_catalog(self, query: str = "", limit: int = 8, offset: int = 0) -> dict[str, Any]:
        """Search public behavior choices, with offered choices first."""

        limit = max(1, min(int(limit or 8), 12))
        entities = self.platform.store.repositories.entities
        try:
            agent = entities.get_agent(self.actor_id)
        except KeyError:
            agent = {}
        offered = set(str(item) for item in (agent.get("initial_bt_ids") or []))
        offered.update(str(item) for item in (agent.get("unlocked_bt_ids") or []))
        rules = self.platform.store.repositories.metadata.get("rules", {}) or {}
        offered.update(str(item) for item in (rules.get("fallback_behavior_ids") or []))
        prompt_limit = (rules.get("decision_policy") or {}).get("prompt_behavior_limit")
        compact = type(prompt_limit) is int and prompt_limit > 0
        if compact:
            limit = min(limit, prompt_limit)
        action_defs = {} if compact else {str(item.get("id")): item for item in entities.get_definitions("action_def")}
        terms = [term for term in str(query or "").casefold().split() if term]
        matches = []
        catalog = entities.behavior_catalog()
        offered = set(catalog.granted_ids(offered))
        choices = self.choices_by_ref or {}
        if self.choices_by_ref is None and agent:
            view = self.platform.view.build_decision_view(self.actor_id)
            choices = self._choices_by_ref([
                *view["executable_behaviors"],
                *(item for item in view["blocked_behaviors"] if item.get("attemptable")),
            ])
        for definition in (catalog.entries.values() if compact else catalog.values()):
            if compact and definition.get("bt") and definition.get("id") not in offered:
                continue
            if definition.get("controller_only"):
                continue
            ref = f"behavior:{definition.get('id')}"
            label = choices.get(ref) or str(definition.get("agent_label") or definition.get("name") or definition.get("id") or "")
            authored = " ".join(str(definition.get(key) or "") for key in ("agent_label", "name", "summary", "description"))
            haystack = f"{label} {authored}".casefold()
            if terms and not all(term in haystack for term in terms):
                continue
            steps = []
            for node in ([] if compact else definition.get("nodes") or []):
                if not isinstance(node, dict):
                    continue
                kind = str(node.get("type") or "")
                if kind == "action":
                    action_id = str(node.get("action_id") or "")
                    steps.append(str((action_defs.get(action_id) or {}).get("agent_label") or action_id.replace("_", " ")))
                elif kind in {"behavior", "sequence", "selector", "parallel", "condition", "wait"}:
                    steps.append(kind)
            matches.append({
                "choice": label,
                "summary": str(definition.get("summary") or definition.get("description") or "")[:160],
                **({} if compact else {
                    "entry_conditions": [str(item) for item in (definition.get("entry_conditions") or [])][:6],
                    "steps": steps[:6],
                }),
                "offered": str(definition.get("id")) in offered,
                "selectable": ref in choices,
            })
        matches.sort(key=lambda item: (not item["offered"], item["choice"].casefold()))
        end = offset + limit
        return {
            "status": "ok",
            "query": str(query or ""),
            "matched": len(matches),
            "behaviors": matches[offset:end],
            "next_offset": end if end < len(matches) else None,
        }

    def _preview_behavior(self, choice: str, target: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.role == "god":
            if target is not None:
                return {"status": "rejected", "failed_check": "tool_arguments", "retryable": True,
                        "message": "Provide only the exact world behavior name or selector."}
            result = inspect_definition(self.platform.store, name=choice, kind="behavior", exact_only=True)
            return {**result, "scope": "world_definition"}
        behavior, error = self.platform.view.resolve_behavior_choice(self.actor_id, self.choice_refs.get(choice_key(choice), choice))
        if error:
            return error
        # Do not echo the internal reference in a model-facing tool result.
        public = {key: value for key, value in (behavior or {}).items() if key != "ref"}
        return {"status": "ok", "behavior": public, "target": target or {}}

    def _request_behavior(
        self,
        choice: str,
        target: dict[str, Any] | None = None,
        parameters: dict[str, Any] | None = None,
        reason: str = "",
        confidence: float = 0.0,
    ) -> dict[str, Any]:
        behavior, error = self.platform.view.resolve_behavior_choice(self.actor_id, self.choice_refs.get(choice_key(choice), choice))
        if error:
            return error
        intent = BehaviorIntent(
            actor_id=self.actor_id,
            behavior_ref=str((behavior or {}).get("ref")),
            target=dict(target or {}),
            parameters=dict(parameters or {}),
            reason=reason,
            confidence=float(confidence),
            intent_id=str(uuid4()),
            observed_world_revision=self.observed_world_revision,
            observed_agent_revision=self.observed_agent_revision,
        )
        result = self.platform.submit_behavior(intent)
        if isinstance(result, dict) and result.get("behavior_ref"):
            # Keep canonical refs in Platform/audit storage, but return the
            # visible choice to the model so it never has to learn an ID.
            result = dict(result)
            if result.get("status") == "accepted":
                self.behavior_submission = {key: result[key] for key in ("behavior_ref", "intent_id", "execution_id") if key in result}
            result["choice"] = (behavior or {}).get("choice") or (behavior or {}).get("name")
            result.pop("behavior_ref", None)
        return result

    def _record_experience(self, summary: str, event: str = "", confidence: float = 1.0, claim_status: str = "inferred") -> dict[str, Any]:
        if self.role == "agent_reflection":
            has_outcome = bool(self.platform.store.repositories.events.recent_outcomes_for_actor(self.actor_id, limit=1))
            has_memory = bool(self.platform.store.repositories.memory.list_memories(self.actor_id, limit=1))
            has_event = any(
                str(item.get("event_type", "")) in MEANINGFUL_REFLECTION_EVENTS
                for item in self.platform.store.repositories.events.recent_events_for_actor(self.actor_id, limit=20)
            )
            if not (has_outcome or has_memory or has_event):
                return {
                    "status": "rejected",
                    "failed_check": "reflection_no_observed_result",
                    "retryable": True,
                    "message": "No completed outcome, meaningful event, or prior memory is available for a durable experience.",
                }
        return self.platform.submit_experience(self.actor_id, event, summary, float(confidence), str(claim_status or "inferred"))

    def _update_capability(self, capability: str, delta: float, evidence: str) -> dict[str, Any]:
        return self.platform.submit_capability_update(self.actor_id, capability, float(delta), evidence)

    def _record_world_progress(self, progress_key: str, evidence: str) -> dict[str, Any]:
        return self.platform.submit_world_progress(
            self.actor_id,
            progress_key,
            None,
            evidence,
            source_event_ids=self.source_event_ids,
        )

    def _propose_institution(
        self,
        name: str,
        purpose: str,
        scope: str = "world",
        evidence: str = "",
        evidence_sources: list[dict[str, Any]] | None = None,
        minimum_evidence: int | None = None,
        ledger: dict[str, Any] | None = None,
        policy: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        # Event-triggered institution tasks already carry the exact persisted
        # evidence contract.  Authors and models should describe the public
        # institution, not copy internal selectors into every proposal.
        contract = self.evolution_contract
        if not evidence_sources and isinstance(contract.get("evidence_sources"), list):
            evidence_sources = list(contract.get("evidence_sources") or [])
        if minimum_evidence is None and contract.get("minimum_evidence") is not None:
            minimum_evidence = max(1, int(contract.get("minimum_evidence") or 1))
        return self.platform.submit_institution_proposal(
            self.actor_id,
            {"name": name, "purpose": purpose, "scope": scope, "evidence": evidence, "evidence_sources": list(evidence_sources or []), "minimum_evidence": int(minimum_evidence or 1), "ledger": dict(ledger or {}), "policy": dict(policy or {})},
        )

    def _approve_institution(self, institution: str, reason: str = "") -> dict[str, Any]:
        return self.platform.activate_institution(self.actor_id, institution, reason)

    def _revise_institution(
        self,
        institution: str,
        reason: str,
        policy: dict[str, Any] | None = None,
        ledger: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return self.platform.revise_institution(self.actor_id, institution, policy=policy, ledger=ledger, reason=reason)

    def _update_belief(self, confidence: float, belief: str = "", statement: str = "", reason: str = "", previous_statement: str = "") -> dict[str, Any]:
        return self.platform.submit_belief_update(self.actor_id, "", statement or belief, float(confidence), reason, previous_statement=previous_statement)

    def _update_goal(self, statement: str, goal: str = "", status: str = "active", priority: float = 1.0) -> dict[str, Any]:
        return self.platform.submit_goal_update(self.actor_id, "ultimate_goal", statement or goal, status, float(priority))

    def _propose_behavior(
        self,
        goal: str,
        actions: list[str],
        name: str = "",
        summary: str = "",
        entry_conditions: list[str] | None = None,
        success_results: list[str] | None = None,
        failure_results: list[str] | None = None,
    ) -> dict[str, Any]:
        action_defs = self.platform.store.repositories.entities.get_definitions("action_def")
        resolved_actions: list[str] = []
        unknown_actions: list[str] = []
        for action in actions:
            key = "".join(char for char in str(action).casefold() if char.isalnum())
            matches = [item["id"] for item in action_defs if key in {"".join(char for char in str(item.get("id", "")).casefold() if char.isalnum()), "".join(char for char in str(item.get("description", "")).casefold() if char.isalnum())}]
            if len(matches) == 1:
                resolved_actions.append(matches[0])
            else:
                unknown_actions.append(str(action))
        if unknown_actions:
            return {
                "status": "rejected",
                "failed_check": "action_name",
                "retryable": True,
                "message": "Use exact names from the registered action list.",
                "unknown_actions": unknown_actions,
                "available_actions": [str(item.get("id", "action")).replace("_", " ").title() for item in action_defs],
            }
        proposal = {
            "behavior_id": "",
            "agent_label": name,
            "summary": summary or goal,
            "goal": goal,
            "action_ids": resolved_actions,
            "entry_conditions": list(entry_conditions or []),
            "success_results": list(success_results or []),
            "failure_results": list(failure_results or []),
        }
        return self.platform.submit_behavior_proposal(self.actor_id, proposal)

    def _propose_definition(
        self,
        definition_type: str,
        name: str,
        definition: dict[str, Any],
        assign_to: list[str] | None = None,
        followup_behavior: dict[str, Any] | None = None,
        followup_recipe: dict[str, Any] | None = None,
        evidence: str = "",
    ) -> dict[str, Any]:
        return self.platform.submit_definition_proposal(
            self.actor_id,
            {
                "definition_type": definition_type,
                "name": name,
                "definition": dict(definition or {}),
                "assign_to": list(assign_to or []),
                "followup_behavior": dict(followup_behavior or {}) if followup_behavior else None,
                "followup_recipe": dict(followup_recipe or {}) if followup_recipe else None,
                "evidence": evidence,
            },
            contract=self.evolution_contract,
        )

    def _propose_entity(
        self,
        entity_type: str,
        name: str,
        location: str = "",
        state: dict[str, Any] | None = None,
        description: str = "",
        interactions: list[str] | None = None,
    ) -> dict[str, Any]:
        location_id = self.platform.targets.canonical_id(location) if location else ""
        if location and not location_id:
            return {"status": "rejected", "failed_check": "location_name", "retryable": True, "message": "Choose an exact visible location name."}
        proposal = {
            "entity_id": "",
            "entity_type": entity_type,
            "name": name,
            "location_id": location_id,
            "state": dict(state or {}),
            "description": description,
            "interactions": interactions or [],
        }
        return self.platform.submit_entity_proposal(self.actor_id, proposal)

    def _propose_world_change(
        self,
        change_type: str,
        summary: str,
        scope: str = "world",
        conditions: list[str] | None = None,
        effects: list[str] | None = None,
        expected_effects: list[str] | None = None,
        evaluation_window_minutes: int = 1440,
        property: str = "",
        value: Any = None,
        rule: dict[str, Any] | None = None,
        relationship: dict[str, Any] | None = None,
        faction: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        proposal = {
            "change_type": change_type,
            "summary": summary,
            "scope": scope,
            "conditions": list(conditions or []),
            "effects": list(effects or []),
            "expected_effects": list(expected_effects or effects or []),
            "evaluation_window_minutes": int(evaluation_window_minutes),
            "property": property,
            "value": value,
            "rule": dict(rule or {}),
            "relationship": dict(relationship or {}),
            "faction": dict(faction or {}),
        }
        return self.platform.submit_world_change(self.actor_id, proposal, origin_role=self.role)

    def _propose_story_beat(self, beat: str = "", audience: list[str] | None = None, summary: str = "", fact: str = "", goal_hint: str = "", research_source: str = "", unlock_choices: list[str] | None = None, reason: str = "") -> dict[str, Any]:
        return self.platform.submit_story_beat(
            self.actor_id,
            {"beat": beat, "audience": list(audience or []), "summary": summary, "fact": fact, "goal_hint": goal_hint, "research_source": research_source, "unlock_choices": list(unlock_choices or []), "reason": reason},
            source_event_ids=self.source_event_ids,
        )

    def _validate_world_template(self, template: dict[str, Any]) -> dict[str, Any]:
        return self.platform.validate_world_template(template)

    def _submit_world_template(self, template: dict[str, Any]) -> dict[str, Any]:
        return self.platform.submit_world_template(self.actor_id, template)

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, TYPE_CHECKING

from .context.action_text import choice_key
from .context.tool_registry import TOOL_DEFINITIONS, validate_tool_arguments
from ..world.evolution.agent_roles import ROLE_RESULT_TOOL, role_task, role_tools, workflow_key
from ..world.evolution.project import PROJECT_TOOL
from ..world.intents.models import BehaviorIntent
from .intent_normalization import normalize_provider_intent
from .memory.reflection import MEANINGFUL_REFLECTION_EVENTS, recent_reflection_events
from .runtime_policy import interaction_tools, is_triggered_task

if TYPE_CHECKING:
    from ..platform.runtime import Platform
    from .tool_executor import AgentToolExecutor

# Clear statements that no durable lesson is new; see ``reflection_reason_is_decline``.
REFLECTION_DECLINE_MARKERS = (
    "no new lesson",
    "no new durable",
    "no durable lesson",
    "nothing new",
    "no useful lesson",
    "already recorded",
    "already known",
    "no change to record",
    "没有新的经验",
    "没有新的教训",
    "无需记录",
    "没有值得保留",
)
# Providers sometimes emit the visible action as ``intent``.  The alias is
# accepted only at this protocol boundary; Platform still validates the
# resulting Intent and all side effects.
PROVIDER_COMMAND_ALIASES = {
    "request_behavior": "select_behavior",
    "select_behavior": "select_behavior",
    "send_message": "send_message",
    "create_trade_offer": "create_trade_offer",
    "accept_trade_offer": "accept_trade_offer",
    "counter_trade_offer": "counter_trade_offer",
    "reject_trade_offer": "reject_trade_offer",
    "record_experience": "record_experience",
    "update_capability": "update_capability",
    "record_world_progress": "record_world_progress",
    "update_belief": "update_belief",
    "update_goal": "update_goal",
    "propose_behavior": "propose_behavior",
    "propose_entity": "propose_entity",
    "propose_definition": "propose_definition",
    "propose_world_change": "propose_world_change",
    "propose_story_beat": "propose_story_beat",
    "propose_institution": "propose_institution",
    "approve_institution": "approve_institution",
    "revise_institution": "revise_institution",
    PROJECT_TOOL: PROJECT_TOOL,
    "wait": "wait",
}
# Fields that make an otherwise typeless answer a real proposal, so a bare
# ``reason`` next to them is not an implicit wait.
_INSTANT_REPLY_FIELDS = ("message", "recipient", "offer", "give", "want")
_DECISION_FIELDS = ("choice", "behavior", "behavior_ref", *_INSTANT_REPLY_FIELDS)
_REFLECTION_FIELDS = ("summary", "statement", "belief", "goal", "capability", "definition")


def _message_sentences(text: str) -> list[str]:
    return [part for part in re.split(r"(?<=[。！？])|(?<=[.!?])(?=\s|$)", text) if part.strip()]


def _fold(value: Any) -> str:
    return "".join(char for char in str(value).casefold() if char.isalnum())


@dataclass(frozen=True)
class IntentCall:
    """One normalized final intent, ready for a Platform submission."""

    role: str
    actor_id: str
    data: dict[str, Any]
    context: dict[str, Any] | None
    task_type: str
    source_event_ids: list[int] | None
    model_call_id: int | None = None


class AgentIntentGateway:
    """Translate one final model intent into a validated Platform operation.

    Session scheduling and tool calls remain in AgentEngine/AgentToolExecutor;
    this gateway owns only final Intent normalization, role permissions and
    Platform submission.
    """

    def __init__(self, platform: Platform, *, model_selected: bool = False):
        self.platform = platform
        self.model_selected = model_selected
        self._handlers: dict[str, Callable[[IntentCall], dict[str, Any]]] = {
            "select_behavior": self._select_behavior,
            "send_message": self._send_message,
            "create_trade_offer": self._create_trade_offer,
            "accept_trade_offer": self._accept_trade_offer,
            "counter_trade_offer": self._counter_trade_offer,
            "reject_trade_offer": self._reject_trade_offer,
            "record_experience": self._record_experience,
            "update_capability": self._update_capability,
            "record_world_progress": self._record_world_progress,
            "propose_institution": self._propose_institution,
            "approve_institution": self._approve_institution,
            "revise_institution": self._revise_institution,
            "update_belief": self._update_belief,
            "update_goal": self._update_goal,
            PROJECT_TOOL: self._manage_project,
            "propose_behavior": self._propose_behavior,
            "propose_entity": self._propose_entity,
            "propose_definition": self._propose_definition,
            "propose_world_change": self._propose_world_change,
            "propose_story_beat": self._propose_story_beat,
        }

    # ------------------------------------------------------------ reflection

    def _manage_project(self, call: IntentCall) -> dict[str, Any]:
        registered = (call.context or {}).get("registered_role", call.role)
        return self.platform.submit_project(registered, call.actor_id, call.task_type, call.data)

    @staticmethod
    def reflection_has_evidence(context: dict[str, Any]) -> bool:
        """Allow reflection only when the view contains something observable."""

        if context.get("recent_outcomes") or context.get("memories"):
            return True
        return any(
            isinstance(item, dict) and (
                str(item.get("event_type", "")) in MEANINGFUL_REFLECTION_EVENTS
                or bool(item.get("observed_by") and item.get("summary"))
            )
            for item in (context.get("recent_actions") or [])
        )

    @staticmethod
    def reflection_reason_is_decline(reason: Any) -> bool:
        """Recognize an explicit low-value reflection decline.

        A bare explanation is not automatically a successful reflection: it
        may be an unfinished model response.  Only clear statements that no
        durable lesson is new are normalized to the intentional ``wait``
        outcome; all other reason-only responses remain protocol errors and
        receive the normal ReAct feedback.
        """

        text = str(reason or "").casefold()
        if not text.strip():
            return False
        return any(marker in text for marker in REFLECTION_DECLINE_MARKERS)

    # ---------------------------------------------------------------- submit

    def submit(
        self,
        role: str,
        actor_id: str,
        response: dict[str, Any],
        *,
        context: dict[str, Any] | None = None,
        task_type: str = "",
        source_event_ids: list[int] | None = None,
        allowed_tools: list[str] | None = None,
        executor: AgentToolExecutor | None = None,
        from_tool: bool = False,
    ) -> dict[str, Any]:
        if not isinstance(response, dict):
            return {"status": "rejected", "failed_check": "intent_schema", "retryable": True, "message": "Intent must be an object."}
        data = response["intent"] if isinstance(response.get("intent"), dict) else response
        evolution = self.platform.store.repositories.metadata.get("evolution", {}) or {}
        registered = (context or {}).get("registered_role", role)
        configured = role_task(evolution, registered, task_type)
        grants = role_tools(evolution, registered, task_type)
        role = workflow_key(evolution, registered)
        if configured is not None:
            brief = (context or {}).get("role_brief") or {}
            args = {key: value for key, value in data.items() if key != "intent_type"}
            errors = validate_tool_arguments(ROLE_RESULT_TOOL, args)
            if (ROLE_RESULT_TOOL not in grants or ROLE_RESULT_TOOL not in (allowed_tools or [])
                    or data.get("intent_type") != ROLE_RESULT_TOOL or errors):
                return {"status": "rejected", "failed_check": "role_output_schema", "retryable": True,
                        "message": "Use submit_role_result with only choice and source_event_id.", "errors": errors}
            if args["source_event_id"] not in (source_event_ids or []):
                return {"status": "rejected", "failed_check": "role_source", "retryable": True,
                        "message": "Use the event_id of this task's triggering receipt."}
            return self.platform.submit_configured_role(
                role, task_type, (context or {}).get("role_task_id", ""), args["source_event_id"], args["choice"], brief,
                model_call_id=executor.model_call_id if self.model_selected and executor is not None else None,
            )
        data = self.normalize_provider_intent_data(role, data)
        if data.get("type") == "intent":
            data.pop("type", None)
        intent_type = self._resolve_intent_type(role, data, context, task_type)
        tool_name = "request_behavior" if intent_type == "select_behavior" else intent_type
        rejection = self._reject_disallowed(tool_name, task_type)
        if rejection is not None:
            return rejection
        contract = (context or {}).get("evolution_trigger") or {}
        allowed = contract.get("allowed_tools", contract.get("tools"))
        if any(isinstance(names, list) and tool_name not in names for names in (grants, allowed_tools, allowed)):
            return {"status": "rejected", "failed_check": "task_tool", "retryable": True, "message": "This task accepts only its configured submission tools."}
        if not from_tool:
            errors = self._validate_direct_arguments(tool_name, data)
            if errors:
                return {"status": "rejected", "failed_check": "tool_arguments", "retryable": True, "message": "; ".join(errors)}
        if intent_type == "wait":
            result = {"status": "wait", "reason": str(data.get("reason") or data.get("message") or "No suitable behavior now.")}
            if contract.get("projection") == "agenda_obstacle" and isinstance(data.get("assessment"), dict):
                result["assessment"] = data["assessment"]
                if executor is not None and executor.commit_intent is not None:
                    return executor.commit_intent(lambda: result)
            return result
        handler = self._handlers.get(intent_type)
        try:
            if handler is not None:
                model_call_id = executor.model_call_id if self.model_selected and executor is not None else None
                call = IntentCall(role, actor_id, data, context, task_type, source_event_ids, model_call_id)
                if executor is not None and executor.commit_intent is not None:
                    return executor.commit_intent(lambda: handler(call))
                return handler(call)
        except (TypeError, ValueError, KeyError) as exc:
            return {"status": "rejected", "failed_check": "intent_schema", "message": str(exc)}
        return {"status": "rejected", "failed_check": "intent_type", "message": "Intent was not handled."}

    @staticmethod
    def _validate_direct_arguments(tool_name: str, data: dict[str, Any]) -> list[str]:
        # Normalize older JSON-mode fields before validating the shared schema.
        aliases = {
            "request_behavior": {"behavior_ref": "choice", "behavior_id": "choice", "behavior": "choice", "decision_summary": "reason"},
            "send_message": {"target_id": "recipient"},
            "create_trade_offer": {"recipient_id": "recipient"},
            "accept_trade_offer": {"offer_id": "offer"},
            "counter_trade_offer": {"offer_id": "offer"},
            "reject_trade_offer": {"offer_id": "offer"},
            "record_experience": {"event_ref": "event"},
            "update_goal": {"goal": "statement"},
        }
        properties = TOOL_DEFINITIONS[tool_name]["parameters"]["properties"]
        args = {key: value for key, value in data.items() if key in properties}
        for old, new in aliases.get(tool_name, {}).items():
            if old in data and new not in args:
                args[new] = data[old]
        if tool_name == "send_message":
            args.setdefault("topic", "general")
        if tool_name == "propose_behavior" and "action_ids" in data:
            args.setdefault("actions", data["action_ids"])
        return validate_tool_arguments(tool_name, args)

    # ------------------------------------------------------ intent resolution

    def _resolve_intent_type(self, role: str, data: dict[str, Any], context: dict[str, Any] | None, task_type: str) -> str:
        # Some JSON providers encode a deliberate wait in the behavior-choice slot.
        # Preserve a real visible behavior of the same name and typed tool calls.
        if (
            role == "agent_decision" and not task_type.startswith("instant:")
            and data.keys() <= {"choice", "reason"}
            and str(data.get("choice", "")).strip().casefold() == "wait"
            and context is not None
            and "wait" not in (context.get("choice_refs") or {})
            and not any(choice_key(item.get("choice")) == "wait" for item in context.get("executable_behaviors", []))
        ):
            return "wait"
        command = next((data.get(key) for key in ("intent", "decision", "action") if isinstance(data.get(key), str)), "")
        declared = data.get("intent_type") or data.get("kind") or self._shape_intent_type(role, data)
        if not declared and isinstance(command, str) and command:
            declared = PROVIDER_COMMAND_ALIASES.get(str(command).casefold())
        if role == "agent_reflection" and not declared and data.get("summary"):
            # A reflection response containing only a concise lesson is an
            # unambiguous record-experience proposal.
            declared = "record_experience"
            self._default_event_ref(data, context)
        intent_type = str(declared or ("select_behavior" if self._names_behavior(data) else ""))
        intent_type = PROVIDER_COMMAND_ALIASES.get(intent_type.casefold(), intent_type)
        if data.get("wait") is True or str(command).casefold() == "wait":
            return "wait"
        return "wait" if self._implies_wait(role, data, intent_type, context, task_type) else intent_type

    @staticmethod
    def _shape_intent_type(role: str, data: dict[str, Any]) -> str | None:
        """Infer a missing intent name from the required payload shape.

        Native tool-capable models sometimes return the proposal fields
        directly instead of repeating the tool name; Platform still validates
        the proposal.
        """

        if "operation" in data and "revision" in data and data.keys() <= TOOL_DEFINITIONS[PROJECT_TOOL]["parameters"]["properties"].keys():
            return PROJECT_TOOL
        if role == "god":
            if data.get("change_type"):
                return "propose_world_change"
            if data.get("entity_type") and data.get("name"):
                return "propose_entity"
            if data.get("definition_type") and data.get("definition") and data.get("name"):
                return "propose_definition"
        elif role == "story" and (data.get("beat") or data.get("summary")):
            return "propose_story_beat"
        return None

    @staticmethod
    def _default_event_ref(data: dict[str, Any], context: dict[str, Any] | None) -> None:
        """Use the latest visible outcome as the audit reference of a bare lesson."""

        recent_outcomes = (context or {}).get("recent_outcomes") or []
        if recent_outcomes:
            latest = recent_outcomes[0]
            data.setdefault(
                "event_ref",
                f"{latest.get('event_type', 'behavior.outcome')} at world minute {latest.get('world_minute', 'unknown')}",
            )
        else:
            data.setdefault("event_ref", "reflection")

    @staticmethod
    def _names_behavior(data: dict[str, Any]) -> bool:
        return any(data.get(key) for key in ("choice", "behavior_ref", "behavior_id", "behavior"))

    def _implies_wait(
        self, role: str, data: dict[str, Any], intent_type: str, context: dict[str, Any] | None, task_type: str
    ) -> bool:
        """Recognize reason-only answers that explicitly decline to act.

        Reasoning models sometimes finish with only a concise ``{"reason": ...}``
        object after deciding that nothing is needed; retrying such an answer
        through rejected planning iterations would only burn the ReAct budget.
        """

        if intent_type or not str(data.get("reason") or "").strip():
            return False
        if str(task_type).startswith("instant:") and not any(data.get(key) for key in _INSTANT_REPLY_FIELDS):
            return True
        if (
            role == "agent_decision"
            and not (context or {}).get("executable_behaviors")
            and not any(data.get(key) for key in _DECISION_FIELDS)
        ):
            # Platform already projected no executable behavior, so the
            # explanation is an unambiguous no-op.
            return True
        return (
            role == "agent_reflection"
            and not any(data.get(key) for key in _REFLECTION_FIELDS)
            and self.reflection_reason_is_decline(data.get("reason"))
        )

    def _reject_disallowed(self, tool_name: str, task_type: str) -> dict[str, Any] | None:
        if TOOL_DEFINITIONS.get(tool_name, {}).get("kind") != "intent":
            return {
                "status": "rejected",
                "failed_check": "intent_type",
                "retryable": True,
                "message": "This is not a registered submission operation.",
            }
        interaction_allowed = interaction_tools(task_type)
        if interaction_allowed is not None and tool_name not in interaction_allowed:
            return {
                "status": "rejected",
                "failed_check": "interaction_intent_type",
                "retryable": True,
                "message": "This interaction accepts only a direct reply or the listed trade decision; choose wait when no response is needed.",
            }
        return None

    @staticmethod
    def normalize_provider_intent_data(role: str, data: dict[str, Any]) -> dict[str, Any]:
        """Normalize harmless provider wrappers without changing world semantics.

        Some JSON-mode models put the intent name in ``choice`` and the real
        visible behavior in ``behavior`` or a nested ``parameters.choice``.
        The model-facing contract remains the visible choice; this boundary
        repair is accepted only for the decision role and still passes through
        exact Platform choice resolution.
        """

        return normalize_provider_intent(role, data)

    def resolve_action_names(self, actions: Any) -> list[str]:
        definitions = self.platform.store.repositories.entities.get_definitions("action_def")
        resolved: list[str] = []
        for value in list(actions or []):
            key = _fold(value)
            matches = [
                str(item["id"])
                for item in definitions
                if key in {_fold(item.get("id", "")), _fold(item.get("description", ""))}
            ]
            if len(matches) == 1:
                resolved.append(matches[0])
        return resolved

    # ------------------------------------------------- Platform submissions

    @staticmethod
    def _proposal(call: IntentCall) -> dict[str, Any]:
        proposal = dict(call.data)
        proposal.pop("intent_type", None)
        return proposal

    def _select_behavior(self, call: IntentCall) -> dict[str, Any]:
        data = call.data
        if data.get("choice") and not any(data.get(key) for key in ("behavior_ref", "behavior_id", "behavior")):
            # The model-facing contract uses a visible choice name.  The
            # canonical ref is resolved from the current Platform view
            # immediately before submission and never guessed by the LLM.
            choice = data["choice"]
            observed = (call.context or {}).get("choice_refs") or {}
            behavior, error = self.platform.view.resolve_behavior_choice(call.actor_id, observed.get(choice_key(choice), choice))
            if error:
                return error
            data = dict(data)
            data["behavior_ref"] = behavior["ref"]
        data = dict(data)
        if isinstance(call.context, dict):
            data["observed_world_revision"] = call.context.get("world_revision")
            data["observed_agent_revision"] = call.context.get("agent_revision")
            data.pop("intent_id", None)
        intent = BehaviorIntent.from_json(data, actor_id=call.actor_id)
        return self.platform.submit_behavior(intent, model_selected=self.model_selected, model_call_id=call.model_call_id)

    def _send_message(self, call: IntentCall) -> dict[str, Any]:
        data = call.data
        recipient = str(data.get("recipient") or data.get("target_id") or "")
        sender = ((call.context or {}).get("interaction") or {}).get("sender_id")
        if call.task_type.startswith("instant:") and sender and self.platform.targets.canonical_id(recipient) != sender:
            return {"status": "rejected", "failed_check": "interaction_recipient", "retryable": True,
                    "message": "Reply to the sender shown in the incoming interaction."}
        message = str(data.get("message") or "")
        if len(message) > 240 or len(_message_sentences(message)) > 2:
            return {"status": "rejected", "failed_check": "message_too_long", "retryable": True,
                    "message": "Send at most two sentences and 240 characters."}
        return self.platform.submit_dialogue(
            call.actor_id,
            recipient,
            str(data.get("topic") or "general"),
            message,
        )

    def _create_trade_offer(self, call: IntentCall) -> dict[str, Any]:
        data = call.data
        return self.platform.create_trade_offer(
            call.actor_id,
            str(data.get("recipient") or data.get("recipient_id") or ""),
            dict(data.get("give") or {}),
            dict(data.get("want") or {}),
        )

    def _resolve_offer(self, call: IntentCall) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        interaction = (call.context or {}).get("interaction") or {}
        offer_id = interaction.get("offer_id") if call.task_type.startswith("instant:") else None
        return self.platform.view.resolve_trade_offer_choice(
            call.actor_id, call.data.get("offer") or call.data.get("offer_id"), offer_id=offer_id,
        )

    def _accept_trade_offer(self, call: IntentCall) -> dict[str, Any]:
        offer, error = self._resolve_offer(call)
        if error:
            return error
        return self.platform.accept_trade_offer(call.actor_id, str(offer["offer_id"]))

    def _counter_trade_offer(self, call: IntentCall) -> dict[str, Any]:
        offer, error = self._resolve_offer(call)
        if error:
            return error
        return self.platform.counter_trade_offer(
            call.actor_id,
            str(offer["offer_id"]),
            dict(call.data.get("give") or {}),
            dict(call.data.get("want") or {}),
        )

    def _reject_trade_offer(self, call: IntentCall) -> dict[str, Any]:
        offer, error = self._resolve_offer(call)
        if error:
            return error
        return self.platform.reject_trade_offer(call.actor_id, str(offer["offer_id"]))

    def _record_experience(self, call: IntentCall) -> dict[str, Any]:
        if call.role == "agent_reflection" and not self.reflection_has_evidence(
            call.context if call.context is not None else {
                "recent_outcomes": self.platform.store.repositories.events.recent_outcomes_for_actor(call.actor_id, limit=1),
                "memories": self.platform.store.repositories.memory.list_memories(call.actor_id, limit=1),
                "recent_actions": recent_reflection_events(self.platform.store, call.actor_id),
            }
        ):
            return {
                "status": "rejected",
                "failed_check": "reflection_no_observed_result",
                "retryable": True,
                "message": "No completed outcome, meaningful event, or prior memory is available for a durable experience.",
            }
        data = call.data
        return self.platform.submit_experience(
            call.actor_id,
            str(data.get("event") or data.get("event_ref") or ""),
            str(data.get("summary") or ""),
            float(data.get("confidence", 1.0)),
            str(data.get("claim_status") or "inferred"),
        )

    def _update_capability(self, call: IntentCall) -> dict[str, Any]:
        data = call.data
        return self.platform.submit_capability_update(
            call.actor_id,
            str(data.get("capability") or ""),
            float(data.get("delta", 0)),
            str(data.get("evidence") or ""),
        )

    def _record_world_progress(self, call: IntentCall) -> dict[str, Any]:
        data = call.data
        return self.platform.submit_world_progress(
            call.actor_id,
            str(data.get("progress_key") or ""),
            None,
            str(data.get("evidence") or ""),
            source_event_ids=call.source_event_ids,
        )

    def _propose_institution(self, call: IntentCall) -> dict[str, Any]:
        data = call.data
        contract = (call.context or {}).get("evolution_trigger") or {}
        return self.platform.submit_institution_proposal(
            call.actor_id,
            {
                "name": data.get("name"),
                "purpose": data.get("purpose"),
                "scope": data.get("scope", "world"),
                "evidence": data.get("evidence"),
                "evidence_sources": data.get("evidence_sources") or contract.get("evidence_sources"),
                "minimum_evidence": data.get("minimum_evidence", contract.get("minimum_evidence", 1)),
                "ledger": data.get("ledger"),
                "policy": data.get("policy"),
            },
        )

    def _approve_institution(self, call: IntentCall) -> dict[str, Any]:
        data = call.data
        return self.platform.activate_institution(
            call.actor_id,
            str(data.get("institution") or ""),
            str(data.get("reason") or ""),
        )

    def _revise_institution(self, call: IntentCall) -> dict[str, Any]:
        data = call.data
        return self.platform.revise_institution(
            call.actor_id,
            str(data.get("institution") or ""),
            policy=data.get("policy"),
            ledger=data.get("ledger"),
            reason=str(data.get("reason") or ""),
        )

    def _update_belief(self, call: IntentCall) -> dict[str, Any]:
        data = call.data
        return self.platform.submit_belief_update(
            call.actor_id,
            "",
            str(data.get("statement") or data.get("belief") or ""),
            float(data.get("confidence", 0.0)),
            str(data.get("reason") or ""),
            previous_statement=str(data.get("previous_statement") or ""),
        )

    def _update_goal(self, call: IntentCall) -> dict[str, Any]:
        data = call.data
        return self.platform.submit_goal_update(
            call.actor_id,
            "ultimate_goal",
            str(data.get("statement") or data.get("goal") or ""),
            str(data.get("status") or "active"),
            float(data.get("priority", 1.0)),
        )

    def _propose_behavior(self, call: IntentCall) -> dict[str, Any]:
        proposal = self._proposal(call)
        if not proposal.get("action_ids") and proposal.get("actions"):
            actions = proposal.pop("actions")
            proposal["action_ids"] = self.resolve_action_names(actions)
            if len(proposal["action_ids"]) != len(actions):
                return {"status": "rejected", "failed_check": "action_name", "retryable": True,
                        "message": "Use exact names from the registered action list.", "unknown_actions": actions}
        proposal["summary"] = proposal.get("summary") or proposal.get("goal")
        proposal["behavior_id"] = ""
        proposal["agent_label"] = str(proposal.pop("name", "") or "")
        return self.platform.submit_behavior_proposal(call.actor_id, proposal)

    def _propose_entity(self, call: IntentCall) -> dict[str, Any]:
        proposal = self._proposal(call)
        proposal["entity_id"] = ""
        if proposal.get("location") and not proposal.get("location_id"):
            location = proposal.pop("location")
            proposal["location_id"] = self.platform.targets.canonical_id(location)
            if not proposal["location_id"]:
                return {
                    "status": "rejected",
                    "failed_check": "location_name",
                    "retryable": True,
                    "message": "Choose an exact visible location name.",
                }
        return self.platform.submit_entity_proposal(call.actor_id, proposal)

    def _propose_definition(self, call: IntentCall) -> dict[str, Any]:
        context = call.context or {}
        contract = context.get("evolution_trigger")
        if contract and contract.get("bind_registered_relationship"):
            for event in context.get("triggering_evidence") or []:
                if event.get("registered_relationship"):
                    contract = {**contract, "registered_relationship": event["registered_relationship"]}
                    break
        return self.platform.submit_definition_proposal(
            call.actor_id, self._proposal(call), contract=contract,
        )

    def _propose_world_change(self, call: IntentCall) -> dict[str, Any]:
        proposal = self._proposal(call)
        if (
            is_triggered_task(call.task_type, call.context or {})
            and proposal.get("change_type") == "event"
            and not proposal.get("property")
        ):
            return {
                "status": "rejected",
                "failed_check": "event_already_recorded",
                "retryable": True,
                "message": "The triggering event is already recorded. Return wait or submit one typed rule, progress, entity, relationship, or faction proposal grounded in the observed result.",
            }
        if not proposal.get("expected_effects") and proposal.get("effects"):
            proposal["expected_effects"] = proposal["effects"]
        return self.platform.submit_world_change(call.actor_id, proposal, origin_role=call.role)

    def _propose_story_beat(self, call: IntentCall) -> dict[str, Any]:
        return self.platform.submit_story_beat(
            call.actor_id, self._proposal(call), source_event_ids=call.source_event_ids
        )

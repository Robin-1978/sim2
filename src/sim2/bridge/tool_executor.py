from __future__ import annotations

from typing import Any, Callable, TYPE_CHECKING

from ..platform.view.action_text import choice_key
from ..platform.view.tool_registry import TOOL_DEFINITIONS, validate_tool_arguments
from ..world.evolution.agent_roles import ROLE_HISTORY_TOOL, role_tools, world_read_tools
from .intent_gateway import AgentIntentGateway

if TYPE_CHECKING:  # pragma: no cover
    from ..platform.runtime import Platform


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
        task_type: str = "",
        context: dict[str, Any] | None = None,
        gateway: AgentIntentGateway | None = None,
        commit_intent: Callable[[Callable[[], dict[str, Any]]], dict[str, Any]] | None = None,
    ):
        self.platform = platform
        self.role = role
        self.registered_role = (context or {}).get("registered_role", role)
        self.actor_id = actor_id
        self.source_event_ids = [int(value) for value in (source_event_ids or []) if int(value) > 0]
        self.observed_world_revision = observed_world_revision
        self.observed_agent_revision = observed_agent_revision
        self.evolution_contract = dict(evolution_contract or {})
        self.choices_by_ref = None if visible_choices is None else self._choices_by_ref(visible_choices)
        self.choice_refs = {choice_key(choice): ref for ref, choice in (self.choices_by_ref or {}).items()}
        self.gateway = gateway or AgentIntentGateway(platform)
        self.task_handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {}
        self.task_type = task_type
        self.context = context
        self.commit_intent = commit_intent
        self.model_call_id: int | None = None
        self.raw_intent_result: dict[str, Any] | None = None
        evolution = platform.evolution_config()
        self.allowed = set(role_tools(evolution, self.registered_role, task_type))
        task_tools = self.evolution_contract.get("tools")
        if isinstance(task_tools, list):
            self.allowed.intersection_update(task_tools)

    @staticmethod
    def _choices_by_ref(rows: list[dict[str, Any]]) -> dict[str, str]:
        return {item["ref"]: item["choice"] for item in rows if item.get("choice") and item.get("ref")}

    def execute(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        self.raw_intent_result = None
        evolution = self.platform.evolution_config()
        if name not in self.allowed or name not in role_tools(evolution, self.registered_role, self.task_type):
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
            if name in self.task_handlers:
                result = self.task_handlers[name](args)
                self.raw_intent_result = dict(result) if TOOL_DEFINITIONS[name]["kind"] == "intent" else None
                return result
            if TOOL_DEFINITIONS[name]["kind"] == "intent":
                result = self.gateway.submit(
                    self.role, self.actor_id, {**args, "intent_type": name},
                    context=self.intent_context(), task_type=self.task_type,
                    source_event_ids=self.source_event_ids, allowed_tools=list(self.allowed), executor=self, from_tool=True,
                )
                self.raw_intent_result = dict(result)
                if name == "request_behavior" and result.get("behavior_ref"):
                    ref = result["behavior_ref"]
                    result = {**result, "choice": (self.choices_by_ref or {}).get(ref, args["choice"])}
                if name in {"create_trade_offer", "counter_trade_offer"}:
                    result = self._trade_result_with_choice(result)
            else:
                result = getattr(self, f"_{name}")(**args)
        except (KeyError, TypeError, ValueError) as exc:
            return {"status": "rejected", "tool": name, "message": str(exc)}
        if not isinstance(result, dict):
            return {"status": "ok", "tool": name, "result": result}
        result.setdefault("tool", name)
        public = result if name == ROLE_HISTORY_TOOL else self.publicize(result)
        if name == "propose_entity" and result.get("registered_intents"):
            public["registered_intents"] = self.platform.view.registered_behavior_labels(result["registered_intents"])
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
    def publicize(cls, value: Any, *, parameter_map: bool = False) -> Any:
        if isinstance(value, dict):
            internal_fields = {
                "active_bt_instance", "active_behavior_id", "active_action_instance",
                "active_action_parameters", "active_action_reservation", "active_parameters",
                "active_parallel_actions", "execution_id", "action_instance_id",
            }
            return {
                key: cls.publicize(item, parameter_map=key == "parameter_candidates")
                for key, item in value.items()
                if parameter_map or (
                    key not in {"id", "ref", "behavior_ref", "intent_id", "event_id"} and key not in internal_fields
                    and key != "tags" and not key.endswith("_id")
                )
            }
        if isinstance(value, list):
            return [cls.publicize(item) for item in value]
        return value

    def _read_role_history(self) -> dict[str, Any]:
        context = self.context or {}
        source = (context.get("role_brief") or {}).get("source") or {}
        return self.platform.configured_role_history(
            self.registered_role, self.task_type, context.get("role_task_id"), source.get("event_id"),
        )

    def _has_world_scope(self, name: str) -> bool:
        evolution = self.platform.evolution_config()
        return name in world_read_tools(evolution, self.registered_role)

    def _observe_nearby(self, question: str = "") -> dict[str, Any]:
        return self.platform.perception.observe_nearby(self.actor_id, question)

    def _inspect_entity(self, entity: str, question: str = "") -> dict[str, Any]:
        return self.platform.perception.inspect_entity(self.actor_id, entity, question, global_scope=self._has_world_scope("inspect_entity"))

    def _listen(self, question: str = "", limit: int = 5) -> dict[str, Any]:
        return self.platform.perception.listen(self.actor_id, question, limit)

    def intent_context(self) -> dict[str, Any]:
        context = {
            "world_revision": self.observed_world_revision,
            "agent_revision": self.observed_agent_revision,
            "choice_refs": self.choice_refs,
            "evolution_trigger": self.evolution_contract,
            **(self.context or {}),
        }
        if self.context is None and self.role == "agent_reflection":
            context.update(self.platform.memory.reflection_inputs(self.actor_id))
        return context

    def _trade_result_with_choice(self, result: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(result, dict) or not result.get("offer_id"):
            return result
        offer_id = result["offer_id"]
        offer_view, _ = self.platform.view.resolve_trade_offer_choice(self.actor_id, offer_id, offer_id=offer_id)
        public = dict(result)
        if offer_view:
            public["offer"] = offer_view.get("choice")
        public.pop("offer_id", None)
        return public

    def _read_public_record(self, record: str, question: str = "") -> dict[str, Any]:
        return self.platform.perception.read_public_record(self.actor_id, record, question, global_scope=self._has_world_scope("read_public_record"))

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
            global_scope=self._has_world_scope("query_history"),
        )

    def _query_knowledge_gaps(self, status: str = "active", contains: str = "", limit: int = 8) -> dict[str, Any]:
        return self.platform.perception.query_knowledge_gaps(
            self.actor_id,
            status=status,
            contains=contains,
            limit=limit,
            global_scope=self._has_world_scope("query_knowledge_gaps"),
        )

    def _query_world_index(self, cell: str = "", query: str = "", limit: int = 12, offset: int = 0) -> dict[str, Any]:
        return self.platform.view.query_world_index(cell=cell, query=query, limit=limit, offset=offset)

    def _inspect_definition(self, name: str, kind: str = "any", variant: str = "", variant_offset: int = 0) -> dict[str, Any]:
        return self.platform.view.inspect_definition(name, kind=kind, variant=variant, variant_offset=variant_offset)

    def _recall_memory(self, question: str = "", limit: int = 8, scope: str = "all") -> dict[str, Any]:
        return self.platform.memory.recall(self.actor_id, question, limit, scope=scope)

    def _query_behavior_catalog(self, query: str = "", limit: int = 8, offset: int = 0) -> dict[str, Any]:
        return self.platform.view.query_behavior_catalog(
            self.actor_id, query, limit, offset, choices_by_ref=self.choices_by_ref,
        )

    def _preview_behavior(self, choice: str, target: dict[str, Any] | None = None) -> dict[str, Any]:
        if self._has_world_scope("preview_behavior"):
            if target is not None:
                return {"status": "rejected", "failed_check": "tool_arguments", "retryable": True,
                        "message": "Provide only the exact world behavior name or selector."}
            result = self.platform.view.inspect_definition(choice, kind="behavior", exact_only=True)
            return {**result, "scope": "world_definition"}
        behavior, error = self.platform.view.resolve_behavior_choice(
            self.actor_id, choice, offered_ref=self.choice_refs.get(choice_key(choice)),
        )
        if error:
            return error
        # Do not echo the internal reference in a model-facing tool result.
        public = {key: value for key, value in (behavior or {}).items() if key != "ref"}
        public["parameter_candidates"] = {
            name: {**spec, "options": [{key: value for key, value in option.items() if key != "value"}
                                       for option in spec["options"]] if spec["options"] is not None else None}
            for name, spec in public["parameter_candidates"].items()
        }
        return {"status": "ok", "behavior": public, "target": target or {}}

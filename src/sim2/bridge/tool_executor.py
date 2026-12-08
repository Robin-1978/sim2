from __future__ import annotations

from typing import Any, Callable, TYPE_CHECKING

from ..platform.memory.reflection import recent_reflection_events
from ..platform.view.action_text import choice_key
from ..platform.view.configured_role import project_source
from ..platform.view.tool_registry import TOOL_DEFINITIONS, validate_tool_arguments
from ..world.evolution.agent_roles import ROLE_HISTORY_TOOL, role_task, role_tools, world_read_tools
from ..world.index import inspect_definition, query_world_index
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
        evolution = platform.store.repositories.metadata.get("evolution", {}) or {}
        self.configured_task = role_task(evolution, self.registered_role, task_type)
        self.allowed = set(role_tools(evolution, self.registered_role, task_type))
        task_tools = self.evolution_contract.get("allowed_tools", self.evolution_contract.get("tools"))
        if isinstance(task_tools, list):
            self.allowed.intersection_update(task_tools)

    @staticmethod
    def _choices_by_ref(rows: list[dict[str, Any]]) -> dict[str, str]:
        return {item["ref"]: item["choice"] for item in rows if item.get("choice") and item.get("ref")}

    def execute(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        self.raw_intent_result = None
        evolution = self.platform.store.repositories.metadata.get("evolution", {}) or {}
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
                intent_type = "select_behavior" if name == "request_behavior" else name
                result = self.gateway.submit(
                    self.role, self.actor_id, {**args, "intent_type": intent_type},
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
    def publicize(cls, value: Any) -> Any:
        if isinstance(value, dict):
            internal_fields = {
                "active_bt_instance", "active_behavior_id", "active_action_instance",
                "active_action_parameters", "active_action_reservation", "active_parameters",
                "active_parallel_actions", "execution_id", "action_instance_id",
            }
            return {
                key: cls.publicize(item)
                for key, item in value.items()
                if key not in {"id", "ref", "behavior_ref", "intent_id", "event_id"} and key not in internal_fields
                and key != "tags"
                and not key.endswith("_id")
            }
        if isinstance(value, list):
            return [cls.publicize(item) for item in value]
        return value

    def _agent(self) -> dict[str, Any]:
        return self.platform.store.repositories.entities.get_agent(self.actor_id)

    def _read_role_history(self) -> dict[str, Any]:
        source = (self.context or {}).get("role_brief", {}).get("source")
        if not source or not self.configured_task:
            return {"status": "rejected", "failed_check": "role_source", "message": "No verified triggering receipt."}
        events = self.platform.store.repositories.events.recent_events_by_types(
            [source["event_type"]], before_event_id=source["event_id"],
            limit=self.configured_task["history_limit"], public_only=True,
        )
        fields = self.configured_task["inputs"]["source"]
        return {"status": "ok", "receipts": [item for event in events if (item := project_source(event, fields)) is not None]}

    def _has_world_scope(self, name: str) -> bool:
        evolution = self.platform.store.repositories.metadata.get("evolution", {}) or {}
        return name in world_read_tools(evolution, self.registered_role)

    def _observe_nearby(self, question: str = "") -> dict[str, Any]:
        return self.platform.perception.observe_nearby(self.actor_id, question)

    def _resolve_entity(self, value: str) -> tuple[str | None, dict[str, Any] | None]:
        resolved = self.platform.targets.canonical_id(value)
        if resolved:
            return resolved, None
        return None, {"status": "rejected", "failed_check": "entity_name", "retryable": True, "message": "Choose an exact visible or known entity name."}

    def _inspect_entity(self, entity: str, question: str = "") -> dict[str, Any]:
        entity_id, error = self._resolve_entity(entity)
        return error or self.platform.perception.inspect_entity(self.actor_id, str(entity_id), question, global_scope=self._has_world_scope("inspect_entity"))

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
            events = self.platform.store.repositories.events
            context.update(
                recent_outcomes=events.recent_outcomes_for_actor(self.actor_id, limit=1),
                memories=self.platform.store.repositories.memory.list_memories(self.actor_id, limit=1),
                recent_actions=recent_reflection_events(self.platform.store, self.actor_id),
            )
        return context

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
        return error or self.platform.perception.read_public_record(self.actor_id, str(entity_id), question, global_scope=self._has_world_scope("read_public_record"))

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
        return query_world_index(self.platform.store, cell=cell, query=query, limit=limit, offset=offset)

    def _inspect_definition(self, name: str, kind: str = "any", variant: str = "", variant_offset: int = 0) -> dict[str, Any]:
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
            "offset": offset,
            "matched": len(matches),
            "behaviors": matches[offset:end],
            "next_offset": end if end < len(matches) else None,
        }

    def _preview_behavior(self, choice: str, target: dict[str, Any] | None = None) -> dict[str, Any]:
        if self._has_world_scope("preview_behavior"):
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

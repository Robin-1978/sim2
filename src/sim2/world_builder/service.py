from __future__ import annotations

import copy
import hashlib
import json
import tempfile
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path
from typing import Any

import yaml

from ..infra.models.protocol import ProviderProtocol, readable_model_response
from ..infra.models.tool_protocol import append_tool_results, latest_exchange_size, parse_tool_batch, trim_conversation_messages
from ..platform.instances.service import create_instance, validate_world_template, write_world_package_from_template
from ..world.intents.models import BehaviorIntent
from ..infra.models.tool_schema import validate_arguments
from ..platform.runtime import Platform
from ..infra.model_usage import provider_cached_tokens
from .tools import native_tool


@dataclass(frozen=True)
class WorldBuildDraft:
    template: dict[str, Any]
    iterations: int
    transcript: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)


class WorldBuilderError(RuntimeError):
    def __init__(self, message: str, *, transcript: list[dict[str, Any]], usage: dict[str, int]):
        super().__init__(message)
        self.transcript = list(transcript)
        self.usage = dict(usage)


class TemplateValidation:
    """Session-scoped proof that the submitted template passed runtime validation."""

    def __init__(self, opening_check: dict[str, str] | None = None) -> None:
        self.opening_check = dict(opening_check) if opening_check is not None else None
        self.validated_digest = ""
        self.template: dict[str, Any] | None = None

    @staticmethod
    def _digest(template: dict[str, Any]) -> str:
        encoded = json.dumps(template, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    def validate(self, template: dict[str, Any], opening_check: dict[str, str] | None = None) -> dict[str, Any]:
        if opening_check is not None and self.opening_check is None:
            if isinstance(opening_check.get("property"), str) and opening_check.get("direction") in ("increase", "decrease"):
                self.opening_check = dict(opening_check)
        errors = smoke_test_world_template(template, opening_check=self.opening_check or opening_check)
        if any("actor.state.status" in error for error in errors):
            errors.append("Platform owns actor.state.status. Remove custom workflow status predicates; order work in a sequence or use a declared workflow attribute.")
        self.validated_digest = "" if errors else self._digest(template)
        self.template = None if errors else copy.deepcopy(template)
        return {
            **({"digest": self.validated_digest} if not errors else {}),
            "status": "ok", "valid": not errors, "errors": errors[:40],
            "message": "Correct every error and validate the complete revised template again." if errors else
                       "Template is valid and its initial behaviors completed in a temporary SQLite instance; submit its digest.",
        }

    def submit(self, template: dict[str, Any] | None, digest: str | None = None) -> dict[str, Any]:
        if (self.template is None or (template is None and digest is None)
                or (digest is not None and self.validated_digest != digest)
                or (template is not None and self._digest(template) != self.validated_digest)):
            return {"status": "rejected", "failed_check": "not_exact_validated_template", "retryable": True,
                    "message": "Validate this exact template before submitting it."}
        return {"status": "accepted", "valid": True}

class WorldBuilderService:
    """Creation-time bounded tool loop for a new declarative world package."""

    def __init__(self, provider: Any, *, max_iterations: int | None = None):
        self.provider = provider
        configured = getattr(provider, "max_agent_iterations", 8)
        self.max_iterations = int(configured if max_iterations is None else max_iterations)
        self.max_tool_calls = getattr(provider, "max_tool_calls", None) or self.max_iterations
        if min(self.max_iterations, self.max_tool_calls) < 2:
            raise ValueError("WorldBuilder needs at least two turns and tool calls to validate and submit a world.")

    @staticmethod
    def _policy() -> tuple[str, str, list[str]]:
        resource = files("sim2.world_builder").joinpath("prompt.yaml")
        data = yaml.safe_load(resource.read_text(encoding="utf-8")) or {}
        objective = f"Current objective: {data['objective']} Completion evidence: {data['completion_evidence']}"
        return str(data["system"]), objective, [str(item) for item in data["requirements"]]

    def build(self, brief: str, *, opening_check: dict[str, str] | None = None) -> WorldBuildDraft:
        brief = str(brief or "").strip()
        if not brief:
            raise ValueError("A non-empty world brief is required.")
        system, objective, requirements = self._policy()
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": objective + "\n\nWorld brief:\n" + brief + "\n\nCreation requirements:\n" + "\n".join(f"- {item}" for item in requirements),
            },
        ]
        if opening_check is not None:
            messages[1]["content"] += "\nOpening routine acceptance: " + json.dumps(opening_check, ensure_ascii=False)
        protocol = ProviderProtocol(self.provider)
        validation = TemplateValidation(opening_check)
        transcript: list[dict[str, Any]] = []
        usage_total = {"prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0}
        attempted_tools = 0

        for iteration in range(1, self.max_iterations + 1):
            stage_tool = "submit_world_template" if validation.validated_digest else "validate_world_template"
            schema = native_tool(stage_tool)
            request = protocol.prepare(
                role="world_builder", system=system, context=messages[1]["content"],
                tool_schemas=[schema], messages=messages,
            )
            budget = protocol.budget(request)
            if budget["request_total_tokens_est"] > budget["context_window_tokens"] and "messages" in request:
                messages = trim_conversation_messages(messages, max_tail=latest_exchange_size(messages))
                request["messages"] = messages
                budget = protocol.budget(request)
            if budget["request_total_tokens_est"] > budget["context_window_tokens"]:
                raise WorldBuilderError("WorldBuilder brief, tools and latest validation exceed the model context window.",
                                        transcript=transcript, usage=usage_total)
            reply = protocol.complete_prepared(request, budget=budget)
            response, usage = reply.payload, reply.usage
            for key in ("prompt_tokens", "completion_tokens"):
                usage_total[key] += int(usage.get(key, 0) or 0)
            cached = provider_cached_tokens(usage)
            if cached is not None:
                usage_total["cached_tokens"] += cached
                usage_total["cache_measured_input_tokens"] = usage_total.get("cache_measured_input_tokens", 0) + int(usage.get("prompt_tokens") or 0)
            transcript.append({"step": "model", "response": readable_model_response(response), "usage": usage})
            try:
                calls = parse_tool_batch(response, exchange=iteration)
            except (TypeError, ValueError) as exc:
                result = {"status": "rejected", "failed_check": "tool_arguments", "message": str(exc)}
                transcript.append({"step": "tool", "result": result})
                append_tool_results(messages, response, [("", None, result)])
                continue
            if not calls:
                result = {"status": "rejected", "failed_check": "tool_required", "message": f"Call {stage_tool}."}
                transcript.append({"step": "tool", "result": result})
                append_tool_results(messages, response, [("", None, result)])
                continue
            exchanges = []
            submitted = None
            for name, arguments, native_call in calls:
                attempted_tools += 1
                if submitted is not None:
                    result = {"status": "rejected", "failed_check": "turn_already_submitted"}
                elif attempted_tools > self.max_tool_calls:
                    result = {"status": "rejected", "failed_check": "tool_budget"}
                elif name == "submit_world_template" and stage_tool == "validate_world_template":
                    result = {"status": "rejected", "failed_check": "not_exact_validated_template",
                              "message": "Complete validation in this turn, then submit its digest in the next turn."}
                elif name != stage_tool:
                    result = {"status": "rejected", "failed_check": "tool_name", "message": f"Use {stage_tool} for this stage."}
                elif errors := validate_arguments(schema["function"]["parameters"], arguments):
                    result = {"status": "rejected", "failed_check": "tool_arguments", "errors": errors}
                elif name == "validate_world_template":
                    result = validation.validate(arguments["template"], arguments.get("opening_check"))
                else:
                    result = validation.submit(arguments.get("template"), arguments.get("digest"))
                    if result["status"] == "accepted":
                        submitted = validation.template
                transcript.append({"step": "tool", "name": name, "result": result})
                exchanges.append((name, native_call, result))
            append_tool_results(messages, response, exchanges, assistant_context=reply.assistant_context)
            if submitted is not None:
                return WorldBuildDraft(template=submitted, iterations=iteration, transcript=transcript, usage=usage_total)
            if attempted_tools >= self.max_tool_calls and iteration < self.max_iterations:
                raise WorldBuilderError("WorldBuilder reached its tool-call limit before submission.",
                                        transcript=transcript, usage=usage_total)
        raise WorldBuilderError(
            "WorldBuilder reached its iteration limit without an exact validated template.",
            transcript=transcript,
            usage=usage_total,
        )

def smoke_test_world_template(template: dict[str, Any], *, opening_check: dict[str, str] | None = None) -> list[str]:
    """Execute one initial behavior per Agent in a disposable SQLite world."""

    structural = validate_world_template(template)
    if not structural["valid"]:
        return list(structural["errors"])
    if opening_check is not None:
        key = opening_check.get("property")
        properties = template["world"]["properties"]
        if not isinstance(key, str) or type(properties.get(key)) not in (int, float):
            return [f"Set template.world.properties.{key} directly to its numeric initial value, for example 0."]
        if opening_check.get("direction") not in ("increase", "decrease"):
            return ["opening_check direction must be increase or decrease"]
    errors: list[str] = []
    try:
        with tempfile.TemporaryDirectory(prefix="sim2-world-smoke-") as directory:
            root = Path(directory)
            package = write_world_package_from_template(template, root / "package")
            db_path = create_instance(package, "smoke", root / "runtime")
            platform = Platform(db_path)
            try:
                initial = platform.store.repositories.metadata.world_properties()
                for agent in platform.store.repositories.entities.list_agents():
                    actor_id = str(agent["id"])
                    view = platform.view.build_decision_view(actor_id, include_diagnostics=True)
                    candidates = [
                        item for item in (view.get("executable_behaviors") or [])
                        if not item.get("target_required") and not item.get("requires_target")
                    ]
                    if not candidates:
                        diagnostics = view.get("unavailable_behavior_diagnostics") or []
                        detail = "; ".join(
                            f"{item.get('behavior_id')}: {', '.join(str(value) for value in (item.get('failed') or []))}"
                            for item in diagnostics[:8]
                        )
                        errors.append(
                            f"runtime smoke: agent {actor_id} has no executable initial behavior"
                            + (f"; {detail}" if detail else "")
                        )
                        continue
                    choice = candidates[0]
                    behavior_ref = str(choice.get("behavior_ref") or choice.get("ref") or "")
                    if not behavior_ref:
                        errors.append(f"runtime smoke: agent {actor_id} executable behavior has no Platform reference")
                        continue
                    started = platform.submit_behavior(BehaviorIntent(
                        actor_id=actor_id,
                        behavior_ref=behavior_ref,
                        target={},
                        parameters=dict(choice.get("parameters") or {}),
                        reason="WorldBuilder runtime smoke validation.",
                        confidence=1.0,
                        intent_id=f"world-builder-smoke:{actor_id}",
                    ))
                    if started.get("status") != "accepted":
                        errors.append(f"runtime smoke: agent {actor_id} could not start {choice.get('name') or behavior_ref}: {started.get('message') or started.get('failed_check')}")
                        continue
                    for _ in range(max(1, int(started.get("remaining_minutes", 1) or 1))):
                        platform.step()
                    outcome, _ = platform.store.repositories.events.behavior_outcome_evidence(actor_id, started["execution_id"])
                    if not outcome or outcome.get("event_type") != "behavior.completed":
                        result = outcome.get("result") if outcome else "no outcome was recorded"
                        started_actions = platform.store.repositories.events.recent_events_by_types(
                            ["action.started"], actor_id=actor_id, limit=1,
                            payload_fields={"execution_id": started["execution_id"]},
                        )
                        detail = ""
                        if started_actions:
                            action_id = started_actions[0].get("action_id")
                            action = next((item for item in template["actions"] if item["id"] == action_id), {})
                            detail = f"; last action={action_id}, failure condition={action.get('failure', {}).get('condition')}"
                        errors.append(f"runtime smoke: agent {actor_id} behavior did not complete: {result}{detail}")
                if opening_check is not None:
                    key = opening_check["property"]
                    direction = opening_check["direction"]
                    before = initial[key]
                    after = platform.store.repositories.metadata.world_properties().get(key)
                    if type(after) not in (int, float) or (after - before) * (1 if direction == "increase" else -1) <= 0:
                        errors.append(f"opening routine must {direction} {key}; observed {before} -> {after}")
            finally:
                platform.close()
    except Exception as exc:
        errors.append(f"runtime smoke could not build or execute the template: {exc}")
    return errors

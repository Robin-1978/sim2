from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from importlib.resources import files
from typing import Any

import yaml

from ..agents.engine import AgentEngine, AgentPrompt, SessionDriver, ToolCall
from ..agents.session import AgentSession, AgentTurn
from ..infra.model_usage import provider_cached_tokens
from ..infra.models.protocol import ProviderReply
from ..infra.models.tool_protocol import append_tool_results
from ..infra.models.tool_schema import validate_arguments
from ..platform.instances.smoke import inspect_world_template_opening, smoke_test_world_template
from .opening import verify_opening_choices
from .tools import native_tool


@dataclass(frozen=True)
class WorldBuildDraft:
    template: dict[str, Any]
    iterations: int
    transcript: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)
    playability: dict[str, Any] | None = None


class WorldBuilderError(RuntimeError):
    def __init__(self, message: str, *, transcript: list[dict[str, Any]], usage: dict[str, int]):
        super().__init__(message)
        self.transcript = list(transcript)
        self.usage = dict(usage)
        self.validation_errors = next(
            (entry["result"]["errors"] for entry in reversed(transcript)
             if entry.get("name") == "validate_world_template" and entry["result"].get("errors")),
            [],
        )


class TemplateValidation:
    """Session-scoped proof that the submitted template passed runtime validation."""

    def __init__(self, opening_check: dict[str, str] | None = None,
                 playability_check: Callable[[dict[str, Any]], dict] | None = None,
                 verify_playability: bool = False) -> None:
        self.opening_check = dict(opening_check) if opening_check is not None else None
        self.playability_check = playability_check
        self.verify_playability = verify_playability
        self.playability: dict[str, Any] | None = None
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
        smoke = inspect_world_template_opening(
            template, opening_check=self.opening_check or opening_check,
            probe=verify_opening_choices if self.verify_playability else None,
        )
        errors = list(smoke.errors)
        self.playability = smoke.opening
        if not errors and self.playability_check and (self.playability is None or self.playability["passed"]):
            self.playability = self.playability_check(copy.deepcopy(template))
        if self.playability is not None and not self.playability["passed"]:
            errors.extend(self.playability["findings"] or ["The playability checks did not pass."])
        if any("actor.state.status" in error for error in errors):
            errors.append("Platform owns actor.state.status. Remove custom workflow status predicates; order work in a sequence or use a declared workflow attribute.")
        self.validated_digest = "" if errors else self._digest(template)
        self.template = None if errors else copy.deepcopy(template)
        return {
            **({"digest": self.validated_digest} if not errors else {}),
            **({"playability": self.playability} if self.playability is not None else {}),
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

    def build(self, brief: str, *, opening_check: dict[str, str] | None = None,
              playability_check: Callable[[dict[str, Any]], dict] | None = None,
              verify_playability: bool = False) -> WorldBuildDraft:
        brief = str(brief or "").strip()
        if not brief:
            raise ValueError("A non-empty world brief is required.")
        system, objective, requirements = self._policy()
        context = objective + "\n\nWorld brief:\n" + brief + "\n\nCreation requirements:\n"
        context += "\n".join(f"- {item}" for item in requirements)
        if opening_check is not None:
            context += "\nOpening routine acceptance: " + json.dumps(opening_check, ensure_ascii=False)
        if verify_playability:
            context += (
                "\nOpening playtest: give one character at least three choices available at the same starting state. "
                "Each choice must complete within 15 world minutes and have a different observable effect on "
                "location, state, inventory, a nearby entity or a public world property. The runtime compares "
                "each branch with doing nothing over the same time. Different labels or result text do not count. "
                "Example: repair a relay for stability, spend the charge on a signal, or move equipment into shelter. "
                "Two renamed repair actions with the same effects still count as one. Read the measured result of "
                "validation, fix the failed choice and validate the revised template."
            )
        session = AgentSession(role="world_builder", task_type="create_template", system_policy=system,
                               initial_context={}, messages=[{"role": "system", "content": system},
                                                             {"role": "user", "content": context}])
        validation = TemplateValidation(opening_check, playability_check, verify_playability)
        transcript: list[dict[str, Any]] = []
        usage_total = {"prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0}
        attempted_tools = 0

        def stage_tool() -> str:
            return "submit_world_template" if validation.validated_digest else "validate_world_template"

        def prompt() -> AgentPrompt:
            return AgentPrompt.fixed(session.role, context, [native_tool(stage_tool())])

        def record_response(iteration: int, rendered: str, response: dict, usage: dict, metrics: dict) -> None:
            for key in ("prompt_tokens", "completion_tokens"):
                usage_total[key] += int(usage.get(key, 0) or 0)
            cached = provider_cached_tokens(usage)
            if cached is not None:
                usage_total["cached_tokens"] += cached
                usage_total["cache_measured_input_tokens"] = usage_total.get("cache_measured_input_tokens", 0) + int(usage.get("prompt_tokens") or 0)
            transcript.append({"step": "model", "response": response, "usage": usage})

        def record_missing_tool(response: dict, result: dict) -> None:
            transcript.append({"step": "tool", "result": result})
            append_tool_results(session.messages, response, [("", None, result)])

        def handle_json(iteration: int, response: dict) -> None:
            record_missing_tool(response, {"status": "rejected", "failed_check": "tool_required", "message": f"Call {stage_tool()}."})

        def handle_tools(iteration: int, reply: ProviderReply, calls: list[ToolCall]) -> AgentTurn | None:
            nonlocal attempted_tools
            expected = stage_tool()
            schema = native_tool(expected)["function"]["parameters"]
            exchanges = []
            submitted = None
            for name, arguments, native_call in calls:
                attempted_tools += 1
                if submitted is not None:
                    result = {"status": "rejected", "failed_check": "turn_already_submitted"}
                elif attempted_tools > self.max_tool_calls:
                    result = {"status": "rejected", "failed_check": "tool_budget"}
                elif name == "submit_world_template" and expected == "validate_world_template":
                    result = {"status": "rejected", "failed_check": "not_exact_validated_template",
                              "message": "Complete validation in this turn, then submit its digest in the next turn."}
                elif name != expected:
                    result = {"status": "rejected", "failed_check": "tool_name", "message": f"Use {expected} for this stage."}
                elif errors := validate_arguments(schema, arguments):
                    result = {"status": "rejected", "failed_check": "tool_arguments", "errors": errors}
                elif name == "validate_world_template":
                    result = validation.validate(arguments["template"], arguments.get("opening_check"))
                else:
                    result = validation.submit(arguments.get("template"), arguments.get("digest"))
                    if result["status"] == "accepted":
                        submitted = validation.template
                transcript.append({"step": "tool", "name": name, "result": result})
                exchanges.append((name, native_call, result))
            append_tool_results(session.messages, reply.payload, exchanges, assistant_context=reply.assistant_context)
            if submitted is not None:
                return session.finish({"status": "accepted", "template": submitted}, iterations=iteration)
            if attempted_tools >= self.max_tool_calls and iteration < self.max_iterations:
                raise WorldBuilderError("WorldBuilder reached its tool-call limit before submission.",
                                        transcript=transcript, usage=usage_total)
            return None

        def handle_failure(iteration: int, rendered: str, metrics: dict, error: Exception, check: str) -> AgentTurn:
            if check != "context_budget":
                raise error
            raise WorldBuilderError("WorldBuilder brief, tools and latest validation exceed the model context window.",
                                    transcript=transcript, usage=usage_total) from error

        def handle_exhausted(iterations: int) -> AgentTurn:
            raise WorldBuilderError("WorldBuilder reached its iteration limit without an exact validated template.",
                                    transcript=transcript, usage=usage_total)

        turn = AgentEngine(self.provider).run_session(session, self.max_iterations, SessionDriver(
            prompt=prompt, observe_response=record_response, handle_tools=handle_tools, handle_json=handle_json,
            handle_invalid_tools=lambda result: record_missing_tool(session.last_response, result),
            handle_failure=handle_failure, handle_exhausted=handle_exhausted,
        ))
        return WorldBuildDraft(template=turn.result["template"], iterations=turn.iterations, transcript=transcript,
                               usage=usage_total, playability=validation.playability)

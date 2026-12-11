"""Bounded model sessions with JSON results and function calling."""

from __future__ import annotations

import json
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Any

from ..infra.models.budget import ContextBudgetExceeded, RequestBudgetExceeded
from ..infra.models.protocol import ProviderProtocol, ProviderReply, readable_model_response
from ..infra.models.tokens import estimate_tokens
from ..infra.models.tool_protocol import (
    append_tool_results,
    latest_exchange_size,
    parse_tool_batch,
    trim_conversation_messages,
)
from ..infra.models.tool_schema import validate_arguments
from .session import AgentSession, AgentTurn


JSON = dict[str, Any]
ToolCall = tuple[str, JSON, JSON | None]


@dataclass(frozen=True)
class AgentTool:
    name: str
    description: str
    parameters: JSON
    execute: Callable[[JSON], JSON]

    def schema(self) -> JSON:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description, "parameters": self.parameters,
        }}


@dataclass(frozen=True)
class AgentTask:
    system: str
    context: str
    tools: tuple[AgentTool, ...] = ()
    output_schema: JSON = field(default_factory=dict)
    role: str = "agent"
    task_type: str = "task"
    max_iterations: int = 4
    max_tool_calls: int = 8
    prompt_factory: Callable[[str, list[JSON]], AgentPrompt] | None = None
    observe_response: Callable[[int, str, JSON, JSON, JSON], None] | None = None


@dataclass(frozen=True)
class AgentPrompt:
    role: str
    render: Callable[[int], tuple[str, JSON]]
    max_chars: int
    tool_schemas: list[JSON]
    cache_boundary: str | None = None
    metrics: JSON = field(default_factory=dict)

    @classmethod
    def fixed(cls, role: str, context: str, tools: list[JSON]) -> AgentPrompt:
        """Build a request whose context is required in full."""

        def render(max_chars: int) -> tuple[str, JSON]:
            return context, {
                "chars": len(context), "max_chars": max_chars,
                "estimated_tokens": estimate_tokens(context), "max_tokens": None,
                "omitted_required": len(context) > max_chars,
            }

        return cls(role, render, len(context), tools)


@dataclass(frozen=True)
class SessionDriver:
    """Task-specific rendering, tool execution and result handling."""

    prompt: Callable[[], AgentPrompt]
    observe_response: Callable[[int, str, JSON, JSON, JSON], None]
    handle_tools: Callable[[int, ProviderReply, list[ToolCall]], AgentTurn | None]
    handle_json: Callable[[int, JSON], AgentTurn | None]
    handle_invalid_tools: Callable[[JSON], None]
    handle_failure: Callable[[int, str, JSON, Exception, str], AgentTurn]
    handle_exhausted: Callable[[int], AgentTurn]
    request_scope: Callable[[], AbstractContextManager[None]] | None = None


class AgentEngine:
    def __init__(self, provider: Any) -> None:
        self.protocol = ProviderProtocol(provider)

    def run(self, task: AgentTask) -> AgentTurn:
        """Run a standalone task with caller-supplied context and tools."""

        session = AgentSession(
            role=task.role, task_type=task.task_type, system_policy=task.system,
            initial_context={"context": task.context},
            messages=[{"role": "system", "content": task.system}, {"role": "user", "content": ""}],
        )
        tools = {tool.name: tool for tool in task.tools}
        if len(tools) != len(task.tools):
            raise ValueError("Agent tool names must be unique.")
        used = 0
        tool_limit = max(0, task.max_tool_calls)

        def prompt() -> AgentPrompt:
            schemas = [tool.schema() for tool in tools.values()] if used < tool_limit else []
            context = task.context
            if task.output_schema:
                context += "\n\nReturn a JSON object matching this schema:\n" + json.dumps(task.output_schema, ensure_ascii=False)
            if schemas and not self.protocol.accepts_tools():
                context += (
                    '\n\nTo call a function, return {"tool": "name", "arguments": {...}}. Available functions:\n'
                    + json.dumps(schemas, ensure_ascii=False)
                )

            if task.prompt_factory:
                return task.prompt_factory(context, schemas)
            return AgentPrompt.fixed(task.role, context, schemas)

        def rejected(check: str, message: str) -> JSON:
            return {"status": "rejected", "failed_check": check, "message": message}

        def feedback(result: JSON) -> None:
            session.last_result = result
            session.messages.append({"role": "user", "content": json.dumps(result, ensure_ascii=False)})

        def handle_tools(iteration: int, reply: ProviderReply, calls: list[ToolCall]) -> None:
            nonlocal used
            exchanges = []
            for name, arguments, native_call in calls:
                used += 1
                tool = tools.get(name)
                if used > tool_limit:
                    result = rejected("tool_budget", "Submit a JSON result using the evidence already collected.")
                elif tool is None:
                    result = rejected("unknown_tool", f"Tool {name!r} is unavailable.")
                elif errors := validate_arguments(tool.parameters, arguments):
                    result = rejected("tool_arguments", "; ".join(errors))
                else:
                    try:
                        result = tool.execute(arguments)
                    except Exception as exc:
                        result = rejected("tool_error", str(exc))
                exchanges.append((name, native_call, result))
                session.transcript.append({"step": "tool", "name": name, "arguments": arguments, "result": result})
            append_tool_results(session.messages, reply.payload, exchanges, assistant_context=reply.assistant_context)
            session.messages = trim_conversation_messages(session.messages, max_tail=6)

        def handle_json(iteration: int, response: JSON) -> AgentTurn | None:
            if errors := validate_arguments(task.output_schema, response):
                session.messages.append({"role": "assistant", "content": json.dumps(response, ensure_ascii=False)})
                feedback(rejected("output_schema", "; ".join(errors)))
                return None
            return session.finish({"status": "accepted", "output": response}, iterations=iteration)

        def handle_failure(iteration: int, prompt_text: str, metrics: JSON, error: Exception, check: str) -> AgentTurn:
            result = rejected(check, str(error))
            session.transcript.append({"step": "guard" if check != "llm_response" else "llm_error", "result": result})
            return session.finish(result, iterations=iteration - (check != "llm_response"))

        def exhausted(iteration: int) -> AgentTurn:
            result = rejected("budget_exhausted", "The session ended before it received a valid JSON result.")
            return session.finish(result, iterations=iteration)

        return self.run_session(session, max(1, task.max_iterations), SessionDriver(
            prompt, task.observe_response or (lambda *args: None), handle_tools, handle_json, feedback, handle_failure, exhausted,
        ))

    def run_session(self, session: AgentSession, iterations: int, driver: SessionDriver) -> AgentTurn:
        """Drive the same transport, budgeting and response protocol for any task adapter."""

        session.iteration_budget = iterations
        for iteration in range(1, iterations + 1):
            spec = driver.prompt()
            prompt, metrics, request = self._prepare_request(session, spec)
            session.prompt_history.append(prompt)
            session.context_metrics.append(metrics)
            try:
                if (
                    metrics.get("omitted_required")
                    or metrics["chars"] > metrics["max_chars"]
                    or (metrics["max_tokens"] is not None and metrics["estimated_tokens"] > metrics["max_tokens"])
                    or metrics["request_total_tokens_est"] > metrics["context_window_tokens"]
                ):
                    raise ContextBudgetExceeded("The context budget cannot fit the required evidence and completion reserve.")
                scope = driver.request_scope() if driver.request_scope is not None else None
                reply = self.protocol.complete_prepared(request, budget=metrics, request_scope=scope)
            except (ContextBudgetExceeded, RequestBudgetExceeded) as exc:
                check = "context_budget" if isinstance(exc, ContextBudgetExceeded) else "model_request_budget"
                return driver.handle_failure(iteration, prompt, metrics, exc, check)
            except Exception as exc:
                return driver.handle_failure(iteration, prompt, metrics, exc, "llm_response")
            if "messages" in request and not metrics["cache_snapshot_reused"]:
                session.cache_seed_prompt = prompt
                session.cache_seed_tools = request.get("tools")
            readable = readable_model_response(reply.payload)
            session.last_response = readable
            session.transcript.append({"step": "llm", "response": readable})
            driver.observe_response(iteration, prompt, readable, reply.usage, metrics)
            try:
                calls = parse_tool_batch(reply.payload, exchange=iteration)
            except (TypeError, ValueError):
                result = {
                    "status": "rejected", "failed_check": "tool_arguments",
                    "message": "Invalid tool call arguments. Send one registered function with valid JSON arguments.",
                }
                session.last_result = result
                session.transcript.append({"step": "tool_error", "result": result})
                driver.handle_invalid_tools(result)
                continue
            turn = (driver.handle_tools(iteration, reply, calls) if calls
                    else driver.handle_json(iteration, reply.payload))
            if turn is not None:
                return turn
        return driver.handle_exhausted(iterations)

    @staticmethod
    def messages_for_prompt(messages: list[JSON], prompt: str) -> list[JSON]:
        """Replace the user snapshot while preserving the completed exchanges."""

        updated = [dict(message) for message in messages]
        for message in updated:
            if message.get("role") == "user":
                message["content"] = prompt
                break
        else:
            updated.append({"role": "user", "content": prompt})
        return updated

    def _prepare_request(self, session: AgentSession, spec: AgentPrompt) -> tuple[str, JSON, JSON]:
        max_chars = spec.max_chars
        prompt, metrics = spec.render(max_chars)
        messages = self.messages_for_prompt(session.messages, prompt)

        def prepare() -> JSON:
            return self.protocol.prepare(
                role=spec.role, system=session.system_policy, context=prompt,
                messages=messages, tool_schemas=spec.tool_schemas,
            )

        request = prepare()
        budget = self.protocol.budget(request)
        # Preserve the latest complete exchange when fitting the request.
        retained_tail = latest_exchange_size(messages)
        while "messages" in request and len(messages) > 2 + retained_tail and budget["request_total_tokens_est"] > budget["context_window_tokens"]:
            messages = trim_conversation_messages(messages, max_tail=len(messages) - 3)
            request["messages"] = messages
            budget = self.protocol.budget(request)
        while not metrics.get("omitted_required") and budget["request_total_tokens_est"] > budget["context_window_tokens"] and max_chars > 128:
            max_chars = max(128, min(max_chars, len(prompt)) * 3 // 4)
            prompt, metrics = spec.render(max_chars)
            messages = self.messages_for_prompt(messages, prompt)
            request = prepare()
            budget = self.protocol.budget(request)
        metrics.update(budget)
        metrics.update(spec.metrics, history_messages_omitted=len(session.messages) - len(messages), cache_snapshot_reused=False)
        if ("messages" in request and not metrics.get("omitted_required")
                and budget["request_total_tokens_est"] <= budget["context_window_tokens"]):
            cached = self._cacheable_messages(session, request, spec.cache_boundary)
            if cached is not None:
                candidate = {**request, "messages": cached}
                cached_budget = self.protocol.budget(candidate)
                if cached_budget["request_total_tokens_est"] <= cached_budget["context_window_tokens"]:
                    metrics.update(cached_budget, cache_snapshot_reused=True)
                    request = candidate
        return prompt, metrics, request

    @staticmethod
    def _cacheable_messages(session: AgentSession, request: JSON, marker: str | None) -> list[JSON] | None:
        if not marker or not session.cache_seed_prompt or request.get("tools") != session.cache_seed_tools:
            return None
        static, separator, current = request["context"].partition(marker)
        if not separator or static != session.cache_seed_prompt.partition(marker)[0]:
            return None
        system, snapshot, *history = request["messages"]
        return [system, {**snapshot, "content": session.cache_seed_prompt}, *history, {
            "role": "user", "content": "Use the latest task and feedback below.\n" + separator + current,
        }]

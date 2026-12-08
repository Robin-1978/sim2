"""State and diagnostics for a model session, independent of its tools."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class AgentTurn:
    role: str
    task_type: str
    response: dict[str, Any]
    result: dict[str, Any]
    iterations: int
    transcript: list[dict[str, Any]] = field(default_factory=list)
    initial_context: dict[str, Any] = field(default_factory=dict)
    prompt_history: list[str] = field(default_factory=list)
    context_metrics: list[dict[str, Any]] = field(default_factory=list)
    iteration_budget: int | None = None


@dataclass(kw_only=True)
class AgentSession:
    role: str
    task_type: str
    system_policy: str
    initial_context: dict[str, Any]
    messages: list[dict[str, Any]]
    last_response: dict[str, Any] = field(default_factory=dict)
    last_result: dict[str, Any] = field(default_factory=lambda: {"status": "no_result"})
    transcript: list[dict[str, Any]] = field(default_factory=list)
    prompt_history: list[str] = field(default_factory=list)
    context_metrics: list[dict[str, Any]] = field(default_factory=list)
    iteration_budget: int | None = None
    cache_seed_prompt: str = ""
    cache_seed_tools: list[dict[str, Any]] | None = None

    def finish(self, result: dict[str, Any], *, iterations: int, response: dict[str, Any] | None = None) -> AgentTurn:
        """Close the session with ``result``; the response defaults to the last readable one."""

        return AgentTurn(
            self.role, self.task_type, self.last_response if response is None else response,
            result, iterations, self.transcript, self.initial_context, self.prompt_history,
            self.context_metrics, self.iteration_budget,
        )

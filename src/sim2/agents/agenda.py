"""Run a prepared world review with the shared Agent engine."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any, TYPE_CHECKING

from ..world.evolution.model_task import ModelTask
from .engine import AgentEngine
from .session import AgentTurn

if TYPE_CHECKING:
    from ..platform.runtime import Platform


def run_agenda_turn(
    platform: Platform, provider: Any, minute: int, *,
    observe: Callable[[AgentTurn, str], None] | None = None,
) -> dict | None:
    engine = AgentEngine(platform, provider)
    turn: AgentTurn | None = None

    def execute(task: ModelTask) -> dict:
        nonlocal turn
        turn = engine.run_prepared(task)
        return turn.result

    result = None
    try:
        result = platform.review_direction(execute, minute)
        return result
    finally:
        if observe is not None and turn is not None:
            if turn.result["status"] == "accepted":
                status = (result or {}).get("status")
                outcome = {"status": "accepted", "platform_result": result}
                if status == "wait":
                    outcome["status"] = "wait"
                elif status in (None, "invalid_response", "partial_response"):
                    outcome.update(status="rejected", failed_check="platform_review")
                turn = replace(turn, result=outcome)
            observe(turn, turn.role)

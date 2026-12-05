"""Ask frontier Agents for a choice or a grounded proposal and record the result."""
from __future__ import annotations

import json
from typing import Any, Callable

from ...llm.request_budget import model_request


SYSTEM = (
    "你在一款持续演化的奇幻城镇游戏中，扮演给定的人物或世界角色。"
    "从自己的目标、已有承诺和财务出发衡量机会。只使用上下文中可见的事实。"
    "返回一个 JSON 对象。依据给定任务的字段决策，愿意等待时可以明说。"
    "系统会校验并结算所有提议。标题和短文使用简体中文。"
)


def name_of(game, actor: str) -> str:
    return "你" if actor == game.player else game.people.get(actor, {}).get("name", actor)


def request_decision(
    game, role: str, actor: str, task: str, facts: dict,
    validate: Callable[[dict], dict | None],
) -> dict | None:
    provider = game.providers.get(role)
    if provider is None:
        return None
    person = game.people.get(actor, {})
    recent = [{"turn": row["turn"], "kind": row["kind"], "text": row["text"]}
              for row in game.data["history"][-40:] if row["actor"] == actor][-4:]
    context = json.dumps({
        "task": task, "actor": name_of(game, actor), "goal": person.get("ultimate_goal", ""),
        "turn": game.data["turn"], "recent_public_actions": recent, "facts": facts,
    }, ensure_ascii=False)
    try:
        with model_request(game.store, role, "frontier_" + task):
            answer = provider.complete_json(system=SYSTEM, context=context)
        result = validate(answer) if isinstance(answer, dict) else None
        usage = answer.get("_usage", {}) if isinstance(answer, dict) else {}
        fields = [str(key)[:30] for key in answer if not str(key).startswith("_")][:12] if isinstance(answer, dict) else []
        game.audit.append((actor, role, task, SYSTEM, context, result or {"fields": fields},
                           "ok" if result else "invalid", usage))
        if result is not None:
            return result
    except Exception as exc:
        game.audit.append((actor, role, task, SYSTEM, context, {"error": type(exc).__name__}, "error", {}))
    game.emit("agent_retry", f"{name_of(game, actor)}这班的提议没有通过，原有安排继续。", actor=actor, role=role)
    return None


def short_text(value: Any, limit: int = 64) -> str:
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def choose(game, role: str, actor: str, task: str, options: list[str], facts: dict) -> tuple[str, str]:
    if not game.providers.get(role):
        return options[0], ""

    def validate(answer: dict) -> dict | None:
        choice = answer.get("choice")
        if choice in options:
            return {"choice": choice, "text": short_text(answer.get("text"), 48)}
        return None

    result = request_decision(game, role, actor, task,
                              {"options": options, "response": {"choice": "选一个选项", "text": "可选理由，40字以内。"}, **facts},
                              validate)
    if result is not None:
        return result["choice"], result["text"]
    fallback = next((value for value in ("wait", "observe", "rest", "hold", "decline", "reserve") if value in options), options[0])
    return fallback, ""

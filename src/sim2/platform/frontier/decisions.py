"""Ask frontier Agents for a choice or a grounded proposal and record the result."""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from copy import copy
from typing import Any, Callable, NamedTuple

from ...llm.budget import ContextBudgetExceeded
from ...llm.config import provider_session_header
from ...llm.request_budget import ModelRequestBudgetExhausted
from ...world.agent_policies import objective_contract, role_policy_text
from .agent_context import SETTLED_EVENTS, recent_retail, resident_needs


SYSTEM = (
    "Use the supplied snapshot and the response contract. Return one JSON object with exact visible identifiers. "
    "Write the response fields at the top level of that object. Keep the supplied field names. "
    "Platform validates and settles proposals. Refer to actual effects only when supported by a receipt. "
    "Use the supplied world language for prose."
)


class FrontierCall(NamedTuple):
    actor: str
    role: str
    task: str
    system: str
    context: str
    budget: dict
    response: dict
    status: str
    usage: dict


def name_of(game, actor: str) -> str:
    return game.agent_observation.get("player_reference", "you") if actor == game.player else game.people.get(actor, {}).get("name", actor)


def merchant_resident(game, vendor: str) -> str:
    shop = game.data["shops"][vendor]
    return vendor if vendor in game.people else game.data["towns"][shop["town"]]["leader"]


def request_decision(
    game, role: str, actor: str, task: str, facts: dict,
    validate: Callable[[dict], dict | None],
) -> dict | None:
    from ...agent_view.character_view import configured_identity
    from ...agents.protocol import ProviderProtocol

    provider = game.providers.get(role)
    if provider is None:
        return None
    person = game.people.get(actor, {})
    resident_role = role.startswith("agent_")
    system = SYSTEM + "\n" + role_policy_text(game.agent_prompt, role)
    recent = [{"event_id": row["id"], "turn": row["turn"], "kind": row["kind"], "text": row["text"]}
              for row in game.data["history"][-100:] if row["kind"] != "agent_retry" and (
                  row["actor"] == actor if resident_role else
                  row["kind"] in SETTLED_EVENTS or row["role"] in {"director", "god"})][-5:]
    memory = game.data.get("resident_reflections", {}).get(actor, {}).get("lessons", []) if role == "agent_decision" else []
    objective = objective_contract(game.agent_prompt, role, task)
    context = json.dumps({
        "role": role, "task": task, "language": game.locale,
        "actor": name_of(game, actor) if resident_role else role,
        "source_participant": {"id": actor, "name": name_of(game, actor)} if not resident_role else None,
        "goal": person.get("ultimate_goal", "") if resident_role else "",
        **objective,
        "resident_profile": {"id": actor, "occupation": person.get("role", ""), "town": game.resident_town(actor)}
        if resident_role and actor in game.people else None,
        "identity": configured_identity(person) if resident_role else None,
        "goal_tags": person.get("goal_tags", []) if resident_role else [],
        "current_needs": resident_needs(game, actor) if role == "agent_decision" else {},
        "turn": game.data["turn"], "recent_public_actions": recent, "learned_outcomes": memory, "facts": facts,
    }, ensure_ascii=False, separators=(",", ":"))
    protocol = ProviderProtocol(provider)
    request = {"system": system, "context": context}
    budget = protocol.budget(request)
    try:
        answer = protocol.send(request, budget=budget, store=game.store, role=role, task_type="frontier_" + task)
        result = validate(answer) if isinstance(answer, dict) else None
        usage = answer.get("_usage", {}) if isinstance(answer, dict) else {}
        fields = [str(key)[:30] for key in answer if not str(key).startswith("_")][:12] if isinstance(answer, dict) else []
        game.audit.append(FrontierCall(actor, role, task, system, context, budget, result or {"fields": fields},
                                       "ok" if result else "invalid", usage))
        if result is not None:
            return result
    except (ContextBudgetExceeded, ModelRequestBudgetExhausted) as exc:
        status = "context_budget" if isinstance(exc, ContextBudgetExceeded) else "model_request_budget"
        game.audit.append(FrontierCall(actor, role, task, system, context, budget, {"failed_check": status}, status, {}))
    except Exception as exc:
        game.audit.append(FrontierCall(actor, role, task, system, context, budget, {"error": type(exc).__name__}, "error", {}))
    message = game.agent_observation.get("retry_text", "{actor}'s proposal could not be applied. Existing plans continue.")
    game.emit("agent_retry", message.replace("{actor}", name_of(game, actor)), actor=actor, role=role)
    return None


def short_text(value: Any, limit: int = 64) -> str:
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def choose(game, role: str, actor: str, task: str, options: list[str], facts: dict, *,
           on_failure: str | None = None) -> tuple[str, str]:
    if not game.providers.get(role):
        return options[0], ""

    def validate(answer: dict) -> dict | None:
        choice = answer.get("choice")
        if choice in options:
            return {"choice": choice, "text": short_text(answer.get("text"), 48)}
        return None

    result = request_decision(game, role, actor, task,
                              {**facts, "options": options, "response": {"choice": "Exact option key", "text": "Optional reason, up to 48 characters."}},
                              validate)
    if result is not None:
        return result["choice"], result["text"]
    fallback = on_failure or next((value for value in ("wait", "defer", "observe", "rest", "hold", "decline", "reserve")
                                   if value in options), options[0])
    return fallback, ""


def choose_production(game, jobs: list[tuple[str, list[str], dict]]) -> list[str]:
    provider = game.providers.get("agent_decision")
    sessioned = provider_session_header(getattr(provider, "config", None))
    if (len(jobs) < 2 or not provider or sessioned or game.store.connection.in_transaction
            or (game.repo.metadata.get("rules", {}) or {}).get("model_request_budget")):
        return [choose(game, "agent_decision", actor, "production", options, facts)[0]
                for actor, options, facts in jobs]

    def decide(job):
        # The two shops have independent stocks and working cash. Inspect the same
        # world snapshot, then publish events in the usual shop order.
        snapshot = copy(game)
        snapshot.audit, snapshot.events = [], []
        actor, options, facts = job
        choice, _ = choose(snapshot, "agent_decision", actor, "production", options, facts)
        return choice, snapshot.audit, snapshot.events

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(decide, jobs))
    choices = []
    for choice, audit, events in results:
        game.audit.extend(audit)
        game.events.extend(events)
        choices.append(choice)
    return choices


def reflect(game) -> None:
    if not game.providers.get("agent_reflection") or game.data["turn"] % game.cfg["growth_every"]:
        return
    book = game.data.setdefault("resident_reflections", {})
    eligible = {row["actor"]: row for row in game.data["history"][-160:] if row["kind"] in SETTLED_EVENTS
                and row["actor"] in game.people and row["role"] in {"", "agent_decision"}
                and row["id"] > book.get(row["actor"], {}).get("through", 0)}
    if not eligible:
        return
    # One fresh outcome per review. Rotate residents even when a response is rejected.
    actor = min(eligible, key=lambda key: (book.get(key, {}).get("last_review", -1), eligible[key]["id"]))
    first = eligible[actor]
    ledger = book.setdefault(actor, {"through": 0, "lessons": []})
    ledger["last_review"] = game.data["turn"]

    def validate(answer: dict) -> dict | None:
        if answer.get("choice") == "skip":
            return {"choice": "skip"}
        lesson = answer.get("lesson")
        text = " ".join(lesson.split()) if isinstance(lesson, str) else ""
        if answer.get("choice") == "remember" and answer.get("event_id") == first["id"] and 0 < len(text) <= 96:
            return {"choice": "remember", "lesson": text, "event_id": first["id"]}
        return None

    answer = request_decision(game, "agent_reflection", actor, "review_actual_outcome", {
        "outcome": {field: first[field] for field in (
            "id", "turn", "kind", "text", "goods", "inputs_used", "wage_paid", "cash_delta", "inventory_after", "amount"
        ) if field in first},
        "same_shop_sales_since_outcome": recent_retail(game, actor, set(first.get("goods", {})), since=first["turn"],
                                                       after_receipt=first["id"])
        if first["kind"] == "production" else [],
        "previous_lessons": ledger["lessons"],
        "response": {"choice": "remember or skip", "event_id": first["id"],
                     "lesson": "For remember only: one actionable sentence, at most 96 characters. Name when to act and what to do."},
    }, validate)
    if not answer:
        return
    ledger["through"] = first["id"]
    if answer["choice"] == "remember":
        ledger["lessons"] = [*ledger["lessons"][-3:], {"source": first["id"], "lesson": answer["lesson"]}]

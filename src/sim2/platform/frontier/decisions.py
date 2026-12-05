"""Ask frontier Agents for a choice or a grounded proposal and record the result."""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from copy import copy
from typing import Any, Callable

from ...llm.request_budget import model_request


SYSTEM = (
    "只使用本次提供的事实与合法选项。返回任务 response 所示的一个 JSON 对象，使用确切的选项键。"
    "Platform 校验和结算；提议、承诺、抵达、交付和实际使用是不同阶段。标题和短文用简体中文。"
)

ROLE_SYSTEMS = {
    "agent_decision": "以这位居民的身份作决定。先看食物、健康和安全，再看能维持生活的收入、"
                      "已答应的工作与关系，以及自己的技能和长远目标。按当下紧缺程度取舍。"
                      "比较合法选项中的实收报酬、原料成本、风险和交付时间。明确有净收益、原料已备、"
                      "没有冲突的订单通常值得接；若有急事或更重要的承诺，可以说明为什么延后。",
    "agent_reflection": "你回顾一位居民自己的已结算行动。只保留新证据对以后有什么实际帮助。"
                        "学习建议不能授予物品、能力或任务。相同事实只复盘一次，可选择略过。",
    "director": "你负责多个地区的长期发展。先核对上轮项目的真实采用、未兑现承诺和当前瓶颈，再比较可行方向。"
                "优先让已经有人使用的成果接入下一阶段，同时保留发现新机会的空间。选项不成立时延后，立项不是完成。",
    "god": "你把已获支持的方向落实成可进入、可操作、可验证的世界要素。核对地点、工人、原料、资金和到货条件。"
           "先复用存在的地点、人物和规则。只能提出本任务允许的要素，不能声称已生产或已履约。",
    "story": "你依据真实回执串起人物行动和下一个能参与的局面。使用给出的交付者、地点和结果。"
             "同一个事件只形成一个有用的接续。可以选择叙述视角，不能编造付款、信任、失约或世界变化。",
}

RESULT_EVENTS = frozenset({"victory", "observed", "npc_retreat", "commission_complete", "expedition_result",
                           "freight_arrived", "production", "depot_used", "development_complete",
                           "construction_work", "construction_complete"})


def resident_needs(game, actor: str) -> dict:
    data = game.data
    owner = data["actors"].get(actor)
    if owner:
        return {"health": owner["health"], "max_health": 6, "cash": owner["cash"],
                "provisions": {item: owner["stock"].get(item, 0) for item in ("ration", "jerky")},
                "current_trip": owner.get("travel") or owner.get("region"), "equipment_condition": owner["durability"]}
    if shop := data["shops"].get(actor):
        town = data["towns"][shop["town"]]
        return {"business_cash": shop["cash"], "food_available_to_buy": {
            item: sum(store["stock"].get(item, 0) for store in data["shops"].values() if store["town"] == shop["town"])
            for item in ("ration", "jerky", "soup")},
            "local_household_food": town["stock"].get("grain", 0), "households": town["households"],
            "open_customer_orders": sum(row.get("assignee") == actor and row["status"] == "accepted"
                                        for row in data.get("commissions", ()))}
    if actor in game.people and (town := data["towns"].get(game.resident_town(actor))):
        return {"public_cash": town["cash"], "households": town["households"],
                "available_homes": town["homes"] - town["households"], "grain": town["stock"].get("grain", 0),
                "active_construction": town.get("construction", {}).get("project")}
    return {}


def name_of(game, actor: str) -> str:
    return "你" if actor == game.player else game.people.get(actor, {}).get("name", actor)


def merchant_resident(game, vendor: str) -> str:
    shop = game.data["shops"][vendor]
    return vendor if vendor in game.people else game.data["towns"][shop["town"]]["leader"]


def request_decision(
    game, role: str, actor: str, task: str, facts: dict,
    validate: Callable[[dict], dict | None],
) -> dict | None:
    provider = game.providers.get(role)
    if provider is None:
        return None
    person = game.people.get(actor, {})
    resident_role = role.startswith("agent_")
    system = SYSTEM + "\n" + ROLE_SYSTEMS[role]
    recent = [{"event_id": row["id"], "turn": row["turn"], "kind": row["kind"], "text": row["text"]}
              for row in game.data["history"][-100:] if row["kind"] != "agent_retry" and (
                  row["actor"] == actor if resident_role else
                  row["kind"] in RESULT_EVENTS or row["role"] in {"director", "god"})][-5:]
    memory = game.data.get("resident_reflections", {}).get(actor, {}).get("lessons", []) if role == "agent_decision" else []
    context = json.dumps({
        "role": role, "task": task, "actor": name_of(game, actor), "goal": person.get("ultimate_goal", "") if resident_role else "",
        "resident_profile": {"id": actor, "occupation": person.get("role", ""), "town": game.resident_town(actor)}
        if resident_role and actor in game.people else None,
        "current_needs": resident_needs(game, actor) if role == "agent_decision" else {},
        "turn": game.data["turn"], "recent_public_actions": recent, "learned_outcomes": memory, "facts": facts,
    }, ensure_ascii=False, separators=(",", ":"))
    try:
        with model_request(game.store, role, "frontier_" + task):
            answer = provider.complete_json(system=system, context=context)
        result = validate(answer) if isinstance(answer, dict) else None
        usage = answer.get("_usage", {}) if isinstance(answer, dict) else {}
        fields = [str(key)[:30] for key in answer if not str(key).startswith("_")][:12] if isinstance(answer, dict) else []
        game.audit.append((actor, role, task, system, context, result or {"fields": fields},
                           "ok" if result else "invalid", usage))
        if result is not None:
            return result
    except Exception as exc:
        game.audit.append((actor, role, task, system, context, {"error": type(exc).__name__}, "error", {}))
    game.emit("agent_retry", f"{name_of(game, actor)}这班的提议没有通过，原有安排继续。", actor=actor, role=role)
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
                              {**facts, "options": options, "response": {"choice": "确切的选项键", "text": "可选理由，48字以内。"}},
                              validate)
    if result is not None:
        return result["choice"], result["text"]
    fallback = on_failure or next((value for value in ("wait", "defer", "observe", "rest", "hold", "decline", "reserve")
                                   if value in options), options[0])
    return fallback, ""


def choose_production(game, jobs: list[tuple[str, list[str], dict]]) -> list[str]:
    provider = game.providers.get("agent_decision")
    config = getattr(provider, "config", None)
    sessioned = config and (getattr(config, "session_header", None) or "opencode.ai" in getattr(config, "base_url", ""))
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
    eligible = {row["actor"]: row for row in game.data["history"][-160:] if row["kind"] in RESULT_EVENTS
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
        text = short_text(answer.get("lesson"), 72)
        if answer.get("choice") == "remember" and answer.get("event_id") == first["id"] and text:
            return {"choice": "remember", "lesson": text, "event_id": first["id"]}
        return None

    answer = request_decision(game, "agent_reflection", actor, "review_actual_outcome", {
        "outcome": {field: first[field] for field in ("id", "turn", "kind", "text")},
        "previous_lessons": ledger["lessons"],
        "response": {"choice": "remember 或 skip", "event_id": first["id"], "lesson": "仅 remember 填写一条行动参考"},
    }, validate)
    if not answer:
        return
    ledger["through"] = first["id"]
    if answer["choice"] == "remember":
        ledger["lessons"] = [*ledger["lessons"][-3:], {"source": first["id"], "lesson": answer["lesson"]}]

"""Player-facing v1 handlers: read model, commands, dialogue and trades."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from .context import ApiError, JsonResponse, RequestContext


def _player(ctx: RequestContext) -> str:
    return ctx.server.resolve_agent_id(ctx.param("player_id"))


def player_entry(ctx: RequestContext) -> dict[str, Any]:
    return ctx.server.player_entry()


def enter_player(ctx: RequestContext) -> dict[str, Any]:
    return ctx.server.enter_player(dict(ctx.body), token=ctx.token)


def player_view(ctx: RequestContext) -> dict[str, Any] | JsonResponse:
    view = ctx.server.service_call("player_view", _player(ctx))
    if view.get("status") != "ok" or not ctx.query_bool("browser"):
        return view
    view = dict(view)
    ui = view["ui"]
    encoded = json.dumps(ui, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    view["ui_key"] = hashlib.sha256(encoded).hexdigest()
    if ctx.query_value("ui_key") == view["ui_key"]:
        del view["ui"]
    if not ctx.query_bool("ledger"):
        view.pop("recipes", None)
    view["guide_complete"] = not view.get("pursuits") or ctx.query_value("screen") in {"handbook", "holdings"}
    if not view["guide_complete"]:
        guide = view.get("action_guide", {})
        available = {action["ref"] for action in view["actions"]}
        main = view["scene_opportunities"].get("main") or {}
        available.update(f"behavior:{ref}" for ref in main.get("presentation", {}).get("compare", []))
        if guide.get("entries"):
            view["action_guide"] = {**guide, "entries": [entry for entry in guide["entries"] if entry["ref"] in available]}
    return JsonResponse(200, view)


def frontier_view(ctx: RequestContext) -> dict[str, Any]:
    from ...platform.frontier.economy import FrontierConflict

    try:
        return ctx.server.service_call("frontier_view", _player(ctx))
    except FrontierConflict as exc:
        raise ApiError(409, "frontier_conflict", str(exc)) from exc


def frontier_command(ctx: RequestContext) -> dict[str, Any]:
    from ...platform.frontier.economy import FrontierConflict

    try:
        return ctx.server.frontier_command(_player(ctx), ctx.body)
    except FrontierConflict as exc:
        raise ApiError(409, "frontier_conflict", str(exc)) from exc


def queue_frontier_command(ctx: RequestContext) -> JsonResponse:
    instance_id = ctx.session.get("instance_id") if ctx.session.get("role") == "player" else None
    result = ctx.server.frontier_operations.submit(ctx.param("player_id"), ctx.param("operation_id"), ctx.body, instance_id)
    return JsonResponse(202 if result["state"] == "running" else 200, result)


def frontier_operation(ctx: RequestContext) -> dict[str, Any]:
    return ctx.server.frontier_operations.get(ctx.param("player_id"), ctx.param("operation_id"))


def transport_view(ctx: RequestContext) -> dict[str, Any]:
    return ctx.server.service_call("transport_view", _player(ctx))


def transport_command(ctx: RequestContext) -> dict[str, Any]:
    from ...platform.scheduled_transport import TransportConflict

    try:
        return ctx.server.transport_command(_player(ctx), ctx.body)
    except TransportConflict as exc:
        raise ApiError(409, "transport_conflict", str(exc)) from exc


def player_actions(ctx: RequestContext) -> dict[str, Any]:
    player_id = _player(ctx)
    body = {**ctx.body, "player_id": player_id}
    return ctx.server.service_call("player_act", body)


def player_wait(ctx: RequestContext) -> JsonResponse:
    player_id = _player(ctx)
    if ctx.server.runtime_status().get("running"):
        raise ApiError(
            409,
            "runtime_running",
            "The autonomous world is already advancing; pause or stop it before using manual wait.",
            failed_check="runtime_running",
        )
    state = ctx.server.player_state(player_id)
    if not state.get("exists"):
        raise ApiError(404, "player_not_found", f"player does not exist: {player_id}", failed_check="player_id")
    body = ctx.body
    task = ctx.server.tasks.submit(
        player_id,
        minutes=int(body.get("minutes", 1) or 1),
        request_key=body.get("idempotency_key") or "",
        provider=body.get("provider"),
        instance_id=ctx.session.get("instance_id") if ctx.session.get("role") == "player" else ctx.server.instance_id,
    )
    return JsonResponse(202, {"status": "accepted", "task": task})


def player_task(ctx: RequestContext) -> dict[str, Any]:
    task = ctx.server.tasks.get(_player(ctx), ctx.param("task_id"))
    if task is None:
        raise ApiError(404, "task_not_found", "manual task does not exist", failed_check="task_id")
    return {"status": "ok", "task": task}


def player_task_cancel(ctx: RequestContext) -> dict[str, Any]:
    task = ctx.server.tasks.cancel(_player(ctx), ctx.param("task_id"))
    if task is None:
        raise ApiError(404, "task_not_found", "manual task does not exist", failed_check="task_id")
    return {"status": "ok", "task": task}


def dialogue_history(ctx: RequestContext) -> dict[str, Any]:
    return ctx.server.service_call("player_dialogue_history", _player(ctx), ctx.query_value("with"))


def player_dialogue(ctx: RequestContext) -> dict[str, Any]:
    player_id = _player(ctx)
    listener = ctx.server.resolve_agent_id(str(ctx.body.get("listener_id") or "")) or str(ctx.body.get("listener_id") or "")
    result = ctx.server.service_call(
        "dialogue",
        player_id,
        listener,
        str(ctx.body.get("topic") or "general"),
        str(ctx.body.get("message") or ""),
        offline=ctx.body.get("provider") == "offline",
    )
    if result.get("status") == "accepted" and "reply" not in result:
        ctx.server.queue_dialogue_reply(
            player_id,
            provider_name=ctx.body.get("provider"),
            token=ctx.token,
        )
        result = {**result, "reply": {"status": "pending", "message": "NPC 正在回复。"}}
    return result


def player_trades(ctx: RequestContext) -> dict[str, Any]:
    return {
        "status": "ok",
        "offers": ctx.server.trade_offers(
            _player(ctx),
            include_closed=ctx.query_bool("include_closed"),
            token=ctx.token,
        )["offers"],
    }


def player_trade_offer(ctx: RequestContext) -> dict[str, Any]:
    player_id = _player(ctx)
    recipient = ctx.server.resolve_agent_id(str(ctx.body.get("recipient_id") or "")) or str(ctx.body.get("recipient_id") or "")
    return ctx.server.service_call(
        "trade_offer",
        player_id,
        recipient,
        dict(ctx.body.get("give") or {}),
        dict(ctx.body.get("want") or {}),
    )


def player_trade_accept(ctx: RequestContext) -> dict[str, Any]:
    return ctx.server.service_call("trade_accept", _player(ctx), ctx.param("offer_id"))


def player_trade_counter(ctx: RequestContext) -> dict[str, Any]:
    return ctx.server.service_call(
        "trade_counter",
        _player(ctx),
        ctx.param("offer_id"),
        dict(ctx.body.get("give") or {}),
        dict(ctx.body.get("want") or {}),
    )


def player_trade_reject(ctx: RequestContext) -> dict[str, Any]:
    return ctx.server.service_call("trade_reject", _player(ctx), ctx.param("offer_id"))

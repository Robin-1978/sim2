from __future__ import annotations

import json
from typing import Any

_MISSING = object()
_ENVELOPE_FIELDS = {
    "tool", "name", "type", "id", "function", "arguments", "args",
    "parameters", "params", "input", "meta", "metadata", "content", "reasoning_content",
}


def parse_tool_call(response: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    """Normalize JSON and OpenAI tool-call shapes into one call."""

    candidate: Any = response.get("tool_call")
    if candidate is None:
        candidate = response.get("function_call")
    if candidate is None and response.get("tool_calls"):
        candidate = response["tool_calls"][0]
    # Several OpenAI-compatible free models use the Anthropic/SDK-style
    # ``tool_uses`` envelope in JSON mode even when native tools were not
    # negotiated.  Treat it as a prompt-level call; the Engine will append
    # the result as ordinary ReAct context and will not fabricate a native
    # provider correlation id.
    if candidate is None and response.get("tool_uses"):
        candidate = response["tool_uses"][0]
    if candidate is None and response.get("type") == "tool_call":
        candidate = response
    # Longcat and a few other compatible endpoints flatten a call as
    # ``{"tool": "name", "parameters": {...}}``.  This is still a tool
    # request, not a world Intent; normalize it before the role and Platform
    # validation layers see it.
    if candidate is None and isinstance(response.get("tool"), str):
        candidate = response
    # Some OpenAI-compatible gateways flatten one function call to
    # ``{"name": ..., "arguments": {...}}``.  Accept that wire shape at the
    # protocol boundary; the role and schema checks still happen below.
    if candidate is None and isinstance(response.get("name"), str) and "arguments" in response:
        candidate = response
    if isinstance(candidate, list):
        candidate = candidate[0] if candidate else None
    if not isinstance(candidate, dict):
        return None
    function = candidate.get("function") if isinstance(candidate.get("function"), dict) else candidate
    explicit_tool = function is candidate and isinstance(candidate.get("tool"), str)
    name = candidate["tool"] if explicit_tool else (
        function.get("name") or candidate.get("name") or candidate.get("tool") or candidate.get("function")
    )
    envelope = _ENVELOPE_FIELDS - {"name"} if explicit_tool else _ENVELOPE_FIELDS
    siblings = {key: value for key, value in candidate.items()
                if key not in envelope and not key.startswith("_")}

    # A flat tool call can have real inputs named "name" and "parameters".
    # A lone parameters object is the older wrapped-arguments convention.
    arguments = next((obj[key] for obj in (function, candidate) for key in ("arguments", "args")
                      if key in obj), _MISSING)
    if arguments is _MISSING:
        if explicit_tool and siblings and "parameters" in candidate:
            arguments = {**siblings, "parameters": candidate["parameters"]}
        else:
            arguments = next((candidate[key] for key in ("parameters", "params", "input") if key in candidate), siblings)
    if not isinstance(name, str) or not name:
        return None
    if isinstance(arguments, str):
        arguments = json.loads(arguments or "{}")
    if not isinstance(arguments, dict):
        raise ValueError("tool arguments must be an object")
    return name, arguments


def parse_tool_batch(
    response: dict[str, Any], *, exchange: int
) -> list[tuple[str, dict[str, Any], dict[str, Any] | None]]:
    """Parse the entire reply before any call can have side effects."""

    native_calls = response.get("tool_calls")
    if not native_calls:
        # JSON-only providers may use the SDK-style array without native
        # correlation IDs. Parse all entries before executing any of them.
        uses = response.get("tool_uses")
        if uses and "tool_call" not in response and "function_call" not in response:
            if not isinstance(uses, list):
                raise ValueError("tool_uses must be an array")
            calls = []
            for item in uses:
                call = parse_tool_call({"tool_call": item})
                if call is None:
                    raise ValueError("each tool use must have a name")
                calls.append((call[0], call[1], None))
            return calls
        call = parse_tool_call(response)
        return [(call[0], call[1], None)] if call else []
    if not isinstance(native_calls, list):
        raise ValueError("tool_calls must be an array")
    calls = []
    ids: set[str] = set()
    for index, native_call in enumerate(native_calls):
        if not isinstance(native_call, dict):
            raise ValueError("each native tool call must be an object")
        parsed = parse_tool_call({"tool_calls": [native_call]})
        if parsed is None:
            raise ValueError("each native tool call must have a name")
        call_id = str(native_call.get("id") or "").strip() or f"platform-tool-{exchange}-{index}"
        if call_id in ids:
            raise ValueError("native tool call IDs must be unique within a reply")
        ids.add(call_id)
        name, arguments = parsed
        function = native_call.get("function")
        wire_arguments = function.get("arguments") if isinstance(function, dict) else None
        if not isinstance(wire_arguments, str) or not wire_arguments:
            wire_arguments = json.dumps(arguments, ensure_ascii=False)
        calls.append((name, arguments, {
            "id": call_id, "type": "function",
            "function": {"name": name, "arguments": wire_arguments},
        }))
    return calls


def append_tool_results(
    messages: list[dict[str, Any]],
    response: dict[str, Any],
    exchanges: list[tuple[str, dict[str, Any] | None, dict[str, Any]]],
    *,
    assistant_context: dict[str, Any] | None = None,
) -> None:
    """Keep all declared native calls paired with their results."""

    assistant = {**(assistant_context or {}), "role": "assistant"}
    if exchanges and exchanges[0][1] is not None:
        messages.append({**assistant, "tool_calls": [call for _, call, _ in exchanges]})
        for _, call, result in exchanges:
            messages.append({
                "role": "tool", "tool_call_id": call["id"],
                "content": json.dumps(result, ensure_ascii=False),
            })
    else:
        messages.append({**assistant, "content": json.dumps(response, ensure_ascii=False)})
        for _, _, result in exchanges:
            messages.append({"role": "user", "content": "Tool results: " + json.dumps(result, ensure_ascii=False)})


def latest_exchange_size(messages: list[dict[str, Any]]) -> int:
    for index in range(len(messages) - 1, 1, -1):
        if messages[index].get("role") == "assistant":
            return len(messages) - index
    return 0


def trim_conversation_messages(messages: list[dict[str, Any]], *, max_tail: int = 6) -> list[dict[str, Any]]:
    """Remove old exchanges while keeping the latest tool group intact."""

    limit = max(latest_exchange_size(messages), int(max_tail), 0)
    if len(messages) <= 2 + limit:
        return list(messages)
    # Both native and prompt-level exchanges start with an assistant message.
    # Prompt-level results have the user role and must stay with that message.
    start = len(messages) - limit
    while start < len(messages) and messages[start].get("role") != "assistant":
        start += 1
    return messages[:2] + messages[start:]

"""Director envelope parsing and sanitized provider diagnostics."""

from __future__ import annotations

import json
import re
from typing import Any

from ..llm.adapters import ModelProtocolError
from .protocol import ProviderProtocol
from .tool_protocol import parse_tool_batch


def response_usage(response: Any) -> dict:
    return response.get("_usage", {}) if isinstance(response, dict) else {}


def director_protocol_diagnostic(response: Any, stage: str, code: str) -> dict:
    """Describe the shape only. Preserve no raw response, argument values or reasoning."""
    known = {"changes", "wait", "submit_review", "review_history", "tool_calls", "tool_uses",
             "tool_call", "function_call", "tool", "function", "name", "arguments", "args", "parameters",
             "subject", "event_type", "intent_type", "reason"}
    if not isinstance(response, dict):
        return {"stage": stage, "code": code, "response_type": type(response).__name__}
    calls = response.get("tool_calls") or response.get("tool_uses") or [
        response.get("tool_call") or response.get("function_call") or response]
    shapes = []
    for item in calls[:6] if isinstance(calls, list) else [calls]:
        if not isinstance(item, dict):
            shapes.append({"type": type(item).__name__})
            continue
        fn = item["function"] if isinstance(item.get("function"), dict) else item
        name = fn.get("name") or item.get("tool")
        args = next((obj[key] for obj in (fn, item) for key in ("arguments", "args", "parameters") if key in obj), None)
        shape = {"tool": name if isinstance(name, str) and name in known else "unknown",
                 "arguments_type": type(args).__name__}
        if isinstance(args, dict):
            shape["argument_keys"] = sorted(known.intersection(args))
        shapes.append(shape)
    return {"stage": stage, "code": code, "fields": sorted(known.intersection(response)), "calls": shapes}


def parse_director_response(response: Any, stage: str) -> tuple[dict | None, list, dict | None]:
    def submission(payload: Any) -> bool:
        return isinstance(payload, dict) and (
            isinstance(payload.get("changes"), list) and "wait" not in payload
            or "changes" not in payload and isinstance(payload.get("wait"), str))

    if isinstance(response, dict):
        try:
            calls = parse_tool_batch(response, exchange=1)
        except json.JSONDecodeError:
            return None, [], director_protocol_diagnostic(response, stage, "invalid_argument_json")
        except (TypeError, ValueError, KeyError) as exc:
            code = "duplicate_call_id" if "unique" in str(exc) else "invalid_tool_envelope"
            return None, [], director_protocol_diagnostic(response, stage, code)
        if len(calls) == 1 and calls[0][0] == "submit_review" and submission(calls[0][1]):
            return {**calls[0][1], "_usage": response_usage(response)}, [], None
        if len(calls) == 1 and calls[0][0] == "wait" and isinstance(calls[0][1].get("reason"), str):
            return {"wait": calls[0][1]["reason"], "_usage": response_usage(response)}, [], None
        if not calls:
            if response.get("intent_type") == "wait" and isinstance(response.get("reason"), str):
                return {"wait": response["reason"], "_usage": response_usage(response)}, [], None
            for payload in (response, response.get("submit_review")):
                if submission(payload):
                    return {**payload, "_usage": response_usage(response)}, [], None
        if stage == "initial" and any(name == "review_history" for name, _, _ in calls):
            return None, calls, None
    return None, [], director_protocol_diagnostic(response, stage, "invalid_submission")


def complete_director_request(protocol: ProviderProtocol, request: dict, stage: str, **scope: Any) -> tuple[dict | None, list, dict | None, dict]:
    try:
        raw = protocol.send(request, **scope)
    except ModelProtocolError as exc:
        diagnostic = {"stage": stage, "code": "provider_protocol"}
        match = re.search(r"finish_reason=(stop|length|tool_calls|content_filter|unknown)\)", str(exc))
        if match:
            diagnostic["finish_reason"] = match[1]
        return None, [], diagnostic, exc.usage
    answer, calls, diagnostic = parse_director_response(raw, stage)
    return answer, calls, diagnostic, response_usage(raw)

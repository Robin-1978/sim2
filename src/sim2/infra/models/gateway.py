from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import uuid4

import httpx

from .config import DEFAULT_MAX_AGENT_ITERATIONS, DEFAULT_MAX_COMPLETION_TOKENS, DEFAULT_MAX_READ_TOOL_CALLS, LLMConfig, ProviderConfig, provider_session_header
from .adapters import ModelProtocolError, resolve_adapter
from .budget import ContextBudgetExceeded, request_metrics
from .request_budget import charge_gateway_attempt


class LLMProvider(Protocol):
    def complete_json(self, *, system: str, context: str, tools: list[dict[str, Any]] | None = None, messages: list[dict[str, Any]] | None = None) -> dict[str, Any]: ...


def _json_from_text(text: str) -> dict[str, Any]:
    text = text.strip()
    # Models without JSON response_format support may return the unambiguous
    # terminal choice as a bare word. Do not guess any other prose; ``wait``
    # is the only side-effect-free intent and is safe to normalize here.
    if text.casefold().rstrip(".") == "wait":
        return {"intent_type": "wait", "reason": "No world change is needed now."}
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        value = json.loads(text)
    except json.JSONDecodeError as original:
        # Some reasoning models wrap the JSON object in a short preamble or
        # trailing sentence. Recover only a complete object; never guess keys.
        decoder = json.JSONDecoder()
        value = None
        for index, char in enumerate(text):
            if char != "{":
                continue
            try:
                candidate, _ = decoder.raw_decode(text[index:])
            except json.JSONDecodeError:
                continue
            if isinstance(candidate, dict):
                value = candidate
                break
        if value is None:
            preview = " ".join(text.split())[:180]
            raise ModelProtocolError(f"model returned unstructured content: {preview!r}") from original
    if not isinstance(value, dict):
        raise ValueError("LLM response must be a JSON object")
    return value


def _prompt_tool_fallback(payload: dict[str, Any]) -> dict[str, Any]:
    """Replay native exchanges as text for endpoints that rejected native tools."""

    fallback = {key: value for key, value in payload.items() if key not in {"tools", "tool_choice", "parallel_tool_calls"}}
    messages = []
    for message in payload["messages"]:
        role = message["role"]
        if role == "assistant" and message.get("tool_calls"):
            content = {"tool_calls": message["tool_calls"]}
            if message.get("content"):
                content["content"] = message["content"]
            messages.append({"role": "assistant", "content": json.dumps(content, ensure_ascii=False)})
        elif role == "tool":
            messages.append({
                "role": "user",
                "content": f"Tool result for {message['tool_call_id']}: {message['content']}",
            })
        else:
            messages.append({key: value for key, value in message.items() if key != "reasoning_content"})
    fallback["messages"] = messages
    return fallback


@dataclass
class OpenAICompatibleProvider:
    config: ProviderConfig
    max_completion_tokens: int = DEFAULT_MAX_COMPLETION_TOKENS
    max_agent_iterations: int = DEFAULT_MAX_AGENT_ITERATIONS
    max_read_tool_calls: int = DEFAULT_MAX_READ_TOOL_CALLS
    session_id: str = ""
    _cooldown_until: float = 0.0
    max_tool_calls: int | None = None

    def __post_init__(self) -> None:
        self.adapter = resolve_adapter(self.config.provider_type, self.config.base_url, self.config.model, self.config.adapter)

    @property
    def cooldown_remaining(self) -> float:
        """Seconds until this provider may issue another request."""

        return max(0.0, self._cooldown_until - time.monotonic())

    def _post(self, url: str, *, headers: dict[str, str], payload: dict[str, Any]) -> httpx.Response:
        """Perform a bounded retry for transport and transient upstream errors."""

        retry_statuses = {408, 425, 429, 500, 502, 503, 504}
        remaining = self.cooldown_remaining
        if remaining > 0:
            raise RuntimeError(f"LLM provider cooldown active; retry after {remaining:.1f}s")
        attempts = max(0, int(self.config.max_retries))
        for attempt in range(attempts + 1):
            charge_gateway_attempt()
            try:
                response = httpx.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=self.config.timeout_seconds,
                    proxy=self.config.proxy,
                    trust_env=False,
                )
            except httpx.RequestError:
                if attempt >= attempts:
                    self._cooldown_until = time.monotonic() + min(30.0, max(1.0, self.config.retry_backoff_seconds * (2 ** attempt)))
                    raise
                delay = min(8.0, self.config.retry_backoff_seconds * (2 ** attempt))
                if delay:
                    time.sleep(delay)
                continue
            if response.status_code not in retry_statuses or attempt >= attempts:
                if response.status_code in retry_statuses:
                    retry_after = response.headers.get("retry-after", "")
                    try:
                        server_delay = max(0.0, float(retry_after))
                    except ValueError:
                        server_delay = 0.0
                    self._cooldown_until = time.monotonic() + min(30.0, max(server_delay, self.config.retry_backoff_seconds * (2 ** attempt), 1.0))
                return response
            retry_after = response.headers.get("retry-after", "")
            try:
                server_delay = max(0.0, float(retry_after))
            except ValueError:
                server_delay = 0.0
            delay = min(30.0, max(server_delay, self.config.retry_backoff_seconds * (2 ** attempt)))
            if delay:
                time.sleep(delay)
        raise RuntimeError("LLM request retry loop ended unexpectedly")

    def _completion_payload(self, *, system: str, context: str, tools: list[dict[str, Any]] | None = None, messages: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        payload = {
            "model": self.config.model,
            "messages": messages or [
                {"role": "system", "content": system},
                {"role": "user", "content": context},
            ],
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
        }
        # OpenAI-compatible providers generally accept ``max_tokens``.  Keep
        # the default deliberately small: a bounded Agent turn should emit a
        # tool call or one concise Intent, not an unbounded reasoning essay.
        # An explicitly configured extra_body value wins for providers that
        # require ``max_completion_tokens`` or another naming convention.
        payload["max_tokens"] = int(self.max_completion_tokens)
        # Extra provider options may tune output limits, but the runtime owns
        # the messages and tools that were budgeted and authorized for a turn.
        payload.update({key: value for key, value in (self.config.extra_body or {}).items() if key not in {"messages", "tools", "tool_choice"}})
        if "max_completion_tokens" in payload:
            payload.pop("max_tokens", None)
        if tools and self.adapter.native_tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        return self.adapter.prepare_payload(payload)

    def _payload_budget(self, payload: dict[str, Any]) -> dict[str, int]:
        output = payload.get("max_completion_tokens", payload.get("max_tokens"))
        response_format = payload.get("response_format") or {}
        return request_metrics(
            payload["messages"], payload.get("tools"), window=self.config.context_window_tokens,
            completion=int(output) if output is not None else self.max_completion_tokens,
            response_schema=response_format.get("json_schema") if isinstance(response_format, dict) else None,
        )

    def completion_budget(self, **kwargs: Any) -> dict[str, int]:
        return self._payload_budget(self._completion_payload(**kwargs))

    def complete_json(self, *, system: str, context: str, tools: list[dict[str, Any]] | None = None, messages: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        started = time.perf_counter()

        def with_latency(value: dict[str, Any]) -> dict[str, Any]:
            usage = dict(value.get("_usage") or {})
            usage["request_latency_ms"] = round((time.perf_counter() - started) * 1000.0, 1)
            value["_usage"] = usage
            return value

        payload = self._completion_payload(system=system, context=context, tools=tools, messages=messages)
        budget = self._payload_budget(payload)
        if budget["request_total_tokens_est"] > budget["context_window_tokens"]:
            raise ContextBudgetExceeded("The model request exceeds the configured context window.")
        headers = {"content-type": "application/json"}
        if not self.session_id:
            self.session_id = str(uuid4())
        session_header = provider_session_header(self.config)
        if session_header:
            headers[session_header] = self.session_id
        if self.config.api_key_env:
            api_key = os.environ.get(self.config.api_key_env)
            if not api_key:
                raise RuntimeError(f"Required API key environment variable is not set: {self.config.api_key_env}")
            headers["authorization"] = f"Bearer {api_key}"
        url = f"{self.config.base_url}/chat/completions"
        response = self._post(url, headers=headers, payload=payload)
        # Some local OpenAI-compatible servers accept JSON mode but reject the
        # optional native tools fields.  Retry the same read-only completion
        # without those hints; the prompt-level tool envelope remains usable.
        if response.status_code in {400, 422} and payload.get("tools"):
            payload = _prompt_tool_fallback(payload)
            if self._payload_budget(payload)["request_total_tokens_est"] > self.config.context_window_tokens:
                raise ContextBudgetExceeded("The tool fallback exceeds the configured context window.")
            response = self._post(url, headers=headers, payload=payload)
        if response.status_code in {400, 422} and "response_format" in payload:
            payload = {key: value for key, value in payload.items() if key != "response_format"}
            response = self._post(url, headers=headers, payload=payload)
        for protocol_attempt in range(2):
            try:
                response.raise_for_status()
                data = response.json()
                message = data["choices"][0]["message"]
                usage = data.get("usage") if isinstance(data.get("usage"), dict) else None
                finish_reason = str((data.get("choices") or [{}])[0].get("finish_reason") or "unknown")
                # Native tool calls are normalized to the same compact envelope used
                # by local llama.cpp models that return a JSON object in content.
                if message.get("tool_calls"):
                    result = self.adapter.normalize_response({"tool_calls": message["tool_calls"]})
                elif message.get("function_call"):
                    result = self.adapter.normalize_response({"function_call": message["function_call"]})
                else:
                    content = message.get("content") or ""
                    if not isinstance(content, str) or not content.strip():
                        raise ModelProtocolError(
                            f"model returned no content or tool call (finish_reason={finish_reason})",
                            usage=usage,
                        )
                    result = self.adapter.normalize_response(_json_from_text(content))
                    if "tool_calls" in result:
                        result["tool_uses"] = result.pop("tool_calls")
                result.pop("_assistant_context", None)
                if message.get("tool_calls"):
                    if assistant_context := self.adapter.assistant_context(message, payload):
                        result["_assistant_context"] = assistant_context
                result["_usage"] = usage or {}
                return with_latency(result)
            except httpx.HTTPStatusError as exc:
                detail = response.text[:800].replace("authorization", "auth")
                raise RuntimeError(f"LLM HTTP {response.status_code}: {detail}") from exc
            except (KeyError, TypeError, ValueError, json.JSONDecodeError, ModelProtocolError) as exc:
                if protocol_attempt >= 1:
                    if isinstance(exc, ModelProtocolError) and not exc.usage:
                        try:
                            error_data = response.json()
                            error_usage = error_data.get("usage") if isinstance(error_data.get("usage"), dict) else {}
                        except (TypeError, ValueError, json.JSONDecodeError):
                            error_usage = {}
                        exc.usage.update(error_usage or {})
                        exc.usage["request_latency_ms"] = round((time.perf_counter() - started) * 1000.0, 1)
                    raise
                response = self._post(url, headers=headers, payload=payload)
        raise ModelProtocolError("model response normalization failed")


class LLMRouter:
    def __init__(self, config: LLMConfig):
        self.config = config
        self.providers = {
            name: OpenAICompatibleProvider(provider_config)
            for name, provider_config in config.providers.items()
        }
        self._role_providers: dict[str, LLMProvider] = {}

    @classmethod
    def from_default_config(cls) -> "LLMRouter":
        return cls(LLMConfig.load())

    def provider_for_role(self, role: str) -> LLMProvider:
        role_key = str(role)
        cached = self._role_providers.get(role_key)
        if cached is not None:
            return cached
        provider_name = self.config.provider_name_for(role)
        provider = self.new_provider_for_name(provider_name, role=role)
        self._role_providers[role_key] = provider
        return provider

    def provider_for_name(self, name: str) -> LLMProvider:
        """Return the configured provider instance for an explicit override."""

        try:
            return self.providers[name]
        except KeyError as exc:
            raise ValueError(f"Unknown LLM provider: {name}") from exc

    def new_provider_for_name(
        self,
        name: str,
        model: str | None = None,
        *,
        max_completion_tokens: int | None = None,
        role: str | None = None,
    ) -> LLMProvider:
        """Create an isolated provider session for a shared role override."""

        try:
            configured = self.config.providers[name]
            config_overrides: dict[str, Any] = {}
            if model:
                config_overrides["model"] = str(model)
            if config_overrides:
                configured = ProviderConfig(**{**configured.__dict__, **config_overrides})
            role_config = self.config.role_for(role) if role is not None else self.config.role_for("")
            completion_limit = (
                max(128, min(8192, int(max_completion_tokens)))
                if max_completion_tokens is not None else role_config.max_completion_tokens
            )
            return OpenAICompatibleProvider(
                configured,
                max_completion_tokens=completion_limit,
                max_agent_iterations=role_config.max_agent_iterations,
                max_read_tool_calls=role_config.max_read_tool_calls,
                max_tool_calls=role_config.max_tool_calls,
            )
        except KeyError as exc:
            raise ValueError(f"Unknown LLM provider: {name}") from exc

    def complete_json(self, *, role: str, system: str, context: str, tools: list[dict[str, Any]] | None = None, messages: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        return self.provider_for_role(role).complete_json(system=system, context=context, tools=tools, messages=messages)

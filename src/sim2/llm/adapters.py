from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


class ModelProtocolError(ValueError):
    """The provider returned neither a usable tool call nor JSON content."""

    def __init__(self, message: str, *, usage: dict[str, Any] | None = None):
        super().__init__(message)
        self.usage = dict(usage or {})


@dataclass(frozen=True)
class ModelAdapter:
    name: str = "openai_compatible"
    native_tools: bool = True
    json_mode: bool = True

    def prepare_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        return payload

    def normalize_response(self, response: dict[str, Any]) -> dict[str, Any]:
        """Normalize provider-specific response envelopes at the adapter boundary."""

        return response

    def assistant_context(self, message: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        content = message.get("content")
        return {"content": content} if isinstance(content, str) else {}


@dataclass(frozen=True)
class DeepSeekAdapter(ModelAdapter):
    name: str = "deepseek"

    def prepare_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        prepared = dict(payload)
        # DeepSeek documents this field for non-thinking tool calls. It keeps
        # the reasoning channel from replacing the structured tool response.
        prepared.setdefault("thinking", {"type": "disabled"})
        if prepared["thinking"] == {"type": "enabled"}:
            prepared.pop("tool_choice", None)
        # Tool calls already carry their own JSON Schema. DeepSeek's JSON mode
        # additionally requires the prompt to contain the word JSON, while
        # the documented tool-call flow omits response_format entirely.
        if prepared.get("tools"):
            prepared.pop("response_format", None)
        else:
            prepared["response_format"] = {"type": "json_object"}
        messages = list(prepared.get("messages") or [])
        if not any("json" in str(item.get("content", "")).casefold() for item in messages):
            for index, message in enumerate(messages):
                if message.get("role") in {"system", "user"}:
                    messages[index] = {
                        **message, "content": f"{message.get('content', '')}\nReturn one valid JSON object when responding without a tool call.",
                    }
                    prepared["messages"] = messages
                    break
        return prepared

    def assistant_context(self, message: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        context = super().assistant_context(message, payload)
        reasoning = message.get("reasoning_content")
        if payload.get("tools") and payload.get("thinking") == {"type": "enabled"} and isinstance(reasoning, str):
            context["reasoning_content"] = reasoning
        return context


@dataclass(frozen=True)
class IcemanAdapter(ModelAdapter):
    """Iceman accepts native tools but rejects OpenAI JSON response_format."""

    name: str = "iceman"

    def prepare_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        prepared = dict(payload)
        prepared.pop("response_format", None)
        if prepared.get("tools"):
            # Iceman occasionally emits plain prose when tool use is optional.
            # A required call is safe because every role exposes the side
            # effect-free wait tool and keeps the protocol bounded.
            prepared["tool_choice"] = "required"
        return prepared


@dataclass(frozen=True)
class LongCatAdapter(ModelAdapter):
    """Normalize LongCat's bare ``{function_name: arguments}`` envelope.

    LongCat may return a function-shaped JSON object without the OpenAI
    ``tool_calls`` wrapper. This is transport normalization, not Agent logic:
    after this method the Agent sees the same intent JSON as every provider.
    Read-only tools are deliberately excluded; only final intent names are
    unwrapped here.
    """

    name: str = "longcat"

    def normalize_response(self, response: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(response, dict) or response.get("intent_type"):
            return response
        aliases = {
            "request_behavior": "select_behavior",
            "select_behavior": "select_behavior",
            "wait": "wait",
            "send_message": "send_message",
            "create_trade_offer": "create_trade_offer",
            "accept_trade_offer": "accept_trade_offer",
            "counter_trade_offer": "counter_trade_offer",
            "reject_trade_offer": "reject_trade_offer",
            "record_experience": "record_experience",
            "update_capability": "update_capability",
            "update_belief": "update_belief",
            "update_goal": "update_goal",
            "propose_behavior": "propose_behavior",
            "propose_institution": "propose_institution",
            "record_world_progress": "record_world_progress",
            "propose_entity": "propose_entity",
            "propose_definition": "propose_definition",
            "propose_world_change": "propose_world_change",
            "approve_institution": "approve_institution",
            "revise_institution": "revise_institution",
            "propose_story_beat": "propose_story_beat",
            "submit_world_template": "submit_world_template",
        }
        for wrapper, intent_type in aliases.items():
            inner = response.get(wrapper)
            if isinstance(inner, dict):
                normalized = dict(inner)
                normalized.setdefault("intent_type", intent_type)
                return normalized
        return response


@dataclass(frozen=True)
class BeamAdapter(ModelAdapter):
    """Normalize Beam's occasional non-canonical JSON object shape.

    Beam sometimes returns keys with trailing whitespace and serializes nested
    objects/lists as dotted paths such as ``parameters.item_id`` or
    ``effects.0``.  This adapter only repairs that wire representation; it
    does not invent missing values or relax the canonical definition schema.
    Platform validation still decides whether the repaired proposal is valid.
    """

    name: str = "beam"

    @classmethod
    def _clean(cls, value: Any) -> Any:
        if isinstance(value, dict):
            cleaned = {str(key).strip(): cls._clean(item) for key, item in value.items()}
            return cls._expand_dotted(cleaned)
        if isinstance(value, list):
            return [cls._clean(item) for item in value if item is not None]
        return value

    @classmethod
    def _expand_dotted(cls, value: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = {}

        def assign(container: Any, parts: list[str], item: Any) -> None:
            head = parts[0]
            if isinstance(container, list):
                index = int(head)
                while len(container) <= index:
                    container.append(None)
                if len(parts) == 1:
                    container[index] = item
                    return
                child = container[index]
                if not isinstance(child, (dict, list)):
                    child = [] if parts[1].isdigit() else {}
                    container[index] = child
                assign(child, parts[1:], item)
                return
            if len(parts) == 1:
                container[head] = item
                return
            child = container.get(head)
            if not isinstance(child, (dict, list)):
                child = [] if parts[1].isdigit() else {}
                container[head] = child
            assign(child, parts[1:], item)

        for key, item in value.items():
            if item is None:
                continue
            assign(result, key.split("."), item) if "." in key else result.__setitem__(key, item)
        return result

    @staticmethod
    def _normalize_definition_payload(value: dict[str, Any]) -> dict[str, Any]:
        """Repair Beam's common list/alias spelling at the provider boundary.

        These are wire-shape repairs only: the adapter does not create missing
        effects, names, resources or outcomes.  The canonical compiler still
        decides whether the resulting declarative definition is valid.
        """

        payload = dict(value)
        definition = payload.get("definition")
        if not isinstance(definition, dict) or str(payload.get("definition_type") or "").casefold() != "action":
            return payload
        definition = dict(definition)
        parameters = definition.get("parameters")
        if isinstance(parameters, list):
            flattened: dict[str, Any] = {}
            for item in parameters:
                if not isinstance(item, dict):
                    continue
                if item.get("name") and item.get("type"):
                    flattened[str(item["name"])] = item["type"]
                else:
                    for key, item_value in item.items():
                        if key not in {"name", "type", "description", "required"}:
                            flattened[str(key)] = item_value
            definition["parameters"] = flattened
        if "duration_minutes" in definition and "duration" not in definition:
            definition["duration"] = {"minutes": definition.pop("duration_minutes")}
        if "entry_conditions" in definition and "preconditions" not in definition:
            definition["preconditions"] = definition.pop("entry_conditions")
        payload["definition"] = definition
        return payload

    def normalize_response(self, response: dict[str, Any]) -> dict[str, Any]:
        normalized = self._clean(response)
        for call in normalized.get("tool_calls", []) if isinstance(normalized, dict) else []:
            function = call.get("function") if isinstance(call, dict) and isinstance(call.get("function"), dict) else call
            if not isinstance(function, dict) or not isinstance(function.get("arguments"), str):
                continue
            try:
                arguments = json.loads(function["arguments"])
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            arguments = self._clean(arguments)
            if isinstance(arguments, dict) and str(function.get("name") or "") == "propose_definition":
                arguments = self._normalize_definition_payload(arguments)
            function["arguments"] = arguments
        # Beam occasionally uses the recipe field name for an Action's fixed
        # duration. Convert it only inside an Action definition; recipes keep
        # their canonical duration_minutes field.
        definition = normalized.get("definition") if isinstance(normalized, dict) else None
        if (
            isinstance(normalized, dict)
            and str(normalized.get("definition_type") or "").casefold() == "action"
            and isinstance(definition, dict)
            and "duration_minutes" in definition
            and "duration" not in definition
        ):
            definition["duration"] = {"minutes": definition.pop("duration_minutes")}
        return self._normalize_definition_payload(normalized)


def resolve_adapter(provider_type: str, base_url: str, model: str, hint: str | None = None) -> ModelAdapter:
    key = str(hint or "").casefold()
    if key in {"deepseek", "deepseek_chat"} or "deepseek" in str(model).casefold():
        return DeepSeekAdapter()
    if key in {"iceman", "iceman_chat"} or "iceman" in str(model).casefold():
        return IcemanAdapter()
    if key in {"longcat", "longcat_chat"} or "longcat" in str(model).casefold():
        return LongCatAdapter()
    if key in {"beam", "beam_chat"} or "beam" in str(model).casefold():
        return BeamAdapter()
    return ModelAdapter()

"""Configuration-backed state and need definitions.

The execution engine owns the shape of an active action, while this module
owns the meaning and bounds of world-defined numeric attributes.  A world can
therefore replace health/energy/satiety with different names and semantics.
"""

from __future__ import annotations

from typing import Any

from .drives import current_need_value


def attribute_field_errors(attribute: dict) -> list[str]:
    text = attribute.get("kind") == "state" and isinstance(attribute.get("default"), str)
    fields = ("kind", "label", "default", "prompt") if text else ("kind", "label", "min", "max", "default", "prompt")
    errors = [f"attribute {attribute.get('id')} is missing {field}" for field in fields if field not in attribute]
    if not text and attribute.get("kind") == "state" and attribute.get("cost_mode") not in {"increase", "decrease"}:
        errors.append(f"state attribute {attribute.get('id')} must declare cost_mode")
    return errors


class AttributeSchema:
    def __init__(self, definitions: list[dict[str, Any]] | None = None, rules: dict[str, Any] | None = None):
        self.definitions = [item for item in (definitions or []) if isinstance(item, dict) and item.get("id")]
        self.rules = rules or {}
        self.by_id = {str(item["id"]): item for item in self.definitions}

    def definition(self, name: str) -> dict[str, Any]:
        return dict(self.by_id.get(str(name), {}))

    def kind(self, name: str) -> str:
        return str(self.by_id.get(str(name), {}).get("kind") or "state")

    def minimum(self, name: str, fallback: float = 0.0) -> float:
        value = self.by_id.get(str(name), {}).get("min", fallback)
        return float(value) if isinstance(value, (int, float)) else float(fallback)

    def maximum(self, name: str, fallback: float = 100.0) -> float:
        value = self.by_id.get(str(name), {}).get("max", fallback)
        return float(value) if isinstance(value, (int, float)) else float(fallback)

    def default(self, name: str, fallback: float | None = None) -> Any:
        definition = self.by_id.get(str(name), {})
        if "default" in definition:
            return definition["default"]
        if "initial" in definition:
            return definition["initial"]
        return fallback

    def clamp(self, name: str, value: Any) -> Any:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return value
        definition = self.by_id.get(str(name), {})
        minimum = definition.get("min", 0.0)
        maximum = definition.get("max", 100.0)
        minimum = float(minimum) if isinstance(minimum, (int, float)) else 0.0
        maximum = float(maximum) if isinstance(maximum, (int, float)) else 100.0
        return max(minimum, min(maximum, float(value)))

    def cost_mode(self, name: str) -> str | None:
        configured = self.by_id.get(str(name), {}).get("cost_mode")
        if configured in {"increase", "decrease"}:
            return str(configured)
        return None

    def state_defaults(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for item in self.definitions:
            if str(item.get("kind")) != "state":
                continue
            value = self.default(str(item["id"]), None)
            if value is not None:
                result[str(item["id"])] = value
        return result

    def state_ids(self) -> list[str]:
        """Ids of the world's state attributes (as opposed to needs)."""

        return [str(item["id"]) for item in self.definitions if str(item.get("kind")) == "state"]

    def need_defaults(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for item in self.definitions:
            if str(item.get("kind")) != "need":
                continue
            value = self.default(str(item["id"]), item.get("target", 0))
            if value is not None:
                result[str(item["id"])] = value
        return result

    def vital_attribute(self) -> str | None:
        configured = self.rules.get("vital_attribute")
        if configured and str(configured) in self.by_id:
            return str(configured)
        return next((str(item["id"]) for item in self.definitions if item.get("vital") is True), None)

    def capacity_attribute(self) -> str | None:
        configured = self.rules.get("capacity_attribute")
        if configured and str(configured) in self.by_id:
            return str(configured)
        return next((str(item["id"]) for item in self.definitions if item.get("capacity") is True), None)

    def values(self, state: dict[str, Any], needs: dict[str, Any], inventory: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        drives = {row["id"]: row for row in self.rules.get("needs", []) if isinstance(row, dict) and "id" in row}
        for item in self.definitions:
            name = str(item["id"])
            kind = item.get("kind")
            drive = drives.get(name, {})
            if kind == "inventory_group":
                value = sum(float((inventory or {}).get(key, 0) or 0) for key in item.get("items", []))
            elif kind == "need" and (drive.get("state_attribute") or drive.get("inventory_item")):
                value = self.clamp(name, current_need_value(drive, needs, state, inventory or {}))
            else:
                source = state if kind == "state" else needs
                if name not in source:
                    continue
                value = source[name]
            result.append({
                "id": name,
                "label": str(item.get("label") or name),
                "unit": str(item.get("unit") or ""),
                "value": value,
                "cost_mode": item.get("cost_mode"),
                "meaning": str(item.get("prompt") or ""),
                "kind": str(item.get("kind") or "state"),
            })
        return result

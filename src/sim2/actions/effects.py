from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..dsl.evaluation import UNKNOWN, evaluate_tree
from ..dsl.expressions import ExpressionSyntaxError, numeric_formula

from ..world.schema import AttributeSchema


class EffectPipeline:
    """Apply declarative effects to an in-memory projection.

    The pipeline returns event-shaped descriptions; Platform decides when to
    persist the mutated projection and event in its transaction.  No package
    can execute arbitrary code through an effect definition.
    """

    def __init__(self, attributes: list[dict[str, Any]] | None = None, *, resolve_location: Callable[[Any], str | None] | None = None):
        self.resolve_location = resolve_location
        self.schema = AttributeSchema(attributes or [])

    def apply(self, agent: dict[str, Any], effect: dict[str, Any], *, target: dict[str, Any] | None = None, formula_agent: dict[str, Any] | None = None) -> dict[str, Any]:
        target = target or {}
        effect_type = effect.get("type") or effect.get("op")
        state = dict(agent.get("initial_state") or {})
        needs = dict(agent.get("needs") or {})
        inventory = dict(agent.get("inventory") or {})
        result: dict[str, Any] = {"type": effect_type, "applied": False}
        if effect_type == "need_delta":
            key = str(effect.get("need"))
            if key not in self.schema.by_id and key not in needs and key not in state:
                result["error"] = f"unknown configured need: {key}"
                return result
            value = float(needs.get(key, state.get(key, 0))) + float(effect.get("delta", effect.get("value", 0)))
            value = self.schema.clamp(key, value)
            if key in state:
                state[key] = value
            else:
                needs[key] = value
            result.update({"applied": True, "need": key, "value": value})
        elif effect_type == "state_delta":
            key = str(effect.get("state"))
            if key not in self.schema.by_id and key not in state:
                result["error"] = f"unknown configured state attribute: {key}"
                return result
            value = self.schema.clamp(key, float(state.get(key, self.schema.default(key, 0)) or 0) + float(effect.get("delta", effect.get("value", 0))))
            state[key] = value
            result.update({"applied": True, "state": key, "value": value})
        elif effect_type in {"attribute_delta", "attribute_set"}:
            key = str(effect.get("attribute") or effect.get("state") or "")
            if not key:
                result["error"] = "attribute is required"
            else:
                before = state.get(key, self.schema.default(key, 0))
                if key not in self.schema.by_id and key not in state:
                    if effect_type != "attribute_set" or effect.get("only_if_present") is not True:
                        result["error"] = f"unknown configured state attribute: {key}"
                    return result
                if effect_type == "attribute_set":
                    value = effect.get("value")
                elif effect.get("formula"):
                    amount = self._formula(effect.get("formula"), formula_agent or agent, target)
                    value = float(before or 0) - amount if str(effect.get("direction", "add")) == "subtract" else float(before or 0) + amount
                else:
                    value = float(before or 0) + float(effect.get("delta", 0) or 0)
                state[key] = self.schema.clamp(key, value)
                result.update({"applied": True, "attribute": key, "before": before, "value": state[key]})
        elif effect_type == "public_event":
            result.update({"applied": True, "event": str(effect.get("event") or "public.event")})
        elif effect_type == "relationship_delta":
            result.update({"applied": True, "relation": str(effect.get("relation") or "related"), "delta": float(effect.get("delta", effect.get("value", 0)) or 0)})
        elif effect_type == "inventory_add":
            item = str(effect.get("item"))
            amount = float(effect.get("quantity", effect.get("amount", 1)))
            inventory[item] = inventory.get(item, 0) + amount
            result.update({"applied": True, "item": item, "quantity": amount})
        elif effect_type in {"inventory_remove", "inventory.consume_item"}:
            item = str(effect.get("item"))
            amount = float(effect.get("quantity", effect.get("amount", 1)))
            if float(inventory.get(item, 0)) < amount:
                result.update({"error": f"insufficient inventory: {item}"})
            else:
                inventory[item] = inventory.get(item, 0) - amount
                result.update({"applied": True, "item": item, "quantity": amount})
        elif effect_type == "status_add":
            conditions = list(state.get("conditions") or [])
            status = str(effect.get("status") or effect.get("condition"))
            if status not in conditions:
                conditions.append(status)
            state["conditions"] = conditions
            result.update({"applied": True, "status": status})
        elif effect_type == "status_remove":
            status = str(effect.get("status") or effect.get("condition"))
            state["conditions"] = [item for item in state.get("conditions", []) if item != status]
            result.update({"applied": True, "status": status})
        elif effect_type == "location_set":
            location_id = effect.get("location_id") or target.get("location_id") or target.get("destination_id")
            if location_id and self.resolve_location is not None:
                ref = location_id
                location_id = self.resolve_location(ref)
                if not location_id:
                    result["error"] = f"unknown or ambiguous location: {ref}"
                    return result
            if location_id:
                state["location_id"] = str(location_id)
                result.update({"applied": True, "location_id": state["location_id"]})
            else:
                result["error"] = "location_id is required"
        else:
            result["error"] = f"unsupported effect type: {effect_type}"
        agent["initial_state"] = state
        agent["needs"] = needs
        agent["inventory"] = inventory
        return result

    @staticmethod
    def _formula(formula: str, agent: dict[str, Any], target: dict[str, Any]) -> float:
        values = {
            "actor": {**agent.get("combat_stats", {}), **agent.get("initial_state", {})},
            "target": target,
            "weapon": target.get("weapon", {}) if isinstance(target, dict) else {},
        }

        def resolve(path: str) -> float:
            root, _, field = path.partition(".")
            return float(values[root].get(field, 0))

        try:
            tree = numeric_formula(str(formula), ("actor", "target", "weapon"))
            amount = evaluate_tree(tree, resolve, lambda root, key: resolve(f"{root}.{key}"), numeric=True)
            return 0.0 if amount is UNKNOWN else max(0.0, float(amount))
        except (ExpressionSyntaxError, ValueError, TypeError, OverflowError):
            return 0.0

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ...dsl.evaluation import UNKNOWN, evaluate_tree
from ...dsl.expressions import ExpressionSyntaxError, numeric_formula

from ..bindings import context_parameter_name
from ..schema import AttributeSchema


ACTOR_EFFECTS = frozenset({
    "need_delta", "state_delta", "attribute_delta", "attribute_set", "inventory_add", "inventory_remove",
    "inventory.consume_item", "status_add", "status_remove", "location_set",
})
PROPERTY_EFFECTS = frozenset({"world_property_delta", "world_property_set"})


def held_amounts(reservations: list[dict]) -> dict[str, float]:
    amounts: dict[str, float] = {}
    for row in reservations:
        key = row["key"]
        amounts[key] = amounts.get(key, 0) + row["amount"]
    return amounts


def property_effect_value(effect: dict, before: Any, parameters: dict, reservations: dict[str, float]) -> Any:
    if (effect.get("type") or effect.get("op")) == "world_property_set":
        value = parameters.get(str(effect["value_from"] or "")) if "value_from" in effect else effect.get("value")
        if name := context_parameter_name(value):
            return parameters.get(name, value)
        return value
    delta = effect.get("delta", effect.get("value", 0))
    if isinstance(delta, str) and delta.startswith("reserved."):
        key = delta.removeprefix("reserved.")
        if key not in reservations or type(before) not in (float, int):
            raise ValueError("a reservation statistic requires a held amount and a numeric property")
        delta = reservations[key]
    value = float(before or 0) + float(delta or 0)
    if isinstance(effect.get("minimum"), (float, int)):
        value = max(float(effect["minimum"]), value)
    if isinstance(effect.get("maximum"), (float, int)):
        value = min(float(effect["maximum"]), value)
    return value


def resolve_effect(effect: dict, parameters: dict, actor: dict, minute: int, reservations: list[dict],
                   consumed: set[tuple[str, str]]) -> dict:
    """Bind context and a held inventory credit identically in preview and settlement."""
    bound = dict(effect)
    for key, value in effect.items():
        if name := context_parameter_name(value):
            bound[key] = parameters.get(name, value)
    quantity = effect.get("quantity")
    if isinstance(quantity, str) and quantity.startswith("reserved."):
        source = ("world", quantity.removeprefix("reserved."))
        amount = sum(row["amount"] for row in reservations if (row["scope"], row["key"]) == source)
        if (effect.get("type") or effect.get("op")) != "inventory_add" or source in consumed or amount <= 0:
            raise ValueError("an inventory credit must use an unspent world reservation")
        bound["quantity"] = amount
        consumed.add(source)
    if effect.get("value") == "actor.id":
        bound["value"] = actor["id"]
    elif effect.get("value") == "clock.minute":
        bound["value"] = minute
    return bound


def resolve_effect_target(actor: dict, parameters: dict, target: dict | None, effect: dict) -> dict:
    subject = target or parameters
    if effect.get("formula") and parameters.get("weapon_id"):
        damage = ((actor.get("combat_stats") or {}).get("weapon_damage") or {}).get(str(parameters["weapon_id"]), 0)
        return {**subject, "weapon": {"damage": damage}}
    return subject


class EffectPipeline:
    """Apply declarative effects to an in-memory projection.

    The pipeline returns event-shaped descriptions; Platform decides when to
    persist the mutated projection and event in its transaction.  No package
    can execute arbitrary code through an effect definition.
    """

    def __init__(self, attributes: list[dict[str, Any]] | None = None, *, resolve_location: Callable[[Any], str | None] | None = None,
                 schema: AttributeSchema | None = None):
        self.resolve_location = resolve_location
        self.schema = schema if schema is not None else AttributeSchema(attributes or [])

    def apply(self, agent: dict[str, Any], effect: dict[str, Any], *, target: dict[str, Any] | None = None, formula_agent: dict[str, Any] | None = None) -> dict[str, Any]:
        target = target or {}
        effect_type = effect.get("type") or effect.get("op")
        state = agent.get("initial_state") or {}
        needs = agent.get("needs") or {}
        inventory = agent.get("inventory") or {}
        result: dict[str, Any] = {"type": effect_type, "applied": False}
        if effect_type == "need_delta":
            key = str(effect.get("need"))
            if key not in self.schema.by_id and key not in needs and key not in state:
                result["error"] = f"unknown configured need: {key}"
                return result
            value = float(needs.get(key, state.get(key, 0))) + float(effect.get("delta", effect.get("value", 0)))
            value = self.schema.clamp(key, value)
            if key in state:
                state = {**state, key: value}
            else:
                needs = {**needs, key: value}
            result.update({"applied": True, "need": key, "value": value})
        elif effect_type == "state_delta":
            key = str(effect.get("state"))
            if key not in self.schema.by_id and key not in state:
                result["error"] = f"unknown configured state attribute: {key}"
                return result
            before = state[key] if key in state else self.schema.default(key, 0)
            value = self.schema.clamp(key, float(before or 0) + float(effect.get("delta", effect.get("value", 0))))
            state = {**state, key: value}
            result.update({"applied": True, "state": key, "value": value})
        elif effect_type in {"attribute_delta", "attribute_set"}:
            key = str(effect.get("attribute") or effect.get("state") or "")
            if not key:
                result["error"] = "attribute is required"
            else:
                if key not in self.schema.by_id and key not in state:
                    if effect_type != "attribute_set" or effect.get("only_if_present") is not True:
                        result["error"] = f"unknown configured state attribute: {key}"
                    return result
                before = state[key] if key in state else self.schema.default(key, 0)
                if effect_type == "attribute_set":
                    value = effect.get("value")
                elif effect.get("formula"):
                    amount = self._formula(effect.get("formula"), formula_agent or agent, target)
                    value = float(before or 0) - amount if str(effect.get("direction", "add")) == "subtract" else float(before or 0) + amount
                else:
                    value = float(before or 0) + float(effect.get("delta", 0) or 0)
                value = self.schema.clamp(key, value)
                state = {**state, key: value}
                result.update({"applied": True, "attribute": key, "before": before, "value": value})
        elif effect_type == "public_event":
            result.update({"applied": True, "event": str(effect.get("event") or "public.event")})
        elif effect_type == "relationship_delta":
            result.update({"applied": True, "relation": str(effect.get("relation") or "related"), "delta": float(effect.get("delta", effect.get("value", 0)) or 0)})
        elif effect_type == "inventory_add":
            item = str(effect.get("item"))
            amount = float(effect.get("quantity", effect.get("amount", 1)))
            inventory = {**inventory, item: inventory.get(item, 0) + amount}
            result.update({"applied": True, "item": item, "quantity": amount})
        elif effect_type in {"inventory_remove", "inventory.consume_item"}:
            item = str(effect.get("item"))
            amount = float(effect.get("quantity", effect.get("amount", 1)))
            if float(inventory.get(item, 0)) < amount:
                result.update({"error": f"insufficient inventory: {item}"})
            else:
                inventory = {**inventory, item: inventory.get(item, 0) - amount}
                result.update({"applied": True, "item": item, "quantity": amount})
        elif effect_type == "status_add":
            conditions = list(state.get("conditions") or [])
            status = str(effect.get("status") or effect.get("condition"))
            if status not in conditions:
                conditions.append(status)
            state = {**state, "conditions": conditions}
            result.update({"applied": True, "status": status})
        elif effect_type == "status_remove":
            status = str(effect.get("status") or effect.get("condition"))
            state = {**state, "conditions": [item for item in state.get("conditions", []) if item != status]}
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
                state = {**state, "location_id": str(location_id)}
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

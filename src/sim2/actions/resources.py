from __future__ import annotations

import json
from collections import Counter
from typing import Any, TYPE_CHECKING

from ..world.execution_recipes import execution_recipe
from ..world.reservation_amounts import cost_section_errors, reserve_amount, valid_reserve_quantity

if TYPE_CHECKING:  # pragma: no cover
    from ..persistence.store import WorldStore


class ResourceLedger:
    """Reserve configured resources from an Agent or a shared world entity."""

    def __init__(self, store: "WorldStore"):
        self.store = store

    def reserve(self, agent: dict[str, Any], action: dict[str, Any], parameters: dict[str, Any], *, commit: bool = True, group_outputs: Counter[str] | None = None) -> tuple[bool, str, list[dict[str, Any]]]:
        # ``agent`` means carried inventory only, ``world`` means the selected
        # world node only, and ``auto`` preserves the explicit shared-resource
        # convention used by keys such as currency + market stock.
        required: list[tuple[str, float, str]] = []
        costs = action.get("costs", {})
        if errors := cost_section_errors(costs):
            return False, errors[0], []
        reserve = costs.get("reserve", {})
        if not reserve:
            return True, "", []
        if not isinstance(reserve, dict):
            return False, "reservation must be an object", []
        for key, value in reserve.items():
            if key == "recipe_inputs":
                recipe = execution_recipe(self.store, action, parameters.get("recipe_id"))
                if recipe is None:
                    return False, "recipe is unavailable", []
                limit_error = self.recipe_output_limit_error(recipe, agent, include_pending=True, group_outputs=group_outputs)
                if limit_error:
                    return False, limit_error, []
                for requirement in recipe.get("requires", []) or []:
                    capability = str(requirement.get("capability", ""))
                    minimum = float(requirement.get("min_level", 0) or 0)
                    if float((agent.get("capabilities") or {}).get(capability, 0) or 0) < minimum:
                        return False, f"capability {capability} is below recipe requirement", []
                for item in (recipe or {}).get("inputs", []):
                    scope = str(item.get("scope") or "agent")
                    if scope not in {"agent", "world", "auto"}:
                        return False, f"recipe input {item.get('item')} has unsupported scope {scope}", []
                    required.append((str(item.get("item")), float(item.get("quantity", 0)), scope))
            elif key == "item_parameter":
                item_id = parameters.get(str(value))
                if not item_id:
                    return False, f"carried item parameter {value} must name an item", []
                quantity_parameter = reserve.get("item_quantity_parameter")
                amount = 1.0
                if quantity_parameter:
                    raw_amount = parameters.get(str(quantity_parameter))
                    if not valid_reserve_quantity(raw_amount):
                        return False, f"carried item quantity parameter {quantity_parameter} must be positive", []
                    amount = float(raw_amount)
                required.append((str(item_id), amount, "agent"))
            elif key == "resource_parameter":
                resource_id = parameters.get(str(value))
                amount = reserve.get("resource_amount", 1)
                if not resource_id or not valid_reserve_quantity(amount):
                    return False, "world reservation requires a resource and a positive quantity", []
                required.append((str(resource_id), amount, "world"))
            elif key in {"resource_amount", "item_quantity_parameter"}:
                source = "resource_parameter" if key == "resource_amount" else "item_parameter"
                if source not in reserve:
                    return False, f"{key} requires {source}", []
            elif isinstance(value, dict) and "formula" in value:
                world = self.store.repositories.metadata.get("world_properties", {}) or {}
                arguments = (action.get("parameter_defaults") or {}) | parameters
                amount = reserve_amount(value["formula"], world, arguments, action.get("parameters"))
                if amount is None:
                    return False, f"no valid quantity to reserve for {key}", []
                scope = value.get("scope", "world")
                if scope not in ("agent", "world"):
                    return False, f"unsupported reservation scope for {key}", []
                required.append((str(key), amount, scope))
            elif isinstance(value, str) and value.startswith("world."):
                property_id = value.removeprefix("world.")
                world = self.store.repositories.metadata.get("world_properties", {}) or {}
                price = world.get(property_id)
                if not valid_reserve_quantity(price) or int(price) != price:
                    return False, f"invalid price for {property_id}", []
                required.append((str(key), float(price), "auto"))
            elif valid_reserve_quantity(value):
                required.append((str(key), float(value), "auto"))
            else:
                return False, f"invalid reservation amount for {key}", []
        inventory = dict(agent.get("inventory") or {})
        reservation: list[dict[str, Any]] = []
        held_world = Counter()
        for key, amount, scope in required:
            if amount <= 0:
                continue
            if scope in {"agent", "auto"} and float(inventory.get(key, 0)) >= amount:
                reservation.append({"scope": "agent", "key": key, "amount": amount})
                inventory[key] = inventory.get(key, 0) - amount
                continue
            if scope == "agent":
                return False, f"required carried item {key} is unavailable", []
            world = self._world_resource(key)
            if world is None or world["amount"] - held_world[world["entity_id"]] < amount:
                return False, f"required resource {key} is unavailable", []
            held_world[world["entity_id"]] += amount
            reservation.append({"scope": "world", "entity_id": world["entity_id"], "key": key, "amount": amount})
        if commit:
            for item in reservation:
                if item["scope"] == "agent":
                    key = item["key"]
                    value = inventory[key]
                    agent.setdefault("inventory", {})[key] = int(value) if float(value).is_integer() else value
                else:
                    self.change_for_behavior(agent, item["entity_id"], -float(item["amount"]))
        return True, "", reservation

    def recipe_output_limit_error(
        self, recipe: dict[str, Any], agent: dict[str, Any], *,
        include_pending: bool = False, group_outputs: Counter[str] | None = None,
    ) -> str | None:
        limits = recipe.get("limits") or []
        if not limits:
            return None
        if isinstance(limits, dict):
            limits = [limits]
        totals = Counter(group_outputs or {})
        for resident in self.store.repositories.entities.list_agents():
            if resident["id"] == agent.get("id"):
                resident = agent
            for key, amount in (resident.get("inventory") or {}).items():
                totals[key] += float(amount or 0)
            state = resident.get("initial_state") or {}
            holds = list(state.get("active_action_reservation") or [])
            for entry in (state.get("active_parallel_actions") or {}).values():
                if entry.get("remaining", 0) > 0:
                    holds.extend(entry.get("reservation") or [])
            for hold in holds:
                if hold["scope"] == "agent":
                    totals[hold["key"]] += hold["amount"]
        if include_pending:
            rows = self.store.connection.execute(
                """SELECT data_json FROM action_instance WHERE status IN ('running','paused')
                   AND json_extract(data_json,'$.parameters.recipe_id') IS NOT NULL"""
            )
            for row in rows:
                data = json.loads(row[0])
                definition = self.store.repositories.activity.action_execution_definition(data)
                pending = execution_recipe(self.store, definition, data["parameters"]["recipe_id"])
                for output in (pending or {}).get("outputs") or []:
                    totals[output["item"]] += output["quantity"]
        for output in recipe.get("outputs") or []:
            totals[output["item"]] += output["quantity"]
        for limit in limits:
            if not isinstance(limit, dict) or not limit.get("item"):
                continue
            item = limit["item"]
            maximum = float(limit.get("max_total", limit.get("max", 0)) or 0)
            if maximum > 0 and totals[item] > maximum:
                return f"recipe output limit reached for {item} ({maximum:g} total)"
        return None

    def _world_resource(self, key: str) -> dict[str, Any] | None:
        from .targets import TargetResolver

        resource_id = str(TargetResolver(self.store).canonical_id(key) or key)
        try:
            entity = self.store.repositories.entities.get_entity(resource_id)
        except KeyError:
            return None
        data = entity.get("initial_state", {}) if isinstance(entity.get("initial_state"), dict) else {}
        amount = entity.get("amount")
        if amount is None:
            amount = data.get("quantity", data.get("amount"))
        if not isinstance(amount, (int, float)):
            return None
        return {"entity_id": resource_id, "amount": float(amount)}

    def change_for_behavior(self, agent: dict[str, Any], entity_id: str, delta: float) -> None:
        execution_id = (agent.get("initial_state") or {}).get("active_bt_instance")
        self._change_world_resource(entity_id, delta, actor_id=agent.get("id"), execution_id=execution_id)

    def _change_world_resource(
        self, entity_id: str, delta: float, *, actor_id: str | None = None, execution_id: str | None = None,
    ) -> None:
        entity = self.store.repositories.entities.get_entity(entity_id)
        before = self._world_resource(entity_id)
        if isinstance(entity.get("amount"), (int, float)):
            entity["amount"] = float(entity["amount"]) + delta
            self.store.repositories.entities.put_entity(entity_id, entity["entity_type"], entity["name"], {key: value for key, value in entity.items() if key not in {"id", "entity_type", "name"}})
        else:
            state = dict(entity.get("initial_state") or {})
            key = "quantity" if isinstance(state.get("quantity"), (int, float)) else "amount"
            state[key] = float(state.get(key, 0)) + delta
            entity["initial_state"] = state
            self.store.repositories.entities.put_entity(entity_id, entity["entity_type"], entity["name"], {key: value for key, value in entity.items() if key not in {"id", "entity_type", "name"}})
        after = self._world_resource(entity_id)
        if after is not None:
            self.store.repositories.entities.sync_world_property_from_resource(entity_id, after["amount"])
        self.store.repositories.events.append_event(
            "resource.changed", actor_id, int(self.store.repositories.metadata.get("world_minute", 0)),
            {
                "resource_id": entity_id, "delta": float(delta), "before": (before or {}).get("amount"),
                "after": (after or {}).get("amount"), "source": "reservation_or_release",
                **({"execution_id": execution_id} if execution_id else {}),
            },
        )

    def release(self, agent: dict[str, Any], reservations: list[dict[str, Any]]) -> None:
        """Return resources held by a paused action that is cancelled or fails."""

        for item in reservations:
            amount = float(item.get("amount", 0) or 0)
            if amount <= 0:
                continue
            if item.get("scope") == "agent":
                key = str(item.get("key"))
                value = float((agent.setdefault("inventory", {}).get(key, 0) or 0)) + amount
                agent["inventory"][key] = int(value) if value.is_integer() else value
            elif item.get("scope") == "world" and item.get("entity_id"):
                self._change_world_resource(str(item["entity_id"]), amount, actor_id=agent.get("id"))

"""Commit or release a resource quote under the Platform transaction."""
from __future__ import annotations

from collections import Counter
from typing import Any

from .resource_availability import ResourceAvailability


class ResourceLedger(ResourceAvailability):
    def reserve(
        self, agent: dict[str, Any], action: dict[str, Any], parameters: dict[str, Any], *,
        commit: bool = True, group_outputs: Counter[str] | None = None,
    ) -> tuple[bool, str, list[dict[str, Any]]]:
        allowed, reason, held = self.quote(agent, action, parameters, group_outputs=group_outputs)
        if allowed and commit:
            for item in held:
                if item["scope"] == "agent":
                    inventory = agent.setdefault("inventory", {})
                    key = item["key"]
                    value = float(inventory[key]) - item["amount"]
                    inventory[key] = int(value) if value.is_integer() else value
                else:
                    self.change_for_behavior(agent, item["entity_id"], -float(item["amount"]))
        return allowed, reason, held

    def change_for_behavior(self, agent: dict[str, Any], entity_id: str, delta: float) -> None:
        execution_id = (agent.get("initial_state") or {}).get("active_bt_instance")
        self._change_world_resource(entity_id, delta, actor_id=agent.get("id"), execution_id=execution_id)

    def _change_world_resource(
        self, entity_id: str, delta: float, *, actor_id: str | None = None, execution_id: str | None = None,
    ) -> None:
        entity = self.store.repositories.entities.get_entity(entity_id)
        before = self.world_stock(entity_id)
        if isinstance(entity.get("amount"), (int, float)):
            entity["amount"] = float(entity["amount"]) + delta
            self.store.repositories.entities.put_entity(entity_id, entity["entity_type"], entity["name"], {key: value for key, value in entity.items() if key not in {"id", "entity_type", "name"}})
        else:
            state = dict(entity.get("initial_state") or {})
            key = "quantity" if isinstance(state.get("quantity"), (int, float)) else "amount"
            state[key] = float(state.get(key, 0)) + delta
            entity["initial_state"] = state
            self.store.repositories.entities.put_entity(entity_id, entity["entity_type"], entity["name"], {key: value for key, value in entity.items() if key not in {"id", "entity_type", "name"}})
        after = self.world_stock(entity_id)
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

    def adjust_stock(
        self, resource_id: str, effect: dict[str, Any], *, agent: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        # Public work may deliberately move a shared stock (for
        # example, a daily rationing decision).  This is distinct from
        # ``resource_transfer``: no carried item is reserved because
        # the world, not one inventory, is the source or sink.
        delta = float(effect.get("delta", effect.get("value", 0)) or 0)
        current = self.world_stock(resource_id) if resource_id else None
        if current is None:
            return None
        before = float(current.get("amount", 0) or 0)
        target_amount = before + delta
        if isinstance(effect.get("minimum"), (int, float)):
            target_amount = max(float(effect["minimum"]), target_amount)
        if isinstance(effect.get("maximum"), (int, float)):
            target_amount = min(float(effect["maximum"]), target_amount)
        caps = ((self.store.repositories.metadata.get("rules", {}) or {}).get("resource_caps", {}) or {})
        try:
            resource_entity = self.store.repositories.entities.get_entity(resource_id)
        except KeyError:
            resource_entity = {}
        cap = caps.get(resource_id) or caps.get(str(resource_entity.get("name") or "")) or {}
        if isinstance(cap, dict):
            if isinstance(cap.get("min"), (int, float)):
                target_amount = max(float(cap["min"]), target_amount)
            if isinstance(cap.get("max"), (int, float)):
                target_amount = min(float(cap["max"]), target_amount)
        if agent is not None:
            self.change_for_behavior(agent, resource_id, target_amount - before)
        elif abs(target_amount - before) > 1e-12:
            self._change_world_resource(resource_id, target_amount - before)
        return {"resource_id": resource_id, "before": before, "after": target_amount}

    def withdraw(self, agent: dict, resource_id: str, effect: dict, minute: int) -> tuple[dict | None, str | None]:
        """Settle a withdrawal that was admitted earlier in the activity lifecycle."""
        amount = float(effect.get("amount", effect.get("quantity", 1)) or 0)
        current = self.world_stock(resource_id) if resource_id else None
        output_item = str(effect.get("output_item") or effect.get("inventory_item") or "")
        only_if_missing = bool(effect.get("only_if_missing"))
        inventory = dict(agent.get("inventory") or {})
        if only_if_missing and output_item and float(inventory.get(output_item, 0) or 0) >= amount:
            # A reusable step such as "take a repair kit from the
            # commons rack" becomes idempotent: an actor who already
            # carries one can still run the combined behavior without
            # stripping the shared stock, even when the rack is empty.
            return None, None
        if not resource_id or current is None:
            return None, "resource_withdrawal target must be an existing world resource"
        if amount <= 0:
            return None, "resource_withdrawal amount must be positive"
        if float(current.get("amount", 0) or 0) < amount:
            return None, "the shared resource has insufficient stock"
        before = float(current.get("amount", 0) or 0)
        self.change_for_behavior(agent, resource_id, -amount)
        if output_item:
            inventory[output_item] = float(inventory.get(output_item, 0) or 0) + amount
            agent["inventory"] = inventory
        state = agent.get("initial_state") or {}
        return {
            "intent_id": str(state.get("active_bt_instance") or ""), "actor": str(agent["id"]),
            "target": resource_id, "authorization": state.get("active_resource_authorization"),
            "amount": amount, "before": before, "after": before - amount, "minute": minute,
        }, None

    def transfer_reserved(
        self, agent: dict, resource_id: str, effect: dict, parameters: dict,
        reservations: list[dict], transferred_reservations: set[tuple[str, str]],
    ) -> str | None:
        # Deposit a locked reservation. The source may be a wallet,
        # a shared stock or a budget account.
        quantity_parameter = effect.get("quantity_parameter")
        quantity_value = parameters.get(str(quantity_parameter)) if quantity_parameter else effect.get("quantity", effect.get("amount", 0))
        source_resource = effect.get("source_resource")
        source_scope = "world" if source_resource else "agent"
        source_hint = source_resource or effect.get("source_item")
        source_parameter = effect.get("source_item_parameter")
        if source_parameter:
            source_hint = parameters.get(str(source_parameter))
        source_reservations = [
            item for item in (reservations or [])
            if item.get("scope") == source_scope and float(item.get("amount", 0) or 0) > 0
            and (not source_hint or item.get("key") == source_hint)
        ]
        keys = {str(item.get("key")) for item in source_reservations}
        if len(keys) != 1:
            return f"resource_transfer must identify exactly one reserved {source_scope} resource"
        source_key = (source_scope, keys.pop())
        if source_key in transferred_reservations:
            return "a reservation can only fund one resource_transfer"
        reserved_quantity = sum(float(item["amount"]) for item in source_reservations)
        quantity = reserved_quantity if quantity_value == "reserved" else float(quantity_value or 0)
        if abs(quantity - reserved_quantity) > 1e-9:
            return "resource_transfer quantity must equal the reserved amount"
        try:
            resource = self.store.repositories.entities.get_entity(resource_id)
        except KeyError:
            resource = None
        if not resource or str(resource.get("entity_type") or "") not in {"resource", "material"}:
            return "resource_transfer target must be an existing resource or material"
        caps = ((self.store.repositories.metadata.get("rules", {}) or {}).get("resource_caps", {}) or {})
        cap = caps.get(resource_id) or caps.get(str(resource.get("name") or "")) or {}
        resource_state = resource.get("initial_state") if isinstance(resource.get("initial_state"), dict) else {}
        current = float(resource_state.get("quantity", resource_state.get("amount", 0)) or 0)
        maximum = cap.get("max") if isinstance(cap, dict) else None
        if isinstance(maximum, (int, float)) and current + quantity > float(maximum):
            return "the shared resource is at capacity"
        self.change_for_behavior(agent, resource_id, quantity)
        transferred_reservations.add(source_key)
        return None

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

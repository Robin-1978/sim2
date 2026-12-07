"""Commit or release a resource quote under the Platform transaction."""
from __future__ import annotations

from collections import Counter
from typing import Any

from ..world.actions.resources import ResourceAvailability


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

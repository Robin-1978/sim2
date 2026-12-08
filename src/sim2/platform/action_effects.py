from __future__ import annotations

from dataclasses import dataclass

from typing import TYPE_CHECKING, Any

from .action_catalogs import entry_requirements, resolve_catalog_entry
from ..world.actions.effects import PROPERTY_EFFECTS, held_amounts, property_effect_value, resolve_effect, resolve_effect_target
from ..world.behavior.controllers import controller_mode
from ..world.bindings import context_parameter_name
from .context import execution_condition_context
from ..world.definition_compiler import bind_legacy_inventory_effect, effect_payload_error
from .execution_recipes import execution_recipe
from ..world.stock_location import stock_location_error
from .properties import set_world_property, world_property_key
from .service import PlatformService

if TYPE_CHECKING:
    from .contested import ContestedService
    from .events import EventService
    from .resources import ResourceLedger
    from .rule_runtime import RuntimeRules
    from .social import SocialService
    from .targets import TargetResolver
    from .world_changes import WorldChangesService


@dataclass(eq=False, repr=False)
class ActionEffects(PlatformService):
    """Apply declared Action effects inside the settlement transaction."""

    contested: ContestedService
    events: EventService
    resources: ResourceLedger
    rules: RuntimeRules
    social: SocialService
    targets: TargetResolver
    world_changes: WorldChangesService

    def _effect_resource(self, effect: dict) -> str:
        reference = str(effect.get("resource_id") or effect.get("resource") or "")
        return str(self.targets.canonical_id(reference) or reference)

    @staticmethod
    def _retail_receipt(action: dict, effects: list[dict], reservations: list[dict]) -> dict:
        """Recover the purchase fields for already compiled retail variants."""
        if action.get("verb") != "trade" or len(effects) != 3:
            return {}
        delivery, payment, receipt = effects
        if (delivery.get("type") != "inventory_add" or payment.get("type") != "resource_transfer"
                or payment.get("quantity") != "reserved" or receipt.get("type") != "public_event"
                or len(reservations) != 2):
            return {}
        cash = next((row for row in reservations if row["scope"] == "agent"
                     and row["key"] == payment.get("source_item")), None)
        stock = next((row for row in reservations if row["scope"] == "world"), None)
        if not cash or not stock or delivery.get("quantity") not in (stock["amount"], f'reserved.{stock["key"]}'):
            return {}
        return {"resource_id": stock["key"], "account_id": payment["resource_id"], "item_id": delivery["item"],
                "currency_id": cash["key"], "paid": cash["amount"], "units": stock["amount"]}

    def apply(
        self,
        agent: dict[str, Any],
        action: dict[str, Any],
        parameters: dict[str, Any],
        minute: int,
        *,
        target: dict[str, Any] | None = None,
        reservations: list[dict[str, Any]] | None = None,
    ) -> list[str]:
        errors: list[str] = []
        transferred_reservations: set[tuple[str, str]] = set()
        location = str((agent.get("initial_state") or {}).get("location_id") or "")
        if location_reason := stock_location_error(action, parameters, location, self.store.repositories, self.targets):
            return [location_reason]
        reserved_quantities = held_amounts(reservations or [])
        effects = list(action.get("effects", []) or [])
        for effect in effects:
            effect = bind_legacy_inventory_effect(effect, action.get("parameters") or {}, parameters)
            if error := effect_payload_error(effect):
                return [*errors, error]
            try:
                resolved_effect = resolve_effect(effect, parameters, agent, minute, reservations or [], transferred_reservations)
            except ValueError as error:
                errors.append(str(error))
                continue
            effect_target = resolve_effect_target(agent, parameters, target, effect)
            receiver = agent
            if effect.get("target") == "target" and target and target.get("id"):
                try:
                    receiver = self.store.repositories.entities.get_agent(str(target["id"]))
                except KeyError:
                    receiver = agent
            effect_type = str(effect.get("type") or effect.get("op") or "")
            if effect_type == "relationship_delta":
                related = target or effect_target
                explicit = resolved_effect.get("target_id") or resolved_effect.get("target")
                if isinstance(explicit, str) and explicit.startswith("world."):
                    explicit = self.store.repositories.metadata.world_properties().get(explicit.removeprefix("world."))
                    if not isinstance(explicit, str) or not explicit:
                        errors.append("relationship_delta has no recorded world target")
                        continue
                if explicit and explicit not in ("actor", "target"):
                    related_id = self.targets.canonical_id(explicit)
                    if not related_id or related_id == agent["id"] or (target and target.get("id") != related_id):
                        errors.append(f"relationship_delta target is invalid or conflicts with action target: {explicit}")
                        continue
                    related = {"id": related_id}
                if resolved_effect.get("direction") == "incoming" and related.get("id"):
                    self.social.apply_relationship_effect(related, agent, resolved_effect, minute)
                else:
                    self.social.apply_relationship_effect(agent, related, resolved_effect, minute)
            elif effect_type == "public_event":
                self._publish_action_effect(agent, action, parameters, minute, effect, reservations or [], errors)
                if errors:
                    return errors
            elif effect_type in PROPERTY_EFFECTS:
                ref = str(resolved_effect.get("property") or resolved_effect.get("world_property") or "")
                if not ref:
                    continue
                property_id = world_property_key(self.store, ref)
                properties = self.store.repositories.metadata.world_properties()
                before = properties.get(property_id)
                is_set = effect_type == "world_property_set"
                delta = resolved_effect.get("delta", resolved_effect.get("value"))
                if not is_set and isinstance(delta, str) and delta.startswith("reserved."):
                    if self.resources.world_stock(property_id) is not None:
                        return [*errors, "use resource_transfer to credit a reserved amount to stock"]
                try:
                    value = property_effect_value(resolved_effect, before, parameters, reserved_quantities)
                except (TypeError, ValueError) as error:
                    return [*errors, str(error)]
                after = set_world_property(self.store, property_id, value)["after"]
                self.events.append(
                    "world.property_changed", agent["id"], minute,
                    {"property": property_id, "before": before, "after": after, "source": action.get("id"),
                     **({"mode": "set", "delta": None} if is_set else {"delta": after - float(before or 0)})},
                )
            elif effect_type == "world_resource_delta":
                if error := self.resources.adjust_stock(agent, self._effect_resource(resolved_effect), resolved_effect):
                    errors.append(error)
                    continue
            elif effect_type == "resource_withdrawal":
                receipt, error = self.resources.withdraw(agent, self._effect_resource(resolved_effect), resolved_effect, minute)
                if error:
                    errors.append(error)
                elif receipt is None:
                    continue
                else:
                    self.events.append("resource.withdrawal.completed", agent["id"], minute, receipt)
            elif effect_type == "resource_take":
                # One unauthorized take commits its stock change, violation
                # record, witness set and social consequences together.  The
                # caller's savepoint owns rollback on any failure.
                errors.extend(
                    self.contested.complete_take(agent, resolved_effect, minute)
                )
            elif effect_type == "catalog_action":
                self._apply_catalog_effect(agent, action, parameters, target, minute, resolved_effect, errors)
            elif effect_type == "resource_transfer":
                error = self.resources.transfer_reserved(
                    agent, self._effect_resource(resolved_effect), resolved_effect, parameters,
                    reservations or [], transferred_reservations,
                )
                if error:
                    errors.append(error)
                    continue
            elif effect_type == "entity_state_set":
                if error := self._set_entity_state(resolved_effect, agent["id"], action.get("id"), minute):
                    errors.append(error)
            elif effect_type == "route_edit":
                if error := self.world_changes.edit_route_from_action(resolved_effect, agent["id"], minute):
                    errors.append(error)
            elif effect_type == "resident_controller_set":
                if error := self._set_resident_controller(agent, resolved_effect["controller"], minute):
                    errors.append(error)
            elif effect_type == "institution_allocation":
                allocation = self.social.apply_institution_allocation(
                    str(resolved_effect.get("institution") or ""),
                    str(resolved_effect.get("pool_entity") or ""),
                    str(resolved_effect.get("item") or ""),
                    str(resolved_effect.get("period") or "world"),
                    agent["id"],
                    minute,
                    list(resolved_effect.get("subjects") or []),
                )
                if allocation.get("status") == "accepted":
                    for row in allocation.get("allocations", []) or []:
                        if str(row.get("subject")) == str(agent.get("id")):
                            inventory = dict(agent.get("inventory") or {})
                            key = str(resolved_effect.get("item") or "")
                            inventory[key] = float(inventory.get(key, 0) or 0) + float(row.get("total", 0) or 0)
                            agent["inventory"] = inventory
                    allocation_event = dict(allocation)
                    allocation_event.update({
                        "behavior_id": str(agent.get("initial_state", {}).get("active_behavior_id") or ""),
                        "execution_id": str(agent.get("initial_state", {}).get("active_bt_instance") or ""),
                        "action_id": str(action.get("id") or ""),
                    })
                    self.events.publish(
                        "institution.allocation_completed", agent["id"], minute, allocation_event,
                        wake="configured",
                    )
                else:
                    self.events.append("institution.allocation_failed", agent["id"], minute, allocation)
                    errors.append(str(allocation.get("message") or allocation.get("failed_check") or "institution allocation failed"))
            elif effect_type not in {"capability_xp", "capability.add_xp"}:
                outcome = self.rules.effects.apply(receiver, resolved_effect, target=effect_target, formula_agent=agent)
                if outcome.get("error"):
                    errors.append(str(outcome["error"]))
            if receiver is not agent:
                self.store.repositories.entities.update_agent(receiver["id"], receiver)
            if effect.get("type") in {"capability_xp", "capability.add_xp"} or effect.get("op") == "capability.add_xp":
                capability = effect.get("capability")
                if capability:
                    self.events.append("capability.evidence", agent["id"], minute, {"capability": str(capability), "source": str(action.get("id", "action")), "configured_delta": float(effect.get("value", effect.get("delta", 0)) or 0), "requires_agent_review": True})
        for effect in action.get("capability_effects", []) or []:
            capability = effect.get("capability")
            if capability:
                self.events.append("capability.evidence", agent["id"], minute, {"capability": str(capability), "source": str(action.get("id", "action")), "configured_delta": float(effect.get("value", 0) or 0), "requires_agent_review": True})
        return self._apply_recipe_results(agent, action, parameters.get("recipe_id"), minute, errors)

    def _publish_action_effect(
        self, agent: dict, action: dict, parameters: dict, minute: int,
        effect: dict, reservations: list[dict], errors: list[str],
    ) -> None:
        event_type = str(effect["event"])
        reserved_quantities = held_amounts(reservations)

        def _resolve_public_value(value: Any, seen: set[str] | None = None) -> Any:
            seen = set(seen or ())
            if value == "actor.id":
                return agent["id"]
            if value == "actor.name":
                return agent.get("name") or agent["id"]
            if value == "context.actor":
                return agent["id"]
            if value == "context.actor.id":
                return agent["id"]
            if value == "context.actor.name":
                return agent.get("name") or agent["id"]
            if value == "actor.state.location_id":
                return agent["initial_state"].get("location_id")
            if name := context_parameter_name(value):
                if name in seen:
                    errors.append(f"event data contains a cyclic context binding at {value}")
                    return None
                if name not in parameters:
                    errors.append(f"event data could not resolve {value}")
                    return None
                return _resolve_public_value(parameters[name], seen | {name})
            if isinstance(value, str) and value.startswith("world."):
                return self.store.repositories.metadata.world_properties().get(value.removeprefix("world."))
            if isinstance(value, str) and value.startswith("reserved."):
                key = value.removeprefix("reserved.")
                if key not in reserved_quantities:
                    errors.append(f"event data requires a held amount for {value}")
                return reserved_quantities.get(key)
            if isinstance(value, dict):
                return {key: _resolve_public_value(item, seen) for key, item in value.items()}
            if isinstance(value, list):
                return [_resolve_public_value(item, seen) for item in value]
            return value

        payload = {
            **_resolve_public_value(dict(effect.get("data") or {}) if isinstance(effect.get("data"), dict) else {}),
            "action_id": action.get("id"),
            "parameters": _resolve_public_value(dict(parameters)),
        }
        state = agent.get("initial_state") or {}
        if "paid" not in payload and (retail := self._retail_receipt(action, action.get("effects") or [], reservations)):
            payload.update(buyer_id=agent["id"], **retail)
        if execution_id := state.get("active_bt_instance"):
            payload["execution_id"] = execution_id
            payload["correlation_id"] = execution_id
        if state.get("location_id"):
            payload.setdefault("location_id", state["location_id"])
        if errors:
            return
        summary = str(effect.get("summary") or "").strip()
        if summary:
            payload["summary"] = summary
        wake = {"configured": True, "followups": effect["wake"]} if effect.get("wake") else "configured"
        self.events.publish(event_type, agent["id"], minute, payload, wake=wake)

    def _apply_catalog_effect(
        self, agent: dict, action: dict, parameters: dict, target: dict | None, minute: int,
        resolved_effect: dict, errors: list[str],
    ) -> None:
        catalog = str(resolved_effect.get("catalog") or "")
        entry_value = resolved_effect.get("entry") or parameters.get("entry_id") or parameters.get("entry")
        entry = resolve_catalog_entry(self.store, catalog, entry_value)
        if entry is None:
            errors.append(f"catalog_action has no entry {entry_value!r} in {catalog or 'an unspecified catalog'}")
        else:
            state = agent.get("initial_state") or {}
            location_id = str(state.get("location_id") or "")
            entry_location = str(entry.get("location") or "")
            if entry_location and entry_location != location_id:
                errors.append(f"catalog entry requires location {entry_location}")
            condition_context = execution_condition_context(self.store, self.targets.canonical_id, agent, action, parameters, target, minute)
            for predicate in entry_requirements(entry):
                if not self.rules.conditions.evaluate(
                    str(predicate),
                    agent=agent,
                    target=target or {},
                    context=condition_context,
                    world=self.store.repositories.metadata.get("world_properties", {}) or {},
                ):
                    errors.append(f"catalog entry requirement not met: {predicate}")
                    break
            if not errors:
                synthetic = {
                    "id": action.get("id"),
                    "costs": entry.get("costs") or {},
                    "effects": entry.get("effects") or [],
                }
                accepted, reason, reservations = self.resources.reserve(agent, synthetic, parameters, commit=True)
                if not accepted:
                    errors.append(reason or "catalog entry costs are unavailable")
                else:
                    nested_errors = self.apply(
                        agent, synthetic, parameters, minute, target=target, reservations=reservations,
                    )
                    errors.extend(nested_errors)
                    if not nested_errors:
                        event_type = str(entry.get("event_type") or "").strip()
                        if event_type:
                            payload = dict(entry.get("event_data") or {})
                            payload.update({
                                "entry_id": str(entry.get("id") or ""),
                                "entry_label": str(entry.get("label") or ""),
                                "action_id": str(action.get("id") or ""),
                            })
                            self.events.publish(event_type, agent["id"], minute, payload, wake="configured")

    def _apply_recipe_results(
        self, agent: dict, action: dict, recipe_id: str | None, minute: int, errors: list[str],
    ) -> list[str]:
        if not recipe_id:
            return errors
        recipe = execution_recipe(self.store, action, recipe_id)
        if not recipe:
            return errors
        if reason := self.resources.recipe_output_limit_error(recipe, agent):
            return [*errors, reason]
        for output in recipe.get("outputs", []) or []:
            item = str(output.get("item"))
            agent.setdefault("inventory", {})[item] = agent["inventory"].get(item, 0) + output.get("quantity", 0)
        for effect in recipe.get("effects", []) or []:
            if error := effect_payload_error(effect, "recipe.effects"):
                return [*errors, error]
            effect_type = str(effect.get("type") or effect.get("op") or "")
            if effect_type == "entity_state_set":
                if error := self._set_entity_state(effect, agent["id"], f"recipe:{recipe_id}", minute):
                    errors.append(error)
            elif effect_type in {"capability.add_xp", "capability_xp"}:
                capability = effect.get("capability")
                if capability:
                    self.events.append("capability.evidence", agent["id"], minute, {"capability": str(capability), "source": f"recipe:{recipe_id}", "configured_delta": float(effect.get("value", 0) or 0), "requires_agent_review": True})
        return errors

    def _set_resident_controller(self, resident: dict[str, Any], controller: str, minute: int) -> str | None:
        previous = controller_mode(resident)
        if previous == "manual" or not resident.get("routine_bt_id"):
            return "only residents with an assigned routine can change controller"
        if previous == controller:
            return "resident already has this controller"
        metadata = self.store.repositories.metadata
        policy = (metadata.get("rules", {}) or {}).get("decision_policy") or {}
        cap = policy.get("max_model_residents")
        if controller == "llm" and cap is not None:
            active = sum(controller_mode(item) == "llm" for item in self.store.repositories.entities.list_agents())
            if active >= cap:
                return "all resident model slots are in use"
        resident["controller"] = controller
        if controller == "llm":
            resident["controller_fallback"] = "bt"
        else:
            resident.pop("controller_fallback", None)
        evolution = metadata.get("evolution", {}) or {}
        schedule = evolution.get("evolution", evolution).get("schedule") or {}
        self.store.repositories.evolution.sync_resident_cadence(resident, minute, schedule)
        self.events.publish(
            "resident.controller_changed", resident["id"], minute, {"before": previous, "after": controller}, wake="configured",
        )
        return None

    def _set_entity_state(
        self, effect: dict[str, Any], actor_id: str, action_id: str | None, minute: int,
    ) -> str | None:
        entity_ref = effect.get("entity_id") or effect.get("target_entity")
        state_key = str(effect.get("state") or effect.get("property") or "")
        if not state_key:
            return "entity_state_set requires a state field"
        entity = self.targets.named_entity(entity_ref)
        if entity is None:
            return f"entity_state_set target does not exist or is ambiguous: {entity_ref}"
        state = dict(entity.get("initial_state") or {})
        before = state.get(state_key)
        state[state_key] = effect["value"]
        entity["initial_state"] = state
        self.store.repositories.entities.put_entity(
            entity["id"], entity["entity_type"], entity["name"],
            {key: value for key, value in entity.items() if key not in {"id", "entity_type", "name"}},
        )
        self.events.append(
            "entity.state_changed", actor_id, minute,
            {"entity_id": entity["id"], "state": state_key, "before": before, "after": state[state_key], "action_id": action_id},
        )
        return None

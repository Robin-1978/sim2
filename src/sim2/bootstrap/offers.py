"""Validate and compile world-authored offers without registering one tree per choice."""

from __future__ import annotations

from jsonschema.exceptions import SchemaError, ValidationError

from ..behavior.bindings import departure_conditions
from ..behavior.offers import COMMON_TEMPLATES, bind_offer, common_template, port_validator
from ..world.action_variants import bind_action_kind
from .families import bind_row


def compile_offers(body: dict, templates: list, actions: list, locations: set[str], *,
                   registered_templates: dict | None = None) -> tuple[list, list]:
    plans = dict(registered_templates or {})
    for template in templates:
        if not isinstance(template, dict) or not isinstance(template.get("id"), str):
            raise ValueError("BT templates require an id")
        name = template["id"]
        if name in plans:
            raise ValueError(f"duplicate BT template {name}")
        if template.get("from") == "common":
            if set(template) != {"id", "from"} or name not in COMMON_TEMPLATES:
                raise ValueError(f"unknown or invalid common BT import {name}")
            template = common_template(name)
        elif name in COMMON_TEMPLATES or not isinstance(template.get("nodes"), list):
            raise ValueError(f"invalid BT template {name}")
        plans[name] = dict(template, template_only=True)
    validators = {}
    operations = {row["id"]: row for row in actions}
    offers = {}
    for source in body.get("offers", []):
        name = source["id"]
        try:
            if not isinstance(name, str) or not name or name in offers or name in plans or name in COMMON_TEMPLATES:
                raise ValueError("invalid or duplicate offer ID")
            offer = dict(source)
            for field, internal in (("label", "agent_label"), ("goals", "goal_tags"), ("inputs", "agent_parameters")):
                if field in offer:
                    offer[internal] = offer.pop(field)
            if not offer.get("agent_label") or "nodes" in offer or "binding" in offer:
                raise ValueError("expected a label and a BT reference")
            offer.setdefault("summary", offer["agent_label"])
            bt = offer["bt"]
            template = plans[bt]
            if bt not in validators:
                validators[bt] = port_validator(template)
            validators[bt].validate({**template.get("defaults", {}), **offer.get("args", {})})
            if body.get("travel_action"):
                offer.setdefault("travel_action", body["travel_action"])
            plan = bind_offer(offer, template)
            args = offer.get("args", {})
            pending = list(plan["nodes"])
            while pending:
                node = pending.pop()
                pending.extend(node.get("children", []))
                if node.get("type") != "action":
                    continue
                params = node.get("parameters", {})
                action = bind_action_kind(operations[node["action_id"]], params)
                schema = action.get("parameters") or {}
                extra = params.keys() - schema.keys()
                if extra:
                    raise ValueError(f"unknown arguments {sorted(extra)} on {action['id']}")
                for key, value in params.items():
                    if isinstance(value, str) and value.startswith("context."):
                        continue
                    spec = schema[key]
                    spec = spec if isinstance(spec, dict) else {"type": spec}
                    types = {"string": (str,), "integer": (int,), "number": (int, float),
                             "boolean": (bool,), "object": (dict,), "array": (list,)}
                    expected = types.get(spec.get("type"))
                    if expected and type(value) not in expected:
                        raise ValueError(f"{action['id']}.{key} must be {spec['type']}")
                    if type(value) in (int, float) and (value < spec.get("minimum", value)
                                                       or value > spec.get("maximum", value)):
                        raise ValueError(f"{action['id']}.{key} outside allowed range")
                    if action.get("requires_destination") and key == "location_id" and value not in locations:
                        raise ValueError(f"unknown destination {value}")
            inherit = offer.pop("inherit_action_conditions", False)
            if not isinstance(inherit, bool):
                raise ValueError("inherit_action_conditions must be boolean")
            if inherit:
                admission = template["admission"]
                call = args[admission["call"]]
                params = call.get("params", {})
                action = bind_action_kind(operations[call["action"]], params)
                checks = departure_conditions(action.get("preconditions", []), args.get(admission.get("destination")), params)
                offer["entry_conditions"] = [*offer.get("entry_conditions", []), *checks]
            offers[name] = offer
        except (KeyError, ValueError, TypeError, AttributeError, ValidationError, SchemaError) as exc:
            raise ValueError(f"offer {name}: {exc}") from exc
    return list(plans.values()), list(offers.values())

def bind_entity_profile(profile: dict, args: dict, actions: dict, templates: dict, locations: set) -> tuple[dict, dict | None]:
    """Compile a creation profile against the current instance catalog without mutating it."""
    offer = bind_row(profile["offer"], args)
    offer.update(grant_from=profile["grant_from"], source_entity=args["entity_id"], definition_source="entity_creation")
    changed = None
    if "settlement" in profile:
        settlement = bind_row(profile["settlement"], args)
        call = offer["args"][settlement["port"]]
        action = actions[call["action"]]
        kind = call["params"]["kind"]
        if kind in action["variants"]:
            raise ValueError(f"registered kind {kind} already exists")
        changed = dict(action, variants={**action["variants"], kind: settlement["terms"]})
        bind_action_kind(changed, call["params"])
        actions = actions | {action["id"]: changed}
    _, rows = compile_offers({"offers": [offer], "travel_action": profile.get("travel_action")}, [],
                             list(actions.values()), locations, registered_templates=templates)
    return rows[0], changed

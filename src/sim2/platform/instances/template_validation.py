"""Authoring-time validation of the single-object world template.

``validate_world_template`` reports every problem it finds, in section order,
so an author (or WorldBuilder) can fix a template in one pass.  Each ``check_*``
method owns one section of the template and appends to ``errors``; the checks
share the identifiers declared by earlier sections through the instance.
"""

from __future__ import annotations

import math
import re
from typing import Any

from ...world.agent_policies import PROTOCOLS, agent_objective_errors, role_protocol
from ...world.actions.conditions import ConditionEngine
from ...world.behavior.controllers import routine_error
from ...world.action_variants import bind_action_kind, resolve_action_reference
from ...world.behavior.offers import BehaviorCatalog
from ...world.behavior.plan import compile_behavior_plan, wait_minutes
from ...world.lifecycle import validate_incapacitation_rule
from ...dsl.expressions import parse_expression, reference_paths
from ...world.definition_compiler import (
    EFFECT_TYPES, action_conditions, action_structure_errors, condition_syntax_error, effect_payload_error, settlement_reference_errors,
)
from ...world.decision_facts import decision_facts_errors
from ...world.evolution.config import normalize_evolution_config
from ...world.evolution.agent_roles import actor_role_errors
from ...world.reservation_amounts import cost_section_errors, reservation_errors
from ...world.schema import attribute_field_errors
from ...world.rts.fair import Fair
from ...world.rts.openings import OpeningBook, fair_source
from ...world.rts.scenario import Scenario
from ...world.time import validate_day_phase_duration
from ...world.ui_text import validate_ui_text
from .artwork import decode_template_artwork
from .catalog_validation import validate_action_catalogs

COLLECTION_NAMES = (
    "attributes", "locations", "resources", "objects", "factions", "agents",
    "capabilities", "actions", "recipes", "behavior_trees", "relationships",
    "initial_events",
)
BEHAVIOR_NODE_TYPES = frozenset({"action", "subtree", "behavior", "sequence", "parallel", "selector", "condition", "wait"})
# State an agent carries without the world declaring it as an attribute.
STRUCTURAL_AGENT_STATE = frozenset({"location_id", "status", "injuries", "conditions", "active_bt_instance", "active_action", "remaining_minutes", "action_progress", "current_goal_id", "last_platform_result"})


def validate_rts_template(template: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    manifest = template.get("manifest")
    sources = manifest.get("sources") if isinstance(manifest, dict) else None
    expected = {"rts.yaml", "setting.yaml"}
    if "openings" in template:
        expected.add("openings.yaml")
        try:
            book = OpeningBook.model_validate(template["openings"])
            if name := fair_source(book.model_dump(), sources if isinstance(sources, list) else []):
                expected.add(name)
                Fair.model_validate(template.get("fair"))
            elif "fair" in template:
                errors.append("fair configuration needs an opening reference")
        except ValueError as exc:
            errors.append(str(exc))
    elif "fair" in template:
        errors.append("fair configuration needs an opening book")
    if (not isinstance(manifest, dict) or manifest.get("runtime") != "rts"
            or manifest.get("format_version") != 2 or not manifest.get("content_version")
            or not isinstance(sources, list) or len(sources) != len(expected)
            or not all(isinstance(source, str) for source in sources) or set(sources) != expected):
        errors.append("strategy template requires an RTS manifest with matching YAML sources")
    setting = template.get("setting")
    if not isinstance(setting, dict) or not setting.get("name"):
        errors.append("strategy template requires a settings title")
    else:
        errors.extend(validate_ui_text(setting.get("ui_text")))
    try:
        Scenario.model_validate(template.get("scenario"))
    except ValueError as exc:
        errors.append(str(exc))
    return {"valid": not errors, "errors": errors}


def validate_world_template(
    template: dict[str, Any], *, catalog: BehaviorCatalog | None = None,
) -> dict[str, Any]:
    """Validate the single-object authoring format used by WorldBuilder."""

    if not isinstance(template, dict):
        return {"valid": False, "errors": ["template must be an object"]}
    if template.get("runtime") == "rts":
        return validate_rts_template(template)
    if isinstance(template.get("rules"), dict) and template["rules"].get("entity_intents") and "offers" not in template:
        return {"valid": False, "errors": ["entity_intents requires an intent catalog and registered BT templates"]}
    if "offers" in template:
        from .offers import bind_entity_profile, compile_offers
        try:
            locations = {item["id"] for item in template.get("locations", [])}
            if catalog is None:
                plans, choices = compile_offers(
                    template, template.get("bt_templates", []), template.get("actions", []), locations,
                )
                catalog = BehaviorCatalog(plans, choices)
            else:
                plans = list(catalog.templates.values())
                choices = list(catalog.entries.values())
            profiles = (template.get("rules") or {}).get("entity_intents", {})
            if not isinstance(profiles, dict):
                raise ValueError("entity_intents must map names to creation profiles")
            grants = {**{row["id"]: row for row in template.get("behavior_trees", [])}, **catalog.entries}
            actions = {a["id"]: a for a in template.get("actions", [])}
            samples = []
            for name, profile in profiles.items():
                if (not isinstance(profile, dict) or not isinstance(profile.get("entity_types"), list)
                        or not profile["entity_types"] or not all(isinstance(v, str) for v in profile["entity_types"])
                        or profile.get("grant_from") not in grants or grants[profile["grant_from"]].get("controller_only")
                        or not all(isinstance(profile.get(key, {}), dict) for key in ("match", "exclude", "auto_when"))
                        or not isinstance(profile.get("automatic", False), bool)
                        or not isinstance(profile.get("requires_args", []), list)
                        or set(profile.get("requires_args", [])) - {"entity_id", "entity_name", "location_id"}):
                    raise ValueError(f"invalid entity intent profile {name}")
                sample = "__creation_sample_" + name
                args = {"entity_id": sample, "entity_name": "sample", "location_id": next(iter(locations), sample)}
                offer, changed = bind_entity_profile(profile, args, actions, catalog.templates, locations | {sample})
                samples.append(offer)
                if changed:
                    actions[changed["id"]] = changed
            if profiles:
                # Check the generated Action effects and BT nodes with the same validators as authored content.
                template = {**template, "actions": list(actions.values())}
                choices = [*choices, *samples]
            template = {**template, "behavior_trees": [*template.get("behavior_trees", []), *BehaviorCatalog(plans, choices).values()]}
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            return {"valid": False, "errors": [f"offers: {exc}"]}
    return _TemplateChecks(template).run()


class _TemplateChecks:
    def __init__(self, template: dict[str, Any]) -> None:
        self.template = template
        self.errors: list[str] = []
        self.world = template.get("world")
        self.rules: dict[str, Any] = template.get("rules") if isinstance(template.get("rules"), dict) else {}
        self.condition_engine = ConditionEngine(self.rules)
        self.collections: dict[str, list[dict[str, Any]]] = {}
        self.world_properties: dict[str, Any] = {}

    def run(self) -> dict[str, Any]:
        self.check_header()
        self.check_collections()
        self.derive_identifiers()
        self.check_required_collections()
        self.check_world_properties()
        self.check_market_quotes()
        self.check_model_request_budget()
        self.check_progression()
        self.check_attributes()
        self.check_role_protocols()
        self.check_locations()
        self.check_resources_and_objects()
        self.check_location_connectivity()
        self.check_actions()
        self.check_action_catalogs()
        self.check_holding_markets()
        self.check_behaviors()
        self.check_agents()
        self.check_resident_conversations()
        self.check_recipes()
        self.check_context_rules()
        self.check_memory_rules()
        self.check_vital_and_needs()
        self.check_minute_effects()
        self.check_relationships()
        self.check_initial_events()
        try:
            evolution = normalize_evolution_config(self.template.get("evolution"))
            for actor in self.collections["agents"]:
                self.errors.extend(f"agent {actor.get('id')} {error}" for error in actor_role_errors(evolution, actor))
        except (TypeError, ValueError) as exc:
            self.errors.append(f"evolution: {exc}")
        return {"valid": not self.errors, "errors": list(dict.fromkeys(self.errors))}

    # ------------------------------------------------------------------ shape

    def check_header(self) -> None:
        world = self.world
        if not isinstance(world, dict) or not str(world.get("id") or "").strip():
            self.errors.append("world.id is required")
        if isinstance(world, dict):
            self.errors.extend(error.replace("ui_text", "world.ui_text", 1) for error in validate_ui_text(world.get("ui_text")))
            try:
                decode_template_artwork(world)
            except ValueError as exc:
                self.errors.append(str(exc))
        if self.template.get("template_version") is not None and not isinstance(self.template.get("template_version"), str):
            self.errors.append("template_version must be a string")

    def check_collections(self) -> None:
        for key in COLLECTION_NAMES:
            value = self.template.get(key, [])
            if not isinstance(value, list):
                self.errors.append(f"{key} must be a list")
                value = []
            self.collections[key] = [item for item in value if isinstance(item, dict)]
            if len(self.collections[key]) != len(value):
                self.errors.append(f"{key} entries must be objects")
            ids = [str(item.get("id") or "") for item in self.collections[key] if key != "relationships"]
            if any(not value for value in ids):
                self.errors.append(f"{key} entries require non-empty ids")
            if len(ids) != len(set(ids)):
                self.errors.append(f"duplicate id in {key}")

    def derive_identifiers(self) -> None:
        def ids_of(collection: str) -> set[str]:
            return {str(item.get("id")) for item in self.collections[collection]}

        def attribute_ids_of(kind: str) -> set[str]:
            return {str(item.get("id")) for item in self.collections["attributes"] if item.get("kind") == kind}

        self.attribute_ids = ids_of("attributes")
        self.location_ids = ids_of("locations")
        self.faction_ids = ids_of("factions")
        self.agent_ids = ids_of("agents")
        self.action_ids = ids_of("actions")
        self.behavior_ids = ids_of("behavior_trees")
        self.capability_ids = ids_of("capabilities")
        self.resources = ids_of("resources") | {str(item.get("name")) for item in self.collections["resources"] if item.get("name")}
        self.state_ids = attribute_ids_of("state")
        self.text_state_ids = {row["id"] for row in self.collections["attributes"]
                               if isinstance(row.get("id"), str) and row.get("kind") == "state" and isinstance(row.get("default"), str)}
        self.need_ids = attribute_ids_of("need")

    def check_required_collections(self) -> None:
        for required_collection in ("attributes", "locations", "agents", "actions", "behavior_trees"):
            if not self.collections[required_collection]:
                self.errors.append(f"{required_collection} must contain at least one entry")

    def check_world_properties(self) -> None:
        world = self.world
        world_properties = (world or {}).get("properties", {}) if isinstance(world, dict) else {}
        if not isinstance(world_properties, dict):
            self.errors.append("world.properties must be an object")
            world_properties = {}
        self.world_properties = world_properties
        duplicate_scopes = self.attribute_ids & {str(key) for key in world_properties}
        if duplicate_scopes:
            self.errors.append("character attributes and world properties must use distinct ids: " + ", ".join(sorted(duplicate_scopes)))

    # --------------------------------------------------------------- progression

    def check_progression(self) -> None:
        errors = self.errors
        progression = self.rules.get("progression", [])
        if progression is None:
            progression = []
        if not isinstance(progression, list):
            errors.append("rules.progression must be a list")
            progression = []
        known_audience_ids = self.agent_ids | {"player"} | {
            str(item.get("name")) for item in self.collections["agents"] if item.get("name")
        }
        progression_ids: set[str] = set()
        for index, stage in enumerate(progression):
            if not isinstance(stage, dict):
                errors.append(f"rules.progression[{index}] must be an object")
                continue
            stage_id = str(stage.get("id") or "").strip()
            owner = f"progression stage {stage_id or index}"
            if not stage_id:
                errors.append(f"rules.progression[{index}] requires a non-empty id")
            elif stage_id in progression_ids:
                errors.append(f"duplicate progression stage id: {stage_id}")
            progression_ids.add(stage_id)
            audience = stage.get("audience", [])
            if audience is None:
                audience = []
            if not isinstance(audience, list) or any(not isinstance(item, str) or not item for item in audience):
                errors.append(f"{owner}.audience must be a list of agent ids or names")
            else:
                for recipient in audience:
                    if recipient not in known_audience_ids:
                        errors.append(f"{owner} references unknown audience member {recipient}")
            referenced_behaviors: list[str] = []
            for field in ("target_behaviors", "support_behaviors"):
                values = stage.get(field, [])
                if values is None:
                    values = []
                if not isinstance(values, list) or any(not isinstance(item, str) or not item for item in values):
                    errors.append(f"{owner}.{field} must be a list of behavior ids")
                    continue
                referenced_behaviors.extend(values)
                for behavior_id in values:
                    if behavior_id not in self.behavior_ids:
                        errors.append(f"{owner} references unknown behavior {behavior_id}")
            if not referenced_behaviors:
                errors.append(f"{owner} must name at least one target or support behavior")
            contract = stage.get("complete_when")
            if contract is None and stage.get("visible_when"):
                self.check_expression(stage["visible_when"], f"{owner} visibility")
                continue
            if not isinstance(contract, dict):
                errors.append(f"{owner}.complete_when must be an object")
                continue
            self._check_completion_contract(contract, owner)

    def _check_completion_contract(self, contract: dict[str, Any], owner: str) -> None:
        errors = self.errors
        event_type = str(contract.get("event_type") or "").strip()
        if not event_type:
            errors.append(f"{owner}.complete_when.event_type is required")
        count = contract.get("count", 1)
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            errors.append(f"{owner}.complete_when.count must be a positive integer")
        match = contract.get("match", {})
        if not isinstance(match, dict) or any(
            not re.fullmatch(r"[A-Za-z0-9_]+", str(key)) for key in match
        ):
            errors.append(f"{owner}.complete_when.match must use flat identifier keys")
        distinct_by = contract.get("distinct_by", [])
        if distinct_by is None:
            distinct_by = []
        if not isinstance(distinct_by, list) or any(
            not isinstance(item, str) or not re.fullmatch(r"[A-Za-z0-9_]+", item)
            for item in distinct_by
        ):
            errors.append(f"{owner}.complete_when.distinct_by must be a list of flat identifier fields")

    # ------------------------------------------------------- attributes, places

    def check_role_protocols(self) -> None:
        prompts = self.template.get("prompts", {})
        agent = prompts.get("agent", {}) if isinstance(prompts, dict) else {}
        evolution = self.template.get("evolution") or {}
        root = evolution.get("evolution", evolution) if isinstance(evolution, dict) else {}
        configured = root.get("agent_roles", {}) if isinstance(root, dict) else {}
        roles = configured.keys() if isinstance(configured, dict) else ()
        if isinstance(agent, dict):
            self.errors.extend(agent_objective_errors(agent, roles))
        settings = agent.get("agent_prompt", agent) if isinstance(agent, dict) else {}
        if isinstance(settings, dict) and "tool_policy" in settings:
            self.errors.append("agent_prompt.tool_policy is retired; declare tools in evolution.agent_roles")
        protocols = settings.get("protocol", {}) if isinstance(settings, dict) else None
        if not isinstance(protocols, dict):
            self.errors.append("agent_prompt.protocol must map roles to instructions")
            return
        for role in protocols:
            if configured and role not in PROTOCOLS and role not in roles:
                self.errors.append(f"unknown agent_prompt.protocol role: {role}")
                continue
            try:
                role_protocol(agent, role)
            except ValueError as exc:
                self.errors.append(str(exc))

    def check_attributes(self) -> None:
        errors = self.errors
        for attribute in self.collections["attributes"]:
            errors.extend(attribute_field_errors(attribute))
            minimum, maximum, default = attribute.get("min"), attribute.get("max"), attribute.get("default")
            if all(isinstance(value, (int, float)) for value in (minimum, maximum, default)):
                if float(minimum) >= float(maximum):
                    errors.append(f"attribute {attribute.get('id')} min must be lower than max")
                if not float(minimum) <= float(default) <= float(maximum):
                    errors.append(f"attribute {attribute.get('id')} default must be within its range")

    def check_locations(self) -> None:
        errors = self.errors
        ui = self.world.get("ui") if isinstance(self.world, dict) else None
        if isinstance(ui, dict) and "portrait_style" in ui:
            style = ui["portrait_style"]
            if not isinstance(style, str) or not 0 < len(style.strip()) <= 500:
                errors.append("world.ui.portrait_style needs 1 to 500 characters")
        scene_art = ui.get("scene_art") if isinstance(ui, dict) else None
        if isinstance(scene_art, dict):
            for location_id in scene_art:
                if location_id not in self.location_ids:
                    errors.append(f"world.ui.scene_art references unknown location {location_id}")
        portraits = ui.get("portrait_art") if isinstance(ui, dict) else None
        if isinstance(portraits, dict):
            for actor_id in portraits:
                if actor_id not in self.agent_ids:
                    errors.append(f"world.ui.portrait_art references unknown resident {actor_id}")
        if isinstance(ui, dict) and "portrait_slots" in ui:
            slots = ui["portrait_slots"]
            if not isinstance(slots, dict) or any(
                actor not in self.agent_ids or type(slot) is not int or not 0 <= slot < 36
                for actor, slot in slots.items()
            ):
                errors.append("world.ui.portrait_slots needs known residents and integer slots from 0 to 35")
        if isinstance(ui, dict) and "street_scene" in ui:
            self.check_street_scene(ui["street_scene"])
        if isinstance(ui, dict) and "action_guide" in ui:
            self.check_action_guide(ui["action_guide"])
        if isinstance(ui, dict) and "pursuits" in ui:
            self.check_pursuits(ui["pursuits"])
        if isinstance(ui, dict):
            self.check_player_scene(ui)
            if "encounters" in ui:
                self.check_encounters(ui["encounters"])
        travel = self.rules.get("travel") or {}
        observed_routes = travel.get("observed_routes", []) if isinstance(travel, dict) else []
        if not isinstance(observed_routes, list):
            errors.append("travel.observed_routes must be a list")
        else:
            for route in observed_routes:
                if (not isinstance(route, dict) or not all(isinstance(route.get(key), str) and route[key]
                        for key in ("from", "to", "when", "summary"))
                        or route["from"] == route["to"] or {route["from"], route["to"]} - self.location_ids
                        or type(route.get("max_minutes")) is not int or route["max_minutes"] <= 0):
                    errors.append("travel.observed_routes needs distinct known locations, a positive time, a condition and a summary")
                    continue
                self.check_expression(route["when"], "travel.observed_routes")
        for location in self.collections["locations"]:
            if not isinstance(location.get("routes"), list):
                errors.append(f"location {location.get('id')} must declare routes as a list")
            for route in location.get("routes", []) or []:
                if str(route) not in self.location_ids:
                    errors.append(f"location {location.get('id')} references unknown route {route}")
            route_distances = location.get("route_distances", {})
            if route_distances is not None and not isinstance(route_distances, dict):
                errors.append(f"location {location.get('id')} route_distances must be an object")
            elif isinstance(route_distances, dict):
                for route, distance in route_distances.items():
                    if str(route) not in {str(item) for item in (location.get("routes", []) or [])}:
                        errors.append(f"location {location.get('id')} route_distances references non-route {route}")
                    if isinstance(distance, bool) or not isinstance(distance, (int, float)) or float(distance) <= 0:
                        errors.append(f"location {location.get('id')} route distance for {route} must be positive")

    def valid_receipt_action(self, ref: Any) -> bool:
        if isinstance(ref, str):
            return ref in self.action_ids
        if isinstance(ref, dict) and set(ref) == {"action", "kind"}:
            return any(row["id"] == ref["action"] and isinstance(ref["kind"], str) and ref["kind"] in row.get("variants", {})
                       for row in self.collections["actions"])
        return False

    def check_action_guide(self, value: Any) -> None:
        groups = value.get("groups") if isinstance(value, dict) else None
        entries = value.get("entries") if isinstance(value, dict) else None
        if not isinstance(groups, dict) or not isinstance(entries, list) or not all(
            isinstance(label, str) and label.strip() for label in groups.values()
        ):
            self.errors.append("world.ui.action_guide needs a groups label map and entries list")
            return
        entry_ids = set()
        actions_by_id = {row["id"]: row for row in self.collections["actions"] if "id" in row}
        for entry in entries:
            if not isinstance(entry, dict) or not all(
                isinstance(entry.get(field), str) and entry[field].strip()
                for field in ("behavior", "group", "label", "button", "purpose")
            ):
                self.errors.append("action_guide entries need a behavior, group, label, button and purpose")
                continue
            behavior_id = entry["behavior"]
            if behavior_id in entry_ids or behavior_id not in self.behavior_ids or entry["group"] not in groups:
                self.errors.append(f"action_guide {behavior_id} needs a unique known behavior and a known group")
            entry_ids.add(behavior_id)
            actions, places = entry.get("actions"), entry.get("places")
            if (not isinstance(actions, list) or not 1 <= len(actions) <= 2
                    or not isinstance(places, list) or len(places) != len(actions)
                    or any(not isinstance(key, str) or key not in self.location_ids for key in places)):
                self.errors.append(f"action_guide {behavior_id} needs one or two known actions and matching places")
            else:
                for step in actions:
                    try:
                        if not resolve_action_reference(actions_by_id, step):
                            self.errors.append(f"action_guide {behavior_id}: unknown action {step}")
                    except ValueError as error:
                        self.errors.append(f"action_guide {behavior_id}: {error}")
            purchase = entry.get("purchase")
            if purchase is not None:
                try:
                    if not resolve_action_reference(actions_by_id, purchase):
                        self.errors.append(f"action_guide {behavior_id}.purchase needs a known action")
                except ValueError as error:
                    self.errors.append(f"action_guide {behavior_id}.purchase: {error}")
            if "production_quote" in entry:
                quote = entry["production_quote"]
                purchases = quote.get("purchases") if isinstance(quote, dict) else None
                material_sales = quote.get("material_sales", []) if isinstance(quote, dict) else None
                if (not isinstance(purchases, list) or not purchases or not isinstance(material_sales, list)
                        or not isinstance(quote.get("stock"), str) or not quote["stock"]):
                    self.errors.append(f"action_guide {behavior_id}.production_quote needs a stock and purchase actions")
                else:
                    try:
                        if not all(resolve_action_reference(actions_by_id, ref) for ref in [quote.get("sale"), *purchases, *material_sales]):
                            self.errors.append(f"action_guide {behavior_id}.production_quote needs known sale and purchase actions")
                    except ValueError as error:
                        self.errors.append(f"action_guide {behavior_id}.production_quote: {error}")
            for field in ("action_variant", "purchase_variant"):
                variant = entry.get(field)
                if field not in entry:
                    continue
                try:
                    known_action = isinstance(variant, dict) and resolve_action_reference(actions_by_id, variant.get("action"))
                except ValueError:
                    known_action = False
                if not known_action or not isinstance(variant.get("when"), str):
                    self.errors.append(f"action_guide {behavior_id}.{field} needs a known action and condition")
                    continue
                self.check_expression(variant["when"], f"action_guide {behavior_id}.{field}")
            if "crossing" in entry:
                try:
                    crossing = resolve_action_reference(actions_by_id, entry["crossing"])
                except ValueError as error:
                    self.errors.append(f"action_guide {behavior_id}.crossing: {error}")
                    crossing = {}
                destination = next((effect.get("location_id") for effect in crossing.get("effects", [])
                                    if effect.get("type") == "location_set"), None)
                if destination not in self.location_ids or not isinstance(crossing.get("duration", {}).get("minutes"), int):
                    self.errors.append(f"action_guide {behavior_id}.crossing needs a destination and fixed duration")
            if "done_when" in entry:
                condition = entry["done_when"]
                if not isinstance(condition, str) or condition_syntax_error(condition):
                    self.errors.append(f"action_guide {behavior_id}.done_when needs a condition")
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            related = entry.get("related", [])
            if not isinstance(related, list) or any(not isinstance(key, str) or key not in entry_ids for key in related):
                self.errors.append(f"action_guide {entry.get('behavior')} links to an unknown guide entry")

    def check_player_scene(self, ui: dict) -> None:
        palette = ui.get("palette")
        if palette is not None and (not isinstance(palette, dict) or any(
            key not in {"ink", "panel", "gold", "paper", "seal"}
            or not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value)
            for key, value in palette.items()
        )):
            self.errors.append("world.ui.palette needs supported colors in #RRGGBB format")
        opening = ui.get("opening_choices")
        if opening is not None:
            if (not isinstance(opening, dict) or not isinstance(opening.get("location"), str)
                    or opening["location"] not in self.location_ids or not isinstance(opening.get("intro"), str)):
                self.errors.append("world.ui.opening_choices needs a known location and introduction")
            else:
                choices = opening.get("choices")
                behaviors = {f"behavior:{key}" for key in self.behavior_ids}
                pursuits = ui.get("pursuits")
                if not isinstance(choices, list) or not choices or any(
                    not isinstance(choice, dict)
                    or not all(isinstance(choice.get(key), str) and choice[key].strip() for key in ("ref", "label", "text"))
                    or choice["ref"] not in behaviors
                    or ("location_id" in choice and (
                        not isinstance(choice["location_id"], str) or choice["location_id"] not in self.location_ids
                    ))
                    or ("pursuit" in choice and (
                        not isinstance(pursuits, dict) or not isinstance(choice["pursuit"], str)
                        or choice["pursuit"] not in pursuits
                    ))
                    for choice in choices
                ):
                    self.errors.append("world.ui.opening_choices needs labeled behavior references and known pursuits and destinations")
        visits = ui.get("return_visits", [])
        if not isinstance(visits, list) or any(
            not isinstance(visit, dict)
            or not all(isinstance(visit.get(key), str) and visit[key].strip()
                       for key in ("event", "resident", "location", "player_field", "text"))
            or visit["resident"] not in self.agent_ids or visit["location"] not in self.location_ids
            or not isinstance(visit.get("match", {}), dict)
            or any(type(value) not in (str, int, bool, float) for value in visit.get("match", {}).values())
            for visit in visits
        ):
            self.errors.append("world.ui.return_visits needs a source event, player field, known resident and location")

    def check_encounters(self, encounters: Any) -> None:
        if not isinstance(encounters, dict) or len(encounters) > 4:
            self.errors.append("world.ui.encounters needs a map of up to four encounters")
            return

        def known_list(values: Any, known: set[str]) -> bool:
            return isinstance(values, list) and all(isinstance(value, str) and value in known for value in values)

        def text(value: Any) -> bool:
            return isinstance(value, str) and bool(value.strip())

        behaviors = {f"behavior:{key}" for key in self.behavior_ids}
        for key, spec in encounters.items():
            label = f"world.ui.encounters.{key}"
            if (not text(key) or not isinstance(spec, dict) or not text(spec.get("title"))
                    or not known_list(spec.get("notice_at"), self.location_ids)
                    or not isinstance(spec.get("stages"), list) or not 1 <= len(spec["stages"]) <= 16):
                self.errors.append(f"{label} needs a title, known notice locations and 1–16 stages")
                continue
            for stage in spec["stages"]:
                if (not isinstance(stage, dict) or not all(text(stage.get(field)) for field in ("title", "text", "location"))
                        or stage["location"] not in self.location_ids
                        or not known_list(stage.get("residents", []), self.agent_ids)):
                    self.errors.append(f"{label} stage needs a title, text, known location and known residents")
                    continue
                match = stage.get("match", {})
                if (not isinstance(match, dict)
                        or any(not text(field) or type(value) not in (str, int, bool, float) for field, value in match.items())
                        or ("event" in stage and not text(stage["event"]))
                        or ("player_field" in stage and not text(stage["player_field"]))
                        or (not stage.get("event") and (match or stage.get("history_only") or "player_field" in stage))):
                    self.errors.append(f"{label} stage needs a valid public event selector")
                if "when" in stage:
                    if text(stage["when"]):
                        self.check_expression(stage["when"], label)
                    else:
                        self.errors.append(f"{label} stage needs a condition expression")
                if "deadline" in stage:
                    deadline = stage["deadline"]
                    if (not isinstance(deadline, dict) or not text(deadline.get("property"))
                            or type(self.world_properties.get(deadline["property"])) is not int
                            or type(deadline.get("minutes")) is not int or deadline["minutes"] <= 0):
                        self.errors.append(f"{label} deadline needs an integer world property and a positive duration")
                choices = stage.get("choices", [])
                if not isinstance(choices, list) or any(
                    not isinstance(choice, dict)
                    or not all(text(choice.get(field)) for field in ("ref", "label", "location"))
                    or choice["ref"] not in behaviors or choice["location"] not in self.location_ids
                    for choice in choices
                ):
                    self.errors.append(f"{label} choices need a known behavior, location and label")

    def check_pursuits(self, pursuits: Any) -> None:
        if not isinstance(pursuits, dict):
            self.errors.append("world.ui.pursuits must be a map")
            return
        for key, pursuit in pursuits.items():
            owner = f"world.ui.pursuits.{key}"
            if not isinstance(pursuit, dict) or not isinstance(pursuit.get("label"), str) or not pursuit["label"].strip():
                self.errors.append(f"{owner} needs a label")
                continue
            self.check_expression(pursuit.get("prefer_when"), owner)
            stages = pursuit.get("stages")
            if not isinstance(stages, list) or not stages:
                self.errors.append(f"{owner} needs stages")
                continue
            for index, stage in enumerate(stages):
                if not isinstance(stage, dict) or not all(isinstance(stage.get(k), str) and stage[k].strip() for k in ("title", "text")):
                    self.errors.append(f"{owner} stage needs a title and text")
                    continue
                if bool(stage.get("when")) != (index < len(stages) - 1):
                    self.errors.append(f"{owner} needs conditional stages followed by a fallback")
                if "preview" in stage and not isinstance(stage["preview"], str):
                    self.errors.append(f"{owner} stage preview must be text")
                self.check_expression(stage.get("when"), owner)
                actions = stage.get("actions")
                if not isinstance(actions, list) or not actions or any(not isinstance(a, str) or a not in self.behavior_ids for a in actions):
                    self.errors.append(f"{owner} stage needs known behaviors")

    def check_resident_conversations(self) -> None:
        conversations = self.rules.get("resident_conversations") or {}
        if not isinstance(conversations, dict):
            return
        default = conversations.get("default") or {}
        if isinstance(default, dict):
            self.check_conversation_topics("default", default.get("topics", {}))
        profiles = conversations.get("residents") or {}
        if not isinstance(profiles, dict):
            return
        for resident, profile in profiles.items():
            if not isinstance(profile, dict):
                continue
            self.check_conversation_topics(resident, profile.get("topics", {}))
            if "personal_request" not in profile:
                continue
            spec = profile["personal_request"]
            label = f"resident_conversations.{resident}.personal_request"
            fields = ("invitation", "prompt", "when", "state_property")
            if (not isinstance(spec, dict) or resident not in self.agent_ids
                or not all(isinstance(spec.get(key), str) and spec[key].strip() for key in fields)):
                self.errors.append(f"{label} needs a known resident, invitation, prompt, condition and state property")
                continue
            if spec["state_property"] not in self.world_properties:
                self.errors.append(f"{label} needs a declared world property")
            self.check_expression(spec["when"], label)
            choices = spec.get("choices")
            if (not isinstance(choices, list) or not choices or any(
                not isinstance(row, dict) or not isinstance(row.get("behavior"), str)
                or row["behavior"] not in self.behavior_ids or not str(row.get("label") or "").strip()
                for row in choices
            )):
                self.errors.append(f"{label} needs labeled choices with known behavior IDs")
            outcomes = spec.get("outcomes")
            if (not isinstance(outcomes, list) or not outcomes or any(
                not isinstance(row, dict) or type(row.get("value")) is not int or row["value"] <= 0
                or not isinstance(row.get("reply"), str) or not row["reply"].strip() for row in outcomes
            )):
                self.errors.append(f"{label} needs positive integer outcomes with replies")

    def check_conversation_topics(self, resident: str, topics: Any) -> None:
        if not isinstance(topics, dict):
            self.errors.append(f"resident_conversations.{resident}.topics must be an object")
            return
        for key, entry in topics.items():
            label = f"resident_conversations.{resident}.topics.{key}"
            if not isinstance(entry, dict):
                self.errors.append(f"{label} must be an object")
                continue
            phrases = entry.get("phrases", [])
            if not isinstance(phrases, list) or any(not isinstance(p, str) or not p.strip() for p in phrases):
                self.errors.append(f"{label}.phrases must list nonempty strings")
            lines = entry.get("lines", [])
            if not isinstance(lines, list) or any(not isinstance(line, dict) for line in lines):
                self.errors.append(f"{label}.lines must list reply objects")
                continue
            for line in lines:
                if "offer" not in line:
                    continue
                offer = line["offer"]
                if not isinstance(offer, dict) or set(offer) != {"give", "want"} or any(
                    not isinstance(bundle, dict) or not bundle or any(
                        not isinstance(item, str) or not item.strip() or type(quantity) is not int or quantity <= 0
                        for item, quantity in bundle.items()
                    ) for bundle in offer.values()
                ):
                    self.errors.append(f"{label}.offer needs positive give and want quantities")

    def check_street_scene(self, value: Any) -> None:
        if not isinstance(value, dict) or not isinstance(value.get("places"), dict):
            self.errors.append("world.ui.street_scene must declare a places object")
            return
        if "gathering" in value:
            self.check_gathering(value["gathering"])
        stock_ids = {str(resource.get("id")) for resource in self.collections["resources"]}
        if not isinstance(value.get("default_stocks", []), list) or any(
            not isinstance(stock, str) or stock not in stock_ids for stock in value.get("default_stocks", [])
        ):
            self.errors.append("street_scene.default_stocks needs known resources")
        for location_id, place in value["places"].items():
            if location_id not in self.location_ids or not isinstance(place, dict):
                self.errors.append(f"street_scene.places requires a known location: {location_id}")
                continue
            if "worksite" in place:
                self.check_worksite(place["worksite"], f"street_scene.places.{location_id}.worksite")
            host = place.get("host")
            if host and (not isinstance(host, str) or host not in self.agent_ids):
                self.errors.append(f"street_scene.places.{location_id} references an unknown resident")
            stocks = place.get("stocks", [])
            if not isinstance(stocks, list):
                self.errors.append(f"street_scene.places.{location_id} needs known resources in stocks")
            else:
                for stock in stocks:
                    stock_id = stock.get("id") if isinstance(stock, dict) else stock
                    if not isinstance(stock_id, str) or stock_id not in stock_ids:
                        self.errors.append(f"street_scene.places.{location_id} needs known resources in stocks")
                    elif isinstance(stock, dict):
                        condition = stock.get("when")
                        if not isinstance(condition, str) or not condition:
                            self.errors.append(f"street_scene.places.{location_id} stock {stock_id} needs a condition")
                        else:
                            self.check_expression(condition, f"street_scene.places.{location_id} stock {stock_id}")
            highlights = place.get("highlights", [])
            if not isinstance(highlights, list):
                self.errors.append(f"street_scene.places.{location_id} highlights must be a list")
            else:
                for highlight in highlights:
                    if not isinstance(highlight, dict) or not all(
                        isinstance(highlight.get(field), str) and highlight[field] for field in ("when", "label")
                    ):
                        self.errors.append(f"street_scene.places.{location_id} highlight needs a condition and label")
                        continue
                    self.check_expression(highlight["when"], f"street_scene.places.{location_id} highlight")
                    choices = highlight.get("choices", [])
                    if not isinstance(choices, list) or any(
                        not isinstance(choice, dict) or not isinstance(choice.get("label"), str)
                        or not choice["label"].strip() or not isinstance(choice.get("behavior"), str)
                        or choice["behavior"] not in self.behavior_ids for choice in choices
                    ):
                        self.errors.append(f"street_scene.places.{location_id} highlight choices need known behaviors and labels")
                    name_property = highlight.get("name_property")
                    if name_property is not None and (not isinstance(name_property, str) or name_property not in self.world_properties):
                        self.errors.append(f"street_scene.places.{location_id} highlight has unknown name_property")
            if not isinstance(place.get("at", {}), dict) or not isinstance(place.get("receipts", []), list):
                self.errors.append(f"street_scene.places.{location_id} needs a phase map and a list of receipts")
                continue
            for receipt in place.get("receipts", []):
                if (not isinstance(receipt, dict) or not all(isinstance(receipt.get(field), str) and receipt[field]
                                                            for field in ("type", "text"))
                        or not isinstance(receipt.get("actions", []), list)
                        or any(not self.valid_receipt_action(ref) for ref in receipt.get("actions", []))):
                    self.errors.append(f"street_scene.places.{location_id} needs receipt types, text and known actions")
        offers = value.get("offers", {})
        if not isinstance(offers, dict):
            self.errors.append("street_scene.offers must map behavior references to notes")
            return
        for ref, offer in offers.items():
            if (not isinstance(ref, str) or not ref.startswith("behavior:") or ref.removeprefix("behavior:") not in self.behavior_ids
                    or not isinstance(offer, dict) or not all(isinstance(offer.get(key), str) and offer[key] for key in ("author", "message"))):
                self.errors.append(f"street_scene offer {ref} needs a known behavior, an author and a message")

    def check_resources_and_objects(self) -> None:
        errors = self.errors
        for item in self.collections["objects"]:
            if not str(item.get("type") or "").strip():
                errors.append(f"{item.get('id')} requires a non-empty type")
        for item in self.collections["resources"] + self.collections["objects"]:
            location_id = item.get("location_id") or (item.get("initial_state") or {}).get("location_id")
            if location_id and str(location_id) not in self.location_ids:
                errors.append(f"{item.get('id')} references unknown location {location_id}")

    def check_location_connectivity(self) -> None:
        visible_locations = [item for item in self.collections["locations"] if item.get("public") != "hidden"]
        if len(visible_locations) > 1:
            for location in visible_locations:
                if not location.get("routes"):
                    self.errors.append(f"visible location {location.get('id')} must connect to at least one route")

    # ------------------------------------------------- expressions and effects

    def check_art_point(self, row: dict[str, Any], owner: str) -> None:
        if "art_point" in row:
            point = row["art_point"]
            if (not isinstance(point, list) or len(point) != 2
                    or not all(type(n) in (int, float) and 0 <= n <= 100 for n in point)):
                self.errors.append(f"{owner}.art_point needs two percentages from 0 to 100")

    def check_worksite(self, spec: Any, label: str) -> None:
        if not isinstance(spec, dict) or not isinstance(spec.get("title"), str) or not spec["title"].strip():
            self.errors.append(f"{label} needs a title")
            return
        self.check_art_point(spec, label)
        actions = spec.get("actions")
        if not isinstance(actions, list) or not actions or any(
            not isinstance(row, dict) or not isinstance(row.get("ref"), str) or row["ref"] not in self.behavior_ids
            or not isinstance(row.get("label"), str) or not row["label"].strip()
            or ("repeat_label" in row and not isinstance(row["repeat_label"], str)) for row in actions
        ):
            self.errors.append(f"{label}.actions needs known behaviors with labels")
        metrics = spec.get("metrics", [])
        if not isinstance(metrics, list) or any(
            not isinstance(row, dict) or not isinstance(row.get("label"), str)
            or ("item" in row) == ("property" in row)
            or ("item" in row and not isinstance(row["item"], str))
            or ("property" in row and (not isinstance(row["property"], str) or row["property"] not in self.world_properties))
            for row in metrics
        ):
            self.errors.append(f"{label}.metrics needs labeled items or known world properties")

    def check_gathering(self, spec: Any) -> None:
        label = "street_scene.gathering"
        if (not isinstance(spec, dict) or not isinstance(spec.get("title"), str)
            or not isinstance(spec.get("location"), str) or spec["location"] not in self.location_ids
            or not isinstance(spec.get("receipts"), list) or not spec["receipts"]
            or not all(isinstance(key, str) and key for key in spec["receipts"])
            or not isinstance(spec.get("stalls"), list) or not spec["stalls"]):
            self.errors.append(f"{label} needs a title, visible location, receipt types and stalls")
            return
        values = [self.world_properties.get(str(spec.get(key))) for key in ("start_property", "end_property", "count_property")]
        if not all(type(v) is int for v in values) or not (0 <= values[0] < values[1] <= 1440 and values[2] >= 0):
            self.errors.append(f"{label} needs valid opening hours and a nonnegative settlement count")
        for stall in spec["stalls"]:
            if (not isinstance(stall, dict) or not all(isinstance(stall.get(k), str) and stall[k].strip()
                for k in ("ref", "source", "label", "offer", "closed", "want", "last_property"))
                or stall["ref"] not in self.behavior_ids or stall["source"] not in self.behavior_ids
                or type(self.world_properties.get(stall["last_property"])) is not int):
                self.errors.append(f"{label} stall needs known behaviors, last settlement time, demand and labels")
                continue
            self.check_art_point(stall, f"{label} stall")
            self.check_expression(stall["want"], f"{label} stall demand")

    def check_expression(self, expression: Any, owner: str, *, action_parameters: dict[str, Any] | None = None) -> None:
        errors = self.errors
        if expression is None or (isinstance(expression, str) and not expression.strip()):
            return
        if error := condition_syntax_error(expression, action_parameters=action_parameters):
            errors.append(f"{owner} has invalid expression: {error}")
            return
        for path in self.condition_engine.unknown_paths(expression):
            errors.append(f"{owner} uses an unsupported condition path: {path}")
        for path in dict.fromkeys(reference_paths(parse_expression(expression))):
            for prefix, declared, kind in (
                ("actor.state.", self.state_ids | STRUCTURAL_AGENT_STATE, "state attribute"),
                ("target.state.", self.state_ids | STRUCTURAL_AGENT_STATE, "state attribute"),
                ("actor.need.", self.need_ids, "need"),
                ("actor.needs.", self.need_ids, "need"),
                ("actor.urgency.", self.need_ids, "need"),
                ("world.", self.world_properties, "world property"),
            ):
                if path.startswith(prefix):
                    key = path.removeprefix(prefix)
                    if key not in declared and key.partition(".")[0] not in declared:
                        errors.append(f"{owner} references undeclared {kind} {key}")
            if path in self.attribute_ids:
                errors.append(f"{owner} must reference {path} through actor.state, actor.need or target.state")

    def check_effect(self, effect: dict[str, Any], owner: str, field: str) -> None:
        errors = self.errors
        if error := effect_payload_error(effect, field):
            errors.append(f"{owner} {error}")
        effect_type = str(effect.get("type") or effect.get("op") or "")
        if effect_type in {"need_delta", "state_delta", "world_property_delta", "relationship_delta"}:
            if effect_type == "world_property_delta" and str(effect.get("delta", "")).startswith("reserved."):
                if effect.get("property") in self.resources or field != "effects":
                    errors.append(f"{owner} a reserved delta requires an Action statistic; use resource_transfer for stock")
            elif not isinstance(effect.get("delta"), (int, float)):
                errors.append(f"{owner} {effect_type} requires numeric delta")
        elif effect_type == "attribute_delta":
            if not isinstance(effect.get("delta"), (int, float)) and not str(effect.get("formula") or "").strip():
                errors.append(f"{owner} attribute_delta requires numeric delta or formula")
        elif effect_type == "attribute_set" and "value" not in effect:
            errors.append(f"{owner} attribute_set requires value")
        elif effect_type in {"inventory_add", "inventory_remove", "inventory.consume_item"}:
            quantity = effect.get("quantity", 1)
            if not str(effect.get("item") or "").strip() or not (isinstance(quantity, (int, float)) or isinstance(quantity, str) and quantity.startswith(("context.", "reserved."))):
                errors.append(f"{owner} {effect_type} requires an item and a numeric or bound quantity")
        elif effect_type == "location_set" and not str(effect.get("location_id") or "").strip():
            errors.append(f"{owner} location_set requires location_id")
        elif effect_type == "institution_allocation":
            required = ("institution", "pool_entity", "item")
            if any(not str(effect.get(key) or "").strip() for key in required):
                errors.append(f"{owner} institution_allocation requires institution, pool_entity and item")
        elif effect_type == "catalog_action" and (not str(effect.get("catalog") or "").strip() or not str(effect.get("entry") or "").strip()):
            errors.append(f"{owner} catalog_action requires catalog and entry")
        elif effect_type in {"status_add", "status_remove"} and not str(effect.get("status") or "").strip():
            errors.append(f"{owner} {effect_type} requires status")
        if effect_type == "world_property_delta" and not str(effect.get("property") or "").strip():
            errors.append(f"{owner} world_property_delta requires property")
        if effect_type == "relationship_delta" and not str(effect.get("relation") or "").strip():
            errors.append(f"{owner} relationship_delta requires relation")

    def check_effect_targets(self, effect: dict[str, Any], subject: str) -> None:
        """An effect may only touch state, needs and world properties the world declares."""

        errors = self.errors
        effect_type = str(effect.get("type") or effect.get("op") or "")
        if effect_type in {"state_delta", "attribute_delta", "attribute_set"}:
            key = str(effect.get("attribute") or effect.get("state") or "")
            if key in self.text_state_ids and effect_type != "attribute_set":
                errors.append(f"{subject} cannot apply numeric change to text attribute {key}")
            if key not in self.state_ids:
                errors.append(f"{subject} references undeclared state attribute {key}")
        if effect_type == "need_delta" and str(effect.get("need") or "") not in (self.need_ids | self.state_ids):
            errors.append(f"{subject} references undeclared need {effect.get('need')}")
        if effect_type in {"world_property_delta", "world_property_set"} and not str(effect.get("property") or "").startswith("context.") and str(effect.get("property") or "") not in self.world_properties:
            errors.append(f"{subject} references undeclared world property {effect.get('property')}")
        if effect_type in {"world_resource_delta", "resource_transfer", "resource_withdrawal", "resource_take"}:
            resource = str(effect.get("resource_id") or effect.get("resource") or "")
            if not resource.startswith("context.") and resource not in self.resources:
                errors.append(f"{subject} references unknown world resource {resource or '<missing>'}")

    def check_effect_list(self, effects: Any, owner: str, field: str = "effects") -> None:
        if not isinstance(effects, list):
            self.errors.append(f"{owner} must be a list")
            return
        for effect in effects:
            if not isinstance(effect, dict) or str(effect.get("type") or effect.get("op") or "") not in EFFECT_TYPES:
                self.errors.append(f"{owner} has unsupported or missing effect type")
                continue
            self.check_effect(effect, owner, field)
            self.check_effect_targets(effect, owner)

    # ------------------------------------------------------------------ actions

    def check_actions(self) -> None:
        errors = self.errors
        for action in self.collections["actions"]:
            self._check_action(action)
            if "variants" not in action:
                continue
            variants = action["variants"]
            if not isinstance(variants, dict) or not variants:
                errors.append(f"action {action.get('id')}.variants requires named entries")
                continue
            for kind in variants:
                try:
                    self._check_action(bind_action_kind(action, {"kind": kind}))
                except ValueError as error:
                    errors.append(str(error))

    def _check_action(self, action: dict[str, Any]) -> None:
        errors = self.errors
        errors.extend(f"action {action.get('id')}.{error}" for error in action_structure_errors(action, authored=True))
        if "_recipe_snapshot" in action:
            errors.append(f"action {action.get('id')} must not declare execution snapshots")
        if error := validate_day_phase_duration(action, self.world or {}):
            errors.append(error)
        parameters = action.get("parameters")
        for field, condition in action_conditions(action):
            self.check_expression(
                condition, f"action {action.get('id')}.{field}",
                action_parameters=parameters if isinstance(parameters, dict) else {},
            )
        self._check_action_costs(action)
        errors.extend(f"action {action.get('id')}.{error}" for error in settlement_reference_errors(action))
        effects = action.get("effects", [])
        if not effects and not str(action.get("executor") or "").strip():
            errors.append(f"action {action.get('id')} requires at least one typed effect")
        self.check_effect_list(effects, f"action {action.get('id')}.effects")
        self.check_effect_list(action.get("progress_effects", []), f"action {action.get('id')}.progress_effects", "progress_effects")

    def check_action_catalogs(self) -> None:
        self.errors.extend(validate_action_catalogs(
            self.rules,
            resources=self.collections["resources"],
            location_ids=self.location_ids,
            condition_engine=self.condition_engine,
            state_ids=self.state_ids,
            need_ids=self.need_ids,
            world_properties=set(self.world_properties),
            item_labels=self.rules.get("item_labels") if isinstance(self.rules.get("item_labels"), dict) else {},
        ))

    def check_holding_markets(self) -> None:
        world = self.world if isinstance(self.world, dict) else {}
        ui = world.get("ui")
        holdings = ui.get("holdings") if isinstance(ui, dict) else None
        plots = holdings.get("plots") if isinstance(holdings, dict) else None
        catalogs = self.rules.get("action_catalogs")
        catalogs = catalogs if isinstance(catalogs, dict) else {}
        resources = {row["id"] for row in self.collections["resources"]}
        items = self.rules.get("item_labels") or {}
        currency = self.rules.get("currency")
        accounts = (currency.get("accounts") or []) if isinstance(currency, dict) else []
        for plot in plots if isinstance(plots, list) else ():
            if not isinstance(plot, dict):
                continue
            brief = plot.get("brief_actions", [])
            stations = plot.get("stations", [])
            if not isinstance(stations, list) or any(
                not isinstance(row, dict) or not isinstance(row.get("label"), str)
                or not isinstance(row.get("actions"), list) or not row["actions"]
                or any(not isinstance(ref, str) or ref not in self.behavior_ids for ref in row["actions"])
                for row in stations
            ):
                self.errors.append(f"holding {plot.get('id')} stations need labels and known behavior IDs")
            if isinstance(stations, list):
                for station in stations:
                    if isinstance(station, dict):
                        self.check_art_point(station, f"holding {plot.get('id')} station")
            if not isinstance(brief, list) or any(not isinstance(ref, str) or ref not in self.behavior_ids for ref in brief):
                self.errors.append(f"holding {plot.get('id')} brief_actions must list known behavior IDs")
            if "market" not in plot:
                continue
            market = plot["market"]
            owner = f"holding {plot.get('id')} market"
            if (not isinstance(market, dict) or not isinstance(market.get("catalog"), str)
                or not isinstance(market.get("ref"), str) or market["ref"] not in self.behavior_ids
                or not isinstance(market.get("entries"), list) or not market["entries"]
                or not all(isinstance(entry, str) for entry in market["entries"])
                or type(market.get("settlement_minutes")) is not int or market["settlement_minutes"] <= 0):
                self.errors.append(f"{owner} needs a known behavior, catalog, entry list and settlement time")
                continue
            rows = catalogs.get(market["catalog"])
            entries = {entry["id"]: entry for entry in rows if isinstance(entry, dict) and isinstance(entry.get("id"), str)} if isinstance(rows, list) else {}
            for ref in market["entries"]:
                entry = entries.get(ref, {})
                quote = entry.get("quote")
                reserve = (entry.get("costs") or {}).get("reserve") if isinstance(entry.get("costs"), dict) else None
                if (not isinstance(quote, dict) or not isinstance(reserve, dict)
                    or not all(isinstance(quote.get(key), str) and quote[key] for key in ("buyer", "item", "stock", "account", "purpose"))
                    or quote["buyer"] not in self.agent_ids or quote["stock"] not in resources
                    or quote["account"] not in accounts or quote["account"] not in resources or quote["item"] not in items
                    or not all(type(quote.get(key)) is int for key in ("from_minute", "until_minute", "stock_limit"))
                    or not 0 <= quote["from_minute"] < quote["until_minute"] <= 1440 or quote["stock_limit"] < 0
                    or not all(type(reserve.get(quote[key])) is int and reserve[quote[key]] > 0 for key in ("item", "account"))):
                    self.errors.append(f"{owner} quote {ref} needs a known buyer, real stock, reserved goods and budget, and valid hours")

    def _check_action_costs(self, action: dict[str, Any]) -> None:
        errors = self.errors
        costs = action.get("costs", {})
        problems = cost_section_errors(costs)
        errors.extend(f"action {action.get('id')}.{error}" for error in problems)
        if not problems:
            for attribute_id in costs.get("per_minute", {}):
                if attribute_id in self.text_state_ids:
                    errors.append(f"action {action.get('id')} cannot charge text attribute {attribute_id}")
                if attribute_id != "time" and str(attribute_id) not in self.attribute_ids:
                    errors.append(f"action {action.get('id')} cost references undeclared attribute {attribute_id}")
                value = costs.get("per_minute", {}).get(attribute_id)
                if isinstance(value, (int, float)) and float(value) < 0:
                    errors.append(f"action {action.get('id')} per-minute cost {attribute_id} must be non-negative; cost_mode controls direction")
            errors.extend(f"action {action.get('id')}.{error}" for error in reservation_errors(costs.get("reserve", {}), action.get("parameters")))
            for resource_id in costs.get("reserve", {}):
                if str(resource_id) in self.attribute_ids:
                    errors.append(f"action {action.get('id')} must put state cost {resource_id} in costs.per_minute, not resource reserve")

    # ---------------------------------------------------------------- behaviors

    def check_behaviors(self) -> None:
        errors = self.errors
        definitions = {str(item.get("id")): item for item in self.collections["behavior_trees"]}
        actions = {item["id"]: item for item in self.collections["actions"] if item.get("id")}
        for behavior in self.collections["behavior_trees"]:
            if "decision_facts" in behavior:
                errors.extend(
                    f"behavior {behavior['id']}.{error}" for error in decision_facts_errors(behavior["decision_facts"])
                )
            self.check_effect_list(behavior.get("outcome_effects", []), f"behavior {behavior.get('id')}.outcome_effects")
            nodes = behavior.get("nodes", [])
            if not isinstance(nodes, list) or not nodes:
                errors.append(f"behavior {behavior.get('id')} requires at least one node")
                continue
            used_action_ids: set[str] = set()
            previous_errors = len(errors)
            for index, node in enumerate(nodes):
                self._check_behavior_node(behavior, node, f"nodes[{index}]", used_action_ids)
            if len(errors) == previous_errors:
                try:
                    compile_behavior_plan(str(behavior.get("id")), definitions, actions)
                except ValueError as error:
                    errors.append(f"behavior {behavior.get('id')}: {error}")
            for condition in behavior.get("entry_conditions", []) or []:
                self.check_expression(condition, f"behavior {behavior.get('id')} entry condition")
            self._check_outcome_events(behavior, used_action_ids)

    def _check_behavior_node(self, behavior: dict[str, Any], node: Any, path: str, used_action_ids: set[str]) -> None:
        errors = self.errors
        if not isinstance(node, dict):
            errors.append(f"behavior {behavior.get('id')} contains a non-object node at {path}")
            return
        node_type = str(node.get("type") or "")
        if node_type not in BEHAVIOR_NODE_TYPES:
            errors.append(f"behavior {behavior.get('id')} has unsupported node type {node_type or 'missing'} at {path}")
            return
        if node_type == "action" and str(node.get("action_id")) not in self.action_ids:
            errors.append(f"behavior {behavior.get('id')} references unknown action {node.get('action_id')}")
        elif node_type == "action":
            used_action_ids.add(str(node.get("action_id")))
        elif node_type in {"subtree", "behavior"} and str(node.get("behavior_id")) not in self.behavior_ids:
            errors.append(f"behavior {behavior.get('id')} references unknown behavior {node.get('behavior_id')}")
        elif node_type in {"sequence", "parallel", "selector"}:
            children = node.get("children")
            if not isinstance(children, list) or not children:
                errors.append(f"behavior {behavior.get('id')} {node_type} at {path} requires children")
            else:
                for index, child in enumerate(children):
                    self._check_behavior_node(behavior, child, f"{path}.children[{index}]", used_action_ids)
        elif node_type == "condition":
            expression = node.get("expression")
            if not isinstance(expression, str) or not expression.strip():
                errors.append(f"behavior {behavior.get('id')} condition at {path} requires expression")
            else:
                self.check_expression(expression, f"behavior {behavior.get('id')} {path}.expression")
        elif node_type == "wait":
            try:
                wait_minutes(node)
            except ValueError as error:
                errors.append(f"behavior {behavior.get('id')} {path}: {error}")
        if node_type not in {"sequence", "parallel", "selector"} and "children" in node:
            errors.append(f"behavior {behavior.get('id')} {path} does not accept children")

    def _check_outcome_events(self, behavior: dict[str, Any], used_action_ids: set[str]) -> None:
        """A behavior outcome must not repeat an event its actions already record."""

        errors = self.errors
        used_actions = [action for action in self.collections["actions"] if str(action.get("id")) in used_action_ids]
        action_information_events = {
            str((action.get("information") or {}).get("event_type") or "")
            for action in used_actions
            if isinstance(action.get("information"), dict)
        }
        action_public_events = {
            str(effect.get("event") or "")
            for action in used_actions
            for effect in (action.get("effects") or [])
            if isinstance(effect, dict) and str(effect.get("type") or "") == "public_event"
        }
        for outcome in behavior.get("outcome_events", []) or []:
            if not isinstance(outcome, dict):
                errors.append(f"behavior {behavior.get('id')} outcome_events entries must be objects")
                continue
            event_type = str(outcome.get("event_type") or "")
            if not event_type:
                errors.append(f"behavior {behavior.get('id')} outcome event requires event_type")
            elif event_type in action_information_events:
                errors.append(
                    f"behavior {behavior.get('id')} duplicates action information event {event_type}"
                )
            elif event_type in action_public_events:
                errors.append(
                    f"behavior {behavior.get('id')} duplicates action public_event {event_type}"
                )

    # ------------------------------------------------------------------- agents

    def check_agents(self) -> None:
        errors = self.errors
        routines = self.rules.get("resident_routines")
        if routines is not None:
            self.check_resident_routines(routines)
        for agent in self.collections["agents"]:
            state = agent.get("initial_state") if isinstance(agent.get("initial_state"), dict) else {}
            for field in ("name", "role", "ultimate_goal", "initial_state", "initial_bt_ids", "needs", "inventory"):
                if field not in agent:
                    errors.append(f"agent {agent.get('id')} is missing {field}")
            if not state.get("location_id"):
                errors.append(f"agent {agent.get('id')} requires initial_state.location_id")
            elif str(state["location_id"]) not in self.location_ids:
                errors.append(f"agent {agent.get('id')} references unknown location {state['location_id']}")
            if not state.get("status"):
                errors.append(f"agent {agent.get('id')} requires initial_state.status")
            needs = agent.get("needs") if isinstance(agent.get("needs"), dict) else {}
            for need_id in needs:
                if str(need_id) not in self.need_ids:
                    errors.append(f"agent {agent.get('id')} references undeclared need {need_id}")
            controller = str(agent.get("controller") or "llm").casefold()
            if controller not in {"llm", "bt", "bt_only", "behavior_tree"}:
                errors.append(f"agent {agent.get('id')} controller must be llm or bt")
            if agent.get("controller_fallback") is not None and (agent.get("controller_fallback") != "bt" or controller != "llm"):
                errors.append(f"agent {agent.get('id')} controller_fallback must be bt on an llm controller")
            if error := routine_error(agent):
                errors.append(f"agent {agent.get('id')} {error}")
            for priority_id in agent.get("bt_priority", []) or []:
                if str(priority_id) not in self.behavior_ids:
                    errors.append(f"agent {agent.get('id')} bt_priority references unknown behavior {priority_id}")
            for behavior_id in agent.get("initial_bt_ids", []) or []:
                if str(behavior_id) not in self.behavior_ids:
                    errors.append(f"agent {agent.get('id')} references unknown behavior {behavior_id}")
            for key in state:
                if key in STRUCTURAL_AGENT_STATE:
                    continue
                if self.attribute_ids and key not in self.attribute_ids:
                    errors.append(f"agent {agent.get('id')} has undeclared state attribute {key}")

    def check_resident_routines(self, routines: Any) -> None:
        if not isinstance(routines, dict) or not all(isinstance(routines.get(key), dict)
                                                       for key in ("groups", "profiles", "members")):
            self.errors.append("resident_routines needs groups, profiles and members")
            return
        groups, profiles, members = (routines[key] for key in ("groups", "profiles", "members"))
        leaves = self.behavior_ids - {row["id"] for row in self.collections["behavior_trees"]
                                      if row.get("id") and row.get("controller_only")}
        default = routines.get("default")
        if not isinstance(default, str) or default not in profiles:
            self.errors.append("resident_routines requires a default profile")
        for name, refs in groups.items():
            if not isinstance(refs, list) or any(not isinstance(ref, str) or ref not in leaves for ref in refs):
                self.errors.append(f"resident_routines group {name} must list existing activities")
        for name, profile in profiles.items():
            if (not isinstance(profile, dict) or not isinstance(profile.get("activities"), list)
                    or type(profile.get("idle_minutes")) is not int or profile["idle_minutes"] < 1):
                self.errors.append(f"resident_routines profile {name} needs ordered activities and a positive wait")
                continue
            for part in profile["activities"]:
                if isinstance(part, str) and part in leaves:
                    continue
                if isinstance(part, dict) and isinstance(part.get("behavior"), str) and part["behavior"] in leaves:
                    if not isinstance(part.get("when"), str) or not part["when"].strip():
                        self.errors.append(f"resident_routines profile {name} conditional activity requires a predicate")
                    else:
                        self.check_expression(part["when"], f"resident_routines profile {name}")
                    continue
                if isinstance(part, dict) and isinstance(part.get("group"), str) and part["group"] in groups:
                    continue
                if isinstance(part, dict) and isinstance(part.get("action"), str) and part["action"] in self.action_ids:
                    continue
                self.errors.append(f"resident_routines profile {name} has unknown activity or group")
        for actor, profile in members.items():
            if actor not in self.agent_ids or not isinstance(profile, str) or profile not in profiles:
                self.errors.append(f"resident_routines member {actor} must refer to a resident and profile")

    # ------------------------------------------------------------------ recipes

    def check_recipes(self) -> None:
        errors = self.errors
        for recipe in self.collections["recipes"]:
            self.check_effect_list(recipe.get("effects", []), f"recipe {recipe.get('id')}.effects", "recipe.effects")
            if not isinstance(recipe.get("inputs"), list):
                errors.append(f"recipe {recipe.get('id')} inputs must be a list")
            if not isinstance(recipe.get("outputs"), list) or not recipe.get("outputs"):
                errors.append(f"recipe {recipe.get('id')} requires at least one output")
            if not isinstance(recipe.get("duration_minutes"), int) or int(recipe.get("duration_minutes", 0)) < 1:
                errors.append(f"recipe {recipe.get('id')} requires positive integer duration_minutes")
            for item in list(recipe.get("inputs") or []) + list(recipe.get("outputs") or []):
                if not isinstance(item, dict) or not str(item.get("item") or "").strip():
                    errors.append(f"recipe {recipe.get('id')} contains an item without a name")
                    continue
                if not isinstance(item.get("quantity"), (int, float)) or float(item.get("quantity", 0)) <= 0:
                    errors.append(f"recipe {recipe.get('id')} item {item.get('item')} requires positive quantity")
                if item.get("scope") is not None and str(item.get("scope")) not in {"agent", "world", "auto"}:
                    errors.append(f"recipe {recipe.get('id')} item {item.get('item')} has unsupported scope {item.get('scope')}")

    # -------------------------------------------------------------------- rules

    def check_memory_rules(self) -> None:
        policy = self.rules.get("memory_quality", {})
        active_limit = policy.get("active_limit", 0) if isinstance(policy, dict) else None
        if type(active_limit) is not int or active_limit < 0:
            self.errors.append("rules.memory_quality.active_limit must be a nonnegative integer")
        receipts = self.rules.get("memory_receipts", {})
        if not isinstance(receipts, dict):
            self.errors.append("rules.memory_receipts must map event types to receipt policies")
            return
        for event_type, policy in receipts.items():
            if not isinstance(policy, dict) or set(policy) - {"participants", "fields", "status"}:
                self.errors.append(f"rules.memory_receipts.{event_type} has an invalid policy")
                continue
            for key in ("participants", "fields"):
                values = policy.get(key, [])
                if not isinstance(values, list) or any(not isinstance(value, str) or not value.isidentifier() for value in values):
                    self.errors.append(f"rules.memory_receipts.{event_type}.{key} needs payload field names")
            if policy.get("status", "observed") not in ("observed", "confirmed", "failed", "disputed", "false"):
                self.errors.append(f"rules.memory_receipts.{event_type} has an invalid claim status")

    def check_context_rules(self) -> None:
        errors = self.errors
        rules = self.rules
        context_values = rules.get("context_values", {}) or {}
        item_groups = rules.get("item_groups", {}) or {}
        context_resolvers = rules.get("context_resolvers", {}) or {}
        if not isinstance(context_values, dict):
            errors.append("rules.context_values must be an object")
            context_values = {}
        if not isinstance(item_groups, dict):
            errors.append("rules.item_groups must be an object of string lists")
            item_groups = {}
        else:
            for group, items in item_groups.items():
                if not isinstance(items, list) or not items or any(not isinstance(item, str) or not item for item in items):
                    errors.append(f"rules.item_groups.{group} must be a non-empty list of item names")
        if not isinstance(context_resolvers, dict):
            errors.append("rules.context_resolvers must be an object")
            context_resolvers = {}
        else:
            for name, resolver in context_resolvers.items():
                if not isinstance(resolver, dict) or str(resolver.get("type") or "") != "first_inventory_item":
                    errors.append(f"rules.context_resolvers.{name} has an unsupported resolver")
                    continue
                group = str(resolver.get("group") or "")
                if group not in item_groups:
                    errors.append(f"rules.context_resolvers.{name} references unknown item group {group or 'missing'}")
        available_context_values = {str(key) for key in context_values} | {str(key) for key in context_resolvers}
        for action in self.collections["actions"]:
            for parameter, default in (action.get("parameter_defaults", {}) or {}).items():
                if not isinstance(default, dict):
                    continue
                if str(default.get("resolver") or "") != "context_value":
                    errors.append(f"action {action.get('id')} parameter default {parameter} has an unsupported resolver")
                    continue
                key = str(default.get("key") or parameter)
                if key not in available_context_values:
                    errors.append(f"action {action.get('id')} parameter default {parameter} references unknown context value {key}")

    def check_vital_and_needs(self) -> None:
        errors = self.errors
        rules = self.rules
        vital = str(rules.get("vital_attribute") or "")
        capacity = str(rules.get("capacity_attribute") or "")
        if vital not in self.state_ids:
            errors.append("rules.vital_attribute must name a declared state attribute")
        if capacity and capacity not in self.state_ids:
            errors.append("rules.capacity_attribute must name a declared state attribute")
        errors.extend(validate_incapacitation_rule(rules))
        raw_need_rules = rules.get("needs", [])
        if not isinstance(raw_need_rules, list):
            errors.append("rules.needs must be a list of objects with id, target, minimum, gamma, critical_threshold and critical_gain")
            raw_need_rules = []
        need_rules = {str(item.get("id")): item for item in raw_need_rules if isinstance(item, dict) and item.get("id")}
        for need_id, entry in need_rules.items():
            missing = [field for field in ("target", "minimum", "gamma", "critical_threshold", "critical_gain") if field not in entry]
            if missing:
                errors.append(f"rules.needs entry {need_id} is missing {', '.join(missing)}")
            if "state_attribute" in entry and entry["state_attribute"] not in self.state_ids:
                errors.append(f"rules.needs.{need_id}.state_attribute must name a state attribute")
            if "inventory_item" in entry and (
                "state_attribute" in entry or not isinstance(entry["inventory_item"], str) or not entry["inventory_item"]
                or not isinstance(entry.get("inventory_scale", 1), (int, float)) or entry.get("inventory_scale", 1) <= 0
            ):
                errors.append(f"rules.needs.{need_id} inventory source requires an item and a positive scale")
        policy = rules.get("decision_policy") or {}
        if not isinstance(policy, dict):
            errors.append("rules.decision_policy must be an object")
            policy = {}
        wake_conditions = policy.get("wake_while", {})
        if not isinstance(wake_conditions, dict):
            errors.append("decision_policy.wake_while must map source events to conditions")
        else:
            for source, condition in wake_conditions.items():
                self.check_expression(condition, f"decision_policy.wake_while.{source}")
        if "assignment_urgency_limits" in policy:
            limits = policy["assignment_urgency_limits"]
            if not isinstance(limits, dict) or any(
                need_id not in need_rules or isinstance(limit, bool)
                or not isinstance(limit, (int, float)) or not 0 < limit <= 1
                for need_id, limit in (limits.items() if isinstance(limits, dict) else ())
            ):
                errors.append("decision_policy.assignment_urgency_limits requires authored need ids and limits in (0, 1]")
        if "minimum_drive_score" in policy:
            floor = policy["minimum_drive_score"]
            if isinstance(floor, bool) or not isinstance(floor, (int, float)) or not 0 <= floor <= 1:
                errors.append("decision_policy.minimum_drive_score must be between 0 and 1")
        for field in ("resident_model_wakes_only", "resident_requires_model"):
            if field in policy and not isinstance(policy[field], bool):
                errors.append(f"decision_policy.{field} must be a boolean")
        cap = policy.get("max_model_residents")
        if cap is not None and (isinstance(cap, bool) or not isinstance(cap, int) or cap < 1):
            errors.append("decision_policy.max_model_residents must be a positive integer")
        for field in ("resident_sessions_per_day", "resident_session_iterations"):
            count = policy.get(field)
            if count is not None and (type(count) is not int or count < 1):
                errors.append(f"decision_policy.{field} must be a positive integer")
        generated_effects = rules.get("generated_rule_effects")
        if generated_effects is not None and (not isinstance(generated_effects, list)
                or any(not isinstance(effect, str) or not effect for effect in generated_effects)):
            errors.append("rules.generated_rule_effects must be a list of effect type names")
        generated_economy = rules.get("generated_economy")
        if generated_economy is not None:
            names = generated_economy.get("protected_properties", []) if isinstance(generated_economy, dict) else None
            if (not isinstance(generated_economy, dict) or type(generated_economy.get("protect_settlement")) is not bool
                    or not isinstance(names, list) or any(not isinstance(name, str) or name not in self.world_properties for name in names)):
                errors.append("rules.generated_economy needs a boolean protect_settlement and declared protected_properties")
        arrivals = rules.get("resident_arrivals")
        if arrivals is not None:
            if not isinstance(arrivals, dict) or not arrivals:
                errors.append("rules.resident_arrivals must map location ids to admission terms")
            else:
                for location, entry in arrivals.items():
                    reserve = entry.get("reserve") if isinstance(entry, dict) else None
                    if (location not in self.location_ids or not isinstance(reserve, dict) or not reserve
                            or entry.get("routine") not in {row["id"] for row in self.collections["behavior_trees"] if row.get("id")}
                            or any(stock not in self.resources or type(qty) is not int or qty < 1 for stock, qty in reserve.items())):
                        errors.append(f"rules.resident_arrivals.{location} needs a known location, a routine and positive stock reserves")
        travel = rules.get("travel") or {}
        links = travel.get("map_links") if isinstance(travel, dict) else None
        if links is not None:
            if not isinstance(links, list):
                errors.append("rules.travel.map_links must be a list")
            else:
                for index, link in enumerate(links):
                    field = f"rules.travel.map_links[{index}]"
                    if (not isinstance(link, dict) or not all(isinstance(link.get(key), str) for key in ("from", "to", "when"))
                            or not {link["from"], link["to"]} <= self.location_ids or link["from"] == link["to"]
                            or type(link.get("minutes")) is not int or link["minutes"] < 1):
                        errors.append(f"{field} must link two locations, with positive minutes and a condition")
                    else:
                        self.check_expression(link["when"], field)

    def check_minute_effects(self) -> None:
        errors = self.errors
        for minute_effect in self.rules.get("minute_effects", []) or []:
            if not isinstance(minute_effect, dict):
                errors.append("rules.minute_effects entries must be objects")
                continue
            missing = [field for field in ("id", "scope", "every_minutes") if field not in minute_effect]
            if missing:
                errors.append(f"minute effect is missing {', '.join(missing)}")
                continue
            if minute_effect.get("scope") not in {"agent", "world", "relationship"}:
                errors.append(f"minute effect {minute_effect.get('id')} has unsupported scope")
            if not isinstance(minute_effect.get("every_minutes"), int) or int(minute_effect["every_minutes"]) < 1:
                errors.append(f"minute effect {minute_effect.get('id')} needs positive integer every_minutes")
            self.check_expression(minute_effect.get("condition"), f"minute effect {minute_effect.get('id')} condition")
            scope = minute_effect.get("scope")
            owner = f"minute effect {minute_effect.get('id')}"
            if scope == "relationship":
                effect = minute_effect.get("effect") or {}
                if not isinstance(effect, dict) or not isinstance(effect.get("relation_strength", effect.get("delta")), (int, float)):
                    errors.append(f"{owner} requires a numeric relationship delta")
                continue
            effects = minute_effect.get("effects") if scope == "world" and "effects" in minute_effect else [minute_effect.get("effect")]
            if not isinstance(effects, list) or not effects:
                errors.append(f"{owner} needs at least one supported typed effect")
                continue
            self.check_effect_list(effects, owner)

    def check_market_quotes(self) -> None:
        markets = self.rules.get("market_quotes", {})
        if not isinstance(markets, dict):
            self.errors.append("rules.market_quotes must be an object")
            return
        for key, market in markets.items():
            if not isinstance(market, dict):
                self.errors.append(f"market quote {key} must be an object")
                continue
            stock = market.get("stock")
            if key not in self.world_properties or not isinstance(stock, str) or stock not in self.world_properties:
                self.errors.append(f"market quote {key} requires declared price and stock properties")
            for field, minimum, default in (
                ("base", 1, None), ("opening_demand", 1, None),
                ("every_minutes", 1, 720), ("reserve", 0, 0), ("history_days", 1, 3),
            ):
                value = market.get(field, default)
                if type(value) is not int or value < minimum:
                    self.errors.append(f"market quote {key}.{field} must be an integer of at least {minimum}")
            for field, default, low, high in (
                ("minimum_ratio", 0.6, 0, 1), ("maximum_ratio", 1.5, 1, math.inf),
                ("responsiveness", 0.5, 0, math.inf), ("max_change_ratio", 0.1, 0, 1),
            ):
                value = market.get(field, default)
                if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
                    self.errors.append(f"market quote {key}.{field} must be a number between {low} and {high}")
            if not isinstance(market.get("sales_event"), str) or not market["sales_event"]:
                self.errors.append(f"market quote {key} needs a sales_event")
            inbound = market.get("nearby_inbound", [])
            if not isinstance(inbound, list) or any(
                not isinstance(item, str) or item not in self.world_properties for item in inbound
            ):
                self.errors.append(f"market quote {key} references unknown inbound stock")

    def check_model_request_budget(self) -> None:
        budget = self.rules.get("model_request_budget")
        if budget is None:
            return
        limits = budget.get("limits") if isinstance(budget, dict) else None
        allowed = {"resident", "planning", "structure", "narrative", "interaction"}
        if (not isinstance(limits, dict) or not limits or set(limits) - allowed
                or any(type(count) is not int or count < 0 for count in limits.values())):
            self.errors.append("rules.model_request_budget.limits must map supported roles to non-negative integers")
            return
        emergency = budget.get("emergency", 0)
        tasks = budget.get("emergency_tasks", [])
        if (type(emergency) is not int or emergency < 0 or not isinstance(tasks, list)
                or any(not isinstance(task, str) or not task for task in tasks)):
            self.errors.append("rules.model_request_budget needs a non-negative emergency limit and task names")

    # -------------------------------------------------- relationships, history

    def check_relationships(self) -> None:
        errors = self.errors
        known_relation_entities = self.agent_ids | self.faction_ids
        for relation in self.collections["relationships"]:
            if str(relation.get("from") or "") not in known_relation_entities:
                errors.append(f"relationship references unknown source {relation.get('from')}")
            if str(relation.get("to") or "") not in known_relation_entities | {"player"}:
                errors.append(f"relationship references unknown target {relation.get('to')}")

    def check_initial_events(self) -> None:
        errors = self.errors
        for event in self.collections["initial_events"]:
            if not str(event.get("type") or "").strip():
                errors.append(f"initial event {event.get('id')} requires type")
            if not isinstance(event.get("world_minute"), int) or int(event.get("world_minute", -1)) < 0:
                errors.append(f"initial event {event.get('id')} requires non-negative integer world_minute")
            if not isinstance(event.get("payload"), dict):
                errors.append(f"initial event {event.get('id')} requires payload object")

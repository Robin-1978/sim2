"""Compile optional authoring tables into the ordinary world package definitions."""

from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from string import Formatter
from typing import Annotated, Any, Literal

import yaml

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator

from ...world.common_actions import import_common_actions
from .families import bind_row, expand_family
from .layout import document_reference
from .manifest import yaml_sources
from .snapshot import generated_origins, package_bytes, package_document, record_generated
from .people import lower_references, package_people


SAFE_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


class ContentError(ValueError):
    """A package source could not be compiled."""


class PackageYamlLoader(SAFE_YAML_LOADER):
    def construct_mapping(self, node, deep=False):
        keys = {}
        for key, _ in node.value:
            if key.tag == "tag:yaml.org,2002:merge":
                continue
            value = self.construct_object(key, deep=deep)
            if value in keys:
                raise ValueError(f"duplicate key {value!r} on lines {keys[value]} and {key.start_mark.line + 1}")
            keys[value] = key.start_mark.line + 1
        return super().construct_mapping(node, deep=deep)


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


Identifier = Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")]
Label = Annotated[str, Field(min_length=1)]


class Sources(Source):
    retail: list[str] = []
    support: list[str] = []


class Receipt(Source):
    event: Label
    summary: Label
    data: dict[str, Any] = {}


class Product(Source):
    id: Identifier
    label: Label
    item: Identifier
    stock: Identifier
    price: PositiveInt | Annotated[str, Field(pattern=r"^world\.[A-Za-z_][A-Za-z0-9_]*$")]
    pack: PositiveInt = 1
    max_quantity: PositiveInt | None = None
    quantity_label: Label | None = None
    tags: list[str] = ["trade"]
    version: PositiveInt = 1
    receipt: Receipt | None = None
    summary: Label | None = None
    purpose: Label | None = None
    success_results: list[Label] = []
    failure_results: list[Label] = []

    @model_validator(mode="after")
    def check_quantity(self):
        if self.max_quantity is not None and self.pack != 1:
            raise ValueError("pack and max_quantity describe different sale units")
        if self.quantity_label and self.max_quantity is None:
            raise ValueError("quantity_label requires max_quantity")
        if isinstance(self.price, str) and any(
            "{price}" in text for text in [
                self.label, self.summary or "", self.purpose or "",
                self.receipt.summary if self.receipt else "", *self.success_results, *self.failure_results,
            ]
        ):
            raise ValueError("{price} requires a fixed retail price; use current-price wording for world prices")
        return self

    def wording(self, text: str) -> str:
        return text.replace("{price}", str(self.price))


class Shop(Source):
    account: Identifier
    products: list[Product]


class Retail(Source):
    currency: Identifier
    minutes: PositiveInt | None = None
    purchase_action: Identifier | None = None
    player_access: bool = False
    shops: dict[Identifier, Shop]

    @model_validator(mode="after")
    def check_action(self):
        if (self.minutes is None) == (self.purchase_action is None):
            raise ValueError("choose purchase_action for a shared Action or minutes for individual Actions")
        return self


def _purchase_action(product: Product, retail: Retail, shop: Shop, location: str) -> dict:
    action = {
        "id": product.id, "version": product.version, "verb": "trade", "description": product.wording(product.label),
        "kind": "atomic", "executor": "effect_pipeline", "interrupt_policy": "cancel", "interaction_policy": "allow",
        "duration": {"minutes": retail.minutes}, "parameters": {},
        "success": {"condition": "actor.alive", "result": product.id},
        "failure": {"condition": "actor.incapacitated", "result": "interrupted"},
    }
    if product.max_quantity is not None:
        action["parameters"] = {"quantity": {"type": "integer", "minimum": 1, "maximum": product.max_quantity}}
        action["parameter_defaults"] = {"quantity": 1}
    terms = _purchase_terms(product, retail, shop, location)
    action.update(preconditions=["actor.alive", *terms["requires"]], costs={"reserve": terms["reserve"]},
                  effects=terms["effects"])
    return action


def _purchase_terms(product: Product, retail: Retail, shop: Shop, location: str) -> dict:
    currency, stock = retail.currency, product.stock
    if currency == stock:
        raise ValueError(f"{product.id}: currency and stock need distinct reservation keys")
    checks = [f"actor.state.location_id == '{location}'"]
    units, price, delivery = product.pack, product.price, product.pack
    if product.max_quantity is not None:
        units = "context.args.quantity"
        price = f"{price} * {units}"
        delivery = f"reserved.{stock}"
        checks.append("context.args.quantity >= 1")
        if retail.purchase_action:
            checks.append(f"context.args.quantity <= {product.max_quantity}")
    elif retail.purchase_action:
        checks.append("context.args.quantity == 1")
    checks.extend([f"actor.inventory.{currency} >= {price}", f"world.{stock} >= {units}"])
    reserve = {currency: {"scope": "agent", "formula": str(price)}, stock: {"scope": "world", "formula": str(units)}}
    effects = [
        {"type": "inventory_add", "item": product.item, "quantity": delivery},
        {"type": "resource_transfer", "source_item": currency, "resource_id": shop.account, "quantity": "reserved"},
    ]
    if product.receipt:
        receipt = product.receipt.model_dump()
        effects.append({
            "type": "public_event", **receipt,
            "summary": product.wording(product.receipt.summary),
            "data": {**(receipt.get("data") or {}), "buyer_id": "actor.id", "location_id": location,
                     "resource_id": stock, "account_id": shop.account, "item_id": product.item,
                     "currency_id": currency, "units": f"reserved.{stock}", "paid": f"reserved.{currency}"},
        })
    return {"result": product.id, "requires": checks, "reserve": reserve, "effects": effects}


def _purchase_binding(product: Product, location: str, purchase_action: str | None) -> dict:
    binding = {
        "id": product.id, "version": product.version, "agent_label": product.wording(product.label),
        "summary": product.wording(product.summary or product.label),
        "at": location, "goal_tags": product.tags, "cooldown_minutes": 0, "inherit_action_conditions": True,
    }
    if product.purpose:
        binding["purpose"] = product.wording(product.purpose)
    if product.success_results:
        binding["success_results"] = [product.wording(text) for text in product.success_results]
    if product.failure_results:
        binding["failure_results"] = [product.wording(text) for text in product.failure_results]
    if product.max_quantity is not None:
        spec = {"type": "integer"}
        if product.quantity_label:
            spec["description"] = product.quantity_label
        binding.update(agent_parameters={"quantity": spec}, parameter_defaults={"quantity": 1},
                       parameters={"quantity": "context.quantity"})
    if purchase_action:
        binding["action"] = purchase_action
        binding["parameters"] = {"kind": product.id, "quantity": 1, **binding.get("parameters", {})}
    return binding


def retail_rows(retail: Retail, target: str, root: Path, reference: str) -> list:
    rows = []
    for location, shop in retail.shops.items():
        for index, product in enumerate(shop.products):
            origin = ("shops", location, "products", index, "id")
            if target == "actions":
                rows.append(_purchase_action(product, retail, shop, location))
                record_generated(root, reference, origin, "actions", product.id)
            elif target == "behavior_bindings":
                choice = _purchase_binding(product, location, retail.purchase_action)
                rows.append(choice)
                record_generated(root, reference, origin, target, choice["id"])
            elif retail.player_access:
                rows.append(product.id)
                record_generated(root, reference, origin, "grants", product.id)
    return rows


class Fixture(Source):
    label: Label
    item: Identifier
    position: Identifier
    capacity: Identifier | None = None
    idle_when: Label | None = None


class Wording(Source):
    label: Label
    summary: Label

    @model_validator(mode="after")
    def check_fields(self):
        for template in (self.label, self.summary):
            for _, field, spec, conversion in Formatter().parse(template):
                if field is not None and (field not in {"item", "slot"} or spec or conversion):
                    raise ValueError("wording accepts only {item} and {slot}")
        return self


class Layout(Source):
    catalog: Identifier
    location: Identifier
    requires: list[str] = []
    event: Label
    item_field: Identifier = "item"
    slots: dict[Identifier, Label] = Field(min_length=1)
    items: dict[Identifier, Fixture] = Field(min_length=1)
    wording: dict[Literal["place", "move", "remove"], Wording]
    entries: list[dict[str, Any]] = []

    @model_validator(mode="after")
    def check_layout(self):
        if len({item.position for item in self.items.values()}) != len(self.items):
            raise ValueError("each item needs its own position property")
        if self.item_field in {"operation", "slot", "location_id"}:
            raise ValueError("item_field collides with placement event fields")
        if set(self.wording) != {"place", "move", "remove"}:
            raise ValueError("wording needs place, move and remove")
        return self


def placement_entries(layout: Layout) -> list[dict]:
    entries = list(layout.entries)
    for key, item in layout.items.items():
        position = f"world.{item.position}"
        operations = [("remove", "")] + [(op, slot) for slot in layout.slots for op in ("place", "move")]
        for op, slot in operations:
            checks = [*layout.requires, f"{position} {'==' if op == 'place' else '!='} ''"]
            if op == "move":
                checks.append(f"{position} != '{slot}'")
            if slot:
                checks.extend(f"world.{other.position} != '{slot}'" for name, other in layout.items.items() if name != key)
            if op != "place" and item.idle_when:
                checks.append(item.idle_when)
            reserve = {}
            effects = [{"type": "world_property_set", "property": item.position, "value": slot}]
            if op == "remove":
                if item.capacity:
                    reserve[item.capacity] = 1
                effects.append({"type": "inventory_add", "item": item.item, "quantity": 1})
            if op == "place":
                reserve[item.item] = 1
                if item.capacity:
                    effects.append({"type": "world_resource_delta", "resource_id": item.capacity, "delta": 1})
            data = {"location_id": layout.location, layout.item_field: key, "operation": op}
            if slot:
                data["slot"] = slot
            labels = {"item": item.label, "slot": layout.slots.get(slot, "")}
            wording = layout.wording[op]
            effects.append({"type": "public_event", "event": layout.event, "data": data,
                            "summary": wording.summary.format(**labels)})
            entries.append({"id": "_".join(filter(None, [op, key, slot])), "label": wording.label.format(**labels),
                            "location": layout.location, "requires": checks, "costs": {"reserve": reserve}, "effects": effects})
    return entries


TARGETS = {"intents.yaml": "offers", "offers.yaml": "offers", "actions.yaml": "actions", "behavior_trees.yaml": "behavior_bindings",
           "rules.yaml": "rules", "player_template.yaml": "initial_bt_ids", "locations.yaml": "resources"}


def _merge_rules(body: dict, fragment: dict) -> None:
    for key, value in fragment.items():
        if key == "action_catalogs":
            if not isinstance(value, dict) or not isinstance(body.setdefault(key, {}), dict):
                raise ValueError("action_catalogs must be a mapping")
            for name, entries in value.items():
                if name in body[key]:
                    raise ValueError(f"duplicate action catalog {name}")
                body[key][name] = entries
        elif key in body:
            raise ValueError(f"duplicate rule section {key}")
        else:
            body[key] = value


@lru_cache(maxsize=64)
def _parse_yaml(text: str) -> Any:
    return yaml.load(text, Loader=PackageYamlLoader)


def read_package_yaml(path: Path, section: str | None = None) -> Any:
    return _read_yaml_file(path.parent, path.name, section)


@package_document
def _read_yaml_file(root: Path, name: str, section: str | None = None) -> Any:
    path = root / name
    try:
        document = _parse_yaml(package_bytes(root, name).decode("utf-8"))
    except (yaml.YAMLError, ValueError, TypeError) as exc:
        raise ContentError(f"{path.name}: {exc}") from exc
    if section is not None:
        if not isinstance(document, dict) or section not in document:
            raise ValueError(f"{path.name}: unknown section {section}")
        document = document[section]
    return deepcopy(document)


def _read_fragment(root: Path, source: str, declared: list[str]) -> dict:
    filename, marker, section = source.partition("#")
    path = root / filename
    if (Path(filename).is_absolute() or ".." in Path(filename).parts or filename not in declared
            or not path.resolve().is_relative_to(root.resolve()) or path.suffix not in {".yaml", ".yml"}):
        raise ValueError("expected a declared YAML file inside the package")
    fragment = read_package_yaml(path, section if marker else None)
    if not isinstance(fragment, dict):
        raise ValueError("expected a mapping")
    return lower_references(fragment, package_people(root, "people.yaml"))


def _family_rows(root: Path, reference: str, family: dict, target: str, path: tuple = ()) -> dict:
    def record(key: str, collection: str, item_id: str) -> None:
        record_generated(root, reference, (*path, "rows", key), collection, item_id)

    return expand_family(family, target, record=record)


def _book_rows(book: dict, root: Path, reference: str) -> tuple[list[dict], dict]:
    """Extract executable offerings and register the terms authored beside their calls."""
    rows = list(book.get("offers", []))
    for index, offer in enumerate(rows):
        if isinstance(offer, dict) and isinstance(offer.get("id"), str):
            record_generated(root, reference, ("offers", index, "id"), "offers", offer["id"])
    for index, table in enumerate(book.get("tables", [])):
        rows.extend(_family_rows(root, reference, table, "offers", ("tables", index))["offers"])
    choices = []
    variants = {}
    for raw in rows:
        choice = dict(raw)
        settlement = choice.pop("settlement", None)
        if settlement:
            if not isinstance(settlement, dict) or set(settlement) != {"port", "terms"}:
                raise ValueError(f"intent {choice.get('id')}: settlement needs a call port and terms")
            terms = settlement["terms"]
            if not isinstance(terms, dict):
                raise ValueError(f"intent {choice.get('id')}: expected settlement terms")
            if terms:
                call = choice["args"][settlement["port"]]
                kinds = variants.setdefault(call["action"], {})
                key = call["params"]["kind"]
                if key in kinds:
                    raise ValueError(f"duplicate settlement for {call['action']}.{key}")
                kinds[key] = terms
                if origin := generated_origins(root).get(f"offers/{choice['id']}"):
                    record_generated(root, origin[0], origin[1], "action_variants", f"{call['action']}.{key}")
        choices.append(choice)
    return choices, variants


def _offer_fragment(fragment: dict, root: Path, reference: str) -> tuple[list[dict], dict]:
    if not fragment or fragment.keys() - {"offers", "tables"}:
        raise ValueError("expected offers or tables in intent source")
    for field, rows in fragment.items():
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError(f"{field} must be a list of mappings")
    return _book_rows(fragment, root, reference)


def _register_variants(body: dict, action_id: str, entries: dict) -> None:
    matches = [action for action in body.get("actions", []) if action.get("id") == action_id]
    if len(matches) != 1 or not isinstance(entries, dict) or not entries:
        raise ValueError(f"expected one declared Action and named variants for {action_id}")
    variants = matches[0].setdefault("variants", {})
    if not isinstance(variants, dict) or variants.keys() & entries.keys():
        raise ValueError(f"invalid or duplicate variants for {action_id}")
    variants.update(entries)


def _register_intent_terms(body: dict, root: Path, reference: str, book: dict, declared: list[str]) -> None:
    _, variants = _book_rows(book, root, reference)
    for action, terms in variants.items():
        _register_variants(body, action, terms)
    paths = book.get("includes", [])
    if not isinstance(paths, list):
        raise ValueError("offers sources must be a list of file paths")
    for path in paths:
        if isinstance(path, dict) and path.keys() == {"family"}:
            continue
        if not isinstance(path, str):
            raise ValueError(f"invalid offers source {path!r}")
        try:
            _, variants = _offer_fragment(_read_fragment(root, path, declared), root, path)
            for action, terms in variants.items():
                _register_variants(body, action, terms)
        except (OSError, yaml.YAMLError, ValueError, TypeError, KeyError, AttributeError) as exc:
            raise ValueError(f"{path}: {exc}") from exc


def _merge_fragment(body: dict, target: str, kind: str, fragment: dict, root: Path, reference: str) -> None:
    if kind == "actions" and "action_kinds" in fragment:
        if fragment.keys() - {"actions", "action_kinds"}:
            raise ValueError("expected actions or action_kinds in Action source")
        if "actions" in fragment:
            _merge_fragment(body, target, kind, {"actions": fragment["actions"]}, root, reference)
        for action, terms in fragment["action_kinds"].items():
            _register_variants(body, action, terms)
    elif kind == "placements":
        layout = Layout.model_validate(fragment)
        _merge_rules(body, {"action_catalogs": {layout.catalog: placement_entries(layout)}})
    elif kind == "rules":
        _merge_rules(body, fragment)
    elif kind == "action_variants":
        for action_id, entries in fragment.items():
            _register_variants(body, action_id, entries)
    elif kind == "offers":
        offers, _ = _offer_fragment(fragment, root, reference)
        body.setdefault("offers", []).extend(offers)
    elif kind == "retail":
        retail = Retail.model_validate(fragment)
        if target == "actions" and retail.purchase_action:
            terms = {}
            for location, shop in retail.shops.items():
                for index, product in enumerate(shop.products):
                    if product.id in terms:
                        raise ValueError(f"duplicate product {product.id}")
                    terms[product.id] = _purchase_terms(product, retail, shop, location)
                    record_generated(
                        root, reference, ("shops", location, "products", index, "id"),
                        "action_variants", f"{retail.purchase_action}.{product.id}",
                    )
            _register_variants(body, retail.purchase_action, terms)
            return
        rows = retail_rows(retail, target, root, reference)
        if rows:
            existing = body.setdefault(target, [])
            if target == "initial_bt_ids":
                body[target] = list(dict.fromkeys([*existing, *rows]))
            else:
                existing.extend(rows)
    else:
        if set(fragment) != {target} or not isinstance(fragment[target], list):
            raise ValueError(f"expected a {target} list")
        if not all(isinstance(row, dict) for row in fragment[target]):
            raise ValueError(f"each {target} entry must be a mapping")
        body.setdefault(target, []).extend(fragment[target])


def expand_content(root: Path, name: str, body: dict, manifest: dict) -> dict:
    target = TARGETS[name]
    source = "manifest.yaml"
    try:
        sources = Sources.model_validate(manifest.get("content", {}))
        declared = yaml_sources(manifest, root)
        source = name
        groups = {}
        if target == "actions":
            body.setdefault("actions", []).extend(import_common_actions(body.pop("common_actions", {})))
        if target in {"actions", "behavior_bindings", "offers", "rules", "resources"}:
            groups[target] = body.pop("includes", [])
        if target == "actions":
            groups["action_variants"] = body.pop("variant_includes", [])
        if target == "rules":
            groups["placements"] = body.pop("placements", [])
            catalog_tables = body.pop("catalog_tables", {})
            if not isinstance(catalog_tables, dict):
                raise ValueError("catalog_tables must map catalog IDs to source files")
            for catalog, path in catalog_tables.items():
                source = path
                fragment = _read_fragment(root, path, declared)
                entries = _family_rows(root, source, fragment, "catalog_entries")["catalog_entries"]
                _merge_rules(body, {"action_catalogs": {catalog: entries}})
        elif target == "offers":
            reference = document_reference(root, manifest, name) or name
            body["offers"], _ = _book_rows(body, root, reference)
            body.pop("tables", None)
            families = body.pop("families", [])
            for family in families:
                if set(family) != {"from", "offer"} or family["from"] != "retail.products":
                    raise ValueError("expected a retail.products offer family")
                for source in sources.retail:
                    retail = Retail.model_validate(_read_fragment(root, source, declared))
                    for location, shop in retail.shops.items():
                        for index, product in enumerate(shop.products):
                            binding = _purchase_binding(product, location, retail.purchase_action)
                            params = binding.get("parameters", {})
                            inputs = binding.get("agent_parameters", {})
                            if product.max_quantity is not None:
                                inputs["quantity"].update(minimum=1, maximum=product.max_quantity)
                            row = {**product.model_dump(), "location": location, "quantity_input": inputs,
                                   "quantity_binding": params.get("quantity", 1)}
                            row["label"] = binding["agent_label"]
                            for field in ("summary", "purpose", "success_results", "failure_results"):
                                if row[field]:
                                    row[field] = binding[field]
                            offer = bind_row(family["offer"], row)
                            if binding.get("parameter_defaults"):
                                offer["parameter_defaults"] = binding["parameter_defaults"]
                            body.setdefault("offers", []).append(offer)
                            record_generated(root, source, ("shops", location, "products", index, "id"), "offers", offer["id"])
        elif target in {"actions", "initial_bt_ids"} or (
            target == "behavior_bindings" and not any(document_reference(root, manifest, file) and (file in manifest.get("documents", {}) or (root / file).is_file()) for file in ("intents.yaml", "offers.yaml"))
        ):
            groups["retail"] = sources.retail
        for kind, paths in groups.items():
            source = name
            if not isinstance(paths, list):
                raise ValueError(f"{kind} sources must be a list of file paths")
            for entry in paths:
                source = name
                if kind == "action_variants" and isinstance(entry, dict) and entry.keys() == {"intent_terms"}:
                    source = entry["intent_terms"]
                    _register_intent_terms(body, root, source, _read_fragment(root, source, declared), declared)
                    continue
                family = isinstance(entry, dict) and entry.keys() == {"family"} and kind in {"action_variants", "behavior_bindings", "offers"}
                path = entry["family"] if family else entry
                if not isinstance(path, str):
                    raise ValueError(f"invalid {kind} source {entry!r}")
                source = path
                fragment = _read_fragment(root, source, declared)
                if family:
                    fragment = _family_rows(root, source, fragment, kind)
                _merge_fragment(body, target, kind, fragment, root, source)
        if target == "actions":
            for action, entries in body.pop("action_kinds", {}).items():
                _register_variants(body, action, entries)
        if target == "actions" and "action_defaults" in body:
            source = name
            defaults = body.pop("action_defaults")
            allowed = {"kind", "executor", "interrupt_policy", "interaction_policy", "version", "parameters", "failure"}
            if not isinstance(defaults, dict) or defaults.keys() - allowed:
                raise ValueError(f"action_defaults accepts only {', '.join(sorted(allowed))}")
            body["actions"] = [defaults | row for row in body.get("actions", [])]
        if target == "behavior_bindings" and "behavior_defaults" in body:
            defaults = body.pop("behavior_defaults")
            if not isinstance(defaults, dict) or defaults.keys() - {"version", "cooldown_minutes", "copy_label"}:
                raise ValueError("behavior_defaults accepts version, cooldown_minutes and copy_label")
            copies = defaults.pop("copy_label", [])
            if not isinstance(copies, list) or any(field not in {"summary", "description"} for field in copies):
                raise ValueError("behavior_defaults.copy_label accepts summary and description")
            for field in ("behavior_trees", "behavior_bindings"):
                if field in body:
                    body[field] = [defaults | {copy: row["agent_label"] for copy in copies if copy not in row} | row
                                   for row in body[field]]
    except (OSError, yaml.YAMLError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise ContentError(f"{source}: {exc}") from exc
    return body

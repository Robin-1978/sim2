"""Parameterised execution templates and the choices that bind them to a world."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from jsonschema import Draft202012Validator
from referencing import Registry

from ..world.library import load_library
from .bindings import expand_behavior_binding

COMMON_TEMPLATES = load_library("behavior_trees.yaml")["templates"]
_MISSING = object()


def common_template(name: str) -> dict:
    return {"id": name, "version": 1, **COMMON_TEMPLATES[name]}


def port_validator(template: dict) -> Draft202012Validator:
    ports = template.get("ports", {})
    if not isinstance(ports, dict) or "travel_action" in ports:
        raise ValueError(f"BT {template['id']}: expected named ports")
    schema = {"type": "object", "properties": ports, "required": list(ports), "additionalProperties": False}
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, registry=Registry())


def _argument(path: str, scope: dict):
    if not isinstance(path, str) or not path:
        raise ValueError("expected a named BT argument")
    value = scope
    for key in path.split("."):
        if isinstance(value, dict) and key in value:
            value = value[key]
        elif isinstance(value, list) and key.isdecimal() and int(key) < len(value):
            value = value[int(key)]
        else:
            return _MISSING
    return value


def _expand(source: Any, scope: dict) -> Any:
    if isinstance(source, list):
        nodes = []
        for item in source:
            if isinstance(item, dict) and "for_each" in item:
                if set(item) != {"for_each", "as", "emit"} or not isinstance(item["as"], str):
                    raise ValueError("for_each requires a list argument, a local name and an emit template")
                values = _argument(item["for_each"], scope)
                if not isinstance(values, list):
                    raise ValueError(f"expected a list for {item['for_each']}")
                nodes.extend(_expand(item["emit"], scope | {item["as"]: value}) for value in values)
            else:
                nodes.append(_expand(item, scope))
        return nodes
    if isinstance(source, dict):
        if "arg" in source:
            if source.keys() - {"arg", "default"}:
                raise ValueError("unexpected fields on a BT argument")
            value = _argument(source["arg"], scope)
            if value is not _MISSING:
                return value
            if "default" in source:
                return source["default"]
            raise ValueError(f"missing BT argument {source['arg']}")
        if "if_present" in source:
            if set(source) != {"if_present", "then", "else"}:
                raise ValueError("if_present requires then and else")
            present = _argument(source["if_present"], scope) is not _MISSING
            return _expand(source["then" if present else "else"], scope)
        return {key: _expand(value, scope) for key, value in source.items()}
    return source


def bind_offer(offer: dict, template: dict) -> dict:
    scope = {**template.get("defaults", {}), **offer.get("args", {}), "travel_action": offer.get("travel_action")}
    return {k: v for k, v in offer.items() if k not in {"args", "travel_action"}} | {
        "nodes": _expand(template["nodes"], scope), "bt_version": template.get("version", 1),
    }


class BehaviorCatalog(Mapping[str, dict[str, Any]]):
    """A read snapshot. Enumerating IDs or labels never compiles execution plans."""

    def __init__(self, definitions: list[dict], offers: list[dict]):
        self.templates = {row["id"]: row for row in definitions if row.get("template_only")}
        self.entries = {row["id"]: row for row in definitions if not row.get("template_only")}
        self.entries.update((row["id"], row) for row in offers)
        self._bound: dict[str, dict] = {}

    def granted_ids(self, explicit) -> list[str]:
        grants = dict.fromkeys(explicit)
        base = set(grants)
        grants.update((name, None) for name, entry in self.entries.items() if "bt" in entry and entry.get("grant_from") in base)
        return list(grants)

    def __iter__(self) -> Iterator[str]:
        return iter(self.entries)

    def __len__(self) -> int:
        return len(self.entries)

    def __contains__(self, key: object) -> bool:
        return key in self.entries

    def __getitem__(self, key: str) -> dict:
        if key not in self._bound:
            row = self.entries[key]
            if "bt" in row:
                self._bound[key] = bind_offer(row, self.templates[row["bt"]])
            else:
                self._bound[key] = expand_behavior_binding(row)
        return self._bound[key]

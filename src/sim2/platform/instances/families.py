"""Compile named package rows into registered Action kinds and behavior bindings."""

from __future__ import annotations

import re
from collections.abc import Callable
from copy import deepcopy
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ...dsl.evaluation import UNKNOWN, evaluate_tree
from ...dsl.expressions import numeric_formula, parse_expression
from ...world.library import load_library

_NAME = r"[A-Za-z_][A-Za-z_0-9]*"
Name = Annotated[str, Field(pattern=f"^{_NAME}$")]
ParameterType = Literal["id", "string", "integer", "positive_integer", "boolean", "list", "mapping"]
_TYPES = {"id": str, "string": str, "integer": int, "positive_integer": int, "boolean": bool, "list": list, "mapping": dict}
_SLOT = re.compile(r"\$\{(" + _NAME + r")\}|\$\{")


class FamilySupport(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    objects: list[dict[str, Any]] = []
    resources: list[dict[str, Any]] = []
    grants: list[str] = []
    result_labels: dict[str, str] = {}
    upgrade_guards: list[dict[str, Any]] = []


class Family(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    parameters: dict[Name, ParameterType]
    defaults: dict[Name, Any] = {}
    rows: Annotated[dict[Name, dict[Name, Any]], Field(min_length=1)]
    computed: dict[Name, str] = {}
    checks: list[str] = []
    action_variants: dict[Name, dict[str, Any]] = {}
    offers: list[dict[str, Any]] = []
    behavior_bindings: list[dict[str, Any]] = []
    catalog_entries: list[dict[str, Any]] = []
    support: FamilySupport | None = None

    def arguments(self, key: str, row: dict) -> dict:
        values = {name: bind_row(value, {"key": key}) for name, value in self.defaults.items()} | row
        if "key" in self.parameters:
            raise ValueError("key is reserved for the row ID")
        if values.keys() != self.parameters.keys():
            missing = sorted(self.parameters.keys() - values.keys())
            extra = sorted(values.keys() - self.parameters.keys())
            raise ValueError(f"missing parameters {missing}, unexpected parameters {extra}")
        for name, kind in self.parameters.items():
            value = values[name]
            if (type(value) is not _TYPES[kind] or (kind == "id" and not re.fullmatch(_NAME, value))
                    or (kind == "positive_integer" and value < 1)):
                raise ValueError(f"{name} must be {kind}")
        for name, formula in self.computed.items():
            if name in values or name == "key":
                raise ValueError(f"computed field {name} shadows a parameter")
            result = _evaluate_row(numeric_formula(formula, ("row",)), values)
            if type(result) is not int:
                raise ValueError(f"computed field {name} requires an integer result")
            values[name] = result
        for check in self.checks:
            if _evaluate_row(parse_expression(check), values) is not True:
                raise ValueError(f"expected {check}")
        return values | {"key": key}


def _evaluate_row(tree, values: dict) -> Any:
    def resolve(path: str) -> Any:
        return values.get(path.removeprefix("row."), UNKNOWN) if path.startswith("row.") else UNKNOWN

    return evaluate_tree(tree, resolve, lambda _scope, _key: UNKNOWN, zero_division=UNKNOWN)


def bind_row(value: Any, arguments: dict) -> Any:
    if isinstance(value, str) and "${" in value:
        def replacement(match: re.Match) -> Any:
            name = match.group(1)
            if name not in arguments:
                raise ValueError(f"unknown or malformed parameter {match.group()}")
            return arguments[name]

        if match := _SLOT.fullmatch(value):
            return deepcopy(replacement(match))

        def scalar(match: re.Match) -> str:
            item = replacement(match)
            if not isinstance(item, (int, str)):
                raise ValueError(f"{match.group()} must be scalar inside text")
            return str(item)

        return _SLOT.sub(scalar, value)
    if isinstance(value, dict):
        result = {}
        merged: set[str] = set()
        if "merge" in value:
            key = value["merge"]
            mapping = arguments.get(key) if isinstance(key, str) else None
            if not isinstance(mapping, dict):
                raise ValueError("merge requires a named mapping parameter")
            for field, item in mapping.items():
                result[field] = bind_row(item, arguments)
                merged.add(field)
        for key, item in value.items():
            if key == "merge":
                continue
            field = bind_row(key, arguments)
            if not isinstance(field, str) or (field in result and field not in merged):
                raise ValueError(f"invalid or duplicate field {field!r}")
            result[field] = bind_row(item, arguments)
        return result
    if isinstance(value, list):
        items = []
        for item in value:
            if isinstance(item, dict) and item.keys() == {"splice"}:
                values = arguments.get(item["splice"]) if isinstance(item["splice"], str) else None
                if not isinstance(values, list):
                    raise ValueError("splice requires a named list parameter")
                items.extend(deepcopy(values))
            elif isinstance(item, dict) and item.keys() == {"when", "emit"}:
                condition = item["when"]
                if not isinstance(condition, str) or condition not in arguments:
                    raise ValueError("when requires a named row parameter")
                if arguments[condition]:
                    items.append(bind_row(item["emit"], arguments))
            else:
                items.append(bind_row(item, arguments))
        return items
    return value


def expand_family(fragment: dict, target: str, *, record: Callable[[str, str, str], None] | None = None) -> dict:
    if "extends" in fragment:
        name = fragment["extends"]
        shared = load_library("families.yaml")
        if set(fragment) != {"extends", "rows"} or not isinstance(name, str) or name not in shared:
            raise ValueError("expected a registered family and its rows")
        fragment = {**shared[name], "rows": fragment["rows"]}
    family = Family.model_validate(fragment)
    templates = getattr(family, target)
    if not templates:
        raise ValueError(f"family has no {target} templates")
    variants: dict[str, dict] = {}
    bindings: list[dict] = []
    for key, row in family.rows.items():
        try:
            arguments = family.arguments(key, row)
            if target in {"behavior_bindings", "offers", "catalog_entries"}:
                generated = bind_row(templates, arguments)
                bindings.extend(generated)
                if record:
                    for item in generated:
                        record(key, target, item["id"])
            else:
                for action, terms in templates.items():
                    variants.setdefault(action, {})[key] = bind_row(terms, arguments)
                    if record:
                        record(key, "action_variants", f"{action}.{key}")
        except ValueError as error:
            raise ValueError(f"row {key}: {error}") from error
    return {target: bindings} if target in {"behavior_bindings", "offers", "catalog_entries"} else variants

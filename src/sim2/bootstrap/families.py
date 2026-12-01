"""Compile named package rows into registered Action kinds and behavior bindings."""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..world.library import load_library

_NAME = r"[A-Za-z_][A-Za-z_0-9]*"
Name = Annotated[str, Field(pattern=f"^{_NAME}$")]
ParameterType = Literal["id", "string", "integer", "positive_integer", "boolean", "list", "mapping"]
_TYPES = {"id": str, "string": str, "integer": int, "positive_integer": int, "boolean": bool, "list": list, "mapping": dict}
_SLOT = re.compile(r"\$\{(" + _NAME + r")\}|\$\{")


class Family(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    parameters: dict[Name, ParameterType]
    defaults: dict[Name, Any] = {}
    rows: Annotated[dict[Name, dict[Name, Any]], Field(min_length=1)]
    action_variants: dict[Name, dict[str, Any]] = {}
    offers: list[dict[str, Any]] = []
    behavior_bindings: list[dict[str, Any]] = []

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
        return values | {"key": key}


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
        if "merge" in value:
            key = value["merge"]
            mapping = arguments.get(key) if isinstance(key, str) else None
            if not isinstance(mapping, dict):
                raise ValueError("merge requires a named mapping parameter")
            result.update(deepcopy(mapping))
        for key, item in value.items():
            if key == "merge":
                continue
            field = bind_row(key, arguments)
            if not isinstance(field, str) or field in result:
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
            else:
                items.append(bind_row(item, arguments))
        return items
    return value


def expand_family(fragment: dict, target: str) -> dict:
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
            if target in {"behavior_bindings", "offers"}:
                bindings.extend(bind_row(templates, arguments))
            else:
                for action, terms in templates.items():
                    variants.setdefault(action, {})[key] = bind_row(terms, arguments)
        except ValueError as error:
            raise ValueError(f"row {key}: {error}") from error
    return {target: bindings} if target in {"behavior_bindings", "offers"} else variants

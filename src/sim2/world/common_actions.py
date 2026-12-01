"""Import Action contracts from the platform's shared YAML library."""

from copy import deepcopy

from .library import load_library


def import_common_actions(imports: dict) -> list[dict]:
    if not isinstance(imports, dict):
        raise ValueError("common_actions must map registered names to settings")
    library = load_library("actions.yaml")
    rows = []
    for name, settings in imports.items():
        if name not in library["actions"]:
            raise ValueError(f"unknown common Action {name}")
        if not isinstance(settings, dict) or settings.keys() - {
            "description", "duration", "preconditions", "effects", "parameters",
            "parameter_defaults", "success", "costs",
        }:
            raise ValueError(f"invalid common Action settings for {name}")
        contract = dict(library["actions"][name])
        defaults = library["defaults"]
        if contract.pop("dispatch", "kind") == "kind":
            defaults = defaults | library["kind_defaults"]
        row = {"id": name, "description": name.replace("_", " "),
               "success": {"condition": "actor.alive", "result": name}}
        rows.append(deepcopy(row | defaults | contract | settings))
    return rows

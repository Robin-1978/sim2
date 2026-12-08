"""Explicit role registrations for test worlds with synthetic evolution policies."""

from copy import deepcopy
from functools import lru_cache

import yaml
from worlds import world_path


@lru_cache(maxsize=None)
def _role_declarations(world: str) -> dict:
    source = world_path(world) / "evolution.yaml"
    return yaml.safe_load(source.read_text())["agent_roles"]


def role_tools(role: str, world: str = "three_lanterns_town") -> list[str]:
    return list(_role_declarations(world)[role]["tools"])


def agent_roles(*names: str) -> dict:
    declared = _role_declarations("three_lanterns_town")
    return {name: deepcopy(declared[name]) for name in names}


class DirectorChoice:
    """Explicit model decision for tests that exercise subsequent transactions."""

    def __init__(self, target: str):
        self.target = target

    def complete_json(self, **kwargs):
        return {"target_cell": self.target, "reason": "Review this available development area."}

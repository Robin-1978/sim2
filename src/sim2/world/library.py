"""Shared, packaged world-authoring definitions."""

from functools import cache
from importlib.resources import files

import yaml


@cache
def load_library(name: str) -> dict:
    path = files("sim2.world").joinpath("library", name)
    return yaml.safe_load(path.read_text(encoding="utf-8"))

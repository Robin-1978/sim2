"""The evidence and operations a Platform service offers for one model task."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ModelTask:
    role: str
    task_type: str
    system: str
    briefing: dict[str, Any] | str
    submit_tool: str
    reads: dict[str, Callable[[dict[str, Any]], dict[str, Any]]]
    submit: Callable[[dict[str, Any]], dict[str, Any]] | None = None

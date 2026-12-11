"""Authored checkpoints and the additional YAML documents they reference."""

import re
from typing import Any, Literal
from pydantic import BaseModel, Field, NonNegativeInt

OpeningOrder = tuple[NonNegativeInt, str, str, str, dict[str, Any]]


class Opening(BaseModel):
    second: NonNegativeInt
    commands: list[OpeningOrder]


class OpeningBook(BaseModel):
    player: str
    scoring: Literal["valley", "assurance", "freight"]
    commands: list[OpeningOrder]
    openings: dict[str, Opening] = Field(min_length=1)
    fair: str = ""


def fair_source(book: dict, sources: list) -> str:
    name = book.get("fair", "")
    if name and (not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_]*\.yaml", name)
                 or name not in sources or name in {"manifest.yaml", "rts.yaml", "setting.yaml", "openings.yaml"}):
        raise ValueError("Opening fair must reference a declared consignment YAML source")
    return name

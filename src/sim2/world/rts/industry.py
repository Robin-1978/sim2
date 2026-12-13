"""A declarative charter. Names are display text; effects have no executable payload."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Name = Annotated[str, Field(min_length=2, max_length=14, pattern=r"^[一-鿿a-zA-Z0-9·]+$")]


class Stage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: Name
    module: Literal["mill", "press", "dryer", "loft"]

    @property
    def seconds(self) -> int:
        return {"mill": 120, "press": 30, "dryer": 90, "loft": 60}[self.module]


class Charter(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    statute: Name
    industry: Name
    building: Name
    product: Name
    admission: Literal["open", "carrier", "relief", "partner"]
    material: Literal["wood", "grain"]
    allocation: Literal["shortage", "harvest"]
    reserve: int = Field(ge=1, le=5)
    target: int = Field(ge=1, le=6)
    form: Literal["tower", "hall", "kiln"]

    process: list[Stage] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def validate_process(self) -> Charter:
        modules = {stage.module for stage in self.process}
        if len(modules) != len(self.process) or len({s.name for s in self.process}) != len(self.process):
            raise ValueError("repeated_stage")
        if ("dryer" in modules and self.allocation != "shortage"
                or "loft" in modules and self.allocation != "harvest"):
            raise ValueError("incompatible_process")
        return self

    @property
    def input_amount(self) -> int:
        return 1 + int(any(s.module == "press" for s in self.process))

    @property
    def yield_amount(self) -> int:
        return (2 if self.allocation == "harvest" else 1) + len(self.process)

    @property
    def output(self) -> str:
        return "grain" if self.material == "wood" else "wood"

    @property
    def duration(self) -> int:
        return (180 if self.allocation == "shortage" else 240) + sum(s.seconds for s in self.process)

    @property
    def signature(self) -> tuple:
        return (self.admission, self.material, self.allocation, self.reserve, self.target,
                self.input_amount, self.yield_amount, self.duration)

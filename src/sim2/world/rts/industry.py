"""A declarative charter. Names are display text; effects have no executable payload."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Name = Annotated[str, Field(min_length=2, max_length=14, pattern=r"^[一-鿿a-zA-Z0-9·]+$")]


class Charter(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    statute: Name
    industry: Name
    building: Name
    product: Name
    admission: Literal["open", "carrier", "relief"]
    material: Literal["wood", "grain"]
    allocation: Literal["shortage", "harvest"]
    reserve: int = Field(ge=1, le=5)
    target: int = Field(ge=1, le=6)
    form: Literal["tower", "hall", "kiln"]

    @property
    def output(self) -> str:
        return "grain" if self.material == "wood" else "wood"

    @property
    def duration(self) -> int:
        return 180 if self.allocation == "shortage" else 240

    @property
    def signature(self) -> tuple:
        return self.admission, self.material, self.allocation, self.reserve, self.target

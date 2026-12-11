"""Authored market days. One household can take one bid per consignment."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator

Good = Literal["tea", "bamboo", "scrip", "grain", "wood"]


class Bid(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    name: str
    seconds: PositiveInt
    cost: dict[Good, PositiveInt] = Field(default_factory=dict)
    gain: dict[Good, PositiveInt] = Field(min_length=1)


class Lot(BaseModel):
    name: str
    at: int = Field(ge=0)
    window: PositiveInt
    bids: list[str] = Field(min_length=2)


class ClosingRate(BaseModel):
    inputs: list[Literal["tea", "bamboo", "scrip"]] = Field(min_length=1)
    per_unit: PositiveInt
    output: Literal["grain", "wood"]


class Fair(BaseModel):
    closing_rates: list[ClosingRate] = Field(default_factory=list)
    bids: dict[str, Bid]
    lots: list[Lot] = Field(min_length=1)

    @model_validator(mode="after")
    def verify_calendar(self):
        inputs = [good for rate in self.closing_rates for good in rate.inputs]
        if len(set(inputs)) != len(inputs):
            raise ValueError("Closing rates cannot spend the same stock twice")
        for lot in self.lots:
            if len(set(lot.bids)) != len(lot.bids) or not set(lot.bids) <= self.bids.keys():
                raise ValueError("Invalid consignment bid list")
        if any(a.at >= b.at for a, b in zip(self.lots, self.lots[1:])):
            raise ValueError("Consignments must be in chronological order")
        return self

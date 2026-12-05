"""Validate a seasonal campaign and its world-authored references."""
from typing import Annotated, Literal

from pydantic import BaseModel, Field, PositiveInt, ValidationError, model_validator


Percent = Annotated[float, Field(ge=0, le=100)]
MapPoint = tuple[Percent, Percent]


class Port(BaseModel):
    name: str
    point: MapPoint
    dock: MapPoint | None = None
    requires_deliveries: int = Field(default=0, ge=0)
    opens_after: int = Field(default=0, ge=0)


class Market(BaseModel):
    title: str
    cargo: str
    buyer: str
    seller: str
    origin: str
    destination: str
    map_via: MapPoint | None = None
    map_detour: MapPoint | None = None
    cargo_sprite: str | None = None
    price: PositiveInt
    freight: PositiveInt
    demand: PositiveInt


class Habitat(BaseModel):
    name: str
    initial: PositiveInt
    capacity: PositiveInt
    regrowth: int = Field(ge=0)
    winter_regrowth: int = Field(ge=0)
    restoration: PositiveInt


class Project(BaseModel):
    question: str
    proposal: str
    activity: str
    participant: str
    sponsor: str
    domain: str
    port: str | None = None
    signal: Literal["deliveries", "shortages", "lessons", "depletion"]
    threshold: PositiveInt
    cost: PositiveInt
    effect: Literal["crew", "reserve", "production", "teach", "restore"]


class Ambition(BaseModel):
    title: str
    proposal: str
    capability: str
    lessons: int = Field(ge=0)
    shifts: int = Field(ge=0)


class CampaignConfig(BaseModel):
    title: str
    brief: str
    tide_minutes: PositiveInt
    opening_slots: PositiveInt
    season_length: PositiveInt
    winter_turns: PositiveInt
    opening_cash: PositiveInt
    wage: PositiveInt
    fee: PositiveInt
    hire_cost: PositiveInt
    stake: PositiveInt
    charter_term: PositiveInt
    household_cash: PositiveInt
    public_market: str
    workshop_market: str
    ports: dict[str, Port]
    markets: dict[str, Market]
    projects: dict[str, Project]
    habitats: dict[str, Habitat]
    ambitions: dict[str, list[Ambition]]
    residents: list[str]
    crews: list[str]
    civic_fund: str
    paths: dict[Literal["company", "service", "charter"], str]

    path_goals: dict[Literal["company", "service", "charter"], str]

    @model_validator(mode="after")
    def references(self):
        people = set(self.residents)
        if (not self.crews or set(self.crews) - people or self.civic_fund not in people
                or len(people) != len(self.residents) or len(set(self.crews)) != len(self.crews)
                or len(self.crews) < 2 or not self.projects or len(self.paths) != 3 or self.paths.keys() != self.path_goals.keys()
                or self.public_market not in self.markets or self.workshop_market not in self.markets
                or not 1 < self.winter_turns < self.season_length
                or self.hire_cost <= self.wage):
            raise ValueError("invalid seasonal schedule, occupations or community members")
        if self.habitats.keys() - self.markets.keys() or any(h.initial > h.capacity for h in self.habitats.values()):
            raise ValueError("invalid habitat market or carrying capacity")
        for market in self.markets.values():
            if ({market.buyer, market.seller} - people or market.buyer == market.seller
                    or {market.origin, market.destination} - self.ports.keys()
                    or market.freight <= self.fee + self.hire_cost):
                raise ValueError("invalid market parties, endpoints or freight")
        if self.ambitions.keys() - people or any(
                wish.capability not in self.projects for stages in self.ambitions.values() for wish in stages):
            raise ValueError("ambitions must refer to residents and available capabilities")
        for project in self.projects.values():
            if {project.sponsor, project.participant} - people or project.sponsor == project.participant:
                raise ValueError("invalid project participants")
            if project.port is not None and project.port not in self.ports:
                raise ValueError("campaign projects must use authored ports")
        return self


def campaign_errors(raw: dict, residents: set[str]) -> list[str]:
    try:
        campaign = CampaignConfig.model_validate(raw)
    except ValidationError as exc:
        return [f"scheduled_transport.campaign: {err['loc']} {err['msg']}" for err in exc.errors()]
    return ["campaign residents must have authored identities"] if set(campaign.residents) - residents else []

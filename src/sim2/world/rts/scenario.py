"""Compiled world-package data for the deterministic RTS simulation."""

from __future__ import annotations

from pathlib import Path
from typing import Literal
from hashlib import sha256

import yaml
from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt, model_validator

from .camp import CampProgram


Resource = Literal["grain", "wood"]
UnitKind = Literal["worker", "guard", "wagon"]


class Definition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class NodeSpec(Definition):
    name: str
    contestable: bool = False
    ledger: bool = False
    timber: int = Field(default=0, ge=0)
    defense_project: str = ""


class BoardingWindow(Definition):
    period: PositiveInt
    duration: PositiveInt
    offset: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_window(self) -> BoardingWindow:
        if self.duration > self.period or self.offset >= self.period:
            raise ValueError("Boarding window must fit its cycle")
        return self

    def next_entry(self, second: int) -> int:
        phase = (second - self.offset) % self.period
        return second if phase < self.duration else second + self.period - phase


class EdgeSpec(Definition):
    ends: tuple[str, str]
    seconds: PositiveInt
    shared: bool = False
    gate: str = ""
    project: str = ""
    work_trail: bool = False
    widen: str = ""
    boarding: BoardingWindow | None = None
    wagon_escort: bool = False

    def other(self, node: str) -> str:
        first, last = self.ends
        return last if node == first else first


class FactionSpec(Definition):
    name: str
    home: str
    policy: Literal["trade", "engineering", "cooperation"]
    preferred_gate: str
    stock: dict[str, dict[Resource, int]]
    loaded_grain: int = Field(default=0, ge=0)


class UnitSpec(Definition):
    name: str
    capacity: PositiveInt
    limit: PositiveInt
    training_seconds: PositiveInt
    cost: dict[Resource, PositiveInt]


class MarketSpec(Definition):
    node: str
    owner: str
    initial_food: int = Field(ge=0)
    target_food: PositiveInt
    demand_seconds: PositiveInt
    food_per_order: PositiveInt
    wood_per_order: PositiveInt
    reward_wood: PositiveInt
    order_seconds: PositiveInt
    max_open: PositiveInt
    retry_seconds: PositiveInt
    priority_seconds: PositiveInt
    production_start: PositiveInt
    production_seconds: PositiveInt


class ProjectSpec(Definition):
    name: str
    site: str
    work_seconds: PositiveInt
    wood: PositiveInt
    initially_approved: bool = False
    survey_node: str = ""
    survey_seconds: PositiveInt = 60
    trigger: Literal["", "blocked_shipments", "lane_queue"] = ""
    trigger_edge: str = ""
    evidence_window: PositiveInt = 720
    wait_seconds: PositiveInt = 120
    required_evidence: PositiveInt = 2
    requires_adoption: str = ""
    adoption_edges: tuple[str, ...] = ()


class PostPolicy(Definition):
    max_home_march_seconds: PositiveInt
    short_supply_home_march_seconds: PositiveInt | None = None
    renew_supply_after_deliveries: PositiveInt | None = None
    one_order_home_march_seconds: PositiveInt | None = None
    priorities: tuple[Literal["avoid_rivals", "continue_pair", "keep_assignment", "short_march", "map_order"], ...] = Field(min_length=1)

    def home_budget(self, opening_grain: int | None, order_size: int, last_deliveries: int) -> tuple[int, str]:
        if self.short_supply_home_march_seconds is not None:
            if opening_grain is not None and opening_grain < order_size:
                return self.short_supply_home_march_seconds, "short_supply"
            if self.renew_supply_after_deliveries and last_deliveries >= self.renew_supply_after_deliveries:
                return self.short_supply_home_march_seconds, "renew_supply"
        if opening_grain == order_size and self.one_order_home_march_seconds is not None:
            return self.one_order_home_march_seconds, "one_order"
        return self.max_home_march_seconds, "normal"

    @model_validator(mode="after")
    def validate_policy(self) -> PostPolicy:
        if self.renew_supply_after_deliveries is not None and self.short_supply_home_march_seconds is None:
            raise ValueError("Renewing a supply route requires a short-supply march budget")
        budgets = [seconds for seconds in (self.short_supply_home_march_seconds, self.one_order_home_march_seconds,
                                           self.max_home_march_seconds) if seconds is not None]
        if budgets != sorted(budgets):
            raise ValueError("March budgets must increase or stay equal as market supplies rise")
        if len(self.priorities) != len(set(self.priorities)):
            raise ValueError("Each secondary post priority must occur only once")
        return self


class ValleySpec(Definition):
    defense_order: tuple[str, str, str]
    gate_order: tuple[str, str, str]
    frontage_seconds: PositiveInt = 360
    steward_seconds: PositiveInt = 60
    inspection_seconds: PositiveInt = 60
    repair_seconds: PositiveInt = 120
    repair_wood: PositiveInt = 1
    wear_uses: PositiveInt = 4
    wear_delay: PositiveInt = 60
    use_cap: PositiveInt = 2
    post_policy: PostPolicy | None = None


class Scenario(Definition):
    title: str
    seed: int
    season_seconds: PositiveInt
    seconds_per_wall_second: PositiveFloat
    campaign_seasons: PositiveInt
    titles_to_win: PositiveInt
    distinct_exits_to_win: PositiveInt
    min_deliveries: PositiveInt
    stable_route_seconds: PositiveInt
    ration_seconds: PositiveInt
    pressure_seconds: PositiveInt
    occupation_seconds: PositiveInt
    vacancy_seconds: PositiveInt
    transfer_seconds: PositiveInt
    transfer_seconds_by_resource: dict[Resource, PositiveInt] = Field(default_factory=dict)
    permit_seconds: PositiveInt
    permit_fee: PositiveInt
    surety: PositiveInt
    market: MarketSpec
    nodes: dict[str, NodeSpec]
    edges: dict[str, EdgeSpec]
    factions: dict[str, FactionSpec]
    units: dict[UnitKind, UnitSpec]
    production_seconds: PositiveInt
    production_seconds_by_resource: dict[Resource, PositiveInt] = Field(default_factory=dict)
    grain_yield: PositiveInt
    camp_wood_yield: PositiveInt
    forest_wood_yield: PositiveInt
    depot_seconds: PositiveInt
    depot_cost: PositiveInt
    depot_capacity: PositiveInt
    projects: dict[str, ProjectSpec]
    planning_seconds: PositiveInt = 240
    replanning_seconds: PositiveInt = 60
    plan_lifetime: PositiveInt = 120
    model_timeout: PositiveFloat = 8.0
    priority_offset: int = Field(default=0, ge=0)
    map_id: str = Field(default="three_banners", pattern=r"^[a-z][a-z0-9_]*$")
    assurance_enabled: bool = False
    valley: ValleySpec | None = None
    camp_orders: CampProgram | None = None

    @model_validator(mode="after")
    def resolve_references(self) -> Scenario:
        if len(self.factions) < 2 or set(self.units) != {"worker", "guard", "wagon"}:
            raise ValueError("A scenario requires competing factions and the three unit types")
        if self.market.owner in self.factions or self.market.node not in self.nodes:
            raise ValueError("The market requires its own account at a declared node")
        if self.market.food_per_order > self.units["wagon"].capacity:
            raise ValueError("An order must fit in a wagon")
        if self.stable_route_seconds > self.season_seconds or self.titles_to_win > self.campaign_seasons:
            raise ValueError("Campaign targets must fit inside the season and campaign clocks")
        if len({faction.home for faction in self.factions.values()}) != len(self.factions):
            raise ValueError("Factions require distinct home nodes")
        for faction in self.factions.values():
            self.require_nodes((faction.home, faction.preferred_gate, *faction.stock))
            if faction.loaded_grain > self.units["wagon"].capacity:
                raise ValueError("The starting cargo exceeds its wagon capacity")
            if any(amount < 0 for stock in faction.stock.values() for amount in stock.values()):
                raise ValueError("The starting stock must be nonnegative")
        for edge in self.edges.values():
            self.require_nodes((*edge.ends, edge.gate))
            if edge.ends[0] == edge.ends[1] or (edge.gate and edge.gate not in edge.ends):
                raise ValueError("An edge requires distinct endpoints and a gate on that edge")
            self.require_projects((edge.project, edge.widen))
        for node in self.nodes.values():
            self.require_projects((node.defense_project,))
        for project in self.projects.values():
            self.require_nodes((project.site, project.survey_node))
            self.require_projects((project.requires_adoption,))
            if any(edge and edge not in self.edges for edge in (*project.adoption_edges, project.trigger_edge)):
                raise ValueError("A project references an unknown edge")
        if self.valley:
            posts = {node for node, spec in self.nodes.items() if spec.contestable}
            gates = {edge for edge, spec in self.edges.items() if self.market.node in spec.ends}
            if (len(self.factions) != 3 or len(posts) != 3 or posts != set(self.valley.defense_order)
                    or len(set(self.valley.gate_order)) != 3 or not set(self.valley.gate_order).issubset(gates)):
                raise ValueError("The valley campaign requires three factions, defense posts and ranked market entrances")
        return self

    def require_nodes(self, refs: tuple[str, ...]) -> None:
        if any(ref and ref not in self.nodes for ref in refs):
            raise ValueError(f"Unknown map node in {refs}")

    def require_projects(self, refs: tuple[str, ...]) -> None:
        if any(ref and ref not in self.projects for ref in refs):
            raise ValueError(f"Unknown project in {refs}")

    def transfer_time(self, resource: Resource) -> int:
        return self.transfer_seconds_by_resource.get(resource, self.transfer_seconds)

    def production_time(self, resource: Resource) -> int:
        return self.production_seconds_by_resource.get(resource, self.production_seconds)

    @property
    def fingerprint(self) -> str:
        # Preserve the identity stored in saves made before map/rules selection.
        excluded = {"edges": {key: {field for field in ("boarding", "wagon_escort") if not getattr(edge, field)}
                              for key, edge in self.edges.items()}}
        if self.camp_orders is None:
            excluded["camp_orders"] = True
        elif not self.camp_orders.native_commands:
            excluded["camp_orders"] = {"native_commands"}
        for field in ("transfer_seconds_by_resource", "production_seconds_by_resource"):
            if not getattr(self, field):
                excluded[field] = True
        if self.valley is None:
            excluded["valley"] = True
        elif self.valley.post_policy is None:
            excluded["valley"] = {"post_policy"}
        else:
            optional = {name for name in ("short_supply_home_march_seconds", "renew_supply_after_deliveries", "one_order_home_march_seconds")
                        if getattr(self.valley.post_policy, name) is None}
            if optional:
                excluded["valley"] = {"post_policy": optional}
        if self.map_id == "three_banners":
            excluded["map_id"] = True
        if not self.assurance_enabled:
            excluded["assurance_enabled"] = True
        return sha256(self.model_dump_json(exclude=excluded).encode("utf-8")).hexdigest()

    @classmethod
    def from_package(cls, package: Path, *, scoring: Literal["assurance", "freight", "valley"] | None = None) -> Scenario:
        manifest = yaml.safe_load((package / "manifest.yaml").read_text(encoding="utf-8"))
        if (not isinstance(manifest, dict) or manifest.get("runtime") != "rts"
                or not isinstance(manifest.get("sources"), list) or "rts.yaml" not in manifest["sources"]):
            raise ValueError("The world package does not declare an RTS scenario")
        data = yaml.safe_load((package / "rts.yaml").read_text(encoding="utf-8"))
        if scoring not in {None, "assurance", "freight", "valley"}:
            raise ValueError(f"Unknown scoring rule: {scoring}")
        if scoring == "valley":
            if not data.get("valley"):
                raise ValueError("The world package does not define a valley campaign")
        else:
            data.pop("valley", None)
        if scoring is not None:
            data["assurance_enabled"] = scoring != "freight"
        return cls.model_validate(data)

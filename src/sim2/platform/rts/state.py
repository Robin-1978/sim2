"""Persisted objects and the shared player/Agent command contract."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from ...world.rts.fair import Fair
from ...world.rts.industry import Charter
from ...world.rts.scenario import Resource, Scenario, UnitKind


CARGO_KINDS = frozenset({"worker", "wagon"})
UNIT_ACTIONS = {
    "move", "guard", "retreat", "escort", "detach", "collect", "train", "load", "unload",
    "transfer", "haul", "claim", "dispatch", "build", "survey", "depot", "cancel", "reroute",
    "hold", "resume", "inspect", "maintain", "camp_order",
}
ROUTABLE_JOBS = frozenset({"move", "delivery", "haul", "reship", "retreat", "guard"})
MAX_PERMIT_FEE = 4


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Leg(Record):
    edge: str
    origin: str
    destination: str
    entered: int
    arrives: int
    permit: str = ""
    group: str = ""
    blocked_since: int | None = None
    shared_with: list[str] = Field(default_factory=list)
    shared_from: dict[str, int] = Field(default_factory=dict)


class Job(Record):
    kind: str
    started: int
    finish: int | None = None
    target: str = ""
    route: list[str] = Field(default_factory=list)
    route_locked: bool = False
    details: dict[str, Any] = Field(default_factory=dict)
    reservation: dict[Resource, int] = Field(default_factory=dict)
    reservation_node: str = ""
    command_id: str = ""


class Squad(Record):
    id: str
    faction: str
    kind: UnitKind
    node: str
    version: int = 1
    cargo: dict[Resource, int] = Field(default_factory=dict)
    trip: list[str] = Field(default_factory=list)
    trip_start: str = ""
    trip_events: list[int] = Field(default_factory=list)
    load_events: list[int] = Field(default_factory=list)
    leg: Leg | None = None
    job: Job | None = None
    replacement: Command | None = None
    stance: Literal["idle", "guard", "retreat"] = "idle"
    escort: str = ""
    next_ration: int | None = None
    hungry: bool = False
    order_id: str = ""
    queued_edge: str = ""
    queued_since: int = 0
    blocked_since: int = 0
    blocked_reason: str = ""
    blocked_edge: str = ""
    held_since: int | None = None
    work_memory: dict[str, int] = Field(default_factory=dict)
    dispatch: dict[str, Any] = Field(default_factory=dict)

    @property
    def hold_action(self) -> str:
        if self.kind != "wagon":
            return ""
        if self.held_since is not None or self.replacement and self.replacement.action == "hold":
            return "resume"
        if self.dispatch or self.job and self.job.kind in {"delivery", "reship", "haul", "move"}:
            return "hold"
        return ""


class Site(Record):
    controller: str = ""
    mode: Literal["open", "restricted", "closed"] = "open"
    contested: bool = False
    secure_side: str = ""
    secure_since: int = 0
    advantage_side: str = ""
    advantage_since: int = 0
    vacant_since: int | None = None
    timber: int = 0


class Control(Record):
    kind: Literal["rules", "player", "agent"] = "rules"
    epoch: int = 1
    order_cooldown: int = 0


class MaterialLot(Record):
    number: PositiveInt
    amount: PositiveInt
    receipts: tuple[int, ...] = ()


class MaterialState(Record):
    serial: int = 0
    accounts: dict[str, dict[Resource, list[MaterialLot]]] = Field(default_factory=dict)


class OperatingRoute(Record):
    edges: list[str]
    open_since: int | None = None


class Order(Record):
    id: str
    season: int
    issued: int
    food: int
    reward: int
    state: Literal["open", "claimed", "delivered", "expired", "cancelled"] = "open"
    faction: str = ""
    unit: str = ""
    deadline: int | None = None
    delivered: int | None = None
    receipt: int = 0
    manifest: int = 0
    route: list[str] = Field(default_factory=list)
    operating_routes: list[OperatingRoute] = Field(default_factory=list)
    closed_at: int | None = None
    open_since: int | None = None
    exclusive_for: str = ""
    exclusive_until: int = 0


class Permit(Record):
    id: str
    version: int = 1
    seller: str
    buyer: str
    edge: str
    node: str
    state: Literal["offered", "active", "expired", "breached", "withdrawn"] = "offered"
    proposed_by: str
    until: int
    starts: int = 0
    duration: int
    units: list[str] = Field(default_factory=list)
    direction_from: str = ""
    delivery_order: str = ""
    fee: int
    deposit: int
    paid: bool = False
    fee_locked: int = 0
    deposit_locked: int = 0


class Exchange(Record):
    id: str
    node: str
    proposer: str
    partner: str
    give: dict[Resource, int]
    take: dict[Resource, int]
    expires: int
    project: str = ""
    version: int = 1
    state: Literal["offered", "locked", "settled", "cancelled", "expired"] = "offered"
    finish: int | None = None
    receipt: int = 0


class Assurance(Record):
    id: str
    season: int
    kind: Literal["gate", "trial"]
    sponsor: str
    carrier: str
    order: str
    unit: str
    edge: str
    node: str
    project: str = ""
    deadline: int
    version: int = 1
    state: Literal["offered", "active", "fulfilled", "breached", "refunded", "withdrawn", "declined"] = "offered"
    signed: int | None = None
    settled: int | None = None
    entry: int = 0
    receipt: int = 0
    reason: str = ""


class Project(Record):
    id: str
    state: Literal["candidate", "issue", "approved", "building", "open", "adopted"]
    surveyed: bool = False
    investment: dict[str, int] = Field(default_factory=dict)
    evidence: list[int] = Field(default_factory=list)
    progress: int = 0
    work_factions: list[str] = Field(default_factory=list)
    built_at: int | None = None
    adopted_receipt: int = 0
    issue_receipt: int = 0
    built_receipt: int = 0


class Event(Record):
    id: int
    second: int
    kind: str
    data: dict[str, Any]
    audience: tuple[str, ...] = ()
    season: int = 1


class Command(Record):
    command_id: str = Field(min_length=1, max_length=128)
    action: str = Field(min_length=1, max_length=48, pattern=r"^[a-z][a-z0-9_]*$")
    controller_epoch: int = Field(ge=1, strict=True)
    object_id: str = ""
    if_version: int | None = Field(default=None, ge=1, strict=True)
    replaces: str = ""
    parameters: dict[str, Any] = Field(default_factory=dict)


class Pending(Record):
    faction: str
    source: Literal["player", "rules", "agent", "rules_fallback"]
    command: Command


class Receipt(Record):
    command_id: str
    status: Literal["queued", "accepted", "rejected"]
    second: int
    reason: str = ""
    object_id: str = ""
    evidence: int = 0


class FairJob(Record):
    bid: str
    due: int
    receipt: int = 0


class FairBook(Record):
    faction: str
    started: int
    schedule: Fair
    arrivals: dict[str, int] = Field(default_factory=dict)
    purse: dict[str, int] = Field(default_factory=dict)
    jobs: dict[str, FairJob] = Field(default_factory=dict)
    closed: int = 0

    @property
    def closes_at(self) -> int:
        return self.started + max(lot.at + lot.window for lot in self.schedule.lots)

    def index(self, key: str) -> int | None:
        for index in range(len(self.schedule.lots)):
            if key == f"lot-{index + 1}":
                return index
        return None


class Workshop(Record):
    charter: str
    opens: int
    version: int = 1
    built: int = 0
    enabled: bool = True
    batch: int = 0
    finish: int = 0
    product: int = 0
    uses: int = 0

    @property
    def idle(self) -> bool:
        return bool(self.built and not self.finish and not self.product and not self.enabled)


class Match(Record):
    charters: dict[str, Charter] = Field(default_factory=dict)
    workshops: dict[str, Workshop] = Field(default_factory=dict)
    industry_uses: dict[str, int] = Field(default_factory=dict)
    fair: FairBook | None = None
    second: int = 0
    season: int = 1
    began: int = 0
    revision: int = 0
    paused: bool = True
    intermission: bool = False
    squads: dict[str, Squad]
    sites: dict[str, Site]
    control: dict[str, Control]
    stocks: dict[str, dict[str, dict[Resource, int]]]
    materials: MaterialState | None = None
    projects: dict[str, Project]
    outposts: dict[str, str] = Field(default_factory=dict)
    blocked_edges: set[str] = Field(default_factory=set)
    permits: dict[str, Permit] = Field(default_factory=dict)
    assurances: dict[str, Assurance] = Field(default_factory=dict)
    exchanges: dict[str, Exchange] = Field(default_factory=dict)
    exchange_number: int = 0
    orders: dict[str, Order] = Field(default_factory=dict)
    pending: list[Pending] = Field(default_factory=list)
    receipts: dict[str, Receipt] = Field(default_factory=dict)
    requests: dict[str, str] = Field(default_factory=dict)
    books: list[dict[str, Any]] = Field(default_factory=list)
    notes: dict[str, dict[str, Any]] = Field(default_factory=dict)
    rules_protocol: int = 1
    review_evidence: dict[str, list[int]] = Field(default_factory=dict)
    review_attempts: dict[str, int] = Field(default_factory=dict)
    review_deferred: dict[str, int] = Field(default_factory=dict)
    story_cursor: int = 0
    sightings: dict[str, dict[str, dict[str, Any]]] = Field(default_factory=dict)
    events: list[Event] = Field(default_factory=list)
    order_number: int = 0
    permit_number: int = 0
    team_numbers: dict[str, int] = Field(default_factory=dict)
    open_market_invite: bool = False
    diversion: dict[str, Any] = Field(default_factory=dict)
    valley: dict[str, Any] = Field(default_factory=dict)
    market_reserve: int = 0
    town_reserve: int = 0
    unmet_food: int = 0
    started: bool = False
    growth_mode: Literal["rules", "agent"] = "rules"
    growth_samples: dict[str, list[int]] = Field(default_factory=dict)
    plans: dict[str, dict[str, Any]] = Field(default_factory=dict)


def initial_match(scenario: Scenario) -> Match:
    squads: dict[str, Squad] = {}
    stock: dict[str, dict[str, dict[Resource, int]]] = {node: {} for node in scenario.nodes}
    market = scenario.market
    stock[market.node][market.owner] = {"grain": market.initial_food, "wood": 0}
    for id_, faction in scenario.factions.items():
        for node, goods in faction.stock.items():
            stock[node][id_] = dict(goods)
        for kind in ("worker", "guard", "wagon"):
            unit = Squad(id=f"{id_}:{kind}:1", faction=id_, kind=kind, node=faction.home, trip_start=faction.home)
            if kind == "wagon" and faction.loaded_grain:
                unit.cargo["grain"] = faction.loaded_grain
            squads[unit.id] = unit
    return Match(
        rules_protocol=3 if scenario.valley else 2, squads=squads,
        sites={key: Site(timber=spec.timber) for key, spec in scenario.nodes.items()},
        control={key: Control() for key in scenario.factions},
        stocks=stock,
        projects={key: Project(id=key, state="approved" if spec.initially_approved else "candidate")
                  for key, spec in scenario.projects.items()},
        sightings={key: {} for key in scenario.factions},
        market_reserve=market.reward_wood,
    )


class RuleError(ValueError):
    """A command's requested effects cannot be authorized in the current world."""


def require(condition: object, reason: str) -> None:
    if not condition:
        raise RuleError(reason)

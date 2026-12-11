"""Road admission, grouped traversal, path estimates and passage receipts."""

from __future__ import annotations

import heapq
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .state import Leg, Permit, Squad, require

if TYPE_CHECKING:
    from .engine import Game


@dataclass(frozen=True)
class Access:
    allowed: bool
    reason: str = ""
    permit: str = ""


@dataclass(frozen=True)
class Route:
    edges: list[str]
    arrival: int
    wait: int


class Navigation:
    def __init__(self, game: Game):
        self.game = game
        self.adjacent: dict[str, list[str]] = {node: [] for node in game.scenario.nodes}
        for edge, spec in sorted(game.scenario.edges.items()):
            for node in spec.ends:
                self.adjacent[node].append(edge)

    def duration(self, edge: str, at: int | None = None, visible_units: set[str] | None = None) -> int:
        seconds = self.game.scenario.edges[edge].seconds
        if self.game.scenario.valley:
            seconds += self.game.works.delay(edge, at, visible_units)
        return seconds

    def physical(self, edge: str, *, at: int | None = None, survey: bool = False) -> bool:
        game = self.game
        spec = game.scenario.edges[edge]
        if edge in game.state.blocked_edges:
            return False
        if not spec.project:
            return True
        project = game.state.projects[spec.project]
        if project.state in {"open", "adopted"}:
            return True
        if survey and spec.work_trail and project.state in {"approved", "building"}:
            return True
        if at is not None and project.state == "building":
            job = next((u.job for u in game.state.squads.values()
                        if u.job and u.job.kind == "build" and u.job.details["project"] == spec.project), None)
            return bool(job and job.finish is not None and job.finish <= at
                        and not game.state.sites[game.scenario.projects[spec.project].site].contested)
        return False

    def access(
        self, unit: Squad, edge: str, origin: str, at: int,
        *, estimate: bool = False, survey: bool = False, assumed_permit: Permit | None = None,
        with_escort: bool = False,
    ) -> Access:
        game = self.game
        spec = game.scenario.edges[edge]
        if not self.physical(edge, at=at if estimate else None, survey=survey):
            return Access(False, "road_unbuilt_or_blocked")
        if spec.boarding and spec.boarding.next_entry(at) != at:
            return Access(False, "boarding_closed")
        if spec.wagon_escort and unit.kind != "wagon":
            return Access(False, "convoy_only")
        if spec.wagon_escort and not (estimate and with_escort) and not any(
                member.escort == unit.id and member.node == unit.node for member in game.state.squads.values()):
            return Access(False, "wagon_needs_escort")
        if not spec.gate:
            return Access(True)
        site = game.state.sites[spec.gate]
        if site.contested:
            return Access(False, "gate_contested")
        if not site.controller or site.vacant_since is not None or site.controller == unit.faction:
            return Access(True)
        if game.state.assurances and game.assurances.passage(unit, edge, origin, at):
            return Access(True)
        contracts = game.state.permits.values()
        if estimate and assumed_permit is not None:
            contracts = (*contracts, assumed_permit)
        for permit in sorted(contracts, key=lambda record: (record.starts, record.id)):
            if (permit.state == "active" and permit.seller == site.controller
                    and permit.buyer == unit.faction and permit.edge == edge
                    and permit.starts <= at < permit.starts + permit.duration
                    and (not permit.units or unit.id in permit.units)
                    and (not permit.direction_from or permit.direction_from == origin)):
                return Access(True, permit=permit.id)
        return Access(site.mode == "open", "" if site.mode == "open" else "permit_required")

    def shared(self, edge: str) -> bool:
        spec = self.game.scenario.edges[edge]
        return spec.shared and (
            not spec.widen or self.game.state.projects[spec.widen].state not in {"open", "adopted"}
        )

    def lane(self, edge: str, origin: str) -> tuple[str, str]:
        return edge, "" if self.shared(edge) else origin

    def lane_time(self, unit: Squad, edge: str, origin: str, at: int,
                  visible_units: set[str] | None = None) -> int:
        game = self.game
        lane = self.lane(edge, origin)
        queued = 0
        available = game.state.second
        priority = ((unit.queued_since, game.priority(unit.faction), unit.id) if unit.queued_edge == edge
                    and origin == unit.node else (at, game.priority(unit.faction), unit.id))
        for other in game.state.squads.values():
            if visible_units is not None and other.id not in visible_units:
                continue
            leg = other.leg
            if leg and self.lane(leg.edge, leg.origin) == lane:
                available = max(available, leg.arrives)
            elif other.id != unit.id and other.queued_edge == edge and self.lane(edge, other.node) == lane:
                if ((other.queued_since, game.priority(other.faction), other.id) < priority
                        and self.access(other, edge, other.node, game.state.second,
                                        survey=self.surveying(other)).allowed):
                    queued += 1
        boarding = game.scenario.edges[edge].boarding
        for _ in range(queued):
            if boarding:
                available = boarding.next_entry(available)
            available += self.duration(edge, available, visible_units)
        return max(at, available)

    def planned_entry(self, unit: Squad, edge: str, origin: str, at: int, survey: bool,
                      assumed_permit: Permit | None = None, *, with_escort: bool = False) -> int | None:
        game = self.game
        if self.access(unit, edge, origin, at, estimate=True, survey=survey, assumed_permit=assumed_permit,
                       with_escort=with_escort).allowed:
            return at
        spec = game.scenario.edges[edge]
        openings = {permit.starts for permit in game.state.permits.values()
                    if permit.edge == edge and permit.buyer == unit.faction and permit.state == "active"}
        if assumed_permit and assumed_permit.edge == edge and assumed_permit.buyer == unit.faction:
            openings.add(assumed_permit.starts)
        if spec.project and game.state.projects[spec.project].state == "building":
            openings.update(u.job.finish for u in game.state.squads.values() if u.job and u.job.kind == "build"
                            and u.job.details["project"] == spec.project and u.job.finish is not None)
        if spec.boarding:
            openings = {spec.boarding.next_entry(candidate) for candidate in {at, *openings} if candidate >= at}
        for start in sorted(when for when in openings if when > at):
            if self.access(unit, edge, origin, start, estimate=True, survey=survey, assumed_permit=assumed_permit,
                           with_escort=with_escort).allowed:
                return start
        return None

    @staticmethod
    def surveying(unit: Squad) -> bool:
        return bool(unit.job and unit.job.kind == "survey")

    def route(
        self, unit: Squad, destination: str, *, origin: str | None = None,
        start: int | None = None, strict: bool = True, explicit: list[str] | None = None,
        survey: bool = False, queue: bool = True, visible_units: set[str] | None = None,
        entrance: str = "", departure: str = "", assumed_permit: Permit | None = None, after_repair: str = "",
        with_escort: bool = False,
    ) -> Route | None:
        game = self.game
        if origin is None:
            if strict and unit.leg and unit.leg.blocked_since is not None:
                return None
            origin = unit.leg.destination if unit.leg else unit.node
        if start is None:
            start = unit.leg.arrives if unit.leg else game.state.second
        if origin == destination and not explicit and not entrance and not departure:
            return Route([], start, 0)

        def traverse(node: str, edge: str, time: int) -> tuple[int, int] | None:
            spec = game.scenario.edges.get(edge)
            if not spec or node not in spec.ends:
                return None
            ready = time
            if after_repair and edge == after_repair:
                facility = game.works.state["facilities"].get(edge) if game.scenario.valley else None
                eta = game.works.repair_eta(facility, visible_units) if facility else None
                if eta is None:
                    return None
                ready = max(ready, eta)
            enter = self.lane_time(unit, edge, node, ready, visible_units) if queue else ready
            if strict:
                enter = self.planned_entry(unit, edge, node, enter, survey, assumed_permit, with_escort=with_escort)
                if enter is None:
                    return None
            return enter + self.duration(edge, enter, visible_units), enter - time

        if explicit is not None:
            edges = explicit
            node, time, wait = origin, start, 0
            for edge in edges:
                result = traverse(node, edge, time)
                if result is None:
                    return None
                time, added_wait = result
                wait += added_wait
                node = game.scenario.edges[edge].other(node)
            return Route(edges, time, wait) if node == destination else None

        heap: list[tuple[int, tuple[str, ...], str, int]] = [(start, (), origin, 0)]
        visited: set[str] = set()
        while heap:
            time, path, node, wait = heapq.heappop(heap)
            if node in visited:
                continue
            if node == destination:
                return Route(list(path), time, wait)
            visited.add(node)
            for edge in self.adjacent[node]:
                next_node = game.scenario.edges[edge].other(node)
                if departure and not path and edge != departure:
                    continue
                if next_node in visited or entrance and next_node == destination and edge != entrance:
                    continue
                result = traverse(node, edge, time)
                if result is not None:
                    arrival, added_wait = result
                    heapq.heappush(heap, (arrival, path + (edge,), next_node, wait + added_wait))
        return None

    def refuge_route(self, unit: Squad, *, require_stock: bool = False,
                     visible_units: set[str] | None = None) -> tuple[str, Route | None]:
        game = self.game
        home = game.scenario.factions[unit.faction].home
        places = [home] if not require_stock or game.economy.stock(unit.faction, home, "grain") else []
        places.extend(node for node, owner in game.state.outposts.items()
                      if owner == unit.faction and game.economy.can_stock(unit.faction, node)
                      and game.economy.stock(unit.faction, node, "grain") > 0)
        choices = [(node, route) for node in places if not game.state.sites[node].contested
                   and (route := self.route(unit, node, visible_units=visible_units)) is not None]
        return min(choices, key=lambda choice: (choice[1].arrival, choice[0])) if choices else ("", None)

    def closest_refuge(self, unit: Squad) -> str:
        return self.refuge_route(unit)[0]

    def set_obstruction(self, edge: str, blocked: bool) -> int:
        """Change an edge at a committed world second and settle affected travel."""
        game = self.game
        spec = game.scenario.edges.get(edge)
        require(spec is not None, "unknown_edge")
        require(type(blocked) is bool, "invalid_road_condition")
        present = game.state.blocked_edges
        if blocked == (edge in present):
            return 0
        require(not game.state.intermission, "season_finished")
        if blocked:
            present.add(edge)
        else:
            present.remove(edge)
        game.state.revision += 1
        game.visibility_invalidate()
        receipt = game.emit("road.obstructed" if blocked else "road.reopened", {
            "edge": edge, "node": spec.gate or spec.ends[0], "ends": list(spec.ends),
        })
        for unit in sorted(game.state.squads.values(), key=lambda record: record.id):
            if unit.leg and unit.leg.edge == edge:
                self._change_travel(unit, blocked, receipt)
            elif blocked and unit.queued_edge == edge:
                self._wait(unit, edge, "road_unbuilt_or_blocked")
        game.market.track_routes()
        return receipt

    def _change_travel(self, unit: Squad, blocked: bool, cause: int = 0) -> None:
        game = self.game
        leg = unit.leg
        assert leg is not None
        now = game.state.second
        marks = {"unit": unit.id, "edge": leg.edge, "node": leg.origin, "order": unit.order_id}
        if cause:
            marks["cause"] = cause
        if blocked and leg.blocked_since is None:
            leg.blocked_since = now
            unit.version += 1
            game.emit("road.travel_suspended", {**marks, "remaining": leg.arrives - now}, unit.faction)
        elif not blocked and leg.blocked_since is not None:
            duration = now - leg.blocked_since
            leg.arrives += duration
            leg.blocked_since = None
            unit.version += 1
            game.emit("road.travel_resumed", {**marks, "wait": duration, "arrives": leg.arrives}, unit.faction)

    def progress(self) -> None:
        game = self.game
        now = game.state.second
        for unit in sorted(game.state.squads.values(), key=lambda record: record.id):
            leg = unit.leg
            if leg is None:
                continue
            if leg.edge in game.state.blocked_edges:
                if leg.blocked_since is None:
                    self._change_travel(unit, True)
                continue
            if leg.blocked_since is not None:
                self._change_travel(unit, False)
            if now < leg.arrives:
                continue
            unit.node = leg.destination
            unit.leg = None
            unit.version += 1
            game.visibility_invalidate()
            receipt = game.emit("road.passed", {
                "unit": unit.id, "faction": unit.faction, "edge": leg.edge, "from": leg.origin,
                "to": leg.destination, "entered": leg.entered, "order": unit.order_id,
                "permit": leg.permit, "crossing_with": leg.shared_with, "crossing_from": leg.shared_from,
                **(game.works.passed(unit) if game.scenario.valley else {}),
            }, unit.faction)
            unit.trip.append(leg.edge)
            unit.trip_events.append(receipt)
            game.materials.traveled(unit.id, receipt)
            if unit.job and unit.job.route and unit.job.route[0] == leg.edge:
                unit.job.route.pop(0)
            if unit.kind == "guard" and unit.node == game.scenario.factions[unit.faction].home:
                unit.next_ration = None
                unit.hungry = False
            if leg.permit and unit.id == leg.group:
                game.territory.record_passage(leg.permit, receipt, unit)

    def _clear_wait(self, unit: Squad) -> None:
        unit.queued_edge = ""
        unit.queued_since = 0
        unit.blocked_edge = ""
        unit.blocked_reason = ""
        unit.blocked_since = 0

    def _wait(self, unit: Squad, edge: str, reason: str, *, private_event: str = "") -> None:
        game = self.game
        if unit.blocked_reason != reason or unit.blocked_edge != edge:
            unit.blocked_reason = reason
            unit.blocked_edge = edge
            unit.blocked_since = game.state.second
            unit.version += 1
            audience = (unit.faction,) if private_event else game.observers_at(unit.node, unit.faction)
            game.emit(private_event or "road.waiting", {
                "unit": unit.id, "edge": edge, "node": unit.node, "order": unit.order_id,
                "reason": reason, "faction": unit.faction,
            }, *audience)
        if reason != "busy":
            unit.queued_edge = ""
            unit.queued_since = 0

    def launch(self) -> None:
        game = self.game
        now = game.state.second
        candidates: list[tuple[int, int, str, str, str]] = []
        for unit in game.state.squads.values():
            job = unit.job
            if unit.leg or unit.escort or unit.held_since is not None or job is None or job.finish is not None:
                continue
            if not (destination := game.economy.destination(unit)) or destination == unit.node:
                if unit.blocked_edge:
                    self._clear_wait(unit)
                continue
            survey = self.surveying(unit)
            selected = job.route if job.route_locked else None
            route = self.route(unit, destination, explicit=selected, survey=survey)
            if route is None:
                route = self.route(unit, destination, explicit=selected, survey=survey, strict=False, queue=False)
            if route is None or not route.edges:
                self._wait(unit, "", "no_route")
                continue
            edge = route.edges[0]
            permission = self.access(unit, edge, unit.node, now, survey=survey)
            if not permission.allowed:
                self._wait(unit, edge, permission.reason)
                continue
            if job.kind in {"delivery", "reship"} and permission.permit:
                contract = game.state.permits[permission.permit]
                maximum = job.details.get("max_fee")
                if (not contract.paid and maximum is not None
                        and job.details.get("fees_paid", 0) + contract.fee > maximum):
                    self._wait(unit, edge, "permit_budget")
                    continue
            if edge != unit.queued_edge:
                unit.queued_edge = edge
                unit.queued_since = now
            candidates.append((unit.queued_since, game.priority(unit.faction), unit.id, edge, permission.permit))

        occupied = {self.lane(u.leg.edge, u.leg.origin) for u in game.state.squads.values() if u.leg}
        for _, _, unit_id, edge, permit in sorted(candidates):
            unit = game.state.squads[unit_id]
            lane = self.lane(edge, unit.node)
            if lane in occupied:
                self._wait(unit, edge, "busy")
                continue
            occupied.add(lane)
            spec = game.scenario.edges[edge]
            origin = unit.node
            escorts = [u for u in game.state.squads.values() if u.escort == unit.id and u.node == origin]
            opposite = [
                other for other in game.state.squads.values()
                if other.leg and other.leg.edge == edge and other.leg.destination == origin
                and other.id == other.leg.group and other.kind == "wagon" and unit.kind == "wagon"
            ]
            arrives = now + self.duration(edge)
            for member in [unit, *escorts]:
                if origin == game.scenario.factions[member.faction].home:
                    member.trip = []
                    member.trip_events = []
                    member.trip_start = origin
                    if member.kind == "guard":
                        game.economy.supply_for_departure(member)
                self._clear_wait(member)
                member.leg = Leg(edge=edge, origin=origin, destination=spec.other(origin),
                                 entered=now, arrives=arrives, permit=permit, group=unit.id)
                if game.scenario.valley:
                    game.works.entered(member, edge)
                member.version += 1
            for other in opposite:
                other.leg.shared_with.append(unit.id)
                unit.leg.shared_with.append(other.id)
                other.leg.shared_from[unit.id] = now
                unit.leg.shared_from[other.id] = now
            game.visibility_invalidate()
            receipt = game.emit("road.entered", {
                "unit": unit.id, "faction": unit.faction, "group": [u.id for u in escorts],
                "edge": edge, "from": origin, "to": spec.other(origin), "arrives": arrives,
                "permit": permit, "order": unit.order_id,
            }, *game.observers_at(origin, unit.faction))
            if game.state.assurances:
                game.assurances.entered(unit, edge, origin, receipt)

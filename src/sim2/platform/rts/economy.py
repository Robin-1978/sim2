"""Physical stocks, work shifts, loading and ordinary unit task execution."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ...world.rts.scenario import Resource, UnitKind
from .state import Job, MaterialLot, RuleError, Squad, require

if TYPE_CHECKING:
    from .engine import Game


TRAVEL_JOBS = {"move", "guard", "retreat"}
RATION_WARNING_SECONDS = 120


class Economy:
    def __init__(self, game: Game):
        self.game = game

    def stock(self, faction: str, node: str, resource: Resource) -> int:
        return self.game.state.stocks[node].get(faction, {}).get(resource, 0)

    def adjust(self, faction: str, node: str, resource: Resource, delta: int, *,
               pieces: list[MaterialLot] | None = None, receipt: int = 0) -> list[MaterialLot]:
        stock = self.game.state.stocks[node].setdefault(faction, {})
        quantity = stock.get(resource, 0) + delta
        if quantity < 0:
            raise RuntimeError(f"Negative balance for {faction} {node} {resource}")
        lots = self.game.materials
        account = ("stock", node, faction)
        removed = lots.take(account, resource, -delta) if delta < 0 else []
        if delta > 0:
            lots.add(account, resource, delta, pieces=pieces, receipt=receipt)
        stock[resource] = quantity
        return removed

    def can_stock(self, faction: str, node: str) -> bool:
        game = self.game
        if node == game.scenario.factions[faction].home:
            return True
        if not game.scenario.nodes[node].ledger:
            return False
        site = game.state.sites[node]
        if site.contested:
            return False
        owner = game.state.outposts.get(node)
        return owner != faction or site.controller == faction and site.vacant_since is None

    def storage_room(self, faction: str, node: str) -> int | None:
        game = self.game
        if game.state.outposts.get(node) != faction:
            return None
        used = sum(game.state.stocks[node].get(faction, {}).values())
        used += sum(sum(u.job.reservation.values()) for u in game.state.squads.values()
                    if u.faction == faction and u.job and u.job.reservation_node == node)
        used += game.exchanges.reserved(faction, node)
        used += sum(1 for a in game.state.assurances.values() if a.state == "active"
                    and a.node == node and faction in {a.sponsor, a.carrier})
        used += sum(permit.fee_locked if permit.buyer == faction else permit.deposit_locked
                    for permit in game.state.permits.values() if permit.node == node
                    and faction in {permit.seller, permit.buyer})
        return max(0, game.scenario.depot_capacity - used)

    def reserve(self, unit: Squad, job: Job, amounts: dict[Resource, int], *, node: str = "") -> None:
        node = node or unit.node
        require(self.can_stock(unit.faction, node), "stock_unavailable")
        require(all(self.stock(unit.faction, node, key) >= amount for key, amount in amounts.items()),
                "insufficient_stock")
        for key, amount in amounts.items():
            pieces = self.adjust(unit.faction, node, key, -amount)
            self.game.materials.add(("reservation", unit.id), key, amount, pieces=pieces)
        job.reservation = dict(amounts)
        job.reservation_node = node

    def release(self, unit: Squad, job: Job) -> None:
        for key, amount in job.reservation.items():
            pieces = self.game.materials.take(("reservation", unit.id), key, amount)
            self.adjust(unit.faction, job.reservation_node, key, amount, pieces=pieces)
        job.reservation.clear()

    def consume_reservation(self, unit: Squad, job: Job) -> list[MaterialLot]:
        pieces = []
        for key, amount in job.reservation.items():
            pieces.extend(self.game.materials.take(("reservation", unit.id), key, amount))
        job.reservation.clear()
        return pieces

    def load_reserved(self, unit: Squad, job: Job, receipt: int) -> None:
        for resource, amount in job.reservation.items():
            pieces = self.game.materials.take(("reservation", unit.id), resource, amount)
            self.cargo(unit, resource, amount, pieces=pieces, receipt=receipt)
        job.reservation.clear()

    def cargo_room(self, unit: Squad, resource: Resource) -> int:
        if unit.kind == "guard" and resource != "grain":
            return 0
        if any(key != resource and amount > 0 for key, amount in unit.cargo.items()):
            return 0
        return self.game.scenario.units[unit.kind].capacity - sum(unit.cargo.values())

    def cargo(self, unit: Squad, resource: Resource, delta: int, *,
              pieces: list[MaterialLot] | None = None, receipt: int = 0) -> list[MaterialLot]:
        amount = unit.cargo.get(resource, 0) + delta
        if amount < 0:
            raise RuntimeError(f"Negative cargo for {unit.id} {resource}")
        lots = self.game.materials
        account = ("cargo", unit.id)
        removed = lots.take(account, resource, -delta) if delta < 0 else []
        if delta > 0:
            lots.add(account, resource, delta, pieces=pieces, receipt=receipt)
        if amount:
            unit.cargo[resource] = amount
        else:
            unit.cargo.pop(resource, None)
        return removed

    def supply_for_departure(self, unit: Squad) -> None:
        game = self.game
        load = min(self.cargo_room(unit, "grain"), self.stock(unit.faction, unit.node, "grain"))
        if load:
            pieces = self.adjust(unit.faction, unit.node, "grain", -load)
            receipt = game.emit("guard.supplied", {"unit": unit.id, "node": unit.node, "grain": load}, unit.faction)
            self.cargo(unit, "grain", load, pieces=pieces, receipt=receipt)
        unit.next_ration = game.state.second + game.scenario.ration_seconds

    def local_rations(self, unit: Squad) -> int:
        if (unit.leg is not None or self.game.state.outposts.get(unit.node) != unit.faction
                or not self.can_stock(unit.faction, unit.node)):
            return 0
        return self.stock(unit.faction, unit.node, "grain")

    def settle_rations(self) -> None:
        game = self.game
        now = game.state.second
        for unit in game.state.squads.values():
            if unit.kind != "guard" or unit.next_ration is None:
                continue
            local = self.local_rations(unit)
            if not unit.hungry and unit.next_ration > now:
                if unit.next_ration - now == RATION_WARNING_SECONDS and not unit.cargo.get("grain") and not local:
                    game.emit("guard.low_supply", {"unit": unit.id, "node": unit.node,
                                                   "due": unit.next_ration}, unit.faction)
                continue
            if not unit.cargo.get("grain") and not local:
                if not unit.hungry:
                    unit.hungry = True
                    unit.version += 1
                    game.emit("guard.hungry", {"unit": unit.id, "node": unit.node}, unit.faction)
                continue
            if unit.cargo.get("grain"):
                pieces = self.cargo(unit, "grain", -1)
                source = "cargo"
            else:
                pieces = self.adjust(unit.faction, unit.node, "grain", -1)
                source = "outpost"
            due = unit.next_ration
            unit.next_ration = now + game.scenario.ration_seconds
            unit.hungry = False
            unit.version += 1
            details = {"unit": unit.id, "node": unit.node, "source": source, "grain": -1}
            if game.scenario.valley:
                details.update(due=due, supply_arrivals=game.works.supply_arrivals(unit, pieces, source))
            receipt = game.emit("guard.ration", details, unit.faction)
            if game.scenario.valley and unit.node != game.scenario.factions[unit.faction].home and not unit.leg:
                game.works.terminal("meal", f"{unit.id}:{due}", unit.faction, pieces, receipt)

    def clear_job(self, unit: Squad, *, abandon: bool = False) -> None:
        game = self.game
        job = unit.job
        if job:
            if job.kind == "collect" and job.finish is not None:
                key = self._work_key(job)
                if abandon:
                    unit.work_memory.pop(key, None)
                    if job.details["forest"]:
                        game.state.sites[job.target].timber += game.scenario.forest_wood_yield
                else:
                    unit.work_memory[key] = max(1, job.finish - game.state.second)
            if job.kind == "build":
                game.projects.stop(unit, job)
            self.release(unit, job)
        game.navigation._clear_wait(unit)
        unit.job = None
        unit.stance = "idle"

    def destination(self, unit: Squad) -> str:
        job = unit.job
        if job is None:
            return ""
        if job.kind == "train" and job.details.get("rally"):
            return self.game.scenario.factions[unit.faction].home
        if job.kind == "haul":
            if job.details["phase"] == "pickup":
                return str(job.details["source"])
            if job.details["phase"] == "return":
                return str(job.details["return_node"])
        return job.target if job.kind not in {"load", "unload", "transfer"} else ""

    def install(self, unit: Squad, kind: str, command_id: str, *, target: str = "",
                route: list[str] | None = None, **details: object) -> Job:
        job = Job(kind=kind, started=self.game.state.second, target=target, command_id=command_id,
                  route=route or [], route_locked=route is not None, details=details)
        unit.job = job
        unit.stance = "retreat" if kind == "retreat" else "idle"
        return job

    def _work_key(self, job: Job) -> str:
        return f"{job.target}:{job.details['resource']}"

    def begin_collect(self, unit: Squad, job: Job) -> None:
        game = self.game
        key = self._work_key(job)
        limit = job.details["until_stock"]
        if key not in unit.work_memory and limit and self.stock(unit.faction, unit.node, job.details["resource"]) >= limit:
            self.finish(unit)
            return
        if key not in unit.work_memory and job.details["forest"]:
            site = game.state.sites[unit.node]
            if site.timber < game.scenario.forest_wood_yield:
                self.fail(unit, "forest_depleted")
                return
            site.timber -= game.scenario.forest_wood_yield
        seconds = unit.work_memory.pop(key, game.scenario.production_time(job.details["resource"]))
        job.finish = game.state.second + seconds

    def begin_local_transfer(self, unit: Squad, job: Job) -> None:
        game = self.game
        resource, amount = job.details["resource"], job.details["amount"]
        require(self.can_stock(unit.faction, unit.node) or job.kind == "transfer", "stock_unavailable")
        if job.kind == "load":
            require(self.cargo_room(unit, resource) >= amount, "cargo_capacity")
            self.reserve(unit, job, {resource: amount})
        else:
            require(unit.cargo.get(resource, 0) >= amount, "insufficient_cargo")
            if job.kind == "transfer":
                other = game.state.squads.get(job.target)
                require(other and other.faction == unit.faction and not other.leg
                        and other.node == unit.node, "recipient_not_here")
                require(other and self.cargo_room(other, resource) >= amount, "recipient_capacity")
            else:
                room = self.storage_room(unit.faction, unit.node)
                require(room is None or room >= amount, "depot_capacity")
        job.finish = game.state.second + game.scenario.transfer_time(resource)

    def _transfer_complete(self, unit: Squad, job: Job) -> None:
        game = self.game
        resource, amount = job.details["resource"], job.details["amount"]
        if job.kind in {"transfer", "unload"} and unit.cargo.get(resource, 0) < amount:
            self.fail(unit, "insufficient_cargo")
            return
        if job.kind == "transfer":
            other = game.state.squads.get(job.target)
            if not other or other.leg or other.node != unit.node or self.cargo_room(other, resource) < amount:
                self.fail(unit, "recipient_unavailable")
                return
        elif not self.can_stock(unit.faction, unit.node):
            self.fail(unit, "stock_unavailable")
            return
        elif job.kind == "load":
            if self.cargo_room(unit, resource) < amount:
                self.fail(unit, "cargo_capacity")
                return
        else:
            room = self.storage_room(unit.faction, unit.node)
            if room is not None and room < amount:
                self.fail(unit, "depot_capacity")
                return
        receipt = game.emit("cargo." + job.kind, {"unit": unit.id, "node": unit.node,
                                                   "resource": resource, "amount": amount,
                                                   "recipient": job.target}, unit.faction)
        if job.kind == "load":
            self.load_reserved(unit, job, receipt)
            unit.load_events.append(receipt)
        else:
            pieces = self.cargo(unit, resource, -amount)
            if job.kind == "transfer":
                self.cargo(other, resource, amount, pieces=pieces, receipt=receipt)
                other.version += 1
            else:
                self.adjust(unit.faction, unit.node, resource, amount, pieces=pieces, receipt=receipt)
        self.finish(unit)

    def _haul_recipient(self, unit: Squad, job: Job) -> Squad | None:
        game = self.game
        other = game.state.squads.get(job.details.get("recipient", ""))
        if other and other.node == unit.node and not other.leg:
            room = self.cargo_room(other, job.details["resource"])
            if room >= job.details["amount"]:
                return other
        return None

    def start_training(self, unit: Squad, job: Job, kind: UnitKind) -> None:
        game = self.game
        spec = game.scenario.units[kind]
        count = sum(u.faction == unit.faction and (
            u.kind == kind or u is not unit and u.job is not None and u.job.kind == "train" and u.job.target == kind
        ) for u in game.state.squads.values())
        require(count < spec.limit, "unit_limit")
        home = game.scenario.factions[unit.faction].home
        self.reserve(unit, job, spec.cost, node=home)
        if unit.node == home:
            job.finish = game.state.second + spec.training_seconds

    def _train_complete(self, unit: Squad, job: Job) -> None:
        game = self.game
        key = f"{unit.faction}:{job.target}"
        number = game.state.team_numbers.get(key, 1) + 1
        game.state.team_numbers[key] = number
        id_ = f"{key}:{number}"
        game.state.squads[id_] = Squad(
            id=id_, faction=unit.faction, kind=job.target, node=unit.node, trip_start=unit.node,
        )
        game.visibility_invalidate()
        game.emit("unit.trained", {"unit": id_, "kind": job.target, "node": unit.node,
                                  "cost": dict(job.reservation)}, unit.faction)
        if rally := job.details.get("rally"):
            self.install(game.state.squads[id_], "guard", job.command_id, target=rally)
        self.consume_reservation(unit, job)
        self.finish(unit)

    def start_depot(self, unit: Squad, job: Job) -> None:
        game = self.game
        require(unit.faction not in game.state.outposts.values() and unit.node not in game.state.outposts,
                "depot_limit")
        site = game.state.sites[unit.node]
        require(site.controller == unit.faction and not site.contested and site.vacant_since is None,
                "requires_occupied_site")
        self.reserve(unit, job, {"wood": game.scenario.depot_cost})
        job.finish = game.state.second + game.scenario.depot_seconds

    def _depot_complete(self, unit: Squad, job: Job) -> None:
        game = self.game
        site = game.state.sites[unit.node]
        if (site.controller != unit.faction or site.vacant_since is not None
                or unit.node in game.state.outposts or unit.faction in game.state.outposts.values()):
            self.fail(unit, "depot_site_lost")
            return
        game.state.outposts[unit.node] = unit.faction
        pieces = self.consume_reservation(unit, job)
        receipt = game.emit("depot.built", {"unit": unit.id, "faction": unit.faction, "node": unit.node})
        if game.scenario.valley:
            game.works.terminal("depot", str(receipt), unit.faction, pieces, receipt)
        self.finish(unit)

    def _haul_here(self, unit: Squad, job: Job) -> None:
        phase = job.details["phase"]
        project = job.details.get("project")
        if project and phase != "return" and not self._project_needs_delivery(project):
            self._finish_haul(unit, job)
            return
        if phase == "return":
            if job.details["repeat"]:
                job.details["phase"] = "pickup"
            else:
                self.finish(unit)
            return
        resource, amount = job.details["resource"], job.details["amount"]
        if phase == "pickup":
            if not self.can_stock(unit.faction, unit.node) or self.stock(unit.faction, unit.node, resource) < amount:
                self.game.navigation._wait(unit, "", "awaiting_stock")
                return
            if self.cargo_room(unit, resource) < amount:
                self.fail(unit, "cargo_capacity")
                return
            self.reserve(unit, job, {resource: amount})
        else:
            room = self.storage_room(unit.faction, unit.node)
            recipient = job.details.get("recipient")
            if recipient and self._haul_recipient(unit, job) is None:
                self.game.navigation._wait(unit, "", "awaiting_recipient")
                return
            if not recipient and (not self.can_stock(unit.faction, unit.node)
                                  or not project and room is not None and room < amount):
                self.game.navigation._wait(unit, "", "awaiting_storage")
                return
            if unit.cargo.get(resource, 0) < amount:
                self.fail(unit, "insufficient_cargo")
                return
        job.finish = self.game.state.second + self.game.scenario.transfer_time(resource)

    def _haul_complete(self, unit: Squad, job: Job) -> None:
        resource, amount = job.details["resource"], job.details["amount"]
        project = job.details.get("project")
        if project and not self._project_needs_delivery(project):
            self.release(unit, job)
            self._finish_haul(unit, job)
            return
        if project and job.details["phase"] == "drop":
            if not self.can_stock(unit.faction, unit.node):
                job.finish = None
                self.game.navigation._wait(unit, "", "awaiting_storage")
                return
            invested = min(amount, self.game.projects.wood_needed(project))
            pieces = self.cargo(unit, "wood", -invested)
            receipt = self.game.projects.credit_investment(unit.faction, project, invested, pieces)
            self.game.emit("cargo.unload", {"unit": unit.id, "node": unit.node, "resource": "wood",
                                           "amount": invested, "project": project, "investment": receipt},
                           unit.faction)
            self._finish_haul(unit, job)
            return
        recipient = job.details.get("recipient") if job.details["phase"] == "drop" else ""
        if not recipient and not self.can_stock(unit.faction, unit.node):
            self.fail(unit, "stock_unavailable")
            return
        if job.details["phase"] == "pickup":
            receipt = self.game.emit("cargo.load", {"unit": unit.id, "node": unit.node, "resource": resource,
                                                    "amount": amount}, unit.faction)
            self.load_reserved(unit, job, receipt)
            job.details["phase"] = "drop"
            job.finish = None
            return
        if recipient:
            other = self._haul_recipient(unit, job)
            if not other:
                job.finish = None
                return
        else:
            room = self.storage_room(unit.faction, unit.node)
            if room is not None and room < amount:
                job.finish = None
                return
        pieces = self.cargo(unit, resource, -amount)
        receipt = self.game.emit("cargo.unload", {"unit": unit.id, "node": unit.node, "resource": resource,
                                                 "amount": amount, "recipient": recipient}, unit.faction)
        if recipient:
            self.cargo(other, resource, amount, pieces=pieces, receipt=receipt)
            other.version += 1
        else:
            self.adjust(unit.faction, unit.node, resource, amount, pieces=pieces, receipt=receipt)
        self._finish_haul(unit, job)

    def _project_needs_delivery(self, project: str) -> bool:
        return self.game.state.projects[project].state == "approved" and self.game.projects.wood_needed(project) > 0

    def _finish_haul(self, unit: Squad, job: Job) -> None:
        if job.details.get("build_after_funding"):
            project = job.details["project"]
            if self.game.state.projects[project].state in {"approved", "building"}:
                building = self.install(unit, "build", job.command_id, target=job.target, project=project,
                                        funded_only=True, **({"joint": True} if job.details.get("joint") else {}))
                unit.version += 1
                self.at_destination(unit, building)
                return
        if job.details["return_node"]:
            job.details["phase"] = "return"
            job.finish = None
        else:
            self.finish(unit)

    def finish(self, unit: Squad) -> None:
        job = unit.job
        unit.job = None
        unit.version += 1
        self.game.navigation._clear_wait(unit)
        if job:
            self.game.emit("job.completed", {"unit": unit.id, "kind": job.kind,
                                             "command": job.command_id, "node": unit.node}, unit.faction)

    def fail(self, unit: Squad, reason: str) -> None:
        job = unit.job
        if job:
            self.clear_job(unit)
            unit.version += 1
            self.game.emit("job.failed", {"unit": unit.id, "kind": job.kind, "node": unit.node,
                                          "reason": reason, "command": job.command_id}, unit.faction)

    def _collect_complete(self, unit: Squad, job: Job) -> None:
        game = self.game
        resource = job.details["resource"]
        if job.details["forest"]:
            quantity = game.scenario.forest_wood_yield
        elif resource == "grain":
            quantity = game.scenario.grain_yield
        else:
            quantity = game.scenario.camp_wood_yield
        receipt = game.emit("stock.produced", {"unit": unit.id, "node": unit.node, "resource": resource,
                                               "amount": quantity}, unit.faction)
        self.adjust(unit.faction, unit.node, resource, quantity, receipt=receipt)
        if game.state.valley.get("harvest_credits"):
            game.compacts.harvest(unit.faction, unit.node, resource)
        if game.state.workshops:
            game.industry.consume(unit.faction, unit.node, resource, "harvest")
        limit = job.details["until_stock"]
        if not job.details["repeat"] or limit and self.stock(unit.faction, unit.node, resource) >= limit:
            self.finish(unit)
        else:
            job.finish = None

    def advance(self) -> None:
        game = self.game
        now = game.state.second
        for unit in sorted(game.state.squads.values(), key=lambda u: u.id):
            job = unit.job
            if unit.leg or job is None or unit.replacement:
                continue
            if unit.held_since is not None and job.finish is None:
                continue
            if job.kind in {"inspect", "maintain"} and unit.node == job.target:
                game.works.advance(unit, job)
                continue
            if job.kind == "build" and game.state.projects[job.details["project"]].state in {"open", "adopted"}:
                self.finish(unit)
                continue
            if game.state.sites[unit.node].contested and job.kind in {"collect", "build", "survey", "depot"}:
                if job.finish is not None:
                    job.finish += 1
                game.navigation._wait(unit, "", "site_contested")
                continue
            if job.finish is None:
                self.at_destination(unit, job)
                continue
            if job.kind == "build":
                game.projects.progress(unit, job)
            if now < job.finish:
                continue
            if job.kind in {"load", "unload", "transfer"}:
                self._transfer_complete(unit, job)
            elif job.kind == "delivery":
                game.market.finish_phase(unit, job)
            elif job.kind == "collect":
                self._collect_complete(unit, job)
            elif job.kind == "train":
                self._train_complete(unit, job)
            elif job.kind == "depot":
                self._depot_complete(unit, job)
            elif job.kind == "haul":
                self._haul_complete(unit, job)
            elif job.kind in {"build", "survey"}:
                game.projects.completed_work(unit, job)
            elif job.kind == "reship":
                game.market.turnaround(unit, job)

    def at_destination(self, unit: Squad, job: Job) -> None:
        game = self.game
        if job.kind == "retreat" and not job.target:
            job.target = game.navigation.closest_refuge(unit)
            if not job.target:
                game.navigation._wait(unit, "", "awaiting_relief")
                return
        if unit.node != self.destination(unit):
            return
        if job.kind == "train" and job.details.get("rally"):
            job.finish = game.state.second + game.scenario.units[job.target].training_seconds
        elif job.kind in TRAVEL_JOBS:
            unit.stance = "guard" if job.kind == "guard" else "idle"
            self.finish(unit)
        elif job.kind == "collect":
            self.begin_collect(unit, job)
        elif job.kind == "delivery":
            game.market.arrive(unit, job)
        elif job.kind == "haul":
            self._haul_here(unit, job)
        elif job.kind == "reship":
            game.market.begin_turnaround(unit, job)
        elif job.kind == "survey":
            game.projects.arrive_survey(unit, job)
        elif job.kind == "build":
            try:
                game.projects.start(unit, job)
            except RuleError as error:
                game.navigation._wait(unit, "", str(error))
        elif job.kind == "depot":
            try:
                self.start_depot(unit, job)
            except RuleError as error:
                self.fail(unit, str(error))

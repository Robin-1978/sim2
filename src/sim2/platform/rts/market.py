"""Town demand, physical delivery, standing freight orders and season titles."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, NamedTuple

from ...world.rts.scenario import Resource
from . import diversion
from .freight import delivery_traces
from .materials import MARKET_REWARDS, NEXT_REWARDS
from .state import Job, OperatingRoute, Order, Permit, RuleError, Squad, require

if TYPE_CHECKING:
    from .engine import Game


ACTIVE = {"open", "claimed"}


class GrainLoading(NamedTuple):
    source_grain: int
    load_grain: int
    reserve_grain: int

    @property
    def warehouse_required(self) -> int:
        return self.load_grain + self.reserve_grain if self.load_grain else 0

    @property
    def shortfall(self) -> int:
        return max(0, self.warehouse_required - self.source_grain)

    def view(self) -> dict[str, int]:
        return {**self._asdict(), "warehouse_required": self.warehouse_required, "shortfall": self.shortfall}


class Market:
    def __init__(self, game: Game):
        self.game = game

    def open_orders(self) -> list[Order]:
        return [order for order in self.game.state.orders.values() if order.state == "open"]

    def publish(self) -> None:
        game = self.game
        state, spec = game.state, game.scenario.market
        active = sum(order.state in ACTIVE for order in state.orders.values())
        coverage = game.economy.stock(spec.owner, spec.node, "grain") + active * spec.food_per_order
        goal = spec.target_food + (state.second + spec.demand_seconds <= game.season_end)
        deficit = max(0, goal - coverage)
        count = min((deficit + spec.food_per_order - 1) // spec.food_per_order,
                    spec.max_open - active, state.market_reserve // spec.wood_per_order)
        for _ in range(count):
            state.order_number += 1
            invite = ""
            if state.open_market_invite and state.books:
                invite = state.books[-1]["winner"]
                state.open_market_invite = False
            order = Order(id=f"order:{state.order_number}", season=state.season, issued=state.second,
                          food=spec.food_per_order, reward=spec.wood_per_order,
                          exclusive_for=invite, exclusive_until=state.second + spec.priority_seconds if invite else 0)
            state.orders[order.id] = order
            state.market_reserve -= order.reward
            receipt = game.emit("order.published", {
                "order": order.id, "node": spec.node, "grain": order.food, "reward_wood": order.reward,
                "exclusive_for": invite, "exclusive_until": order.exclusive_until,
            })
            game.materials.move(MARKET_REWARDS, ("reward", order.id), "wood", order.reward, receipt=receipt)

    def demand(self) -> None:
        game = self.game
        state, spec = game.state, game.scenario.market
        if (state.second - state.began) % spec.demand_seconds == 0:
            eaten = game.economy.stock(spec.owner, spec.node, "grain") > 0
            if eaten:
                game.economy.adjust(spec.owner, spec.node, "grain", -1)
            else:
                state.unmet_food += 1
            game.emit("market.demand", {"node": spec.node, "grain": -int(eaten), "unmet": not eaten})

    def produce_rewards(self) -> None:
        game = self.game
        state, spec = game.state, game.scenario.market
        elapsed = state.second - state.began
        if (elapsed >= spec.production_start
                and (elapsed - spec.production_start) % spec.production_seconds == 0
                and state.town_reserve < spec.reward_wood):
            state.town_reserve += 1
            receipt = game.emit("market.reward_produced", {"node": spec.node, "wood": 1, "pool": "next_season"})
            game.materials.add(NEXT_REWARDS, "wood", 1, receipt=receipt)

    def claim_blocker(self, faction: str, order: Order | None) -> str:
        state = self.game.state
        if order is None or order.state != "open" or order.season != state.season:
            return "order_not_open"
        if order.exclusive_until > state.second and order.exclusive_for != faction:
            return "invitation_only"
        if state.control[faction].order_cooldown > state.second:
            return "order_cooldown"
        if any(item.faction == faction and item.state == "claimed" for item in state.orders.values()):
            return "faction_already_has_order"
        return ""

    def grain_loading(self, unit: Squad, source: str, reserve: int, *, food: int | None = None,
                      retain_cargo: bool = True) -> GrainLoading:
        if food is None:
            food = self.game.scenario.market.food_per_order
        carried = unit.cargo.get("grain", 0) if retain_cargo else 0
        stock = self.game.economy.stock(unit.faction, source, "grain")
        return GrainLoading(stock, max(0, food - carried), reserve)

    def claim(
        self, unit: Squad, order_id: str, command_id: str, *, route: list[str] | None = None,
        return_node: str = "", return_route: list[str] | None = None,
        min_grain: int = 0, max_fee: int | None = None, complete_circuit: bool = False,
    ) -> None:
        game = self.game
        state, spec = game.state, game.scenario.market
        order = state.orders.get(order_id)
        require(unit.kind == "wagon" and unit.leg is None, "requires_wagon_at_node")
        blocker = self.claim_blocker(unit.faction, order)
        require(not blocker, blocker)
        loading = self.grain_loading(unit, unit.node, min_grain, food=order.food)
        load = loading.load_grain
        if load:
            require(game.economy.cargo_room(unit, "grain") >= load, "requires_empty_or_grain_cargo")
            require(game.economy.can_stock(unit.faction, unit.node) and not loading.shortfall,
                    "insufficient_local_grain")
        deadline = min(state.second + spec.order_seconds, game.season_end)
        depart = state.second + (game.scenario.transfer_seconds if load else 0)
        preview = game.navigation.route(unit, spec.node, start=depart)
        require(preview and preview.arrival + game.scenario.transfer_seconds <= deadline, "no_route_within_deadline")
        selected = preview if route is None else game.navigation.route(unit, spec.node, explicit=route, start=depart)
        require(selected and selected.arrival + game.scenario.transfer_seconds <= deadline, "selected_route_misses_deadline")
        return_finish = selected.arrival + game.scenario.transfer_seconds
        return_path = None
        if complete_circuit:
            return_path = game.navigation.route(unit, return_node, origin=spec.node, start=return_finish,
                                                explicit=return_route)
            require(return_path is not None, "no_legal_return")
        if max_fee is not None:
            tolls = self.route_tolls(unit, selected.edges, depart)
            if return_path:
                tolls.update(self.route_tolls(unit, return_path.edges, return_finish, origin=spec.node))
            require(sum(tolls.values()) <= max_fee, "permit_budget")
        job = game.economy.install(unit, "delivery", command_id, target=spec.node, route=route,
                                   phase="load" if load else "outbound", return_node=return_node,
                                   return_route=return_route,
                                   min_grain=min_grain, max_fee=max_fee, fees_paid=0)
        if load:
            game.economy.reserve(unit, job, {"grain": load})
            job.finish = depart
        else:
            job.finish = None
        order.state, order.faction, order.unit, order.deadline = "claimed", unit.faction, unit.id, deadline
        unit.order_id = order.id
        if not load:
            self.arrive(unit, job)
        game.emit("order.claimed", {
            "order": order.id, "faction": unit.faction, "node": spec.node, "deadline": deadline,
        })
        game.emit("cargo.reserved", {"unit": unit.id, "order": order.id, "node": unit.node, "grain": load}, unit.faction)

    def route_tolls(
        self, unit: Squad, edges: list[str], depart: int, *, origin: str | None = None,
        visible_units: set[str] | None = None, assumed_permit: Permit | None = None, after_repair: str = "",
        with_escort: bool = False,
    ) -> dict[str, int]:
        game = self.game
        node, time = origin if origin is not None else unit.node, depart
        fees: dict[str, int] = {}
        for edge in edges:
            if edge == after_repair:
                finish = game.works.repair_eta(game.works.state["facilities"][edge], visible_units)
                require(finish is not None, "no_repair_estimate")
                time = max(time, finish)
            available = game.navigation.lane_time(unit, edge, node, time, visible_units)
            time = game.navigation.planned_entry(unit, edge, node, available, False, assumed_permit,
                                                 with_escort=with_escort)
            require(time is not None, "route_no_longer_available")
            permission = game.navigation.access(unit, edge, node, time, estimate=True, assumed_permit=assumed_permit,
                                                with_escort=with_escort)
            if permission.permit:
                contract = (assumed_permit if assumed_permit and permission.permit == assumed_permit.id
                            else game.state.permits[permission.permit])
                fees[contract.id] = 0 if contract.paid else contract.fee
            node = game.scenario.edges[edge].other(node)
            time += game.navigation.duration(edge, time, visible_units)
        return fees

    def arrive(self, unit: Squad, job: Job) -> None:
        if unit.node == job.target and job.details["phase"] == "outbound":
            job.details["phase"] = "unload"
            job.finish = self.game.state.second + self.game.scenario.transfer_seconds
            self.game.emit("cargo.unloading", {"unit": unit.id, "node": unit.node,
                                               "order": unit.order_id, "finish": job.finish}, unit.faction)

    def finish_phase(self, unit: Squad, job: Job) -> None:
        game = self.game
        if job.details["phase"] == "load":
            if not game.economy.can_stock(unit.faction, unit.node):
                self.cancel(unit, reason="stock_unavailable")
                return
            amount = job.reservation["grain"]
            if game.economy.cargo_room(unit, "grain") < amount:
                self.cancel(unit, reason="cargo_capacity")
                return
            receipt = game.emit("cargo.load", {
                "unit": unit.id, "node": unit.node, "order": unit.order_id, "grain": amount,
            }, unit.faction)
            game.economy.load_reserved(unit, job, receipt)
            job.details["phase"], job.finish = "outbound", None
            unit.load_events.append(receipt)
            self.arrive(unit, job)
        elif job.details["phase"] == "unload":
            self.deliver(unit, job)

    def proven_route(self, unit: Squad) -> tuple[list[str], list[int]]:
        """Reproduce the original receipt when verifying a save before material tracking."""
        game = self.game
        home = game.scenario.factions[unit.faction].home
        if unit.trip_start != home:
            return [], []
        nodes, edges, evidence = [home], [], []
        for edge, receipt in zip(unit.trip, unit.trip_events):
            spec = game.scenario.edges[edge]
            if nodes[-1] not in spec.ends:
                return [], []
            to = spec.other(nodes[-1])
            if to in nodes:
                cut = nodes.index(to)
                nodes, edges, evidence = nodes[:cut + 1], edges[:cut], evidence[:cut]
            else:
                nodes.append(to)
                edges.append(edge)
                evidence.append(receipt)
        if nodes[-1] != game.scenario.market.node:
            return [], []
        if unit.dispatch.get("preload") and evidence and self._resupplied_since_home(unit, evidence[0]):
            return [], []
        return edges, evidence

    def _resupplied_since_home(self, unit: Squad, first_passage: int) -> bool:
        for event in reversed(self.game.state.events):
            if event.id <= first_passage:
                break
            data = event.data
            if data.get("unit") == unit.id:
                if event.kind == "order.delivered":
                    return True
                if event.kind == "cargo.turnaround" and data.get("loaded_grain", 0) > 0:
                    return True
                if event.kind == "cargo.load" and (data.get("grain") or data.get("resource") == "grain"):
                    return True
            if (data.get("recipient") == unit.id and data.get("resource") == "grain"
                    and event.kind in {"cargo.transfer", "cargo.unload"}):
                return True
        return False

    def deliver(self, unit: Squad, job: Job) -> None:
        game = self.game
        state, spec = game.state, game.scenario.market
        order = state.orders.get(unit.order_id)
        if (not order or order.state != "claimed" or order.unit != unit.id or order.deadline is None
                or state.second > order.deadline or unit.node != spec.node
                or unit.cargo.get("grain", 0) != order.food):
            self.cancel(unit, reason="delivery_validation")
            return
        grain = game.economy.cargo(unit, "grain", -order.food)
        wood = game.materials.take(("reward", order.id), "wood", order.reward)
        delivery = {
            "unit": unit.id, "node": spec.node, "faction": unit.faction, "order": order.id,
            "grain": order.food, "wood": order.reward, "entrance": unit.trip[-1] if unit.trip else "",
        }
        extra_manifest = {}
        if game.materials.enabled:
            batches, paths = delivery_traces(game, unit.faction, grain)
            order.operating_routes = [OperatingRoute(edges=list(path)) for path in paths]
            path = next(iter(paths), ())
            proof, proof_events = list(path), paths.get(path, [])
            entrances = sorted({batch["entrance"] for batch in batches} - {""})
            delivery.update(entrance=entrances[0] if entrances else "", entrances=entrances)
            extra_manifest = {"faction": unit.faction, "node": spec.node,
                              "batches": batches, "paths": [list(path) for path in paths]}
            loads = sorted({event for batch in batches for event in batch["receipts"]
                            if game.event(event).kind in {"cargo.load", "cargo.turnaround", "cargo.transfer"}})
        else:
            proof, proof_events = self.proven_route(unit)
            loads = unit.load_events
        receipt = game.emit("order.delivered", delivery)
        if game.scenario.valley:
            game.works.terminal("order", order.id, unit.faction, grain, receipt)
        game.economy.adjust(spec.owner, spec.node, "grain", order.food, pieces=grain, receipt=receipt)
        game.economy.cargo(unit, "wood", order.reward, pieces=wood, receipt=receipt)
        manifest = game.emit("order.manifest", {
            "order": order.id, "unit": unit.id, "receipt": receipt, "path": proof,
            "passages": proof_events, "load_events": loads, **extra_manifest,
        }, unit.faction)
        if game.materials.enabled:
            order.manifest = manifest
        order.state, order.receipt = "delivered", receipt
        order.delivered = order.closed_at = state.second
        order.route = proof
        unit.order_id = ""
        game.projects.record_adoption(unit, order)
        if state.diversion.get("state") == "open":
            diversion.settle(game, order, extra_manifest.get("batches", []))
        if state.assurances:
            game.assurances.settled_order(order)
        game.economy.finish(unit)
        if job.details["return_node"]:
            game.economy.install(unit, "reship", job.command_id, target=str(job.details["return_node"]),
                                 route=job.details.get("return_route"),
                                 min_grain=job.details["min_grain"], max_fee=job.details["max_fee"],
                                 fees_paid=job.details.get("fees_paid", 0))
        deliveries = sum(o.faction == unit.faction and o.season == state.season and o.state == "delivered"
                         for o in state.orders.values())
        if deliveries == 3:
            game.emit("season.lead", {"faction": unit.faction, "orders": deliveries})

    def return_for_dispatch(self, unit: Squad) -> Job:
        policy = unit.dispatch
        return self.game.economy.install(
            unit, "reship", policy["command_id"], target=policy["source"],
            route=policy.get("return_route") if unit.node == self.game.scenario.market.node else None,
            min_grain=policy["min_grain"], max_fee=policy["max_fee"],
        )

    def _stored_cargo(self, unit: Squad) -> dict[Resource, int]:
        if unit.dispatch.get("preload"):
            return {kind: amount for kind, amount in unit.cargo.items() if kind != "grain"}
        return dict(unit.cargo)

    def _turnaround_problem(self, unit: Squad, goods: dict[Resource, int], freed: int) -> str:
        if not self.game.economy.can_stock(unit.faction, unit.node):
            return "return_storage_unavailable"
        room = self.game.economy.storage_room(unit.faction, unit.node)
        return "return_storage_full" if room is not None and room + freed < sum(goods.values()) else ""

    def begin_turnaround(self, unit: Squad, job: Job) -> None:
        game = self.game
        preload = bool(unit.dispatch.get("preload"))
        goods = self._stored_cargo(unit)
        loading = self.grain_loading(unit, unit.node, job.details["min_grain"], retain_cargo=preload)
        amount = 0 if loading.shortfall else loading.load_grain
        reason = self._turnaround_problem(unit, goods, amount if preload else 0)
        if reason:
            game.navigation._wait(unit, "", reason, private_event="dispatch.waiting" if preload else "")
            return
        if preload:
            if not goods and not amount:
                game.economy.finish(unit)
                return
            game.navigation._clear_wait(unit)
        job.finish = game.state.second + game.scenario.transfer_seconds
        if amount:
            game.economy.reserve(unit, job, {"grain": amount})

    def turnaround(self, unit: Squad, job: Job) -> None:
        game = self.game
        preload = bool(unit.dispatch.get("preload"))
        goods = self._stored_cargo(unit)
        preloaded = job.reservation.get("grain", 0)
        reason = self._turnaround_problem(unit, goods, preloaded if preload else 0)
        if reason:
            if preload:
                game.economy.release(unit, job)
                job.finish = None
                game.navigation._wait(unit, "", reason, private_event="dispatch.waiting")
            else:
                game.economy.fail(unit, reason)
            return
        receipt = game.emit("cargo.turnaround", {"unit": unit.id, "node": unit.node,
                                                 "stored": goods, "loaded_grain": preloaded}, unit.faction)
        for kind, amount in goods.items():
            pieces = game.economy.cargo(unit, kind, -amount)
            game.economy.adjust(unit.faction, unit.node, kind, amount, pieces=pieces, receipt=receipt)
        game.economy.load_reserved(unit, job, receipt)
        if preloaded:
            unit.load_events = [*unit.load_events, receipt] if preload and preloaded < unit.cargo["grain"] else [receipt]
        game.economy.finish(unit)

    def _expire_trip_windows(self) -> None:
        game = self.game
        for unit in game.state.squads.values():
            policy = unit.dispatch
            if "wait_until" in policy and game.state.second > policy["wait_until"]:
                unit.dispatch.clear()
                unit.version += 1
                game.emit("dispatch.released", {"unit": unit.id}, unit.faction)
            if key := policy.get("compact"):
                if (game.state.second > policy["until"] or not game.compacts.pending_use(unit.faction, key)
                        or game.compacts.records[key]["revision"] != policy["revision"]):
                    unit.dispatch.clear()
                    unit.version += 1
                    game.emit("dispatch.released", {"unit": unit.id, "compact": key}, unit.faction)

    def continue_dispatches(self) -> None:
        game = self.game
        self._expire_trip_windows()
        orders = self.open_orders()
        ready = (unit for unit in game.state.squads.values() if unit.dispatch and unit.job is None
                 and unit.leg is None and unit.held_since is None and (orders or unit.dispatch.get("preload")))
        ordered = sorted(ready, key=lambda unit: (game.priority(unit.faction), unit.id))
        for unit in ordered:
            policy = unit.dispatch
            preload = bool(policy.get("preload"))
            single = bool(policy.get("compact")) or "wait_until" in policy
            if unit.node != policy["source"]:
                if preload:
                    self.return_for_dispatch(unit)
                    unit.version += 1
                continue
            if preload and not game.economy.can_stock(unit.faction, unit.node):
                game.navigation._wait(unit, "", "return_storage_unavailable", private_event="dispatch.waiting")
                continue
            reason = "dispatch_waiting_order"
            for order in orders:
                if order.state != "open":
                    continue
                try:
                    self.claim(unit, order.id, policy["command_id"], route=policy.get("route"),
                               return_node=policy["return_node"], return_route=policy.get("return_route"),
                               min_grain=policy["min_grain"],
                               max_fee=policy["max_fee"], complete_circuit=preload or single)
                except RuleError as error:
                    reason = str(error)
                    continue
                if single:
                    unit.dispatch.clear()
                if preload:
                    game.navigation._clear_wait(unit)
                unit.version += 1
                break
            else:
                if preload:
                    loading = self.grain_loading(unit, unit.node, policy["min_grain"])
                    if unit.cargo.get("wood", 0) or loading.load_grain and not loading.shortfall:
                        self.begin_turnaround(unit, self.return_for_dispatch(unit))
                        unit.version += 1
                    else:
                        if loading.load_grain and reason == "dispatch_waiting_order":
                            reason = "insufficient_local_grain"
                        game.navigation._wait(unit, "", reason, private_event="dispatch.waiting")

    def cancel(self, unit: Squad, *, reason: str = "cancelled") -> None:
        order = self.game.state.orders.get(unit.order_id)
        if order and order.state == "claimed":
            self.close(order, expired=False, reason=reason)
        elif unit.job:
            self.game.economy.fail(unit, reason)

    def close(self, order: Order, *, expired: bool, reason: str) -> None:
        game = self.game
        order.state = "expired" if expired else "cancelled"
        order.closed_at = game.state.second
        game.state.market_reserve += order.reward
        closure = game.emit("order." + order.state, {"order": order.id, "faction": order.faction,
                                                     "node": game.scenario.market.node, "reason": reason})
        game.materials.move(("reward", order.id), MARKET_REWARDS, "wood", order.reward, receipt=closure)
        if order.unit:
            unit = game.state.squads[order.unit]
            if expired:
                game.projects.observe_expiration(unit, order, closure)
            unit.order_id = ""
            if unit.job and unit.job.kind == "delivery":
                game.economy.clear_job(unit)
            unit.version += 1
            game.state.control[order.faction].order_cooldown = game.state.second + game.scenario.market.retry_seconds
        if game.state.assurances:
            game.assurances.settled_order(order)

    def expire(self) -> None:
        game = self.game
        for order in game.state.orders.values():
            if order.state == "claimed" and order.deadline is not None and order.deadline <= game.state.second:
                self.close(order, expired=True, reason="deadline")
            elif order.state == "open" and game.state.second == game.season_end:
                self.close(order, expired=True, reason="season_end")

    def track_routes(self) -> None:
        game = self.game
        for order in game.state.orders.values():
            if order.season != game.state.season or order.state != "delivered" or not order.route:
                continue
            wagons = [u for u in game.state.squads.values() if u.faction == order.faction and u.kind == "wagon"]
            home = game.scenario.factions[order.faction].home
            if order.operating_routes:
                for route in order.operating_routes:
                    route.open_since = self._open_since(wagons, home, route.edges, route.open_since)
                order.open_since = order.operating_routes[0].open_since
            else:
                order.open_since = self._open_since(wagons, home, order.route, order.open_since)

    def _open_since(self, wagons: list[Squad], home: str, route: list[str], previous: int | None) -> int | None:
        now = self.game.state.second
        legal = any(self.route_operates(wagon, home, route, at=now) for wagon in wagons)
        return (now if previous is None else previous) if legal else None

    def route_operates(self, wagon: Squad, home: str, route: list[str], *, at: int) -> bool:
        game = self.game
        # This check is for the next shipment. A pass for the cart's current
        # guaranteed order cannot establish an ongoing operating route.
        if wagon.order_id and game.state.assurances:
            wagon = wagon.model_copy(update={"order_id": ""})
        node = home
        for edge in route:
            if not game.navigation.access(wagon, edge, node, at).allowed:
                return False
            node = game.scenario.edges[edge].other(node)
        return game.navigation.route(wagon, game.scenario.market.node, origin=home, start=at,
                                     explicit=route, queue=False) is not None

    def delivery_entrances(self, deliveries: Iterable[Order]) -> list[str]:
        entrances: set[str] = set()
        for order in deliveries:
            fact = self.game.event(order.receipt).data
            entrances.update(fact.get("entrances", [fact["entrance"]]))
        return sorted(entrances - {""})

    def review_season(self) -> None:
        self._expire_trip_windows()
        game = self.game
        state, scenario = game.state, game.scenario
        diversion.expire(game)
        end_window = game.season_end - scenario.stable_route_seconds
        standings: dict[str, dict] = {}
        for faction in scenario.factions:
            deliveries = [order for order in state.orders.values()
                          if order.season == state.season and order.state == "delivered" and order.faction == faction]
            paths = []
            for order in deliveries:
                if order.delivered is None or order.delivered > end_window:
                    continue
                if order.operating_routes:
                    paths.extend(route.edges for route in order.operating_routes
                                 if route.open_since is not None and route.open_since <= end_window)
                elif order.open_since is not None and order.open_since <= end_window:
                    paths.append(order.route)
            assists = [a for a in state.assurances.values()
                       if a.sponsor == faction and a.state == "fulfilled" and a.season == state.season]
            score = len(deliveries) + len(assists)
            qualified = bool(paths) and score >= scenario.min_deliveries
            standings[faction] = {
                "delivered": len(deliveries), "last_delivery": max((o.delivered for o in deliveries), default=0),
                "orders": [o.id for o in deliveries], "routes": paths, "qualified": qualified,
                "entrances": self.delivery_entrances(deliveries),
                "reason": "" if qualified else "delivery_count" if score < scenario.min_deliveries
                else "continuously_operating_route",
            }
            if scenario.assurance_enabled:
                standings[faction].update(score=score, assisted_orders=[a.order for a in assists],
                                          last_score=max([standings[faction]["last_delivery"],
                                                          *(a.settled for a in assists)]))
        rank = sorted((-result.get("score", result["delivered"]), result.get("last_score", result["last_delivery"]), faction)
                      for faction, result in standings.items() if result["qualified"])
        draw = len(rank) > 1 and rank[0][:2] == rank[1][:2]
        winner = rank[0][2] if rank and not draw else ""
        book = {"season": state.season, "winner": winner, "standings": standings, "campaign": [],
                "title": f"title:{state.season}" if winner else ""}
        state.books.append(book)
        if scenario.valley:
            game.valley.settle_season(book)
        elif state.season <= scenario.campaign_seasons:
            for faction in scenario.factions:
                held = sum(entry["winner"] == faction for entry in state.books)
                entrances = {edge for entry in state.books for edge in entry["standings"][faction]["entrances"]}
                if (held >= scenario.titles_to_win and len(entrances) >= scenario.distinct_exits_to_win
                        and not any(faction in entry["campaign"] for entry in state.books)):
                    book["campaign"].append(faction)
                    game.emit("campaign.completed", {"faction": faction, "titles": held,
                                                     "entrances": sorted(entrances)})
        state.intermission = True
        state.paused = True
        receipt = game.emit("season.closed", book)
        game.projects.review_season(game.event(receipt))

    def next_season(self) -> None:
        game = self.game
        state = game.state
        require(state.intermission, "season_still_running")
        state.season += 1
        state.began = state.second
        state.intermission = False
        state.paused = True
        state.open_market_invite = bool(state.books[-1]["winner"])
        wood_to_market = min(state.town_reserve, max(0, game.scenario.market.reward_wood - state.market_reserve))
        state.market_reserve += wood_to_market
        state.town_reserve -= wood_to_market
        state.revision += 1
        receipt = game.emit("season.started", {"season": state.season, "second": state.second})
        if game.scenario.valley:
            game.valley.next_season()
        game.materials.move(NEXT_REWARDS, MARKET_REWARDS, "wood", wood_to_market, receipt=receipt)
        self.publish()
        diversion.offer(game)

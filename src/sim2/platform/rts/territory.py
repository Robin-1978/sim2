"""Control timers, retreat and physically escrowed road rights."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .rights import bound_delivery, delivery_wagon
from .state import MAX_PERMIT_FEE, Permit, Squad, require

if TYPE_CHECKING:
    from .engine import Game


class Territory:
    def __init__(self, game: Game):
        self.game = game

    def active_owner(self, node: str) -> str:
        site = self.game.state.sites[node]
        return site.controller if not site.contested and site.vacant_since is None else ""

    def retreat(self, unit: Squad, *, cause: str, command_id: str = "") -> None:
        game = self.game
        target = game.navigation.closest_refuge(unit)
        game.economy.clear_job(unit)
        unit.escort = ""
        game.economy.install(unit, "retreat", command_id, target=target)
        unit.version += 1
        game.emit("guard.retreated", {"unit": unit.id, "faction": unit.faction,
                                       "node": unit.node, "refuge": target, "cause": cause},
                  *game.observers_at(unit.node, unit.faction))

    def guard_power(self, node: str) -> tuple[dict[str, int], list[Squad]]:
        game = self.game
        site = game.state.sites[node]
        units = [unit for unit in game.state.squads.values()
                 if (unit.kind == "guard" and unit.node == node and not unit.leg
                     and unit.stance == "guard" and not unit.hungry and not unit.escort)]
        power: dict[str, int] = {}
        for unit in units:
            power[unit.faction] = power.get(unit.faction, 0) + 1
        defense = game.scenario.nodes[node].defense_project
        if site.controller in power and defense and game.state.projects[defense].state in {"open", "adopted"}:
            power[site.controller] += 1
        return power, units

    def advance(self) -> None:
        game = self.game
        now = game.state.second
        for node, spec in game.scenario.nodes.items():
            if not spec.contestable:
                continue
            site = game.state.sites[node]
            power, present = self.guard_power(node)
            contested = len(power) > 1
            if site.contested != contested:
                site.contested = contested
                game.emit("site.contested" if contested else "site.cleared", {"node": node})
            ranked = sorted(power, key=lambda faction: (-power[faction], faction))
            stronger = ranked[0] if contested and power[ranked[0]] > power[ranked[1]] else ""
            if stronger != site.advantage_side:
                site.advantage_side, site.advantage_since = stronger, now
            if stronger and now - site.advantage_since >= game.scenario.pressure_seconds:
                for unit in sorted(present, key=lambda record: record.id):
                    if unit.faction != stronger:
                        self.retreat(unit, cause="pressure")
                site.contested = False
                site.advantage_side = ""
                power = {stronger: power[stronger]}
                game.emit("site.pressured", {"node": node, "faction": stronger})
            alone = next(iter(power)) if len(power) == 1 else ""
            if alone != site.secure_side:
                site.secure_side, site.secure_since = alone, now
            if not site.controller or site.controller in power:
                site.vacant_since = None
            elif site.vacant_since is None:
                site.vacant_since = now
                game.emit("site.vacant", {"node": node, "faction": site.controller})
            elif now - site.vacant_since >= game.scenario.vacancy_seconds:
                game.emit("site.flag_removed", {"node": node, "faction": site.controller})
                site.controller, site.mode, site.vacant_since = "", "open", None
            if alone and site.controller != alone and now - site.secure_since >= game.scenario.occupation_seconds:
                site.controller, site.mode, site.vacant_since = alone, "open", None
                game.emit("site.occupied", {"node": node, "faction": alone})

    def set_gate(self, faction: str, edge_id: str, mode: str) -> None:
        game = self.game
        edge = game.scenario.edges.get(edge_id)
        require(edge and edge.gate and self.active_owner(edge.gate) == faction, "requires_staffed_gate")
        require(mode in {"open", "restricted", "closed"}, "invalid_gate_mode")
        game.state.sites[edge.gate].mode = mode
        game.emit("road.policy", {"edge": edge_id, "node": edge.gate, "mode": mode, "faction": faction})

    def offer(
        self, faction: str, edge_id: str, partner: str, *, units: list[str], direction: str,
        duration: int, fee: int, start: int, delivery_order: str = "",
    ) -> Permit:
        game = self.game
        edge = game.scenario.edges.get(edge_id)
        require(edge and edge.gate, "unknown_gate")
        owner = self.active_owner(edge.gate)
        require(owner and partner in game.scenario.factions and faction != partner
                and owner in {faction, partner}, "requires_staffed_gate_and_counterparty")
        buyer = partner if owner == faction else faction
        self._terms(owner, buyer, edge_id, units, direction, duration, fee, start)
        if delivery_order:
            require(faction == buyer, "requires_buyer_active_delivery")
            units = self._delivery_scope(buyer, delivery_order, units)
        game.state.permit_number += 1
        permit = Permit(id=f"permit:{game.state.permit_number}", seller=owner, buyer=buyer,
                        edge=edge_id, node=edge.gate, proposed_by=faction,
                        until=game.state.second + game.scenario.permit_seconds, starts=start,
                        duration=duration, units=units, direction_from=direction, fee=fee, delivery_order=delivery_order,
                        deposit=game.scenario.surety)
        game.state.permits[permit.id] = permit
        self._event(permit, "agreement.offered")
        return permit

    def _terms(self, seller: str, buyer: str, edge: str, units: list[str], direction: str,
               duration: int, fee: int, start: int) -> None:
        game = self.game
        require(not direction or direction in game.scenario.edges[edge].ends, "invalid_direction")
        require(duration <= game.scenario.permit_seconds and fee <= MAX_PERMIT_FEE and
                (start == 0 or game.state.second <= start <= game.state.second + game.scenario.permit_seconds),
                "invalid_permit_terms")
        require(all(id_ in game.state.squads and game.state.squads[id_].faction == buyer for id_ in units),
                "invalid_beneficiary")

    def permit(self, faction: str, permit_id: str, version: int | None) -> Permit:
        permit = self.game.state.permits.get(permit_id)
        require(permit and faction in {permit.seller, permit.buyer}, "unknown_permit")
        require(permit.version == version, "stale_permit")
        return permit

    def _delivery_scope(self, buyer: str, order_id: str, units: list[str]) -> list[str]:
        wagon = delivery_wagon(self.game, buyer, order_id, units)
        require(wagon and (not units or units == [wagon.id]), "requires_buyer_active_delivery")
        return [wagon.id]

    def counter(self, faction: str, permit: Permit, *, units: list[str], direction: str,
                duration: int, fee: int, start: int, delivery_order: str = "") -> None:
        require(permit.state == "offered" and faction != permit.proposed_by, "cannot_counter")
        self._terms(permit.seller, permit.buyer, permit.edge, units, direction, duration, fee, start)
        if delivery_order and delivery_order != permit.delivery_order:
            require(not permit.delivery_order and faction == permit.buyer, "cannot_change_bound_delivery")
        bound = permit.delivery_order or delivery_order
        if bound:
            units = self._delivery_scope(permit.buyer, bound, units)
        permit.version += 1
        permit.proposed_by, permit.units, permit.direction_from = faction, units, direction
        permit.delivery_order = bound
        permit.duration, permit.fee, permit.starts = duration, fee, start
        permit.until = self.game.state.second + self.game.scenario.permit_seconds
        self._event(permit, "agreement.countered")

    def accept(self, faction: str, permit: Permit) -> None:
        game = self.game
        now = game.state.second
        require(permit.state == "offered" and now < permit.until and faction != permit.proposed_by,
                "cannot_accept_permit")
        require(self.active_owner(permit.node) == permit.seller, "requires_staffed_gate")
        start = permit.starts or now
        require(start >= now, "agreement_start_elapsed")
        for other in game.state.permits.values():
            if (other.state == "active" and other.edge == permit.edge and other.buyer == permit.buyer
                    and other.seller == permit.seller and other.starts < start + permit.duration
                    and start < other.starts + other.duration
                    and (not other.direction_from or not permit.direction_from
                         or other.direction_from == permit.direction_from)
                    and (not other.units or not permit.units or set(other.units) & set(permit.units))):
                require(False, "overlapping_permit")
        if permit.delivery_order:
            assumed = permit.model_copy(update={"state": "active", "starts": start})
            require(bound_delivery(game, assumed, now, None), "permit_cannot_save_delivery")
        economy = game.economy
        require(economy.can_stock(permit.buyer, permit.node) and economy.can_stock(permit.seller, permit.node)
                and economy.stock(permit.buyer, permit.node, "wood") >= permit.fee
                and economy.stock(permit.seller, permit.node, "wood") >= permit.deposit, "missing_escrow_wood")
        fee = economy.adjust(permit.buyer, permit.node, "wood", -permit.fee)
        deposit = economy.adjust(permit.seller, permit.node, "wood", -permit.deposit)
        game.materials.add(("permit_fee", permit.id), "wood", permit.fee, pieces=fee)
        game.materials.add(("permit_deposit", permit.id), "wood", permit.deposit, pieces=deposit)
        permit.fee_locked, permit.deposit_locked = permit.fee, permit.deposit
        permit.starts = start
        permit.state = "active"
        permit.version += 1
        self._event(permit, "agreement.signed")

    def terminate(self, faction: str, permit: Permit) -> None:
        if permit.state == "offered":
            permit.state = "withdrawn"
        else:
            require(permit.state == "active" and permit.seller == faction
                    and self.active_owner(permit.node) == faction, "cannot_revoke_permit")
            permit.state = "breached"
            self._settle_locks(permit, breached=True)
        permit.version += 1
        self._event(permit, "agreement." + permit.state)

    def _settle_locks(self, permit: Permit, *, breached: bool = False) -> None:
        game = self.game
        if permit.deposit_locked:
            pieces = game.materials.take(("permit_deposit", permit.id), "wood", permit.deposit_locked)
            game.economy.adjust(permit.buyer if breached else permit.seller, permit.node, "wood",
                                permit.deposit_locked, pieces=pieces)
            permit.deposit_locked = 0
        in_flight = any(unit.leg and unit.leg.permit == permit.id for unit in game.state.squads.values())
        if permit.fee_locked and (breached or not in_flight):
            pieces = game.materials.take(("permit_fee", permit.id), "wood", permit.fee_locked)
            game.economy.adjust(permit.buyer, permit.node, "wood", permit.fee_locked, pieces=pieces)
            permit.fee_locked = 0

    def record_passage(self, permit_id: str, evidence: int, unit: Squad) -> None:
        game = self.game
        permit = game.state.permits[permit_id]
        if permit.paid or permit.state == "breached":
            return
        fee = permit.fee_locked
        if unit.job and unit.job.kind in {"delivery", "reship"}:
            unit.job.details["fees_paid"] = unit.job.details.get("fees_paid", 0) + fee
        pieces = game.materials.take(("permit_fee", permit.id), "wood", fee)
        permit.paid = True
        permit.fee_locked = 0
        permit.version += 1
        receipt = self._event(permit, "agreement.paid", passage=evidence, unit=unit.id)
        game.economy.adjust(permit.seller, permit.node, "wood", fee, pieces=pieces, receipt=receipt)

    def expire(self) -> None:
        game = self.game
        for permit in game.state.permits.values():
            if permit.state == "offered" and game.state.second >= permit.until:
                permit.state = "withdrawn"
            elif permit.state == "active" and game.state.second >= permit.starts + permit.duration:
                permit.state = "expired"
                self._settle_locks(permit)
            else:
                continue
            permit.version += 1
            self._event(permit, "agreement." + permit.state)

    def _event(self, permit: Permit, kind: str, **evidence: object) -> int:
        if permit.delivery_order:
            evidence["delivery_order"] = permit.delivery_order
        return self.game.emit(kind, {
            "permit": permit.id, "edge": permit.edge, "node": permit.node, "buyer": permit.buyer,
            "seller": permit.seller, "fee": permit.fee, "deposit": permit.deposit,
            "starts": permit.starts, "ends": permit.starts + permit.duration, **evidence,
        }, permit.seller, permit.buyer)

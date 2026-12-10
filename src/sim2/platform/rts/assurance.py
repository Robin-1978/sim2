"""One-season guarantees backed by physical wood and a specific freight order."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .state import Assurance, Order, RuleError, Squad, require

if TYPE_CHECKING:
    from .engine import Game


class Assurances:
    def __init__(self, game: Game):
        self.game = game

    def _terms(self, sponsor: str, order_id: str, edge_id: str, project_id: str, *, offering: bool) -> dict:
        game = self.game
        state = game.state
        require(game.scenario.assurance_enabled, "assurance_disabled")
        edge = game.scenario.edges.get(edge_id)
        town = game.scenario.market.node
        require(edge and town in edge.ends and game.navigation.physical(edge_id), "requires_open_town_entrance")
        node = edge.other(town)
        order = state.orders.get(order_id)
        require(order and order.season == state.season and order.state == "claimed"
                and order.faction != sponsor and order.deadline and state.second < order.deadline,
                "requires_foreign_active_order")
        wagon = state.squads[order.unit]
        require(not offering or wagon.node in game.visible_nodes(sponsor), "requires_visible_carrier")
        require(wagon.order_id == order.id and wagon.node != town
                and not (wagon.leg and wagon.leg.edge == edge_id and wagon.leg.destination == town)
                and not any(game.event(i).data["edge"] == edge_id and game.event(i).data["order"] == order.id
                            for i in wagon.trip_events), "assurance_entrance_already_used")
        require(any(o.faction == sponsor and o.season == state.season and o.state == "delivered"
                    for o in state.orders.values()), "requires_own_delivery")
        require(not any(a.signed is not None and (a.order == order_id or
                        (a.season == state.season and a.sponsor == sponsor)) for a in state.assurances.values()),
                "assurance_slot_used")
        if project_id:
            project = state.projects.get(project_id)
            require(project and project.state == "open" and edge_id in game.scenario.projects[project_id].adoption_edges
                    and not edge.gate, "requires_unadopted_public_project")
            require(project.investment.get(sponsor, 0) > 0 or sponsor in project.work_factions,
                    "requires_project_contribution")
        else:
            require(edge.gate == node and game.territory.active_owner(node) == sponsor, "requires_staffed_gate")
        require(game.scenario.nodes[node].ledger and game.economy.can_stock(sponsor, node)
                and game.economy.stock(sponsor, node, "wood") >= 1, "missing_assurance_wood")
        room = game.economy.storage_room(order.faction, node)
        require(room is None or room >= 1, "carrier_ledger_full")
        return dict(season=state.season, kind="trial" if project_id else "gate", sponsor=sponsor,
                    carrier=order.faction, order=order.id, unit=wagon.id, edge=edge_id,
                    node=node, project=project_id, deadline=order.deadline)

    def offer(self, sponsor: str, order_id: str, edge: str, project: str) -> None:
        terms = self._terms(sponsor, order_id, edge, project, offering=True)
        contracts = self.game.state.assurances
        require(not any(a.state == "offered" and a.sponsor == sponsor and a.order == order_id
                        and a.edge == edge and a.project == project for a in contracts.values()),
                "duplicate_assurance_offer")
        record = Assurance(id=f"assurance:{len(contracts) + 1}", **terms)
        contracts[record.id] = record
        self._event(record, "offered")

    def respond(self, faction: str, id_: str, version: int | None, action: str) -> None:
        game = self.game
        record = game.state.assurances.get(id_)
        require(game.scenario.assurance_enabled and record and faction in {record.sponsor, record.carrier},
                "unknown_assurance")
        require(version == record.version, "stale_assurance")
        if action == "withdraw_assurance":
            require(record.sponsor == faction and record.state in {"offered", "active"}, "cannot_withdraw_assurance")
            self._close(record, "breached" if record.state == "active" else "withdrawn", "sponsor_withdrew")
            return
        require(faction == record.carrier and record.state == "offered", "cannot_answer_assurance")
        if action == "decline_assurance":
            self._close(record, "declined", "carrier_declined")
            return
        self._terms(record.sponsor, record.order, record.edge, record.project, offering=False)
        pieces = game.economy.adjust(record.sponsor, record.node, "wood", -1)
        record.state, record.signed = "active", game.state.second
        record.version += 1
        receipt = self._event(record, "signed")
        game.materials.add(("assurance", record.id), "wood", 1, pieces=pieces, receipt=receipt)
        for other in game.state.assurances.values():
            if other.state == "offered" and (other.order == record.order or other.sponsor == record.sponsor):
                self._close(other, "withdrawn", "assurance_slot_used")

    def _event(self, record: Assurance, action: str, **details: object) -> int:
        record.receipt = self.game.emit("assurance." + action, {
            "assurance": record.id, "order": record.order, "unit": record.unit,
            "edge": record.edge, "node": record.node, "sponsor": record.sponsor, "carrier": record.carrier,
            "project": record.project, "kind": record.kind, "deadline": record.deadline,
            "version": record.version, **details,
        }, record.sponsor, record.carrier)
        return record.receipt

    def _close(self, record: Assurance, outcome: str, reason: str, delivery: int = 0) -> None:
        game = self.game
        locked = record.state == "active"
        pays_carrier = outcome == "breached" or (outcome == "fulfilled" and record.kind == "trial")
        recipient = record.carrier if pays_carrier else record.sponsor
        record.state, record.reason, record.settled = outcome, reason, game.state.second
        record.version += 1
        receipt = self._event(record, outcome, reason=reason, delivery=delivery,
                              recipient=recipient if locked else "", wood=int(locked))
        if locked:
            wood = game.materials.take(("assurance", record.id), "wood", 1)
            game.economy.adjust(recipient, record.node, "wood", 1, pieces=wood, receipt=receipt)

    def passage(self, unit: Squad, edge: str, origin: str, at: int) -> Assurance | None:
        if not unit.order_id:
            return None
        for record in self.game.state.assurances.values():
            if (record.state == "active" and record.unit == unit.id and record.order == unit.order_id
                    and not record.entry and record.edge == edge and record.node == origin and at <= record.deadline
                    and (record.project or self.game.territory.active_owner(origin) == record.sponsor)):
                return record
        return None

    def entered(self, unit: Squad, edge: str, origin: str, receipt: int) -> None:
        record = self.passage(unit, edge, origin, self.game.state.second)
        if record:
            record.entry = receipt
            record.version += 1
            self._event(record, "entered", entered=receipt)

    def settled_order(self, order: Order) -> None:
        game = self.game
        for record in game.state.assurances.values():
            if record.state not in {"offered", "active"}:
                continue
            adoption = game.state.projects[record.project].adopted_receipt if record.project else 0
            if adoption and game.event(adoption).data["order"] != record.order:
                self._close(record, "refunded" if record.signed is not None else "withdrawn", "another_order_adopted")
                continue
            if record.order != order.id:
                continue
            if record.state == "offered":
                self._close(record, "withdrawn", "order_closed")
                continue
            wagon = game.state.squads[record.unit]
            if (order.state == "delivered" and record.entry and wagon.trip and wagon.trip[-1] == record.edge
                    and (not record.project or adoption)):
                self._close(record, "fulfilled", "delivery_verified", order.receipt)
            else:
                reason = "different_entrance_or_no_passage" if order.state == "delivered" else order.state
                self._close(record, "refunded", reason, order.receipt)

    def view(self, faction: str, observer: bool) -> dict:
        game = self.game
        contracts, quotes, actions = {}, [], []
        enabled = game.scenario.assurance_enabled
        if enabled:
            for record in game.state.assurances.values():
                if observer or faction in {record.sponsor, record.carrier}:
                    suspension = self._suspension(record)
                    contracts[record.id] = {**record.model_dump(), "deposit": 1,
                                            "status": "suspended" if suspension else record.state,
                                            "suspension": suspension}
                    if record.state in {"offered", "active"} and not suspension and not record.entry:
                        contracts[record.id].update(self._approach(faction, record.unit, record.edge, record.node,
                                                                   record.deadline, observer))
                if faction == record.sponsor and record.state in {"offered", "active"}:
                    actions.append(self._command(record, "withdraw_assurance"))
                if faction == record.carrier and record.state == "offered":
                    actions.append(self._command(record, "decline_assurance"))
                    try:
                        self._terms(record.sponsor, record.order, record.edge, record.project, offering=False)
                    except RuleError:
                        continue
                    actions.append(self._command(record, "accept_assurance"))
            if faction and not game.state.intermission:
                quotes = self._quotes(faction)
        return {"enabled": enabled, "contracts": contracts, "quotes": quotes, "actions": actions}

    def _suspension(self, record: Assurance) -> str:
        if record.state != "active" or record.entry:
            return ""
        if not self.game.navigation.physical(record.edge):
            return "road_unbuilt_or_blocked"
        if record.kind == "gate":
            site = self.game.state.sites[record.node]
            if site.contested:
                return "gate_contested"
            if self.game.territory.active_owner(record.node) != record.sponsor:
                return "grantor_unstaffed_or_changed"
        return ""

    @staticmethod
    def _command(record: Assurance, action: str) -> dict:
        return {"action": action, "object_id": record.id, "if_version": record.version, "parameters": {}}

    def _approach(self, viewer: str, wagon_id: str, edge: str, node: str, deadline: int, observer: bool) -> dict:
        """Forecast from a visible cart at the entrance or already approaching it.

        Assumes the loaded cart departs at the next opportunity and no new
        traffic arrives. The other faction's private route and orders stay private.
        """
        game = self.game
        wagon = game.state.squads[wagon_id]
        traffic = {u.id for u in game.state.squads.values()
                   if observer or u.faction == viewer or u.node in game.visible_nodes(viewer)}
        unknown = {"arrival_at_gate": None, "queue_seconds": None, "estimated_finish": None, "can_meet_deadline": None}
        if wagon_id not in traffic or not game.navigation.physical(edge):
            return unknown
        if wagon.leg:
            if wagon.leg.destination != node or wagon.leg.blocked_since is not None:
                return unknown
            ready = wagon.leg.arrives
        elif wagon.node == node:
            ready = game.state.second + 1
            if observer or viewer == wagon.faction:
                if wagon.job and wagon.job.details.get("phase") == "load" and wagon.job.finish is not None:
                    ready = max(ready, wagon.job.finish)
            else:
                # Claim time is public. Until a full loading interval has elapsed, a
                # stationary foreign cart's private cargo cannot confirm departure.
                earliest = game.state.second - game.scenario.transfer_seconds
                for event in reversed(game.state.events):
                    if event.second <= earliest:
                        break
                    if event.kind == "order.claimed" and event.data["order"] == wagon.order_id:
                        return unknown
        else:
            return unknown
        entry = game.navigation.lane_time(wagon, edge, node, ready, traffic)
        finish = entry + game.scenario.edges[edge].seconds + game.scenario.transfer_seconds
        return {"arrival_at_gate": ready, "queue_seconds": entry - ready,
                "estimated_finish": finish, "can_meet_deadline": finish <= deadline}

    def _quotes(self, faction: str) -> list[dict]:
        game = self.game
        orders = [o for o in game.state.orders.values() if o.state == "claimed"]
        own = next((o for o in orders if o.faction == faction), None)
        quotes = []
        for order in orders:
            if order.faction == faction:
                continue
            for edge in game.navigation.adjacent[game.scenario.market.node]:
                spec = game.scenario.edges[edge]
                for project in ([""] if spec.gate else [p for p in (spec.project, spec.widen) if p]):
                    if any(a.state == "offered" and a.sponsor == faction and a.order == order.id and a.edge == edge
                           and a.project == project for a in game.state.assurances.values()):
                        continue
                    try:
                        terms = self._terms(faction, order.id, edge, project, offering=True)
                    except RuleError:
                        continue
                    approach = self._approach(faction, order.unit, edge, terms["node"], order.deadline, False)
                    quotes.append({**terms, **approach, "deposit": 1, "own_order": own.id if own else "",
                                   "own_deadline": own.deadline if own else None,
                                   "command": {"action": "offer_assurance", "object_id": order.id,
                                               "parameters": {"edge": edge, "project": project}}})
        return quotes

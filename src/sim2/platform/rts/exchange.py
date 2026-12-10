"""Two-party on-site exchanges and jointly escrowed construction funding."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ...world.rts.scenario import Resource
from .state import Exchange, require

if TYPE_CHECKING:
    from .engine import Game


class ExchangeLedger:
    def __init__(self, game: Game):
        self.game = game

    def offer(self, faction: str, node: str, partner: str, give: dict, take: dict, project: str) -> None:
        game = self.game
        require(node in game.scenario.nodes and game.scenario.nodes[node].ledger, "requires_public_ledger")
        require(partner in game.scenario.factions and partner != faction, "invalid_counterparty")
        self._terms(node, give, take, project)
        game.state.exchange_number += 1
        id_ = f"exchange:{game.state.exchange_number}"
        deal = Exchange(id=id_, node=node, proposer=faction, partner=partner, give=give, take=take,
                        expires=game.state.second + game.scenario.permit_seconds, project=project)
        game.state.exchanges[id_] = deal
        self._event(deal, "offered")

    def _terms(self, node: str, give: dict, take: dict, project_id: str) -> None:
        require(bool(give) and bool(take), "exchange_requires_both_contributions")
        require(all(key in {"grain", "wood"} and type(value) is int and 1 <= value <= 4
                    for goods in (give, take) for key, value in goods.items()), "invalid_exchange_goods")
        if project_id:
            game = self.game
            project = game.state.projects.get(project_id)
            require(project and project.state == "approved" and game.scenario.projects[project_id].site == node,
                    "project_not_accepting_investment")
            require(set(give) == set(take) == {"wood"}
                    and sum(project.investment.values()) + give["wood"] + take["wood"]
                    <= game.scenario.projects[project_id].wood, "invalid_project_contributions")

    def lookup(self, faction: str, exchange_id: str, version: int | None) -> Exchange:
        deal = self.game.state.exchanges.get(exchange_id)
        require(deal and faction in {deal.proposer, deal.partner}, "unknown_exchange")
        require(deal.version == version, "stale_exchange")
        return deal

    def counter(self, faction: str, deal: Exchange, give: dict, take: dict) -> None:
        require(deal.state == "offered" and faction == deal.partner, "cannot_counter_exchange")
        self._terms(deal.node, give, take, deal.project)
        deal.proposer, deal.partner = deal.partner, deal.proposer
        deal.give, deal.take = give, take
        deal.version += 1
        deal.expires = self.game.state.second + self.game.scenario.permit_seconds
        self._event(deal, "countered")

    @staticmethod
    def _contributions(deal: Exchange) -> tuple[tuple[str, dict[Resource, int]], ...]:
        return ((deal.proposer, deal.give), (deal.partner, deal.take))

    def reserved(self, faction: str, node: str) -> int:
        return sum(sum(goods.values()) for deal in self.game.state.exchanges.values()
                   if deal.node == node and deal.state == "locked"
                   for owner, goods in self._contributions(deal) if owner == faction)

    def accept(self, faction: str, deal: Exchange) -> None:
        game = self.game
        require(deal.state == "offered" and deal.partner == faction and deal.expires > game.state.second,
                "cannot_accept_exchange")
        self._terms(deal.node, deal.give, deal.take, deal.project)
        for owner, goods in self._contributions(deal):
            require(game.economy.can_stock(owner, deal.node), "stock_unavailable")
            require(all(game.economy.stock(owner, deal.node, resource) >= count for resource, count in goods.items()),
                    "insufficient_exchange_stock")
        for owner, goods in self._contributions(deal):
            for resource, count in goods.items():
                pieces = game.economy.adjust(owner, deal.node, resource, -count)
                game.materials.add(("exchange", deal.id, owner), resource, count, pieces=pieces)
        deal.state = "locked"
        deal.version += 1
        deal.finish = game.state.second + game.scenario.transfer_seconds
        deal.expires = game.state.second + game.scenario.permit_seconds
        self._event(deal, "locked")

    def close(self, deal: Exchange, *, expired: bool = False) -> None:
        require(deal.state in {"offered", "locked"}, "exchange_already_closed")
        if deal.state == "locked":
            for owner, goods in self._contributions(deal):
                for resource, count in goods.items():
                    pieces = self.game.materials.take(("exchange", deal.id, owner), resource, count)
                    self.game.economy.adjust(owner, deal.node, resource, count, pieces=pieces)
        deal.state = "expired" if expired else "cancelled"
        deal.version += 1
        self._event(deal, deal.state)

    def _can_exchange(self, deal: Exchange) -> bool:
        game = self.game
        for owner, offered, received in ((deal.proposer, deal.give, deal.take), (deal.partner, deal.take, deal.give)):
            room = game.economy.storage_room(owner, deal.node)
            if not game.economy.can_stock(owner, deal.node) or (
                not deal.project and room is not None and room + sum(offered.values()) < sum(received.values())
            ):
                return False
        return True

    def settle(self) -> None:
        game = self.game
        now = game.state.second
        for deal in game.state.exchanges.values():
            if deal.state == "locked" and deal.finish is not None and deal.finish <= now and self._can_exchange(deal):
                self._complete(deal)
    def expire(self) -> None:
        for deal in self.game.state.exchanges.values():
            if deal.state in {"offered", "locked"} and self.game.state.second >= deal.expires:
                self.close(deal, expired=True)

    def _complete(self, deal: Exchange) -> None:
        game = self.game
        if deal.project:
            project = game.state.projects[deal.project]
            spec = game.scenario.projects[deal.project]
            if project.state != "approved" or sum(project.investment.values()) + deal.give["wood"] + deal.take["wood"] > spec.wood:
                self.close(deal)
                return
            for owner, goods in self._contributions(deal):
                parts = game.materials.take(("exchange", deal.id, owner), "wood", goods["wood"])
                game.projects.credit_investment(owner, deal.project, goods["wood"], parts)
        deal.state = "settled"
        deal.version += 1
        deal.receipt = self._event(deal, "settled")
        if not deal.project:
            for owner, target, goods in ((deal.proposer, deal.partner, deal.give), (deal.partner, deal.proposer, deal.take)):
                for resource, amount in goods.items():
                    pieces = game.materials.take(("exchange", deal.id, owner), resource, amount)
                    game.economy.adjust(target, deal.node, resource, amount, pieces=pieces, receipt=deal.receipt)

    def _event(self, deal: Exchange, action: str) -> int:
        return self.game.emit("exchange." + action, {
            "exchange": deal.id, "node": deal.node, "proposer": deal.proposer, "partner": deal.partner,
            "give": deal.give, "take": deal.take, "project": deal.project, "finish": deal.finish,
            "expires": deal.expires, "version": deal.version,
        }, deal.proposer, deal.partner)

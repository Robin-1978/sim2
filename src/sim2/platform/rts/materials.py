"""The custody of physical material in warehouse, vehicle and escrow accounts."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import TYPE_CHECKING

from ...world.rts.scenario import Resource
from .state import MaterialLot, MaterialState

if TYPE_CHECKING:
    from .engine import Game


Account = tuple[str, ...]
MARKET_REWARDS = ("market", "rewards")
NEXT_REWARDS = ("market", "next_season")


class MaterialLedger:
    def __init__(self, game: Game):
        self.game = game

    @staticmethod
    def _key(account: Account) -> str:
        return json.dumps(account, ensure_ascii=False, separators=(",", ":"))

    @property
    def enabled(self) -> bool:
        return self.game.state.materials is not None

    def lots(self, account: Account, resource: Resource) -> tuple[MaterialLot, ...]:
        state = self.game.state.materials
        return tuple(state.accounts.get(self._key(account), {}).get(resource, ())) if state else ()

    def _positions(self) -> Iterator[tuple[Account, dict[Resource, int]]]:
        state = self.game.state
        for node, accounts in state.stocks.items():
            for owner, goods in accounts.items():
                yield ("stock", node, owner), goods
        for unit in state.squads.values():
            yield ("cargo", unit.id), unit.cargo
            if unit.job:
                yield ("reservation", unit.id), unit.job.reservation
        for permit in state.permits.values():
            yield ("permit_fee", permit.id), {"wood": permit.fee_locked}
            yield ("permit_deposit", permit.id), {"wood": permit.deposit_locked}
        for assurance in state.assurances.values():
            if assurance.state == "active":
                yield ("assurance", assurance.id), {"wood": 1}
        for deal in state.exchanges.values():
            if deal.state == "locked":
                yield ("exchange", deal.id, deal.proposer), deal.give
                yield ("exchange", deal.id, deal.partner), deal.take
        for edge, facility in state.valley.get("works", {}).get("facilities", {}).items():
            if work := facility["repair"]:
                yield ("maintenance", edge), {"wood": sum(work["wood"].values())}
        for project in state.projects.values():
            if project.state in {"approved", "building"}:
                for owner, quantity in project.investment.items():
                    yield ("project", project.id, owner), {"wood": quantity}
        for order in state.orders.values():
            if order.state in {"open", "claimed"}:
                yield ("reward", order.id), {"wood": order.reward}
        if state.diversion.get("state") == "open":
            yield ("diversion", str(state.diversion["season"])), {"wood": 1}
        yield MARKET_REWARDS, {"wood": state.market_reserve}
        yield NEXT_REWARDS, {"wood": state.town_reserve}

    def seed(self) -> None:
        if self.enabled:
            raise RuntimeError("Material tracking is already initialized")
        self.game.state.materials = MaterialState()
        for account, goods in self._positions():
            for resource, quantity in goods.items():
                self.add(account, resource, quantity)

    def validate(self) -> None:
        state = self.game.state.materials
        if state is None:
            return
        expected = {(self._key(account), resource): amount
                    for account, goods in self._positions() for resource, amount in goods.items() if amount}
        actual = {(key, resource): sum(lot.amount for lot in lots)
                  for key, goods in state.accounts.items() for resource, lots in goods.items()}
        if expected != actual:
            raise RuntimeError("Material lots do not match the physical accounts")
        last_receipt = len(self.game.state.events)
        if any(lot.number > state.serial or any(not 1 <= receipt <= last_receipt for receipt in lot.receipts)
               for goods in state.accounts.values() for lots in goods.values() for lot in lots):
            raise RuntimeError("Material lots reference unknown batches or receipts")

    @staticmethod
    def _record(lot: MaterialLot, receipt: int) -> MaterialLot:
        return lot.model_copy(update={"receipts": (*lot.receipts, receipt)}) if receipt else lot

    def add(self, account: Account, resource: Resource, amount: int, *,
            pieces: list[MaterialLot] | None = None, receipt: int = 0) -> None:
        state = self.game.state.materials
        if state is None or not amount:
            return
        if pieces is None:
            state.serial += 1
            pieces = [MaterialLot(number=state.serial, amount=amount)]
        if sum(lot.amount for lot in pieces) != amount:
            raise RuntimeError(f"Material lots do not total {amount} for {account} {resource}")
        group = state.accounts.setdefault(self._key(account), {}).setdefault(resource, [])
        for piece in pieces:
            piece = self._record(piece, receipt)
            if group and group[-1].number == piece.number and group[-1].receipts == piece.receipts:
                group[-1] = piece.model_copy(update={"amount": group[-1].amount + piece.amount})
            else:
                group.append(piece)

    def take(self, account: Account, resource: Resource, amount: int) -> list[MaterialLot]:
        state = self.game.state.materials
        if state is None or not amount:
            return []
        key = self._key(account)
        goods = state.accounts.get(key, {})
        group = goods.get(resource, [])
        if sum(lot.amount for lot in group) < amount:
            raise RuntimeError(f"Missing {amount} material in {account} {resource}")
        pieces = []
        while amount:
            lot = group[0]
            if lot.amount <= amount:
                pieces.append(group.pop(0))
                amount -= lot.amount
            else:
                pieces.append(lot.model_copy(update={"amount": amount}))
                group[0] = lot.model_copy(update={"amount": lot.amount - amount})
                amount = 0
        if not group:
            del goods[resource]
        if not goods:
            del state.accounts[key]
        return pieces

    def move(self, source: Account, target: Account, resource: Resource, amount: int, *, receipt: int = 0) -> None:
        self.add(target, resource, amount, pieces=self.take(source, resource, amount), receipt=receipt)

    def traveled(self, unit: str, receipt: int) -> None:
        state = self.game.state.materials
        if state is not None:
            goods = state.accounts.get(self._key(("cargo", unit)), {})
            for resource, group in goods.items():
                goods[resource] = [self._record(lot, receipt) for lot in group]

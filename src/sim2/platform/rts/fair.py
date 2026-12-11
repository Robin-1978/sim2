"""A finite consignment book with deferred settlement into real camp stocks."""

from __future__ import annotations

from typing import TYPE_CHECKING
from ...world.rts.fair import Fair
from .state import FairBook, FairJob, require

if TYPE_CHECKING:
    from .engine import Game


class Consignments:
    def __init__(self, game: Game):
        self.game = game

    def open(self, faction: str, calendar: dict) -> None:
        state = self.game.state
        require(state.fair is None and faction in state.control, "invalid_fair_opening")
        schedule = Fair.model_validate(calendar)
        require(all(state.second + lot.at + lot.window + max(schedule.bids[b].seconds for b in lot.bids)
                    < self.game.season_end for lot in schedule.lots), "fair_outside_season")
        state.fair = FairBook(faction=faction, started=state.second, schedule=schedule)
        state.revision += 1
        self.announce(state.fair)

    def announce(self, book: FairBook) -> None:
        index = len(book.arrivals)
        if index < len(book.schedule.lots):
            lot = book.schedule.lots[index]
            if book.started + lot.at == self.game.state.second:
                key = f"lot-{index + 1}"
                book.arrivals[key] = self.game.emit("fair.arrived", {"lot": key, "name": lot.name,
                    "deadline": self.game.state.second + lot.window}, book.faction)

    def balance(self, book: FairBook, good: str) -> int:
        if good in {"grain", "wood"}:
            return self.game.economy.stock(book.faction, self.game.scenario.factions[book.faction].home, good)
        return book.purse.get(good, 0)

    def adjust(self, book: FairBook, good: str, delta: int, receipt: int) -> None:
        if good in {"grain", "wood"}:
            self.game.economy.adjust(book.faction, self.game.scenario.factions[book.faction].home,
                                     good, delta, receipt=receipt)
        else:
            book.purse[good] = book.purse.get(good, 0) + delta

    def take(self, faction: str, lot_id: str, choice: str) -> None:
        state = self.game.state
        book = state.fair
        require(book and book.faction == faction, "fair_unavailable")
        index = book.index(lot_id)
        require(index is not None, "unknown_consignment")
        lot = book.schedule.lots[index]
        age = state.second - book.started - lot.at
        require(0 <= age < lot.window and lot_id not in book.jobs, "consignment_closed")
        require(choice in lot.bids, "unknown_bid")
        bid = book.schedule.bids[choice]
        require(all(self.balance(book, g) >= n for g, n in bid.cost.items()), "insufficient_bid_stock")
        due = state.second + bid.seconds
        receipt = self.game.emit("fair.booked", {"lot": lot_id, "name": lot.name, "bid": choice,
                                 "cost": bid.cost, "due": due}, faction)
        for good, amount in bid.cost.items():
            self.adjust(book, good, -amount, receipt)
        book.jobs[lot_id] = FairJob(bid=choice, due=due)

    def settle(self) -> None:
        state = self.game.state
        book = state.fair
        if not book or book.closed:
            return
        self.announce(book)
        for key in sorted(book.jobs):
            job = book.jobs[key]
            if job.receipt or job.due != state.second:
                continue
            bid = book.schedule.bids[job.bid]
            job.receipt = self.game.emit("fair.settled", {"lot": key, "bid": job.bid, "name": bid.name,
                                          "gain": bid.gain}, book.faction)
            for good, amount in bid.gain.items():
                self.adjust(book, good, amount, job.receipt)
        if state.second >= book.closes_at and all(job.receipt for job in book.jobs.values()):
            before = dict(book.purse)
            payout = {"grain": 0, "wood": 0}
            for rate in book.schedule.closing_rates:
                bundles = sum(book.purse.get(g, 0) for g in rate.inputs) // rate.per_unit
                owed = bundles * rate.per_unit
                for good in rate.inputs:
                    amount = min(owed, book.purse.get(good, 0))
                    book.purse[good] = book.purse.get(good, 0) - amount
                    owed -= amount
                payout[rate.output] += bundles
            book.closed = self.game.emit("fair.closed", {**payout, "balance": before}, book.faction)
            for good, amount in payout.items():
                if amount:
                    self.adjust(book, good, amount, book.closed)

    def view(self, faction: str) -> dict:
        book = self.game.state.fair
        if not book or book.faction != faction:
            return {}
        now = self.game.state.second
        lots, upcoming, working, recent = [], None, [], None
        for i, lot in enumerate(book.schedule.lots):
            key = f"lot-{i + 1}"
            at = book.started + lot.at
            row = {"id": key, "name": lot.name, "at": at, "deadline": at + lot.window}
            if job := book.jobs.get(key):
                row.update(bid=book.schedule.bids[job.bid].name, due=job.due, receipt=job.receipt,
                           gain=book.schedule.bids[job.bid].gain)
                if not job.receipt:
                    working.append(row)
                elif recent is None or job.receipt > recent["receipt"]:
                    recent = row
            elif at <= now and now + 1 < at + lot.window:
                row["arrival"] = book.arrivals[key]
                row["bids"] = {b: {**book.schedule.bids[b].model_dump(),
                                  "available": all(self.balance(book, g) >= n
                                                   for g, n in book.schedule.bids[b].cost.items())}
                               for b in lot.bids}
                lots.append(row)
            elif at > now and upcoming is None:
                upcoming = row
        return {"lots": lots, "next": upcoming, "working": working, "recent": recent, "closed": book.closed,
                "closing_rates": [rate.model_dump() for rate in book.schedule.closing_rates],
                "balance": {g: self.balance(book, g) for g in ("tea", "bamboo", "scrip", "grain", "wood")}}

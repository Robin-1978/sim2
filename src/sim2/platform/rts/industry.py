"""Earned proposals, voluntary branches and the production and use of local goods."""
from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import ValidationError

from ...world.rts.industry import Charter
from .state import RuleError, Workshop, require

if TYPE_CHECKING:
    from .engine import Game

BUILD_SECONDS = 120
MILESTONES = {"order.delivered", "order.expired", "project.opened"}


class Industry:
    def __init__(self, game: Game):
        self.game = game

    def opportunity(self) -> dict:
        state = self.game.state
        if state.intermission or str(state.season) in state.charters:
            return {}
        # Use only the first public evidence of demand and a real outcome. New
        # events during an asynchronous authoring turn cannot move this anchor.
        demand = outcome = later_demand = None
        for event in reversed(state.events):
            if event.season != state.season:
                break
            if event.audience:
                continue
            if event.kind == "market.demand":
                later_demand, demand = demand, event
            if event.kind in MILESTONES or event.kind == "market.demand" and event.data["unmet"]:
                outcome = event
        if demand == outcome:
            demand = later_demand
        if not demand or not outcome:
            return {}
        rejected = sum(1 for e in reversed(state.events)
                       if e.season == state.season and e.kind == "model.audit" and e.data.get("role") == "inventor"
                       and e.data.get("result") in {"duplicate_charter", "invalid_charter"})
        if rejected >= 3:
            return {}
        return {"partners_exist": any(p["state"] == "signed" for p in self.game.compacts.records.values()),
                "rejected_attempts": rejected, "season": state.season, "evidence": [e.id for e in (demand, outcome)],
                "older_signatures": [list(law.signature) for law in list(state.charters.values())[:-3]],
                "pressure": outcome.kind, "market_short": outcome.data.get("unmet", False),
                "predecessors": [{"season": int(k), **law.model_dump(),
                                  "branches": sum(b.charter == k for b in state.workshops.values()),
                                  "uses": state.industry_uses.get(k, 0)}
                                 for k, law in list(state.charters.items())[-3:]]}

    def enact(self, work: dict, proposal: dict) -> int:
        state = self.game.state
        current = self.opportunity()
        require(current and work.get("season") == current["season"] and work.get("evidence") == current["evidence"],
                "stale_invention_evidence")
        try:
            law = Charter.model_validate(proposal)
        except ValidationError as exc:
            raise RuleError("invalid_charter") from exc
        require(law.admission != "partner" or current["partners_exist"], "invalid_charter")
        require(all(law.signature != prior.signature and law.statute != prior.statute
                    and law.product != prior.product for prior in state.charters.values()), "duplicate_charter")
        key = str(state.season)
        state.charters[key] = law
        return self.game.emit("industry.chartered", {"charter": key, "node": self.game.scenario.market.node,
                              "evidence": current["evidence"], **law.model_dump(exclude_defaults=True)})

    def admission(self, side: str, law: Charter) -> bool:
        state = self.game.state
        if law.admission == "partner":
            return any(p["state"] == "signed" and side in (p["guest"], p["sponsor"])
                       for p in self.game.compacts.records.values())
        delivered = any(o.faction == side and o.state == "delivered" and o.season >= state.season - 1
                        for o in state.orders.values())
        return law.admission == "open" or delivered == (law.admission == "carrier")

    def view(self, side: str, observer: bool) -> dict:
        game, state = self.game, self.game.state
        if not state.charters:
            return {}
        laws, branches = {}, {}
        for key, law in state.charters.items():
            laws[key] = {**law.model_dump(), "output": law.output, "seconds": law.duration,
                         "input_amount": law.input_amount, "yield_amount": law.yield_amount,
                         "uses": state.industry_uses.get(key, 0)}
            if side:
                laws[key]["eligible"] = self.admission(side, law)
        for owner, branch in state.workshops.items():
            public = {"charter": branch.charter, "node": game.scenario.factions[owner].home,
                      "opens": branch.opens, "built": branch.built}
            if owner == side or observer:
                public.update(branch.model_dump())
            branches[owner] = public
        options = []
        if side:
            home = game.scenario.factions[side].home
            incumbent = state.workshops.get(side)
            for key, law in reversed(state.charters.items()):
                if not laws[key]["eligible"] or incumbent and (incumbent.charter == key or not incumbent.idle):
                    continue
                available = game.economy.stock(side, home, law.material) - int(law.material == "wood")
                stock = game.economy.stock(side, home, law.output) - int(law.output == "wood")
                laws[key]["after_construction"] = {
                    "missing_input": max(0, law.reserve + law.input_amount - available),
                    "output_above_trigger": max(0, stock - law.target + 1),
                    "can_start_now": available >= law.reserve + law.input_amount and stock < law.target,
                }
                if game.economy.stock(side, home, "wood") >= 1:
                    options.append({"action": "establish", "object_id": home,
                                    "parameters": {"charter": key, "prior": incumbent.charter if incumbent else ""}})
        return {"charters": laws, "branches": branches, "options": options, "build_seconds": BUILD_SECONDS}

    def establish(self, side: str, node: str, key: str, prior: str) -> None:
        game, state = self.game, self.game.state
        require(node == game.scenario.factions[side].home and key in state.charters, "invalid_workshop")
        old = state.workshops.get(side)
        require(prior == (old.charter if old else "") and prior != key, "workshop_changed")
        require(not old or old.idle, "workshop_busy")
        require(self.admission(side, state.charters[key]), "charter_ineligible")
        require(game.economy.stock(side, node, "wood") >= 1, "insufficient_local_wood")
        game.economy.adjust(side, node, "wood", -1)
        branch = Workshop(charter=key, opens=state.second + BUILD_SECONDS)
        state.workshops[side] = branch
        game.emit("industry.founded", {"charter": key, "faction": side, "node": node, "wood": 1,
                                       "opens": branch.opens, "replaces": prior})

    def regulate(self, side: str, node: str, key: str, version: int, enabled: bool) -> None:
        state = self.game.state
        branch = state.workshops.get(side)
        require(node == self.game.scenario.factions[side].home and branch and branch.charter == key
                and branch.version == version and branch.enabled != enabled, "workshop_changed")
        branch.enabled = enabled
        branch.version += 1
        self.game.emit("industry.regulated", {"charter": key, "enabled": enabled, "node": node}, side)

    def tick(self) -> None:
        game, state = self.game, self.game.state
        for owner, branch in state.workshops.items():
            law = state.charters[branch.charter]
            node = game.scenario.factions[owner].home
            facts = {"charter": branch.charter, "node": node, "faction": owner}
            if not branch.built:
                if state.second < branch.opens:
                    continue
                branch.built = game.emit("industry.opened", facts)
            if branch.finish and law.process:
                elapsed = state.second - game.event(branch.batch).second
                for stage in law.process:
                    elapsed -= stage.seconds
                    if elapsed == 0:
                        game.emit("industry.processed", {**facts, "stage": stage.name, "batch": branch.batch}, owner)
                        break
            if branch.finish and state.second >= branch.finish:
                branch.product = game.emit("industry.produced", {**facts, "batch": branch.batch,
                                           "product": law.product}, owner)
                branch.finish = 0
            stock = game.economy.stock(owner, node, law.output)
            if law.allocation == "shortage" and stock < law.target and branch.product:
                self.consume(owner, node, law.output, "shortage")
            if (branch.enabled and not branch.product and not branch.finish
                    and game.economy.stock(owner, node, law.output) < law.target
                    and game.economy.stock(owner, node, law.material) >= law.reserve + law.input_amount):
                game.economy.adjust(owner, node, law.material, -law.input_amount)
                branch.finish = state.second + law.duration
                branch.batch = game.emit("industry.started", {**facts, "finish": branch.finish,
                                         "material": law.material}, owner)

    def consume(self, side: str, node: str, resource: str, purpose: str) -> None:
        game, state = self.game, self.game.state
        branch = state.workshops.get(side)
        if not branch or not branch.product or node != game.scenario.factions[side].home:
            return
        law = state.charters[branch.charter]
        if law.output != resource or law.allocation != purpose:
            return
        # One prepared batch can be redeemed once. A harvest bonus additionally
        # requires a real completed production job at the same camp.
        amount = law.yield_amount
        receipt = game.emit("industry.used", {"charter": branch.charter, "node": node, "faction": side,
                            "product": law.product, "resource": resource, "amount": amount,
                            "production": branch.product}, side)
        game.economy.adjust(side, node, resource, amount, receipt=receipt)
        branch.product = 0
        branch.uses += 1
        state.industry_uses[branch.charter] = state.industry_uses.get(branch.charter, 0) + 1
        if branch.uses == 1:
            game.emit("industry.adopted", {"charter": branch.charter, "node": node, "faction": side,
                                           "product": law.product, "building": law.building})

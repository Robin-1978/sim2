"""Voluntary, bilateral operating compacts for signed valley roads."""
from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING

from .state import require

if TYPE_CHECKING:
    from .engine import Game


class Compacts:
    def __init__(self, game: Game):
        self.game = game

    @property
    def records(self) -> dict:
        return self.game.state.valley.get("compacts", {})

    def options(self, side: str) -> dict:
        game = self.game
        if not game.scenario.valley or not side or game.state.intermission:
            return {}
        season = game.state.season
        options = {}
        for edge, site in game.works.state["facilities"].items():
            sponsor = site["steward"]
            if not sponsor:
                continue
            for guest in game.scenario.factions:
                if guest == sponsor or side not in (sponsor, guest):
                    continue
                key = f"{edge}:{sponsor}:{guest}"
                pact = self.records.get(key)
                if not pact or (pact["state"] == "closed" and pact["closed"] < season):
                    if side != sponsor or site["enabled"] != season:
                        continue
                    choices = ["invite"]
                elif pact["state"] == "offered":
                    choices = ["sign", "decline"] if side == guest else ["withdraw"]
                elif pact["state"] == "signed":
                    choices = ["leave"]
                else:
                    continue
                for choice in choices:
                    options[f"{choice}:{key}"] = dict(action="compact", object_id=edge,
                        parameters={"choice": choice, "guest": guest, "sponsor": sponsor,
                                    "signature": site["version"], "revision": pact["revision"] if pact else 0})
        return options

    def respond(self, side: str, edge: str, terms: dict) -> None:
        game = self.game
        draft = dict(action="compact", object_id=edge, parameters=terms)
        require(draft in self.options(side).values(), "compact_changed")
        sponsor, guest, choice = terms["sponsor"], terms["guest"], terms["choice"]
        key = f"{edge}:{sponsor}:{guest}"
        season = game.state.season
        if choice == "invite":
            pact = {"sponsor": sponsor, "guest": guest, "edge": edge, "state": "offered",
                    "offered": season, "through": season + 1, "fulfilled": [],
                    "revision": terms["revision"], "signature": terms["signature"]}
            game.state.valley.setdefault("compacts", {})[key] = pact
        else:
            pact = self.records[key]
        if choice == "sign":
            pact.update(state="signed", signed_at=game.state.second)
        elif choice != "invite":
            pact.update(state="closed", closed=season)
        self.record(pact, choice, side)

    def record(self, pact: dict, action: str, side: str = "", **fields) -> int:
        pact["revision"] += 1
        data = {k: pact[k] for k in ("edge", "sponsor", "guest", "through")}
        receipt = self.game.emit("compact." + action, {**data, "faction": side, **fields})
        pact["last"] = receipt
        return receipt

    def expire(self) -> None:
        game = self.game
        for pact in self.records.values():
            if pact["state"] == "closed":
                continue
            site = game.works.state["facilities"][pact["edge"]]
            replaced = site["steward"] != pact["sponsor"] or site["version"] != pact["signature"]
            end = pact["offered"] if pact["state"] == "offered" else pact["through"]
            if replaced or game.state.season > end:
                pact.update(state="closed", closed=game.state.season - int(not replaced))
                self.record(pact, "replaced" if replaced else "expired")

    def credit(self, facts: dict) -> None:
        game = self.game
        season = game.state.season
        key = f'{facts["edge"]}:{facts["steward"]}:{facts["beneficiary"]}'
        pact = self.records.get(key)
        if (not pact or pact["state"] != "signed" or season in pact["fulfilled"]
                or facts["version"] != pact["signature"] or season > pact["through"]
                or any(game.event(item["passage"]).second <= pact["signed_at"] for item in facts["shares"])):
            return
        pact["fulfilled"].append(season)
        receipt = self.record(pact, "fulfilled", benefit=facts["credit"])
        for party in ("sponsor", "guest"):
            game.state.valley.setdefault("harvest_credits", {}).setdefault(pact[party], []).append(receipt)

    def harvest(self, side: str, node: str, resource: str) -> None:
        game = self.game
        credits = game.state.valley.get("harvest_credits", {}).get(side)
        if credits and node == game.scenario.factions[side].home:
            receipt = game.emit("compact.harvest", {"node": node, "resource": resource,
                                "faction": side, "source": credits.pop(0)}, side)
            game.economy.adjust(side, node, resource, 1, receipt=receipt)

    def view(self, side: str) -> dict:
        events = []
        for e in reversed(self.game.state.events if self.records else []):
            if e.kind.startswith("compact.") and not e.audience:
                events.append(dict(season=e.season, kind=e.kind, **e.data))
                if len(events) == 8:
                    break
        return {"records": deepcopy(self.records), "options": self.options(side),
                "harvest_credits": len(self.game.state.valley.get("harvest_credits", {}).get(side, [])),
                "history": events}

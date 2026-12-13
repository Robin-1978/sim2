"""Seasonal defense evidence and recurring three-season valley championships."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING

from .state import Squad

if TYPE_CHECKING:
    from .engine import Game


class ValleyCampaign:
    def __init__(self, game: Game):
        self.game = game
        if game.scenario.valley and "main_post" not in game.state.valley:
            self.start_defense(game.scenario.valley.defense_order[0], {})

    @property
    def edition(self) -> int:
        return (self.game.state.season - 1) // self.game.scenario.campaign_seasons + 1

    def start_defense(self, main: str, previous: dict) -> None:
        game = self.game
        posts = game.scenario.valley.defense_order
        game.state.valley.update(
            main_post=main, main_reason=dict(previous), contest_seconds=dict.fromkeys(posts, 0),
            defense={side: {
                "pairs": {node: {"seconds": 0, "meal": 0} for node in posts if node != main},
                "qualified": False, "receipt": 0, "holds_main": False,
            } for side in game.scenario.factions},
        )

        policy = game.scenario.valley.post_policy
        if policy and (policy.short_supply_home_march_seconds is not None or policy.one_order_home_march_seconds is not None):
            market = game.scenario.market
            game.state.valley["opening_market_grain"] = game.economy.stock(market.owner, market.node, "grain")

    def next_season(self) -> None:
        game = self.game
        state = game.state.valley
        counts, previous = state["contest_seconds"], state["main_post"]
        # The incumbent breaks ties, followed by this map's configured order.
        main = max((previous, *game.scenario.valley.defense_order), key=counts.__getitem__)
        self.start_defense(main, counts)
        game.emit("valley.main_post", {"node": main, "previous": previous, "counts": counts})
        game.works.next_season()
        game.compacts.expire()

    def tick(self, first_event: int) -> None:
        game = self.game
        state, spec = game.state.valley, game.scenario.valley
        main = state["main_post"]
        owners = {}
        for node in spec.defense_order:
            site = game.state.sites[node]
            if site.contested:
                state["contest_seconds"][node] += 1
            owners[node] = site.secure_side if site.secure_side == game.territory.active_owner(node) else ""

        meals = [event for event in game.state.events[first_event:]
                 if event.kind == "guard.ration" and event.data.get("supply_arrivals")]
        for side, defense in state["defense"].items():
            defense["holds_main"] = owners[main] == side
            pairs = defense["pairs"]
            for node, pair in pairs.items():
                if defense["holds_main"] and owners[node] == side:
                    pair["seconds"] += 1
                else:
                    pair.update(seconds=0, meal=0)
            for event in meals:
                guard = game.state.squads[event.data["unit"]]
                post = event.data["node"]
                if (guard.faction != side or guard.node != post or guard.leg or guard.escort
                        or guard.hungry or guard.stance != "guard"):
                    continue
                # Each consumed ration belongs to at most one uninterrupted pair.
                choices = [pair for node, pair in pairs.items()
                           if pair["seconds"] and not pair["meal"] and post in (main, node)]
                if choices:
                    max(choices, key=lambda p: p["seconds"])["meal"] = event.id
            if not defense["qualified"]:
                for node, pair in pairs.items():
                    if pair["seconds"] >= spec.frontage_seconds and pair["meal"]:
                        game.emit("defense.supply_proven", {"faction": side, "node": main, "other": node,
                                  "meal": pair["meal"], "arrivals": game.event(pair["meal"]).data["supply_arrivals"]}, side)
                        defense["receipt"] = game.emit("defense.qualified", {
                            "faction": side, "node": main, "other": node, "seconds": pair["seconds"],
                        })
                        defense["qualified"] = True
                        break

    def standings(self) -> dict:
        game = self.game
        books = [book for book in game.state.books if book.get("edition") == self.edition]
        standings = {}
        for side in game.scenario.factions:
            counts = [sum(winner == side for winner in book["honors"].values()) for book in books]
            seasons = sum(count > 0 for count in counts)
            standings[side] = {"seasons": seasons, "honors": sum(counts),
                               "needed": max(0, game.scenario.titles_to_win - seasons)}
        return standings

    def settle_season(self, book: dict) -> None:
        game = self.game
        defense = game.state.valley["defense"]
        holder = next((side for side, row in defense.items() if row["qualified"] and row["holds_main"]), "")
        works = game.works.settle_season(book)
        book.update(edition=self.edition, main_post=game.state.valley["main_post"],
                    honors={"commerce": book["winner"], "defense": holder, "works": works})
        sources = {"commerce": [game.state.orders[key].receipt for key in
                                book["standings"].get(book["winner"], {}).get("orders", [])],
                   "defense": [defense[holder]["receipt"]] if holder else [],
                   "works": book["works_result"]["receipts"]}
        book["honor_receipts"] = {
            track: game.emit("valley.honor", {"track": track, "faction": side, "season": book["season"],
                             "sources": [i for i in sources[track] if not game.event(i).audience]})
            for track, side in book["honors"].items()}
        if game.state.season % game.scenario.campaign_seasons == 0:
            ranking = self.standings()
            eligible = {side: (row["seasons"], row["honors"]) for side, row in ranking.items() if not row["needed"]}
            book["campaign"] = [side for side, score in eligible.items() if score == max(eligible.values())]
            book["edition_standings"] = ranking
            for side in book["campaign"]:
                game.emit("campaign.completed", {"edition": self.edition, "faction": side,
                          **ranking[side], "winners": list(book["campaign"])})

    def post_plan(self, faction: str, units: dict) -> dict:
        game, state = self.game, self.game.state
        policy = game.scenario.valley.post_policy
        home = game.scenario.factions[faction].home
        main = state.valley["main_post"]
        scope = set(units)
        # A prospective recruit has no existing unit-specific permits or queue position.
        recruit = Squad(id="", kind="guard", faction=faction, node=home)
        main_route = game.navigation.route(recruit, main, queue=False, visible_units=scope)
        guards = sorted(key for key, u in units.items() if u["faction"] == faction and u["kind"] == "guard")
        second = state.squads[guards[1]] if len(guards) >= 2 else recruit
        pairs = state.valley["defense"][faction]["pairs"]
        ranked = []
        for node, pair in pairs.items():
            route = game.navigation.route(second, node, visible_units=scope)
            if route is None:
                continue
            rivals = sum(u["node"] == node and u["kind"] == "guard" and u["stance"] == "guard"
                         and not u["leg"] and u["faction"] != faction for u in units.values())
            assigned = (second.job is not None and second.job.kind == "guard" and second.job.target == node
                        or second.node == node and second.stance == "guard" and not second.leg)
            seconds = route.arrival - state.second
            scores = {"avoid_rivals": rivals, "continue_pair": -pair["seconds"], "keep_assignment": -int(assigned),
                      "short_march": seconds, "map_order": game.scenario.valley.defense_order.index(node)}
            ranked.append((tuple(scores[key] for key in policy.priorities), node, seconds))
        ranked.sort()
        best = ranked[0] if ranked else None
        reason = "no_route"
        if best and len(ranked) == 1:
            reason = "only_reachable"
        elif best:
            runner_up = ranked[1][0]
            reason = next((key for key, first, other in zip(policy.priorities, best[0], runner_up)
                           if first != other), "tie")
        opening_grain = state.valley.get("opening_market_grain")
        last_deliveries = 0
        if state.books and (state.season - 1) % game.scenario.campaign_seasons != 0:
            last_deliveries = state.books[-1]["standings"][faction]["delivered"]
        budget, basis = policy.home_budget(opening_grain, game.scenario.market.food_per_order, last_deliveries)
        return {"guard": second.id, "secondary": best[1] if best else "", "reason": reason, "march_seconds": best[2] if best else None,
                **({"draft": {"object_id": second.id, "action": "guard", "parameters": {"target": best[1]}}}
                   if best and second.id and not second.hungry else {}),
                "main_from_home_seconds": main_route.arrival - state.second if main_route else None,
                "max_home_march_seconds": budget, "budget_reason": basis, "opening_market_grain": opening_grain}

    def view(self, faction: str, observer: bool) -> dict:
        game = self.game
        state = game.state.valley
        defense = {}
        for side, row in state["defense"].items():
            public = {"qualified": row["qualified"], "receipt": row["receipt"]}
            if observer or side == faction:
                public.update(holds_main=row["holds_main"], pairs={node: {
                    "seconds": pair["seconds"], "supplied": bool(pair["meal"]), "meal": pair["meal"],
                } for node, pair in row["pairs"].items()})
            defense[side] = public
        return {"edition": self.edition, "season_in_edition": (game.state.season - 1) % game.scenario.campaign_seasons + 1,
                "main_post": state["main_post"], "main_reason": deepcopy(state["main_reason"]),
                "required_seconds": game.scenario.valley.frontage_seconds, "defense": defense,
                "compacts": game.compacts.view(faction),
                "works": game.works.view(faction, observer), "standings": self.standings()}

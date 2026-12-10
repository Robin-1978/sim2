"""A town-funded reward for actually distributing freight beyond the previous season's main gate."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .materials import MARKET_REWARDS

if TYPE_CHECKING:
    from .engine import Game
    from .state import Order


def offer(game: Game) -> None:
    state, scenario = game.state, game.scenario
    if state.rules_protocol < 2 or state.market_reserve < 1 or state.diversion.get("season") == state.season:
        return
    milestones = [state.projects[key] for key, spec in scenario.projects.items() if spec.adoption_edges]
    if not milestones or any(project.state != "adopted" for project in milestones):
        return
    book = next((event for event in reversed(state.events)
                 if event.kind == "season.closed" and event.season == state.season - 1), None)
    if not book or not (pressure := game.projects.concentrated_freight(book)):
        return
    alternatives = [key for key, edge in scenario.edges.items()
                    if scenario.market.node in edge.ends and key != pressure["edge"]]
    if not alternatives:
        return
    state.diversion = {"season": state.season, "avoid": pressure["edge"], "alternatives": sorted(alternatives),
                       "book": book.id, "wood": 1, "state": "open", "node": scenario.market.node,
                       "orders": pressure["orders"], "total": pressure["total"]}
    receipt = game.emit("market.diversion_offered", state.diversion)
    state.diversion["offer"] = receipt
    state.market_reserve -= 1
    game.materials.move(MARKET_REWARDS, ("diversion", str(state.season)), "wood", 1, receipt=receipt)


def settle(game: Game, order: Order, batches: list[dict]) -> None:
    bounty = game.state.diversion
    if (bounty.get("state") != "open" or bounty["season"] != order.season
            or order.state != "delivered" or not order.receipt):
        return
    if sum(batch["amount"] for batch in batches) != order.food:
        return
    entrances = {batch["entrance"] for batch in batches}
    if not entrances or not entrances <= set(bounty["alternatives"]):
        return
    bounty.update(state="paid", winner=order.faction, order=order.id, delivery=order.receipt)
    receipt = game.emit("market.diversion_paid", {"node": bounty["node"], "order": order.id, "wood": 1,
                        "faction": order.faction, "delivery": order.receipt, "offer": bounty["offer"],
                        "entrances": sorted(entrances), "season": order.season})
    bounty["receipt"] = receipt
    wood = game.materials.take(("diversion", str(order.season)), "wood", 1)
    game.economy.adjust(order.faction, bounty["node"], "wood", 1, pieces=wood, receipt=receipt)


def expire(game: Game) -> None:
    bounty = game.state.diversion
    if bounty.get("state") != "open":
        return
    bounty["state"] = "expired"
    receipt = game.emit("market.diversion_expired", {"offer": bounty["offer"], "node": bounty["node"],
                        "wood": 1, "season": bounty["season"]})
    bounty["receipt"] = receipt
    game.state.market_reserve += 1
    game.materials.move(("diversion", str(bounty["season"])), MARKET_REWARDS, "wood", 1, receipt=receipt)

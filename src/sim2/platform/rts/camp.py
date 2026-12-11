"""Bind a worker's authored camp orders to faction-visible world state."""
from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from ...world.rts.camp import Train, matches
from .state import Squad, require

if TYPE_CHECKING:
    from .engine import Game


def camp_facts(game: Game, worker: Squad) -> dict:
    home = game.scenario.factions[worker.faction].home
    own = [unit for unit in game.state.squads.values() if unit.faction == worker.faction]
    committed = Counter(unit.kind for unit in own)
    committed.update(unit.job.target for unit in own if unit.job and unit.job.kind == "train")
    stock = game.state.stocks[home].get(worker.faction, {})
    guard = game.scenario.units["guard"]
    return {
        "camp.grain": stock.get("grain", 0),
        "camp.wood": stock.get("wood", 0),
        "camp.can_recruit_guard": committed["guard"] < guard.limit and all(
            stock.get(resource, 0) >= qty for resource, qty in guard.cost.items()),
        "camp.workers": sum(u.kind == "worker" for u in own),
        "camp.committed_wagons": committed["wagon"],
        "camp.committed_guards": committed["guard"],
        "worker.at_home": worker.node == home and worker.leg is None,
        "season.elapsed": game.state.second - game.state.began,
        "season.valley": game.scenario.valley is not None,
    }


def worker_orders(game: Game, worker: Squad) -> dict:
    program = game.scenario.camp_orders
    home = game.scenario.factions[worker.faction].home
    facts = camp_facts(game, worker)
    choices = []
    for key, action in program.actions.items():
        if matches(action.entry_condition, facts):
            choice = {"id": key, "label": action.label, "action": action.primitive, "parameters": action.parameters(home)}
            if isinstance(action, Train):
                choice["cost"] = dict(game.scenario.units[action.kind].cost)
            choices.append(choice)
    selected = {name: program.choose(name, facts) for name in program.behavior_trees}
    recommendations = {}
    for name, key in selected.items():
        if key:
            action = program.actions[key]
            recommendations[name] = ({"action": action.primitive, "parameters": action.parameters(home)}
                                     if program.native_commands else {"action": "camp_order", "parameters": {"order": key}})
    return {"choices": choices, "recommendations": selected, "drafts": recommendations}


def resolve_order(game: Game, worker: Squad, order_id: str) -> tuple[str, dict]:
    program = game.scenario.camp_orders
    require(program and worker.kind == "worker" and order_id in program.actions, "unknown_camp_order")
    action = program.actions[order_id]
    require(not worker.leg and matches(action.entry_condition, camp_facts(game, worker)), "camp_order_unavailable")
    return action.primitive, action.parameters(game.scenario.factions[worker.faction].home)

"""External inputs applied identically by the live session and a world replay."""

from __future__ import annotations

from typing import Any

from pydantic import NonNegativeInt, PositiveInt

from .engine import ControllerKind, Game
from .state import Command, Record, require


class TimelineInput(Record):
    sequence: PositiveInt
    second: NonNegativeInt
    action: str
    arguments: dict[str, Any]


def _commands(game: Game, faction: str, source: ControllerKind, commands: list[dict]) -> list:
    return [game.enqueue(faction, source, Command.model_validate(command)) for command in commands]


def _take_control(game: Game, faction: str, opponent: ControllerKind) -> None:
    require(not faction or faction in game.scenario.factions, "unknown_faction")
    for id_, controller in game.state.control.items():
        if controller.kind == "player" and id_ != faction:
            game.control(id_, opponent)
    if faction:
        game.control(faction, "player")


def _configure_opponents(game: Game, kind: ControllerKind, *, preserve_player: bool = False) -> None:
    mode = "agent" if kind == "agent" else "rules"
    if not preserve_player or game.state.growth_mode != mode:
        game.state.growth_mode = mode
        game.state.revision += 1
    for faction in game.scenario.factions:
        if not preserve_player or game.state.control[faction].kind != "player":
            game.control(faction, kind)


def _continue_unattended(game: Game) -> None:
    if game.state.intermission and all(control.kind != "player" for control in game.state.control.values()):
        game.market.next_season()
        game.set_clock(False)


def _submit_plan(game: Game, faction: str, began: int, epoch: int,
                 summary: dict, commands: list[dict]) -> int:
    control = game.state.control[faction]
    require(control.kind == "agent" and control.epoch == epoch, "stale_controller_epoch")
    require(0 <= game.state.second - began < game.scenario.plan_lifetime, "planning_window_elapsed")
    require(not game.state.intermission, "season_finished")
    _commands(game, faction, "agent", commands)
    audit = game.emit("model.plan", {"faction": faction, "began": began, "epoch": epoch,
                                    "commands": [command["command_id"] for command in commands], **summary},
                      faction)
    game.state.plans[faction] = {**summary, "receipt": audit, "epoch": epoch}
    game.state.revision += 1
    return audit


def _submit_role(game: Game, role: str, began: int, work: dict, result: dict) -> int:
    require(game.state.growth_mode == "agent", "role_no_longer_enabled")
    require(0 <= game.state.second - began < game.scenario.plan_lifetime, "planning_window_elapsed")
    require(role == "story" or not game.state.intermission, "season_finished")
    if role == "director":
        offered = {item["id"] for item in work["facts"]}
        require(result["project"] == work["project"] and set(result["evidence"]) == offered,
                "director_evidence_outside_work_item")
        receipt = game.projects.open_issue(result["project"], result["evidence"])
    elif role == "god":
        require(result["project"] == work["project"] and result["issue"] == work["issue"],
                "god_proposal_outside_work_item")
        receipt = game.projects.approve(result["project"], result["issue"])
    else:
        require(role == "story" and result["evidence"] == [work["fact"]["id"]], "story_evidence_outside_work_item")
        receipt = game.record_report(result["title"], result["body"], result["evidence"])
    game.emit("model.role_settled", {"role": role, "began": began, "evidence": receipt})
    game.state.revision += 1
    return receipt


def _audit_plan(game: Game, role: str, began: int, result: str, faction: str, iterations: int) -> None:
    game.emit("model.audit", {"role": role, "began": began, "result": result, "iterations": iterations},
              *([faction] if faction else []))
    game.state.revision += 1


def _start_material_tracking(game: Game) -> None:
    game.materials.seed()
    game.state.revision += 1
    game.emit("materials.tracking_started", {"second": game.state.second})


OPERATIONS = {
    "commands": _commands,
    "clock": Game.set_clock,
    "control": Game.control,
    "take_control": _take_control,
    "opponents": _configure_opponents,
    "next_season": lambda game: game.market.next_season(),
    "continue_unattended": _continue_unattended,
    "plan": _submit_plan,
    "role": _submit_role,
    "audit": _audit_plan,
    "start_material_tracking": _start_material_tracking,
    "road_condition": lambda game, edge, blocked: game.navigation.set_obstruction(edge, blocked),
}


def apply_input(game: Game, entry: TimelineInput) -> Any:
    operation = OPERATIONS.get(entry.action)
    require(operation is not None, "unknown_rts_replay_input")
    require(game.state.second == entry.second, "rts_replay_input_clock_mismatch")
    return operation(game, **entry.arguments)

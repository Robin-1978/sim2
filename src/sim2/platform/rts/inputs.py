"""External inputs applied identically by the live session and a world replay."""

from __future__ import annotations

from typing import Any

from pydantic import NonNegativeInt, PositiveInt

from .engine import CommandSource, ControllerKind, Game
from .reports import related_facts
from .state import Command, Record, require


class TimelineInput(Record):
    sequence: PositiveInt
    second: NonNegativeInt
    action: str
    arguments: dict[str, Any]


def _commands(game: Game, faction: str, source: CommandSource, commands: list[dict]) -> list:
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
        if mode == "agent" and game.state.rules_protocol >= 2:
            for key in game.state.projects:
                if game.projects.accepting_pressure(key):
                    game.projects.retain_candidate(key)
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
    if role in {"god", "director"}:
        require(result.get("decision", "register") in {"register", "defer"}, "invalid_review_decision")
    if role == "inventor":
        receipt = game.industry.enact(work, result)
    elif role == "director":
        offered = {item["id"] for item in work["facts"]}
        require(game.state.rules_protocol < 2 or len(result["evidence"]) == len(set(result["evidence"])),
                "director_evidence_outside_work_item")
        require(result["project"] == work["project"] and set(result["evidence"]) == offered,
                "director_evidence_outside_work_item")
        receipt = (game.projects.defer_review(role, work, result.get("reason", "")) if result.get("decision") == "defer"
                   else game.projects.open_issue(result["project"], result["evidence"]))
    elif role == "god":
        require(result["project"] == work["project"] and result["issue"] == work["issue"],
                "god_proposal_outside_work_item")
        receipt = (game.projects.defer_review(role, work, result.get("reason", "")) if result.get("decision") == "defer"
                   else game.projects.approve(result["project"], result["issue"]))
    else:
        main = work["fact"]["id"]
        sources = result["evidence"]
        require(role == "story" and bool(sources) and sources[-1] == main, "story_evidence_outside_work_item")
        if game.state.rules_protocol >= 2:
            allowed = {fact.id for fact in related_facts(game, game.event(main))}
            offered = {fact["id"] for fact in work.get("related", [])}
            require(set(sources[:-1]) <= allowed & offered, "story_evidence_outside_work_item")
        else:
            require(sources == [main], "story_evidence_outside_work_item")
        receipt = game.record_report(result["title"], result["body"], result["evidence"])
    game.emit("model.role_settled", {"role": role, "began": began, "evidence": receipt})
    game.state.revision += 1
    return receipt


def _audit_plan(game: Game, role: str, began: int, result: str, faction: str, iterations: int, project: str = "") -> None:
    details = {}
    if project and role in {"god", "director"}:
        game.state.review_attempts[f"{role}:{project}"] = game.state.second
        details = {"project": project, "issue": game.state.projects[project].issue_receipt}
    game.emit("model.audit", {"role": role, "began": began, "result": result, "iterations": iterations, **details},
              *([faction] if faction else []))
    game.state.revision += 1


def _start_material_tracking(game: Game) -> None:
    game.materials.seed()
    game.state.revision += 1
    game.emit("materials.tracking_started", {"second": game.state.second})


def _upgrade_rules_protocol(game: Game) -> None:
    game.state.rules_protocol = 2
    game.upgrade_sightings()
    for key in game.state.projects:
        if game.projects.accepting_pressure(key):
            game.projects.retain_candidate(key)
    game.state.revision += 1
    game.record_settlement_reports()


def _local_invention(game: Game, work: dict, proposal: dict) -> None:
    require(game.state.growth_mode == "rules", "role_no_longer_enabled")
    game.industry.enact(work, proposal)
    game.state.revision += 1


OPERATIONS = {
    "local_invention": _local_invention,
    "commands": _commands,
    "open_fair": lambda game, faction, calendar: game.fair.open(faction, calendar),
    "upgrade_rules_protocol": _upgrade_rules_protocol,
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

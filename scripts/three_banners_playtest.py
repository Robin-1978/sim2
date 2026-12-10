"""Extract the observable playtest milestones from a player-controlled RTS save."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from sim2.platform.rts.engine import Game
from sim2.platform.rts.inputs import apply_input
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.state import Event, RuleError


def reference(event: Event, *fields: str) -> dict:
    return {"receipt": event.id, "second": event.second,
            **{key: event.data[key] for key in fields if key in event.data}}


def inspect_playtest(replay: Replay, faction: str, season: int = 1) -> dict:
    if faction not in replay.scenario.factions or not 1 <= season <= replay.saved.season:
        raise ValueError("Choose a faction and a season present in the save")
    duration = replay.scenario.season_seconds
    began, ends = (season - 1) * duration, season * duration
    if replay.base.second > began:
        raise ValueError("The replay must include the opening of the season being measured")
    verification = replay.verify()
    player = replay.base.control[faction].kind == "player"
    first_control = None
    first_delivery = None
    result = None
    commands: dict[int, list[Event]] = defaultdict(list)
    interruptions = []
    shipments = []
    assurances = []
    home = replay.scenario.factions[faction].home
    for event in replay.saved.events[len(replay.base.events):]:
        data = event.data
        if event.season > season:
            break
        if event.kind == "faction.controller" and data["faction"] == faction:
            player = data["controller"] == "player"
        if event.season != season or not player:
            continue
        if first_control is None:
            own_takeover = event.kind == "faction.controller" and data["faction"] == faction
            first_control = reference(event) if own_takeover else {"second": began}
        if event.kind == "command.accepted" and data["faction"] == faction and data["source"] == "player":
            commands[event.second].append(event)
        elif event.kind == "order.delivered" and data["faction"] == faction:
            shipment = reference(event, "order", "unit", "entrance", "grain")
            shipments.append(shipment)
            if first_delivery is None:
                first_delivery = {**shipment, "since_control": event.second - first_control["second"]}
        elif (event.kind == "road.waiting" and data["faction"] == faction
              and data["reason"] in {"permit_required", "permit_budget", "gate_contested", "road_unbuilt_or_blocked"}):
            interruptions.append(reference(event, "unit", "edge", "order", "reason"))
        elif event.kind == "road.travel_suspended" and faction in event.audience:
            interruptions.append({**reference(event, "unit", "edge", "order", "cause"), "reason": "travel_suspended"})
        elif event.kind.startswith("assurance.") and faction in event.audience:
            assurances.append({"event": event.kind, **reference(event, "assurance", "sponsor", "carrier",
                               "order", "edge", "reason", "wood", "recipient", "delivery")})
        elif event.kind == "season.closed":
            result = {**reference(event, "winner"), "standing": data["standings"][faction]}

    simultaneous = None
    handling = []
    returning = []
    if commands:
        simultaneous, handling, returning = inspect_tasks(replay, faction, home, commands, min(ends, replay.saved.second))
    return {
        "faction": faction, "season": season, "replay": verification, "map_id": replay.scenario.map_id,
        "scoring": "assurance" if replay.scenario.assurance_enabled else "freight", "assurances": assurances,
        "first_control": first_control, "first_delivery": first_delivery, "first_parallel_jobs": simultaneous,
        "shipments": shipments, "interruptions": interruptions, "season_result": result,
        "manual_cargo_actions": handling, "manual_return_actions": returning,
        "player_orders": [reference(event, "object", "action", "parameters")
                          for batch in commands.values() for event in batch],
    }


def inspect_tasks(replay: Replay, faction: str, home: str, commands: dict[int, list[Event]],
                  through: int) -> tuple[dict | None, list[dict], list[dict]]:
    by_id = {event.data["command"]: event for batch in commands.values() for event in batch}
    first_command = min(commands)
    timeline = iter(replay.inputs)
    upcoming = next(timeline, None)
    game = Game(replay.scenario, replay.base.model_copy(deep=True))
    simultaneous = None
    handling = []
    returning = []
    while True:
        now = game.state.second
        # A control transfer recorded at this second follows the settled tick.
        if now >= first_command and game.state.control[faction].kind == "player":
            if simultaneous is None:
                tasks = {unit.id: by_id[unit.job.command_id].id for unit in game.state.squads.values()
                         if unit.faction == faction and unit.job and unit.job.command_id in by_id}
                if len(tasks) >= 2:
                    simultaneous = {"second": now, "units": tasks}
            for event in commands.get(now, ()):
                data = event.data
                unit = game.state.squads.get(data["object"])
                if unit is None or unit.kind != "wagon":
                    continue
                if data["action"] in {"load", "unload", "transfer"}:
                    handling.append(reference(event, "object", "action", "parameters"))
                elif (data["action"] == "reroute" and unit.job and unit.job.kind == "reship"
                      or data["action"] == "move" and data["parameters"].get("target") == home
                      and unit.cargo.get("wood", 0)):
                    returning.append(reference(event, "object", "action", "parameters"))
        if now == through:
            return simultaneous, handling, returning
        while upcoming is not None and upcoming.second == now:
            apply_input(game, upcoming)
            upcoming = next(timeline, None)
        if game.advance(1) != now + 1:
            raise RuleError("rts_replay_clock_stopped")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--faction", required=True)
    parser.add_argument("--season", type=int, default=1)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error("The replay database does not exist")
    if args.output and args.output.is_file() and args.output.samefile(args.db):
        parser.error("The output path must differ from the save database")
    try:
        report = inspect_playtest(Replay.read(args.db), args.faction, args.season)
    except (RuleError, ValueError) as error:
        parser.error(str(error))
    encoded = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    else:
        print(encoded, end="")


if __name__ == "__main__":
    main()

"""Extract the observable playtest milestones from a player-controlled RTS save."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from sim2.bridge.rts.playtest import ObservationLog, measure_observations
from sim2.platform.rts.engine import Game
from sim2.platform.rts.inputs import apply_input
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.state import Event, RuleError


def reference(event: Event, *fields: str) -> dict:
    return {"receipt": event.id, "second": event.second,
            **{key: event.data[key] for key in fields if key in event.data}}


def previous_pressure(active: dict[tuple[str, str], Event], order: Event) -> Event | None:
    terms = order.data["parameters"]
    targets = [("unit", order.data["object"])]
    targets.extend(("node", terms[key]) for key in ("source", "target", "return_node") if terms.get(key))
    targets.extend(("edge", edge) for key in ("route", "return_route") for edge in terms.get(key, []) or [])
    if terms.get("edge"):
        targets.append(("edge", terms["edge"]))
    return max((fact for target in targets if (fact := active.get(target)) and fact.id > order.id),
               key=lambda fact: fact.id, default=None)


def inspect_playtest(replay: Replay, faction: str, season: int = 1, *, repeat_context: str = "unrecorded") -> dict:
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
    valley = {"first_pair_progress": None, "first_foreign_use": None, "orders_after_pressure": [],
              "season_honors": None, "player_controlled_at_close": None,
              "repeat_context": repeat_context} if replay.scenario.valley else None
    pressure: dict[tuple[str, str], Event] = {}
    accepted = {e.data["command"]: e for e in replay.base.events if valley is not None
                and e.kind == "command.accepted" and e.data["faction"] == faction}
    home = replay.scenario.factions[faction].home
    for event in replay.saved.events[len(replay.base.events):]:
        data = event.data
        if event.season > season:
            break
        if event.kind == "faction.controller" and data["faction"] == faction:
            player = data["controller"] == "player"
            pressure.clear()
        prior = None
        if valley is not None and event.kind == "command.accepted" and data["faction"] == faction:
            prior = accepted.get(data.get("replaces"))
            accepted[data["command"]] = event
        closing_played_season = valley is not None and first_control is not None and event.kind == "season.closed"
        if event.season != season or (not player and not closing_played_season):
            continue
        if first_control is None:
            own_takeover = event.kind == "faction.controller" and data["faction"] == faction
            first_control = reference(event) if own_takeover else {"second": began}
        if valley is not None and (not event.audience or faction in event.audience):
            if event.kind == "works.benefit" and data["steward"] == faction and valley["first_foreign_use"] is None:
                valley["first_foreign_use"] = {"receipt": event.id, "season": event.season,
                    **{key: data[key] for key in ("edge", "beneficiary", "category")}}
            if event.kind in {"guard.hungry", "road.waiting", "road.travel_suspended"}:
                pressure["unit", data["unit"]] = event
            elif event.kind == "site.contested":
                pressure["node", data["node"]] = event
            elif event.kind in {"works.worn", "road.obstructed"}:
                pressure["edge", data["edge"]] = event
            if event.kind == "season.closed":
                valley["season_honors"] = {key: data[key] for key in ("edition", "honors", "honor_receipts", "campaign")}
                valley["player_controlled_at_close"] = player
            if prior and data["source"] == "player" and (problem := previous_pressure(pressure, prior)):
                valley["orders_after_pressure"].append({
                    "preceding_event": {"kind": problem.kind, **reference(problem, "node", "edge", "unit", "reason")},
                    "accepted_order": reference(event, "object", "action", "parameters", "replaces"),
                    "elapsed_seconds": event.second - problem.second})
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
    if commands or (valley is not None and first_control):
        simultaneous, handling, returning = inspect_tasks(
            replay, faction, home, commands, min(ends, replay.saved.second), season=season, valley=valley)

    return {
        "faction": faction, "season": season, "replay": verification, "map_id": replay.scenario.map_id,
        "scoring": "valley" if valley is not None else "assurance" if replay.scenario.assurance_enabled else "freight",
        "assurances": assurances, **({"valley": valley} if valley is not None else {}),
        "first_control": first_control, "first_delivery": first_delivery, "first_parallel_jobs": simultaneous,
        "shipments": shipments, "interruptions": interruptions, "season_result": result,
        "manual_cargo_actions": handling, "manual_return_actions": returning,
        "player_orders": [reference(event, "object", "action", "parameters")
                          for batch in commands.values() for event in batch],
    }


def inspect_tasks(replay: Replay, faction: str, home: str, commands: dict[int, list[Event]],
                  through: int, *, season: int, valley: dict | None) -> tuple[dict | None, list[dict], list[dict]]:
    by_id = {event.data["command"]: event for batch in commands.values() for event in batch}
    first_command = min(commands, default=through + 1)
    timeline = iter(replay.inputs)
    upcoming = next(timeline, None)
    game = Game(replay.scenario, replay.base.model_copy(deep=True))
    simultaneous = None
    handling = []
    returning = []
    while True:
        now = game.state.second
        if (valley is not None and valley["first_pair_progress"] is None and game.state.season == season
                and game.state.control[faction].kind == "player"):
            defense = game.state.valley["defense"][faction]
            for node, pair in defense["pairs"].items():
                if pair["seconds"]:
                    valley["first_pair_progress"] = {"second": now, "main": game.state.valley["main_post"],
                        "other": node, "seconds": pair["seconds"], "meal_receipt": pair["meal"] or None}
                    break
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
    parser.add_argument("--repeat-context", choices=("unrecorded", "first_run", "self_initiated", "invited"),
                        default="unrecorded", help="Observer-recorded replay context from the playtest interview")
    parser.add_argument("--observations", type=Path, help="Observer-recorded local decision log (JSON)")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error("The replay database does not exist")
    if args.output and args.output.is_file() and args.output.samefile(args.db):
        parser.error("The output path must differ from the save database")
    try:
        replay = Replay.read(args.db)
        report = inspect_playtest(replay, args.faction, args.season, repeat_context=args.repeat_context)
        if args.observations:
            if args.output and args.observations.resolve() == args.output.resolve():
                parser.error("The report and the observation input need different paths")
            observation_log = ObservationLog.model_validate_json(args.observations.read_text(encoding="utf-8"))
            report["observation"] = measure_observations(observation_log, replay, args.faction, args.season)
    except (OSError, RuleError, ValueError) as error:
        parser.error(str(error))
    encoded = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    else:
        print(encoded, end="")


if __name__ == "__main__":
    main()

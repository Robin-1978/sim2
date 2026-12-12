"""Drive the real Godot scene against a temporary strategy save and loopback API."""

from __future__ import annotations

import argparse
import json
from contextlib import closing
from functools import partial
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from threading import Event, Thread

from worlds import world_path

from sim2.api.rts import DesktopServer
from sim2.bridge.rts.competition import Competition
from sim2.bridge.rts.models import ModelCommanders
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command
from sim2.world.rts.scenario import Scenario
from three_banners_assurance import assurance_evidence, assurance_opening, stage_assurance, without_yielding

from three_banners_growth import (
    RidgeRivals, RidgeTrafficRivals, passing_bay_evidence, ridge_evidence, without_passing_bay, without_ridge_construction,
)
from three_banners_obstruction import ObstructionRun, obstruction_evidence, stage_obstruction, without_detour
from three_banners_recovery import RecoveryOpponents, recovery_evidence, stage_recovery, without_permit
from three_banners_river import RiverSeason, frontline_evidence, river_evidence, without_first_relief
from three_banners_rights import (
    RightsOpponents, contest_evidence, licensed_freight_evidence, renewal_evidence, stage_contest,
    stage_licensed_freight, stage_renewal, with_renewal_gap, without_renewal,
)


class TakeoverServer(DesktopServer):
    def __init__(self, session: Session, models: ModelCommanders):
        super().__init__(0, session, opponent="agent")
        self.models = models
        self.in_flight: dict[str, int] = {}

    def switch(self, key: str, faction: str) -> dict:
        if faction == "mabang":
            self.in_flight = {name: task.second for name, task in self.models.tasks.copy().items()
                              if task.faction and not task.future.done()}
        return super().switch(key, faction)


class OpeningDeliveryCheckpoint(Competition):
    """Hold the desktop test at the first delivery before editing the return order."""

    opening_verified = False

    def advance(self, seconds: int) -> int:
        at = super().advance(seconds)
        if not self.opening_verified:
            with self.session.lock:
                order = self.session.game.state.orders.get("order:1")
                if order and order.state == "delivered":
                    self.opening_verified = True
                    self.session.set_clock(True)
        return at


def begin_takeover(session: Session, runner: Competition) -> TakeoverServer:
    session.configure_opponents("agent")
    opening = session.view("mabang")
    wagon = "mabang:wagon:1"
    session.submit("mabang", "agent", Command(
        command_id="opening-freight", action="claim", object_id=wagon,
        controller_epoch=opening["control"]["mabang"]["epoch"], if_version=opening["units"][wagon]["version"],
        parameters={"order": "order:1", "route": ["M-F", "F-C"]},
    ))
    session.set_clock(False)
    session.advance(1)
    session.set_clock(True)
    runner.models = ModelCommanders(session, partial(runner.use_rules, idle_only=True), "remote")
    return TakeoverServer(session, runner.models)


def check_takeover(restored: Session, in_flight: dict[str, int]) -> dict:
    assert in_flight.keys() == restored.scenario.factions.keys(), in_flight
    events = restored.game.state.events
    faction = "mabang"
    taken, = [event for event in events if event.kind == "faction.controller"
              and event.data["faction"] == faction and event.data["controller"] == "player"]
    returned, = [event for event in events if event.id > taken.id and event.kind == "faction.controller"
                 and event.data["faction"] == faction and event.data["controller"] == "agent"]
    stale, = [event for event in events if taken.id < event.id < returned.id and event.kind == "model.audit"
              and faction in event.audience and event.data["result"] == "stale_controller_epoch"]
    freeze = next(event for event in events if taken.id < event.id < stale.id and event.kind == "clock.paused")
    replanned = next(event for event in events if event.id > returned.id and event.kind == "model.plan"
                     and event.data["faction"] == faction and event.data["epoch"] == returned.data["epoch"])
    assert freeze.second == stale.second == returned.second and stale.data["iterations"] >= 1
    assert stale.data["began"] == in_flight[faction]
    began = replanned.data["began"]
    assert in_flight[faction] + restored.scenario.replanning_seconds <= began < in_flight[faction] + restored.scenario.planning_seconds
    passage = next(event for event in events if event.kind == "road.passed" and event.data["order"] == "order:1"
                   and event.data["unit"] == "mabang:wagon:1" and event.data["edge"] == "M-F")
    assert passage.id > returned.id
    return {"in_flight_began": in_flight, "old_epoch": taken.data["epoch"] - 1,
            "player_epoch": taken.data["epoch"], "returned_epoch": returned.data["epoch"],
            "paused_second": freeze.second, "late_audit": stale.id, "fresh_plan": replanned.id,
            "fresh_plan_began": began, "passage": passage.id, "passage_second": passage.second}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--godot", required=True)
    parser.add_argument("--capture", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full-season", action="store_true")
    mode.add_argument("--river-season", action="store_true")
    mode.add_argument("--frontline", action="store_true")
    mode.add_argument("--guard-posts", action="store_true")
    mode.add_argument("--assurance", action="store_true")
    mode.add_argument("--regional-map", metavar="WORLD", choices=("three_banners", "three_banners_reed_delta", "three_banners_red_pass", "three_banners_tea_pass"))
    mode.add_argument("--forward-depot", action="store_true")
    mode.add_argument("--relayed-freight", action="store_true")
    mode.add_argument("--movement", action="store_true")
    mode.add_argument("--agent-takeover", action="store_true")
    mode.add_argument("--recovery", action="store_true")
    mode.add_argument("--road-rights", action="store_true")
    mode.add_argument("--licensed-freight", action="store_true")
    mode.add_argument("--road-obstruction", action="store_true")
    mode.add_argument("--renewal", action="store_true")
    mode.add_argument("--project-funding", action="store_true")
    mode.add_argument("--ridge-growth", action="store_true")
    mode.add_argument("--ridge-traffic", type=Path, metavar="RIDGE_SAVE")
    parser.add_argument("--rivals", action="store_true")
    parser.add_argument("--trace", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    speed = (8.0 if args.agent_takeover else 18.0 if args.road_rights or args.renewal else 26.0
             if args.recovery or args.road_obstruction or args.project_funding or args.licensed_freight else
             60.0 if args.full_season or args.forward_depot or args.river_season else 42.0)
    world = "three_banners_tea_pass" if args.guard_posts else args.regional_map or "three_banners"
    scenario = Scenario.from_package(world_path(world), scoring="valley" if args.guard_posts else None)
    if not args.movement:
        scenario = scenario.model_copy(update={"seconds_per_wall_second": speed})
    if args.assurance:
        if args.rivals:
            parser.error("--assurance uses two desktop-controlled factions and idle rivals")
        scenario = assurance_opening(scenario)
    if args.forward_depot:
        if args.rivals:
            parser.error("--forward-depot uses a controlled starting stock and idle rivals")
        mabang = scenario.factions["mabang"]
        mabang = mabang.model_copy(update={"stock": {**mabang.stock, "F": {"grain": 4}}})
        scenario = scenario.model_copy(update={
            "factions": {**scenario.factions, "mabang": mabang}, "ration_seconds": 1200,
        })
    if args.relayed_freight and args.rivals:
        parser.error("--relayed-freight verifies the first order with idle rivals")
    if args.agent_takeover and args.rivals:
        parser.error("--agent-takeover runs three remote commanders")
    if args.recovery and args.rivals:
        parser.error("--recovery runs the opponents specified by the supply-loss scenario")
    if (args.road_rights or args.renewal or args.road_obstruction or args.licensed_freight) and args.rivals:
        parser.error("The road checks use the opponents specified by their scenario")
    if (args.project_funding or args.ridge_growth or args.ridge_traffic) and args.rivals:
        parser.error("The project checks use the opponents specified by their scenario")
    if args.trace and (not (args.guard_posts or args.assurance or args.regional_map or args.agent_takeover or args.recovery or args.road_rights or args.renewal
                            or args.road_obstruction or args.project_funding or args.licensed_freight
                            or args.ridge_growth or args.ridge_traffic or args.river_season or args.frontline)
                       or args.trace.suffix != ".json"):
        parser.error("--trace requires a .json output path and an evidence-producing check mode")
    with TemporaryDirectory(prefix="night-roads-check-") as directory:
        path = Path(directory) / "client.sqlite3"
        opening = Replay.read(args.ridge_traffic) if args.ridge_traffic else None
        if opening:
            if opening.saved.projects["ridge"].state != "adopted" or opening.saved.season != 1:
                parser.error("--ridge-traffic requires the first-season save from --ridge-growth")
            opening.fork(opening.saved.second, path)
            scenario = opening.scenario
        with closing(Session(scenario, path)) as session:
            if args.assurance:
                stage_assurance(session)
                runner = Competition(session, rules_enabled=False)
            elif args.guard_posts:
                runner = Competition(session)
                session.set_clock(False)
                runner.advance(1 + scenario.units["guard"].training_seconds)
                session.set_clock(True)
            elif args.recovery:
                stage_recovery(session)
                runner = RecoveryOpponents(session)
            elif args.road_rights or args.renewal:
                stage = stage_contest if args.road_rights else stage_renewal
                stage(session)
                runner = RightsOpponents(session, contest=args.road_rights)
            elif args.road_obstruction:
                stage_obstruction(session)
                runner = ObstructionRun(session)
            elif args.ridge_growth:
                runner = RidgeRivals(session)
            elif opening:
                runner = RidgeTrafficRivals(session)
            elif args.river_season:
                runner = RiverSeason(session)
            elif args.frontline:
                mid_fight = (409,) if args.capture else ()
                runner = RiverSeason(session, (65, 183, 246, *mid_fight, 486, 722, 962))
            elif args.full_season:
                runner = OpeningDeliveryCheckpoint(session, rules_enabled=args.rivals)
            else:
                if args.licensed_freight:
                    stage_licensed_freight(session)
                runner = Competition(session, rules_enabled=args.rivals)
            server = begin_takeover(session, runner) if args.agent_takeover else DesktopServer(0, session)
            with server:
                run_scene(root, args, server, runner)
            in_flight = server.in_flight if isinstance(server, TakeoverServer) else {}
        with closing(Session(scenario, path)) as restored:
            if args.trace:
                args.trace.parent.mkdir(parents=True, exist_ok=True)
                restored.save_copy(args.trace.with_suffix(".sqlite3"))
            evidence = None
            if args.assurance:
                evidence = assurance_evidence(restored)
                branch = (args.trace.with_name(args.trace.stem + "-self.sqlite3") if args.trace
                          else Path(directory) / "without-yield.sqlite3")
                evidence["without_yielding"] = without_yielding(Replay.read(path), branch)
            elif args.guard_posts:
                replay = Replay.read(path)
                accepted = next(e for e in replay.saved.events if e.kind == "command.accepted"
                                and e.data["source"] == "player" and e.data["action"] == "guard")
                unit = replay.saved.squads[accepted.data["object"]]
                assert unit.id == "lantern:guard:2" and unit.stance == "guard" and unit.node == accepted.data["parameters"]["target"]
                evidence = {"guard": unit.id, "target": unit.node, "accepted": accepted.second, "receipt": accepted.id}
            elif args.regional_map:
                replay = Replay.read(path)
                delivery = next(event for event in replay.saved.events if event.kind == "order.delivered")
                assert replay.scenario.map_id == args.regional_map
                assert delivery.data["unit"] == "mabang:wagon:1" and delivery.data["grain"] == 2
                evidence = {"map_id": replay.scenario.map_id, "delivery_second": delivery.second,
                            "delivery": delivery.data, "replay": replay.verify()}
                if replay.scenario.camp_orders:
                    accepted = next(event for event in replay.saved.events if event.kind == "command.accepted"
                                    and event.data["action"] == "camp_order" and event.data["source"] == "player")
                    trained = next(event for event in replay.saved.events if event.kind == "unit.trained"
                                   and event.data["unit"] == "mabang:guard:2")
                    evidence["camp_order"] = {"order": accepted.data["parameters"]["order"], "accepted": accepted.second,
                                              "trained": trained.second, "unit": trained.data["unit"]}
            elif args.agent_takeover:
                evidence = check_takeover(restored, in_flight)
            elif args.river_season:
                replay = Replay.read(path)
                evidence = river_evidence(replay)
                branch = (args.trace.with_name(args.trace.stem + "-without-relief.sqlite3") if args.trace
                          else Path(directory) / "without-relief.sqlite3")
                evidence["without_first_relief"] = without_first_relief(replay, branch)
            elif args.frontline:
                branch = (args.trace.with_name(args.trace.stem + "-beacon.sqlite3") if args.trace
                          else Path(directory) / "frontline-beacon.sqlite3")
                evidence = frontline_evidence(Replay.read(path), branch)
            elif args.recovery:
                evidence = recovery_evidence(restored)
                branch = (args.trace.with_name(args.trace.stem + "-without-permit.sqlite3") if args.trace
                          else Path(directory) / "without-permit.sqlite3")
                evidence["without_permit"] = without_permit(Replay.read(path), branch)
            elif args.road_rights:
                evidence = contest_evidence(restored)
            elif args.licensed_freight:
                evidence = licensed_freight_evidence(restored)
            elif args.road_obstruction:
                evidence = obstruction_evidence(restored)
                branch = (args.trace.with_name(args.trace.stem + "-without-detour.sqlite3") if args.trace
                          else Path(directory) / "without-detour.sqlite3")
                evidence["without_detour"] = without_detour(Replay.read(path), branch)
            elif args.renewal:
                evidence = renewal_evidence(restored)
                place = args.trace.parent if args.trace else Path(directory)
                name = args.trace.stem if args.trace else "renewal"
                replay = Replay.read(path)
                evidence["without_renewal"] = without_renewal(replay, place / f"{name}-without-renewal.sqlite3")
                evidence["gapped_renewal"] = with_renewal_gap(replay, place / f"{name}-gapped-renewal.sqlite3")
            elif args.project_funding:
                evidence = project_funding_evidence(restored)
            elif args.ridge_growth:
                evidence = ridge_evidence(restored)
                branch = (args.trace.with_name(args.trace.stem + "-without-work.sqlite3") if args.trace
                          else Path(directory) / "without-work.sqlite3")
                evidence["without_construction"] = without_ridge_construction(
                    Replay.read(path), branch, evidence["delivery"],
                )
            elif opening:
                evidence = passing_bay_evidence(restored, opening)
                branch = (args.trace.with_name(args.trace.stem + "-single-lane.sqlite3") if args.trace
                          else Path(directory) / "single-lane.sqlite3")
                evidence["without_passing_bay"] = without_passing_bay(Replay.read(path), branch, evidence)
            if evidence is not None:
                evidence["replay"] = Replay.read(path).verify()
                if args.trace:
                    args.trace.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n")
                print(json.dumps(evidence, ensure_ascii=False))
                return
            check_save(restored, args)


def run_scene(root: Path, args: argparse.Namespace, server: DesktopServer, runner: Competition) -> None:
    stop = Event()
    clock = Thread(target=runner.realtime, args=(stop,), daemon=True)
    http = Thread(target=server.serve_forever, daemon=True)
    clock.start()
    http.start()
    launcher = (["xvfb-run", "-a", args.godot, "--max-fps", "30"] if args.capture
                else [args.godot, "--headless"])
    scene = "res://tools/check_assurance.gd" if args.assurance else "res://tools/check_game.gd"
    call = launcher + ["--audio-driver", "Dummy", "--path", str(root / "prototypes" / "three_banners"),
                       "--script", scene, "--", "--server",
                       f"http://127.0.0.1:{server.server_port}/api/v1/rts"]
    if args.regional_map:
        call.extend(["--regional-map", args.regional_map])
    if args.capture:
        args.capture.parent.mkdir(parents=True, exist_ok=True)
        call.extend(["--capture", str(args.capture.resolve())])
    for mode in ("full-season", "river-season", "frontline", "guard-posts", "forward-depot", "relayed-freight", "movement", "agent-takeover", "recovery",
                 "road-rights", "licensed-freight", "road-obstruction", "renewal", "project-funding", "ridge-growth",
                 "ridge-traffic"):
        if getattr(args, mode.replace("-", "_")):
            call.append("--" + mode)
    timeout = (90 if args.regional_map or args.guard_posts or args.assurance else 120 if args.ridge_traffic else 100 if args.recovery or args.river_season else 80 if args.forward_depot or args.relayed_freight or args.renewal
               or args.road_obstruction or args.frontline else
               50 if args.road_rights or args.licensed_freight else
               85 if args.full_season or args.ridge_growth else 145 if args.project_funding
               else 50 if args.agent_takeover or args.movement else 30)
    try:
        # The scene builds and imports its map before the in-game scenario timer starts.
        result = run(call, timeout=timeout + 20)
    finally:
        stop.set()
        clock.join()
        server.shutdown()
        http.join()
        if runner.models is not None:
            runner.models.close()
    if result.returncode:
        raise SystemExit(result.returncode)


def project_funding_evidence(restored: Session) -> dict:
    state = restored.game.state
    wood = [event for event in state.events if event.kind == "project.invested" and event.data["project"] == "beacon"]
    unload, = (event for event in state.events if event.kind == "cargo.unload" and event.data.get("project") == "beacon")
    work, = (event for event in state.events if event.kind == "project.started" and event.data["project"] == "beacon")
    completion, = (event for event in state.events if event.kind == "project.opened" and event.data["project"] == "beacon")
    order = state.orders["order:1"]
    assert len(wood) == 2 and all(event.data["faction"] == "lantern" and event.data["wood"] == 1 for event in wood)
    assert unload.data["investment"] == wood[1].id and work.second == unload.second
    assert order.state == "delivered" and order.route == ["L-T", "T-C"] and order.delivered > completion.second
    assert not any(event.kind == "command.accepted" and event.data["action"] == "build" for event in state.events)
    facts = (*wood, unload, work, completion, restored.game.event(order.manifest))
    return {"project": "beacon", "evidence": [event.model_dump(exclude={"audience"}) for event in facts]}


def check_save(restored: Session, args: argparse.Namespace) -> None:
    saved = restored.view(observer=True)
    if args.movement:
        assert saved["units"]["mabang:worker:1"]["leg"]["edge"] == "M-F"
        assert saved["units"]["mabang:guard:1"]["leg"]["edge"] == "M-W"
    else:
        assert saved["orders"]["order:1"]["state"] == "delivered"
    if args.full_season:
        assert saved["season"] == 2 and saved["books"][0]["winner"] == "mabang"
    if args.forward_depot:
        assert saved["units"]["mabang:wagon:1"]["dispatch"]["source"] == "F"
        assert saved["orders"]["order:2"]["state"] == "delivered"
        assert saved["stocks"]["F"]["mabang"] == {"grain": 2, "wood": 2}
    if args.relayed_freight:
        order = saved["orders"]["order:1"]
        manifest = restored.evidence("mabang", order["manifest"])["data"]
        assert manifest["paths"] == [["M-F", "F-C"]]
        batch, = manifest["batches"]
        history = [restored.evidence("mabang", id_) for id_ in batch["receipts"]]
        assert [fact["kind"] for fact in history] == ["road.passed", "cargo.transfer", "road.passed"]
        assert history[0]["data"]["unit"] == "mabang:wagon:1" and history[-1]["data"]["unit"] == "mabang:wagon:2"
    if args.rivals:
        factions = {event.data["faction"] for event in restored.game.state.events
                    if event.kind == "command.accepted" and event.data["source"] == "rules"}
        assert {"stone", "lantern"} <= factions


if __name__ == "__main__":
    main()

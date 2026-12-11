"""Play a zero-commerce defense campaign and divert its decisive supply wagon from the same save."""

from __future__ import annotations

import argparse
import json
from contextlib import closing
from pathlib import Path

from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command
from sim2.world.rts.scenario import Scenario
from worlds import world_path


MAPS = ("three_banners", "three_banners_reed_delta", "three_banners_red_pass", "three_banners_tea_pass")
SIDE = "mabang"


def order(session: Session, unit: str, action: str, **parameters) -> None:
    state = session.game.state
    squad = state.squads[f"{SIDE}:{unit}"]
    current = squad.replacement or squad.job
    cmd = Command(command_id=f"{state.second}-{unit}-{action}", action=action, object_id=squad.id,
                  controller_epoch=state.control[SIDE].epoch, if_version=squad.version,
                  replaces=current.command_id if current else "", parameters=parameters)
    session.submit(SIDE, "player", cmd)


def prepare(session: Session, *, first: bool) -> None:
    game = session.game
    home = game.scenario.factions[SIDE].home
    main = game.state.valley["main_post"]
    other = min(game.state.valley["defense"][SIDE]["pairs"],
                key=lambda n: game.navigation.route(game.state.squads[f"{SIDE}:guard:1"], n, origin=home).arrival)
    session.set_clock(False)
    if first:
        session.set_controller(SIDE, "player")
        order(session, "worker:1", "train", kind="guard")
        session.advance(182)
    else:
        for guard in ("guard:1", "guard:2"):
            order(session, guard, "move", target=home)
        session.advance(300)
    order(session, "worker:1", "collect", target=home, resource="grain", repeat=True)
    session.advance(game.state.began + 1250 - game.state.second)
    order(session, "guard:1", "guard", target=main)
    order(session, "guard:2", "guard", target=other)
    session.advance(290)
    order(session, "worker:1", "haul", source=home, target=other, resource="grain", amount=1,
          recipient=f"{SIDE}:guard:2", return_node=home)


def supply(session: Session, *, divert: bool) -> None:
    game = session.game
    home = game.scenario.factions[SIDE].home
    if divert:
        order(session, "wagon:1", "move", target=home)
    else:
        wagon = game.state.squads[f"{SIDE}:wagon:1"]
        order(session, "wagon:1", "haul", source=home, target=game.state.valley["main_post"],
              resource="grain", amount=2, already_loaded=wagon.cargo.get("grain", 0) == 2,
              recipient=f"{SIDE}:guard:1", return_node=home)
    session.advance(game.season_end - game.state.second)


def third_season(session: Session) -> None:
    session.next_season()
    session.set_clock(False)
    for guard in ("guard:1", "guard:2"):
        order(session, guard, "move", target=session.scenario.factions[SIDE].home)
    session.advance(session.scenario.season_seconds)


def play(world: str, directory: Path) -> dict:
    scenario = Scenario.from_package(world_path(world), scoring="valley")
    directory.mkdir(parents=True, exist_ok=True)
    base = directory / f"{world}-defense.sqlite"
    fork = directory / f"{world}-diverted.sqlite"
    if base.exists() or fork.exists():
        raise FileExistsError("Use a fresh evidence directory")
    with closing(Session(scenario, base)) as session:
        prepare(session, first=True)
        supply(session, divert=False)
        session.next_season()
        prepare(session, first=False)
        session.save_copy(fork)
        supply(session, divert=False)
        third_season(session)
    with closing(Session(scenario, fork)) as alternate:
        supply(alternate, divert=True)
        third_season(alternate)
    result = {}
    for key, path, expected in (("supplied", base, [SIDE]), ("diverted", fork, [])):
        replay = Replay.read(path)
        books = replay.saved.books
        assert not any(e.kind in {"order.delivered", "agreement.paid"} for e in replay.saved.events)
        assert not any(e.kind == "command.rejected" for e in replay.saved.events), [
            e.data for e in replay.saved.events if e.kind == "command.rejected"]
        assert books[-1]["campaign"] == expected, [book["honors"] for book in books]
        result[key] = {"save": str(path), "honors": [book["honors"] for book in books],
                       "campaign": books[-1]["campaign"], "replay": replay.verify(),
                       "proof": [{"second": e.second, **e.data} for e in replay.saved.events
                                 if e.kind == "defense.supply_proven"]}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--world", choices=MAPS)
    args = parser.parse_args()
    print(json.dumps({world: play(world, args.output) for world in ([args.world] if args.world else MAPS)},
                     ensure_ascii=False, indent=2))

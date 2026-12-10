"""Cold-load a real campaign one second before its critical garrison, works and season transitions."""

from __future__ import annotations

import argparse
import json
from contextlib import closing
from pathlib import Path

from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session


def compare(replay: Replay, at: int, directory: Path, key: str) -> dict:
    destination = directory / f"{key}.sqlite"
    replay.fork(at, destination)
    # Season rollover and commands submitted at the finishing second are separate inputs.
    before = sum(entry.second <= at for entry in replay.inputs)
    expected = replay.reconstruct(at + 1, after_input=before)
    with closing(Session(replay.scenario, destination)) as session:
        assert session.advance(1) == at + 1
        assert session.game.state == expected, key
    result = Replay.read(destination).verify()
    return {"save": str(destination), **result}


def check(defense: Replay, works: Replay, directory: Path) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    first = next(e for e in defense.saved.events if e.kind == "defense.qualified")
    node, other = first.data["node"], first.data["other"]
    before_360 = first.second - first.data["seconds"] + 359
    section = defense.reconstruct(before_360).valley["defense"][first.data["faction"]]["pairs"][other]
    assert section["seconds"] == 359
    columns = [("dual-post-359", defense, before_360), ("last-supply", defense, first.second - 1)]
    benefit = next(e for e in works.saved.events if e.kind == "works.benefit")
    columns.append(("external-terminal", works, benefit.second - 1))
    for season in (1, 3):
        closed = next(e for e in defense.saved.events if e.kind == "season.closed" and e.season == season)
        columns.append((f"season-{season}-close", defense, closed.second - 1))
    result = {key: compare(replay, at, directory, key) for key, replay, at in columns}
    with closing(Session(defense.scenario, Path(result["season-3-close"]["save"]))) as session:
        standings = session.game.state.books[-1]["edition_standings"]
        session.next_season()
        view = session.view("", observer=True)
        assert view["valley"]["edition"] == 2
        assert all(row["seasons"] == 0 for row in view["valley"]["standings"].values())
        assert view["books"][-1]["edition_standings"] == standings and node in view["nodes"]
    result["next_edition"] = Replay.read(Path(result["season-3-close"]["save"])).verify()
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--defense", required=True, type=Path)
    parser.add_argument("--works", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(check(Replay.read(args.defense), Replay.read(args.works), args.output),
                     ensure_ascii=False, indent=2))

"""Stage two real blocked loads and verify scoped Director, God and Story decisions."""
from __future__ import annotations

import argparse
import json
from concurrent.futures import wait
from contextlib import closing
from pathlib import Path

from sim2.bridge.rts.competition import Competition
from sim2.bridge.rts.models import ModelCommanders
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.world.rts.scenario import Scenario
from three_banners_recovery import order
from worlds import world_path


def stage(session: Session) -> None:
    session.configure_opponents("agent")
    for faction in session.scenario.factions:
        session.set_controller(faction, "rules")
    session.set_clock(False)
    order(session, "mabang", "guard", "mabang:guard:1", target="F")
    session.advance(180)
    order(session, "stone", "claim", "stone:wagon:1", order="order:1", route=["S-W", "W-F", "F-C"])
    order(session, "lantern", "claim", "lantern:wagon:1", order="order:2", route=["L-F", "F-C"])
    session.advance(61)
    order(session, "mabang", "set_gate", "F-C", mode="closed")
    session.advance(361)


def request(session: Session, models: ModelCommanders, role: str) -> dict:
    work = session.role_work(role)
    if not work:
        raise RuntimeError(f"No authorized {role} work at {session.clock()['world_second']}")
    second = session.clock()["world_second"]
    start = len(session.game.state.events)
    models._request(role, role, second, work)
    pending = models.tasks[role]
    wait([pending.future], timeout=session.scenario.model_timeout + 1)
    models.last_second = second
    models.poll()
    events = session.game.state.events[start:]
    return {"role": role, "second": second, "input": work, "results": [
        {"id": e.id, "kind": e.kind, "data": e.data} for e in events if e.kind in
        {"model.audit", "model.role_settled", "project.issue", "project.approved", "project.review_deferred", "story.recorded"}
    ]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.db.exists():
        raise FileExistsError(args.db)
    args.db.parent.mkdir(parents=True, exist_ok=True)
    turns = []
    with closing(Session(Scenario.from_package(world_path("three_banners"), scoring="valley"), args.db)) as session:
        stage(session)
        with closing(ModelCommanders(session, lambda *_: None, "remote")) as models:
            for role in ("director", "god"):
                for _ in range(3):
                    # Only the requested role is remote on this turn.
                    turns.append(request(session, models, role))
                    if session.game.state.projects["ridge"].state == {"director": "issue", "god": "approved"}[role]:
                        break
                    session.advance(session.scenario.replanning_seconds)
                else:
                    raise RuntimeError(f"Unresolved {role} decision")
            runner = Competition(session)
            while not session.clock()["intermission"]:
                runner.advance(12)
            turns.append(request(session, models, "story"))
        notes = [{"sources": data["sources"], "public_kinds": [session.game.event(r).kind for r in data["sources"]]}
                 for data in session.game.state.notes.values()]
    result = {"setup": "scripted genuine blockade, rules factions", "turns": turns,
              "published_sources": notes, "replay": Replay.read(args.db).verify()}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    accepted = {t["role"] for t in turns if any(e["kind"] == "model.audit" and e["data"]["result"] == "accepted"
                                                for e in t["results"])}
    story = turns[-1]
    written = {e["id"] for e in story["results"] if e["kind"] == "story.recorded"
               and e["data"]["sources"][-1] == story["input"]["fact"]["id"]}
    linked = any(e["kind"] == "model.role_settled" and e["data"]["role"] == "story"
                 and e["data"]["evidence"] in written for e in story["results"])
    print(json.dumps({"roles": sorted(accepted), "story_receipts": sorted(written), "replay": result["replay"]}))
    if len(accepted) != 3 or not linked:
        raise SystemExit("Expected accepted reviews and grounded story")


if __name__ == "__main__":
    main()

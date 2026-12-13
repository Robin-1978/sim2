"""Check repeated honors in local campaigns or independent saved valley runs."""

import argparse
import json
from collections import Counter
from contextlib import closing
from pathlib import Path

from sim2.bridge.rts.balance import trial_scenario
from sim2.bridge.rts.competition import Competition
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.world.rts.scenario import Scenario
from worlds import world_path


def edition_report(books: list[dict]) -> dict:
    """Cross-check the winning ledger, keeping full-edition ties and single honors separate."""
    wins = Counter()
    evidence = []
    for book in books:
        owner = book["honors"]["works"]
        if owner:
            versions = [row for row in book["works_result"]["versions"] if row["steward"] == owner
                        and set(row["beneficiaries"]) == set(book["standings"]) - {owner}
                        and all(n > 0 for n in row["beneficiaries"].values())]
            if not versions:
                raise ValueError(f"Season {book['season']} lacks two independent beneficiaries on one signature")
            wins[owner] += 1
            evidence.append({"season": book["season"], "versions": versions})
    consecutive = sorted({a["honors"]["works"] for a, b in zip(books, books[1:])
                          if a["honors"]["works"] and a["honors"]["works"] == b["honors"]["works"]})
    winners = books[-1]["campaign"]
    repeat = [side for side in winners if wins[side] >= 2]
    sole = repeat[0] if len(winners) == 1 and repeat else ""
    # Missing evidence in a partial ledger cannot establish a zero-delivery win.
    unaided = bool(sole and all(b["standings"][sole].get("delivered") == 0 for b in books))
    return {"honors": [b["honors"] for b in books], "winners": winners, "works_evidence": evidence,
            "consecutive_works": consecutive,
            "repeat_works_champions": repeat, "sole_works_champion": sole,
            "zero_delivery_works_champion": sole if unaided else ""}


def saved_report(db: Path) -> dict:
    replay = Replay.read(db)
    verification = replay.verify()
    state = replay.saved
    if not verification["verified"] or not replay.scenario.valley:
        raise ValueError(f"Expected a verified valley recording in {db}")
    length = replay.scenario.campaign_seasons
    editions = [edition_report(state.books[i:i + length]) for i in range(0, len(state.books) - length + 1, length)]
    audits = Counter(e.data["result"] for e in state.events if e.kind == "model.audit")
    sources = Counter("mandate" if e.data["command"].startswith("mandate:") else e.data["source"]
                      for e in state.events if e.kind == "command.accepted")
    return {"file": db.name, "scenario": replay.scenario.title, "seed": replay.scenario.seed,
            "editions": editions, "unsettled": not state.intermission,
            "extra_seasons": len(state.books) % length, "verified": verification,
            "audits": audits, "accepted_by_source": sources}


def evaluate(scenario: Scenario, editions: int = 2) -> dict:
    if editions < 1 or not scenario.valley:
        raise ValueError("Expected a valley scenario and a positive edition count")
    with closing(Session(scenario, None)) as session:
        runner = Competition(session, local_innovation=True)
        results = []
        for _ in range(editions):
            books = [runner.complete_season() for _ in range(scenario.campaign_seasons)]
            session.game.materials.validate()
            results.append(edition_report(books))
        shared = [dict(second=e.second, **e.data) for e in session.game.state.events if e.kind == "works.cooperation"]
        return {"editions": results, "joint": shared, "seed": scenario.seed,
                "policies": {side: data.policy for side, data in scenario.factions.items()}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", default="three_banners")
    parser.add_argument("--editions", type=int, default=2)
    parser.add_argument("--trial", type=int, help="Use the balance harness's indexed policy and market variation")
    parser.add_argument("--replay", type=Path, nargs="+", help="Audit existing saves instead of simulating")
    args = parser.parse_args()
    if args.replay:
        if len({p.resolve() for p in args.replay}) != len(args.replay):
            parser.error("Duplicate recording")
        print(json.dumps([saved_report(p) for p in args.replay], ensure_ascii=False))
        raise SystemExit
    config = Scenario.from_package(world_path(args.world), scoring="valley")
    if args.trial is not None:
        config = trial_scenario(config, args.trial, "base")
    print(json.dumps(evaluate(config, args.editions), ensure_ascii=False))

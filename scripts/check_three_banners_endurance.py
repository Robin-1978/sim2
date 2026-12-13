"""Measure repeated honors with autonomous local commanders, including joint work."""

import argparse
import json
from contextlib import closing

from sim2.bridge.rts.balance import trial_scenario
from sim2.bridge.rts.competition import Competition
from sim2.platform.rts.service import Session
from sim2.world.rts.scenario import Scenario
from worlds import world_path


def evaluate(scenario: Scenario, editions: int = 2) -> dict:
    if editions < 1 or not scenario.valley:
        raise ValueError("Expected a valley scenario and a positive edition count")
    with closing(Session(scenario, None)) as session:
        runner = Competition(session, local_innovation=True)
        results = []
        for _ in range(editions):
            books = [runner.complete_season() for _ in range(scenario.campaign_seasons)]
            session.game.materials.validate()
            results.append({"honors": [b["honors"] for b in books], "winners": books[-1]["campaign"]})
        shared = [dict(second=e.second, **e.data) for e in session.game.state.events if e.kind == "works.cooperation"]
        return {"editions": results, "joint": shared, "seed": scenario.seed,
                "policies": {side: data.policy for side, data in scenario.factions.items()}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", default="three_banners")
    parser.add_argument("--editions", type=int, default=2)
    parser.add_argument("--trial", type=int, help="Use the balance harness's indexed policy and market variation")
    args = parser.parse_args()
    config = Scenario.from_package(world_path(args.world), scoring="valley")
    if args.trial is not None:
        config = trial_scenario(config, args.trial, "base")
    print(json.dumps(evaluate(config, args.editions), ensure_ascii=False))

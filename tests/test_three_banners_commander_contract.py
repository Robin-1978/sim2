from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json

import pytest

from sim2.agents.engine import AgentEngine
from sim2.bridge.rts.models import ModelCommanders
from sim2.bridge.rts.rules import RulesCommander
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.world.rts.scenario import Scenario
from worlds import world_path


@pytest.mark.parametrize("override", [False, True])
def test_selected_faction_behavior_uses_the_shared_engine_and_model_audit(tmp_path, override):
    side = "mabang"
    scenario = Scenario.from_package(world_path("three_banners_tea_pass"), scoring="valley")
    save = tmp_path / "commander.sqlite"
    with closing(Session(scenario, save)) as session, ThreadPoolExecutor(1) as pool:
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options, model.pool = session, RulesCommander(), pool
        model.tasks, model.last, model.last_epoch, model.failures = {}, {}, {}, {}
        epoch = session.set_controller(side, "agent")
        context = model._input(session.view(side))
        examples = context["available_command_examples"]
        assert len({draft["object_id"] for draft in examples}) >= 2
        # Override one suggested unit, leaving the group's other jobs intact.
        wagon = side + ":wagon:1"
        assert any(d["object_id"] == wagon and d["action"] == "claim" for d in examples)
        manual = [{"action": "move", "object_id": wagon, "parameters": {"target": "F"}}] if override else []

        class Provider:
            def complete_json(self, *, system, context, **kwargs):
                snapshot = json.loads(context.split("<world_state>")[1].split("</world_state>")[0])
                assert all(unit["faction"] == side for unit in snapshot["units"])
                assert "behavior_choice" in context.split("<decision>")[1]
                return {"goal": "保住粮路", "alternative": "渡口争夺时改道",
                        "behavior_choice": "执行本轮建议", "commands": manual,
                        "_usage": {"prompt_tokens": 1000, "completion_tokens": 20,
                                   "prompt_tokens_details": {"cached_tokens": 256}}}

        model._engine = lambda role: AgentEngine(Provider())
        model._request(side, "commander", 0, context, faction=side, epoch=epoch)
        model._complete(side, model.tasks[side])
        plan = session.view(side)["plan"]
        assert plan["bt"] == "common.action_sequence"
        assert plan["behavior_choice"] == "执行本轮建议"
        session.set_clock(False)
        session.advance(1)
        accepted = [e.data for e in session.game.state.events if e.kind == "command.accepted"]
        own = {row["object"]: row["action"] for row in accepted if row["source"] == "agent"}
        assert own[wagon] == ("move" if override else "claim")
        assert any(own.get(d["object_id"]) == d["action"] for d in examples if d["object_id"] != wagon)
        assert not [e for e in session.game.state.events if e.kind == "command.rejected"]
        metrics = session.store.repositories.llm.llm_cache_metrics()
        assert metrics["cached_tokens"] == 256 and metrics["prompt_tokens"] == 1000
        assert metrics["context_metrics_calls"] == 1
    assert Replay.read(save).verify()["verified"]


def test_replanning_preserves_guard_march_and_allows_a_different_post():
    from concurrent.futures import Future
    from sim2.bridge.rts.models import Planning

    scenario = Scenario.from_package(world_path("three_banners_tea_pass"), scoring="valley")
    with closing(Session(scenario, None)) as session:
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()
        side = "mabang"
        epoch = session.set_controller(side, "agent")
        session.set_clock(False)
        def send(target):
            second = session.clock()["world_second"]
            pending = Planning("commander", side, second, epoch, 0, model._input(session.view(side)), Future())
            return model._commands(pending, [{"action": "guard", "object_id": "mabang:guard:1",
                                               "parameters": {"target": target}}])
        first, skipped = send("F")
        assert len(first) == 1 and not skipped
        session.submit_plan(side, 0, epoch, {"goal": "守渡"}, first)
        session.advance(2)
        assert send("F")[1][0]["reason"] == "post_already_assigned"
        assert len(send("W")[0]) == 1
        session.advance(100)
        assert session.game.state.squads["mabang:guard:1"].node == "F"
        assert send("F")[1][0]["reason"] == "post_already_assigned"


def test_briefing_uses_only_observed_contests_and_own_blocked_jobs(tmp_path):
    from sim2.bridge.rts.openings import create_opening

    package = world_path("three_banners_tea_pass")
    save = tmp_path / "situation.sqlite"
    create_opening(package, "east_detour", save, scoring="valley")
    with closing(Session(Scenario.from_package(package, scoring="valley"), save)) as session:
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()
        view = session.view("mabang")
        context = model._input(view)
        assert context["task_briefing"]["visible_contests"]["F"] == {"mabang": 1, "lantern": 1}
        blocked = {u["unit"]: u for u in context["task_briefing"]["blocked_units"]}
        assert blocked["mabang:wagon:1"]["reason"] == "gate_contested"
        assert blocked["mabang:wagon:1"]["order"] == "order:1"
        assert context["task_briefing"]["season_seconds_left"] == view["season_end"] - view["world_second"]
        assert all(row["unit"].startswith("mabang:") for row in blocked.values())
        assert set(context["task_briefing"]["visible_contests"]) <= set(view["visible_nodes"])

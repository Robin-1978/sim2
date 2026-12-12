from contextlib import closing

import pytest
from pydantic import ValidationError
from worlds import world_path

from sim2.api.authoring import AuthoringService
from sim2.bridge.rts.competition import Competition
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command
from sim2.world.rts.camp import CampProgram
from sim2.world.rts.scenario import Scenario


PACKAGE = world_path("three_banners_tea_pass")
WORKER = "mabang:worker:1"


@pytest.mark.parametrize(("edited", "resource", "target"), [(False, "grain", 10), (True, "wood", 6)])
def test_editor_to_rules_to_production_and_replay(tmp_path, edited, resource, target):
    author = AuthoringService()
    template = author.open_package(PACKAGE, trusted=True)["template"]
    program = template["scenario"]["camp_orders"]
    if edited:
        program["actions"]["spring_timber"] = {
            "label": "春季备木", "primitive": "collect", "resource": "wood", "until_stock": target,
        }
        program["behavior_trees"]["idle"].insert(0, {"when": "camp.wood < 6", "action": "spring_timber"})
    exported = author.export(template)
    assert exported["status"] == "passed"
    for name, content in exported["files"].items():
        (tmp_path / name).write_text(content, encoding="utf-8")
    scenario = Scenario.from_package(tmp_path, scoring="freight")
    path = tmp_path / "play.sqlite"
    with closing(Session(scenario, path)) as session:
        view = session.view("mabang")
        orders = view["units"][WORKER]["camp_orders"]
        selected = orders["recommendations"]["idle"]
        assert selected == ("spring_timber" if edited else "provision")
        choice = next(item for item in orders["choices"] if item["id"] == selected)
        assert choice["parameters"] == {"target": "M", "resource": resource, "repeat": True, "until_stock": target}
        session.set_clock(False)
        Competition(session).use_rules("mabang", view)
        session.advance(1)
        worker = session.view("mabang")["units"][WORKER]
        job = worker["job"]
        assert job["kind"] == "collect" and job["details"]["resource"] == resource
        cycle = scenario.production_time(resource)
        assert job["finish"] == 1 + cycle
        receipt = session.view("mabang")["receipts"][job["command_id"]]
        assert receipt["status"] == "accepted"
        session.advance(cycle - 1)
        before_batch = session.view("mabang")["stocks"]["M"][resource]
        session.advance(1)
        produced = [event for event in session.game.state.events
                    if event.kind == "stock.produced" and event.data["unit"] == WORKER]
        assert [event.data["resource"] for event in produced] == [resource]
        assert session.view("mabang")["stocks"]["M"][resource] == before_batch + produced[0].data["amount"]
    assert Replay.read(path).verify()["verified"]


def test_authored_order_rechecks_eligibility_and_preserves_native_training():
    scenario = Scenario.from_package(PACKAGE, scoring="freight")
    with closing(Session(scenario, None)) as session:
        epoch = session.set_controller("mabang", "player")
        def issue(key, order, **extra):
            unit = session.view("mabang")["units"][WORKER]
            session.submit("mabang", "player", Command(command_id=key, controller_epoch=epoch,
                action="camp_order", object_id=WORKER, if_version=unit["version"],
                parameters={"order": order, **extra}))
            session.advance(1)
            return session.view("mabang")["receipts"][key]
        session.set_clock(False)
        assert "timber" not in {row["id"] for row in session.view("mabang")["units"][WORKER]["camp_orders"]["choices"]}
        assert issue("stock_already_full", "timber")["reason"] == "camp_order_unavailable"
        assert issue("wrong_mode", "reserve")["reason"] == "camp_order_unavailable"
        assert issue("typo", "ghost")["reason"] == "unknown_camp_order"
        assert issue("override", "guards", kind="worker")["status"] == "rejected"
        before = session.view("mabang")["stocks"]["M"]
        assert issue("recruit", "guards")["status"] == "accepted"
        spec = scenario.units["guard"]
        after = session.view("mabang")["stocks"]["M"]
        assert all(after[r] == before[r] - n for r, n in spec.cost.items())
        session.advance(spec.training_seconds)
        assert "mabang:guard:2" in session.view("mabang")["units"]


@pytest.mark.parametrize(("predicate", "action"), [
    ("opponent.grain > 0", "work"), ("camp.grain", "work"),
    ("camp.grain and true", "work"), ("true", "missing"),
])
def test_invalid_selector_fails_during_package_validation(predicate, action):
    with pytest.raises(ValidationError):
        CampProgram.model_validate({"actions": {"work": {"label": "备粮", "primitive": "collect",
            "until_stock": 10, "resource": "grain"}}, "behavior_trees": {"idle": [{"when": predicate, "action": action}]}})


@pytest.mark.parametrize(("action", "kind"), [("wagons", "wagon"), ("guards", "guard")])
def test_valley_convoy_policy_changes_the_second_team(action, kind):
    scenario = Scenario.from_package(PACKAGE, scoring="valley").model_dump()
    branch = scenario["camp_orders"]["behavior_trees"]["expand_convoy"][0]
    branch["action"] = action
    if kind == "guard":
        branch["when"] = "camp.committed_guards == 1 and camp.wood >= 2 and camp.grain >= 2"
    with closing(Session(Scenario.model_validate(scenario), None)) as session:
        session.set_clock(False)
        Competition(session).use_rules("mabang", session.view("mabang"))
        session.advance(1)
        job = session.view("mabang")["units"][WORKER]["job"]
        assert job["kind"] == "train" and job["target"] == kind
        orders = session.view("mabang")["units"][WORKER]["camp_orders"]
        assert orders["recommendations"]["expand_convoy"] == ""
        session.advance(session.scenario.units[kind].training_seconds)
        assert f"mabang:{kind}:2" in session.view("mabang")["units"]


def test_order_available_at_preview_can_expire_before_acceptance():
    data = Scenario.from_package(PACKAGE).model_dump()
    data["camp_orders"]["actions"]["guards"]["requires"] = "season.elapsed < 1"
    with closing(Session(Scenario.model_validate(data), None)) as session:
        view = session.view("mabang")
        worker = view["units"][WORKER]
        assert any(row["id"] == "guards" for row in worker["camp_orders"]["choices"])
        assert all("camp_orders" not in unit for unit in view["units"].values() if unit["faction"] != "mabang")
        session.submit("mabang", "rules", Command(command_id="last_second", controller_epoch=view["control"]["mabang"]["epoch"],
            action="camp_order", object_id=WORKER, if_version=worker["version"], parameters={"order": "guards"}))
        session.set_clock(False)
        session.advance(1)
        after = session.view("mabang")
        assert after["receipts"]["last_second"]["reason"] == "camp_order_unavailable"
        assert after["stocks"]["M"] == view["stocks"]["M"] and after["units"][WORKER]["job"] is None

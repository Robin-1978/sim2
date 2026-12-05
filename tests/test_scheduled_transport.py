from contextlib import closing
import json
from pathlib import Path

import pytest

from sim2.api.service import ControlService
from sim2.bootstrap.service import create_instance, validate_config
from sim2.platform.scheduled_transport import TransportConflict
from worlds import world_path


@pytest.fixture
def game(tmp_path):
    db = create_instance(world_path("borrowed_shores"), "shores", tmp_path)
    with closing(ControlService(db)) as service:
        assert service.enter_player("hero", "linekeeper", "小桥")["status"] == "accepted"
        yield service


def perform(service, actions, providers=None):
    view = service.transport_view("hero")
    for entry in actions:
        name, target = entry if isinstance(entry, tuple) else (entry, "")
        view = service.transport_command("hero", {
            "action": name, "target": target, "revision": view["state"]["revision"],
        }, providers or {})
    return view["state"]


def close_tide(service):
    while True:
        view = service.transport_view("hero")
        if "advance" not in view["commands"]:
            return view["state"]
        perform(service, ["advance"])


@pytest.mark.parametrize(("cargo", "lighting", "stock"), [
    ("medicine", True, {"medicine": 0, "timber": 4}),
    ("timber", False, {"medicine": 3, "timber": 0}),
])
def test_single_shore_runs_with_actual_cargo_and_light(game, cargo, lighting, stock):
    view = game.transport_view("hero")
    assert view["previews"][cargo]["leave"] == stock
    commands = [("commit", cargo)]
    if lighting:
        commands.append("oil")
    perform(game, commands)
    result = close_tide(game)
    assert result["stock"] == stock
    assert bool(result["flags"].get("clinic_light")) == lighting
    assert result["flags"]["bridge_status"] == "fulfilled"
    assert result["oil"] == int(not lighting)
    assert len([row for row in result["history"] if row["kind"] == "delivery"]) == 1


def test_split_delivery_timeline_reload_growth_and_seven_nights(game):
    state = perform(game, ["ask_pilot", ("commit", "timber"), "walk", "prepare"])
    assert state["minute"] == 1080
    assert (state["flags"]["bridge_sign"], state["flags"]["boat_sign"]) == (True, True)

    # At exactly 18:00 the final action commits first, then the tide locks.
    state = perform(game, ["advance", "advance"])
    assert state["flags"]["boat_loaded"]
    assert state["delivered"] == {"medicine": 0, "timber": 4}
    perform(game, ["receive", "return"])
    state = close_tide(game)
    assert state["stock"] == {"medicine": 2, "timber": 0}
    assert state["crossings"] == 1 and state["oil"] == 0
    assert state["flags"]["bridge_status"] == state["flags"]["boat_status"] == "fulfilled"

    with closing(ControlService(Path(game.platform.store.db_path))) as reopened:
        assert reopened.transport_view("hero")["state"] == state

    perform(game, ["repair", "next"])
    close_tide(game)
    result = perform(game, ["review", "inspect", "next", "ask_pilot", "ask_apprentice", ("commit", "timber"), "prepare"])
    assert result["berth"] == "open"
    assert result["flags"]["apprentice"] == "accept"
    state = close_tide(game)
    assert state["berth_uses"] == 1
    assert state["crossings"] == 2
    assert {event["role"] for event in state["history"]} >= {"director", "god", "story", "agent_decision", "agent_reflection"}

    for _ in range(3):
        perform(game, ["next"])
        close_tide(game)
    perform(game, ["next"])
    close_tide(game)
    result = perform(game, ["next"])
    assert result["finished"] and result["independent_sailings"] == 1
    assert not game.transport_view("hero")["commands"]


def test_llm_counteroffer_changes_return_and_failed_commitment(game):
    class Pilot:
        def complete_json(self, *, system, context):
            turn = json.loads(context)
            assert "one_way" in turn["options"] and "goal" in turn
            return {"choice": "one_way", "_usage": {"prompt_tokens": 100, "completion_tokens": 8}}

    perform(game, ["ask_pilot"], {"agent_decision": Pilot()})
    assert "只接单程" in game.transport_view("hero")["previews"]["timber"]["reasons"][0]
    perform(game, [("commit", "timber"), "walk", "prepare", "advance", "advance", "receive"])
    assert "return" not in game.transport_view("hero")["commands"]
    assert close_tide(game)["flags"]["bridge_status"] == "failed"


@pytest.mark.parametrize("delegated", [False, True])
def test_bridge_keeper_sees_who_pledges_to_close(game, delegated):
    class Keeper:
        def complete_json(self, *, system, context):
            facts = json.loads(context)["facts"]
            assert facts["closing_commitment"] == {
                "actor": "relief" if delegated else "hero",
                "player_pledges_sign": not delegated,
                "due": game.transport_view("hero")["close"],
            }
            return {"choice": "accept"}

    if delegated:
        perform(game, ["ask_relief"])
    result = perform(game, [("commit", "medicine")], {"agent_decision": Keeper()})
    assert result["flags"]["bridge_status"] == "promised"
    assert result["flags"]["bridge_sign"] == (not delegated)


def test_read_only_preview_stale_submission_and_invalid_model_answer(game):
    first = game.transport_view("hero")
    assert game.transport_view("hero") == first

    class BadReply:
        def complete_json(self, **kwargs):
            return {"choice": "造一艘新船"}

    with pytest.raises(TransportConflict):
        perform(game, ["ask_pilot"], {"agent_decision": BadReply()})
    assert game.transport_view("hero") == first
    perform(game, [("commit", "medicine")])
    with pytest.raises(TransportConflict):
        game.transport_command("hero", {"action": "oil", "revision": 0}, {})
    assert game.transport_view("hero")["state"]["oil"] == 1


def test_bundled_world_validates():
    result = validate_config(world_path("borrowed_shores"))
    assert result["valid"], result["errors"]


def test_approved_reschedule_releases_oil_and_original_shipment(game):
    perform(game, [("commit", "medicine"), "oil"])
    state = perform(game, [("reschedule", "timber")])
    assert state["oil"] == 1
    assert state["flags"]["bridge"] == "timber"
    assert close_tide(game)["stock"] == {"medicine": 3, "timber": 0}


def test_invalid_transport_configuration_rejected_before_launch():
    from sim2.world.transport_config import transport_errors

    path = world_path("borrowed_shores") / "setting.yaml"
    import yaml
    data = yaml.safe_load(path.read_text())["scheduled_transport"]
    data["time"]["lock"] = data["time"]["close"] + 1
    data["roles"]["pilot"] = "unknown"
    data["places"]["quay"]["point"] = [107, 20]
    errors = transport_errors(data, {"quay", "yard", "clinic", "steps"}, set(data["people"]))
    assert len(errors) == 3


def test_milestones_name_the_effect_and_warn_when_a_player_can_still_act(game):
    initial = game.transport_view("hero")
    assert initial["next_milestone"] == {"stage": "lock", "minute": 1080, "warning": "unplanned"}
    perform(game, ["ask_pilot", ("commit", "timber"), "walk", "prepare"])
    assert game.transport_view("hero")["next_milestone"]["warning"] == ""
    perform(game, ["advance", "advance"])
    assert game.transport_view("hero")["next_milestone"]["warning"] == "receive"
    perform(game, ["receive"])
    assert game.transport_view("hero")["next_milestone"]["warning"] == "return"
    perform(game, ["return", "advance"])
    assert game.transport_view("hero")["next_milestone"] is None


def test_second_night_can_offer_a_public_berth_before_any_boat_has_crossed(game):
    perform(game, [("commit", "timber")])
    close_tide(game)
    perform(game, ["next"])
    opening = game.transport_view("hero")
    assert opening["state"]["crossings"] == 0
    assert {"council_berth", "council_clinic"} <= opening["commands"].keys()
    state = perform(game, ["council_berth", "inspect", "council_dispatch"])
    assert state["oil"] == opening["state"]["oil"] - 1
    assert state["berth"] == "open"
    assert "council_clinic" not in game.transport_view("hero")["commands"]
    close = close_tide(game)
    assert close["berth_uses"] == 1 and close["delivered"]["medicine"] == 1
    history = [row for row in close["history"] if row["night"] == 2]
    assert {"director", "god", "story"} <= {row["role"] for row in history}
    assert [row["via"] for row in history if row["kind"] == "delivery"] == ["berth"]


def test_second_night_clinic_funding_uses_the_previous_delivery(game):
    perform(game, [("commit", "medicine")])
    close_tide(game)
    perform(game, ["next"])
    state = perform(game, ["council_clinic"])
    assert state["flags"]["night_clinic"]
    assert state["stock"]["medicine"] == 0 and state["delivered"]["medicine"] == 3
    assert state["history"][-1]["kind"] == "clinic_lit"
    assert "council_berth" not in game.transport_view("hero")["commands"]
    perform(game, [("commit", "timber")])
    assert close_tide(game)["delivered"]["timber"] == 4


def campaign_data(service):
    return service.platform.store.repositories.metadata.get("scheduled_transport:hero")["campaign"]


@pytest.mark.parametrize("goal", ["company", "charter", "service", "idle"])
def test_campaign_world_develops_and_settles_three_distinct_careers(game, goal):
    perform(game, ["season_enter"])
    if goal != "idle":
        perform(game, [("season_path", goal)])
    opening = sum(campaign_data(game)["cash"].values())
    for tide in range(8):
        orders = []
        if goal == "company":
            orders.append(("season_plan", "hire/clinic"))
        elif goal == "service" and tide == 0:
            orders.append(("season_plan", "guarantee/clinic"))
        elif goal == "charter" and tide == 1:
            orders.append(("season_plan", "fund/common"))
        perform(game, [*orders, "season_step"])
    d = campaign_data(game)
    result, = d["seasons"]
    assert result["won"] == (goal != "idle")
    assert sum(d["cash"].values()) == opening and min(d["cash"].values()) >= 0
    if goal == "idle":
        assert not any(result["goals"].values())
        assert d["signals"]["lessons"] and d["projects"]["commons"]["uses"]
        assert d["projects"]["cooperative"]["uses"] and len(d["crews"]) > 2
    if goal == "company":
        assert d["cash"]["@player"] > 32 and result["renewals"] and result["delegated"]
    receipts = game.transport_view("hero")["state"]["history"]
    assert all(r["source_event_ids"] for r in receipts if r["kind"] in {
        "campaign_agenda", "campaign_proposal", "campaign_adopt", "campaign_chapter", "campaign_use"
    })
    with closing(ControlService(Path(game.platform.store.db_path))) as reopened:
        assert campaign_data(reopened) == d
        assert "fair" in reopened.transport_view("hero")["campaign"]["ports"]
        perform(reopened, ["season_watch"])
        assert campaign_data(reopened)["season"] == 3
        assert sum(campaign_data(reopened)["cash"].values()) == opening


def test_campaign_same_seed_guarantee_changes_partner_and_next_order(game, tmp_path):
    perform(game, ["season_enter"])
    other_db = create_instance(world_path("borrowed_shores"), "comparison", tmp_path)
    with closing(ControlService(other_db)) as comparison:
        comparison.enter_player("hero", "linekeeper", "小桥")
        perform(comparison, ["season_enter", "season_step", "season_step"])
        normal = campaign_data(comparison)["markets"]["clinic"]
    state = perform(game, [("season_plan", "guarantee/clinic"), "season_step", "season_step"])
    changed = campaign_data(game)["markets"]["clinic"]
    assert normal["holder"] != changed["holder"] and normal["trust"] != changed["trust"]
    assert state["campaign_active"]
    assert "campaign" not in state
    perform(game, ["season_leave", "season_enter"])
    assert campaign_data(game)["elapsed"] == 2


def test_campaign_evidence_petition_and_no_double_compensation(game):
    state = perform(game, ["season_enter", "season_step"])
    shortage = next(r for r in state["history"] if r["kind"] == "campaign_shortage")
    key = shortage["market"]
    state = perform(game, [("season_plan", "appeal/" + key), "season_step"])
    ruling = next(r for r in state["history"] if r["kind"] == "campaign_ruling")
    assert ruling["source_event_ids"] == [shortage["id"]]
    assert next(r for r in state["history"] if r["kind"] == "campaign_trade" and r["turn"] == 2)["market"] == key
    with pytest.raises(TransportConflict):
        perform(game, [("season_plan", "compensate/" + key)])
    with pytest.raises(TransportConflict):
        perform(game, [("season_plan", "source/fake")])


def test_campaign_provider_can_originate_and_rejection_rolls_back(game):
    class Model:
        def complete_json(self, *, system, context):
            packet = json.loads(context)
            choices = packet["options"]
            if packet["task"] == "season_agenda" and "initiative" in choices:
                return {"choice": "initiative", "text": "谁愿意教会作坊里的临工？"}
            if packet["task"] == "design_institution":
                return {"choice": "teach", "text": "成立作坊工余讲习会"}
            return {"choice": choices[0]}

    roles = {role: Model() for role in ("agent_decision", "director", "god", "story", "agent_reflection")}
    perform(game, ["season_enter"])
    original = game.transport_view("hero")
    with pytest.raises(TransportConflict):
        perform(game, ["season_step"], {"agent_decision": Model()})
    assert game.transport_view("hero") == original
    result = perform(game, ["season_step", "season_step"], roles)
    initiative = next(p for p in game.transport_view("hero")["campaign"]["projects"] if p["id"].startswith("initiative-"))
    assert initiative["title"] == "谁愿意教会作坊里的临工？"
    assert initiative["status"] == "adopted" and initiative["uses"] >= 1
    assert any(r["role"] == "story" and r["source_mode"] == "provider" for r in result["history"])


def test_world_clock_runs_campaign_before_any_captain_and_resumes_after_leaving(tmp_path):
    from sim2.simulation.runner import SimulationRunner

    db = create_instance(world_path("borrowed_shores"), "unguided", tmp_path)
    with closing(ControlService(db)) as service:
        runner = SimulationRunner(service.platform, {})
        report = runner.run(120, require_running=False)
        repo = service.platform.store.repositories
        assert report.end_minute == 120
        unclaimed = repo.metadata.get("campaign_before_arrival")
        assert unclaimed["campaign"]["elapsed"] == 2
        assert unclaimed["campaign"]["signals"]["deliveries"] > 0
        service.enter_player("hero", "linekeeper", "小桥")
        state = perform(service, ["season_enter", "season_leave"])
        assert any(r["kind"] == "campaign_trade" for r in state["history"])
        assert campaign_data(service)["elapsed"] == 2
        SimulationRunner(service.platform, {}).run(60, require_running=False)
        assert campaign_data(service)["elapsed"] == 3
        assert not service.transport_view("hero")["campaign"]
        assert repo.metadata.get("campaign_clock")["owner"] == "hero"


@pytest.mark.parametrize("plan", ["detour", "source"])
def test_campaign_alternative_delivery_pays_for_capacity_and_evidence(game, plan):
    result = perform(game, ["season_enter", ("season_plan", plan + "/workshop"), "season_step"])
    delivery = next(r for r in result["history"] if r["kind"] == "campaign_trade" and r["market"] == "workshop")
    assert delivery["route"] == plan
    assert (delivery["seller"] != "keeper") == (plan == "source")
    assert sum(campaign_data(game)["cash"].values()) == 752


def test_campaign_scarcity_leads_to_restoration_with_public_evidence(game):
    perform(game, ["season_enter", "season_watch", "season_watch", "season_watch"])
    c = campaign_data(game)
    assert c["signals"]["depletion"] > 0
    assert c["projects"]["stewardship"]["uses"] > 0
    assert c["projects"]["commons"]["uses"] > 0
    events = game.transport_view("hero")["state"]["history"]
    agenda = next(r for r in events if r["kind"] == "campaign_agenda" and r["project"] == "stewardship")
    assert any(r["id"] in agenda["source_event_ids"] and r["kind"] == "campaign_depletion" for r in events)
    assert any(r["kind"] == "campaign_counteroffer" and r["season"] > 1 for r in events)


def test_god_waits_for_existing_solutions_and_director_revisits(game):
    class CautiousGod:
        def complete_json(self, *, system, context):
            packet = json.loads(context)
            choice = packet["options"][0]
            if packet["task"] == "season_institution":
                choice = "observe"
            return {"choice": choice}

    model = CautiousGod()
    roles = {k: model for k in ("agent_decision", "director", "god", "story", "agent_reflection")}
    perform(game, ["season_enter", "season_step"], roles)
    assert campaign_data(game)["projects"]["common"]["status"] == "observing"
    result = perform(game, ["season_step"] * 3)
    assert campaign_data(game)["projects"]["common"]["status"] == "proposed"
    assert sum(r["kind"] == "campaign_agenda" and r["project"] == "common" for r in result["history"]) == 1


def test_tide_receipt_distinguishes_a_selected_plan_from_a_completed_trade(game):
    class SelectOtherCarrier:
        def complete_json(self, *, system, context):
            packet = json.loads(context)
            if packet["task"] == "award_contract":
                return {"choice": next(option for option in packet["options"] if option not in {"@player", "defer"})}
            return {"choice": packet["options"][0]}

    model = SelectOtherCarrier()
    roles = {role: model for role in ("agent_decision", "director", "god", "story")}
    perform(game, ["season_enter", ("season_plan", "hire/clinic")])
    assert game.transport_view("hero")["campaign"]["plan"] == "hire"
    result = perform(game, ["season_step"], roles)
    report = result["history"][-1]
    assert report["kind"] == "campaign_tide_result"
    assert (report["settled_season"], report["settled_turn"]) == (1, 1)
    assert (report["plan"], report["target"]) == ("hire", "clinic")
    assert report["opening_cash"] == report["closing_cash"] == 32
    trade = next(r for r in result["history"] if r["kind"] == "campaign_trade")
    assert trade["carrier"] != "@player"
    assert report["feedback"] == "你的报价未成交。" + trade["text"]
    assert trade["id"] in report["source_event_ids"]
    assert not game.transport_view("hero")["campaign"]["plan"]


def test_failed_automatic_tide_recovers_once_at_same_boundary(tmp_path):
    from sim2.simulation.runner import SimulationRunner

    class Unusable:
        def complete_json(self, **kwargs):
            return {"choice": "outside allowed options"}

    db = create_instance(world_path("borrowed_shores"), "recover", tmp_path)
    with closing(ControlService(db)) as service:
        repo = service.platform.store.repositories
        with service.platform.store.transaction():
            repo.metadata.set("world_minute", 59)
        report = SimulationRunner(service.platform, {"agent_decision": Unusable()}).run(1, require_running=False)
        assert report.stop_reason == "campaign_tide_pending"
        assert not repo.metadata.get("campaign_before_arrival")
        recovered = SimulationRunner(service.platform, {}).run(2, require_running=False)
        assert recovered.end_minute == 62 and not recovered.stop_reason
        before = repo.metadata.get("campaign_before_arrival")
        assert before["campaign"]["elapsed"] == 1
        assert len([r for r in before["history"] if r["kind"] == "campaign_trade"]) == 1


def test_campaign_world_clock_routes_all_roles_without_generic_evolution(game):
    from sim2.simulation.runner import SimulationRunner

    class FirstChoice:
        def __init__(self):
            self.tasks = []

        def complete_json(self, *, system, context):
            packet = json.loads(context)
            self.tasks.append(packet["task"])
            return {"choice": packet["options"][0]}

    providers = {role: FirstChoice() for role in ("agent_decision", "agent_reflection", "director", "god", "story")}
    runner = SimulationRunner(game.platform, providers)
    assert "director" not in runner.providers
    report = runner.run(240, require_running=False)
    assert report.end_minute == 240 and not report.stop_reason
    assert "season_agenda" in providers["director"].tasks
    assert "season_institution" in providers["god"].tasks
    assert "award_contract" in providers["agent_decision"].tasks
    assert "remember_practice" in providers["agent_reflection"].tasks
    assert "season_chapter" in providers["story"].tasks
    rows = game.platform.store.connection.execute("SELECT task_type FROM llm_call").fetchall()
    assert rows and all(row["task_type"].startswith("transport_") for row in rows)


def test_director_agenda_cites_each_current_shortage(game):
    class RefuseContracts:
        def complete_json(self, *, system, context):
            packet = json.loads(context)
            return {"choice": "defer" if packet["task"] == "award_contract" else packet["options"][0]}

    model = RefuseContracts()
    roles = {role: model for role in ("agent_decision", "director", "god", "story")}
    state = perform(game, ["season_enter", "season_step"], roles)
    shortages = {r["id"] for r in state["history"] if r["kind"] == "campaign_shortage"}
    agenda = next(r for r in state["history"] if r["kind"] == "campaign_agenda")
    assert len(shortages) == 2
    assert set(agenda["source_event_ids"]) == shortages


def test_personal_ambition_requires_experience_then_actual_adoption(game):
    result = perform(game, ["season_enter", "season_watch", "season_watch", "season_watch"])
    events = result["history"]
    first = next(r for r in events if r["kind"] == "campaign_ambition" and r["project"] == "calling-apprentice-0")
    assert first["actor"] == "apprentice" and first["source_event_ids"]
    later = next(r for r in events if r["kind"] == "campaign_ambition" and r["project"] == "calling-apprentice-1")
    assert any(r["kind"] == "campaign_use" and r["project"] == first["project"]
               and first["id"] < r["id"] < later["id"] for r in events)

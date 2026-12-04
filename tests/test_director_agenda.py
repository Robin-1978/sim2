from contextlib import closing
import json

import pytest

from sim2.bootstrap.service import create_instance
from sim2.platform.director_agenda import DirectorAgenda
from sim2.platform.runtime import Platform
from worlds import world_path


@pytest.fixture
def saved_agenda(tmp_path):
    path = create_instance(world_path("gate_town"), "agenda", tmp_path)
    with closing(Platform(path)) as platform:
        repo = platform.store.repositories
        with platform.store.transaction():
            evolution = repo.metadata.get("evolution")
            config = evolution.get("evolution", evolution)["director"]
            config.update(autonomous_agenda=True, agenda_max_active=8, cadence_minutes=1, window_minutes=30)
            repo.metadata.set("evolution", evolution)
            repo.metadata.set("world_minute", 1)
        yield platform, DirectorAgenda(platform), config


def receipt(platform, event, place, minute=1, **payload):
    with platform.store.transaction():
        platform.store.repositories.metadata.set("world_minute", minute)
        return platform.store.repositories.events.append_event(event, "innkeeper", minute, {
            "location_id": place, **payload,
        })


class Director:
    def __init__(self, changes):
        self.changes = changes
        self.briefing = {}

    def complete_json(self, *, system, context):
        self.briefing = json.loads(context)
        assert "thermal_adoption" not in context
        assert "Select one of these open gaps" not in system
        return {"changes": self.changes}


def proposal(source, question, place, event, **extra):
    return {"op": "open", "question": question, "reason": "The recent outcome warrants a follow-up.",
            "evidence_ids": [source], "subjects": [place],
            "observe": [{"label": "Actual result", "event": event, "match": {
                "location_id": place, **({"behavior_id": "carry_herbs"} if event.startswith("behavior.") else {}),
            }}],
            **extra}


def confirm(platform, agenda, issue_id, ids, minute):
    current = agenda.state()["issues"][issue_id]
    answer = platform.plan_structure_with_provider(Director([{
        "op": "resolve", "id": issue_id, "version": current["version"], "receipt_ids": ids,
        "outcome_kind": current.get("outcome_kind") or "other", "coverage": "complete",
        "reason": "These receipts answer the issue.",
    }]), minute)
    assert answer["status"] == "response", answer


def test_parallel_issues_recover_and_only_count_bound_public_receipts(saved_agenda):
    platform, agenda, config = saved_agenda
    order = receipt(platform, "town.thermal_ordered", "south_inn")
    shortage = receipt(platform, "town.shortage", "river_kitchen")
    receipt(platform, "town.public_tea_sale", "south_inn", paid=40)
    secret = receipt(platform, "town.shortage", "river_kitchen", audience=["innkeeper"])
    director = Director([
        proposal(order, "Will the inn have a paying tea customer?", "south_inn", "town.public_tea_sale"),
        proposal(shortage, "Will the kitchen restore supplies?", "river_kitchen", "behavior.completed"),
    ])
    opened = platform.plan_structure_with_provider(director, 1)["agenda_opened"]
    assert len(opened) == 2
    assert secret not in {row["event_id"] for row in director.briefing["events"]}
    assert all(x["status"] == "observing" for x in agenda.state()["issues"].values())

    receipt(platform, "town.public_tea_sale", "river_kitchen", 2)
    receipt(platform, "town.public_tea_sale", "south_inn", 2, audience=["innkeeper"])
    platform.plan_structure(2)
    assert agenda.state()["issues"][opened[0]]["status"] == "observing"
    tea = receipt(platform, "town.public_tea_sale", "south_inn", 3, paid=40)
    with closing(Platform(platform.store.db_path)) as restored:
        restored.plan_structure(3)
        restored.plan_structure(3)
        resumed = DirectorAgenda(restored)
        confirm(restored, resumed, opened[0], [tea], 3)
        issues = resumed.state()["issues"]
        assert issues[opened[0]]["receipt_ids"] == [tea]
        assert issues[opened[1]]["status"] == "observing"
        assert len(restored.store.repositories.events.recent_events_by_types(["director.issue.resolved"])) == 1


def test_stale_edit_does_not_partially_change_agenda(saved_agenda):
    platform, agenda, _ = saved_agenda
    order = receipt(platform, "town.thermal_ordered", "south_inn")
    opened, = platform.plan_structure_with_provider(
        Director([proposal(order, "Will trade begin?", "south_inn", "behavior.completed")]), 1,
    )["agenda_opened"]
    receipt(platform, "town.shortage", "river_kitchen", 2)
    answer = platform.plan_structure_with_provider(Director([
        {"op": "revise", "id": opened, "version": 1, "priority": 3, "reason": "More urgent"},
        {"op": "close", "id": opened, "version": 1, "reason": "Stale update"},
    ]), 2)
    assert answer["status"] == "invalid_response"
    assert agenda.state()["issues"][opened]["version"] == 1


def test_god_task_is_retried_without_reapplying_a_committed_proposal(saved_agenda):
    platform, agenda, _ = saved_agenda
    order = receipt(platform, "town.thermal_ordered", "south_inn")
    opened, = platform.plan_structure_with_provider(Director([
        proposal(order, "Can the inn receive its order?", "south_inn", "behavior.completed",
                 obstacle="Check whether an inn worker can collect the shipment."),
    ]), 1)["agenda_opened"]
    issue = agenda.state()["issues"][opened]
    calls = []
    def submit():
        calls.append(1)
        return {"status": "accepted", "event_id": 12}
    assert agenda.commit_god(issue["task_id"], submit)["status"] == "accepted"
    assert agenda.commit_god(issue["task_id"], submit)["status"] == "wait"
    assert calls == [1]
    assert agenda.state()["issues"][opened]["status"] == "waiting_world"


def test_story_chapters_use_the_agenda_receipt_and_previous_chapter(saved_agenda):
    platform, agenda, _ = saved_agenda
    order = receipt(platform, "town.thermal_ordered", "south_inn")
    receipt(platform, "town.public_tea_sale", "south_inn", paid=40)
    opened, = platform.plan_structure_with_provider(
        Director([proposal(order, "Will the inn earn its first tea money?", "south_inn", "town.public_tea_sale")]), 1,
    )["agenda_opened"]
    first = platform.submit_story_beat("story", {"beat": "The inn waits", "summary": "The inn is waiting for a paying tea customer."},
                                       source_event_ids=[agenda.state()["issues"][opened]["event_id"]])
    assert first["status"] == "accepted", first
    receipt(platform, "behavior.completed", "south_inn", 2, behavior_id="buy_water")
    platform.plan_structure(2)
    assert agenda.state()["issues"][opened]["status"] == "observing"
    sale = receipt(platform, "town.public_tea_sale", "south_inn", 3, paid=40)
    platform.plan_structure(3)
    confirm(platform, agenda, opened, [sale], 3)
    second = platform.submit_story_beat("story", {"beat": "A paying customer", "summary": "The inn took 40 in tea money."},
                                        source_event_ids=[agenda.state()["issues"][opened]["event_id"]])
    assert second["status"] == "accepted", second
    chapter, = platform.store.repositories.events.events_by_ids([second["event_id"]])
    assert chapter["previous_chapter_id"] == first["event_id"]
    assert chapter["evidence_ids"] == [sale]


def test_scheduler_dispatches_the_grounded_god_task_and_places_an_accessible_location(saved_agenda):
    from sim2.intents.models import BehaviorIntent
    from sim2.simulation.runner import SimulationRunner

    platform, agenda, _ = saved_agenda
    order = receipt(platform, "town.thermal_ordered", "south_inn")
    opened, = platform.plan_structure_with_provider(Director([
        proposal(order, "Can the inn collect its goods nearby?", "south_inn", "behavior.completed",
                 obstacle="Check whether the inn needs another place for order collection."),
    ]), 1)["agenda_opened"]

    class God:
        def complete_json(self, *, system, context):
            assert "whether the inn needs another place" in context
            return {"tool": "propose_entity", "entity_type": "location", "name": "驿舍货物交接处",
                    "description": "供驿舍接货的小院。", "state": {"routes": ["south_inn"], "public": True}}

    report = SimulationRunner(platform, {"god": God()}).run(1, require_running=False)
    assert report.god_sessions == 1
    issue = agenda.state()["issues"][opened]
    assert issue["status"] == "waiting_world", issue
    change, = platform.store.repositories.events.events_by_ids([issue["god_result"]["event_id"]])
    place = platform.store.repositories.entities.get_entity(change["entity_id"])
    assert "south_inn" in place["routes"]
    assert change["entity_id"] in platform.store.repositories.entities.get_entity("south_inn")["routes"]
    assert issue.get("receipt_ids") is None
    visit = platform.submit_definition_proposal("god", {
        "definition_type": "behavior", "name": "到交接处看实际通道", "assign_to": ["梁照"],
        "definition": {"nodes": [{"type": "action", "action_id": "travel_to",
                                  "parameters": {"location_id": change["entity_id"]}}]},
    })
    assert visit["status"] == "accepted", visit
    assigned, = platform.store.repositories.events.events_by_ids([visit["event_id"]])
    result = platform.submit_behavior(BehaviorIntent.from_json({"behavior_ref": assigned["definition_id"]},
                                                              actor_id="innkeeper"))
    assert result["status"] == "accepted", result
    for _ in range(8):
        platform.step()
    assert platform.store.repositories.entities.get_agent("innkeeper")["initial_state"]["location_id"] == change["entity_id"]


def test_history_read_is_bounded_and_can_anchor_followup_evidence(saved_agenda):
    platform, _, _ = saved_agenda
    origin = receipt(platform, "town.thermal_ordered", "south_inn")

    class NativeDirector:
        calls = 0

        def complete_json(self, *, system, context, tools, messages=None):
            self.calls += 1
            if self.calls == 1:
                assert len(tools) == 2
                return {"tool_calls": [{"id": value, "function": {"name": "review_history", "arguments": json.dumps({
                    "subject": "south_inn", "event_type": "town.thermal_ordered",
                })}} for value in ("first", "second")]}
            assert len(tools) == 1 and "History query result:" in context
            results = {message["tool_call_id"]: json.loads(message["content"])
                       for message in messages if message["role"] == "tool"}
            assert results["first"]["receipts"][0]["event_id"] == origin
            assert results["second"]["failed_check"] == "director_read_budget"
            return {"tool_uses": [{"function": {"name": "submit_review", "arguments": json.dumps({
                "changes": [proposal(origin, "Will the shipment move?", "south_inn", "behavior.completed")],
            })}}]}

    model = NativeDirector()
    assert len(platform.plan_structure_with_provider(model, 1)["agenda_opened"]) == 1
    assert model.calls == 2


def test_god_creates_an_optional_funded_commission_with_actual_payment(saved_agenda):
    from sim2.intents.models import BehaviorIntent
    from sim2.simulation.runner import SimulationRunner

    platform, agenda, _ = saved_agenda
    repo = platform.store.repositories
    order = receipt(platform, "town.thermal_ordered", "south_inn")
    opened, = platform.plan_structure_with_provider(Director([
        proposal(order, "Will anybody check the inn's order?", "south_inn", "behavior.completed",
                 obstacle="The inn needs a funded inspection task."),
    ]), 1)["agenda_opened"]

    # The world author supplies the protected cash transaction. God can
    # offer it as work, and the resident decides whether to accept.
    with platform.store.transaction():
        repo.entities.put_definition("action_def", "inspect_funded_order", {
            "id": "inspect_funded_order", "version": 1, "name": "核对驿舍账单",
            "kind": "atomic", "executor": "effect_pipeline", "duration": {"minutes": 1},
            "costs": {"reserve": {"inn_cash": 4}},
            "success": {"condition": "actor.alive", "result": "核对订单并结工钱"},
            "failure": {"result": "没有核对"},
            "effects": [{"type": "inventory_add", "item": "coin", "quantity": 4}],
        })

    class God:
        def complete_json(self, *, system, context):
            return {"tool": "propose_definition", "name": "核对订单领取工钱", "definition_type": "behavior",
                    "definition": {"nodes": [{"type": "action", "action_id": "inspect_funded_order"}]},
                    "assign_to": ["梁照"]}

    report = SimulationRunner(platform, {"god": God()}).run(1, require_running=False)
    assert report.god_sessions == 1
    issue = agenda.state()["issues"][opened]
    assert issue["status"] == "waiting_world", issue
    event, = repo.events.events_by_ids([issue["god_result"]["event_id"]])
    behavior = event["definition_id"]
    story = platform.submit_story_beat("story", {
        "beat": "驿舍还在等买家", "summary": "驿舍等买家回音，梁照可以顺手核对账单。",
        "audience": ["梁照"], "unlock_choices": ["核对订单领取工钱"],
    }, source_event_ids=[issue["event_id"]])
    assert story["status"] == "accepted", story
    assert not repo.events.recent_events_by_types(["behavior.started"], actor_id="innkeeper")
    coin_before = repo.entities.get_agent("innkeeper")["inventory"].get("coin", 0)
    cash_before = repo.metadata.world_properties()["inn_cash"]
    started = platform.submit_behavior(BehaviorIntent.from_json({"behavior_ref": behavior}, actor_id="innkeeper"))
    assert started["status"] == "accepted", started
    for _ in range(4):
        platform.step()
    assert repo.metadata.world_properties()["inn_cash"] == cash_before - 4
    assert repo.entities.get_agent("innkeeper")["inventory"]["coin"] == coin_before + 4
    assert any(row.get("behavior_id") == behavior for row in
               repo.events.recent_events_by_types(["behavior.completed"], actor_id="innkeeper"))
    response, = repo.events.recent_events_by_types(["story.beat.responded"], actor_id="innkeeper")
    assert response["agenda_id"] == opened
    assert agenda.state()["issues"][opened]["status"] == "waiting_world"
    assert repo.metadata.get("story_state")[response["beat_id"]]["status"] == "active"


def test_ordered_uses_wait_for_the_final_sale(saved_agenda):
    platform, agenda, _ = saved_agenda
    origin = receipt(platform, "town.thermal_ordered", "south_inn")
    receipt(platform, "town.tea_brewed", "south_inn", units=2)
    receipt(platform, "town.public_tea_sale", "south_inn", paid=40)
    change = proposal(origin, "Can regular tea sales support the inn?", "south_inn", "town.tea_brewed")
    change["observe"][0].update(count=2, then=[{
        "event": "town.public_tea_sale", "match": {"location_id": "south_inn", "paid": 40},
    }])
    opened, = platform.plan_structure_with_provider(Director([change]), 1)["agenda_opened"]
    first = receipt(platform, "town.tea_brewed", "south_inn", 2)
    receipt(platform, "town.public_tea_sale", "south_inn", 2, paid=40)
    second = receipt(platform, "town.tea_brewed", "south_inn", 3)
    platform.plan_structure(3)
    assert agenda.state()["issues"][opened]["status"] == "observing"
    actual = receipt(platform, "town.public_tea_sale", "south_inn", 4, paid=40)
    platform.plan_structure(4)
    confirm(platform, agenda, opened, [first, second, actual], 4)
    assert agenda.state()["issues"][opened]["receipt_ids"] == [first, second, actual]


def test_pause_preserves_the_god_assignment(saved_agenda):
    from sim2.simulation.runner import SimulationRunner

    platform, agenda, _ = saved_agenda
    order = receipt(platform, "town.thermal_ordered", "south_inn")
    opened, = platform.plan_structure_with_provider(Director([
        proposal(order, "Can the inn collect a delivery?", "south_inn", "behavior.completed",
                 obstacle="Check for any current delivery option."),
    ]), 1)["agenda_opened"]
    with platform.store.transaction():
        repo = platform.store.repositories
        evolution = repo.metadata.get("evolution")
        config = evolution.get("evolution", evolution)["director"]
        config.update(autonomous_agenda=False, cadence_minutes=480)
        repo.metadata.set("evolution", evolution)

    class God:
        calls = 0

        def complete_json(self, *, system, context):
            self.calls += 1
            return {"status": "wait", "reason": "An existing delivery option is already available."}

    god = God()
    SimulationRunner(platform, {"god": god}).run(1, require_running=False)
    assert god.calls == 0
    assert agenda.state()["issues"][opened]["status"] == "waiting_god"
    with platform.store.transaction():
        config.update(autonomous_agenda=True, cadence_minutes=1)
        repo.metadata.set("evolution", evolution)
    SimulationRunner(platform, {"god": god}).run(1, require_running=False)
    assert god.calls == 1
    assert agenda.state()["issues"][opened]["status"] == "waiting_world"


def test_briefing_shows_declared_future_receipts_and_negates_a_failed_guard(saved_agenda):
    platform, _, _ = saved_agenda
    source = receipt(platform, "behavior.failed", "south_inn",
                     result="precondition failed: world.clinic_herbs <= 3")
    model = Director([])
    assert platform.plan_structure_with_provider(model, 1)["status"] == "wait"
    observation = next(row for row in model.briefing["events"] if row["event_id"] == source)
    assert observation["failure_implies"] == "At the failed check, world.clinic_herbs > 3"
    assert model.briefing["receipt_fields"]["town.pump_batch_cleared"]["location_id"] == "str"
    assert not any(row["event_type"] == "town.pump_batch_cleared" for row in model.briefing["events"])


def test_revised_observation_can_recheck_receipts_since_opening(saved_agenda):
    platform, agenda, _ = saved_agenda
    origin = receipt(platform, "town.thermal_ordered", "south_inn")
    old = receipt(platform, "town.public_tea_sale", "south_inn", paid=40)
    issue_id, = platform.plan_structure_with_provider(Director([
        proposal(origin, "Will a guest pay for tea?", "south_inn", "behavior.completed"),
    ]), 1)["agenda_opened"]
    assert old not in agenda.state()["issues"][issue_id].get("receipt_ids", [])
    sale = receipt(platform, "town.public_tea_sale", "south_inn", 2, paid=40)
    platform.plan_structure_with_provider(Director([{
        "op": "revise", "id": issue_id, "version": 1, "reason": "A direct receipt is now available.",
        "observe": [{"event": "town.public_tea_sale", "match": {"location_id": "south_inn"}, "label": "Paid for tea"}],
        "recheck": True,
    }]), 2)
    platform.plan_structure(2)
    receipt(platform, "world.review_marker", "south_inn", 3)
    confirm(platform, agenda, issue_id, [sale], 3)
    assert agenda.state()["issues"][issue_id]["receipt_ids"] == [sale]


def test_sale_cannot_close_on_production_even_if_director_requests_resolution(saved_agenda):
    platform, agenda, _ = saved_agenda
    origin = receipt(platform, "town.thermal_ordered", "south_inn")
    receipt(platform, "town.public_tea_sale", "south_inn", paid=40)
    receipt(platform, "town.tea_brewed", "south_inn", units=2)
    change = proposal(origin, "Did the first customer pay for tea?", "south_inn", "town.tea_brewed",
                      outcome_kind="payment")
    change["observe"].append({"event": "town.public_tea_sale", "match": {"location_id": "south_inn"},
                              "label": "Payment received"})
    opened, = platform.plan_structure_with_provider(Director([change]), 1)["agenda_opened"]
    brewing = receipt(platform, "town.tea_brewed", "south_inn", 2, units=2)
    platform.plan_structure(2)
    current = agenda.state()["issues"][opened]
    answer = platform.plan_structure_with_provider(Director([{
        "op": "resolve", "id": opened, "version": current["version"], "receipt_ids": [brewing],
        "coverage": "complete", "reason": "Tea is ready.",
    }]), 2)
    assert answer["status"] == "invalid_response"
    assert agenda.state()["issues"][opened]["status"] == "observing"
    sale = receipt(platform, "town.public_tea_sale", "south_inn", 3, paid=40)
    platform.plan_structure(3)
    confirm(platform, agenda, opened, [sale], 3)
    assert agenda.state()["issues"][opened]["receipt_ids"] == [sale]


def test_partial_outcome_and_revision_do_not_block_another_new_issue(saved_agenda):
    platform, agenda, _ = saved_agenda
    origin = receipt(platform, "town.thermal_ordered", "south_inn")
    receipt(platform, "town.public_tea_sale", "south_inn", paid=40)
    receipt(platform, "town.tea_brewed", "south_inn", units=2)
    change = proposal(origin, "Did a customer pay for tea?", "south_inn", "town.tea_brewed",
                      outcome_kind="payment")
    opened, = platform.plan_structure_with_provider(Director([change]), 1)["agenda_opened"]
    brew = receipt(platform, "town.tea_brewed", "south_inn", 2, units=2)
    shortage = receipt(platform, "town.shortage", "river_kitchen", 2)
    platform.plan_structure(2)
    version = agenda.state()["issues"][opened]["version"]
    reply = platform.plan_structure_with_provider(Director([
        {"op": "resolve", "coverage": "partial", "candidate_id": "0", "id": opened, "version": version,
         "reason": "Brewing only proves production, so keep the issue open."},
        {"op": "revise", "id": opened, "version": version, "recheck": True, "reason": "Watch paid sales.",
         "observe": [{"event": "town.public_tea_sale", "label": "New payment",
                      "match": {"location_id": "south_inn"}}]},
        {"op": "close", "id": "nonexistent", "version": 1, "reason": "Stale issue ID"},
        proposal(shortage, "Can the kitchen restore supplies?", "river_kitchen", "behavior.completed"),
    ]), 2)
    assert reply["status"] == "partial_response"
    assert len(reply["agenda_opened"]) == 1
    actual = agenda.state()["issues"][opened]
    assert actual["status"] == "observing"
    assert actual["observations"][0]["event"] == "town.public_tea_sale"
    assert actual["candidate_history"][0]["receipt_ids"] == [brew]
    assert actual["candidate_history"][0]["decision"] == "dismiss_receipt"


def test_exhausted_director_budget_still_records_candidate_without_rendering(saved_agenda, monkeypatch):
    platform, agenda, _ = saved_agenda
    origin = receipt(platform, "town.thermal_ordered", "south_inn")
    receipt(platform, "town.public_tea_sale", "south_inn", paid=40)
    opened, = platform.plan_structure_with_provider(Director([
        proposal(origin, "Will somebody pay for tea?", "south_inn", "town.public_tea_sale", outcome_kind="payment"),
    ]), 1)["agenda_opened"]
    from sim2.llm.request_budget import model_request_available, model_request

    while model_request_available(platform.store, "director", "director_agenda"):
        with model_request(platform.store, "director", "director_agenda"):
            pass
    def no_render(*args, **kwargs):
        pytest.fail("A blocked review must not render a prompt")
    monkeypatch.setattr("sim2.platform.director_agenda.director_briefing", no_render)
    sale = receipt(platform, "town.public_tea_sale", "south_inn", 2, paid=40)
    assert platform.plan_structure_with_provider(Director([]), 2) is None
    assert agenda.state()["issues"][opened]["candidates"]["0"]["receipt_ids"] == [sale]

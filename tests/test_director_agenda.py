from contextlib import closing
import json

import pytest

from sim2.agents.agenda import run_agenda_turn
from sim2.platform.instances.service import create_instance
from sim2.platform.agenda.review import AgendaReview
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
        yield platform, AgendaReview(platform), config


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
        self.briefing = json.loads(context.split("<task_briefing>", 1)[1].split("</task_briefing>", 1)[0])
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
    answer = run_agenda_turn(platform, Director([{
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
    opened = run_agenda_turn(platform, director, 1)["agenda_opened"]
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
        resumed = AgendaReview(restored)
        confirm(restored, resumed, opened[0], [tea], 3)
        issues = resumed.state()["issues"]
        assert issues[opened[0]]["receipt_ids"] == [tea]
        assert issues[opened[1]]["status"] == "observing"
        assert len(restored.store.repositories.events.recent_events_by_types(["director.issue.resolved"])) == 1


def test_stale_edit_does_not_partially_change_agenda(saved_agenda):
    platform, agenda, _ = saved_agenda
    order = receipt(platform, "town.thermal_ordered", "south_inn")
    opened, = run_agenda_turn(platform,
        Director([proposal(order, "Will trade begin?", "south_inn", "behavior.completed")]), 1,
    )["agenda_opened"]
    receipt(platform, "town.shortage", "river_kitchen", 2)
    observed = []
    answer = run_agenda_turn(platform, Director([
        {"op": "revise", "id": opened, "version": 1, "priority": 3, "reason": "More urgent"},
        {"op": "close", "id": opened, "version": 1, "reason": "Stale update"},
    ]), 2, observe=lambda turn, actor: observed.append((turn.result, actor)))
    assert answer["status"] == "invalid_response"
    assert agenda.state()["issues"][opened]["version"] == 1
    assert observed == [({"status": "rejected", "failed_check": "platform_review", "platform_result": answer}, "director")]


def test_god_task_is_retried_without_reapplying_a_committed_proposal(saved_agenda):
    platform, agenda, _ = saved_agenda
    order = receipt(platform, "town.thermal_ordered", "south_inn")
    opened, = run_agenda_turn(platform, Director([
        proposal(order, "Can the inn receive its order?", "south_inn", "behavior.completed",
                 obstacle="Check whether an inn worker can collect the shipment."),
    ]), 1)["agenda_opened"]
    issue = agenda.state()["issues"][opened]
    calls = []
    def submit():
        calls.append(1)
        return {"status": "accepted", "event_id": 12}
    assert agenda.commit_intervention(issue["task_id"], submit)["status"] == "accepted"
    assert agenda.commit_intervention(issue["task_id"], submit)["status"] == "wait"
    assert calls == [1]
    assert agenda.state()["issues"][opened]["status"] == "waiting_world"


def test_story_chapters_use_the_agenda_receipt_and_previous_chapter(saved_agenda):
    platform, agenda, _ = saved_agenda
    order = receipt(platform, "town.thermal_ordered", "south_inn")
    receipt(platform, "town.public_tea_sale", "south_inn", paid=40)
    opened, = run_agenda_turn(platform,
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
    from sim2.world.intents.models import BehaviorIntent
    from sim2.platform.simulation.runner import SimulationRunner

    platform, agenda, _ = saved_agenda
    order = receipt(platform, "town.thermal_ordered", "south_inn")
    opened, = run_agenda_turn(platform, Director([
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


def test_review_projects_the_receipt_that_settles_each_visible_commitment(saved_agenda):
    platform, _, _ = saved_agenda
    funded = receipt(platform, "town.thermal_trial_funded", "old_workshop", target_id="workshop_master")
    receipt(platform, "town.thermal_training_funded", "old_workshop", visibility="private")
    director = Director([])
    run_agenda_turn(platform, director, 1)

    links = director.briefing["configured_receipt_links"]
    assert [(link["source_event_id"], link["expected_receipts"]) for link in links] == [
        (funded, [{"event": "town.thermal_knowledge", "match": {"actor_id": "workshop_master"}, "count": 1}]),
    ]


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
            assert [tool["function"]["name"] for tool in tools] == ["submit_review"]
            results = {message["tool_call_id"]: json.loads(message["content"]) for message in messages if message["role"] == "tool"}
            assert results["first"]["receipts"][0]["evidence_ref"] == origin
            assert results["second"]["failed_check"] == "read_budget"
            return {"tool_uses": [{"function": {"name": "submit_review", "arguments": json.dumps({
                "changes": [proposal(origin, "Will the shipment move?", "south_inn", "behavior.completed")],
            })}}]}

    model = NativeDirector()
    assert len(run_agenda_turn(platform, model, 1)["agenda_opened"]) == 1
    assert model.calls == 2


def test_god_creates_an_optional_funded_commission_with_actual_payment(saved_agenda):
    from sim2.world.intents.models import BehaviorIntent
    from sim2.platform.simulation.runner import SimulationRunner

    platform, agenda, _ = saved_agenda
    repo = platform.store.repositories
    order = receipt(platform, "town.thermal_ordered", "south_inn")
    opened, = run_agenda_turn(platform, Director([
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
    opened, = run_agenda_turn(platform, Director([change]), 1)["agenda_opened"]
    first = receipt(platform, "town.tea_brewed", "south_inn", 2, units=2)
    receipt(platform, "town.public_tea_sale", "south_inn", 2, paid=40)
    second = receipt(platform, "town.tea_brewed", "south_inn", 3, units=2)
    platform.plan_structure(3)
    assert agenda.state()["issues"][opened]["status"] == "observing"
    actual = receipt(platform, "town.public_tea_sale", "south_inn", 4, paid=40)
    platform.plan_structure(4)
    confirm(platform, agenda, opened, [first, second, actual], 4)
    issue = agenda.state()["issues"][opened]
    assert issue["receipt_ids"] == [first, second, actual]
    assert issue["progress"]["0"]["totals"] == {}
    assert issue["outcome_kind"] == "payment"


def test_pause_preserves_the_god_assignment(saved_agenda):
    from sim2.platform.simulation.runner import SimulationRunner

    platform, agenda, _ = saved_agenda
    order = receipt(platform, "town.thermal_ordered", "south_inn")
    opened, = run_agenda_turn(platform, Director([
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
    assert run_agenda_turn(platform, model, 1)["status"] == "wait"
    assert model.briefing["declared_receipt_locations"]["town.pump_batch_cleared"] == ["water_court"]
    observation = next(row for row in model.briefing["events"] if row["event_id"] == source)
    assert observation["failure_implies"] == "At the failed check, world.clinic_herbs > 3"
    assert model.briefing["receipt_fields"]["town.pump_batch_cleared"]["location_id"] == "str"
    assert not any(row["event_type"] == "town.pump_batch_cleared" for row in model.briefing["events"])


def test_revised_observation_can_recheck_receipts_since_opening(saved_agenda):
    platform, agenda, _ = saved_agenda
    origin = receipt(platform, "town.thermal_ordered", "south_inn")
    old = receipt(platform, "town.public_tea_sale", "south_inn", paid=40)
    issue_id, = run_agenda_turn(platform, Director([
        proposal(origin, "Will a guest pay for tea?", "south_inn", "behavior.completed"),
    ]), 1)["agenda_opened"]
    assert old not in agenda.state()["issues"][issue_id].get("receipt_ids", [])
    sale = receipt(platform, "town.public_tea_sale", "south_inn", 2, paid=40)
    run_agenda_turn(platform, Director([{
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
    opened, = run_agenda_turn(platform, Director([change]), 1)["agenda_opened"]
    brewing = receipt(platform, "town.tea_brewed", "south_inn", 2, units=2)
    platform.plan_structure(2)
    current = agenda.state()["issues"][opened]
    answer = run_agenda_turn(platform, Director([{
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
    opened, = run_agenda_turn(platform, Director([change]), 1)["agenda_opened"]
    brew = receipt(platform, "town.tea_brewed", "south_inn", 2, units=2)
    shortage = receipt(platform, "town.shortage", "river_kitchen", 2)
    platform.plan_structure(2)
    version = agenda.state()["issues"][opened]["version"]
    reply = run_agenda_turn(platform, Director([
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
    opened, = run_agenda_turn(platform, Director([
        proposal(origin, "Will somebody pay for tea?", "south_inn", "town.public_tea_sale", outcome_kind="payment"),
    ]), 1)["agenda_opened"]
    from sim2.infra.models.request_budget import model_request_available, model_request

    while model_request_available(platform.store, "director", "director_agenda"):
        with model_request(platform.store, "director", "director_agenda"):
            pass
    def no_render(*args, **kwargs):
        pytest.fail("A blocked review must not render a prompt")
    monkeypatch.setattr("sim2.platform.agenda.review.director_briefing", no_render)
    sale = receipt(platform, "town.public_tea_sale", "south_inn", 2, paid=40)
    assert run_agenda_turn(platform, Director([]), 2) is None
    assert agenda.state()["issues"][opened]["candidates"]["0"]["receipt_ids"] == [sale]


def test_progress_accumulates_relief_without_closing_the_missing_meeting(saved_agenda):
    from sim2.api.scene_life import _public_agenda, _public_agenda_chapters

    platform, agenda, config = saved_agenda
    origin = receipt(platform, "town.shortage", "water_court")
    receipt(platform, "town.agenda_opened", "water_court")
    change = proposal(origin, "公仓能否补粮，水庭是否也会召集议事？", "water_court", "town.relief_fulfilled",
                      obstacle="检查补粮和议事的阻碍。", outcome_kind="other", topic_key="relief", scope_id="water_court")
    change["observe"] = [
        {"event": "town.relief_fulfilled", "label": "公仓补粮", "match": {"location_id": "water_court"},
         "phase": "progress", "required": True},
        {"event": "town.agenda_opened", "label": "水庭召集议事", "match": {"location_id": "water_court"},
         "required": True},
    ]
    issue_id, = run_agenda_turn(platform, Director([change]), 1)["agenda_opened"]
    task = agenda.state()["issues"][issue_id]["task_id"]
    ids = []
    for index, paid in enumerate((176, 160, 176, 160), 1):
        ids.append(receipt(platform, "town.relief_fulfilled", "water_court", index + 1, paid=paid, units=4,
                           summary="从炊坊购入四份饭，已入公仓。"))
        agenda.advance(index + 1, config)
        issue = agenda.state()["issues"][issue_id]
        assert issue["progress"]["0"]["totals"] == {"units": index * 4, "paid": [176, 336, 512, 672][index - 1]}
        assert not issue.get("candidates") and issue["task_id"] == task
    amended = [issue["observations"][0], {**issue["observations"][1], "count": 2}]
    revised = run_agenda_turn(platform, Director([{
        "op": "revise", "id": issue_id, "version": issue["version"], "observe": amended,
        "reason": "需要同一窗口内的两次议事回执。",
    }]), 5)
    assert revised["status"] == "response"
    assert agenda.state()["issues"][issue_id]["progress"]["0"]["receipt_ids"] == ids
    repo = platform.store.repositories
    public, = _public_agenda(repo, {})
    assert public["pending"] == ["水庭召集议事"]
    assert public["progress"][0]["receipt_ids"] == ids
    notice, = _public_agenda_chapters(repo, "visitor", {"water_court": {"name": "水庭公仓"}})
    assert notice["evidence"][0]["id"] == ids[0]
    assert notice["evidence"][0]["place_id"] == "water_court"
    assert notice["evidence"][0]["player_participated"] is False

    receipt(platform, "town.agenda_opened", "water_court", 6, summary="水庭已召集议事。")
    agenda.advance(6, config)
    receipt(platform, "town.agenda_opened", "water_court", 7, summary="水庭完成第二次议事。")
    issue = agenda.advance(7, config)["issues"][issue_id]
    assert issue["god_result"]["status"] == "superseded"
    assert task not in {row["task_id"] for row in platform.ready_evolution_tasks()}


def test_scoped_topic_requires_revising_active_issue_and_new_evidence_for_successor(saved_agenda):
    platform, agenda, config = saved_agenda
    origin = receipt(platform, "town.shortage", "water_court")
    initial = proposal(origin, "去哪取水？", "water_court", "behavior.completed", topic_key="stock_access",
                       scope_id="water_court")
    issue_id, = run_agenda_turn(platform, Director([initial]), 1)["agenda_opened"]
    recent = receipt(platform, "town.shortage", "water_court", 2)
    repeat = {**initial, "evidence_ids": [recent], "question": "公仓的净水有没有人来取？"}
    assert run_agenda_turn(platform, Director([repeat]), 2)["status"] == "invalid_response"
    assert len(agenda.state()["issues"]) == 1
    agenda.advance(31, config)
    assert agenda.state()["issues"][issue_id]["expiry_reason"] == "no_verified_result"
    fresh = receipt(platform, "town.shortage", "water_court", 32)
    repeat.update(parent_id=issue_id, evidence_ids=[fresh])
    successor, = run_agenda_turn(platform, Director([repeat]), 32)["agenda_opened"]
    assert agenda.state()["issues"][successor]["parent_id"] == issue_id


def test_validated_sale_takes_story_capacity_and_has_public_receipts(saved_agenda):
    from sim2.api.scene_life import _public_agenda_chapters
    from sim2.platform.simulation.runner import SimulationRunner

    platform, agenda, config = saved_agenda
    order = receipt(platform, "town.thermal_ordered", "south_inn")
    shortage = receipt(platform, "town.shortage", "river_kitchen")
    receipt(platform, "town.public_tea_sale", "south_inn", paid=40)
    sale_issue, = run_agenda_turn(platform, Director([
        proposal(order, "驿舍成交了吗？", "south_inn", "town.public_tea_sale"),
    ]), 1)["agenda_opened"]
    old_issue, = run_agenda_turn(platform, Director([
        proposal(shortage, "炊坊的缺口如何处理？", "river_kitchen", "behavior.completed"),
    ]), 2)["agenda_opened"]
    sale = receipt(platform, "town.public_tea_sale", "south_inn", 3, paid=40, summary="驿舍实收茶钱四十分。")
    agenda.advance(3, config)
    confirm(platform, agenda, sale_issue, [sale], 3)
    issue = agenda.state()["issues"][sale_issue]
    assert issue["outcome_kind"] == "payment"

    view = platform.view.build_decision_view("story", role="story", source_event_id=issue["event_id"])
    assert not view["story_beats"] and not view["recent_history"] and not view["knowledge_gaps"]
    assert [item["event_id"] for item in view["validated_source"]["agenda"]["evidence"]] == [sale]

    class Story:
        def complete_json(self, *, system, context, tools):
            assert "驿舍" in context and "query_history" not in {item["function"]["name"] for item in tools}
            return {"tool": "propose_story_beat", "beat": "驿舍有客", "summary": "梁照考虑下一轮怎么排班。",
                    "audience": ["梁照"]}

    repo = platform.store.repositories
    with platform.store.transaction():
        rules = repo.metadata.rules()
        rules["model_request_budget"]["limits"]["story"] = 1
        repo.metadata.set("rules", rules)
    report = SimulationRunner(platform, {"story": Story()}).run(1, require_running=False)
    assert report.story_sessions == 1
    chapters = _public_agenda_chapters(repo, "visitor", {})
    resolved = next(row for row in chapters if row["agenda_id"] == sale_issue and row["agenda_status"] == "resolved")
    assert resolved["summary"] == "驿舍实收茶钱四十分。"
    assert [row["id"] for row in resolved["evidence"]] == [sale]
    tasks = platform.ready_evolution_tasks()
    assert any(row["task_type"] == "agenda_story" and row["agenda_id"] == old_issue for row in tasks)
    assert not any(row["task_type"] == "agenda_story" and row["agenda_id"] == sale_issue for row in tasks)


def test_malformed_native_review_is_repaired_with_one_json_request(saved_agenda):
    platform, agenda, _ = saved_agenda
    order = receipt(platform, "town.thermal_ordered", "south_inn")

    class Review:
        calls = 0

        def complete_json(self, *, system, context, tools):
            self.calls += 1
            if self.calls == 1:
                return {"tool_calls": [{"id": "bad", "function": {"name": "submit_review", "arguments": "{bad"}}]}
            assert "submit_review" in {tool["function"]["name"] for tool in tools}
            assert "Invalid tool call arguments" in context and "{bad" not in context
            return {"changes": [proposal(order, "驿舍何时取货？", "south_inn", "behavior.completed")]}

    model = Review()
    assert len(run_agenda_turn(platform, model, 1)["agenda_opened"]) == 1
    assert model.calls == 2
    assert len(agenda.state()["issues"]) == 1


def test_blocked_god_review_reopens_only_for_its_recorded_dependency(saved_agenda):
    from sim2.platform.simulation.runner import SimulationRunner

    platform, agenda, config = saved_agenda
    order = receipt(platform, "town.thermal_ordered", "south_inn")
    receipt(platform, "town.public_tea_sale", "south_inn", paid=40)
    initial = proposal(order, "谁能接货并完成首笔茶单？", "south_inn", "town.public_tea_sale",
                       obstacle="要先确认驿舍的资格。", outcome_kind="payment")
    initial["observe"] = [
        {"event": "town.thermal_ordered", "label": "资格或货单更新", "match": {"location_id": "south_inn"},
         "phase": "progress", "required": True},
        {"event": "town.public_tea_sale", "label": "首笔茶款", "match": {"location_id": "south_inn"},
         "phase": "progress"},
    ]
    key, = run_agenda_turn(platform, Director([initial]), 1)["agenda_opened"]

    class God:
        calls = 0

        def complete_json(self, **kwargs):
            assert "observation 0" in kwargs["context"]
            self.calls += 1
            if self.calls == 1:
                return {"tool": "wait", "assessment": {"state": "existing_path", "actor_id": "innkeeper",
                        "behavior_id": "unavailable_handoff"}}
            assert "agenda_assessment" in kwargs["context"]
            return {"tool": "wait", "reason": "等货单更新。", "assessment": {"state": "blocked",
                    "condition": "货主尚未确认。", "wake_observation": 0}}

    god = God()
    assert SimulationRunner(platform, {"god": god}).run(1, require_running=False).god_sessions == 1
    assert god.calls == 2
    issue = agenda.state()["issues"][key]
    assert issue["god_result"]["assessment"]["state"] == "blocked"
    task = issue["task_id"]
    receipt(platform, "town.public_tea_sale", "south_inn", 3, paid=40)
    assert agenda.advance(3, config)["issues"][key]["task_id"] == task
    receipt(platform, "town.thermal_ordered", "south_inn", 4)
    reviewed = agenda.advance(4, config)["issues"][key]
    assert reviewed["status"] == "waiting_god" and reviewed["task_id"] != task



def test_equal_story_prose_does_not_merge_independent_agenda_outcomes(saved_agenda):
    platform, agenda, config = saved_agenda
    first = receipt(platform, "town.thermal_ordered", "south_inn")
    second = receipt(platform, "town.shortage", "river_kitchen")
    receipt(platform, "town.public_tea_sale", "south_inn", paid=40)
    opened = run_agenda_turn(platform, Director([
        proposal(first, "驿舍的新茶是否继续成交？", "south_inn", "town.public_tea_sale"),
        proposal(second, "炊坊的新茶是否继续成交？", "river_kitchen", "town.public_tea_sale"),
    ]), 1)["agenda_opened"]
    ids = [receipt(platform, "town.public_tea_sale", place, 2, paid=40)
           for place in ("south_inn", "river_kitchen")]
    issues = agenda.advance(2, config)["issues"]
    model = Director([{"op": "resolve", "id": key, "version": issues[key]["version"],
                       "receipt_ids": [event_id], "outcome_kind": "payment", "coverage": "complete",
                       "reason": "各自核对到账。"} for key, event_id in zip(opened, ids)])
    assert run_agenda_turn(platform, model, 2)["status"] == "response"
    for key in opened:
        assert platform.submit_story_beat("story", {"beat": "柜台实收茶钱", "summary": "茶账有实际进项。"},
                                          source_event_ids=[agenda.state()["issues"][key]["event_id"]])["status"] == "accepted"



def test_god_existing_path_requires_a_resident_currently_able_to_start(saved_agenda):
    platform, agenda, _ = saved_agenda
    repo = platform.store.repositories
    with platform.store.transaction():
        actor = repo.entities.get_agent("innkeeper")
        actor["initial_state"].update(status="idle", location_id="water_court")
        actor["inventory"].update(water=2)
        actor["needs"]["hydration"] = 30
        repo.entities.update_agent(actor["id"], actor)
    choice = next(row for row in platform.view.build_decision_view("innkeeper")["executable_behaviors"]
                  if row["ref"] == "behavior:drink")
    assessment = {"state": "existing_path", "actor_id": "innkeeper", "behavior_id": choice["choice"]}
    checked = agenda._god_assessment({}, {"status": "wait", "assessment": assessment}, 1)
    assert checked["state"] == "existing_path" and checked["behavior_id"] == "drink"

    with platform.store.transaction():
        actor["initial_state"]["status"] = "executing"
        repo.entities.update_agent(actor["id"], actor)
    checked = agenda._god_assessment({}, {"status": "wait", "assessment": assessment}, 1)
    assert checked["state"] == "unclassified"



def test_rejected_god_location_rolls_back_nested_changes_and_can_be_corrected(saved_agenda):
    platform, agenda, _ = saved_agenda
    repo = platform.store.repositories
    source = receipt(platform, "town.thermal_ordered", "south_inn")
    issue_id, = run_agenda_turn(platform, Director([
        proposal(source, "Where can the inn receive its order?", "south_inn", "behavior.completed",
                 obstacle="Provide a place for the handoff."),
    ]), 1)["agenda_opened"]
    task = agenda.state()["issues"][issue_id]["task_id"]
    place = {"entity_id": "new_inn_yard", "entity_type": "location", "name": "驿舍新院",
             "description": "驿舍院边用于交接货物。",
             "state": {"routes": ["south_inn"], "public": True}}
    rejected = agenda.commit_intervention(task, lambda: platform.submit_entity_proposal(
        "god", {**place, "interactions": ["inspect_public_item"]},
    ))
    assert rejected["status"] == "rejected" and rejected["failed_check"] == "entity_interactions"
    with pytest.raises(KeyError):
        repo.entities.get_entity("new_inn_yard")
    assert "new_inn_yard" not in repo.entities.get_entity("south_inn")["routes"]
    assert agenda.state()["issues"][issue_id]["status"] == "waiting_god"
    accepted = agenda.commit_intervention(task, lambda: platform.submit_entity_proposal("god", place))
    assert accepted["status"] == "accepted"
    assert "new_inn_yard" in repo.entities.get_entity("south_inn")["routes"]


def test_dismissed_candidate_reopens_pending_god_instead_of_discarding_the_obstacle(saved_agenda):
    platform, agenda, config = saved_agenda
    origin = receipt(platform, "town.shortage", "water_court")
    receipt(platform, "town.retail_water", "water_court", paid=11, units=1)
    draft = proposal(origin, "Can the water stock recover?", "water_court", "town.retail_water",
                     obstacle="Needs a public path to wider water stock recovery.")
    key, = run_agenda_turn(platform, Director([draft]), 1)["agenda_opened"]
    first_task = agenda.state()["issues"][key]["task_id"]
    candidate = receipt(platform, "town.retail_water", "water_court", 2, paid=11, units=1)
    proposed = agenda.advance(2, config)["issues"][key]
    assert proposed["status"] == "waiting_world" and proposed["god_result"]["status"] == "superseded"
    assert first_task not in {row["task_id"] for row in platform.ready_evolution_tasks()}
    dismissal = Director([{"op": "dismiss_receipt", "id": key, "version": proposed["version"],
                           "receipt_ids": [candidate], "outcome_kind": "other",
                           "reason": "One customer's purchase cannot confirm public stock recovery."}])
    assert run_agenda_turn(platform, dismissal, 2)["status"] == "response"
    current = agenda.state()["issues"][key]
    assert current["status"] == "waiting_god" and current["task_id"] != first_task
    assert current["task_id"] in {row["task_id"] for row in platform.ready_evolution_tasks()}



def test_agenda_submission_and_history_are_separate_grants(saved_agenda):
    platform, agenda, _ = saved_agenda
    receipt(platform, "town.thermal_ordered", "south_inn")
    metadata = platform.store.repositories.metadata
    config = metadata.get("evolution")
    profile = config["agent_roles"]["director"]

    class Provider:
        def __init__(self):
            self.requests = []

        def complete_json(self, *, system, context, tools=None):
            self.requests.append(tools)
            return {"wait": "Continue observing."}

    provider = Provider()
    with platform.store.transaction():
        profile["tools"] = ["review_history"]
        metadata.set("evolution", config)
    assert run_agenda_turn(platform, provider, 1) is None
    assert provider.requests == []
    with platform.store.transaction():
        profile["tools"] = ["submit_review"]
        metadata.set("evolution", config)
    assert run_agenda_turn(platform, provider, 1)["status"] == "wait"
    assert [[tool["function"]["name"] for tool in request] for request in provider.requests] == [["submit_review"]]
    assert not agenda.state()["issues"]



def test_agenda_cannot_commit_when_config_revokes_submission_during_model_call(saved_agenda):
    platform, agenda, _ = saved_agenda
    source = receipt(platform, "town.thermal_ordered", "south_inn")
    metadata = platform.store.repositories.metadata

    class Provider:
        def complete_json(self, *, system, context):
            config = metadata.get("evolution")
            config["agent_roles"]["director"]["tools"] = ["review_history"]
            with platform.store.transaction():
                metadata.set("evolution", config)
            return {"changes": [proposal(source, "Will customers pay?", "south_inn", "town.public_tea_sale")]}

    reply = run_agenda_turn(platform, Provider(), 1)
    assert reply == {"agenda_opened": [], "status": "invalid_response"}
    assert not agenda.state()["issues"]



def test_followup_tasks_can_be_renamed_in_configuration(saved_agenda):
    from sim2.platform.simulation.runner import SimulationRunner

    platform, agenda, _ = saved_agenda
    source = receipt(platform, "town.thermal_ordered", "south_inn")
    issue, = run_agenda_turn(platform, Director([proposal(
        source, "Find out why the order cannot be picked up", "south_inn", "behavior.completed",
        obstacle="There is no available pickup path.",
    )]), 1)["agenda_opened"]
    old_task = agenda.state()["issues"][issue]["task_id"]
    metadata = platform.store.repositories.metadata
    config = metadata.get("evolution")
    binding = config["director"]["agenda_followups"]["intervention"]
    name = "check_delivery_access"
    config["contracts"][name] = config["contracts"].pop(binding["task"])
    binding["task"] = name
    with platform.store.transaction():
        metadata.set("evolution", config)
    assert agenda.commit_intervention(old_task, lambda: pytest.fail("Old task submitted"))["status"] == "wait"
    agenda.advance(1, config["director"])
    assert platform.store.repositories.evolution.get_task(old_task)["status"] == "cancelled"
    job, = (task for task in platform.ready_evolution_tasks() if task.get("agenda_phase") == "intervention")
    assert job["task_type"] == name and job["task_id"] != old_task

    class Intervention:
        def complete_json(self, *, system, context):
            assert "There is no available pickup path." in context
            assert "actual funding" in context
            return {"intent_type": "wait", "reason": "Wait for access.", "assessment": {
                "state": "blocked", "condition": "A pickup place is still unavailable.",
            }}

    report = SimulationRunner(platform, {"god": Intervention()}).run(1)
    assert report.god_sessions == 1
    assert agenda.state()["issues"][issue]["god_result"]["assessment"]["state"] == "blocked"

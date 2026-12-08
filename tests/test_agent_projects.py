from __future__ import annotations

import json
from contextlib import closing
from copy import deepcopy

from test_world_authoring import orbital_template

from sim2.bridge.simulation.runner import run_simulation
from sim2.bridge.agent import AgentBridge
from sim2.platform.instances.service import create_instance_from_template
from sim2.platform.runtime import Platform


ACTOR = "unit_seven"
CHOICES = ["Collect Field Coils", "Fit Field Coils", "Energize the Relay"]


def project_template() -> dict:
    template = orbital_template()
    template["world"]["properties"]["coil_stage"] = 0
    base_action = template["actions"][0]
    base_behavior = template["behavior_trees"][0]
    template["actions"] = []
    template["behavior_trees"] = []
    actor = template["agents"][0]
    actor["initial_bt_ids"] = []
    for index, label in enumerate(CHOICES):
        identifier = f"coil_stage_{index}"
        predicate = f"world.coil_stage == {index}"
        action = deepcopy(base_action)
        action.update(id=identifier, description=label, duration={"minutes": 1},
                      preconditions=[predicate],
                      effects=[{"type": "world_property_delta", "property": "coil_stage", "delta": 1}])
        template["actions"].append(action)
        template["behavior_trees"].append({
            **base_behavior, "id": identifier, "agent_label": label, "summary": label, "estimated_minutes": 1,
            "entry_conditions": [predicate], "nodes": [{"type": "action", "action_id": identifier}],
        })
        actor["initial_bt_ids"].append(identifier)
    roles = template["evolution"]["agent_roles"]
    roles["unit_operator"] = roles.pop("agent_decision")
    roles["unit_operator"]["tools"].append("manage_project")
    roles["unit_operator"]["planning"] = {
        "scope": "actor", "receipts": {"behavior.completed": []}, "max_minutes": 25, "public": True,
    }
    roles["relay_coordinator"] = {
        "profile": "planning", "objective": "Verify deployment of the coil array.",
        "tools": ["manage_project"],
        "planning": {"scope": "world", "receipts": {
            "relay.inspection": ["station"], "relay.commissioned": ["station", "actual_delta"],
        }, "wake_on": ["relay.inspection"], "review_task": "review_deployment", "public": True},
    }
    return template


def save_steps() -> dict:
    return {
        "intent_type": "manage_project", "operation": "save", "revision": 0, "title": "Energize the relay",
        "objective": "Complete the previously blocked activation behavior.",
        "steps": [{"label": choice, "event": "behavior.completed", "choice": choice} for choice in CHOICES],
    }


class Responses:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.requests = []

    def complete_json(self, *, system, context, tools=None, messages=None):
        self.requests.append((context, tools))
        return next(self.responses)


def test_npc_commits_two_prerequisites_and_resumes_original_blocked_behavior(tmp_path):
    db = create_instance_from_template(project_template(), "coil-project", tmp_path)
    with closing(Platform(db)) as world:
        provider = Responses(save_steps())
        decision = AgentBridge(world, provider).run(role="unit_operator", actor_id=ACTOR)
        assert decision.result["status"] == "accepted", decision.result
        prompt = provider.requests[0][0]
        assert CHOICES[-1] in prompt.split("<project_view>")[1].split("</project_view>")[0]
        first = AgentBridge(world, Responses({"choice": CHOICES[0]})).run(role="unit_operator", actor_id=ACTOR)
        assert first.result["status"] == "accepted", first.result
        world.step()
        stored = world.project_view("unit_operator", ACTOR)["project"]
        assert [item["label"] for item in stored["completed"]] == CHOICES[:1]
        assert stored["next_step"]["choice"] == CHOICES[1]
        assert world.submit_project("unit_operator", ACTOR, "decision", {
            "operation": "pause", "revision": stored["revision"],
        })["status"] == "accepted"
    with closing(Platform(db)) as world:
        paused = world.project_view("unit_operator", ACTOR)["project"]
        assert paused["status"] == "paused" and paused["completed"] == stored["completed"]
        forged = world.inject_event("behavior.completed", {"behavior_id": "coil_stage_1"}, actor_id=ACTOR)
        assert world.project_view("unit_operator", ACTOR)["project"] == paused
        stale = world.submit_project("unit_operator", ACTOR, "decision", {"operation": "resume", "revision": 1})
        assert stale["failed_check"] == "project_revision"
        assert world.submit_project("unit_operator", ACTOR, "decision", {
            "operation": "resume", "revision": paused["revision"],
        })["status"] == "accepted"
        for choice in CHOICES[1:]:
            provider = Responses({"choice": choice})
            turn = AgentBridge(world, provider).run(role="unit_operator", actor_id=ACTOR)
            assert turn.result["status"] == "accepted", turn.result
            assert f'"choice":"{choice}"' in provider.requests[0][0].split("<project_view>")[1].split("</project_view>")[0]
            world.step()
        final = world.project_view("agent_decision", ACTOR)["project"]
        assert final["status"] == "completed"
        assert [row["label"] for row in final["completed"]] == CHOICES
        assert forged["event_id"] not in {row["receipt"] for row in final["completed"]}
        assert world.store.repositories.metadata.world_properties()["coil_stage"] == 3
        assert world.public_projects()[0]["status"] == "completed"
        assert "receipt" not in world.public_projects()[0]["completed"][0]


def test_world_project_is_woken_by_public_evidence_and_only_settled_once(tmp_path):
    db = create_instance_from_template(project_template(), "world-project", tmp_path)
    with closing(Platform(db)) as world:
        event = world._services["events"]
        minute = world.store.repositories.metadata.world_minute()
        event.append("relay.inspection", ACTOR, minute, {"station": "other", "visibility": "private"})
        world.inject_event("relay.inspection", {"station": "unverified"}, actor_id=ACTOR)
        assert world.store.repositories.evolution.get_task("project-review:director") is None
        event.append("relay.inspection", ACTOR, minute, {"station": "kepler", "private_detail": "do not project"})
        plan = {
            "operation": "save", "revision": 0, "title": "Verify the Kepler relay",
            "objective": "Observe the first effective commissioning in Kepler.",
            "steps": [{"label": "Kepler commissioning", "event": "relay.commissioned",
                       "match": {"station": "kepler", "actual_delta": 1}}],
        }
        provider = Responses({"tool_calls": [{"id": "review", "type": "function",
            "function": {"name": "manage_project", "arguments": json.dumps(plan)}}]})
        turns = []
        run_simulation(world, 1, providers={"relay_coordinator": provider}, turn_observer=lambda turn, _: turns.append(turn))
        assert turns[0].result["status"] == "accepted", turns[0].result
        prompt, tools = provider.requests[0]
        assert "kepler" in prompt and "private_detail" not in prompt and "unverified" not in prompt
        assert [item["function"]["name"] for item in tools] == ["manage_project"]
        minute += 1
        event.append("relay.commissioned", ACTOR, minute, {"station": "kepler", "actual_delta": 0})
        event.append("relay.commissioned", ACTOR, minute, {"station": "kepler", "actual_delta": True})
        event.append("relay.commissioned", ACTOR, minute, {"station": "wrong", "actual_delta": 1})
        event.append("relay.commissioned", ACTOR, minute, {"station": "kepler", "actual_delta": 1, "visibility": "private"})
        assert world.project_view("relay_coordinator", "")["project"]["status"] == "active"
        receipt = event.append("relay.commissioned", ACTOR, minute, {"station": "kepler", "actual_delta": 1})
        event.append("relay.commissioned", ACTOR, minute, {"station": "kepler", "actual_delta": 1})
        final = world.project_view("relay_coordinator", "")["project"]
        assert final["status"] == "completed" and [row["receipt"] for row in final["completed"]] == [receipt]
        assert final["milestones"][0]["receipt"] == receipt
        matching = world.store.repositories.events.recent_events_by_types(
            ["relay.commissioned"], payload_fields={"station": "kepler", "actual_delta": 1}, public_only=True,
        )
        assert len(matching) == 2 and all(type(row["actual_delta"]) is int for row in matching)


def test_importance_stays_fixed_while_deadline_changes_the_priority(tmp_path):
    with closing(Platform(create_instance_from_template(project_template(), "project-priority", tmp_path))) as world:
        project = {**save_steps(), "importance": 0.8, "minutes": 8}
        turn = AgentBridge(world, Responses(project)).run(role="unit_operator", actor_id=ACTOR)
        assert turn.result["project"]["priority"] == "important"
        for _ in range(2):
            world.step()
        followup = Responses({"intent_type": "wait"})
        AgentBridge(world, followup).run(role="unit_operator", actor_id=ACTOR)
        assert '"priority":"important_urgent"' in followup.requests[0][0]
        assert '"minutes_left":6' in followup.requests[0][0]
        assert world.project_view("unit_operator", ACTOR)["project"]["importance"] == 0.8


def test_a_completed_behavior_with_other_parameters_does_not_advance_the_plan(tmp_path):
    template = project_template()
    template["actions"][0]["parameters"] = {"batch": "string"}
    template["evolution"]["agent_roles"]["unit_operator"]["planning"]["receipts"]["behavior.completed"] = ["parameters.batch"]
    with closing(Platform(create_instance_from_template(template, "bound-parameters", tmp_path))) as world:
        plan = save_steps()
        plan["steps"][0]["match"] = {"parameters.batch": "intended"}
        opened = AgentBridge(world, Responses(plan)).run(role="unit_operator", actor_id=ACTOR)
        assert opened.result["status"] == "accepted", opened.result
        unrelated = Responses({"choice": CHOICES[0], "parameters": {"batch": "other"}})
        assert AgentBridge(world, unrelated).run(role="unit_operator", actor_id=ACTOR).result["status"] == "accepted"
        world.step()
        assert world.store.repositories.metadata.world_properties()["coil_stage"] == 1
        pending = world.project_view("unit_operator", ACTOR)["project"]
        assert pending["completed"] == []
        assert pending["next_step"]["match"]["parameters.batch"] == "intended"


def test_an_urgent_world_project_wakes_without_a_new_external_event(tmp_path):
    with closing(Platform(create_instance_from_template(project_template(), "project-urgent", tmp_path))) as world:
        minute = world.store.repositories.metadata.world_minute()
        world._services["events"].append("relay.inspection", ACTOR, minute, {"station": "kepler"})
        provider = Responses({
            "operation": "save", "revision": 0, "title": "Confirm commissioning", "minutes": 4,
            "objective": "Verify real commissioning at Kepler.",
            "steps": [{"label": "Actual use", "event": "relay.commissioned", "match": {"station": "kepler"}}],
        }, {"operation": "wait", "revision": 1})
        run_simulation(world, 3, providers={"relay_coordinator": provider})
        assert len(provider.requests) == 2
        assert '"urgent":true' in provider.requests[1][0]
        assert world.project_view("relay_coordinator", "")["project"]["status"] == "active"


def test_agent_creates_capped_projects_and_switches_without_losing_progress(tmp_path):
    template = project_template()
    role = template["evolution"]["agent_roles"]["unit_operator"]
    role["planning"]["max_projects"] = 2
    role["task_tools"] = {"portfolio_review": ["manage_project"]}
    with closing(Platform(create_instance_from_template(template, "multiple-projects", tmp_path))) as world:
        def manage(data):
            view = world.project_view("unit_operator", ACTOR)
            response = {"revision": view["revision"], **data}
            return AgentBridge(world, Responses(response), max_iterations=1).run(
                role="unit_operator", actor_id=ACTOR, task_type="portfolio_review",
            )

        denied = world.submit_project("unit_operator", "unit_operator", "portfolio_review", save_steps())
        assert denied["failed_check"] == "project_owner"
        first = manage(save_steps()).result["project"]["key"]
        agent = AgentBridge(world, Responses({"choice": CHOICES[0]}))
        assert agent.run(role="unit_operator", actor_id=ACTOR).result["status"] == "accepted"
        world.step()
        view = world.project_view("unit_operator", ACTOR)
        proof = view["project"]["completed"][0]
        other = {**save_steps(), "revision": view["revision"], "title": "Prepare a spare coil",
                 "steps": [{"label": CHOICES[1], "choice": CHOICES[1], "event": "behavior.completed"}]}
        queued = manage(other).result["project"]
        assert queued["status"] == "queued"
        assert world.project_view("unit_operator", ACTOR)["project"]["key"] == first
        third = {**other, "revision": world.project_view("unit_operator", ACTOR)["revision"]}
        rejection = manage(third)
        assert rejection.transcript[-1]["result"]["message"].startswith("The project limit")
        selected = manage({"operation": "resume", "project_key": queued["key"]}).result["project"]
        assert selected["status"] == "active"
        revised = manage({"operation": "revise", "project_key": queued["key"], "title": "Install spare coil",
                          "steps": other["steps"]}).result["project"]
        assert revised["title"] == "Install spare coil"
        assert manage({"operation": "abandon", "project_key": queued["key"]}).result["project"]["status"] == "abandoned"
        restored = manage({"operation": "resume", "project_key": first}).result["project"]
        assert restored["status"] == "active" and restored["completed"] == [proof]
        assert restored["next_step"]["choice"] == CHOICES[1]
        replacement = manage({**other, "revision": restored["revision"], "title": "Prepare another coil"}).result["project"]
        assert replacement["status"] == "queued" and replacement["key"] != queued["key"]
        engine = AgentBridge(world, Responses({"choice": CHOICES[1]}))
        assert engine.run(role="unit_operator", actor_id=ACTOR).result["status"] == "accepted"
        in_flight = world.submit_project("unit_operator", ACTOR, "portfolio_review", {
            "operation": "resume", "project_key": replacement["key"], "revision": replacement["revision"],
        })
        assert in_flight["failed_check"] == "project_in_flight"

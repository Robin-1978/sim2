from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from shutil import copytree
from threading import Event

import pytest

from sim2.bridge.director import run_director_turn
from sim2.bridge.agent import AgentBridge
from sim2.platform.instances.service import create_instance
from sim2.world.intents.models import BehaviorIntent
from sim2.platform.runtime import Platform
from sim2.platform.structural_tasks import StructuralTask
from sim2.bridge.simulation.runner import SimulationRunner


WORLDS = Path(__file__).parents[1] / "worlds"


def test_player_view_cache_discards_a_rolled_back_player(tmp_path):
    db = create_instance(WORLDS / "tidebound_commons", "rolled-back-player", tmp_path)
    with closing(Platform(db)) as platform:
        with pytest.raises(RuntimeError, match="abort opening"):
            with platform.store.transaction():
                assert platform.enter_player("preview", "forager")["status"] == "accepted"
                reserved = platform.players.view("preview")["revision"]
                raise RuntimeError("abort opening")
        platform.inject_event("audit.committed", {})
        assert platform.world_revision() == reserved
        assert not platform.player_state("preview")["exists"]
        assert platform.players.view("preview")["status"] == "rejected"


def test_decision_view_does_not_cache_a_rolled_back_rule(tmp_path):
    db = create_instance(WORLDS / "starter_village", "rolled-back-view-rule", tmp_path)
    with closing(Platform(db)) as platform:
        metadata = platform.store.repositories.metadata
        actor_id = platform.store.repositories.entities.list_agents()[0]["id"]
        key, value = next((key, value) for key, value in metadata.world_properties().items()
                          if key.isidentifier() and type(value) in (int, float))
        choice = platform.decision_view(actor_id)["executable_behaviors"][0]["ref"]
        proposal = {"change_type": "rule", "summary": "Temporary review of one local behavior.", "rule": {
            "id": "temporary_view_rule", "condition": f"world.{key} >= {value}",
            "effect": {"type": "deny", "message": "Temporary restriction"},
            "behavior_names": [choice.removeprefix("behavior:")],
        }}
        with pytest.raises(RuntimeError, match="abort rule"):
            with platform.store.transaction():
                assert platform.submit_world_change("god", proposal)["status"] == "accepted"
                preview = platform.decision_view(actor_id)
                assert choice not in {item["ref"] for item in preview["executable_behaviors"]}
                raise RuntimeError("abort rule")
        platform.inject_event("audit.committed", {})
        committed = platform.decision_view(actor_id)
        assert committed["world_revision"] == preview["world_revision"]
        assert choice in {item["ref"] for item in committed["executable_behaviors"]}


def test_decision_view_pins_inventory_and_revision_across_saved_writes(tmp_path, monkeypatch):
    db = create_instance(WORLDS / "tidebound_commons", "view-snapshot", tmp_path)
    with closing(Platform(db)) as platform, closing(Platform(db)) as writer:
        assert platform.enter_player("player_one", "forager")["status"] == "accepted"
        initial = platform.decision_view("player_one")
        read_agent, writer_committed = Event(), Event()
        repository = platform.store.repositories.entities
        original = repository.get_agent

        def pause_after_actor(actor_id):
            actor = original(actor_id)
            if actor_id == "player_one" and not read_agent.is_set():
                read_agent.set()
                assert writer_committed.wait(10)
            return actor

        monkeypatch.setattr(repository, "get_agent", pause_after_actor)
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(platform.decision_view, "player_one")
            try:
                assert read_agent.wait(10)
                with writer.store.transaction():
                    entities = writer.store.repositories.entities
                    updated = entities.get_agent("player_one")
                    updated["inventory"]["shellfish"] += 5
                    entities.update_agent("player_one", updated)
            finally:
                writer_committed.set()
            view = pending.result(timeout=10)
        assert (view["world_revision"], view["agent_revision"], view["inventory"]) == (
            initial["world_revision"], initial["agent_revision"], initial["inventory"],
        )
        assert platform.decision_view("player_one")["inventory"]["shellfish"] == initial["inventory"]["shellfish"] + 5


def test_minute_effect_projection_matches_full_actor_state_and_keeps_profile(tmp_path, monkeypatch):
    world = WORLDS / "starter_village"
    db = create_instance(world, "tick-projection", tmp_path / "projected")
    full_db = create_instance(world, "tick-projection", tmp_path / "full")
    with closing(Platform(db)) as projected, closing(Platform(full_db)) as full:
        full_entities = full.store.repositories.entities
        monkeypatch.setattr(full_entities, "agent_runtime_states", full_entities.list_agents)
        actor_id = "fei_lan"
        for platform in (projected, full):
            entities = platform.store.repositories.entities
            with platform.store.transaction():
                actor = entities.get_agent(actor_id)
                actor["needs"]["satiety"] = 40.01
                actor.setdefault("goals", []).append({"id": "settled", "status": "completed"})
                entities.update_agent(actor_id, actor)
            platform.step()

        repo = projected.store.repositories
        actor = repo.entities.get_agent(actor_id)
        assert actor == full_entities.get_agent(actor_id)
        assert repo.entities.get_entity(actor_id) == full_entities.get_entity(actor_id)
        assert actor["needs"]["satiety"] == pytest.approx(39.99)
        assert "fei_lan:settled" in repo.metadata.get("evolution_trigger_state")["goal_completed"]
        signals = repo.events.recent_events_by_types(("need.satiety_low",), actor_id=actor_id)
        signal, = signals
        assert signal["changes"]["satiety"]["before"] == 40.01


def test_bridge_dispatches_via_the_public_platform_boundary(tmp_path):
    class PublicPlatform:
        def __init__(self, platform):
            self._platform = platform

        def __getattr__(self, name):
            assert name not in {"store", "targets", "conditions", "_services"}, name
            return getattr(self._platform, name)

    class Provider:
        def complete_json(self, *, context, **kwargs):
            assert "<incoming_interaction>" in context
            return {"tool": "wait", "reason": "Nothing further to add."}

    with closing(Platform(create_instance(WORLDS / "starter_village", "public-platform", tmp_path))) as platform:
        sent = platform.submit_dialogue("fei_lan", "yu_ge", "route", "The western road is open before dusk.")
        assert sent["status"] == "accepted"
        report = SimulationRunner(PublicPlatform(platform), {"agent_decision": Provider()}).resolve_pending_interactions()
        assert report.decisions == 1
        assert report.stop_reason is None
        assert platform.world_minute() == 0
        assert sent["event_id"] not in platform.scheduling.pending_interaction_ids()


def test_event_group_contract_follows_the_registered_role(tmp_path):
    from sim2.world.evolution.config import normalize_evolution_config

    with closing(Platform(create_instance(WORLDS / "starter_village", "group-contract-role", tmp_path))) as platform:
        roles = {role: {"profile": "structure", "objective": "Review a recorded delivery.", "tools": ["wait"],
                        "default": role == "warehouse_reviewer"} for role in ("warehouse_reviewer", "route_reviewer")}
        purposes = {"warehouse_reviewer": "Review the warehouse receipt.", "route_reviewer": "Review the route receipt."}
        config = normalize_evolution_config({
            "agent_roles": roles,
            "wakes": [{"for": role, "on": "delivery.recorded", "id": "review", "purpose": purpose, "tools": ["wait"]}
                      for role, purpose in purposes.items()],
        })
        with platform.store.transaction():
            platform.store.repositories.metadata.set("evolution", config)
            platform._services.events.publish("delivery.recorded", None, 0, wake="configured")

        class Provider:
            def complete_json(self, *, context, role, **kwargs):
                assert purposes[role] in context
                return {"intent_type": "wait", "reason": "Evidence reviewed."}

        report = SimulationRunner(platform, dict.fromkeys(roles, Provider())).run(1)
        assert report.god_sessions == 2 and report.rejected_turns == 0


def test_live_claim_survives_another_runner_start_and_recovers_after_close(tmp_path):
    db = create_instance(WORLDS / "windward_skyfall", "claims", tmp_path)
    with closing(Platform(db)) as first, closing(Platform(db)) as second:
        with first.store.transaction():
            first.store.repositories.evolution.put_evolution_task("story-review", "story", "story", "story:review", 0, 0, status="ready")
        assert first.claim_evolution_task("story-review")
        SimulationRunner(first, {})
        SimulationRunner(second, {})
        assert not second.claim_evolution_task("story-review")
        second.retry_evolution_task("story-review", 60, "not owner")
        second.complete_evolution_task("story-review")
        assert second.recover_claimed_evolution_tasks() == []
        first._services.evolution.close()
        assert second.recover_claimed_evolution_tasks() == ["story-review"]
        assert second.claim_evolution_task("story-review")


def test_failed_structural_checkpoint_never_publishes_the_rule(tmp_path, monkeypatch):
    db = create_instance(WORLDS / "starter_village", "rule-checkpoint", tmp_path)
    with closing(Platform(db)) as platform:
        task = StructuralTask("god", "god_structural", {"stages": [{"instruction": "Register a review signal."}]}, {})
        service = platform._services.structural_tasks
        proposal = {"change_type": "rule", "summary": "Review a clinic report.", "rule": {
            "id": "clinic_review", "condition": "event.recent.clinic.fever_reported == true",
            "effect": "clinic.review_due", "wake": ["story"],
        }}

        def failed_write(*args):
            raise RuntimeError("checkpoint unavailable")

        monkeypatch.setattr(service, "_save_progress", failed_write)
        with pytest.raises(RuntimeError, match="checkpoint unavailable"):
            platform.commit_structural_intent(task, platform.structural_progress(task),
                                              lambda: platform.submit_world_change("god", proposal))
        assert all(rule["id"] != "clinic_review" for rule in platform.rule_compiler.all_rules())
        platform.inject_event("clinic.fever_reported", {})
        platform.step()
        assert not platform.store.repositories.events.recent_events_by_types(["world.change.rule", "world.rule.clinic_review"])
        assert all(task["task_type"] != "rule:clinic_review" for task in platform.ready_evolution_tasks())


def test_expired_structural_claim_rejects_the_model_response(tmp_path):
    db = create_instance(WORLDS / "starter_village", "expired-claim", tmp_path)
    with closing(Platform(db)) as platform:
        repo = platform.store.repositories
        plan = {"plan_id": "test-plan", "target_cell": "place", "status": "active", "expires_minute": 1}
        with platform.store.transaction():
            repo.metadata.set("season_plan", plan)
            repo.evolution.put_evolution_task("late", "god", "god", "god_structural", 0, 0,
                                              data={"season_plan": plan})
        assert platform.claim_evolution_task("late")

        class Provider:
            def complete_json(self, **kwargs):
                assert not platform.store.connection.in_transaction
                with platform.store.transaction():
                    repo.metadata.set("season_plan", {**plan, "status": "expired"})
                return _relationship_proposal()

        turn = AgentBridge(platform, Provider(), max_iterations=1).run(
            role="god", actor_id="god", task_type="god_structural", evolution_task_id="late",
        )
        assert turn.result["failed_check"] == "stale_evolution_task"
        assert not repo.events.recent_events_by_types(["world.change.relationship"])


def test_claimed_turn_uses_the_claims_receipt_in_its_context(tmp_path):
    db = create_instance(WORLDS / "starter_village", "claimed-evidence", tmp_path)
    bound_summary = "Verified sample A917."
    with closing(Platform(db)) as platform:
        repo = platform.store.repositories
        with platform.store.transaction():
            bound = repo.events.append_event("research.completed", "lin_bo", 0, {"summary": bound_summary})
            other = repo.events.append_event("research.completed", "lin_bo", 0, {"summary": "Verified sample B605."})
            repo.evolution.put_evolution_task("clinic-story", "story", "story", "event:research.completed", 0, 0,
                                              data={"source_event_id": bound})
        claim = platform.claim_evolution_task("clinic-story")

        class Provider:
            def complete_json(self, *, context, **kwargs):
                assert bound_summary in context
                return {"tool_call": {"name": "wait", "arguments": {"reason": "The reviewed claim needs no follow-up."}}}

        turn = AgentBridge(platform, Provider(), max_iterations=1).run(
            role="story", actor_id="story", task_type="event:research.completed", evolution_task_id="clinic-story",
            source_event_id=other, claim_token=claim["claim_token"],
        )
        assert turn.initial_context["validated_source"]["summary"] == bound_summary
        assert turn.result["status"] == "wait"


def _relationship_proposal():
    return {"intent_type": "propose_world_change", "change_type": "relationship", "summary": "Support an agreement.",
            "relationship": {"from": "lin_bo", "to": "he_yan", "type": "review_probe", "delta": 0.2}}


def test_stageless_structural_task_recovers_the_original_receipt(tmp_path):
    db = create_instance(WORLDS / "starter_village", "committed-claim", tmp_path)

    class Provider:
        calls = 0

        def complete_json(self, **kwargs):
            self.calls += 1
            return _relationship_proposal()

    provider = Provider()
    with closing(Platform(db)) as platform:
        repo = platform.store.repositories
        with platform.store.transaction():
            evolution = repo.metadata.get("evolution")
            evolution.setdefault("contracts", {})["god_structural"] = {"tools": ["propose_world_change"], "max_proposals": 1}
            repo.metadata.set("evolution", evolution)
            repo.evolution.put_evolution_task("committed", "god", "god", "god_structural", 0, 0)
        claim = platform.claim_evolution_task("committed")
        first = AgentBridge(platform, provider, max_iterations=1).run(
            role="god", actor_id="god", task_type="god_structural", evolution_task_id="committed",
        )
        assert first.result["task_status"] == "completed"

    with closing(Platform(db)) as platform:
        assert platform.recover_claimed_evolution_tasks() == ["committed"]
        recovered = platform.claim_evolution_task("committed")
        assert recovered["claim_token"] != claim["claim_token"]
        platform.complete_evolution_task("committed", claim_token=claim["claim_token"])
        replay = AgentBridge(platform, provider, max_iterations=1).run(
            role="god", actor_id="god", task_type="god_structural", evolution_task_id="committed",
            claim_token=recovered["claim_token"],
        )
        assert replay.result == first.result
        assert provider.calls == 1
        receipt, = platform.store.repositories.events.recent_events_by_types(["world.change.relationship"])
        assert receipt["effect"]["relationship"]["relation_strength"] == 0.2


def test_failed_behavior_outcome_effect_rolls_back_earlier_effect_and_wake(tmp_path):
    db = create_instance(WORLDS / "three_lanterns_town", "outcome-rollback", tmp_path)
    with closing(Platform(db)) as platform:
        entities = platform.store.repositories.entities
        behavior = next(item for item in entities.get_definitions("bt_def") if item["id"] == "inspect_cistern")
        behavior["outcome_effects"] = [
            {"type": "world_property_set", "property": "trade_confidence", "value": 0.91},
            {"type": "public_event", "event": "review.partial"},
            {"type": "world_resource_delta", "resource_id": "removed_stock", "delta": 1},
        ]
        # An old saved definition can contain a stale resource reference.
        with platform.store.transaction():
            entities.put_definition("bt_def", behavior["id"], behavior)
        submitted = platform.submit_behavior(BehaviorIntent(
            actor_id="mei_lan", behavior_ref="behavior:inspect_cistern", target={}, parameters={},
            reason="Review the cistern.", confidence=1.0, intent_id="effect-rollback",
        ))
        assert submitted["status"] == "accepted"
        for _ in range(60):
            platform.step()
        events = platform.store.repositories.events
        outcome, _ = events.behavior_outcome_evidence("mei_lan", "effect-rollback")
        assert outcome["event_type"] == "behavior.failed"
        assert "existing world resource" in outcome["result"]
        assert platform.store.repositories.metadata.get("world_properties")["trade_confidence"] == 0.42
        assert events.event_type_counts().get("review.partial", 0) == 0


class DisabledProvider:
    def complete_json(self, **kwargs):
        pytest.fail("disabled role contacted the provider")

    def cooldown_remaining(self):
        return 5.0


@pytest.mark.parametrize("narrator", [None, "harbor_chronicler"])
def test_story_source_commits_with_or_without_a_configured_narrator(tmp_path, narrator):
    from sim2.world.evolution.config import normalize_evolution_config

    with closing(Platform(create_instance(WORLDS / "three_lanterns_town", "optional-narrator", tmp_path))) as platform:
        repo = platform.store.repositories
        roles = {narrator: {"profile": "narrative", "objective": "Record observed findings.", "tools": ["wait"]}} if narrator else {}
        with platform.store.transaction():
            repo.metadata.set("evolution", normalize_evolution_config({"agent_roles": roles}))
            event = platform._services.events.publish(
                "research.completed", "mei_lan", 0, {"fact": "The dock can receive freight."}, wake="story_source",
            )
        receipt, = repo.events.events_by_ids([event])
        assert receipt["event_type"] == "research.completed"
        platform.step()
        tasks = platform.ready_evolution_tasks()
        if narrator:
            task, = tasks
            assert (task["role"], task["actor_id"], task["source_event_id"]) == (narrator, narrator, event)
        else:
            assert tasks == []


def test_package_can_omit_evolution_and_continue_the_world(tmp_path):
    pack = tmp_path / "pack"
    copytree(WORLDS / "windward_skyfall", pack)
    (pack / "evolution.yaml").unlink()
    manifest = pack / "manifest.yaml"
    manifest.write_text(manifest.read_text().replace("- evolution.yaml\n", ""))
    with closing(Platform(create_instance(pack, "no-roles", tmp_path))) as platform:
        providers = {role: DisabledProvider() for role in ("narrative", "structure", "planning")}
        assert platform.enter_player("hero", "mechanic", name="林晚")["status"] == "accepted"
        result = platform.submit_behavior(BehaviorIntent(
            actor_id="hero", behavior_ref="behavior:rescue_kite_scout", target={}, parameters={},
            reason="答复求救信号", confidence=1.0, intent_id="rescue-without-evolution",
        ))
        assert result["status"] == "accepted"
        report = SimulationRunner(platform, providers).run(31)
        assert report.end_minute == 31
        assert report.bt_decisions > 0
        assert platform.store.repositories.metadata.get("world_properties")["dawn_salvage"] == 1
        assert platform.ready_evolution_tasks() == []
        for role in ("structure", "narrative"):
            assert AgentBridge(platform, providers[role]).run(role=role, actor_id=role).result["reason"] == "role_disabled"
        assert run_director_turn(platform, providers["planning"], 1) is None


def test_story_can_run_without_god_and_director_and_ignore_old_disabled_tasks(tmp_path):
    with closing(Platform(create_instance(WORLDS / "windward_skyfall", "story-only", tmp_path))) as platform:
        store = platform.store
        from sim2.world.evolution.config import normalize_evolution_config

        with store.transaction():
            store.repositories.evolution.put_evolution_task("old-god", "god", "god", "god_structural", 0, 0, status="ready")
            config = normalize_evolution_config({
                "agent_roles": {"story": {"profile": "narrative", "objective": "Record the world’s outcomes.", "tools": ["wait"]}},
            })
            store.repositories.metadata.set("evolution", config)
            store.repositories.evolution.put_evolution_task("new-story", "story", "story", "story:review", 0, 0, status="ready")
            store.repositories.evolution.put_evolution_task("new-god", "god", "god", "god_structural", 0, 0, status="ready")
        assert [task["task_id"] for task in platform.ready_evolution_tasks()] == ["new-story"]
        assert platform.claim_evolution_task("old-god") is None
        assert store.connection.execute("SELECT 1 FROM evolution_task WHERE task_id='new-god'").fetchone() is None
        assert platform.claim_evolution_task("new-story")

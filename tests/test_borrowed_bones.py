from pathlib import Path
from typing import Any

from sim2.api.service import ControlService
from sim2.bridge.simulation.runner import run_simulation
from sim2.platform.instances.service import create_instance, validate_config

PACKAGE = Path(__file__).resolve().parents[1] / "worlds" / "borrowed_bones"
PLAYER = "reader"


def start(tmp_path: Path, instance_id: str) -> tuple[ControlService, Path]:
    db = create_instance(PACKAGE, instance_id, tmp_path)
    game = ControlService(db)
    assert game.enter_player(PLAYER, "pathfinder", "领路人")["status"] == "accepted"
    return game, db


def tick(game: ControlService, minutes: int = 1) -> None:
    result = game.simulate(minutes, providers={})
    assert result["status"] == "ok", result


def perform(game: ControlService, ref: str, minutes: int = 1, **parameters: str) -> None:
    result = game.player_act({
        "player_id": PLAYER, "behavior_ref": f"behavior:{ref}", "parameters": parameters,
    })
    assert result["status"] == "accepted", (ref, result)
    tick(game, minutes)


def travel(game: ControlService, place: str, minutes: int) -> None:
    perform(game, "travel", minutes, location_id=place)
    assert game.player_view(PLAYER)["player"]["location_id"] == place


def actions(game: ControlService) -> set[str]:
    return {row["ref"] for row in game.player_view(PLAYER)["actions"]}


def site_of(game: ControlService, resident: str) -> str:
    return next(row["location_id"] for row in game.observer()["agents"] if row["id"] == resident)


def news(game: ControlService) -> dict[str, dict[str, Any]]:
    return {row["event_type"]: row for row in game.timeline(500)["events"] if row["event_type"].startswith("bones.")}


def test_order_changes_the_encounter_on_the_existing_platform(tmp_path: Path) -> None:
    assert validate_config(PACKAGE)["valid"]
    early, _ = start(tmp_path, "forest-first")
    try:
        opening = early.player_view(PLAYER)["scene_opportunities"]["opening"]
        assert [choice["ref"] for choice in opening] == [
            "behavior:open_cave", "behavior:open_forest", "behavior:camp_request",
        ]
        perform(early, "open_forest")
        assert early.player_view(PLAYER)["player"]["location_id"] == "hollow_forest"
        perform(early, "pick_echo")
        tick(early, 8)
        assert news(early)["bones.echo.taken"]["actor_id"] == PLAYER
        assert "bones.echo.hidden" not in news(early)
        assert "bones.route.plank_fell" in news(early)
    finally:
        early.close()

    late, _ = start(tmp_path, "cave-first")
    try:
        travel(late, "bell_cave", 1)
        perform(late, "claw_to_ledge")
        perform(late, "take_hammer")
        perform(late, "rescue_with_rope", 3)
        assert site_of(late, "lost_guide") == "ash_camp"
        travel(late, "hollow_forest", 1)
        assert "behavior:pick_echo" not in actions(late)
        perform(late, "follow_echo")
        assert news(late)["bones.echo.hidden"]["actor_id"] == "burrow_runner"
        travel(late, "burrow", 2)
        assert "behavior:echo_with_hammer" in actions(late)
        perform(late, "echo_with_hammer")
        assert "behavior:echo_detour" not in actions(late)
        assert news(late)["bones.echo.recovered"]["actor_id"] == PLAYER
    finally:
        late.close()


def test_delegated_rescue_and_construction_adoption(tmp_path: Path) -> None:
    game, _ = start(tmp_path, "delegate")
    try:
        perform(game, "camp_request")
        perform(game, "lend_rope")
        travel(game, "salt_bridge", 2)
        perform(game, "read_salt_knot", 2)
        tick(game, 10)
        assert site_of(game, "lost_guide") == "ash_camp"
        assert news(game)["bones.guide.arrived"]["actor_id"] == "stone_bell"
    finally:
        game.close()

    game, _ = start(tmp_path, "construction")
    try:
        travel(game, "bell_cave", 1)
        tick(game, 2)
        perform(game, "find_detour")
        perform(game, "supply_shelter", 3)
        travel(game, "east_ledge", 1)
        assert news(game)["bones.route.built"]["actor_id"] == PLAYER
        usage = [row for row in game.timeline(250)["events"] if row["event_type"] == "route.used"]
        assert usage
    finally:
        game.close()


def test_world_builds_a_route_and_uses_it_to_recover_a_resident_without_a_player(tmp_path: Path) -> None:
    game = ControlService(create_instance(PACKAGE, "independent-expedition", tmp_path))
    try:
        report = run_simulation(game.platform, 38, providers={})
        assert report.rejected_turns == 0, report.as_dict()
        events = news(game)
        built = events["bones.route.built"]
        adopted = events["bones.route.adopted"]
        rescued = events["bones.guide.arrived"]
        assert (built["actor_id"], adopted["actor_id"], rescued["actor_id"]) == (
            "huai_carpenter", "white_hook", "stone_bell",
        )
        assert built["world_minute"] < adopted["world_minute"] < rescued["world_minute"]
        assert site_of(game, "lost_guide") == "ash_camp"
    finally:
        game.close()


def test_growth_requires_a_resident_arrival_and_opens_a_followup(tmp_path: Path) -> None:
    game = ControlService(create_instance(PACKAGE, "two-growth-plans", tmp_path))
    platform = game.platform
    events = platform.store.repositories.events
    metadata = platform.store.repositories.metadata

    def call(tool: str, **arguments: Any) -> dict[str, Any]:
        return {"tool_calls": [{"id": tool, "type": "function", "function": {"name": tool, "arguments": arguments}}]}

    def commission(gap: str, source_id: int, site: str, links: list[str], minutes: int) -> dict[str, Any]:
        label = f"查验{site}的路"

        class Director:
            def complete_json(self, *, context, **kwargs):
                assert gap in context and f'"event_id": {source_id}' in context
                return call("submit_growth_plan", target_cell="place", gap_id=gap, source_event_id=source_id,
                            reason="远征需要一个可达的接应点。", objective="实地走通接应点。",
                            player_choice="经过接应点，或沿原有道路继续。")

        class Buildout:
            tried_invalid_routes = False

            def complete_json(self, *, context, **kwargs):
                if "Structural stage 1/2" in context:
                    assert "Exact location route distances" in context
                    routes = dict.fromkeys(links, 1)
                    if not self.tried_invalid_routes:
                        self.tried_invalid_routes = True
                        if gap == "ledge_access":
                            routes["salt_bridge"] = 1
                        else:
                            routes["salt_bridge"] = 3
                    return call("propose_entity", entity_type="location", name=site, description="两条实路间的接应点。",
                                state={"public": True, "open": True, "routes": list(routes), "route_distances": routes})
                assert "Structural stage 2/2" in context
                return call("propose_definition", definition_type="behavior", name=label, assign_to=["乌芽"],
                            definition={"agent_label": label, "purpose": "亲自查验新地点。",
                                        "entry_conditions": ["actor.alive"], "cooldown_minutes": 120, "estimated_minutes": 2,
                                        "nodes": [{"type": "action", "action_id": "travel_to",
                                                   "parameters": {"location_id": site}}]})

        class Resident:
            def complete_json(self, *, context, **kwargs):
                return call("request_behavior", choice=label) if label in context else call("wait")

        rejections = []

        def observe(turn, actor: str) -> None:
            if actor == "expedition_buildout":
                rejections.extend(step["result"]["failed_check"] for step in turn.transcript
                                  if step.get("name") == "propose_entity" and step["result"].get("status") == "rejected")

        report = run_simulation(platform, minutes, providers={"expedition_director": Director(),
                                                             "expedition_buildout": Buildout()}, turn_observer=observe)
        assert report.director_plans == report.god_sessions == 1, report.as_dict()
        assert rejections == ["location_routes"]
        plan = metadata.get("season_plan")
        assert plan["status"] == "active" and plan["mainline"]["source_event_id"] == source_id
        [created] = [row for row in events.iter_records(("world.location.created",)) if row["data"]["name"] == site]
        location_id = created["data"]["entity_id"]
        assert site_of(game, "wu_ya") != location_id

        run_simulation(platform, 1, providers={"expedition_choice": Resident()})
        tick(game, 8)
        completed = metadata.get("last_completed_season_plan")
        assert completed["plan_id"] == plan["plan_id"] and completed["registration_event_id"] == created["event_id"]
        [arrival] = events.events_by_ids([completed["outcome_event_id"]])
        assert arrival["actor_id"] == "wu_ya" and arrival["outcome"]["delta"]["location"]["after"] == location_id
        assert site_of(game, "wu_ya") == location_id
        [closure] = [row for row in events.iter_records(("director.plan.completed",))
                     if row["data"]["gap_id"] == gap]
        return closure

    try:
        tick(game, 3)
        loss = news(game)["bones.route.plank_fell"]
        first = commission("ledge_access", loss["event_id"], "钟下接应台", ["bell_cave", "east_ledge"], 5)
        tick(game, 40 - platform.world_minute())
        assert site_of(game, "lost_guide") == "ash_camp"
        second = commission("camp_receiving", first["event_id"], "营桥接力台", ["ash_camp", "salt_bridge"], 1)
        assert second["data"]["source_event_id"] == first["event_id"]

        ledge, receiving = [row["data"]["entity_id"] for row in events.iter_records(("world.location.created",))]
        assert game.enter_player(PLAYER, "pathfinder", "领路人")["status"] == "accepted"
        for place in (receiving, "ash_camp", "bell_cave", ledge, "east_ledge"):
            choices = game.player_view(PLAYER)["actions"]
            assert any(choice["ref"] == "behavior:travel" and choice["parameters"]["location_id"] == place
                       for choice in choices)
            travel(game, place, 1)
    finally:
        game.close()


def test_three_chapters_and_the_two_exit_ending_survive_reload(tmp_path: Path) -> None:
    game, db = start(tmp_path, "homecoming")
    try:
        travel(game, "hollow_forest", 1)
        perform(game, "pick_echo")
        travel(game, "bell_court", 1)
        perform(game, "east_bell")
        perform(game, "read_bell", 2)
        travel(game, "crosswell", 6)
        perform(game, "read_well_roll")
        travel(game, "jaw_pass", 2)
        perform(game, "meet_cheng")
        perform(game, "lead_cheng", 6)
        travel(game, "doorless_store", 2)
        perform(game, "prepare_store_west", 2)
        perform(game, "prepare_store_east", 3)
        travel(game, "name_court", 2)
        perform(game, "rescue_cheng", 5)
        assert site_of(game, "a_cheng") == "ash_camp"
        travel(game, "name_court", 20)
        perform(game, "send_west_party", 4)
        assert site_of(game, "west_evacuees") == "ash_camp"
        travel(game, "name_court", 20)
        perform(game, "send_east_party", 4)
        assert site_of(game, "east_evacuees") == "ash_camp"
        assert "bones.ending.both_routes" in news(game)
    finally:
        game.close()

    restored = ControlService(db)
    try:
        assert all(site_of(restored, person) == "ash_camp"
                   for person in ["a_cheng", "west_evacuees", "east_evacuees"])
        assert "bones.ending.both_routes" in news(restored)
        assert "behavior:camp_reunion" in actions(restored)
    finally:
        restored.close()

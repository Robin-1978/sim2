from pathlib import Path
from typing import Any

from sim2.api.service import ControlService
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
        tick(game, 38)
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

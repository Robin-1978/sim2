from contextlib import closing
from pathlib import Path
from threading import Thread

import pytest

from sim2.api.http import ControlHTTPServer
from sim2.api.service import ControlService
from sim2.bootstrap.service import create_instance
from sim2.platform.frontier.economy import FrontierConflict
from sim2.platform.frontier.game import Frontier
from sim2.simulation.runner import SimulationRunner
from worlds import world_path


@pytest.fixture
def village(tmp_path):
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    with closing(ControlService(db)) as service:
        assert service.enter_player("hero", "hunter", "猎人")["status"] == "accepted"
        yield service


def cmd(service, action, target="", quantity=1):
    game = Frontier(service.platform, "hero")
    return game.command(action, target, game.revision, quantity)


def first_hunt(service):
    cmd(service, "travel", "reed")
    cmd(service, "hunt")
    for move in ["probe", "echo", "probe"]:
        view = cmd(service, "move", move)
    assert view["actor"]["fight"] is None
    assert view["actor"]["xp"] == 8
    assert view["actor"]["stock"]["meat"] == 2
    return cmd(service, "return")


def test_hunt_sell_real_money_and_reopen(village):
    first_hunt(village)
    before = village.frontier_view("hero")
    after = cmd(village, "sell", "cook/meat", 2)
    assert after["actor"]["cash"] == 14
    assert after["shops"]["cook"]["cash"] == before["shops"]["cook"]["cash"] - 6
    with pytest.raises(FrontierConflict, match="世界已经变化"):
        Frontier(village.platform, "hero").command("sell", "cook/meat", before["revision"], 2)
    with closing(ControlService(Path(village.platform.store.db_path))) as restored:
        assert restored.frontier_view("hero") == after
    cmd(village, "sell", "smith/hide")
    assert cmd(village, "buy", "cook/ration")["actor"]["cash"] == 14


def test_unattended_world_repeatedly_adds_live_regions_and_recipes(village):
    runner = SimulationRunner(village.platform, {})
    runner.run(360, require_running=False)
    game = Frontier(village.platform, "hero")
    assert game.data["turn"] == 18
    assert set(game.data["regions"]) >= {"wild-1", "wild-2", "wild-3"}
    gear = game.data["gear"]
    assert gear["gear-1"]["trait"] == "breaker"
    assert gear["gear-2"]["trait"] == "tracker"
    assert all(game.data["recipes"][key]["inputs"] for key in gear if key.startswith("gear-"))
    assert {r["role"] for r in game.data["history"]} >= {"agent_decision", "director", "god", "story"}
    assert game.data["towns"]["riverbank"]["canal"]
    assert game.data["actors"]["field_hunter"]["xp"] > 0
    assert sum(len(row["pattern"]) for row in game.data["regions"].values()) > 15
    assert "sample-3" in game.data["regions"]["wild-3"]["drops"]
    assert "sample-3" in game.data["recipes"]["gear-3"]["inputs"]
    assert "sample-3" in game.view()["supplies"]
    assert game.data["gear"]["gear-1"]["made"] >= 1
    assert all(len(row["source_event_ids"]) == 3 for row in game.data["history"] if row["kind"] == "chronicle")


def test_generated_region_is_playable_and_material_becomes_equipment(village):
    first_hunt(village)
    cmd(village, "sell", "cook/meat", 2)
    cmd(village, "sell", "smith/hide")
    for _ in range(5):
        view = cmd(village, "wait")
    assert view["regions"]["wild-1"]["beast"] == "背灯蜗"
    # Foot travel between towns does not consume expedition provisions.
    cmd(village, "town", "hearth")
    cmd(village, "buy", "hearth/ration", 4)
    cmd(village, "town", "riverbank")
    cmd(village, "travel", "wild-1")
    cmd(village, "hunt")
    for move in ["echo", "probe", "rest", "echo", "probe", "rest", "echo"]:
        view = cmd(village, "move", move)
        if view["actor"]["fight"] is None:
            break
    assert view["actor"]["stock"]["shell"] == 2
    cmd(village, "return")
    cmd(village, "buy", "smith/plank")
    view = cmd(village, "craft", "gear-1")
    assert view["actor"]["stock"]["gear-1"] == 1
    view = cmd(village, "equip", "gear-1")
    assert view["actor"]["gear"] == "gear-1"
    assert view["gear"]["gear-1"]["trait"] == "breaker"


def test_escrow_returns_cash_on_timeout_and_checks_capacity(village):
    view = cmd(village, "post", "stone", 2)
    assert view["actor"]["cash"] == 4
    assert view["orders"][0]["held"] == 4
    for _ in range(6):
        view = cmd(village, "wait")
    assert view["actor"]["cash"] == 8
    assert view["orders"][0]["status"] == "expired"
    with pytest.raises(FrontierConflict, match="数量"):
        cmd(village, "post", "stone", -4)


def test_web_play_hunt_sell_and_reload(tmp_path):
    from shutil import which

    playwright = pytest.importorskip("playwright.sync_api")
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    server = ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert server.control.enter_player("hero", "hunter", "河湾猎人")["status"] == "accepted"
        with playwright.sync_playwright() as browser_api:
            executable = which("chromium") or which("google-chrome") or browser_api.chromium.executable_path
            if not Path(executable).exists():
                pytest.skip("Chromium is required for frontier UI coverage")
            with closing(browser_api.chromium.launch(executable_path=executable)) as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
                page.get_by_role("button", name="继续 河湾猎人").click()
                page.locator(".frontier-canvas canvas").wait_for()
                zone = page.locator("#frontier-game")
                zone.get_by_text("行囊 1/24", exact=True).wait_for()
                people = zone.get_by_role("complementary", name="镇上的人")
                assert people.get_by_role("button").count() == 5
                people.get_by_role("button", name="柳岑").click()
                zone.get_by_role("button", name="交谈", exact=True).click()
                zone.get_by_role("button", name="在地图查看路线").click()
                zone.get_by_role("button", name="芦荡", exact=True).click()
                zone.get_by_text("精良 · 染纹 · 20%", exact=True).wait_for()
                zone.get_by_text("从河湾往返 · 1 班 · 免口粮", exact=True).wait_for()
                zone.get_by_role("button", name="循迹出发", exact=False).click()
                zone.get_by_role("button", name="追踪猎物").click()
                route = "**/api/v1/player/*/frontier"
                page.route(route, lambda req: req.fulfill(
                    status=409, json={"message": "这一拍无法使用该动作。"}
                ) if req.request.method == "POST" else req.continue_(), times=1)
                zone.get_by_role("button", name="试探", exact=False).click()
                zone.locator(".frontier-body").get_by_role("alert").get_by_text("这一拍无法使用该动作。").wait_for()
                zone.get_by_role("button", name="试探", exact=False).click()
                zone.get_by_role("button", name="回响", exact=False).click()
                zone.get_by_role("button", name="试探", exact=False).click()
                zone.get_by_role("button", name="返回镇上").click()
                people.get_by_role("button", name="阿禾").click()
                zone.get_by_role("button", name="交谈", exact=True).click()
                zone.get_by_text("我还收 6 件鲜肉，每件 3 金。", exact=True).wait_for()
                zone.get_by_role("button", name="打开柜台").click()
                trade = zone.locator(".frontier-row").filter(has_text="收 鲜肉").first
                trade.get_by_role("spinbutton").fill("2")
                trade.get_by_role("button", name="出售").click()
                zone.get_by_text("金币 14", exact=True).wait_for()
                page.reload()
                zone.get_by_text("金币 14", exact=True).wait_for()
                zone.get_by_role("button", name="世界动向", exact=True).click()
                zone.get_by_text("下次 Director 研判 · 第 6 班", exact=True).wait_for()
                zone.get_by_role("button", name="探索", exact=True).click()
                zone.get_by_role("button", name="交给居民 · 6 班", exact=True).click()
                zone.get_by_role("button", name="世界动向", exact=True).click()
                zone.get_by_text("God 已开放", exact=False).wait_for()
                zone.get_by_role("button", name="在地图查看新猎场").click()
                zone.get_by_text("背灯蜗 · 等级", exact=False).wait_for()
                assert not errors
    finally:
        server.close()
        thread.join(timeout=5)


def test_supply_contract_keeps_remaining_cash_reserved(village):
    first_hunt(village)
    cmd(village, "sell", "cook/meat", 2)
    cmd(village, "supply", "meat")
    for _ in range(1):
        view = cmd(village, "wait")
    row = view["orders"][0]
    assert (row["status"], row["held"], row["installments"], row["seller"]) == ("reserved", 6, 2, "field_hunter")
    assert view["actor"]["cash"] == 5
    assert view["actor"]["stock"]["meat"] == 1


def test_founding_transfers_real_households_and_opens_visitable_town(village):
    from sim2.platform.frontier.world import build, found

    game = Frontier(village.platform, "hero")
    town = game.data["towns"]["riverbank"]
    town["stock"].update(plank=10, stone=4, ration=2)
    build(game, town, town, "warehouse", "reed", "scout")
    found(game, town, town, "reed", "scout")
    view = game.view()
    assert view["towns"]["riverbank"]["households"] == 10
    assert view["towns"]["camp-reed"]["households"] == 2
    assert view["towns"]["riverbank"]["stock"]["grain"] == 30
    assert view["towns"]["camp-reed"]["stock"]["grain"] == 6
    assert view["regions"]["reed"]["town"] == "camp-reed"


def test_pack_upgrade_keeps_inventory_and_bonuses_for_existing_save(village):
    cmd(village, "wait")
    store = village.platform.store
    with store.transaction():
        data = store.repositories.metadata.get(Frontier.key)
        data["actors"]["hero"].update(capacity=10, bag=True, perks=["pack"], stock={"ration": 6, "plank": 4})
        store.repositories.metadata.set(Frontier.key, data)
    view = village.frontier_view("hero")
    assert view["actor"]["stock"] == {"ration": 6, "plank": 4}
    assert view["actor"]["capacity"] == 34
    cmd(village, "wait")
    persisted = store.repositories.metadata.get(Frontier.key)
    assert persisted["actors"]["hero"]["capacity"] == 34
    assert persisted["actors"]["field_hunter"]["capacity"] == 6


def test_travel_charges_time_and_only_long_expeditions_use_food(village):
    short = cmd(village, "travel", "reed")
    assert short["turn"] == 1
    assert short["actor"]["stock"]["ration"] == 1
    cmd(village, "return")
    other_town = cmd(village, "town", "hearth")
    assert other_town["turn"] == 2
    assert other_town["actor"]["stock"]["ration"] == 1
    cmd(village, "town", "riverbank")
    far = cmd(village, "travel", "mist")
    assert far["turn"] == 5
    assert far["actor"]["stock"]["ration"] == 0
    cmd(village, "return")
    with pytest.raises(FrontierConflict, match="库存不足"):
        cmd(village, "travel", "mist")
    assert village.frontier_view("hero")["turn"] == 5


def test_resident_availability_and_business_are_projected_from_world(village):
    view = village.frontier_view("hero")
    assert {key for key, npc in view["residents"].items() if npc["town"] == "riverbank"} == {
        "cook", "smith", "scout", "steward", "field_hunter"}
    with pytest.raises(FrontierConflict, match="不在这座镇"):
        cmd(village, "talk", "hearth_leader")
    talk = cmd(village, "talk", "cook")["actor"]["conversation"]
    assert talk["action"] == "shop" and "每件 3 金" in talk["text"]
    cmd(village, "town", "hearth")
    assert cmd(village, "talk", "hearth_leader")["actor"]["conversation"]["action"] == "town"


def test_monster_grade_rewards_and_advanced_meals(village):
    from sim2.platform.frontier.combat import loot
    from sim2.platform.frontier.progression import configure_region

    cmd(village, "wait")
    game = Frontier(village.platform, "hero")
    assert game.data["regions"]["mist"]["level"] > game.data["regions"]["reed"]["level"]
    region = game.data["regions"]["mist"]
    outcomes = [loot(region, str(seed)) for seed in range(100)]
    assert any("mirror" in row for row in outcomes)
    assert any("pearl" in row for row in outcomes)
    assert any("mirror" not in row and "pearl" not in row for row in outcomes)
    assert all(row["powder"] == 2 and row["film"] == 1 for row in outcomes)
    assert loot(region, "same encounter") == loot(region, "same encounter")
    high = {"biome": "high"}
    configure_region(game.cfg, high, 4)
    assert next(drop["percent"] for drop in high["bonus_loot"] if drop["item"] == "essence") == 12
    configure_region(game.cfg, high, 10)
    assert next(drop["percent"] for drop in high["bonus_loot"] if drop["item"] == "essence") == 24

    store = village.platform.store
    with store.transaction():
        saved = store.repositories.metadata.get(Frontier.key)
        saved["actors"]["hero"]["stock"].update(plume=1, meat=2, salt=1, mirror=1, pearl=1, plank=2)
        saved["actors"]["hero"]["cash"] = 16
        saved["actors"]["hero"]["health"] = 1
        store.repositories.metadata.set(Frontier.key, saved)
    view = cmd(village, "craft", "mirror_staff")
    assert view["actor"]["stock"]["mirror"] == 0 and view["gear"]["mirror_staff"]["grade"] == 3
    cmd(village, "equip", "mirror_staff")
    view = cmd(village, "craft", "roast")
    assert view["actor"]["stock"]["roast"] == 2
    view = cmd(village, "eat", "roast")
    assert view["actor"]["health"] == 6
    assert view["actor"]["meal"] == {"ward": 1, "echo_bonus": 2}
    cmd(village, "travel", "mist")
    cmd(village, "hunt")
    result = cmd(village, "move", "echo")
    assert result["actor"]["fight"] is None
    assert "造成 6 点伤害" in result["actor"]["last_move"]
    assert "meal" not in result["actor"]


def test_equipment_changes_actual_action_budget_and_guard(village):
    from sim2.platform.frontier.combat import begin, moves, step

    game = Frontier(village.platform, "hero")
    region = game.data["regions"]["mist"]
    gear = game.data["gear"]
    fight = begin("mist", region, game.actor)
    fight["focus"] = 1
    assert "echo" not in moves(region, fight)
    assert "echo" in moves(region, fight, gear["tide_bow"]["echo_cost"])
    step(region, gear["tide_bow"], 10, fight, "echo")
    assert (fight["focus"], fight["hp"]) == (0, 4)

    fight = begin("mist", region, game.actor)
    step(region, gear["reed_blade"], 9, fight, "probe")
    assert fight["hp"] == 4

    fight = begin("mist", region, game.actor)
    step(region, gear["lantern_pole"], 14, fight, "rest")
    step(region, gear["lantern_pole"], 14, fight, "rest")
    assert fight["ward"] == 2
    step(region, gear["lantern_pole"], 14, fight, "probe")
    assert (fight["ward"], fight["health"]) == (1, 6)


def test_review_projects_real_agenda_region_and_craft(village):
    opening = village.frontier_view("hero")["frontier_review"]
    assert (opening["next_review"], opening["surveys"], opening["latest"]) == (6, 0, None)
    view = cmd(village, "watch", quantity=6)
    review = view["frontier_review"]
    assert review["next_review"] == 12
    assert review["latest"]["gear"] in view["recipes"]
    assert review["latest"]["region"] in view["regions"]
    assert review["agenda"]["role"] == "director"


@pytest.mark.parametrize("move", ["probe", "echo", "rest", "flee"])
def test_third_region_defeat_rescues_hunter_with_unequipped_weapon(village, move):
    cmd(village, "watch", quantity=6)
    store = village.platform.store
    with store.transaction():
        state = store.repositories.metadata.get(Frontier.key)
        player = state["actors"]["hero"]
        player.update(region="wild-1", health=1, gear="bell", durability=10,
                      fight={"region": "wild-1", "hp": 5, "focus": 3, "beat": 3,
                             "seen": 0, "revealed": 1, "shadow": True, "observed": False, "health": 1},
                      stock={"staff": 1, "film": 1, "ration": 2})
        store.repositories.metadata.set(Frontier.key, state)

    result = cmd(village, "move", move)
    player = result["actor"]
    assert (player["region"], player["fight"], player["health"], player["gear"]) == ("", None, 3, "bell")
    assert player["stock"]["staff"] == 1 and player["stock"]["ration"] == 2 and player["stock"]["film"] == 0
    assert "守林人把你送回河湾" in player["last_move"]
    assert result["ground"]["items"] == {"film": 1}
    assert result["history"][-1]["kind"] == "rescue"

    returned = cmd(village, "travel", "wild-1")
    assert returned["turn"] < returned["ground"]["until"]
    recovered = cmd(village, "recover")
    assert recovered["actor"]["stock"]["film"] == 1
    assert recovered["ground"] is None

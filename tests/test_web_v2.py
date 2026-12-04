"""V2 browser tests against the real Python API and bundled static entry points."""

from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
from shutil import copytree
from threading import Thread

import pytest
import yaml

from sim2.api.http import ControlHTTPServer
from sim2.api.service import ControlService
from sim2.api.web import web_asset
from sim2.bootstrap.manifest import declared_files
from sim2.bootstrap.service import create_instance
from test_web_first_visit import WORLDS, browser  # noqa: F401 - shared Chromium fixture


pytestmark = pytest.mark.skipif(
    web_asset("/v2/") is None,
    reason="Build the V2 client with npm --prefix frontend run build",
)


@contextmanager
def live_server(root: Path, database=None, authoring_root=WORLDS):
    with ControlHTTPServer(
        ("127.0.0.1", 0), database, runtime_root=root, authoring_root=authoring_root,
        runtime_provider_factory=lambda _: {},
    ) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server, f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.parametrize("width", [360, 1280])
def test_player_moves_and_resumes_after_refresh(tmp_path, browser, width):
    database = create_instance(WORLDS / "gate_town", "town", tmp_path)
    with live_server(tmp_path, database) as (server, url):
        page = browser.new_page(viewport={"width": width, "height": 840})
        failures = []
        page.on("pageerror", lambda error: failures.append(str(error)))
        try:
            page.goto(url + "/v2/")
            page.get_by_label("角色名").fill("行旅")
            page.get_by_role("button", name="进入世界", exact=True).click()
            page.get_by_role("heading", name="门前广场", exact=True).wait_for()
            stage = page.get_by_role("region", name="地点现场")
            assert stage.get_by_role("button", name="郑洛").is_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.get_by_role("button", name="前往 南巷驿舍").first.click()
            page.get_by_role("button", name="确认行动").click()
            page.get_by_role("heading", name="南巷驿舍", exact=True).wait_for()
            assert server.control.platform.store.repositories.metadata.get("world_minute") == 3
            page.reload()
            page.get_by_role("heading", name="南巷驿舍", exact=True).wait_for()
            page.get_by_role("link", name="我的角色").click()
            page.get_by_role("heading", name="行旅", exact=True).wait_for()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert failures == []
        finally:
            page.close()


def test_desktop_player_can_wait_on_scene_and_return_from_character_and_journal(tmp_path, browser):
    database = create_instance(WORLDS / "gate_town", "town", tmp_path)
    with live_server(tmp_path, database) as (server, url):
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        try:
            page.goto(url + "/v2/")
            page.get_by_label("角色名").fill("行旅")
            page.get_by_role("button", name="进入世界", exact=True).click()
            nav = page.get_by_role("navigation", name="游戏页面")
            controls = page.get_by_role("region", name="当前任务")
            wait = controls.get_by_role("button", name="等待", exact=True)
            wait.wait_for()
            assert wait.evaluate("el => el.getBoundingClientRect().bottom <= innerHeight")
            topbar = page.locator(".topbar")
            background = topbar.evaluate("el => getComputedStyle(el).backgroundColor")
            assert controls.get_by_role("spinbutton").evaluate("el => getComputedStyle(el).backgroundColor") == background
            for tab, title in [("我的角色", "随身物品"), ("手记", "地方见闻")]:
                nav.get_by_role("link", name=tab).click()
                page.get_by_role("heading", name=title).wait_for()
                assert topbar.evaluate("el => getComputedStyle(el).backgroundColor") == background
                assert nav.get_by_role("link", name=tab).get_attribute("aria-current") == "page"
            nav.get_by_role("link", name="现场").click()
            controls.get_by_role("spinbutton").fill("5")
            wait.click()
            controls.get_by_role("status").get_by_text("经过了 5 分钟。", exact=False).wait_for()
            assert server.control.platform.store.repositories.metadata.get("world_minute") == 5
            page.get_by_role("button", name="前往 南巷驿舍").first.click()
            page.get_by_role("button", name="确认行动").click()
            page.get_by_role("heading", name="南巷驿舍", exact=True).wait_for()
        finally:
            page.close()


def test_desktop_registers_gate_plot_with_a_target_guidance_string(tmp_path, browser):
    database = create_instance(WORLDS / "gate_town", "plot", tmp_path)
    with live_server(tmp_path, database) as (server, url):
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        try:
            page.goto(url + "/v2/")
            page.get_by_label("角色名").fill("铺主")
            page.get_by_role("button", name="进入世界", exact=True).click()
            page.get_by_role("heading", name="门前广场", exact=True).wait_for()
            service = server.control
            player_id = next(entity["id"] for entity in service.platform.store.repositories.entities.list_agents()
                             if entity.get("role") == "player")
            view = service.player_view(player_id)
            action = next(action for action in view["actions"] if action["ref"] == "behavior:claim_gate_plot")
            assert isinstance(action["target"], str) and action["target"]
            button = page.get_by_role("button", name="登记门前铺地 · 180 分")
            if not button.first.is_visible():
                page.get_by_role("button", name="全部行动", exact=True).click()
            button.first.click()
            dialog = page.get_by_role("dialog", name="登记门前铺地 · 180 分")
            dialog.get_by_text("门前铺地使用权 × 1（预留）").wait_for()
            with page.expect_request(lambda request: request.method == "POST" and request.url.endswith("/actions")) as sent:
                dialog.get_by_role("button", name="确认行动").click()
            assert sent.value.post_data_json["target"] == {}
            page.get_by_text("行动已完成", exact=True).wait_for()
            updated = service.player_view(player_id)
            assert updated["world_properties"]["plot_owner"] == player_id
            assert updated["inventory"]["coin"] == view["inventory"]["coin"] - 180
            receipt, = service.platform.store.repositories.events.recent_events_by_types(["town.plot_leased"])
            assert receipt["paid"] == 180
        finally:
            page.close()


def test_authoring_round_trip_preserves_real_package_files_and_artwork(tmp_path, browser):
    authoring = tmp_path / "worlds"
    source = authoring / "gate_town"
    copytree(WORLDS / "gate_town", source)
    database = create_instance(source, "editor", tmp_path)
    with live_server(tmp_path, database, authoring_root=authoring) as (server, url):
        page = browser.new_page()
        try:
            page.goto(url + "/v2/admin.html#owner=" + server.operator_token)
            page.get_by_role("link", name="世界编辑器").click()
            select = page.get_by_label("打开世界包")
            select.locator("option", has_text="门下小镇").wait_for(state="attached")
            select.select_option(str(source))
            page.get_by_role("button", name="manifest.yaml", exact=True).click()
            editor = page.get_by_label("草稿源码")
            assert editor.input_value()
            editor.fill(editor.input_value() + "\n# V2 round-trip verification\n")
            page.get_by_role("button", name="编译检查").click()
            page.get_by_text("检查通过", exact=True).wait_for()
            page.get_by_label("输出目录").fill("copy")
            page.get_by_role("button", name="发布世界包", exact=True).click()
            page.get_by_text("已发布到", exact=False).wait_for()
            output = authoring / "copy"
            assert (output / "manifest.yaml").read_text().endswith("# V2 round-trip verification\n")
            manifest = yaml.safe_load((source / "manifest.yaml").read_text())
            for name in declared_files(manifest, source):
                if name != "manifest.yaml":
                    assert (output / name).read_bytes() == (source / name).read_bytes()
        finally:
            page.close()


def test_player_reconciles_snapshot_and_discards_switched_world(tmp_path, browser):
    database = create_instance(WORLDS / "gate_town", "first-world", tmp_path)
    create_instance(WORLDS / "starter_village", "second-world", tmp_path)
    with live_server(tmp_path, database) as (server, url):
        page = browser.new_page()
        try:
            page.goto(url + "/v2/")
            page.get_by_label("角色名").fill("回档旅客")
            page.get_by_role("button", name="进入世界", exact=True).click()
            page.get_by_text("实时同步", exact=True).wait_for()
            page.get_by_role("heading", name="门前广场", exact=True).wait_for()
            snapshot = server.snapshot_create({"label": "起点"})["snapshot_id"]
            page.get_by_role("button", name="前往 南巷驿舍").first.click()
            page.get_by_role("button", name="确认行动").click()
            page.get_by_role("heading", name="南巷驿舍", exact=True).wait_for()
            page.get_by_role("button", name="等待", exact=True).wait_for()
            restored = server.snapshot_restore({"snapshot_id": snapshot})
            assert restored["status"] == "ok", restored
            page.get_by_role("heading", name="门前广场", exact=True).wait_for()
            assert server.activate_instance({"instance_id": "second-world"})["status"] == "accepted"
            page.get_by_text("当前实例已切换", exact=False).wait_for()
            page.get_by_label("角色名").wait_for()
            assert page.get_by_role("heading", name="门前广场", exact=True).count() == 0
        finally:
            page.close()


def test_empty_lobby_creates_world_and_recovers_lost_entry_response(tmp_path, browser):
    with live_server(tmp_path) as (server, url):
        page = browser.new_page()
        try:
            page.goto(url + "/v2/")
            page.get_by_role("button", name="门下小镇", exact=False).first.click()
            page.get_by_role("button", name="创建并打开", exact=True).click()
            page.get_by_label("角色名").fill("初来者")
            intercepted = []

            def drop_reply(route):
                response = route.fetch()
                data = response.json()
                intercepted.append({key: data.get(key) for key in ("status", "player_id", "failed_check")})
                if data["status"] == "accepted":
                    route.abort()
                else:
                    route.fulfill(response=response)

            page.route("**/api/v1/player/enter", drop_reply)
            page.get_by_role("button", name="进入世界", exact=True).click()
            page.get_by_role("alert").wait_for()
            assert [reply["status"] for reply in intercepted] == ["accepted", "accepted"], intercepted
            page.unroute("**/api/v1/player/enter", drop_reply)
            page.reload()
            page.get_by_role("button", name="继续 初来者", exact=True).click()
            page.get_by_role("heading", name="门前广场", exact=True).wait_for()
            assert intercepted[0]["player_id"] == intercepted[1]["player_id"]
            assert [player["id"] for player in server.player_entry()["players"]] == [intercepted[0]["player_id"]]
        finally:
            page.close()


def test_phone_conversation_accepts_real_water_trade(tmp_path, browser):
    from test_gate_town import PLAYER, stage_inn_actor
    from test_gate_town_pump_promise import PUMP, begin_lesson, do

    database = create_instance(WORLDS / "gate_town", "water-trade", tmp_path)
    with closing(ControlService(database)) as service:
        service.enter_player(PLAYER, "entrepreneur", "叶枫")
        begin_lesson(service)
        stage_inn_actor(service, PLAYER, "old_workshop")
        do(service, "ask_pump_lesson_first")
        stage_inn_actor(service, PLAYER, "water_court")
        stage_inn_actor(service, PUMP, "water_court", {"water": 2}, rested=True)
        initial = service.platform.store.repositories.entities.get_agent(PLAYER)["inventory"]

    with live_server(tmp_path, database) as (server, url):
        page = browser.new_page(viewport={"width": 360, "height": 840}, is_mobile=True)
        try:
            page.goto(url + "/v2/#owner=" + server.operator_token)
            page.get_by_role("button", name="继续 叶枫", exact=True).click()
            page.get_by_role("button", name="苏陶", exact=False).first.click()
            panel = page.get_by_role("dialog", name="苏陶")
            panel.get_by_label("和苏陶交谈").fill("能匀我一份随身的水吗？")
            panel.get_by_role("button", name="发送", exact=True).click()
            panel.get_by_role("button", name="接受", exact=True).click()
            panel.get_by_text("交易已完成", exact=True).wait_for()
            inventory = server.control.platform.store.repositories.entities.get_agent(PLAYER)["inventory"]
            assert inventory["coin"] == initial["coin"] - 5
            assert inventory["water"] == initial["water"] + 1
        finally:
            page.close()


def test_desktop_world_watch_receives_agent_changes_while_player_stands_still(tmp_path, browser):
    database = create_instance(WORLDS / "gate_town", "world-watch", tmp_path)
    with live_server(tmp_path, database) as (server, url):
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        try:
            page.goto(url + "/v2/")
            page.get_by_label("角色名").fill("看客")
            page.get_by_role("button", name="进入世界", exact=True).click()
            page.get_by_text("实时同步", exact=True).wait_for()
            watch = page.get_by_role("region", name="世界动向", exact=True)
            watch.wait_for()
            platform = server.control.platform
            with platform.store.transaction():
                platform.store.repositories.events.append_event("town.construction", "accountant_zhengluo", 0, {
                    "location_id": "gate_square", "summary": "广场边的路面已经修好。",
                })
            place = platform.submit_entity_proposal("god", {
                "entity_type": "location", "name": "南巷空院", "description": "院子和通路可查。",
                "state": {"routes": ["south_inn"], "route_distances": {"south_inn": 4}, "public": True, "safe": True},
            })
            assert place["status"] == "accepted", place
            watch.get_by_role("heading", name="南巷空院", exact=True).wait_for(timeout=12000)
            page.get_by_role("region", name="地点现场").get_by_text("广场边的路面已经修好。").wait_for()
            summary = "南巷空院已连通，可以沿驿舍旁的路去察看房间。"
            beat = platform.submit_story_beat("story", {"beat": "南巷空院", "summary": summary},
                                              source_event_ids=[place["event_id"]])
            assert beat["status"] == "accepted", beat
            watch.get_by_text(summary, exact=True).first.wait_for(timeout=12000)
            watch.get_by_text("承接 · 南巷空院", exact=True).wait_for()
            assert page.get_by_role("heading", name="门前广场", exact=True).is_visible()
            watch.get_by_role("button", name="在地图上查看南巷空院", exact=True).click()
            page.get_by_role("dialog", name="世界地图").get_by_text("标记地点 · 南巷空院").wait_for()
        finally:
            page.close()


def test_desktop_follows_natural_opening_news_to_the_workshop(tmp_path, browser):
    database = create_instance(WORLDS / "gate_town", "opening-news", tmp_path)
    with live_server(tmp_path, database) as (server, url):
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        try:
            page.goto(url + "/v2/")
            page.get_by_label("角色名").fill("旅人")
            page.get_by_role("button", name="进入世界", exact=True).click()
            watch = page.get_by_role("region", name="世界动向", exact=True)
            watch.get_by_role("heading", name="旧货门待修，去石湾请走陆路。").wait_for()
            platform = server.control.platform
            assert platform.run(120, providers={}).end_minute == 120
            watch.get_by_role("heading", name="苏陶已托学费，等唐真腾工台").wait_for()
            watch.get_by_role("button", name="在地图上查看旧站修具台").click()
            map_dialog = page.get_by_role("dialog", name="世界地图")
            map_dialog.get_by_text("标记地点 · 旧站修具台").wait_for()
            page.keyboard.press("Escape")
            watch.get_by_role("button", name="先到北棚货场", exact=True).click()
            page.get_by_role("button", name="确认行动").click()
            page.get_by_role("heading", name="北棚货场", exact=True).wait_for()
            watch.get_by_role("button", name="前往旧站修具台", exact=True).click()
            page.get_by_role("button", name="确认行动").click()
            stage = page.get_by_role("region", name="地点现场")
            stage.get_by_role("heading", name="旧站修具台", exact=True).wait_for()
            artwork = (WORLDS / "gate_town" / "assets" / "old-workshop.webp").read_bytes()
            assert stage.evaluate(r"""async (el, digest) => {
                const source = getComputedStyle(el).backgroundImage.match(/url\("(.*?)"\)/)?.[1];
                if (!source?.endsWith(`/world-art/${digest}.webp`)) return false;
                const picture = new Image();
                picture.src = source;
                await picture.decode();
                return picture.naturalWidth > 0;
            }""", sha256(artwork).hexdigest())
            watch.get_by_role("button", name="替苏陶开口", exact=False).click()
            page.get_by_role("dialog", name="替苏陶开口", exact=False).get_by_role("button", name="确认行动").wait_for()
        finally:
            page.close()


def test_desktop_watch_shows_two_agendas_and_reads_the_continuing_chapter(tmp_path, browser):
    from sim2.platform.director_agenda import DirectorAgenda

    database = create_instance(WORLDS / "gate_town", "parallel-world-watch", tmp_path)
    with live_server(tmp_path, database) as (server, url):
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        try:
            page.goto(url + "/v2/")
            page.get_by_label("角色名").fill("镇上看客")
            page.get_by_role("button", name="进入世界", exact=True).click()
            page.get_by_text("实时同步", exact=True).wait_for()
            platform = server.control.platform
            repo = platform.store.repositories
            with platform.store.transaction():
                evolution = repo.metadata.get("evolution")
                director = evolution.get("evolution", evolution)["director"]
                director.update(autonomous_agenda=True, agenda_max_active=8, cadence_minutes=1)
                repo.metadata.set("evolution", evolution)
                repo.metadata.set("world_minute", 1)
                order = repo.events.append_event("town.thermal_ordered", "innkeeper", 1, {"location_id": "south_inn"})
                shortage = repo.events.append_event("town.shortage", None, 1, {"location_id": "river_kitchen"})
                repo.events.append_event("town.public_tea_sale", "innkeeper", 1, {"location_id": "south_inn", "paid": 40})

            class Director:
                def complete_json(self, **kwargs):
                    return {"changes": [
                        {"op": "open", "question": "茶桶会带来新生意吗？", "reason": "驿舍已经下单。",
                         "evidence_ids": [order], "subjects": ["south_inn"],
                         "observe": [{"event": "town.public_tea_sale", "label": "茶钱到账",
                                      "match": {"location_id": "south_inn"}}]},
                        {"op": "open", "question": "炊坊什么时候能恢复供给？", "reason": "炊坊报告短缺。",
                         "evidence_ids": [shortage], "subjects": ["river_kitchen"]},
                    ]}

            first, _ = platform.plan_structure_with_provider(Director(), 1)["agenda_opened"]
            agenda = DirectorAgenda(platform)
            result = platform.submit_story_beat("story", {"beat": "等一位茶客", "summary": "驿舍在等愿意付钱的茶客。"},
                                               source_event_ids=[agenda.state()["issues"][first]["event_id"]])
            assert result["status"] == "accepted", result
            watch = page.get_by_role("region", name="世界动向")
            watch.get_by_role("heading", name="茶桶会带来新生意吗？").wait_for()
            watch.get_by_role("heading", name="炊坊什么时候能恢复供给？").wait_for()
            with platform.store.transaction():
                repo.metadata.set("world_minute", 2)
                sale = repo.events.append_event("town.public_tea_sale", "innkeeper", 2, {"location_id": "south_inn", "paid": 40})
            platform.plan_structure(2)
            class Confirm:
                def complete_json(self, **kwargs):
                    return {"changes": [{"op": "resolve", "id": first, "receipt_ids": [sale],
                                         "version": agenda.state()["issues"][first]["version"],
                                         "coverage": "complete", "outcome_kind": "payment",
                                         "reason": "驿舍实收茶钱。"}]}
            assert platform.plan_structure_with_provider(Confirm(), 2)["status"] == "response"
            final = platform.submit_story_beat("story", {"beat": "一笔茶钱", "summary": "驿舍已经收到茶钱。"},
                                              source_event_ids=[agenda.state()["issues"][first]["event_id"]])
            assert final["status"] == "accepted", final
            watch.get_by_role("heading", name="一笔茶钱").wait_for()
            receipt = watch.get_by_role("article").filter(has=page.get_by_role("heading", name="一笔茶钱"))
            receipt.get_by_role("link", name="翻到这条故事").click()
            assert "#journal/" in page.url
            index = page.get_by_role("navigation", name="故事目录")
            assert index.get_by_role("link", name="茶桶会带来新生意吗？").get_attribute("aria-current") == "page"
            first_chapter = page.get_by_role("heading", name="等一位茶客")
            last_chapter = page.get_by_role("heading", name="一笔茶钱")
            first_chapter.wait_for()
            last_chapter.wait_for()
            assert first_chapter.bounding_box()["y"] < last_chapter.bounding_box()["y"]
            chapter = page.get_by_role("article").filter(has=last_chapter)
            chapter.get_by_text("事件依据", exact=True).click()
            chapter.get_by_text(f"#{sale}", exact=False).wait_for()
            page.reload()
            last_chapter.wait_for()
            index.get_by_role("link", name="炊坊什么时候能恢复供给？").click()
            page.get_by_role("heading", name="炊坊什么时候能恢复供给？").wait_for()
            assert not last_chapter.is_visible()
        finally:
            page.close()


def test_desktop_map_to_counter_with_sale_quantities_and_owner_receipts(tmp_path, browser):
    from sim2.intents.models import BehaviorIntent

    database = create_instance(WORLDS / "gate_town", "v2-counter", tmp_path)
    with live_server(tmp_path, database) as (server, url):
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(12000)
        try:
            page.goto(url + "/v2/")
            page.get_by_label("角色名").fill("铺主")
            page.get_by_role("button", name="进入世界", exact=True).click()
            page.get_by_role("heading", name="门前广场", exact=True).wait_for()
            service = server.control
            platform = service.platform
            repo = platform.store.repositories
            owner = next(row["id"] for row in repo.entities.list_agents() if row.get("role") == "player")
            with platform.store.transaction():
                person = repo.entities.get_agent(owner)
                person["initial_state"]["stamina"] = 40.90000000000092
                person["inventory"].update(meal=4, cloth=0)
                repo.entities.update_agent(owner, person)
                tick = platform._services["tick"]
                for key, value in {"plot_owner": owner, "plot_stage": 3, "plot_capacity": 6, "wild_herbs": 4}.items():
                    tick.set_world_property(key, value)
            page.reload()
            nav = page.get_by_role("navigation", name="游戏页面")
            nav.get_by_role("link", name="我的角色").click()
            page.get_by_text("40.9%", exact=True).first.wait_for()
            assert not page.get_by_text("40.90000000000092%", exact=True).count()
            assert not page.locator(".character-sheet .inventory-list").get_by_text("麻布", exact=True).count()
            goals = page.locator(".character-sheet section").filter(has=page.get_by_role("heading", name="追求与目标", exact=True))
            goals.get_by_role("button", name="采两份野生药草", exact=False).first.wait_for()
            assert "{" not in goals.inner_text()
            assert not goals.get_by_role("button", name="查看选择").count()
            nav.get_by_role("link", name="经营").click()
            page.get_by_role("button", name="前往门前铺地", exact=True).click()
            locations = page.get_by_role("group", name="地图地点")
            locations.get_by_role("button", name="门前铺地", exact=False).press("Enter")
            page.get_by_role("button", name="确认行动").click()
            page.locator(".summary-strip").get_by_text("门前铺地", exact=False).wait_for()

            counter = page.get_by_role("heading", name="钱柜与货架").locator("..")
            def transact(action, value, limit):
                counter.get_by_role("button", name=action, exact=False).click()
                modal = page.get_by_role("dialog")
                modal.get_by_text(f"当前最多可操作 {int(limit)}", exact=True).wait_for()
                modal.get_by_role("spinbutton").fill(str(value))
                modal.get_by_role("button", name="确认行动").click()
                modal.wait_for(state="hidden")
                page.get_by_text("行动已完成", exact=True).wait_for()

            funds = repo.entities.get_agent(owner)["inventory"]["coin"]
            transact("向钱柜存入周转金", 27, funds)
            transact("从钱柜提取货款", 7, 27)
            transact("上架温饭", 3, 4)
            transact("从柜台取回温饭", 1, 3)
            assert repo.metadata.world_properties()["plot_meals"] == 2
            assert repo.metadata.world_properties()["plot_funds"] == 20

            buyer = "cook_xunlian"
            if repo.entities.get_agent(buyer)["initial_state"].get("active_behavior_id"):
                platform.interrupt_behavior(buyer, "test shop customer")
            with platform.store.transaction():
                actor = repo.entities.get_agent(buyer)
                actor["initial_state"]["location_id"] = "gate_shop_plot"
                actor["needs"]["satiety"] = 40
                repo.entities.update_agent(buyer, actor)
            intent = BehaviorIntent.from_json({"behavior_ref": "buy_plot_meal"}, actor_id=buyer)
            sale = platform.submit_behavior(intent)
            assert sale["status"] == "accepted", sale
            for _ in range(10):
                platform.step()
                if not repo.entities.get_agent(buyer)["initial_state"].get("active_behavior_id"):
                    break
            page.get_by_text("+35 分", exact=True).wait_for()
            transact("从钱柜提取货款", 35, 55)
            page.locator(".summary-strip").get_by_text(f"{int(funds + 15)} 城币", exact=False).wait_for()
            assert repo.entities.get_agent(owner)["inventory"]["coin"] == funds + 15
            nav.get_by_role("link", name="现场", exact=True).click()
            watch = page.get_by_role("region", name="世界动向")
            receipt = watch.get_by_role("article").filter(has=page.get_by_role("heading", name="门前铺面收款", exact=True))
            receipt.get_by_text("实付 35 分", exact=True).wait_for()
        finally:
            page.close()


def test_desktop_repeat_harvest_shows_exhausted_stock(tmp_path, browser):
    database = create_instance(WORLDS / "gate_town", "v2-harvest", tmp_path)
    with live_server(tmp_path, database) as (server, url):
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(12000)
        try:
            page.goto(url + "/v2/")
            page.get_by_label("角色名").fill("采药人")
            page.get_by_role("button", name="进入世界", exact=True).click()
            page.get_by_role("heading", name="门前广场", exact=True).wait_for()
            platform = server.control.platform
            repo = platform.store.repositories
            player = next(row["id"] for row in repo.entities.list_agents() if row.get("role") == "player")
            with platform.store.transaction():
                actor = repo.entities.get_agent(player)
                actor["initial_state"]["location_id"] = "reed_fields"
                repo.entities.update_agent(player, actor)
                platform._services["tick"].set_world_property("wild_herbs", 4)
            page.reload()
            page.get_by_role("button", name="全部行动", exact=True).click()
            page.get_by_role("button", name="采两份野生药草", exact=False).first.click()
            page.get_by_role("button", name="确认行动").click()
            repeat = page.get_by_role("button", name="再采两份野生药草", exact=True)
            repeat.click(timeout=30000)
            page.get_by_role("button", name="确认行动").click()
            page.get_by_text("野草药还没长够一批", exact=False).wait_for(timeout=30000)
            assert repeat.is_disabled()
            assert repo.entities.get_agent(player)["inventory"]["herb"] == 4
            assert repo.metadata.world_properties()["wild_herbs"] == 0
        finally:
            page.close()

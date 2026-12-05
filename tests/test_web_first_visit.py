"""Player-facing checks at actual desktop and phone viewport sizes."""

from contextlib import closing, contextmanager
from pathlib import Path
from shutil import which
from threading import Thread
from urllib.parse import urlsplit

import pytest

from sim2.api.http import ControlHTTPServer
from sim2.api.runtime_supervisor import RuntimeSupervisor
from sim2.api.service import ControlService
from sim2.bootstrap.service import create_instance

pw = pytest.importorskip("playwright.sync_api")
WORLDS = Path(__file__).parents[1] / "worlds"


@pytest.fixture(scope="module")
def browser():
    with pw.sync_playwright() as playwright:
        executable = which("google-chrome") or which("chromium") or playwright.chromium.executable_path
        if not Path(executable).exists():
            pytest.skip("A Chromium browser is required for viewport checks")
        browser = playwright.chromium.launch(executable_path=executable)
        yield browser
        browser.close()


@contextmanager
def server_url(tmp_path: Path, database: Path | None = None):
    # Viewport assertions measure UI behavior. Local provider credentials must
    # not add live network calls to a button click or change its outcome.
    with ControlHTTPServer(("127.0.0.1", 0), database, runtime_root=tmp_path, authoring_root=WORLDS,
                           runtime_provider_factory=lambda _: {}) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            owner = f"/#owner={server.operator_token}" if database and server.player_entry().get("players") else ""
            yield f"http://127.0.0.1:{server.server_port}{owner}"
        finally:
            server.shutdown()
            thread.join()


def test_open_player_page_refreshes_after_snapshot_restore(tmp_path, browser):
    database = create_instance(WORLDS / "starter_village", "rewind", tmp_path)
    server = ControlHTTPServer(("127.0.0.1", 0), database, runtime_root=tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    page = browser.new_page()
    try:
        assert server.control.enter_player("hero", "courier", "回档主角")["status"] == "accepted"
        page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
        page.get_by_role("button", name="继续 回档主角").first.click()
        page.wait_for_function("async () => (await import('/js/core.js')).state.streamConnected")
        saved = server.snapshot_create({"label": "opening"})["snapshot_id"]
        page.evaluate("Object.defineProperty(document, 'hidden', {configurable: true, value: true})")
        with server.control.platform.store.transaction():
            server.control.platform.store.repositories.metadata.set("world_minute", 85)
        page.evaluate("""() => {
            delete document.hidden;
            document.dispatchEvent(new Event('visibilitychange'));
        }""")
        page.wait_for_function("async () => (await import('/js/core.js')).state.view?.world_time.minute === 85")

        assert server.snapshot_restore({"snapshot_id": saved})["status"] == "ok"
        page.wait_for_function("async () => (await import('/js/core.js')).state.view?.world_time.minute === 0")
        with server.control.platform.store.transaction():
            server.control.platform.store.repositories.metadata.set("world_minute", 1)
            server.control.platform.store.repositories.events.append_event("story.beat.activated", None, 1, {})
        page.wait_for_function("async () => (await import('/js/core.js')).state.view?.world_time.minute === 1")
    finally:
        page.close()
        server.close()
        thread.join(timeout=5)


def test_gate_town_resume_shows_owned_businesses_and_an_affordable_next_step(tmp_path, browser):
    database = create_instance(WORLDS / "gate_town", "town-resume-businesses", tmp_path)
    with closing(ControlService(database)) as service:
        assert service.enter_player("hero", "entrepreneur", "叶枫")["status"] == "accepted"
        store = service.platform.store
        with store.transaction():
            player = store.repositories.entities.get_agent("hero")
            player["initial_state"]["location_id"] = "water_court"
            player["inventory"]["coin"] = 108
            store.repositories.entities.update_agent("hero", player)
            tick = service.platform._services["tick"]
            for key, value in {
                "farm_open": 1, "first_food": 1, "farm_managed": 1, "holding_farm_cash": 205,
                "public_food": 16, "inn_food": 10, "plot_stage": 2, "plot_owner": "hero", "canal_upgrade": 1,
            }.items():
                tick.set_world_property(key, value)
            store.repositories.events.append_event("town.construction", "hero", 0, {
                "action_id": "build_canal", "location_id": "water_court", "summary": "药圃引水渠已验收。",
            })
    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 叶枫").first.click()
            brief = page.locator("#venture-brief")
            pw.expect(brief).to_contain_text("手上的生意")
            pw.expect(brief).to_contain_text("药圃引水渠已验收")
            pw.expect(brief).to_contain_text("公仓有 16 份饭，南巷有 10 份")
            pw.expect(brief).to_contain_text("店账有 205 分")
            pw.expect(brief).to_contain_text("1 件修具、2 卷布和 60 分")
            top_up = brief.get_by_role("button", name="补足荀莲", exact=False)
            pw.expect(top_up).to_be_enabled()
            pw.expect(top_up).to_contain_text("付 30 分")
            pw.expect(page.locator("#opportunity-title")).to_have_text("宋桥把挂招牌的位置留给了你")
            pw.expect(page.locator("#change-pursuit")).to_be_visible()
            pw.expect(page.locator("#mobile-action-bar")).to_be_hidden()
            assert page.locator("#scene-art").bounding_box()["y"] < brief.bounding_box()["y"]
            brief.get_by_role("button", name="仅规则推进", exact=False).click()
            pw.expect(page.locator("#settings-provider")).to_be_visible()
            page.locator("#settings-close").click()
            top_up.click()
            pw.expect(page.locator("#summary-stats")).to_contain_text("78 分", timeout=25000)
            brief.get_by_role("button", name="查看门前铺地").click()
            pw.expect(page.locator("#holdings-tabs button[aria-pressed='true']")).to_contain_text("门前铺地")
        finally:
            page.close()


def test_gate_town_counter_quantities_reconcile_in_place(tmp_path, browser):
    database = create_instance(WORLDS / "gate_town", "town-counter-quantities", tmp_path)
    with closing(ControlService(database)) as service:
        assert service.enter_player("hero", "entrepreneur", "铺主")["status"] == "accepted"
        store = service.platform.store
        with store.transaction():
            person = store.repositories.entities.get_agent("hero")
            person["inventory"].update(meal=2, medicine=3)
            store.repositories.entities.update_agent("hero", person)
            tick = service.platform._services["tick"]
            for key, value in {"plot_owner": "hero", "plot_stage": 3, "plot_capacity": 6, "plot_meals": 3,
                               "plot_has_workbench": 1}.items():
                tick.set_world_property(key, value)
    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(15000)
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 铺主").first.click()
            page.locator("#open-map").click()
            page.locator("#map-canvas").get_by_role("button", name="门前铺地 可前往").click()
            pw.expect(page.locator("#scene-title")).to_have_text("门前铺地", timeout=25000)
            page.get_by_role("button", name="经营", exact=True).click()
            card = page.locator('[data-plot="gate_plot"]')
            card.get_by_text("材料估值 100 分 · 满售毛利 110 分（52.4%）").click()
            pw.expect(card.get_by_text("每份 35 分，6 份全部售出共 210 分。")).to_be_visible()
            counter = card.get_by_role("region", name="钱柜与货架")

            def balance(name, value):
                metric = card.get_by_text(name, exact=True).locator("..").locator("dd")
                pw.expect(metric).to_have_text(value, timeout=15000)

            def transact(name, value, maximum):
                button = counter.get_by_role("button", name=name, exact=False)
                if maximum is not None:
                    pw.expect(button).to_contain_text(f"当前最多可操作 {maximum}")
                button.click()
                dialog = page.get_by_role("dialog")
                field = dialog.get_by_role("spinbutton")
                if maximum is not None:
                    pw.expect(field).to_have_attribute("max", str(maximum))
                    field.fill(str(maximum + 1))
                    assert not field.evaluate("field => field.checkValidity()")
                field.fill(str(value))
                field.press("Enter")
                dialog.wait_for(state="hidden")

            transact("向钱柜存入周转金", 27, None)
            balance("钱柜实收", "27 分")
            transact("从钱柜提取货款", 7, 27)
            balance("钱柜实收", "20 分")

            stale_view = page.evaluate("async () => (await import('/js/core.js')).state.view")
            faults = []

            def interrupt_settlement(route):
                response = route.fetch()
                fresh = response.json()
                if fresh["world_properties"]["plot_medicine"] == 2 and len(faults) < 2:
                    faults.append(fresh["server_minute"])
                    if len(faults) == 1:
                        route.fulfill(response=response, json={**stale_view, "ui_key": fresh["ui_key"]})
                    else:
                        route.fulfill(status=503, json={"message": "柜台暂时无法读取"})
                else:
                    route.fulfill(response=response)

            path = "**/api/v1/player/*/view?*"
            page.route(path, interrupt_settlement)
            transact("上架疗剂", 2, 3)
            balance("疗剂", "2 份")
            balance("行囊疗剂", "1 份")
            assert len(faults) == 2
            page.unroute(path, interrupt_settlement)
            transact("从柜台取回疗剂", 1, 2)
            balance("疗剂", "1 份")
            balance("行囊疗剂", "2 份")
            transact("从柜台取回温饭", 1, 3)
            balance("温饭", "2 份")
            balance("行囊温饭", "3 份")
            transact("上架温饭", 2, 3)
            balance("温饭", "4 份")
            balance("行囊温饭", "1 份")
            pw.expect(card.get_by_role("button", name="在柜边等客", exact=False)).to_be_enabled()
        finally:
            page.close()


def test_gate_town_follows_public_agendas_from_scene_to_journal(tmp_path, browser):
    from sim2.platform.director_agenda import DirectorAgenda

    database = create_instance(WORLDS / "gate_town", "town-story-threads", tmp_path)
    with ControlHTTPServer(("127.0.0.1", 0), database, runtime_root=tmp_path,
                           runtime_provider_factory=lambda _: {}) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        try:
            page.goto(f"http://127.0.0.1:{server.server_port}")
            page.locator("#entry-name").fill("镇上看客")
            page.locator("#entry-submit").click()
            page.wait_for_function("async () => (await import('/js/core.js')).state.streamConnected")
            platform = server.control.platform
            repo = platform.store.repositories
            with platform.store.transaction():
                evolution = repo.metadata.get("evolution")
                director = evolution.get("evolution", evolution)["director"]
                director.update(autonomous_agenda=True, agenda_max_active=8, cadence_minutes=1)
                repo.metadata.set("evolution", evolution)
                repo.metadata.set("world_minute", 1)
                pump = repo.events.append_event("town.pump_checked", "pump_hand", 1, {"location_id": "water_court"})
                mine = repo.events.append_event("town.ore_delivered", None, 1, {"location_id": "stone_bay"})
                order = repo.events.append_event("town.thermal_ordered", "innkeeper", 1, {"location_id": "south_inn"})
                shortage = repo.events.append_event("town.shortage", None, 1, {"location_id": "river_kitchen"})
                repo.events.append_event("town.public_tea_sale", "innkeeper", 1, {"location_id": "south_inn", "paid": 40})

            class Director:
                def complete_json(self, **kwargs):
                    return {"changes": [
                        {"op": "open", "question": "水庭会再次检泵吗？", "reason": "水庭刚检查了泵。",
                         "evidence_ids": [pump], "subjects": ["water_court"]},
                        {"op": "open", "question": "石湾能持续收矿吗？", "reason": "石湾已有一批矿。",
                         "evidence_ids": [mine], "subjects": ["stone_bay"]},
                        {"op": "open", "question": "茶桶会带来新生意吗？", "reason": "驿舍已经下单。",
                         "evidence_ids": [order], "subjects": ["south_inn"],
                         "observe": [{"event": "town.public_tea_sale", "label": "茶钱到账",
                                      "match": {"location_id": "south_inn"}}]},
                        {"op": "open", "question": "炊坊什么时候能恢复供给？", "reason": "炊坊报告短缺。",
                         "evidence_ids": [shortage], "subjects": ["river_kitchen"]},
                    ]}

            _, _, first, _ = platform.plan_structure_with_provider(Director(), 1)["agenda_opened"]
            agenda = DirectorAgenda(platform)
            opened = platform.submit_story_beat("story", {"beat": "等一位茶客", "summary": "驿舍在等愿意付钱的茶客。"},
                                               source_event_ids=[agenda.state()["issues"][first]["event_id"]])
            assert opened["status"] == "accepted", opened
            watch = page.get_by_role("region", name="世界走向")
            watch.get_by_role("heading", name="茶桶会带来新生意吗？").wait_for()
            watch.get_by_role("heading", name="炊坊什么时候能恢复供给？").wait_for()
            watch.get_by_role("button", name="查看全部 4 条议题").click()
            pw.expect(page.locator("#journal-stories-title")).to_be_focused()
            pw.expect(page.locator("#journal-story-list summary")).to_have_count(4)
            page.get_by_role("navigation", name="游戏画面").get_by_role("button", name="探索").click()
            pw.expect(watch.get_by_role("article").filter(has_text="炊坊什么时候能恢复供给？")
                      .get_by_role("button", name="查看议题进展")).to_be_visible()
            with platform.store.transaction():
                repo.metadata.set("world_minute", 2)
                sale = repo.events.append_event("town.public_tea_sale", "innkeeper", 2, {"location_id": "south_inn", "paid": 40})
                repo.events.append_event("world.change.route", "god", 2, {
                    "summary": "南巷的新交接通路开放。", "location_id": "south_inn",
                })
            platform.plan_structure(2)

            class Confirm:
                def complete_json(self, **kwargs):
                    return {"changes": [{"op": "resolve", "id": first, "receipt_ids": [sale],
                                         "version": agenda.state()["issues"][first]["version"],
                                         "coverage": "complete", "outcome_kind": "payment",
                                         "reason": "驿舍实收茶钱。"}]}

            assert platform.plan_structure_with_provider(Confirm(), 2)["status"] == "response"
            result = platform.submit_story_beat("story", {"beat": "一笔茶钱", "summary": "驿舍已经收到茶钱。"},
                                               source_event_ids=[agenda.state()["issues"][first]["event_id"]])
            assert result["status"] == "accepted", result
            recent = page.locator("#city-milestones")
            recent.get_by_text("最近发生的事", exact=True).click()
            change = recent.get_by_role("listitem").filter(has_text="南巷的新交接通路开放。")
            pw.expect(change.get_by_text("God", exact=True)).to_be_visible()
            story = watch.get_by_role("article").filter(has_text="茶桶会带来新生意吗？")
            story.get_by_role("button", name="去纪事看这条故事").click()
            journal = page.get_by_role("region", name="故事线")
            first_chapter = journal.get_by_role("heading", name="等一位茶客")
            last_chapter = journal.get_by_role("heading", name="一笔茶钱")
            pw.expect(first_chapter).to_be_visible()
            pw.expect(last_chapter).to_be_visible()
            assert first_chapter.bounding_box()["y"] < last_chapter.bounding_box()["y"]
            receipt = journal.get_by_role("article").filter(has=page.get_by_role("heading", name="一笔茶钱"))
            pw.expect(receipt.get_by_role("list", name="事件依据")).to_contain_text(f"#{sale}")
        finally:
            page.close()
            server.shutdown()
            thread.join()


def test_gate_town_repeats_harvest_until_the_field_is_empty(tmp_path, browser):
    database = create_instance(WORLDS / "gate_town", "town-repeat-harvest", tmp_path)
    with closing(ControlService(database)) as service:
        assert service.enter_player("hero", "entrepreneur", "采药人")["status"] == "accepted"
        store = service.platform.store
        with store.transaction():
            person = store.repositories.entities.get_agent("hero")
            person["initial_state"]["location_id"] = "reed_fields"
            store.repositories.entities.update_agent("hero", person)
            service.platform._services["tick"].set_world_property("wild_herbs", 4)
    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 采药人").first.click()
            paths = page.locator("#pursuit-switch")
            paths.wait_for()
            browse = paths.get_by_role("button", name="我想自己逛逛")
            if browse.is_visible():
                browse.click()
            paths.get_by_role("button", name="沿田埂找药").click()
            page.locator("#opportunity-choices").get_by_role("button", name="采两份野生药草", exact=False).click()
            result = page.locator("#result-beat")
            repeat = result.get_by_role("button", name="再采两份野生药草", exact=True)
            pw.expect(repeat).to_be_enabled(timeout=25000)
            repeat.click()
            pw.expect(result).to_contain_text("野草药还没长够一批", timeout=25000)
            pw.expect(repeat).to_be_disabled()
            assert page.evaluate("async () => (await import('/js/core.js')).state.view.inventory.herb") == 4
        finally:
            page.close()


@pytest.mark.parametrize("width", [390, 1366])
def test_gate_town_can_spend_the_day_in_the_fields_without_opening_a_business(tmp_path, browser, width):
    database = create_instance(WORLDS / "gate_town", "town-field-day", tmp_path)
    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": width, "height": 844}, is_mobile=width < 500)
        try:
            page.goto(url)
            page.locator("#entry-name").fill("青禾")
            page.locator("#entry-submit").click()
            switch = page.get_by_role("group", name="今天想做什么")
            switch.get_by_role("button", name="我想自己逛逛").click()
            pw.expect(switch.get_by_role("button")).to_have_count(4, timeout=20000)
            pw.expect(switch.get_by_role("button", name="沿田埂找药")).to_contain_text("也能种成药畦")
            pw.expect(switch.get_by_role("button", name="进山打猎")).to_contain_text("也会受伤")
            pw.expect(page.locator("#opportunity-choices")).to_be_hidden()
            pw.expect(page.locator("#mobile-action-bar")).to_be_hidden()
            clock = page.locator("#hud-time").inner_text()
            wallet = page.locator("#summary-stats").inner_text()
            switch.get_by_role("button", name="沿田埂找药").click()
            pw.expect(page.locator("#hud-time")).to_have_text(clock)
            assert page.locator("#summary-stats").inner_text() == wallet
            pw.expect(page.locator("#opportunity-title")).to_be_focused()
            choices = page.locator("#opportunity-choices")
            choices.get_by_role("button", name="采两份野生药草", exact=False).click()
            pw.expect(page.locator("#opportunity-title")).to_have_text("两把野药，根上还带着泥", timeout=30000)
            pw.expect(choices.get_by_role("button", name="采两份野生药草", exact=False)).to_be_enabled()
            pw.expect(choices.get_by_role("button", name="给许芥留一床药根", exact=False)).to_be_enabled()
            field_art = page.locator("#scene-world-cover img")
            pw.expect(field_art).to_be_visible()
            assert field_art.evaluate("img => img.decode().then(() => img.naturalWidth)") == 1280
            receipt = page.locator("#scene-feedback #result-beat")
            pw.expect(receipt).to_be_visible()
            pw.expect(receipt.locator("#result-deltas")).to_contain_text("+2")
            page.reload()
            pw.expect(page.locator("#pursuit-label")).to_have_text("沿田埂找药")
            pw.expect(switch).to_be_hidden()
            page.get_by_role("button", name="行动手册", exact=True).click()
            pw.expect(page.get_by_role("heading", name="行动手册")).to_be_visible()
            pw.expect(page.locator("#handbook-feedback #result-deltas")).to_contain_text("+2")
            page.get_by_role("button", name="回到现场").click()
            pw.expect(receipt).to_be_visible()
            choices.get_by_role("button", name="给许芥留一床药根", exact=False).click()
            pw.expect(page.locator("#scene-reaction")).to_contain_text("空壶", timeout=30000)
            pw.expect(page.locator("#opportunity-title")).to_contain_text("缓苗")
            page.get_by_role("button", name="换个打算").click()
            switch.get_by_role("button", name="进山打猎").click()
            pw.expect(choices.get_by_role("button", name="追猎芦团兽", exact=False)).to_be_enabled()
            page.get_by_role("button", name="换个打算").click()
            switch.get_by_role("button", name="照看生意").click()
            pw.expect(choices.get_by_role("button", name="跑一趟石湾矿单")).to_be_enabled()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        finally:
            page.close()


def test_gate_town_resume_an_interrupted_job_from_the_handbook(tmp_path, browser):
    database = create_instance(WORLDS / "gate_town", "town-handbook-job", tmp_path)
    with closing(ControlService(database)) as service:
        assert service.enter_player("hero", "entrepreneur", "青禾")["status"] == "accepted"
        store = service.platform.store
        with store.transaction():
            actor = store.repositories.entities.get_agent("hero")
            actor["inventory"]["herb"] = 2
            actor["initial_state"]["location_id"] = "reed_fields"
            store.repositories.entities.update_agent("hero", actor)
        assert service.player_act({"player_id": "hero", "behavior_ref": "behavior:plant_herb_bed"})["status"] == "accepted"
        for _ in range(10):
            if store.repositories.entities.get_agent("hero")["initial_state"].get("active_action") == "plant_herb_bed":
                break
            service.platform.step()
        assert service.player_view("hero")["inventory"].get("herb", 0) == 0
        with store.transaction():
            service.platform._services["tick"].set_world_property("herb_bed_planted", 1)
    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 青禾").first.click()
            pw.expect(page.locator("#scene-feedback #task-panel")).to_be_visible()
            pw.expect(page.locator("#pursuit-question")).to_be_hidden()
            page.get_by_role("button", name="行动手册", exact=True).click()
            panel = page.locator("#handbook-feedback")
            panel.get_by_role("button", name="推进到完成").click()
            pw.expect(panel.locator("#result-detail")).to_contain_text("行动未完成", timeout=30000)
            pw.expect(panel.locator("#task-panel")).to_be_hidden()
            page.get_by_role("button", name="回到现场").click()
            pw.expect(page.locator("#pursuit-question")).to_be_visible()
            pw.expect(page.locator("#scene-feedback .failed")).to_be_visible()
        finally:
            page.close()


def test_gate_town_a_resident_asks_in_person_and_remembers_the_answer(tmp_path, browser):
    database = create_instance(WORLDS / "gate_town", "town-fenghe-supper", tmp_path)
    with closing(ControlService(database)) as service:
        assert service.enter_player("hero", "entrepreneur", "叶枫")["status"] == "accepted"
        store = service.platform.store
        with store.transaction():
            player = store.repositories.entities.get_agent("hero")
            player["initial_state"]["location_id"] = "south_clinic"
            player["inventory"]["meal"] = 1
            store.repositories.entities.update_agent("hero", player)
            service.platform._services["tick"].set_world_property("first_food", 1)
            store.repositories.entities.put_relationship("hero", "orderly_fenghe", "respect",
                                                        {"relation_strength": 0.4, "description": "我敬重她守夜。"})
    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 叶枫").first.click()
            resident = page.locator("#scene-encounter").get_by_role("button", name="冯禾 有句话想单独问你")
            resident.click()
            request = page.locator(".resident-request")
            pw.expect(request).to_contain_text("我今晚留下看床")
            pw.expect(request).to_contain_text("随身的一份温饭")
            pw.expect(request.get_by_role("button", name="这份饭我得留下")).to_be_enabled()
            request.get_by_role("button", name="匀你一份").click()
            pw.expect(request).to_contain_text("我记得这份人情", timeout=25000)
            pw.expect(page.locator("#relationship-note")).to_contain_text("替她留过一份值夜的饭")
            pw.expect(page.locator("#relationship-label")).to_contain_text("冯禾 → 你 · 信任")
            pw.expect(page.locator("#relationship-others")).to_contain_text("你 → 冯禾 · 尊重")
            page.reload()
            pw.expect(page.locator("#summary-name")).to_have_text("叶枫")
            page.locator("#street-people").get_by_role("button", name="冯禾", exact=False).click()
            pw.expect(request).to_contain_text("我记得这份人情")
            pw.expect(request.get_by_role("button")).to_have_count(0)
        finally:
            page.close()


def test_gate_town_scene_connects_real_work_to_the_resident_who_did_it(tmp_path, browser):
    database = create_instance(WORLDS / "gate_town", "town-visit-cook", tmp_path)
    with closing(ControlService(database)) as service:
        assert service.enter_player("hero", "entrepreneur", "叶枫")["status"] == "accepted"
        store = service.platform.store
        with store.transaction():
            player = store.repositories.entities.get_agent("hero")
            player["initial_state"]["location_id"] = "river_kitchen"
            store.repositories.entities.update_agent("hero", player)
            tick = service.platform._services["tick"]
            for key, value in {"farm_open": 1, "farm_managed": 1, "manager_shifts": 1, "public_food": 16}.items():
                tick.set_world_property(key, value)
            store.repositories.events.append_event("town.management_settled", "cook_xunlian", 0, {
                "action_id": "close_commission_small", "location_id": "river_kitchen", "paid": 280,
                "summary": "一炉饭已经交割，水庭把货款结入炊坊账。",
            })
    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 叶枫").first.click()
            moment = page.locator("#scene-art #scene-moment")
            pw.expect(moment).to_contain_text("一炉饭已经交割")
            assert moment.bounding_box()["y"] < page.locator("#venture-brief").bounding_box()["y"]
            moment.get_by_role("button", name="找荀莲交谈").click()
            pw.expect(page.locator("#character-name")).to_have_text("荀莲")
            page.get_by_role("button", name="交给你的一班，做得怎么样？").click()
            pw.expect(page.locator("#dialogue-list")).to_contain_text("水庭清点完了，货款也进了炊坊账")
        finally:
            page.close()


@pytest.mark.parametrize("width", [390, 1366])
def test_gate_town_trial_counter_shows_the_first_real_customer(tmp_path, browser, width):
    database = create_instance(WORLDS / "gate_town", "town-first-customer", tmp_path)
    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": width, "height": 844}, is_mobile=width < 500)
        try:
            page.goto(url)
            page.locator("#entry-name").fill("青禾")
            page.locator("#entry-submit").click()
            picker = page.get_by_role("group", name="今天想做什么")
            shop = picker.get_by_role("button", name="试摆自己的柜台")
            pw.expect(shop).to_contain_text("花 20 分短租")
            shop.click()
            choices = page.locator("#opportunity-choices")
            title = page.locator("#opportunity-title")
            pw.expect(title).to_have_text("小柜台开了，先摆一份货", timeout=25000)
            choices.get_by_role("button", name="带一份温饭上架").click()
            pw.expect(title).to_have_text("温饭上架了，等第一位客人", timeout=25000)
            pw.expect(page.locator("#scene-moment")).to_be_hidden()
            choices.get_by_role("button", name="在柜边等客", exact=False).click()
            pw.expect(title).to_have_text("柜台已经有成交", timeout=35000)
            moment = page.locator("#scene-moment")
            pw.expect(moment).to_contain_text("冯禾")
            pw.expect(moment).to_contain_text("饭钱付进铺面钱柜")
            page.reload()
            pw.expect(moment).to_contain_text("冯禾", timeout=20000)
            for place in ("门前广场", "南巷驿舍", "南巷诊所"):
                page.locator("#open-map").click()
                page.locator("#map-canvas").get_by_role("button", name=f"{place} 可前往").click()
                pw.expect(page.locator("#scene-title")).to_have_text(place, timeout=25000)
            page.locator("#street-life").get_by_role("button", name="冯禾", exact=False).click()
            page.get_by_role("button", name="晚班有地方吃饭了吗？").click()
            pw.expect(page.locator("#dialogue-list")).to_contain_text("我从你柜上买了份温饭")
            page.locator("#character-close").click()
            choices.get_by_role("button", name="取回", exact=False).click()
            pw.expect(page.locator("#summary-stats")).to_contain_text("615 分", timeout=25000)
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        finally:
            page.close()


@pytest.mark.parametrize("width", [390, 1366])
def test_gate_town_shows_four_openings_and_continues_the_chosen_business(tmp_path, browser, width):
    database = create_instance(WORLDS / "gate_town", "town-phone", tmp_path)
    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": width, "height": 844}, is_mobile=width < 500)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        try:
            page.goto(url, wait_until="domcontentloaded")
            pw.expect(page.locator("#entry-title")).to_have_text("门下小镇", timeout=20000)
            page.locator("#entry-name").fill("林晚")
            page.locator("#entry-submit").click()
            choices = page.locator("#opportunity-choices")
            picker = page.get_by_role("group", name="今天想做什么")
            pw.expect(picker.get_by_role("button", name="试摆自己的柜台")).to_be_enabled()
            pw.expect(picker.get_by_role("button", name="替荀莲做首班饭")).to_be_enabled()
            pw.expect(picker.get_by_role("button", name="给石湾运一车矿")).to_be_enabled()
            pw.expect(picker.get_by_role("button", name="接两张旅床预订")).to_be_enabled()
            picker.get_by_role("button", name="我想自己逛逛").click()
            picker.get_by_role("button", name="照看生意").click()
            food = choices.get_by_role("button", name="开半日炊坊并供上首班饭")
            pw.expect(food).to_be_enabled(timeout=20000)
            pw.expect(page.locator("#settings-provider")).to_have_value("offline")
            pw.expect(page.locator("#summary-stats")).to_contain_text("600 分")
            assert page.locator("#scene-art").bounding_box()["y"] < choices.bounding_box()["y"]
            pw.expect(page.locator("#scene-art")).to_have_attribute("data-light", "dawn")
            encounter = page.locator("#scene-encounter").get_by_role("button", name="陆弦", exact=False)
            pw.expect(encounter).to_contain_text("交谈")
            encounter.click()
            pw.expect(page.locator("#character-controller")).to_have_text("居民 · 按行为规则行动")
            page.get_by_role("button", name="陆弦，镇上有什么事？").click()
            pw.expect(page.locator("#dialogue-list")).to_contain_text("门前的柜台能短租")
            page.locator("#character-close").click()
            pw.expect(choices.get_by_role("button", name="跑一趟石湾矿单")).to_be_enabled()
            pw.expect(choices.get_by_role("button", name="接两张旅床的首夜预订")).to_be_enabled()
            pw.expect(choices).to_contain_text("荀莲的灶边便条")
            pw.expect(page.locator("#scene-reaction")).to_be_hidden()
            page.locator("#city-districts summary").click()
            pw.expect(page.locator("#city-district-list")).to_contain_text("水庭公仓")
            food.click()
            pw.expect(page.locator("#scene-title")).to_have_text("河滩炊坊", timeout=25000)
            pw.expect(page.locator("#scene-reaction")).to_contain_text("饭钱也结进了你的钱袋", timeout=25000)
            pw.expect(page.locator("#opportunity-title")).to_have_text("接着经营河滩炊坊")
            pw.expect(page.locator("#scene-art")).to_have_attribute("data-feature", "hearth")
            pw.expect(page.locator("#scene-world-cover img")).to_be_visible()
            pw.expect(page.locator("#scene-resources")).not_to_contain_text("工钱")
            pw.expect(page.locator("#scene-resources")).not_to_contain_text("枯竭")
            page.locator("#opportunity-comparison summary").click()
            quotes = page.locator("#opportunity-comparison-list")
            pw.expect(quotes).to_contain_text("交付 2 温饭")
            pw.expect(quotes).to_contain_text("60 分")
            pw.expect(quotes).to_contain_text("净回 45 分")
            pw.expect(quotes).to_contain_text("预计料差 +52.5 分")
            page.locator("#opportunity-comparison summary").click()
            page.get_by_role("button", name="查看这门生意", exact=False).click()
            pw.expect(page.get_by_role("list", name="经营进展")).to_contain_text("第一炉交付")
            pw.expect(page.get_by_role("list", name="经营进展")).to_contain_text("已完成")
            pw.expect(page.locator("#holdings-tabs button[aria-pressed='true']")).to_contain_text("河滩炊坊")
            pw.expect(page.locator("#holdings-grid")).not_to_contain_text("world.first_food == 0")
            board = page.locator(".holding-market")
            pw.expect(board.locator(".holding-quote")).to_have_count(2)
            court = board.locator(".holding-quote").filter(has_text="给水庭公仓交两份饭")
            pw.expect(court).to_contain_text("70 分")
            pw.expect(court).to_contain_text("11:00 截止")
            inn = board.locator(".holding-quote").filter(has_text="给何风交两份饭")
            pw.expect(inn).to_contain_text("80 分")
            court.get_by_role("button", name="去", exact=False).click(timeout=20000)
            court.get_by_role("button", name="交货并收 70 分", exact=True).click(timeout=35000)
            pw.expect(inn).to_contain_text("还缺 1", timeout=35000)
            pw.expect(page.locator(".holding-register")).to_contain_text("+70")
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            assert not errors
        finally:
            page.close()


def test_gate_town_phone_explains_trade_and_construction_before_spending(tmp_path, browser):
    database = create_instance(WORLDS / "gate_town", "town-guide-phone", tmp_path)
    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        try:
            page.goto(url, wait_until="domcontentloaded")
            page.locator("#entry-name").fill("林晚")
            page.locator("#entry-submit").click()
            guide = page.locator("#action-guide")
            pw.expect(guide).to_be_hidden()
            pw.expect(page.locator("#action-guide-list > *")).to_have_count(0)
            page.get_by_role("button", name="行动手册", exact=True).click(timeout=20000)
            pw.expect(guide).to_be_visible()
            pw.expect(page.locator("#settings-provider option:checked")).to_contain_text("仅规则推进")
            pw.expect(page.locator("#provider-detail")).to_contain_text("居民仍会按规则生活和工作")
            pw.expect(guide.get_by_text("货差 +100 分（未计路费）")).to_be_visible()
            guide.get_by_role("button", name="经营选择").click()
            pw.expect(guide).to_contain_text("把一班生意交给荀莲")
            pw.expect(guide).to_contain_text("先到北棚装第一车矿")
            guide.get_by_role("button", name="修建小镇").click()
            pw.expect(guide.get_by_text("芦田药圃 → 南巷诊所 · 修路前 17 分钟 → 修好后 8 分钟")).to_be_visible()
            pw.expect(guide.get_by_text("陆路 28 分钟 · 货门 9 分钟（25 分 / 单程）", exact=False)).to_be_visible()
            pw.expect(guide.get_by_text("修具还差 2", exact=False)).to_be_visible()
            page.locator("#action-guide-more").click()
            meal = guide.locator("[id='guide-behavior:make_plot_meal']")
            meal.get_by_text("材料估值 100 分 · 满售毛利 110 分（52.4%）").click()
            pw.expect(meal).to_contain_text("6 份全部售出共 210 分")
            pw.expect(meal).to_contain_text("按 2 份 40 分估值，计入 20 分")

            guide.get_by_role("button", name="赚钱", exact=True).click()
            sale = guide.locator("[id='guide-behavior:supply_clinic_cloth']")
            pw.expect(sale).to_contain_text("进货 60 分 · 卖出 78 分 · 货差 +18 分")
            pw.expect(sale).to_contain_text("布卷还差 2")
            sale.get_by_role("button", name="到石湾买布卷").click()
            purchase = guide.locator("[id='guide-behavior:buy_cloth']")
            pw.expect(purchase).to_contain_text("交付 30 分 · 得到 1 布卷")
            pw.expect(purchase).to_contain_text("两卷能卖给缺布的南巷诊所")
            purchase.get_by_role("button", name="买一卷布").click()
            pw.expect(page.locator("#summary-stats")).to_contain_text("570 分", timeout=30000)
            pw.expect(page.locator("#result-detail")).to_contain_text("所购布卷已进背包", timeout=30000)
            purchase.get_by_role("button", name="买一卷布").click()
            pw.expect(page.locator("#summary-stats")).to_contain_text("540 分", timeout=30000)
            purchase.get_by_role("button", name="把石湾的布卖给南巷诊所").click()
            sale.get_by_role("button", name="带布去诊所交货").click()
            pw.expect(page.locator("#summary-stats")).to_contain_text("618 分", timeout=30000)
            pw.expect(page.locator("#result-detail")).to_contain_text("两卷布已放进诊所药房", timeout=30000)
            assert not errors
        finally:
            page.close()


@pytest.mark.parametrize("width", [390, 1366])
def test_gate_town_names_and_fits_a_real_shop_in_the_client(tmp_path, browser, width):
    database = create_instance(WORLDS / "gate_town", "town-shop-web", tmp_path)
    with closing(ControlService(database)) as setup:
        store = setup.platform.store
        with store.transaction():
            template = store.repositories.metadata.get("player_template")
            template["inventory"].update(repair_kit=1, cloth=2)
            store.repositories.metadata.set("player_template", template)
    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": width, "height": 844}, is_mobile=width < 500)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        try:
            page.goto(url, wait_until="domcontentloaded")
            page.locator("#entry-name").fill("林晚")
            page.locator("#entry-submit").click()
            page.locator("#holdings-nav").click(timeout=25000)
            page.locator("#holdings-tabs").get_by_role("button", name="门前铺地", exact=False).click()
            shop = page.locator("[data-plot='gate_plot']")
            shop.get_by_role("button", name="登记长期使用", exact=False).click()
            pw.expect(shop).to_contain_text("待施工", timeout=30000)
            shop.get_by_role("button", name="施工挂牌为饭铺", exact=False).click()
            page.get_by_label("店名").fill("桥头饭铺")
            page.locator("#action-dialog-confirm").click()
            pw.expect(shop.get_by_role("heading", name="桥头饭铺")).to_be_visible(timeout=35000)
            pw.expect(shop.locator(".holding-room li")).to_have_count(4)
            pw.expect(shop.locator(".holding-room")).to_contain_text("工台")
            shop.get_by_role("button", name="拆下工台改为储货", exact=False).click()
            pw.expect(shop.locator(".holding-room")).not_to_contain_text("工台", timeout=30000)
            pw.expect(shop).to_contain_text("12 份")
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            assert not errors
        finally:
            page.close()


def test_first_freight_enables_each_next_choice_after_the_previous_update(tmp_path, browser):
    database = create_instance(WORLDS / "gate_cities", "web-first-freight", tmp_path)
    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
        try:
            page.goto(url, wait_until="domcontentloaded")
            pw.expect(page.locator("#entry-title")).to_have_text("诸城之门", timeout=20000)
            page.locator("#entry-name").fill("林晚")
            page.locator("#entry-submit").click()
            choices = page.locator("#opportunity-choices")
            pw.expect(choices.get_by_role("button", name="优先送零件")).to_be_visible(timeout=20000)
            pw.expect(page.locator("#scene-countdown")).to_contain_text("1 个货运名额")

            pending_trades = []
            trade_route = "**/trades?**"
            hold_trades = True

            def hold_trade_response(route):
                if hold_trades:
                    pending_trades.append(route)
                else:
                    route.continue_()

            page.route(trade_route, hold_trade_response)
            with page.expect_request(trade_route):
                choices.get_by_role("button", name="优先送水").click()
            load_water = choices.get_by_role("button", name="装两份净水")
            pw.expect(load_water).to_be_disabled()
            hold_trades = False
            for route in pending_trades:
                route.continue_()
            page.unroute(trade_route)

            load_water.click()
            choices.get_by_role("button", name="把净水送到低城").click()
            pw.expect(page.locator("#scene-title")).to_have_text("低城水庭", timeout=15000)
            choices.get_by_role("button", name="通过低城节水公约").click()
            pw.expect(page.get_by_text("通过低城节水公约：行动完成", exact=False)).to_be_visible(timeout=15000)
        finally:
            page.close()


def test_gate_construction_stays_visible_when_the_crew_can_appoint_a_foreman(tmp_path, browser):
    database = create_instance(WORLDS / "gate_cities_sandbox", "web-gate-priority", tmp_path)
    with closing(ControlService(database)) as service:
        store = service.platform.store
        with store.transaction():
            properties = store.repositories.metadata.get("world_properties")
            properties.update(site_surveyed=1, market_permit=1, market_city=1, market_mine=1,
                              merit_count=3, service_votes=2)
            store.repositories.metadata.set("world_properties", properties)
    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
        try:
            page.goto(url, wait_until="domcontentloaded")
            page.locator("#entry-name").fill("林晚")
            page.locator("#entry-submit").click()
            choices = page.locator("#opportunity-choices")
            pair = choices.get_by_role("button", name="开启灰脊—低城坊市门线")
            pw.expect(pair).to_be_visible(timeout=20000)
            pw.expect(page.locator("#venture-title")).to_have_text("经营你的高地工坊")
            assert pair.bounding_box()["y"] < 620
            goals = page.evaluate("async () => (await import('/js/core.js')).state.view.goals")
            assert any("behavior:authorize_appointment" in goal["ready_behavior_refs"] for goal in goals)
        finally:
            page.close()


def test_gate_can_open_a_workshop_before_building_its_first_gate(tmp_path, browser):
    database = create_instance(WORLDS / "gate_cities_sandbox", "shop-first", tmp_path)
    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
        try:
            page.goto(url, wait_until="domcontentloaded")
            page.locator("#entry-name").fill("林晚")
            page.locator("#entry-submit").click()
            choices = page.locator("#opportunity-choices")
            choices.get_by_role("button", name="投入两枚钱开工坊").click(timeout=20000)
            pw.expect(page.locator("#opportunity-title")).to_have_text("交付工坊的第一批路石", timeout=60000)
            pw.expect(choices.get_by_role("button", name="委托坊市班组")).to_be_visible()
            pw.expect(page.locator("#venture-metrics")).to_contain_text("工坊周转金2 枚")
            pw.expect(page.locator("#recap-card")).to_be_hidden()
            view = page.evaluate("async () => (await import('/js/core.js')).state.view")
            assert view["world_properties"]["connected_count"] == 0
            assert view["inventory"]["gate_core"] == 1
        finally:
            page.close()


def test_gate_mobile_updates_for_public_changes_without_rendering_resident_routines(tmp_path, browser):
    database = create_instance(WORLDS / "gate_cities_sandbox", "mobile-chronicle", tmp_path)
    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
        view_requests = []
        def is_view_request(request):
            return urlsplit(request.url).path.endswith("/view")

        page.on("request", lambda request: view_requests.append(request.url) if is_view_request(request) else None)
        try:
            page.goto(url, wait_until="domcontentloaded")
            page.locator("#entry-name").fill("林晚")
            page.locator("#entry-submit").click()
            pw.expect(page.locator("#summary-name")).to_have_text("林晚")
            page.wait_for_function("async () => (await import('/js/core.js')).state.streamConnected")
            before = len(view_requests)
            with closing(ControlService(database)) as service:
                store = service.platform.store
                with store.transaction():
                    for _ in range(60):
                        store.repositories.events.append_event("behavior.completed", "porter_bai", 0, {
                            "summary": "北门试送货", "behavior_id": "routine_resident", "correlation_id": "bt:porter_bai:0",
                        })
                page.wait_for_timeout(1400)
                assert len(view_requests) == before
                with page.expect_request(is_view_request):
                    with store.transaction():
                        store.repositories.events.append_event("gatebuild.agreement", "warden", 0, {"summary": "北门同意联合维护"})
                feed = page.locator("#world-feed")
                pw.expect(feed.get_by_text("北门同意联合维护", exact=False)).to_have_count(1)
                pw.expect(feed.get_by_text("北门试送货", exact=False)).to_have_count(0)
        finally:
            page.close()


def test_copper_pick_bonus_appears_on_the_mining_card(tmp_path, browser):
    db = create_instance(WORLDS / "windward_skyfall", "tool-card", tmp_path)
    with closing(ControlService(db)) as service:
        platform = service.platform
        assert platform.enter_player("hero", "mechanic", name="林晚")["status"] == "accepted"
        with platform.store.transaction():
            entities = platform.store.repositories.entities
            player = entities.get_agent("hero")
            player["initial_state"]["location_id"] = "copper_tide"
            player["inventory"]["copper_pick"] = 1
            entities.put_agent("hero", player, "林晚")
    with server_url(tmp_path, db) as url:
        page = browser.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded")
            page.locator("#entry-continue button").click()
            pw.expect(page.get_by_text("铜镐省 36 分钟", exact=True)).to_be_visible()
            card = page.locator(".action-row, .recommended-card").filter(
                has=page.get_by_text("铜镐省 36 分钟", exact=True),
            )
            pw.expect(card).to_contain_text("采铜")
            pw.expect(card).to_contain_text("54 分钟")
        finally:
            page.close()


def test_open_voyage_recommends_rest_for_the_actual_low_stat(tmp_path, browser):
    db = create_instance(WORLDS / "windward_skyfall", "open-voyage-low-energy", tmp_path)
    with closing(ControlService(db)) as service:
        platform = service.platform
        platform.enter_player("hero", "mechanic", name="林晚")
        with platform.store.transaction():
            store = platform.store
            player = store.repositories.entities.get_agent("hero")
            player["initial_state"]["stamina"] = 6
            store.repositories.entities.update_agent("hero", player)
            world = store.repositories.metadata.get("world_properties")
            world.update(dawn_salvage=1, ending_trigger=1, voyage_phase=2)
            store.repositories.metadata.set("world_properties", world)
            store.repositories.events.append_event("skyfall.launched", "hero", 0, {})
    with server_url(tmp_path, db) as url:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        try:
            page.goto(url, wait_until="domcontentloaded")
            page.locator("#entry-continue button").click()
            page.get_by_role("button", name="继续航行").click()
            pw.expect(page.locator("#ending-overlay")).to_be_hidden()
            stats = page.locator("#summary-stats")
            pw.expect(stats.locator(".low")).to_have_text("精力6%")
            pw.expect(stats).to_contain_text("健康")
            pw.expect(stats).to_contain_text("饱食")
            pw.expect(page.locator("#recommended-action")).to_contain_text("在营地休息")
        finally:
            page.close()


@pytest.mark.parametrize(("width", "height"), [(390, 844), (1366, 900)])
def test_empty_lobby_opens_on_cover_until_player_browses(tmp_path, browser, width, height):
    with server_url(tmp_path) as url:
        page = browser.new_page(viewport={"width": width, "height": height}, is_mobile=width < 600)
        try:
            page.goto(url, wait_until="domcontentloaded")
            page.wait_for_function("document.querySelector('#entry-cover img')?.naturalWidth > 0")
            pw.expect(page.locator("#entry-create-panel")).to_be_hidden()
            for selector in ("#entry-cover", "#entry-title", "#entry-browse-worlds"):
                box = page.locator(selector).bounding_box()
                assert 0 <= box["y"] < height, (selector, box)
            page.locator("#entry-browse-worlds").click()
            pw.expect(page.locator("#entry-create-panel")).to_be_focused()
            pw.expect(page.locator(".world-template-card.active")).to_contain_text("风脊号")
        finally:
            page.close()


def test_scene_badges_and_cards_share_the_world_thresholds(tmp_path, browser):
    database = create_instance(WORLDS / "windward_skyfall", "alerts", tmp_path)
    with server_url(tmp_path, database) as url:
        page = browser.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded")
            page.locator("#entry-name").fill("林晚")
            page.locator("#entry-submit").click()
            pw.expect(page.locator("#player-name")).to_have_text("林晚")
            tags = page.locator("#scene-tags")
            pw.expect(tags.locator(".badge", has_text="船体")).to_be_visible()
            pw.expect(tags.locator(".danger, .warning")).to_have_count(0)
            for pressure, hull, storm_level, hull_level in [(35, 0.64, "warning", "warning"), (65, 0.34, "danger", "danger")]:
                counts = page.evaluate("""async ([storm, hull, stormLevel, hullLevel]) => {
                    const {state} = await import('/js/core.js');
                    const scene = await import('/js/render_scene.js');
                    Object.assign(state.view.world_properties, {storm_pressure: storm, hull_integrity: hull});
                    scene.renderScene();
                    scene.renderCrisisStrip();
                    // Read both projections before a live SSE refresh restores the real save.
                    const count = (selector, label) => Array.from(document.querySelectorAll(selector))
                        .filter(node => node.textContent.includes(label)).length;
                    return [["风暴压力", stormLevel], ["船体", hullLevel]].map(([label, level]) => [
                        count("#scene-tags .badge." + level, label),
                        count(".crisis-metric." + level, label),
                    ]);
                }""", [pressure, hull, storm_level, hull_level])
                assert counts == [[1, 1], [1, 1]]
            summary_labels = page.evaluate("""async () => {
                const {state} = await import('/js/core.js');
                const {renderCharacter} = await import('/js/render_character.js');
                state.view.ui.player_summary_attributes = ["hydration", "integrity"];
                renderCharacter();
                return Array.from(document.querySelectorAll('#summary-stats dt'), node => node.textContent);
            }""")
            assert summary_labels == ["水分", "健康"]
        finally:
            page.close()


@pytest.mark.parametrize(("width", "height"), [(375, 667), (390, 844), (1366, 900)])
def test_game_navigation_keeps_the_player_and_current_choice(tmp_path, browser, width, height):
    db = create_instance(WORLDS / "windward_skyfall", "field-book", tmp_path)
    with server_url(tmp_path, db) as url:
        page = browser.new_page(viewport={"width": width, "height": height})
        try:
            page.goto(url, wait_until="domcontentloaded")
            page.locator("#entry-name").fill("岚")
            page.locator(".origin-card", has_text="制图师").click()
            page.locator("#entry-submit").click()
            nav = page.get_by_role("navigation", name="游戏画面")
            choice = page.locator("#opportunity-choices button").first
            pw.expect(choice).to_be_visible()
            summary = page.get_by_role("region", name="我的角色")
            pw.expect(summary.locator("#summary-name")).to_have_text("岚")
            pw.expect(summary.locator("#summary-origin")).to_have_text("制图师 · 灯岬")
            pw.expect(summary.locator("#summary-goal")).to_contain_text("旧灯塔")
            assert summary.locator("dt").all_text_contents() == ["健康", "精力", "水分", "饱食"]
            assert all(summary.locator("dd").all_text_contents())
            first_choice = choice.bounding_box()
            footer = page.locator(".mobile-action-bar").bounding_box()
            assert first_choice["y"] + first_choice["height"] <= (footer["y"] if footer else height)
            bag = summary.get_by_role("button", name="行囊")
            bag.click()
            pw.expect(page.locator("#player-sheet-name")).to_have_text("岚")
            pw.expect(page.locator("#inventory-grid .inventory-item").first).to_be_visible()
            page.keyboard.press("Escape")
            pw.expect(bag).to_be_focused()
            nav.get_by_role("button", name="角色").click()
            pw.expect(page.locator("#player-name")).to_be_visible()
            pw.expect(page.locator("#player-role")).to_have_text("制图师")
            page.locator("#open-ledger").click()
            pw.expect(page.locator("#ledger-close")).to_be_focused()
            pw.expect(page.locator("#ledger-goals")).to_contain_text("需准备")
            page.keyboard.press("Escape")
            pw.expect(page.locator("#ledger-drawer")).to_be_hidden()
            pw.expect(page.locator("#open-ledger")).to_be_focused()
            pw.expect(page.locator("#carried-items .inventory-item").first).to_be_visible()
            page.get_by_text("身体与状态", exact=True).click()
            pw.expect(page.locator("#need-bars")).to_be_visible()
            pw.expect(choice).to_be_hidden()
            nav.get_by_role("button", name="纪事").click()
            pw.expect(page.locator("#world-properties")).to_be_hidden()
            page.locator("#public-accounts summary").click()
            pw.expect(page.locator("#world-properties")).not_to_be_empty()
            page.locator("#right-tabs [data-tab=talk]").click()
            pw.expect(page.locator("#tab-talk")).to_be_visible()
            nav.get_by_role("button", name="探索").focus()
            page.keyboard.press("Enter")
            pw.expect(choice).to_be_visible()
            pw.expect(nav.get_by_role("button", name="探索")).to_have_attribute("aria-pressed", "true")
            map_requests = []
            page.route("**/api/v1/map?**", lambda route: map_requests.append(route))
            page.locator("#open-map").click()
            pw.expect(page.locator("#map-dialog")).to_be_visible()
            page.keyboard.press("Escape")
            pw.expect(page.locator("#map-dialog")).to_be_hidden()
            with page.expect_response(lambda response: "/api/v1/map?" in response.url):
                map_requests[0].continue_()
            page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
            pw.expect(page.locator("#map-dialog")).to_be_hidden()
            pw.expect(choice).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth") == width
            page.unroute("**/api/v1/map?**")
            bag_before = bag.inner_text()
            page.locator("#opportunity-choices").get_by_role("button", name="吊起铜料").click()
            pw.expect(bag).not_to_have_text(bag_before, timeout=15000)
            updated_bag = bag.inner_text()
            page.reload(wait_until="domcontentloaded")
            pw.expect(summary.locator("#summary-origin")).to_have_text("制图师 · 灯岬", timeout=30000)
            pw.expect(bag).to_have_text(updated_bag)
        finally:
            page.close()


def test_saved_player_renews_before_protected_reads_after_server_restart(tmp_path, browser):
    database = create_instance(WORLDS / "tidebound_commons", "web-restart", tmp_path)
    page = browser.new_page()
    protected = []

    @contextmanager
    def running(port=0):
        with ControlHTTPServer(("127.0.0.1", port), database, runtime_root=tmp_path) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield server
            finally:
                page.goto("about:blank")
                server.shutdown()
                thread.join()

    def on_response(response):
        path = urlsplit(response.url).path
        if path.endswith("/view") or path == "/api/v1/observer/timeline":
            protected.append(response.status)

    try:
        page.on("response", on_response)
        with running() as server:
            port = server.server_port
            url = f"http://127.0.0.1:{port}"
            page.goto(url)
            page.locator("#entry-name").fill("林晚")
            page.locator("#entry-submit").click()
            pw.expect(page.locator("#summary-name")).to_have_text("林晚", timeout=20000)
            saved = page.evaluate("JSON.parse(localStorage.getItem('sim2.game.player'))")
            assert saved["sessionGeneration"] == server.session_generation
            page.evaluate("sessionStorage.setItem('sim2.game.operator', 'old-operator-session')")

        protected.clear()
        with running(port) as server:
            assert server.session_generation != saved["sessionGeneration"]
            assert not server.authorize_session(saved["token"], "player", player_id=saved["id"])[0]
            with page.expect_response(lambda response: urlsplit(response.url).path == "/api/v1/observer/timeline") as chronicle:
                page.goto(url)
                pw.expect(page.locator("#summary-name")).to_have_text("林晚", timeout=20000)
            assert chronicle.value.status == 200
            page.wait_for_function("""async () => {
                const {state} = await import('/js/core.js');
                return state.view?.player?.id && !document.querySelector('#game').classList.contains('hidden');
            }""")
            refreshed = page.evaluate("JSON.parse(localStorage.getItem('sim2.game.player'))")
            assert refreshed["id"] == saved["id"] and refreshed["instanceId"] == saved["instanceId"]
            assert refreshed["sessionGeneration"] == server.session_generation
            assert refreshed["token"] != saved["token"]
            assert protected and set(protected) == {200}
    finally:
        page.close()


@pytest.mark.parametrize("use_stream", [True, False], ids=["stream", "polling"])
def test_slow_catalog_does_not_block_entry_and_world_switch_stops_old_tab(tmp_path, browser, use_stream):
    first = create_instance(WORLDS / "starter_village", "old-world", tmp_path)
    create_instance(WORLDS / "starter_village", "new-world", tmp_path)
    with ControlHTTPServer(("127.0.0.1", 0), first, runtime_root=tmp_path) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        page = browser.new_page()
        pending_catalog = []
        stale_reads = []
        try:
            if not use_stream:
                page.add_init_script("delete window.EventSource")
            page.route("**/api/v1/worlds?**", lambda route: pending_catalog.append(route))
            page.goto(f"http://127.0.0.1:{server.server_port}", wait_until="domcontentloaded")
            page.locator("#entry-name").fill("林晚", timeout=10000)
            assert pending_catalog
            page.locator("#entry-submit").click()
            pw.expect(page.locator("#summary-name")).to_have_text("林晚", timeout=15000)
            pw.expect(page.locator("#trade-list")).to_contain_text("暂无待处理的交易报价。")
            if use_stream:
                page.wait_for_function("""async () => {
                    const {state} = await import('/js/core.js');
                    return state.streamConnected;
                }""")
            player_id = page.evaluate("JSON.parse(localStorage.getItem('sim2.game.player')).id")
            page.on("request", lambda request: stale_reads.append(request.url)
                    if f"/api/v1/player/{player_id}/" in request.url else None)
            assert server.activate_instance({"instance_id": "new-world"})["status"] == "accepted"
            notice = "当前世界已切换，请选择角色继续。"
            if not use_stream:
                with page.expect_response(f"**/api/v1/player/{player_id}/trades?**") as response:
                    page.evaluate("async () => (await import('/js/actions.js')).loadTrades()")
                assert response.value.status == 403
                assert len(stale_reads) == 1
                stale_reads.clear()
                notice = "角色会话已失效，请重新进入。"
            pw.expect(page.locator("#entry-error")).to_have_text(notice, timeout=8000)
            pw.expect(page.locator("#entry-instance")).to_have_text("new-world")
            page.evaluate("""async () => {
                const {loadTrades, loadView} = await import('/js/actions.js');
                await Promise.all([loadTrades(), loadView()]);
            }""")
            assert not stale_reads
        finally:
            page.close()
            server.shutdown()
            thread.join()


def test_holdings_open_from_normal_nav_and_appear_on_the_map(tmp_path, browser):
    database = create_instance(WORLDS / "gate_cities_sandbox", "web-holdings", tmp_path)
    with closing(ControlService(database)) as service:
        assert service.enter_player("hero", "builder", "旅人")["status"] == "accepted"
        store = service.platform.store
        with store.transaction():
            player = store.repositories.entities.get_agent("hero")
            player["initial_state"]["location_id"] = "low_fields"
            store.repositories.entities.update_agent("hero", player)
    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 旅人").first.click(timeout=20000)
            tab = page.get_by_role("button", name="产业", exact=True)
            tab.click(timeout=20000)
            panel = page.locator("#holdings-screen")
            plot = panel.locator('[data-plot="farm"]')
            for title in ("开办河滩炊坊", "开办旧站修具台", "开办高地驿舍"):
                pw.expect(panel.get_by_role("button", name=title)).to_be_enabled()
            plot.get_by_role("button", name="开办河滩炊坊").click()
            pw.expect(plot.get_by_text("经营中")).to_be_visible(timeout=30000)
            plot.get_by_role("button", name="开一炉饭").click()
            pw.expect(plot.locator(".holding-metrics")).to_contain_text("3 份", timeout=30000)
            pw.expect(panel.locator("#holdings-treasury details")).not_to_have_attribute("open", "")
            hire = plot.get_by_role("button", name="委托江遥经营炊坊")
            pw.expect(hire).to_be_disabled()
            pw.expect(hire).to_contain_text("两枚五十分")
            panel.get_by_text("存取经营金", exact=True).click()
            deposit = panel.get_by_role("button", name="存一枚进经营账")
            for _ in range(2):
                deposit.click()
                pw.expect(deposit).to_be_enabled(timeout=30000)
            pw.expect(hire).to_be_enabled()
            hire.click()
            pw.expect(plot).to_contain_text("江遥代管中", timeout=30000)
            pw.expect(plot.get_by_role("button", name="暂停江遥接单")).to_be_enabled()
            page.get_by_role("button", name="探索", exact=True).click()
            pw.expect(page.locator("#scene-objects")).to_contain_text("河滩炊坊 · 你的产业")
            page.locator("#open-map").click()
            pw.expect(page.locator("#map-canvas .map-owned")).to_contain_text("河滩炊坊")
        finally:
            page.close()


def test_north_bridge_goal_shows_the_shortage_and_starts_preparation(tmp_path, browser):
    database = create_instance(WORLDS / "gate_cities_sandbox", "web-bridge-preparation", tmp_path)
    with closing(ControlService(database)) as service:
        assert service.enter_player("hero", "builder", "旅人")["status"] == "accepted"
        result = service.player_act({"player_id": "hero", "behavior_ref": "behavior:survey_bridge"})
        assert result["status"] == "accepted", result
        RuntimeSupervisor(service).advance_manual(60, until_actor_idle="hero")
        assert service.player_view("hero")["world_properties"]["bridge_surveyed"] == 1
        store = service.platform.store
        with store.transaction():
            player = store.repositories.entities.get_agent("hero")
            player["inventory"].update(frame=0, metal=2)
            player["initial_state"]["location_id"] = "high_gate"
            store.repositories.entities.update_agent("hero", player)

    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 旅人").first.click(timeout=20000)
            goals = page.locator("#goal-list")
            bridge = goals.locator(".chapter-card").filter(has_text="让北栈桥能走重货")
            pw.expect(bridge).to_contain_text("框架件还差 2（现有 0 / 需要 2）")
            bridge.get_by_role("button", name="制作三份框架件").click()
            pw.expect(bridge.get_by_role("button", name="加固北栈桥货路")).to_be_enabled(timeout=30000)
            pw.expect(bridge).not_to_contain_text("框架件还差")
            bridge.get_by_role("button", name="加固北栈桥货路").click()
            pw.expect(bridge).to_have_count(0, timeout=30000)
            assert page.evaluate("async () => (await import('/js/core.js')).state.view.world_properties.bridge_improved") == 1
        finally:
            page.close()


@pytest.mark.parametrize("width", [390, 1366])
def test_shopkeeper_returns_from_the_fair_and_sets_a_real_supper_table(tmp_path, browser, width):
    database = create_instance(WORLDS / "gate_town", "town-market-day", tmp_path)
    with closing(ControlService(database)) as setup:
        setup.enter_player("hero", "entrepreneur", "叶枫")
        store = setup.platform.store
        with store.transaction():
            tick = setup.platform._services["tick"]
            for key, value in {
                "plot_owner": "hero", "plot_name": "灯下饭铺", "plot_stage": 3,
                "plot_capacity": 6, "plot_has_workbench": 1,
            }.items():
                tick.set_world_property(key, value)
            store.repositories.metadata.set("world_minute", 180)
    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": width, "height": 844}, is_mobile=width < 500)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 叶枫").first.click()
            panel = page.locator("#neighborhood")
            stall = page.locator("#scene-stations button").first
            pw.expect(stall).to_be_visible()
            stall_label = stall.inner_text()
            stall.click()
            focused = panel.locator(".fair-stall:focus")
            pw.expect(focused).to_contain_text(stall_label)
            page.evaluate("async () => (await import('/js/actions.js')).loadView()")
            pw.expect(focused).to_contain_text(stall_label)
            pw.expect(panel).to_contain_text("正在赶集")
            pw.expect(panel).to_contain_text("两袋矿换一件修具")
            panel.get_by_role("button", name="回灯下饭铺").click()
            pw.expect(page.locator("#scene-title")).to_have_text("灯下饭铺", timeout=35000)
            pw.expect(page.locator("#scene-world-cover img")).to_be_visible()
            assert page.locator("#scene-world-cover img").evaluate("img => img.complete && img.naturalWidth > 0")
            before_art = page.locator("#scene-world-cover img").get_attribute("src")
            page.locator("#scene-art").get_by_role("button", name="门边的店簿").click()
            panel.get_by_role("button", name="摆共食桌", exact=False).click()
            pw.expect(page.locator("#scene-milestone")).to_contain_text("靠窗摆了一张共食桌", timeout=30000)
            pw.expect(page.locator("#scene-world-cover img")).not_to_have_attribute("src", before_art)
            panel.get_by_role("button", name="为夜班留两份饭").click()
            pw.expect(panel).to_contain_text("给夜班留 2 份", timeout=30000)
            page.reload()
            pw.expect(page.locator("#scene-title")).to_have_text("灯下饭铺")
            pw.expect(panel).to_contain_text("给夜班留 2 份")
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            assert not errors
        finally:
            page.close()


def test_late_player_view_cannot_rewind_the_scene(tmp_path, browser):
    database = create_instance(WORLDS / "gate_town", "scene-refresh", tmp_path)
    with closing(ControlService(database)) as service:
        service.enter_player("hero", "entrepreneur", "青禾")
    with server_url(tmp_path, database) as url:
        page = browser.new_page()
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 青禾").first.click()
            pw.expect(page.locator("#scene-title")).to_have_text("门前广场")
            result = page.evaluate("""async () => {
                const {state} = await import('/js/core.js');
                const {loadView} = await import('/js/actions.js');
                const snapshot = structuredClone(state.view);
                const original = window.fetch;
                const pending = [];
                window.fetch = (path, options) => {
                    if (!path.includes('/hero/view?')) return original(path, options);
                    return new Promise(resolve => pending.push(resolve));
                };
                try {
                    const older = loadView(), newer = loadView();
                    function deliver(index, minute) {
                        const view = structuredClone(snapshot);
                        view.world_time.minute = minute;
                        pending[index](Response.json(view));
                    }
                    deliver(1, 21);
                    await newer;
                    deliver(0, 20);
                    await older;
                    return state.view.world_time.minute;
                } finally {
                    window.fetch = original;
                }
            }""")
            assert result == 21
        finally:
            page.close()


def test_gate_town_map_labels_fit_on_resize_and_still_travel(tmp_path, browser):
    database = create_instance(WORLDS / "gate_town", "readable-map", tmp_path)
    with closing(ControlService(database)) as service:
        service.enter_player("hero", "entrepreneur", "青禾")
    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": 1366, "height": 844})
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 青禾").first.click()
            with page.expect_response(lambda response: "/api/v1/map?" in response.url):
                page.locator("#open-map").click()
            for width in (1366, 375, 768):
                page.set_viewport_size({"width": width, "height": 844})
                for selector in ("#mini-map", "#map-canvas"):
                    pw.expect(page.locator(selector + " .map-node")).to_have_count(12)
                    page.wait_for_function("""selector => {
                        const stage = document.querySelector(selector + " .map-stage").getBoundingClientRect();
                        const boxes = [...document.querySelectorAll(selector + " .map-node")]
                            .map(node => node.getBoundingClientRect());
                        return boxes.every((a,i) => a.width > 0 && a.left >= stage.left && a.right <= stage.right
                            && a.top >= stage.top && a.bottom <= stage.bottom
                            && boxes.slice(i+1).every(b => a.right <= b.left || b.right <= a.left
                                || a.bottom <= b.top || b.bottom <= a.top));
                    }""", arg=selector)
            target = page.locator("#map-canvas .map-node.reachable").first
            destination = target.locator("strong").inner_text()
            target.click()
            pw.expect(page.locator("#map-dialog")).to_be_hidden()
            pw.expect(page.locator("#scene-title")).to_have_text(destination, timeout=30000)
        finally:
            page.close()


def test_world_and_default_portraits_follow_a_resident_and_the_player(tmp_path, browser):
    database = create_instance(WORLDS / "gate_town", "portraits", tmp_path)
    with closing(ControlService(database)) as service:
        service.enter_player("hero", "entrepreneur", "青禾")
    with server_url(tmp_path, database) as url:
        page = browser.new_page()
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 青禾").first.click()
            def portrait(selector):
                image = page.locator(selector + " img").first
                pw.expect(image).to_be_visible()
                return image.evaluate("img => [new URL(img.src).pathname, img.naturalWidth, img.naturalHeight]")

            nearby = portrait("#scene-encounter .game-avatar")
            assert nearby[0].startswith("/world-art/") and nearby[1:] == [448, 448]
            page.locator("#scene-encounter button").first.click()
            assert portrait("#character-avatar") == nearby
            page.locator("#character-avatar").evaluate("""avatar => Promise.all(
                avatar.closest('.character-sheet').getAnimations().map(animation => animation.finished)
            )""")
            for width in (1366, 390, 320):
                page.set_viewport_size({"width": width, "height": 844})
                face = page.locator("#character-avatar").bounding_box()
                close = page.locator("#character-close").bounding_box()
                assert 70 <= face["width"] <= 112 and abs(face["width"] - face["height"]) <= 1
                assert face["x"] + face["width"] < close["x"] and close["x"] + close["width"] <= width
            page.keyboard.press("Escape")
            # A missing save-generated portrait falls back to the resident's authored face.
            page.evaluate("""async () => {
                const {paintAvatar} = await import('/js/art.js');
                paintAvatar(document.querySelector('#summary-avatar'), {
                    id: 'miner_guhe', portrait: '/world-art/' + '0'.repeat(64) + '.webp',
                });
            }""")
            authored = page.evaluate("""async () => (await import('/js/core.js')).state.view.ui.portrait_art.miner_guhe""")
            pw.expect(page.locator("#summary-avatar img")).to_have_attribute("src", authored)
            page.reload()
            player = portrait("#summary-avatar")
            world_defaults = page.evaluate("""async () => (await import('/js/core.js')).state.view.ui.portrait_defaults""")
            assert player[0] in world_defaults and player[0] != nearby[0]
            page.locator("#scene-player-bag").click()
            assert portrait("#player-sheet-avatar") == player
            page.keyboard.press("Escape")
            page.reload()
            assert portrait("#summary-avatar") == player
            avatar = page.locator("#summary-avatar")
            page.evaluate("""async () => {
                const {paintAvatar} = await import('/js/art.js');
                const {state} = await import('/js/core.js');
                paintAvatar(document.querySelector('#summary-avatar'), {...state.view.player, portrait: state.view.ui.cover_art});
            }""")
            pw.expect(avatar.locator("img")).to_be_visible()
            assert "/world-art/" in avatar.locator("img").get_attribute("src")
            page.evaluate("""async () => {
                const {paintAvatar} = await import('/js/art.js');
                const {state} = await import('/js/core.js');
                paintAvatar(document.querySelector('#summary-avatar'), {...state.view.player, portrait: '/world-art/'+'0'.repeat(64)+'.webp'});
            }""")
            assert portrait("#summary-avatar") == player
            page.route("**/world-art/*.webp", lambda request: request.fulfill(status=404))
            page.evaluate("""async () => {
                const {paintAvatar} = await import('/js/art.js');
                paintAvatar(document.querySelector('#summary-avatar'), {id: 'miner_guhe'});
            }""")
            assert portrait("#summary-avatar") == ["/portrait-15.webp", 448, 448]
        finally:
            page.close()


def test_return_recap_only_shows_unread_events_in_the_selected_world(tmp_path, browser):
    first, second = [
        create_instance(WORLDS / "gate_town", name, tmp_path)
        for name in ("recap-first", "recap-second")
    ]
    for db in (first, second):
        with closing(ControlService(db)) as service:
            service.enter_player("hero", "entrepreneur", "青禾")
            store = service.platform.store
            with store.transaction():
                # The second town's first visit has no recent public events.
                if db == second:
                    store.repositories.metadata.set("world_minute", 2000)
                else:
                    store.repositories.events.append_event("town.market_delivery", "hero", 0, {"summary": "昨日的布卷已交割"})

    with ControlHTTPServer(("127.0.0.1", 0), first, runtime_root=tmp_path) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        page = browser.new_page()
        url = f"http://127.0.0.1:{server.server_port}"
        card = page.locator("#recap-card")

        def enter():
            page.goto(url)
            pw.expect(page.locator("#scene-title")).to_have_text("门前广场", timeout=15000)

        def record(summary):
            store = server.control.platform.store
            with store.transaction():
                minute = store.repositories.metadata.world_minute()
                store.repositories.events.append_event("town.market_delivery", "hero", minute, {"summary": summary})

        try:
            page.goto(url + "/#owner=" + server.operator_token)
            page.get_by_role("button", name="继续 青禾").first.click()
            pw.expect(page.locator("#scene-title")).to_have_text("门前广场")
            pw.expect(card).to_be_hidden()
            page.goto("about:blank")
            record("今日的布卷已交割")
            enter()
            pw.expect(card).to_contain_text("今日的布卷已交割")
            pw.expect(card).not_to_contain_text("昨日的布卷已交割")
            page.locator("#recap-dismiss").click()
            page.reload()
            pw.expect(page.locator("#scene-title")).to_have_text("门前广场")
            pw.expect(card).to_be_hidden()
            page.goto("about:blank")
            assert server.activate_instance({"instance_id": "recap-second"})["status"] == "accepted"
            page.goto(url + "/#owner=" + server.operator_token)
            page.get_by_role("button", name="继续 青禾").first.click()
            pw.expect(page.locator("#scene-title")).to_have_text("门前广场")
            pw.expect(card).to_be_hidden()
            page.goto("about:blank")
            record("新镇送来头批药材")
            enter()
            pw.expect(card).to_contain_text("新镇送来头批药材")
            pw.expect(card).not_to_contain_text("布卷")
        finally:
            page.close()
            server.shutdown()
            thread.join()


def test_gate_town_pump_promise_offers_a_choice_at_the_workshop(tmp_path, browser):
    from test_gate_town_pump_promise import begin_lesson
    from test_gate_town import PLAYER, stage_inn_actor

    database = create_instance(WORLDS / "gate_town", "town-pump-promise", tmp_path)
    with closing(ControlService(database)) as service:
        assert service.enter_player(PLAYER, "entrepreneur", "叶枫")["status"] == "accepted"
        begin_lesson(service)
        stage_inn_actor(service, PLAYER, "old_workshop")

    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 叶枫").first.click()
            encounter = page.locator("#scene-encounters")
            pw.expect(encounter.get_by_text("苏陶到了，工台先给谁？", exact=True)).to_be_visible()
            pw.expect(encounter.get_by_role("button", name="先帮白砾修车 · 70 分")).to_be_enabled()
            choice = encounter.get_by_role("button", name="替苏陶向唐真开口")
            pw.expect(choice).to_be_visible()
            pw.expect(choice).to_be_enabled()
            choice.click()
            pw.expect(encounter.get_by_text("苏陶的请求已经记进旧站账", exact=True)).to_be_visible(timeout=20000)
            encounter.get_by_role("button", name="读手记").click()
            pw.expect(page.locator("#journal-encounters")).to_contain_text("我参与了")
        finally:
            page.close()


def test_gate_town_encounter_leads_from_a_fresh_square_to_the_workshop(tmp_path, browser):
    from sim2.simulation.runner import SimulationRunner

    database = create_instance(WORLDS / "gate_town", "first-workshop-visit", tmp_path)
    with closing(ControlService(database)) as service:
        assert service.enter_player("hero", "entrepreneur", "叶枫")["status"] == "accepted"
        opening, = service.player_view("hero")["encounters"]
        assert not opening["history"]
        SimulationRunner(service.platform, {}).run(56, require_running=False)
        live, = service.player_view("hero")["encounters"]
        assert live["deadline"] > 56 and live["history"]

    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 叶枫").first.click()
            encounter = page.locator("#scene-encounters")
            pw.expect(encounter).to_contain_text("工台先给谁")
            assert encounter.bounding_box()["y"] < 900
            encounter.get_by_role("button", name="去旧站").click()
            selection = page.locator("#map-selection")
            pw.expect(selection.get_by_role("heading")).to_have_text("旧站修具台")
            pw.expect(selection).to_contain_text("工台先给谁")
            selection.get_by_role("button", name="先去北棚货场").click()
            pw.expect(page.locator("#scene-title")).to_have_text("北棚货场", timeout=20000)
            page.locator("#route-progress").get_by_role("button", name="继续").click()
            pw.expect(page.locator("#scene-title")).to_have_text("旧站修具台", timeout=20000)
            pw.expect(encounter).to_contain_text("替苏陶向唐真开口")
            page.get_by_role("button", name="手记", exact=True).click()
            journal = page.locator("#journal-encounters")
            pw.expect(journal).to_contain_text("苏陶到了旧站")
            pw.expect(journal.get_by_text("我参与了")).to_have_count(0)
            journal.get_by_role("button", name="取消追踪").click()
            pw.expect(journal).to_be_hidden()
        finally:
            page.close()


def test_player_can_accept_a_residents_water_offer_in_the_conversation(tmp_path, browser):
    from test_gate_town import PLAYER, stage_inn_actor
    from test_gate_town_pump_promise import PUMP, begin_lesson, do

    db = create_instance(WORLDS / "gate_town", "revisit-water", tmp_path)
    with closing(ControlService(db)) as service:
        service.enter_player(PLAYER, "entrepreneur", "叶枫")
        begin_lesson(service)
        stage_inn_actor(service, PLAYER, "old_workshop")
        do(service, "ask_pump_lesson_first")
        stage_inn_actor(service, PLAYER, "water_court")
        stage_inn_actor(service, PUMP, "water_court", {"water": 2}, rested=True)
        initial = service.platform.store.repositories.entities.get_agent(PLAYER)["inventory"]

    with server_url(tmp_path, db) as url:
        page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 叶枫").first.click()
            page.locator("#street-people").get_by_role("button", name="苏陶", exact=False).click()
            page.locator("#talk-message").fill("能匀我一份随身的水吗？")
            page.locator("#talk-send").click()
            card = page.locator("#character-offers .trade-card")
            pw.expect(card).to_contain_text("来自 苏陶")
            card.get_by_role("button", name="接受").click()
            pw.expect(card).to_have_count(0)
        finally:
            page.close()
    with closing(ControlService(db)) as service:
        inventory = service.platform.store.repositories.entities.get_agent(PLAYER)["inventory"]
        assert inventory["coin"] == initial["coin"] - 5
        assert inventory["water"] == initial["water"] + 1


def test_lost_entry_replies_recover_on_browser_reload(tmp_path, browser):
    database = create_instance(WORLDS / "gate_town", "lost-entry", tmp_path)
    with server_url(tmp_path, database) as url:
        page = browser.new_page()
        replies = []
        try:
            def lose_response(route):
                response = route.fetch()
                replies.append(response.json()["player_id"])
                route.abort("failed")

            page.route("**/api/v1/player/enter", lose_response)
            page.goto(url)
            page.locator("#entry-name").fill("小雨")
            page.locator("#entry-submit").click()
            pw.expect(page.locator("#entry-error")).not_to_be_empty()
            assert len(replies) == 2 and len(set(replies)) == 1
            page.unroute("**/api/v1/player/enter")
            page.reload()
            page.get_by_role("button", name="继续 小雨").first.click()
            pw.expect(page.locator("#game")).to_be_visible()
            assert page.evaluate("async () => (await import('/js/core.js')).state.playerId") == replies[0]
        finally:
            page.close()


def test_browser_continues_only_remaining_wait_after_reload(tmp_path, browser):
    from sim2.api.v1.tasks import TaskRecord
    from sim2.platform.manual_waits import ManualWaitHistory

    db = create_instance(WORLDS / "starter_village", "resume-wait", tmp_path)
    with closing(ControlService(db)) as service:
        assert service.enter_player("hero", "courier", "小雨")["status"] == "accepted"
        progress = TaskRecord("task_previous", "hero", "resume-wait", "offline", 4, 0)
        ManualWaitHistory(service.platform.store).save(progress.snapshot())
        service.platform.step()
    with server_url(tmp_path, db) as url:
        page = browser.new_page()
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 小雨").first.click()
            page.wait_for_function("async () => (await import('/js/core.js')).state.view?.player?.id === 'hero'")
            task = page.evaluate("""async () => {
              const actions = await import('/js/actions.js');
              localStorage.setItem('sim2.wait.' + JSON.stringify(['resume-wait', 'hero']),
                JSON.stringify({id: 'task_previous', minutes: 4, purpose: 'wait'}));
              return actions.awaitWaitTask(await actions.startWaitTask(4));
            }""")
            assert (task["start_minute"], task["requested_minutes"], task["world_minute"]) == (1, 3, 4)
        finally:
            page.close()


def test_gate_town_returns_to_the_customer_from_yesterdays_receipt(tmp_path, browser):
    db = create_instance(WORLDS / "gate_town", "customer-return", tmp_path)
    with closing(ControlService(db)) as service:
        service.enter_player("hero", "entrepreneur", "叶枫")
        store = service.platform.store
        with store.transaction():
            store.repositories.events.append_event("town.plot_sale", "orderly_fenghe", 30, {
                "seller_id": "hero", "goods": "meal", "paid": 35,
                "location_id": "gate_shop_plot", "action_id": "buy_goods",
                "parameters": {"kind": "buy_plot_meal"},
            })
            assert not service.player_view("hero")["return_visits"]
            store.repositories.metadata.set("world_minute", 1440)
    with server_url(tmp_path, db) as url:
        page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 叶枫").first.click()
            visit = page.locator("#return-visit")
            pw.expect(visit).to_contain_text("冯禾从你柜上买过温饭")
            for _ in range(3):
                if page.locator("#scene-title").inner_text() == "南巷诊所":
                    break
                go = visit.locator("#return-visit-go")
                pw.expect(go).to_be_enabled()
                expected = go.inner_text().removeprefix("先去").removeprefix("去")
                go.click()
                pw.expect(page.locator("#scene-title")).to_have_text(expected, timeout=35000)
            pw.expect(page.locator("#scene-title")).to_have_text("南巷诊所", timeout=35000)
            page.reload()
            pw.expect(visit).to_contain_text("冯禾从你柜上买过温饭")
            visit.get_by_role("button", name="稍后再说").click()
            pw.expect(visit).to_be_hidden()
            page.reload()
            pw.expect(page.locator("#scene-title")).to_have_text("南巷诊所")
            pw.expect(visit).to_be_hidden()
            page.get_by_role("button", name="纪事", exact=True).click()
            page.locator("#journal-visits").get_by_role("button", name="在现场查看").click()
            pw.expect(visit).to_be_visible()
        finally:
            page.close()


def test_player_dialogue_ignores_late_failure_and_target_only_action_can_submit(tmp_path, browser):
    db = create_instance(WORLDS / "starter_village", "conversation-order", tmp_path)
    with server_url(tmp_path, db) as url:
        page = browser.new_page()
        try:
            page.goto(url)
            page.locator("#entry-name").fill("访客")
            page.locator("#entry-submit").click()
            pw.expect(page.locator("#game")).to_be_visible()
            page.wait_for_function("async () => Boolean((await import('/js/core.js')).state.view)")
            # Hold an older read for the same resident until the new exchange is visible.
            page.evaluate("""async () => {
                const {state} = await import('/js/core.js');
                const {loadDialogue} = await import('/js/actions.js');
                const fetch = window.fetch;
                const reads = [];
                window.fetch = (url, options) => String(url).includes('dialogue?with=resident')
                    ? new Promise(resolve => reads.push(resolve)) : fetch(url, options);
                try {
                    state.selectedCharacter = {id: 'resident'};
                    const older = loadDialogue('resident');
                    const newer = loadDialogue('resident');
                    const json = (body, status) => new Response(JSON.stringify(body), {
                        status, headers: {'Content-Type': 'application/json'}
                    });
                    reads[1](json({exchanges: [{speaker_id: 'resident', message: '刚刚收到的答复'}]}, 200));
                    await newer;
                    reads[0](json({message: '暂不可用'}, 503));
                    await older;
                } finally {
                    window.fetch = fetch;
                }
            }""")
            pw.expect(page.locator("#dialogue-list")).to_contain_text("刚刚收到的答复")

            page.evaluate("""async () => {
                window.targetChoice = (await import('/js/render_actions.js')).openActionDialog({
                    name: '选择同行者', target_required: true,
                    target_options: [{id: 'resident', name: '同行居民'}], parameters: []
                });
            }""")
            page.get_by_role("button", name="开始行动").click()
            assert page.evaluate("window.targetChoice") == {"target": {"name": "resident"}, "parameters": {}}
            page.evaluate("""async () => {
                window.messageChoice = (await import('/js/render_actions.js')).openActionDialog({
                    name: '留言', parameters: ['message (string, required): 留言']
                });
            }""")
            message = page.get_by_role("dialog").get_by_role("textbox")
            message.fill("   ")
            page.get_by_role("button", name="开始行动").click()
            assert not message.evaluate("field => field.checkValidity()")
            message.fill("明天见")
            page.get_by_role("button", name="开始行动").click()
            assert page.evaluate("window.messageChoice")["parameters"] == {"message": "明天见"}
        finally:
            page.close()


def test_gate_town_first_day_runs_from_the_shop_scene(tmp_path, browser):
    from test_gate_town import stage_inn_actor

    database = create_instance(WORLDS / "gate_town", "first-shop-day", tmp_path)
    with closing(ControlService(database)) as service:
        assert service.enter_player("hero", "entrepreneur", "铺主")["status"] == "accepted"
        stage_inn_actor(service, "hero", "gate_shop_plot", {"coin": 0}, rested=True)
        stage_inn_actor(service, "host_hefeng", "gate_shop_plot", rested=True)
        with service.platform.store.transaction():
            service.platform.store.repositories.metadata.set("world_minute", 140)
            tick = service.platform._services["tick"]
            for key, value in {
                "plot_owner": "hero", "plot_name": "灯下饭铺", "plot_stage": 3, "plot_capacity": 6,
                "plot_has_workbench": 1, "plot_meals": 3, "plot_funds": 0, "inn_food": 4,
            }.items():
                tick.set_world_property(key, value)

    with server_url(tmp_path, database) as url:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 铺主").first.click()
            counter = page.get_by_role("region", name="灯下饭铺")
            pw.expect(counter.get_by_text("等第一位客人")).to_be_visible()
            pw.expect(counter).to_contain_text("货架温饭3 份")
            pw.expect(counter).to_contain_text("随身钱0 分")
            pw.expect(counter).to_contain_text("采购时会一次买两份")
            counter.get_by_text("灶台", exact=True).click()
            pw.expect(counter.get_by_role("button", name="在店里开灶备饭", exact=False)).to_contain_text("腾出六份空间")
            counter.get_by_role("button", name="在柜边等客", exact=False).click()
            pw.expect(counter.get_by_text("第一笔生意做成了")).to_be_visible(timeout=35000)
            pw.expect(counter).to_contain_text("何风 · 买走 2 份温饭 · 钱柜实收 80 分")
            pw.expect(counter).to_contain_text("货架温饭1 份")
            pw.expect(counter).to_contain_text("还剩最后一份饭")

            counter.get_by_text("钱柜", exact=True).click()
            counter.get_by_role("button", name="从钱柜提取货款", exact=False).click()
            field = page.get_by_role("dialog").get_by_role("spinbutton")
            field.fill("80")
            field.press("Enter")
            pw.expect(counter).to_contain_text("随身钱80 分", timeout=25000)
            pw.expect(counter).to_contain_text("钱柜实收0 分")
            pw.expect(counter).to_contain_text("何风 · 买走 2 份温饭 · 钱柜实收 80 分")

            page.locator("#scene-stations").get_by_role("button", name="柜台", exact=True).click()
            counter.get_by_role("button", name="从柜台取回温饭", exact=False).click()
            field.press("Enter")
            pw.expect(counter).to_contain_text("货架温饭0 份", timeout=25000)
            nav = page.get_by_role("navigation", name="游戏画面")
            for label, entry in (("角色", "#character-shop-sale"), ("纪事", "#journal-shop-sale")):
                nav.get_by_role("button", name=label, exact=True).click()
                pw.expect(page.locator(entry)).to_contain_text("何风 · 买走 2 份温饭 · 钱柜实收 80 分")
            assert not errors
        finally:
            page.close()

    with closing(ControlService(database)) as service:
        repo = service.platform.store.repositories
        receipt, = repo.events.recent_events_by_types(["town.counter_order_paid"])
        assert (receipt["buyer_id"], receipt["units"], receipt["paid"]) == ("host_hefeng", 2, 80)
        assert repo.metadata.world_properties()["plot_funds"] == 0
        assert repo.entities.get_agent("hero")["inventory"]["coin"] == 80
        with service.platform.store.transaction():
            repo.metadata.set("world_minute", 1440)
        visit, = service.player_view("hero")["return_visits"]
        assert visit["event_id"] == receipt["event_id"]
        assert visit["resident_id"] == "host_hefeng"
        from sim2.platform.resident_conversations import authored_reply
        line = authored_reply(service.platform.store, service.platform.conditions,
                              repo.entities.get_agent("host_hefeng"), "buying", speaker_id="hero")
        assert "两份饭都进了南巷的柜" in line


def test_scheduled_transport_drag_and_sign_a_shore_then_reload(tmp_path, browser):
    db = create_instance(WORLDS / "borrowed_shores", "shores-browser", tmp_path)
    with closing(ControlService(db)) as service:
        assert service.enter_player("hero", "linekeeper", "小桥")["status"] == "accepted"
    with server_url(tmp_path, db) as url:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 小桥").first.click()
            board = page.locator("#transport-game")
            pw.expect(board.get_by_text("两岸亮灯", exact=True)).to_be_visible()
            pw.expect(board.get_by_role("button", name="先给医棚送药")).to_be_visible()
            pw.expect(board.get_by_role("button", name="先给船坞送木")).to_be_visible()
            board.get_by_role("button", name="本潮先不排桥").click()
            pw.expect(board.get_by_text("确认跳过排桥？", exact=False)).to_be_visible()
            board.get_by_role("button", name="返回安排").click()
            pw.expect(board.get_by_text("17:40", exact=True)).to_be_visible()
            canvas = board.locator("canvas")
            pw.expect(canvas).to_be_visible()
            box = canvas.bounding_box()
            assert box is not None
            page.wait_for_timeout(350)
            page.mouse.move(box["x"] + box["width"] * .28, box["y"] + box["height"] * .52)
            page.mouse.down()
            page.mouse.move(box["x"] + box["width"] * .74, box["y"] + box["height"] * .66, steps=14)
            page.mouse.up()
            pw.expect(board.locator(".transport-plan")).to_contain_text("医棚")
            pw.expect(board.locator(".transport-plan")).to_contain_text("桥木 × 4")
            board.get_by_role("button", name="确认送药箱去医棚").click()
            pw.expect(board.get_by_text("17:45", exact=True)).to_be_visible()
            board.get_by_role("button", name="把灯油随药送去医棚").click()
            pw.expect(board.get_by_text("17:50", exact=True)).to_be_visible()
            for action, expected in (("涨潮，主班出发", "18:00"), ("看货物到岸", "18:08"), ("收桥并结算", "18:20")):
                board.get_by_role("button", name=f"{action} · {expected}", exact=True).click()
                pw.expect(board.locator(".transport-header").get_by_text(expected, exact=True).first).to_be_visible()
            board.get_by_role("button", name="潮册").click()
            pw.expect(board.locator(".transport-receipt > p").filter(has_text="医棚实际签收 3 份药箱。")).to_be_visible()
            page.reload()
            pw.expect(board.get_by_text("18:20", exact=True)).to_be_visible()
            pw.expect(board.get_by_text("药箱 3 / 桥木 0", exact=True)).to_be_visible()
            assert not errors
        finally:
            page.close()


def test_scheduled_transport_guides_a_first_time_player_through_the_split(tmp_path, browser):
    db = create_instance(WORLDS / "borrowed_shores", "shores-guided", tmp_path)
    with closing(ControlService(db)) as service:
        assert service.enter_player("hero", "linekeeper", "阿潮")["status"] == "accepted"
    with server_url(tmp_path, db) as url:
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 阿潮").first.click()
            board = page.locator("#transport-game")
            panel = board.locator(".transport-panel")

            def click(name):
                board.get_by_role("button", name=name).click()

            click("问池鹭能否用小舟带药")
            pw.expect(panel.get_by_text("池鹭回复", exact=False)).to_be_visible()
            click("先给船坞送木")
            pw.expect(panel.locator(".transport-plan")).to_contain_text("药箱 × 3")
            click("确认送桥木去船坞")
            pw.expect(panel.get_by_text("赶在涨潮前去旧梯", exact=False)).to_be_visible()
            click("去旧梯 · 5 分钟")
            pw.expect(panel.get_by_text("用掉 1 罐灯油", exact=False)).to_be_visible()
            click("验锚、点灯并押第二签")
            click("涨潮，主班出发 · 18:00")
            click("看货物到岸 · 18:08")
            pw.expect(panel.get_by_text("小舟到了", exact=False)).to_be_visible()
            click("跳过当前机会")
            pw.expect(board.get_by_text("再推进就会错过这箱药", exact=False)).to_be_visible()
            click("返回安排")
            click("接箱并交给阿扉")
            pw.expect(panel.get_by_text("现在搭池鹭的小舟回货台", exact=False)).to_be_visible()
            click("乘空船回货台")
            click("收桥并结算 · 18:20")
            pw.expect(panel.get_by_text("今晚送到了什么")).to_be_visible()
            pw.expect(panel.get_by_text("药箱 1 / 桥木 4", exact=True)).to_be_visible()
            pw.expect(panel.get_by_text("药箱 × 2", exact=True)).to_be_visible()
            click("进入下一夜")
            pw.expect(panel.get_by_text("旧梯归谁用", exact=True)).to_be_visible()
            click("请港务评议开放公共泊位")
            pw.expect(panel.get_by_text("Director · 港务议题", exact=True)).to_be_visible()
            pw.expect(panel.get_by_text("God · 港区变更", exact=True)).to_be_visible()
            click("验收公共泊位")
            click("请池鹭和连苇试跑公共泊位")
            click("本潮先不排桥")
            click("确认继续")
            click("看货物到岸 · 18:08")
            pw.expect(panel.get_by_text("居民已在公共泊位实际签收一箱药", exact=True)).to_be_visible()
            click("收桥并结算 · 18:20")
            pw.expect(panel.get_by_text("Story · 今夜续章", exact=True)).to_be_visible()
        finally:
            page.close()


def test_season_campaign_watch_fund_review_chronicle_then_resume(tmp_path, browser):
    db = create_instance(WORLDS / "borrowed_shores", "shores-season-browser", tmp_path)
    with closing(ControlService(db)) as service:
        service.enter_player("hero", "linekeeper", "阿潮")
    with server_url(tmp_path, db) as url:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 阿潮").first.click()
            board = page.locator("#transport-game")
            board.get_by_role("button", name="进入战役 · 群港如何过冬").click()
            pw.expect(board.get_by_role("heading", name="群港如何过冬")).to_be_visible()
            pw.expect(board.get_by_role("button", name="本潮行动")).to_have_attribute("aria-current", "page")
            pw.expect(board.locator(".campaign-current-plan")).to_contain_text("本潮尚未安排")
            board.get_by_role("button", name="我的事业").click()
            board.get_by_role("button", name="促成港约").click()
            board.get_by_role("button", name="推进一潮").click()
            report = board.get_by_role("region", name="潮后回报")
            pw.expect(report).to_contain_text("第 1 季 · 第 1 潮回报")
            pw.expect(report).to_contain_text("主港作坊少了1份桥材")
            board.get_by_role("button", name="世界变迁").click()
            board.get_by_role("button", name="出资 14 分").click()
            chosen = board.get_by_role("button", name="出资 14 分", exact=True)
            pw.expect(chosen).to_have_attribute("aria-pressed", "true")
            pw.expect(chosen).to_contain_text("已安排")
            pw.expect(board.locator(".campaign-current-plan").get_by_text("获批后支付 14 分")).to_be_in_viewport(ratio=1)
            board.get_by_role("button", name="本潮行动").click()
            pw.expect(board.locator(".campaign-current-plan")).to_contain_text("资助提案 · 议定应急公渡轮值")
            page.reload()
            pw.expect(board.locator(".campaign-current-plan")).to_contain_text("资助提案 · 议定应急公渡轮值")
            board.get_by_role("button", name="推进一潮").click()
            pw.expect(report).to_contain_text("周转金 32 → 18 分")
            pw.expect(report).to_contain_text("池鹭承办")
            board.get_by_role("button", name="低岸 · 新启用 · 制度 · 议定应急公渡轮值").click()
            pw.expect(board.get_by_role("button", name="世界变迁")).to_have_attribute("aria-current", "page")
            pw.expect(board.locator('[data-project="common"]')).to_contain_text("已经生效")
            board.get_by_role("button", name="本潮行动").click()
            pw.expect(board.get_by_role("button", name="本潮行动")).to_have_attribute("aria-current", "page")
            pw.expect(board.locator(".campaign-current-plan")).to_contain_text("本潮尚未安排")
            board.get_by_role("button", name="查看本潮回执").click()
            pw.expect(board.get_by_role("heading", name="本潮回执")).to_be_visible()
            pw.expect(board.locator(".transport-receipt").filter(has_text="池鹭承办")).to_be_visible()
            pw.expect(board.locator(".transport-receipt").filter(has_text="第 1 季 · 1 潮")).to_have_count(0)
            board.get_by_role("button", name="收起", exact=True).click()
            board.get_by_role("button", name="世界变迁").click()
            pw.expect(board.locator(".transport-panel")).to_contain_text("已经生效")
            board.get_by_role("button", name="交给居民至季末").click()
            pw.expect(report).to_contain_text("第 1 季 · 第 8 潮回报")
            pw.expect(report).to_contain_text("浮市凭往季实绩开市")
            pw.expect(board.get_by_role("button", name="浮市 新开市")).to_be_visible()
            board.get_by_role("button", name="我的事业").click()
            pw.expect(board.locator(".transport-panel")).to_contain_text("达成 · 净额")
            board.get_by_role("button", name="潮册").click()
            pw.expect(board.locator(".transport-receipt").first).to_contain_text("浮市凭往季实绩开市")
            pw.expect(board.locator(".transport-receipt").filter(has_text="第1季收束").first).to_contain_text("促成港约达成")
            page.reload()
            pw.expect(board.locator(".transport-header")).to_contain_text("第 2 季")
            pw.expect(report).to_contain_text("促成港约达成")
            board.get_by_role("button", name="返回七夜序章").click()
            pw.expect(board.get_by_role("button", name="先给医棚送药")).to_be_visible()
            assert not errors
        finally:
            page.close()


def test_campaign_phaser_replays_committed_voyage_and_opens_its_receipt(tmp_path, browser):
    db = create_instance(WORLDS / "borrowed_shores", "shores-map-browser", tmp_path)
    with closing(ControlService(db)) as service:
        service.enter_player("hero", "linekeeper", "小桥")
    with server_url(tmp_path, db) as url:
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        try:
            page.goto(url)
            page.get_by_role("button", name="继续 小桥").first.click()
            board = page.locator("#transport-game")
            board.get_by_role("button", name="进入战役 · 群港如何过冬").click()
            stage = board.locator(".transport-canvas")
            canvas = stage.locator("canvas")
            pw.expect(canvas).to_be_visible()
            pw.expect(stage).to_have_attribute("data-voyage", "docked")
            board.get_by_role("button", name="低岸 药箱", exact=True).click()
            pw.expect(board.get_by_role("heading", name="低岸", exact=True)).to_be_visible()
            board.get_by_role("button", name="雇人带班 · 工钱 11").first.click()
            pw.expect(board.get_by_role("button", name="回放航次")).to_have_count(0)
            board.get_by_role("button", name="推进一潮").click()
            pw.expect(board.get_by_role("button", name="低岸 刚到货")).to_be_visible()
            pw.expect(board.get_by_role("region", name="潮后回报")).to_contain_text("周转金 32 → 42 分")
            pw.expect(stage).to_have_attribute("data-voyage", "docked")
            replay = board.get_by_role("button", name="回放航次")
            replay.click()
            pw.expect(stage).to_have_attribute("data-voyage", "replaying")
            pw.expect(stage).to_have_attribute("data-voyage", "docked")

            # The final ship sits just offshore at 94% of the authored clinic route.
            box = canvas.bounding_box()
            assert box is not None
            page.mouse.click(box["x"] + 0.582 * box["width"], box["y"] + 0.665 * box["height"])
            pw.expect(board.get_by_role("heading", name="本潮回执")).to_be_visible()
            receipt = board.locator(".transport-receipt")
            pw.expect(receipt).to_have_count(1)
            pw.expect(receipt).to_contain_text("低岸医棚签收2份药箱")
            pw.expect(board.locator(".transport-footer")).to_contain_text("42 分")

            page.emulate_media(reduced_motion="reduce")
            replay.click()
            pw.expect(stage).to_have_attribute("data-voyage", "docked")
            page.reload()
            pw.expect(stage).to_have_attribute("data-voyage", "docked")
            pw.expect(board.get_by_role("button", name="低岸 刚到货")).to_be_visible()
            assert not errors
        finally:
            page.close()

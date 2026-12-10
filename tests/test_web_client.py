from __future__ import annotations

import json
import logging
import shutil
import subprocess
import threading
import time
from pathlib import Path
from queue import Queue
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
import yaml

from sim2.api.http import ControlHTTPServer, _Handler
from sim2.api.authoring import AuthoringService
from sim2.api.v1.context import ApiError, JsonResponse
from sim2.platform.instances.service import create_instance


def _operator_headers(server: ControlHTTPServer) -> dict[str, str]:
    return {"x-sim2-session": server.issue_session("operator")}


def _observer_headers(server: ControlHTTPServer) -> dict[str, str]:
    return {"x-sim2-session": server.issue_session("observer")}


def _json_request(url: str, payload: dict, headers: dict[str, str] | None = None) -> dict:
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"content-type": "application/json", **(headers or {})},
        method="POST",
    )
    with urlopen(request) as response:
        return json.loads(response.read())


def test_web_launcher_starts_without_an_instance_and_creates_the_first_world(tmp_path: Path):
    runtime_root = tmp_path / "runtime"
    runtime_root.mkdir()
    server = ControlHTTPServer(
        ("127.0.0.1", 0),
        None,
        runtime_root=runtime_root,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(base + "/") as response:
            html = response.read().decode("utf-8")
        assert 'id="entry-create-panel"' in html
        assert "创建一个世界" in html or "创建新世界" in html
        with urlopen(base + "/api/v1/status") as response:
            assert json.loads(response.read())["status"] == "no_world"
        with urlopen(base + "/api/v1/world") as response:
            assert json.loads(response.read())["status"] == "no_world"
        with urlopen(base + "/api/v1/player/entry") as response:
            entry = json.loads(response.read())
        assert entry["status"] == "no_world" and entry["players"] == []
        with urlopen(base + "/api/v1/instances") as response:
            instances = json.loads(response.read())
        assert instances["active_db"] == "" and instances["instances"] == []
        with urlopen(base + "/api/v1/worlds") as response:
            catalog = json.loads(response.read())
        assert catalog["status"] == "ok"
        assert any(item["id"] == "starter_village" for item in catalog["worlds"])
        assert catalog["worlds"][0]["id"] == "tidebound_commons"
        assert all(item["kind"] == "world" for item in catalog["worlds"][:4])
        assert any(item["kind"] == "probe" for item in catalog["worlds"])
        cover = next(item["cover_art"] for item in catalog["worlds"] if item["id"] == "windward_skyfall")
        with urlopen(base + cover) as response:
            assert response.headers.get_content_type() == "image/webp"
            assert "immutable" in response.headers["cache-control"]
            body = response.read()
            assert body[:4] == b"RIFF" and body[8:12] == b"WEBP"
        with urlopen(base + "/api/v1/authoring/schema") as response:
            assert json.loads(response.read())["status"] == "ok"
        with urlopen(base + "/api/v1/authoring/catalog") as response:
            packages = json.loads(response.read())["packages"]
        assert any(item["id"] == "starter_village" for item in packages)

        created = _json_request(
            base + "/api/v1/instances/init",
            {"package_id": "starter_village", "instance_id": "first-web-world", "activate": True},
        )
        assert created["status"] == "passed"
        assert created["activation"]["status"] == "accepted"
        assert created["active"] is True

        with urlopen(base + "/api/v1/world") as response:
            world = json.loads(response.read())
        assert world["status"] == "ok" and world["world_id"] == "starter_village"
        assert world["world_properties"]
        assert isinstance(world["world_property_labels"], dict)
        assert world["cast"] and all({"id", "name", "role"} <= set(item) for item in world["cast"])
        assert all(item["role"] != "player" for item in world["cast"])
        with urlopen(base + "/api/v1/instances") as response:
            instances = json.loads(response.read())
        assert instances["active_db"].endswith("first-web-world/world.sqlite3")

        # Once a world exists, another instance needs the operator boundary.
        with pytest.raises(HTTPError) as forbidden:
            _json_request(base + "/api/v1/instances/init", {"package_id": "starter_village", "instance_id": "second-web-world"})
        assert forbidden.value.code == 403
    finally:
        server.close()
        thread.join(timeout=2)


def test_world_listing_skips_validation_and_the_live_instance_lock(tmp_path, monkeypatch):
    package = tmp_path / "draft"
    package.mkdir()
    (package / "manifest.yaml").write_text(
        "format_version: 2\nworld_id: incomplete\nname: Incomplete\nconfig_version: draft-1\nsources: [missing.yaml]\n",
        encoding="utf-8",
    )

    def unexpected_validation(path):
        pytest.fail(f"the launcher tried to validate {path}")

    monkeypatch.setattr("sim2.api.authoring.validate_config", unexpected_validation)
    server = ControlHTTPServer(
        ("127.0.0.1", 0), None, authoring_root=tmp_path, runtime_root=tmp_path / "runtime",
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with server._control_lock:
            with urlopen(f"http://127.0.0.1:{server.server_port}/api/v1/worlds", timeout=3) as response:
                authored, = json.loads(response.read())["authored"]
        assert authored["id"] == "incomplete" and authored["status"] == "unchecked"
        rejected = server.init_instance({"package_id": "incomplete", "instance_id": "draft-play"})
        assert rejected["status"] == "rejected"
        assert "missing.yaml" in " ".join(rejected["errors"])
    finally:
        server.close()
        thread.join(timeout=3)


@pytest.mark.parametrize("status", [200, 403])
@pytest.mark.parametrize("write_at", ["headers", "body"])
def test_http_disconnect_does_not_attempt_a_second_response(status, write_at, caplog):
    def dispatch(*args, **kwargs):
        if status == 403:
            raise ApiError(403, "forbidden", "the player session belongs to a different world instance")
        return JsonResponse(200, {"status": "ok"})

    def disconnect(*args):
        raise BrokenPipeError

    sent = []
    handler = object.__new__(_Handler)
    handler.server = SimpleNamespace(router=SimpleNamespace(dispatch=dispatch))
    handler.path = "/api/v1/worlds?session_token=stale-test-token"
    handler.command = "GET"
    handler.headers = {}
    handler.send_response = sent.append
    handler.send_header = lambda *args: None
    handler.end_headers = disconnect if write_at == "headers" else lambda: None
    handler.wfile = SimpleNamespace(write=disconnect)
    with caplog.at_level(logging.INFO, logger="sim2.http"):
        handler.do_GET()
    assert sent == [status]
    assert handler.close_connection
    assert "client disconnected" in caplog.text
    assert "stale-test-token" not in caplog.text and "unhandled GET error" not in caplog.text


def test_player_entry_offers_the_existing_character_for_resume(tmp_path: Path):
    config = Path(__file__).parents[1] / "worlds" / "starter_village"
    db_path = create_instance(config, "entry-players", tmp_path / "runtime")
    server = ControlHTTPServer(("127.0.0.1", 0), db_path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(base + "/api/v1/player/entry") as response:
            entry = json.loads(response.read())
        assert entry["players"] == [] and entry["can_create_player"] is True
        origin = entry["origins"][0]["id"]

        entered = _json_request(base + "/api/v1/player/enter", {"player_id": "resume-me", "origin_id": origin, "name": "归来的旅人"})
        assert entered["status"] == "accepted"

        with urlopen(base + "/api/v1/player/entry") as response:
            entry = json.loads(response.read())
        assert entry["can_create_player"] is False
        assert entry["players"][0]["id"] == "resume-me"
        assert entry["players"][0]["name"] == "归来的旅人"

        rejected = _json_request(base + "/api/v1/player/enter", {"player_id": "another-player", "origin_id": origin})
        assert rejected["status"] == "rejected"
        assert rejected["failed_check"] == "player_limit"
    finally:
        server.close()
        thread.join(timeout=2)


def test_http_serves_runtime_and_authoring_workbench(tmp_path: Path):
    config = Path(__file__).parents[1] / "worlds" / "starter_village"
    db_path = create_instance(config, "web-world", tmp_path / "runtime")
    server = ControlHTTPServer(("127.0.0.1", 0), db_path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    template = yaml.safe_load((Path(__file__).parents[1] / "examples" / "orbital-world-template.yaml").read_text(encoding="utf-8"))
    operator = _operator_headers(server)
    try:
        with urlopen(base + "/") as response:
            html = response.read().decode("utf-8")
        assert "下一步" in html
        assert 'id="game"' in html
        assert 'id="action-grid"' in html
        assert 'id="world-feed"' in html
        assert 'id="settings-drawer"' in html
        assert 'id="map-canvas"' in html
        with urlopen(base + "/admin.html") as response:
            admin_html = response.read().decode("utf-8")
        assert "设计世界" in admin_html
        assert "开始游戏" in admin_html
        assert "现在，你在这里" in admin_html
        assert "scene-inspector" in admin_html
        assert "创建并打开游戏" in admin_html
        assert "开始自动运行" in admin_html
        assert "解锁管理" in admin_html
        assert "写作清单" in admin_html
        assert "推荐下一步" in admin_html
        assert 'id="instance-select"' in admin_html
        assert 'id="back-to-game"' in admin_html
        assert 'id="authoring-progress-label"' in admin_html
        assert 'id="authoring-readiness"' in admin_html
        assert 'id="start-package"' in admin_html
        assert 'id="publish-play"' in admin_html
        with urlopen(base + "/admin.css") as response:
            admin_css = response.read().decode("utf-8")
        assert "--serif" in admin_css
        assert ".write-rail" in admin_css
        assert ".readiness-item" in admin_css
        with urlopen(base + "/app.css") as response:
            assert b"--cyan" in response.read()
        with urlopen(base + "/api/v1/authoring/schema") as response:
            schema = json.loads(response.read())
        assert schema["status"] == "ok"
        assert "behavior_trees" in schema["schema"]["properties"]
        with urlopen(base + "/api/v1/authoring/catalog") as response:
            catalog = json.loads(response.read())
        assert catalog["status"] == "ok"
        assert any(item["id"] == "starter_village" for item in catalog["packages"])

        opened = _json_request(base + "/api/v1/authoring/open", {}, headers=operator)
        assert opened["status"] == "passed"
        assert opened["template"]["world"]["id"] == "starter_village"
        opened_compile = _json_request(base + "/api/v1/authoring/compile", {"template": opened["template"], "source_path": opened["source_path"]}, headers=operator)
        assert opened_compile["status"] == "passed"

        compiled = _json_request(base + "/api/v1/authoring/compile", {"template": template, "draft_revision": 4}, headers=operator)
        assert compiled["status"] == "passed"
        assert compiled["draft_revision"] == 4
        assert "manifest.yaml" in compiled["files"]
        assert compiled["diagnostics"] == []

        rejected = _json_request(base + "/api/v1/authoring/compile", {"template": {"world": {}}, "draft_revision": 5}, headers=operator)
        assert rejected["status"] == "rejected"
        assert rejected["diagnostics"]
        assert rejected["diagnostics"][0]["code"] == "template_validation_error"

        smoke = _json_request(base + "/api/v1/authoring/smoke", {"template": template, "minutes": 1}, headers=operator)
        assert smoke["status"] == "passed"
        assert smoke["smoke"]["world_minute"] == 1

        exported = _json_request(base + "/api/v1/authoring/export", {"template": template}, headers=operator)
        assert exported["status"] == "passed"
        assert exported["package_format"] == "yaml-files"
        assert "manifest.yaml" in exported["files"]

        build_rejected = _json_request(base + "/api/v1/authoring/build", {"brief": ""}, headers=operator)
        assert build_rejected["status"] == "rejected"
        assert "brief" in build_rejected["errors"][0]
        try:
            _json_request(base + "/api/v1/operator/dialogue", {"speaker_id": "god", "listener_id": "nobody", "message": "test"})
        except HTTPError as error:
            assert error.code == 403
        else:
            raise AssertionError("God-identity dialogue must require an operator session")
    finally:
        server.close()
        thread.join(timeout=2)


def test_authoring_path_is_limited_to_configured_root(tmp_path: Path):
    root = tmp_path / "worlds"
    root.mkdir()
    service = AuthoringService(root)
    outside = tmp_path / "outside"
    outside.mkdir()
    result = service.open_package(outside)
    assert result["status"] == "rejected"
    assert "authoring_root" in result["errors"][0]


def test_web_catalog_can_create_an_independent_instance_from_a_template(tmp_path: Path):
    config_root = Path(__file__).parents[1] / "worlds"
    db_path = create_instance(Path(__file__).parents[1] / "worlds" / "starter_village", "catalog-host", tmp_path / "runtime")
    server = ControlHTTPServer(("127.0.0.1", 0), db_path, authoring_root=config_root)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    operator = _operator_headers(server)
    try:
        try:
            _json_request(base + "/api/v1/authoring/create", {"package_id": "starter_village", "instance_id": "unauthorized-child"})
        except HTTPError as error:
            assert error.code == 403
        else:
            raise AssertionError("authoring create must require an operator session")
        with urlopen(base + "/api/v1/authoring/catalog") as response:
            catalog = json.loads(response.read())
        assert catalog["status"] == "ok"
        starter = next(item for item in catalog["packages"] if item["id"] == "starter_village")
        assert starter["status"] == "passed"
        created = _json_request(base + "/api/v1/authoring/create", {"package_id": "starter_village", "instance_id": "catalog-child"}, headers=operator)
        assert created["status"] == "passed"
        assert Path(created["db_path"]).is_file()
        assert created["instance_id"] == "catalog-child"
    finally:
        server.close()
        thread.join(timeout=2)


def test_web_player_loop_exposes_actions_and_submits_through_platform(tmp_path: Path):
    config = Path(__file__).parents[1] / "worlds" / "starter_village"
    db_path = create_instance(config, "player-web", tmp_path / "runtime")
    server = ControlHTTPServer(("127.0.0.1", 0), db_path, authoring_root=Path(__file__).parents[1] / "worlds")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(base + "/api/v1/player/entry") as response:
            entry = json.loads(response.read())
        assert entry["status"] == "ok"
        assert entry["origins"]
        entered = _json_request(base + "/api/v1/player/enter", {"player_id": "web_player", "origin_id": entry["origins"][0]["id"], "name": "Web Player"})
        assert entered["status"] == "accepted"
        try:
            urlopen(base + "/api/v1/player/web_player/view")
        except HTTPError as error:
            assert error.code == 403
        else:
            raise AssertionError("player view must require a local player session")
        player_headers = {"x-sim2-session": entered["session_token"]}
        with urlopen(Request(base + "/api/v1/player/web_player/view", headers=player_headers)) as response:
            view = json.loads(response.read())
        assert view["status"] == "ok"
        assert view["player"]["name"] == "Web Player"
        assert view["actions"]
        travel = next(item for item in view["actions"] if item.get("kind") == "travel")
        acted = _json_request(base + "/api/v1/player/web_player/actions", {"behavior_ref": travel["ref"], "parameters": travel["parameters"], "confidence": 1, "reason": "Player chose the route."}, headers=player_headers)
        assert acted["status"] == "accepted"
        with urlopen(Request(base + "/api/v1/player/web_player/view", headers=player_headers)) as response:
            active_view = json.loads(response.read())
        assert active_view["active_task"]["action"] or active_view["active_task"]["bt"]
        assert not any(item.get("kind") == "travel" for item in active_view["actions"])
    finally:
        server.close()
        thread.join(timeout=2)


class _SlowWaitProvider:
    cooldown_remaining = 0.0

    def complete_json(self, *, system, context, tools=None, messages=None):
        time.sleep(0.02)
        return {"intent_type": "wait", "reason": "Test runtime advances without model side effects."}


def _wait_until(predicate, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("condition was not reached before timeout")


def test_web_console_covers_all_cli_commands(tmp_path: Path):
    import shutil

    worlds_root = tmp_path / "console-worlds"
    shutil.copytree(Path(__file__).parents[1] / "worlds" / "starter_village", worlds_root / "starter_village")
    runtime_root = tmp_path / "runtime"
    db_path = create_instance(worlds_root / "starter_village", "console-all", runtime_root)

    def providers(_name):
        return {role: _SlowWaitProvider() for role in ("agent_decision", "agent_reflection", "god", "story")}

    server = ControlHTTPServer(("127.0.0.1", 0), db_path, authoring_root=worlds_root, runtime_provider_factory=providers)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    operator = _operator_headers(server)
    try:
        with urlopen(base + "/admin.html") as response:
            html = response.read().decode("utf-8")
        assert "命令" in html
        assert "console-result" in html
        assert "console-init" in html

        validated = _json_request(base + "/api/v1/authoring/validate", {"package_id": "starter_village"}, headers=operator)
        assert validated["status"] == "passed", validated
        described = _json_request(base + "/api/v1/authoring/describe", {"package_id": "starter_village"}, headers=operator)
        assert described["status"] == "passed", described
        assert described["world_id"] == "starter_village"

        with urlopen(base + "/api/v1/authoring/schema") as response:
            assert json.loads(response.read())["status"] == "ok"

        opened = _json_request(base + "/api/v1/authoring/open", {}, headers=operator)
        assert opened["status"] == "passed"
        built = _json_request(
            base + "/api/v1/authoring/build-world",
            {"template": opened["template"], "source_path": opened["source_path"], "output": "console_built", "overwrite": True},
            headers=operator,
        )
        assert built["status"] == "passed", built
        assert (worlds_root / "console_built" / "manifest.yaml").is_file()

        inited = _json_request(
            base + "/api/v1/instances/init",
            {"package_id": "starter_village", "instance_id": "console-init-child"},
            headers=operator,
        )
        assert inited["status"] == "passed", inited

        observer = json.loads(urlopen(Request(base + "/api/v1/observer/summary?limit=5", headers=operator)).read())
        agent_id = observer["agents"][0]["id"]
        decided = _json_request(base + "/api/v1/operator/decide", {"agent_id": agent_id, "role": "agent_decision"}, headers=operator)
        assert decided["result"]["status"] in {"accepted", "wait", "skipped", "rejected"}, decided

        simulated = _json_request(base + "/api/v1/operator/simulate", {"minutes": 2}, headers=operator)
        assert simulated["status"] == "ok", simulated
        assert simulated["report"]["end_minute"] >= simulated["report"]["start_minute"] + 2

        created = _json_request(base + "/api/v1/operator/snapshots", {"label": "console"}, headers=operator)
        assert created["status"] == "ok", created
        listed = json.loads(Request(base + "/api/v1/operator/snapshots", headers=operator).get_full_url() and urlopen(Request(base + "/api/v1/operator/snapshots", headers=operator)).read())
        assert any(item["snapshot_id"] == created["snapshot_id"] for item in listed["snapshots"])
        restored = _json_request(base + f"/api/v1/operator/snapshots/{created['snapshot_id']}/restore", {"snapshot_id": created["snapshot_id"]}, headers=operator)
        assert restored["status"] == "ok", restored

        with urlopen(base + "/api/v1/player/entry") as response:
            entry = json.loads(response.read())
        player_headers = {}
        entered = _json_request(base + "/api/v1/player/enter", {"player_id": "console_p1", "origin_id": entry["origins"][0]["id"]}, headers=None)
        assert entered["status"] == "accepted"
        player_headers = {"x-sim2-session": entered["session_token"]}
        with urlopen(Request(base + "/api/v1/player/console_p1/trades", headers=player_headers)) as response:
            assert json.loads(response.read())["status"] == "ok"
        # Invalid offer still goes through Platform validation instead of 500.
        bad_counter = _json_request(
            base + "/api/v1/player/console_p1/trades/missing/counter",
            {"give": {}, "want": {}},
            headers=player_headers,
        )
        assert bad_counter["status"] == "rejected"
        bad_reject = _json_request(
            base + "/api/v1/player/console_p1/trades/missing/reject", {}, headers=player_headers
        )
        assert bad_reject["status"] == "rejected"
        injected = _json_request(base + "/api/v1/operator/events", {"event_type": "story.note", "payload": {"text": "console"}}, headers=operator)
        assert injected["status"] in {"accepted", "rejected"}, injected
    finally:
        server.close()
        thread.join(timeout=3)


def test_web_runtime_controls_and_instance_hot_switch(tmp_path: Path):
    world = Path(__file__).parents[1] / "worlds" / "three_lanterns_town"
    runtime_root = tmp_path / "runtime"
    first = create_instance(world, "web-first", runtime_root)
    create_instance(world, "web-second", runtime_root)

    def providers(_name):
        return {
            role: _SlowWaitProvider()
            for role in ("agent_decision", "agent_reflection", "god", "story")
        }

    server = ControlHTTPServer(("127.0.0.1", 0), first, runtime_provider_factory=providers)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    operator = _operator_headers(server)
    try:
        try:
            _json_request(base + "/api/v1/runtime/start", {"max_world_minutes": 2, "max_llm_calls": 20})
        except HTTPError as error:
            assert error.code == 403
        else:
            raise AssertionError("runtime start must require an operator session")

        with urlopen(base + "/api/v1/instances") as response:
            instances = json.loads(response.read())
        assert instances["status"] == "ok"
        assert {item["instance_id"] for item in instances["instances"]} >= {"web-first", "web-second"}
        assert next(item for item in instances["instances"] if item["instance_id"] == "web-first")["active"]

        stale_player_token = server.issue_session("player", player_id="han_qiu")

        switched = _json_request(base + "/api/v1/instances/activate", {"instance_id": "web-second"}, headers=operator)
        assert switched["status"] == "accepted", switched
        assert server.database_path == runtime_root.resolve() / "instances" / "web-second" / "world.sqlite3"
        assert server.registry.latest() == server.database_path
        try:
            urlopen(Request(base + "/api/v1/player/han_qiu/view", headers={"x-sim2-session": stale_player_token}))
        except HTTPError as error:
            assert error.code == 403
        else:
            raise AssertionError("player sessions must be scoped to one world instance")

        stopped_without_worker = _json_request(base + "/api/v1/runtime/stop", {"reason": "test-idle-stop"}, headers=operator)
        assert stopped_without_worker["state"] == "stopped", stopped_without_worker
        assert json.loads(urlopen(base + "/api/v1/status").read())["status"] == "paused"

        budget_run = _json_request(
            base + "/api/v1/runtime/start",
            {"max_world_minutes": 100, "max_llm_calls": 1},
            headers=operator,
        )
        assert budget_run["status"] == "accepted", budget_run
        _wait_until(lambda: not json.loads(urlopen(base + "/api/v1/runtime").read())["running"])
        assert json.loads(urlopen(base + "/api/v1/runtime").read())["state"] == "paused_budget"

        started = _json_request(
            base + "/api/v1/runtime/start",
            {"max_world_minutes": 100, "max_llm_calls": 200},
            headers=operator,
        )
        assert started["status"] == "accepted", started
        duplicate = _json_request(
            base + "/api/v1/runtime/start",
            {"max_world_minutes": 100, "max_llm_calls": 200},
            headers=operator,
        )
        assert duplicate["status"] == "rejected"
        assert duplicate["failed_check"] == "already_running"
        try:
            _json_request(
                base + "/api/v1/player/han_qiu/wait",
                {},
                headers=operator,
            )
        except HTTPError as error:
            assert error.code == 409
            assert json.loads(error.read())["failed_check"] == "runtime_running"
        else:
            raise AssertionError("manual wait must be rejected while the runtime is running")
        _wait_until(lambda: json.loads(urlopen(base + "/api/v1/runtime").read())["state"] in {"running", "pausing", "paused"})

        paused = _json_request(base + "/api/v1/runtime/pause", {"reason": "test"}, headers=operator)
        assert paused["status"] in {"pausing", "paused"}, paused
        _wait_until(lambda: not json.loads(urlopen(base + "/api/v1/runtime").read())["running"])
        runtime = json.loads(urlopen(base + "/api/v1/runtime").read())
        assert runtime["state"] in {"paused", "cooldown", "paused_budget"}

        resumed = _json_request(base + "/api/v1/runtime/resume", {"reason": "test"}, headers=operator)
        assert resumed["status"] == "accepted", resumed
        assert resumed["run_id"] == started["run_id"]
        assert resumed["llm_calls_this_run"] >= runtime["llm_calls_this_run"]
        _wait_until(lambda: json.loads(urlopen(base + "/api/v1/runtime").read())["running"])

        stopped = _json_request(base + "/api/v1/runtime/stop", {"reason": "test-stop"}, headers=operator)
        assert stopped["status"] == "accepted", stopped
        _wait_until(lambda: not json.loads(urlopen(base + "/api/v1/runtime").read())["running"])
        assert json.loads(urlopen(base + "/api/v1/runtime").read())["state"] == "stopped"

        before_step = json.loads(urlopen(base + "/api/v1/runtime").read())["world_minute"]
        stepped = _json_request(base + "/api/v1/runtime/step", {}, headers=operator)
        assert stepped["to_minute"] == before_step + 1
        assert stepped["runtime"]["state"] == "paused"
    finally:
        server.close()
        thread.join(timeout=3)


def test_web_dialogue_accepts_names_and_reports_missing_participant(tmp_path: Path):
    from sim2.platform.instances.service import create_instance as _create

    config = Path(__file__).parents[1] / "worlds" / "tidebound_commons"
    db_path = _create(config, "dialogue-names", tmp_path / "runtime")
    server = ControlHTTPServer(("127.0.0.1", 0), db_path, authoring_root=Path(__file__).parents[1] / "worlds")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(base + "/api/v1/player/entry") as response:
            entry = json.loads(response.read())
        entered = _json_request(base + "/api/v1/player/enter", {"player_id": "player_one", "origin_id": entry["origins"][0]["id"], "name": "Ari"})
        assert entered["status"] == "accepted"
        player_headers = {"x-sim2-session": entered["session_token"]}
        by_names = _json_request(
            base + "/api/v1/player/player_one/dialogue",
            {"listener_id": "玛拉", "topic": "general", "message": "hi by names"},
            headers=player_headers,
        )
        assert by_names["status"] == "accepted", by_names
        assert by_names["reply"]["status"] == "pending"
        store = server.control.platform.store
        with store.transaction():
            resident = store.repositories.entities.get_agent("mara")
            resident["controller"] = "bt"
            store.repositories.entities.update_agent("mara", resident)
        delivered = _json_request(
            base + "/api/v1/player/player_one/dialogue",
            {"listener_id": "玛拉", "topic": "general", "message": "please note the new route"},
            headers=player_headers,
        )
        assert delivered["status"] == "accepted", delivered
        assert delivered["reply"]["status"] == "recorded"
        missing = _json_request(
            base + "/api/v1/player/player_one/dialogue",
            {"listener_id": "nobody_xyz", "topic": "general", "message": "hi"},
            headers=player_headers,
        )
        assert missing["status"] == "rejected", missing
        assert missing["missing"] == "nobody_xyz"
        assert "mara" in missing["allowed_values"]
    finally:
        server.close()
        thread.join(timeout=3)


def test_observer_feeds_show_npc_dialogue_and_decisions(tmp_path: Path):
    config = Path(__file__).parents[1] / "worlds" / "tidebound_commons"
    db_path = create_instance(config, "observer-feeds", tmp_path / "runtime")
    server = ControlHTTPServer(("127.0.0.1", 0), db_path, authoring_root=Path(__file__).parents[1] / "worlds")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(base + "/admin.html") as response:
            html = response.read().decode("utf-8")
        assert "NPC 对话" in html
        assert "决策动态" in html
        with urlopen(Request(base + "/api/v1/observer/dialogue?limit=10", headers=_observer_headers(server))) as response:
            assert json.loads(response.read())["exchanges"] == []
        assert server.control.platform.submit_dialogue("mara", "selene", "general", "The tide is turning.")["status"] == "accepted"
        with urlopen(Request(base + "/api/v1/observer/dialogue?limit=10", headers=_observer_headers(server))) as response:
            exchanges = json.loads(response.read())["exchanges"]
        assert exchanges[-1]["message"] == "The tide is turning."
        assert exchanges[-1]["speaker"] == "玛拉"
        server.control.platform.inject_event("behavior.completed", {"behavior_id": "travel", "result": "arrived safely"}, actor_id="mara")
        with urlopen(Request(base + "/api/v1/observer/decisions?limit=10", headers=_observer_headers(server))) as response:
            decisions = json.loads(response.read())["decisions"]
        assert decisions[-1]["actor"] == "玛拉"
        assert decisions[-1]["event_type"] == "behavior.completed"
        with urlopen(Request(base + "/api/v1/observer/timeline?limit=20", headers=_observer_headers(server))) as response:
            timeline = json.loads(response.read())["events"]
        activity = [
            event for event in timeline
            if event.get("event_type") == "behavior.completed" and event.get("activity")
        ]
        assert activity[-1]["activity"]["actor"] == "玛拉"
        assert activity[-1]["activity"]["behavior"] == "移动"
    finally:
        server.close()
        thread.join(timeout=3)


def _sse_read_event(fp, timeout_at):
    import time as _time

    event_name, data_lines = None, []
    while _time.monotonic() < timeout_at:
        line = fp.readline().decode("utf-8", "replace")
        if not line:
            break
        line = line.rstrip("\n").rstrip("\r")
        if line == "":
            if event_name:
                return event_name, "\n".join(data_lines)
            event_name, data_lines = None, []
        elif line.startswith("event:"):
            event_name = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data_lines.append(line.split(":", 1)[1].strip())
        # comment/heartbeat lines (": ...") are ignored
    raise AssertionError("timed out waiting for SSE event")


def test_web_sse_pushes_timeline_deltas(tmp_path: Path):
    import http.client
    import time as _time

    config = Path(__file__).parents[1] / "worlds" / "starter_village"
    db_path = create_instance(config, "web-sse", tmp_path / "runtime")
    server = ControlHTTPServer(("127.0.0.1", 0), db_path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    operator = _operator_headers(server)
    conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=12)
    try:
        conn.request("GET", "/api/v1/stream?after=0")
        response = conn.getresponse()
        assert response.status == 200
        assert response.getheader("content-type", "").startswith("text/event-stream")
        name, payload = _sse_read_event(response.fp, _time.monotonic() + 8)
        assert name == "ready", payload
        ready = json.loads(payload)
        assert ready["data"]["after"] == 0
        assert ready["cursor"] >= 0
        injected = _json_request(base + "/api/v1/operator/events", {"event_type": "story.note", "payload": {"text": "sse-ping"}}, headers=operator)
        assert injected["status"] == "accepted"
        deadline = _time.monotonic() + 10
        seen = False
        while _time.monotonic() < deadline and not seen:
            name, payload = _sse_read_event(response.fp, deadline)
            if name == "timeline":
                envelope = json.loads(payload)
                seen = any(item.get("event_id") == injected["event_id"] for item in envelope.get("data", {}).get("events", []))
        assert seen, "SSE did not push the injected event"
    finally:
        conn.close()
        server.close()
        thread.join(timeout=3)


def test_web_idempotency_key_dedupes_retries(tmp_path: Path):
    config = Path(__file__).parents[1] / "worlds" / "starter_village"
    db_path = create_instance(config, "web-idem", tmp_path / "runtime")
    server = ControlHTTPServer(("127.0.0.1", 0), db_path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    operator = _operator_headers(server)
    try:
        before = json.loads(urlopen(Request(base + "/api/v1/observer/timeline?limit=500", headers=operator)).read())
        before_ids = {item["event_id"] for item in before["events"]}
        first = _json_request(base + "/api/v1/operator/events", {"event_type": "story.note", "payload": {"n": 1}, "idempotency_key": "retry-1"}, headers=operator)
        second = _json_request(base + "/api/v1/operator/events", {"event_type": "story.note", "payload": {"n": 2}, "idempotency_key": "retry-1"}, headers=operator)
        assert first["event_id"] == second["event_id"]
        third = _json_request(base + "/api/v1/operator/events", {"event_type": "story.note", "payload": {"n": 3}, "idempotency_key": "retry-2"}, headers=operator)
        assert third["event_id"] != first["event_id"]
        after = json.loads(urlopen(Request(base + "/api/v1/observer/timeline?limit=500", headers=operator)).read())
        new_ids = {item["event_id"] for item in after["events"]} - before_ids
        assert new_ids == {first["event_id"], third["event_id"]}
    finally:
        server.close()
        thread.join(timeout=3)


def test_web_event_related_traces_causal_chain(tmp_path: Path):
    config = Path(__file__).parents[1] / "worlds" / "starter_village"
    db_path = create_instance(config, "web-related", tmp_path / "runtime")
    server = ControlHTTPServer(("127.0.0.1", 0), db_path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    operator = _operator_headers(server)
    try:
        first = _json_request(base + "/api/v1/operator/events", {"event_type": "behavior.started", "payload": {"behavior_id": "travel", "correlation_id": "chain-9"}}, headers=operator)
        second = _json_request(base + "/api/v1/operator/events", {"event_type": "behavior.completed", "payload": {"behavior_id": "travel", "result": "ok", "correlation_id": "chain-9"}}, headers=operator)
        hidden = _json_request(base + "/api/v1/operator/events", {
            "event_type": "behavior.completed",
            "payload": {"visibility": "private", "summary": "hidden receipt", "correlation_id": "chain-9"},
        }, headers=operator)
        observer = _observer_headers(server)
        with urlopen(Request(base + f"/api/v1/events/{second['event_id']}/related", headers=observer)) as response:
            chain = json.loads(response.read())
        assert chain["status"] == "ok"
        assert chain["event"]["event_id"] == second["event_id"]
        assert first["event_id"] in [item["event_id"] for item in chain["related"]]
        assert hidden["event_id"] not in [item["event_id"] for item in chain["related"]]
        for event_id in (hidden["event_id"], 999999999):
            with urlopen(Request(base + f"/api/v1/events/{event_id}/related", headers=observer)) as response:
                assert json.loads(response.read())["status"] == "rejected"
        for path, field in (("summary", "recent_events"), ("timeline", "events"), ("decisions", "decisions")):
            with urlopen(Request(base + f"/api/v1/observer/{path}?limit=1", headers=observer)) as response:
                observed = json.loads(response.read())[field]
            assert observed and all(item["event_id"] != hidden["event_id"] for item in observed)
    finally:
        server.close()
        thread.join(timeout=3)


def test_web_runtime_history_and_snapshot_download(tmp_path: Path):
    world = Path(__file__).parents[1] / "worlds" / "three_lanterns_town"
    runtime_root = tmp_path / "runtime"
    first = create_instance(world, "web-hist", runtime_root)

    def providers(_name):
        return {role: _SlowWaitProvider() for role in ("agent_decision", "agent_reflection", "god", "story")}

    server = ControlHTTPServer(("127.0.0.1", 0), first, runtime_provider_factory=providers)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    operator = _operator_headers(server)
    try:
        started = _json_request(base + "/api/v1/runtime/start", {"max_world_minutes": 50, "max_llm_calls": 1}, headers=operator)
        assert started["status"] == "accepted", started
        _wait_until(lambda: not json.loads(urlopen(base + "/api/v1/runtime").read())["running"])
        stopped = _json_request(base + "/api/v1/runtime/stop", {"reason": "hist-stop"}, headers=operator)
        assert stopped["status"] == "accepted", stopped
        history = json.loads(urlopen(base + "/api/v1/runtime").read()).get("history", [])
        assert history, "runtime history should record finished segments"
        assert history[0]["run_id"] == started["run_id"]
        assert "llm_calls" in history[0] and "prompt_tokens" in history[0]

        created = _json_request(base + "/api/v1/operator/snapshots", {"label": "hist-dl"}, headers=operator)
        assert created["status"] == "ok", created
        download = Request(base + f"/api/v1/operator/snapshots/{created['snapshot_id']}/download", headers=operator)
        with urlopen(download) as response:
            assert response.status == 200
            assert response.headers.get("content-type") == "application/octet-stream"
            assert "attachment" in (response.headers.get("content-disposition") or "")
            assert response.read()[:16] == b"SQLite format 3\x00"
        try:
            urlopen(base + f"/api/v1/operator/snapshots/{created['snapshot_id']}/download")
        except HTTPError as error:
            assert error.code == 403
        else:
            raise AssertionError("snapshot download must require an operator session")
    finally:
        server.close()
        thread.join(timeout=3)


def test_web_full_client_surfaces_new_panels(tmp_path: Path):
    config = Path(__file__).parents[1] / "worlds" / "starter_village"
    db_path = create_instance(config, "web-panels", tmp_path / "runtime")
    server = ControlHTTPServer(("127.0.0.1", 0), db_path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(base + "/") as response:
            html = response.read().decode("utf-8")
        for marker in (
            'class="skip-link"',
            'id="game"',
            'id="action-grid"',
            'id="world-feed"',
            'id="recommended-action"',
            'id="result-beat"',
            'id="goal-summary"',
            'id="chapter-title"',
            'id="chapter-summary"',
            'id="mobile-action-bar"',
            'id="talk-target"',
            'id="trade-send"',
            'id="mini-map"',
            'id="character-drawer"',
            'id="player-drawer"',
            'id="scene-world-cover"',
            'id="world-pulse"',
            'id="editor-overlay"',
            'id="settings-open-editor"',
            'id="settings-refresh"',
            'id="entry-cover"',
            'id="map-canvas"',
            'id="task-panel"',
            'id="settings-drawer"',
            'id="hud-sound"',
            'id="facility-panel"',
            'id="ending-overlay"',
            "下一步",
        ):
            assert marker in html, marker
    finally:
        server.close()
        thread.join(timeout=2)


def test_web_client_keeps_session_header_when_posting_with_idempotency_key():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is required to exercise the shared web transport")
    scripts = Path(__file__).parents[1] / "src" / "sim2" / "web" / "js"
    subprocess.run([node, "--input-type=module", "-", str(scripts / "http.js")], input="""
        import assert from 'node:assert/strict';
        import { readFileSync } from 'node:fs';
        const source = readFileSync(process.argv[2]);
        const { requestJSON, writeJSON } = await import(`data:text/javascript;base64,${source.toString('base64')}`);
        const calls = [];
        globalThis.fetch = async (path, options) => {
          calls.push({ path, ...options });
          if (calls.length === 1) throw new TypeError('network error');
          return new Response(JSON.stringify({ status: 'ok' }), { headers: { 'content-type': 'application/json' } });
        };
        const request = (path, options) => requestJSON(path, options, 'operator-session');
        assert.deepEqual(await writeJSON(request, '/api/v1/runtime/step', { minutes: 1 }, 'retry-key'), { status: 'ok' });
        assert.equal(calls.length, 2);
        assert.deepEqual(calls[0], calls[1]);
        assert.equal(calls[1].headers['x-sim2-session'], 'operator-session');
        assert.equal(calls[1].headers['Idempotency-Key'], 'retry-key');
        assert.equal(JSON.parse(calls[1].body).idempotency_key, 'retry-key');
        const controller = new AbortController();
        let attempts = 0;
        await assert.rejects(writeJSON(async () => {
          attempts++;
          controller.abort();
          throw new TypeError('aborted');
        }, '/api/v1/runtime/step', {}, 'abort-key', { signal: controller.signal }));
        assert.equal(attempts, 1);
        globalThis.fetch = async () => new Response(JSON.stringify({ failed_check: 'operator_required' }), {
          status: 403, headers: { 'content-type': 'application/json' },
        });
        await assert.rejects(request('/api/v1/runtime/step', {}), error =>
          error.status === 403 && error.code === 'operator_required' && error.payload.failed_check === error.code);
    """, text=True, check=True, timeout=10)


def test_operator_session_exchange_and_dialog_wiring(tmp_path: Path):
    config = Path(__file__).parents[1] / "worlds" / "starter_village"
    db_path = create_instance(config, "web-session", tmp_path / "runtime")
    server = ControlHTTPServer(("127.0.0.1", 0), db_path, operator_token="fixed-test-token")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        ok = _json_request(base + "/api/v1/session", {"role": "operator", "operator_token": "fixed-test-token"})
        assert ok["status"] == "ok" and ok["role"] == "operator" and ok["session_token"]
        try:
            _json_request(base + "/api/v1/session", {"role": "operator", "operator_token": "wrong-token"})
        except HTTPError as error:
            assert error.code == 403
        else:
            raise AssertionError("wrong operator token must be rejected")
        with urlopen(base + "/admin.html") as response:
            html = response.read().decode("utf-8")
        # The unlock form must route through submit (covers Enter/autofill),
        # and cancel must not submit the dialog form.
        assert 'id="operator-cancel" class="button ghost" type="button"' in html
        assert 'id="operator-submit" class="button primary" type="submit"' in html
        with urlopen(base + "/") as response:
            game_html = response.read().decode("utf-8")
        assert 'id="operator-token"' in game_html
        assert 'id="operator-unlock"' in game_html
    finally:
        server.close()
        thread.join(timeout=3)


def test_http_request_log_names_session_state_without_tokens(tmp_path: Path):
    config = Path(__file__).parents[1] / "worlds" / "starter_village"
    db_path = create_instance(config, "web-logging", tmp_path / "runtime")
    server = ControlHTTPServer(("127.0.0.1", 0), db_path, operator_token="log-test-token")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    messages: Queue[str] = Queue()

    class _Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            message = record.getMessage()
            if "POST /api/v1/runtime/start" in message:
                messages.put(message)

    handler = _Capture()
    logger = logging.getLogger("sim2.http")
    logger.addHandler(handler)
    old_level = logger.level
    logger.setLevel(logging.INFO)
    try:
        for headers, expected in ((None, "session=none"), ({"x-sim2-session": "stale-token"}, "session=invalid")):
            try:
                _json_request(base + "/api/v1/runtime/start", {"max_world_minutes": 1}, headers=headers)
            except HTTPError as error:
                assert error.code == 403
            else:
                raise AssertionError("runtime start without an operator session must be rejected")
            rejected = messages.get(timeout=3)
            assert "-> 403" in rejected
            assert expected in rejected
            assert "error=" in rejected
            assert "log-test-token" not in rejected
            assert "stale-token" not in rejected
    finally:
        logger.removeHandler(handler)
        logger.setLevel(old_level)
        server.close()
        thread.join(timeout=3)



def test_web_can_resume_an_existing_player(tmp_path: Path):
    config = Path(__file__).parents[1] / "worlds" / "tidebound_commons"
    db_path = create_instance(config, "web-player-resume", tmp_path / "runtime")
    server = ControlHTTPServer(("127.0.0.1", 0), db_path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        created = _json_request(base + "/api/v1/player/enter", {"player_id": "web_player", "origin_id": "forager", "name": "Ari"})
        assert created["status"] == "accepted"
        assert created["resumed"] is False
        assert created["session_token"]

        with pytest.raises(HTTPError) as denied:
            _json_request(base + "/api/v1/player/enter", {"player_id": "web_player"})
        assert denied.value.code == 403
        recovery = {"player_id": "web_player", "resume_token": created["resume_token"]}
        with pytest.raises(HTTPError) as foreign_origin:
            _json_request(base + "/api/v1/player/enter", recovery, headers={"Origin": "https://other.invalid"})
        assert foreign_origin.value.code == 403
        resumed = _json_request(base + "/api/v1/player/enter", recovery, headers={"Origin": base})
        assert resumed["status"] == "accepted"
        assert resumed["resumed"] is True
        assert resumed["session_token"]

        request = Request(
            base + "/api/v1/player/web_player/view",
            headers={"x-sim2-session": resumed["session_token"]},
        )
        with urlopen(base + "/api/v1/world") as response:
            world = json.loads(response.read())
        assert world["title"] == "潮汐公社"
        assert world["locale"] == "zh-CN"
        assert world["world_clock"]["start_minute"] == 420

        with urlopen(request) as response:
            view = json.loads(response.read())
        assert view["status"] == "ok"
        assert view["player"]["id"] == "web_player"
        assert view["location"]["name"] == "公共码头"
        assert any(item.get("kind") == "travel" for item in view["actions"])
        assert view["inventory"]["food_ration"] == 3
        assert view["item_labels"]["food_ration"] == "海藻口粮"
        assert view["alert_thresholds"]["satiety_alert_threshold"] == 45
        assert any(goal["id"] == "inspect_tide_gate" for goal in view["goals"])
    finally:
        server.close()
        thread.join(timeout=3)


def test_web_manual_wait_runs_the_same_npc_ticks(tmp_path: Path):
    config = Path(__file__).parents[1] / "worlds" / "tidebound_commons"
    db_path = create_instance(config, "web-player-sync", tmp_path / "runtime")

    class WaitProvider:
        def __init__(self):
            self.contexts: list[str] = []

        def complete_json(self, *, system, context, tools=None, messages=None):
            self.contexts.append(str(context))
            return {"intent_type": "wait", "reason": "Test provider keeps NPCs idle."}

    provider = WaitProvider()
    provider_names: list[str | None] = []

    def provider_factory(name):
        provider_names.append(name)
        return {
            "agent_decision": provider,
            "agent_reflection": provider,
            "story": provider,
            "god": provider,
        }

    server = ControlHTTPServer(
        ("127.0.0.1", 0),
        db_path,
        runtime_provider_factory=provider_factory,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        created = _json_request(base + "/api/v1/player/enter", {"player_id": "web_player", "origin_id": "forager"})
        token = created["session_token"]
        accepted = _json_request(
            base + "/api/v1/player/web_player/wait",
            {"minutes": 2, "provider": "remote"},
            headers={"x-sim2-session": token},
        )
        assert accepted["status"] == "accepted"
        task_id = accepted["task"]["task_id"]
        deadline = time.monotonic() + 10
        task = accepted["task"]
        while time.monotonic() < deadline and task["state"] not in {"completed", "failed", "cancelled"}:
            time.sleep(0.05)
            task = json.loads(urlopen(Request(
                base + f"/api/v1/player/web_player/tasks/{task_id}",
                headers={"x-sim2-session": token},
            )).read())["task"]
        assert task["state"] == "completed", task
        assert task["result"]["report"]["end_minute"] - task["result"]["report"]["start_minute"] == 2
        assert provider_names[-1] == "remote"
        assert provider.contexts
        assert all('"web_player"' not in context for context in provider.contexts)
        assert any(name in context for context in provider.contexts for name in ("玛拉", "伊沃", "塞琳", "塔罗", "妮娅", "伦"))
    finally:
        server.close()
        thread.join(timeout=3)


def test_wait_task_returns_fast_and_keeps_concurrent_reads_responsive(tmp_path: Path):
    """A manual wait must not serialize the HTTP server behind one long request."""

    config = Path(__file__).parents[1] / "worlds" / "tidebound_commons"
    db_path = create_instance(config, "web-task-latency", tmp_path / "runtime")

    class SlowProvider:
        cooldown_remaining = 0.0

        def complete_json(self, *, system, context, tools=None, messages=None):
            time.sleep(0.05)
            return {"intent_type": "wait", "reason": "Keep NPC decisions short but non-zero."}

    def providers(_name):
        provider = SlowProvider()
        return {role: provider for role in ("agent_decision", "agent_reflection", "god", "story")}

    server = ControlHTTPServer(
        ("127.0.0.1", 0),
        db_path,
        runtime_provider_factory=providers,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        entered = _json_request(base + "/api/v1/player/enter", {"player_id": "hero", "origin_id": "steward"})
        token = entered["session_token"]
        headers = {"x-sim2-session": token}
        view = json.loads(urlopen(Request(base + "/api/v1/player/hero/view", headers=headers)).read())
        travel = next(item for item in view["actions"] if item.get("kind") == "travel")
        _json_request(
            base + "/api/v1/player/hero/actions",
            {"behavior_ref": travel["ref"], "parameters": travel["parameters"], "confidence": 1},
            headers=headers,
        )

        started = time.monotonic()
        accepted = _json_request(
            base + "/api/v1/player/hero/wait",
            {"minutes": 60, "provider": "remote"},
            headers=headers,
        )
        elapsed = time.monotonic() - started
        assert elapsed < 2.0, elapsed
        assert accepted["status"] == "accepted"
        task_id = accepted["task"]["task_id"]

        for _ in range(3):
            urlopen(Request(base + "/api/v1/player/hero/view", headers=headers)).read()
        samples: list[float] = []
        runtime_samples: list[float] = []
        task = accepted["task"]
        deadline = time.monotonic() + 30
        index = 0
        while time.monotonic() < deadline and task["state"] not in {"completed", "failed", "cancelled"}:
            begin = time.monotonic()
            with urlopen(Request(base + "/api/v1/player/hero/view", headers=headers)) as response:
                assert json.loads(response.read())["status"] == "ok"
            samples.append((time.monotonic() - begin) * 1000)
            begin = time.monotonic()
            with urlopen(base + "/api/v1/runtime") as response:
                assert json.loads(response.read())["state"]
            runtime_samples.append((time.monotonic() - begin) * 1000)
            index += 1
            time.sleep(0.02)
            if index % 10 == 0:
                task = json.loads(urlopen(Request(
                    base + f"/api/v1/player/hero/tasks/{task_id}",
                    headers=headers,
                )).read())["task"]
        if task["state"] not in {"completed", "failed", "cancelled"}:
            task = json.loads(urlopen(Request(
                base + f"/api/v1/player/hero/tasks/{task_id}",
                headers=headers,
            )).read())["task"]
        assert task["state"] == "completed", task
        assert samples and runtime_samples
        # The wait task must not serialize cheap reads behind the full player
        # projection.  The projection itself is CPU-bound (~100 ms median), so
        # its gate is the median; the runtime read is the lock-contention gate.
        ordered = sorted(samples)
        view_median = ordered[len(ordered) // 2]
        assert view_median < 200.0, (view_median, ordered[-1], len(samples))
        runtime_p95 = sorted(runtime_samples)[min(len(runtime_samples) - 1, int(len(runtime_samples) * 0.95))]
        assert runtime_p95 < 200.0, (runtime_p95, len(runtime_samples))
    finally:
        server.close()
        thread.join(timeout=3)


def test_player_stream_accepts_dialogue_events():
    from sim2.api.v1.stream import Subscription

    sub = Subscription("player", "player_one", False)
    assert sub.accepts({"type": "dialogue", "data": {}})
    assert sub.accepts({"type": "dialogue.append", "data": {"player_id": "player_one"}})
    assert not sub.accepts({"type": "dialogue.append", "data": {"player_id": "other_player"}})


def test_gate_chronicle_filters_a_routine_burst_before_projection(tmp_path: Path, monkeypatch):
    from sim2.api.v1.stream import StreamHub

    monkeypatch.setattr(StreamHub, "POLL_SECONDS", 3600)
    config = Path(__file__).parents[1] / "worlds" / "gate_cities_sandbox"
    db = create_instance(config, "chronicle-burst", tmp_path)
    with ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path) as server:
        hub = server.stream
        compact = hub.subscribe("player", "hero", 0, compact=True)
        assert compact.queue.get_nowait()["type"] == "ready"
        store = server.control.platform.store
        with store.transaction():
            for index in range(240):
                store.repositories.events.append_event("behavior.completed", "porter_bai", 0, {
                    "behavior_id": "routine_resident", "correlation_id": f"bt:porter_bai:{index}",
                })
        hub._poll_once()
        assert [item["type"] for item in list(compact.queue.queue)] == ["runtime"]
        assert compact.queue.get_nowait()["type"] == "runtime"
        assert hub._after_chronicle == store.repositories.events.latest_event_id()

        observer = hub.subscribe("observer", "", 0)
        assert observer.queue.get_nowait()["type"] == "ready"
        with store.transaction():
            routine = store.repositories.events.append_event("behavior.completed", "porter_bai", 0, {"behavior_id": "routine_resident"})
            public = store.repositories.events.append_event("gatebuild.opened", "hero", 0, {"summary": "坊市门线开通"})
        hub._poll_once()
        observer_event = next(item for item in list(observer.queue.queue) if item["type"] == "timeline")
        assert [item["event_id"] for item in observer_event["data"]["events"]] == [routine, public]
        assert compact.queue.get_nowait()["data"]["events"][0]["event_id"] == public
        assert compact.queue.get_nowait()["type"] == "player.view.changed"
        assert compact.queue.empty()
        assert public in [item["event_id"] for item in server.control.player_chronicle(10, 0, True)["events"]]

        with store.transaction():
            store.repositories.events.append_event("behavior.completed", "hero", 0, {"behavior_id": "survey_bridge"})
        hub._poll_once()
        actor_update = compact.queue.get_nowait()
        assert actor_update["type"] == "player.view.changed" and actor_update["data"]["player_id"] == "hero"
        assert compact.queue.empty()


def test_player_entry_generates_an_id_when_only_a_character_name_is_supplied(tmp_path: Path):
    config = Path(__file__).parents[1] / "worlds" / "starter_village"
    db_path = create_instance(config, "auto-player-id", tmp_path / "runtime")
    server = ControlHTTPServer(("127.0.0.1", 0), db_path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(base + "/api/v1/player/entry") as response:
            entry = json.loads(response.read())
        origin = entry["origins"][0]["id"]

        missing_name = _json_request(base + "/api/v1/player/enter", {"origin_id": origin})
        assert missing_name["status"] == "rejected"
        assert missing_name["failed_check"] == "name"

        created = _json_request(base + "/api/v1/player/enter", {"origin_id": origin, "name": "无名旅人"})
        assert created["status"] == "accepted", created
        player_id = created["player_id"]
        assert player_id.startswith("player_")
        assert created["name"] == "无名旅人"
        assert created["session_token"]

        with urlopen(Request(
            base + f"/api/v1/player/{player_id}/view",
            headers={"x-sim2-session": created["session_token"]},
        )) as response:
            view = json.loads(response.read())
        assert view["status"] == "ok"
        assert view["player"]["id"] == player_id
        assert view["player"]["name"] == "无名旅人"
    finally:
        server.close()
        thread.join(timeout=2)


def test_web_can_delete_an_inactive_instance_but_not_the_active_one(tmp_path: Path):
    world = Path(__file__).parents[1] / "worlds" / "three_lanterns_town"
    runtime_root = tmp_path / "runtime"
    first = create_instance(world, "delete-active", runtime_root)
    second = create_instance(world, "delete-old", runtime_root)
    server = ControlHTTPServer(("127.0.0.1", 0), first)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    operator = _operator_headers(server)
    try:
        with pytest.raises(HTTPError) as anonymous:
            _json_request(base + "/api/v1/instances/delete", {"instance_id": "delete-old"})
        assert anonymous.value.code == 403

        active = _json_request(
            base + "/api/v1/instances/delete",
            {"instance_id": "delete-active"},
            headers=operator,
        )
        assert active["status"] == "rejected"
        assert active["failed_check"] == "active_instance"
        assert first.is_file()

        deleted = _json_request(
            base + "/api/v1/instances/delete",
            {"instance_id": "delete-old"},
            headers=operator,
        )
        assert deleted["status"] == "accepted", deleted
        assert not second.parent.exists()
        assert first.is_file()
        assert {item["instance_id"] for item in deleted["instances"]} == {"delete-active"}
    finally:
        server.close()
        thread.join(timeout=2)


def test_task_polling_stops_on_expired_player_session_and_recovers():
    """A restarted server drops sessions; task polling must not loop on 403."""

    web = Path(__file__).parents[1] / "src" / "sim2" / "web"
    source = (web / "js" / "actions.js").read_text(encoding="utf-8")
    poll = source.split("export async function awaitWaitTask(", 1)[1].split(
        "export async function advanceTask(", 1
    )[0]
    assert "status >= 400 && status < 500" in poll
    assert "recoverPlayerSession" in source
    assert 'resume_token: storageGet(ownerKey(instanceId, saved.id)' in source
    assert "handleWaitFailure" in source


def test_evolution_retry_is_explained_in_the_timeline_not_leaked_as_raw_bookkeeping(tmp_path: Path):
    from sim2.platform.timeline import build_timeline
    from sim2.platform.runtime import Platform

    config = Path(__file__).parents[1] / "worlds" / "starter_village"
    db_path = create_instance(config, "timeline-evolution-retry", tmp_path / "runtime")
    platform = Platform(db_path)
    try:
        with platform.store.transaction():
            platform.store.repositories.events.append_event(
                "evolution.task_retry", "lin_bo", 782,
                {
                    "role": "agent_decision",
                    "actor_id": "lin_bo",
                    "task_type": "behavior_assigned:definition_123",
                    "retry_minute": 902,
                    "reason": "Platform is already executing a behavior; wait for completion or an interrupt.",
                    "retry_count": 2,
                },
            )
        timeline = build_timeline(platform.store, limit=10, latest=True)
        event = next(item for item in timeline["events"] if item["event_type"] == "evolution.task_retry")
        assert "林泊 deferred an assigned behavior review" in event["narrative"]
        assert "next attempt at world minute 902" in event["narrative"]
        assert "evolution task retry" not in event["narrative"]
    finally:
        platform.close()

    source = (Path(__file__).parents[1] / "src" / "sim2" / "web" / "js" / "actions.js").read_text(encoding="utf-8")
    assert 'type.startsWith("evolution.")' in source


def test_browser_view_omits_cached_config_and_defers_handbook_without_mutating_full_view(tmp_path):
    config = Path(__file__).parents[1] / "worlds" / "gate_town"
    db = create_instance(config, "browser-view-slices", tmp_path)
    with ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_port}"
            player = _json_request(base + "/api/v1/player/enter", {"name": "旅人", "origin_id": "entrepreneur"})
            path = base + f"/api/v1/player/{player['player_id']}/view"
            headers = {"x-sim2-session": player["session_token"]}

            def read(query=""):
                with urlopen(Request(path + query, headers=headers)) as response:
                    body = response.read()
                    return json.loads(body), len(body)

            scene, _ = read("?browser=1&screen=scene")
            compact, small = read("?browser=1&screen=scene&ui_key=" + scene["ui_key"])
            full, size = read()
            handbook, _ = read("?browser=1&screen=handbook&ledger=1")
            assert "ui" not in compact and "recipes" not in scene
            assert full["ui"] == scene["ui"] == handbook["ui"]
            assert full["action_guide"] == handbook["action_guide"]
            assert handbook["recipes"] == full["recipes"]
            assert small < size * 0.75
            assert [item["label"] for item in scene["scene_opportunities"]["opening"]][:2] == [
                "替荀莲做首班饭", "试摆自己的柜台",
            ]
        finally:
            server.shutdown()
            thread.join()


def test_world_selection_requires_initialized_identity_and_clock(tmp_path: Path):
    from contextlib import closing
    from sim2.infra.storage.store import WorldStore
    from sim2.platform.instances.registry import InstanceRegistry
    from sim2.platform.runtime import Platform
    from worlds import world_path

    registry = InstanceRegistry(tmp_path)
    missing = registry.db_path("typo")
    with pytest.raises(FileNotFoundError):
        Platform(missing)
    assert not missing.parent.exists()
    valid = create_instance(world_path("starter_village"), "village", tmp_path)
    partial = registry.db_path("partial")
    with closing(WorldStore(partial)) as store, store.transaction():
        store.repositories.metadata.set("instance_id", "partial")
    with pytest.raises(ValueError, match="identity"):
        Platform(partial)
    with pytest.raises(ValueError, match="identity"):
        registry.mark_active(partial)
    (tmp_path / "current_instance.json").write_text(json.dumps({"db_path": str(partial)}))
    assert registry.latest() == valid
    assert next(row for row in registry.list() if row["instance_id"] == "partial")["runtime_status"] == "error"
    server = ControlHTTPServer(("127.0.0.1", 0), valid, runtime_root=tmp_path)
    try:
        rejected = server.activate_instance({"instance_id": "partial"})
        assert rejected["failed_check"] == "instance" and server.instance_id == "village"
        assert server.status_payload()["instance"]["world_id"] == "starter_village"
        assert server.activate_instance({"instance_id": "typo"})["failed_check"] == "instance"
        assert not missing.parent.exists()
        valid.rename(tmp_path / "removed.sqlite3")
        assert server.status_payload()["status"] == "unavailable"
        assert server.control.health()["status"] == "degraded"
        assert server.runtime_status()["state"] == "unavailable"
        assert server.runtime.start()["failed_check"] == "instance"
        assert server.runtime.resume()["failed_check"] == "instance"
        with pytest.raises(FileNotFoundError):
            server.control.step()
        assert not valid.exists()
    finally:
        server.close_after_serve_forever()

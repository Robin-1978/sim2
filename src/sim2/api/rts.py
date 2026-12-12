"""Loopback desktop API and headless runner for a strategy-world save."""

from __future__ import annotations

import argparse
import json
import logging
import os
import secrets
import threading
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import monotonic
from urllib.parse import parse_qs, urlparse

from pydantic import ValidationError
from worlds import world_path

from ..bridge.rts.competition import Competition
from ..bridge.rts.openings import create_opening
from ..platform.rts.engine import ControllerKind
from ..platform.rts.persistence import Replay, snapshot_head
from ..platform.rts.service import Session
from ..platform.rts.state import Command, RuleError, require
from ..world.rts.scenario import Scenario
from .play_session import rts_save_slot


LOG = logging.getLogger(__name__)
PREFIX = "/api/v1/rts"


class DesktopServer(ThreadingHTTPServer):
    daemon_threads = True
    # A desktop normally polls every 250 ms. Allow full scene imports and
    # transient outages before parking an abandoned controller.
    lease_seconds = 30

    def __init__(self, port: int, session: Session, *, opponent: ControllerKind = "rules", managed: bool = False):
        self.session = session
        self.opponent = opponent
        self.managed = managed
        self.tokens: dict[str, str] = {}
        self.last_seen: dict[str, float] = {}
        self.operator = ""
        self.auth_lock = threading.RLock()
        super().__init__(("127.0.0.1", port), DesktopRequest)

    def connect(self) -> dict:
        with self.auth_lock:
            self.expire_sessions()
            key = secrets.token_urlsafe(32)
            self.tokens[key] = ""
            self.last_seen[key] = monotonic()
            data = {"token": key, "factions": list(self.session.scenario.factions), "title": self.session.scenario.title}
            if self.managed and not self.operator:
                data["resume_faction"] = self.session.player_faction()
            return data

    def switch(self, key: str, faction: str) -> dict:
        with self.auth_lock:
            require(key in self.tokens, "session_required")
            require(not faction or not self.operator or self.operator == key, "another_commander_connected")
            if faction or self.operator == key:
                self.session.take_control(faction, self.opponent)
                self.operator = key if faction else ""
            self.tokens[key] = faction
            return {"faction": faction, "controller": self.session.view(faction, observer=not faction)["control"]}

    def disconnect(self, key: str) -> None:
        with self.auth_lock:
            if key == self.operator:
                if self.managed:
                    self.session.set_clock(True)
                else:
                    self.session.take_control("", self.opponent)
                self.operator = ""
            self.tokens.pop(key, None)
            self.last_seen.pop(key, None)

    def expire_sessions(self) -> None:
        with self.auth_lock:
            cutoff = monotonic() - self.lease_seconds
            for key in [key for key, seen in self.last_seen.items() if seen <= cutoff]:
                self.disconnect(key)

    def service_actions(self) -> None:
        self.expire_sessions()

    def authenticate(self, key: str) -> str | None:
        with self.auth_lock:
            self.expire_sessions()
            if key in self.tokens:
                self.last_seen[key] = monotonic()
            return self.tokens.get(key)


class DesktopRequest(BaseHTTPRequestHandler):
    server: DesktopServer

    def log_message(self, format: str, *args: object) -> None:
        LOG.debug(format, *args)

    def send_data(self, status: int, payload: object) -> None:
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def request_data(self) -> dict:
        require(self.headers.get_content_type() == "application/json", "expected_application_json")
        count = int(self.headers.get("Content-Length", "0"))
        require(0 < count <= 65536, "invalid_body_size")
        body = json.loads(self.rfile.read(count))
        require(isinstance(body, dict), "expected_json_object")
        return body

    def _loopback(self) -> bool:
        port = self.server.server_port
        hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
        origin = self.headers.get("Origin", "")
        return self.headers.get("Host") in hosts and (
            not origin or origin.startswith("http://") and origin[len("http://"):] in hosts
        )

    def do_GET(self) -> None:
        self._serve_request()

    def do_POST(self) -> None:
        self._serve_request()

    def _serve_request(self) -> None:
        if not self._loopback():
            self.send_data(403, {"error": "local_origin_required"})
            return
        parsed = urlparse(self.path)
        if self.command == "POST" and parsed.path == PREFIX + "/session":
            try:
                self.request_data()
                self.send_data(201, self.server.connect())
            except (ValueError, TypeError) as error:
                self.send_data(400, {"error": str(error)})
            return
        key = self.headers.get("Authorization", "").removeprefix("Bearer ")
        faction = self.server.authenticate(key)
        if faction is None:
            self.send_data(401, {"error": "session_required"})
            return
        try:
            result = self.dispatch(key, faction, parsed.path, parse_qs(parsed.query, keep_blank_values=True))
        except ValidationError as error:
            self.send_data(400, {"error": "invalid_command", "fields": [str(item["loc"]) for item in error.errors()]})
        except RuleError as error:
            self.send_data(409, {"error": str(error)})
        except (ValueError, TypeError, KeyError) as error:
            self.send_data(400, {"error": str(error)})
        else:
            self.send_data(*result)

    def dispatch(self, key: str, faction: str, path: str, query: dict[str, list[str]]) -> tuple[int, object]:
        session = self.server.session
        if self.command == "GET":
            if path == PREFIX + "/view":
                return 200, session.view(faction, observer=not faction, timing=True)
            if path == PREFIX + "/preview":
                require(bool(faction), "requires_faction_control")
                unit = query.get("unit", [""])[0]
                target = query.get("target", [""])[0]
                route = query.get("edge")
                return 200, session.forecast(faction, unit, target, route=route,
                                             delivery=query.get("delivery") == ["1"],
                                             entrance=query.get("entrance", [""])[0],
                                             return_node=query.get("return_node", [None])[0],
                                             return_exit=query.get("return_exit", [""])[0],
                                             dispatch=query.get("dispatch") == ["1"],
                                             min_grain=int(query.get("min_grain", ["2"])[0]),
                                             max_fee=int(query.get("max_fee", ["1"])[0]),
                                             order_id=query.get("order", [""])[0],
                                             after_repair=query.get("after_repair", [""])[0])
            if path == PREFIX + "/evidence":
                receipt = int(query.get("id", ["0"])[0])
                return 200, session.evidence(faction, receipt, observer=not faction)
            if path == PREFIX + "/road-right":
                return 200, session.road_right(
                    faction, query.get("id", [""])[0], query.get("unit", [""])[0], observer=not faction,
                )
            if path == PREFIX + "/history":
                return 200, session.history(
                    faction, observer=not faction, season=int(query.get("season", ["0"])[0]),
                    node=query.get("node", [""])[0], object_id=query.get("object", [""])[0],
                    before=int(query.get("before", ["0"])[0]),
                )
            return 404, {"error": "unknown_route"}
        body = self.request_data()
        if path == PREFIX + "/control":
            require(type(body.get("faction")) is str, "invalid_faction")
            return 200, self.server.switch(key, body["faction"])
        if path == PREFIX + "/disconnect":
            self.server.disconnect(key)
            return 200, {"disconnected": True}
        if path == PREFIX + "/commands":
            with self.server.auth_lock:
                require(bool(faction) and self.server.operator == key and self.server.tokens.get(key) == faction,
                        "requires_faction_control")
                return 202, session.submit(faction, "player", Command.model_validate(body)).model_dump()
        if path == PREFIX + "/clock" or path == PREFIX + "/next-season":
            with self.server.auth_lock:
                require(key in self.server.tokens, "session_required")
                require(not self.server.operator or self.server.operator == key, "requires_local_operator")
                if path.endswith("/clock"):
                    require(type(body.get("paused")) is bool, "invalid_clock_state")
                    session.set_clock(body["paused"])
                else:
                    session.next_season()
                return 200, session.clock()
        return 404, {"error": "unknown_route"}


def add_rts_command(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("rts", help="run a persistent strategy world for the Godot desktop client")
    parser.add_argument("--world", help="bundled strategy scenario (default for new saves: three_banners)")
    parser.add_argument("--opening", help="start a new save at an authored playable checkpoint")
    parser.add_argument("--scoring", choices=("freight", "assurance", "valley"), help="season scoring for this scenario")
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8788)
    parser.add_argument("--provider", default="rules", help="rules or the name of a configured LLM provider")
    parser.add_argument("--seasons", type=int, default=0, help="run N rule-controlled seasons without waiting for wall time")
    parser.add_argument("--no-opponents", action="store_true", help="leave all orders to the local commander or test client")
    parser.add_argument("--snapshot", type=Path, help="write a new SQLite snapshot, from the head or a replayed second")
    replay = parser.add_mutually_exclusive_group()
    replay.add_argument("--verify-replay", action="store_true", help="replay the save inputs and verify all receipts")
    replay.add_argument("--fork-at", type=int, metavar="SECOND", help="replay to a second and write to --snapshot")
    parser.add_argument("--fork-after-input", type=int, metavar="CURSOR", help="cut inputs within the fork second")
    parser.add_argument("--parent-process", type=int, help=argparse.SUPPRESS)


def run_rts(args: argparse.Namespace) -> None:
    if getattr(args, "opening", None) and (args.snapshot or args.verify_replay or args.fork_at is not None):
        raise SystemExit("Choose an opening for a new live game or inspect an existing replay")
    if args.fork_after_input is not None and args.fork_at is None:
        raise SystemExit("--fork-after-input requires --fork-at")
    if args.verify_replay or args.fork_at is not None:
        if not args.db.is_file():
            raise SystemExit("Replay requires an existing strategy save")
        if args.fork_at is not None and args.snapshot is None:
            raise SystemExit("--fork-at requires --snapshot")
        if args.verify_replay and args.snapshot is not None:
            raise SystemExit("--verify-replay does not write a snapshot")
        replay = Replay.read(args.db)
        if args.verify_replay:
            report = replay.verify()
        else:
            report = replay.fork(args.fork_at, args.snapshot, after_input=args.fork_after_input)
        print(json.dumps(report, ensure_ascii=False))
        return
    if args.snapshot:
        if not args.db.is_file():
            raise SystemExit("--snapshot requires an existing strategy save")
        expected = (Scenario.from_package(world_path(args.world or "three_banners"), scoring=args.scoring)
                    if args.world or args.scoring else None)
        try:
            path = snapshot_head(args.db, args.snapshot, expected)
        except (OSError, ValueError) as exc:
            raise SystemExit(str(exc)) from exc
        print(json.dumps({"snapshot": str(path)}, ensure_ascii=False))
        return
    with rts_save_slot(args.db):
        if getattr(args, "opening", None):
            try:
                create_opening(world_path(args.world or "three_banners"), args.opening, args.db, scoring=args.scoring)
            except (OSError, ValueError) as exc:
                raise SystemExit(str(exc)) from exc
        _run_live_rts(args)


def _run_live_rts(args: argparse.Namespace) -> None:
    scenario = Scenario.from_package(world_path(args.world or "three_banners"), scoring=args.scoring)
    session = Session(scenario, args.db, use_saved_scenario=args.world is None and args.scoring is None)
    runner = Competition(session, rules_enabled=not args.no_opponents, local_innovation=args.provider == "rules")
    try:
        if args.seasons:
            if args.seasons < 1 or args.provider != "rules":
                raise SystemExit("--seasons requires a positive count and the rules provider")
            session.configure_opponents("rules")
            print(json.dumps([runner.complete_season() for _ in range(args.seasons)], ensure_ascii=False))
            return
        opponent: ControllerKind = "rules"
        if args.provider != "rules":
            from ..bridge.rts.models import ModelCommanders
            runner.models = ModelCommanders(session, partial(runner.use_rules, idle_only=True), args.provider)
            opponent = "agent"
        managed = bool(args.parent_process and args.parent_process > 1)
        session.configure_opponents(opponent, preserve_player=managed)
        session.set_clock(True)
        with DesktopServer(args.port, session, opponent=opponent, managed=managed) as server:
            stop = threading.Event()
            loop = threading.Thread(target=runner.realtime, args=(stop,), name="rts-world-clock", daemon=True)
            loop.start()
            if managed:
                threading.Thread(target=watch_desktop, args=(server, stop, args.parent_process),
                                 name="rts-desktop-lifetime", daemon=True).start()
            print(json.dumps({"title": session.scenario.title, "url": f"http://127.0.0.1:{server.server_port}{PREFIX}",
                              "db": str(args.db)}, ensure_ascii=False), flush=True)
            try:
                server.serve_forever(poll_interval=0.1)
            except KeyboardInterrupt:
                pass
            finally:
                stop.set()
                loop.join()
                if runner.models is not None:
                    runner.models.close()
    finally:
        session.close()


def watch_desktop(server: DesktopServer, stop: threading.Event, parent: int) -> None:
    while not stop.wait(0.5):
        try:
            os.kill(parent, 0)
        except ProcessLookupError:
            server.shutdown()
            return
        except PermissionError:
            return

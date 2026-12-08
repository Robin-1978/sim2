from __future__ import annotations

import argparse
import json
import logging
import signal
import socket
import sqlite3
import threading
from contextlib import ExitStack
from pathlib import Path
from typing import Any, Callable

import yaml

from ..bridge.agent import AgentBridge
from ..platform.instances.package import compile_plan
from ..platform.instances.service import create_instance, describe_config, validate_config, world_template_schema, write_world_package_from_template
from ..world.evolution.agent_roles import workflow_profile, workflow_role
from ..infra.models.gateway import LLMRouter
from ..infra.storage.compaction import compact_save
from ..platform.runtime import Platform
from ..bridge.simulation.runner import SimulationRunner, run_simulation
from worlds import world_path
from .text import TextWorldSession
from .http import ControlHTTPServer
from .instances import InstanceRegistry
from .map_view import render_topology_map
from .play_session import play_launch_slot, play_listener, play_slot, serve_until_replaced, stop_other_play_servers


def _ensure_player(platform: Platform, player_id: str, origin: str | None, name: str | None) -> None:
    try:
        platform.store.repositories.entities.get_agent(player_id)
        return
    except KeyError:
        pass
    if not origin:
        raise SystemExit("--origin is required when creating a new player")
    entered = platform.enter_player(player_id, origin, name=name)
    if entered.get("status") == "accepted":
        return
    message = str(entered.get("message") or entered).rstrip(".")
    allowed = [str(item) for item in entered.get("allowed_values") or []]
    hint = f" Available origins: {', '.join(allowed)}." if allowed else ""
    raise SystemExit(f"Cannot enter player: {message}.{hint}")


def _dialogue_reply_handler(platform: Platform, player_id: str, provider_name: str | None = None):
    def reply() -> str:
        social = platform.store.repositories.social
        before = max(
            (int(item["dialogue_id"]) for item in social.list_dialogue_exchanges(player_id, limit=1)),
            default=0,
        )
        try:
            router = LLMRouter.from_default_config()
            name, _ = workflow_profile(platform.store.repositories.metadata.get("evolution", {}) or {}, "agent_decision")
            provider = (
                router.new_provider_for_name(provider_name, role=name)
                if provider_name
                else router.provider_for_role(name)
            )
            report = SimulationRunner(platform, {name: provider}).resolve_pending_interactions()
        except Exception as exc:
            return f"Reply unavailable: {exc}"
        replies = [
            item
            for item in social.list_dialogue_exchanges(player_id, after_id=before, limit=30)
            if str(item.get("speaker_id")) != player_id
        ]
        if not replies:
            if report.stop_reason:
                return f"No reply was produced ({report.stop_reason})."
            if report.decisions == 0:
                if report.interaction_replies_suppressed:
                    return "No reply was run automatically: the repeated message was suppressed. Send a different message."
                return "No new dialogue is pending. Use say <recipient> <message> before reply."
            if report.interaction_threads_closed and not report.waits:
                return "No reply was produced automatically: this dialogue reached its configured reply limit. Send a new message later."
            return "No reply was produced. The recipient chose not to answer."
        lines = ["Reply:"]
        for item in replies:
            speaker_id = str(item.get("speaker_id") or "?")
            try:
                speaker = str(platform.store.repositories.entities.get_agent(speaker_id).get("name") or speaker_id)
            except KeyError:
                speaker = speaker_id
            lines.append(
                f"[{item.get('world_minute')}] {speaker} · {item.get('topic') or 'general'}: {item.get('message') or ''}"
            )
        return "\n".join(lines)

    return reply


def _add_world_package_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    init = sub.add_parser("init", help="create a new SQLite world instance")
    init_source = init.add_mutually_exclusive_group(required=True)
    init_source.add_argument("--config", type=Path, help="world package directory")
    init_source.add_argument("--world", help="bundled world id")
    init.add_argument("--instance-id", required=True)
    init.add_argument("--runtime-root", type=Path, default=Path.home() / ".sim2")

    validate_world = sub.add_parser("validate-world", help="validate a YAML world package and all cross references")
    validate_world.add_argument("--config", type=Path, required=True)

    describe_world = sub.add_parser("describe-world", help="show a world package inventory and validation result")
    describe_world.add_argument("--config", type=Path, required=True)

    world = sub.add_parser("world", help="inspect and convert world packages")
    commands = world.add_subparsers(dest="world_command", required=True)
    plan = commands.add_parser("plan", help="compare two world packages")
    plan.add_argument("before", type=Path)
    plan.add_argument("after", type=Path)
    convert = commands.add_parser("convert", help="convert a format 1 source package into format 2")
    convert.add_argument("source", type=Path)
    convert.add_argument("destination", type=Path)

    sub.add_parser("world-schema", help="print the machine-readable WorldBuilder template schema")

    build_world = sub.add_parser("build-world", help="compile a WorldBuilder YAML template into a reviewable world package")
    build_source = build_world.add_mutually_exclusive_group(required=True)
    build_source.add_argument("--template", type=Path, help="existing unified YAML template")
    build_source.add_argument("--brief", help="world description for the WorldBuilder Agent")
    build_source.add_argument("--brief-file", type=Path, help="UTF-8 world description for the WorldBuilder Agent")
    build_world.add_argument("--output", type=Path, required=True)
    build_world.add_argument("--overwrite", action="store_true")
    build_world.add_argument("--instance-id")
    build_world.add_argument("--runtime-root", type=Path, default=Path.home() / ".sim2")
    build_world.add_argument("--provider", help="override the configured authoring provider for --brief")
    build_world.add_argument("--max-completion-tokens", type=int, help="optional one-off override; otherwise roles.world_builder owns the budget")
    build_world.add_argument("--audit-output", type=Path, help="optional JSON transcript path without credentials")


def _add_agent_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    decide = sub.add_parser("decide", help="run one Decision Agent turn")
    decide.add_argument("--db", type=Path, required=True)
    decide.add_argument("--agent-id", required=True)
    decide.add_argument("--role", default="agent_decision")

    mud = sub.add_parser("mud", help="start a readable text player or observer session")
    mud.add_argument("--db", type=Path, required=True)
    mud.add_argument("--player-id")
    mud.add_argument("--origin")
    mud.add_argument("--name")
    mud.add_argument("--observer", action="store_true")
    mud.add_argument("--provider", help="provider used when a character replies")

    tui = sub.add_parser("tui", help="open the live world map, timeline and character interface")
    tui.add_argument("--db", type=Path, required=True)
    tui.add_argument("--observer", action="store_true")
    tui.add_argument("--player-id")
    tui.add_argument("--origin")
    tui.add_argument("--name")
    tui.add_argument("--run", action="store_true", help="run the autonomous world in a background thread")
    tui.add_argument("--provider", help="provider name used by --run")

    simulate = sub.add_parser("simulate", help="run the automatic Agent/Platform loop")
    simulate.add_argument("--db", type=Path, required=True)
    simulate.add_argument("--minutes", type=int, required=True)
    simulate.add_argument("--wait-cooldown", type=int, default=30)
    simulate.add_argument("--llm-error-cooldown", type=int, default=60)
    simulate.add_argument("--provider", help="override all Agent roles with one configured provider (for example: remote)")


def _add_serve_command(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    serve = sub.add_parser("serve", help="start the local HTTP control API")
    serve_source = serve.add_mutually_exclusive_group()
    serve_source.add_argument("--db", type=Path, help="world SQLite path; defaults to the current or most recent instance")
    serve_source.add_argument("--instance-id", help="world instance id under the runtime root")
    serve.add_argument("--runtime-root", type=Path, default=Path.home() / ".sim2", help="runtime root containing instances/ and current_instance.json")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8080)
    serve.add_argument("--authoring-root", type=Path, help="optional directory containing packages the web editor may open")
    serve.add_argument("--operator-token", help="local token required for runtime control, instance switching, authoring writes and audit; defaults to SIM2_OPERATOR_TOKEN or a generated token")
    serve.add_argument(
        "--log-level",
        choices=("debug", "info", "warning", "error"),
        default="warning",
        help="server log level; debug includes behavior execution details (default: warning)",
    )

    play = sub.add_parser("play", help="replace the previous game web client and open it in a browser")
    play_source = play.add_mutually_exclusive_group()
    play_source.add_argument("--db", type=Path, help="world SQLite path; defaults to the current or most recent instance")
    play_source.add_argument("--instance-id", help="world instance id under the runtime root")
    play.add_argument("--runtime-root", type=Path, default=Path.home() / ".sim2", help="runtime root containing instances/ and current_instance.json")
    play.add_argument("--host", default="127.0.0.1")
    play.add_argument("--port", type=int, help="require this port; by default try 8080, then an available port")
    play.add_argument("--authoring-root", type=Path, help="optional directory containing packages the web editor may open")
    play.add_argument("--operator-token", help="local token for runtime control and instance switching")
    play.add_argument("--no-browser", action="store_true", help="print the URL instead of opening a browser")
    play.add_argument("--keep-other-worlds", action="store_true",
                      help="leave play servers on other ports and runtime roots running")
    play.add_argument(
        "--log-level",
        choices=("debug", "info", "warning", "error"),
        default="warning",
        help="server log level; debug includes behavior execution details (default: warning)",
    )


def _add_instance_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    for name, help_text in [("status", "show instance status"), ("health", "check database and runtime health"), ("timeline", "show the public third-person timeline"), ("map", "show the location topology and character positions"), ("pause", "pause world advancement"), ("resume", "resume world advancement"), ("step", "advance one world minute"), ("metrics", "show runtime metrics"), ("audit", "export event and Agent audit")]:
        command = sub.add_parser(name, help=help_text)
        command.add_argument("--db", type=Path, required=True)
        if name == "timeline":
            command.add_argument("--limit", type=int, default=100)
            command.add_argument("--after", type=int, default=0)
            command.add_argument("--ticks", action="store_true")
    snapshot = sub.add_parser("snapshot", help="copy a consistent SQLite snapshot")
    snapshot.add_argument("--db", type=Path, required=True)
    snapshot.add_argument("--destination", type=Path, required=True)
    compact = sub.add_parser("compact-save", help="deduplicate execution data and shrink a closed world save")
    compact.add_argument("--db", type=Path, required=True)
    restore = sub.add_parser("restore", help="restore a SQLite snapshot")
    restore.add_argument("--db", type=Path, required=True)
    restore.add_argument("--source", type=Path, required=True)
    enter = sub.add_parser("enter-player", help="enter a player from the configured template")
    enter.add_argument("--db", type=Path, required=True)
    enter.add_argument("--player-id", required=True)
    enter.add_argument("--origin", required=True)
    enter.add_argument("--name")
    sync_player = sub.add_parser("sync-player-template", help="reload the player entry template and backfill existing players")
    sync_player.add_argument("--db", type=Path, required=True)
    sync_player.add_argument("--config", type=Path, help="world package directory; defaults to the instance bootstrap_report config_dir")
    inject = sub.add_parser("inject", help="append an external world event")
    inject.add_argument("--db", type=Path, required=True)
    inject.add_argument("--event-type", required=True)
    inject.add_argument("--payload", default="{}", help="JSON object")
    inject.add_argument("--actor-id")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sim2")
    sub = parser.add_subparsers(dest="command", required=True)
    _add_world_package_commands(sub)
    _add_agent_commands(sub)
    _add_serve_command(sub)
    _add_instance_commands(sub)
    artwork = sub.add_parser("artwork", help="generate illustrations for a save with an independent image service")
    artwork.add_argument("--db", type=Path, required=True)
    artwork.add_argument("--config", type=Path, required=True, help="image backend configuration JSON")
    artwork.add_argument("--watch", action="store_true", help="keep watching for newly encountered content")
    return parser


def _run_init(args: argparse.Namespace) -> None:
    config = args.config or world_path(args.world)
    db = create_instance(config, args.instance_id, args.runtime_root)
    print(json.dumps({"db_path": str(db)}, ensure_ascii=False))


def _run_artwork(args: argparse.Namespace) -> None:
    from contextlib import closing
    from time import sleep

    import httpx

    from ..infra.models.image_backend import ArtworkConfig, ImageBackend
    from ..infra.storage.store import WorldStore
    from ..platform.artwork import ArtworkWorker

    if not args.db.is_file():
        raise SystemExit("Artwork worker requires an existing world save")
    config = ArtworkConfig.load(args.config)
    with closing(WorldStore(args.db)) as store, httpx.Client(timeout=120) as client:
        role = workflow_role(store.repositories.metadata.get("evolution", {}) or {}, "narrative")
        if role is None:
            print(json.dumps({"artwork": "idle"}), flush=True)
            return
        story = LLMRouter.from_default_config().provider_for_role(role)
        worker = ArtworkWorker(store, story, ImageBackend(config, client))
        try:
            while True:
                result = worker.process_next()
                if result != "idle" or not args.watch:
                    print(json.dumps({"artwork": result}), flush=True)
                if not args.watch:
                    return
                if result == "idle":
                    sleep(5)
        except KeyboardInterrupt:
            return


def _run_validate_world(args: argparse.Namespace) -> None:
    report = validate_config(args.config)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["valid"]:
        raise SystemExit(1)


def _run_describe_world(args: argparse.Namespace) -> None:
    report = describe_config(args.config)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["valid"]:
        raise SystemExit(1)


def _run_world(args: argparse.Namespace) -> None:
    if args.world_command == "plan":
        result = compile_plan(args.before, args.after)
    else:
        from ..platform.instances.package import convert_legacy_package

        try:
            target = convert_legacy_package(args.source, args.destination)
        except (OSError, ValueError) as exc:
            raise SystemExit(str(exc)) from exc
        result = {"status": "converted", "path": str(target)}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["status"] == "invalid":
        raise SystemExit(1)


def _run_world_schema(args: argparse.Namespace) -> None:
    print(json.dumps(world_template_schema(), ensure_ascii=False, indent=2))


def _read_template(path: Path) -> dict[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("--template must contain a YAML object")
    return raw


def _write_audit(path: Path, audit: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")


def _draft_from_brief(args: argparse.Namespace) -> tuple[dict[str, Any], dict[str, Any]]:
    """Ask the WorldBuilder Agent for a template; return it with the audit of how it was built."""

    brief = args.brief if args.brief is not None else args.brief_file.read_text(encoding="utf-8")
    from ..world_builder import WorldBuilderError, WorldBuilderService, load_authoring_router

    router = load_authoring_router()
    provider = router.new_provider_for_name(
        args.provider or router.config.provider_name_for("world_builder"),
        max_completion_tokens=args.max_completion_tokens,
        role="world_builder",
    )
    try:
        draft = WorldBuilderService(provider).build(brief)
    except WorldBuilderError as exc:
        failed_audit = {"status": "rejected", "message": str(exc), "usage": exc.usage, "transcript": exc.transcript}
        if args.audit_output:
            _write_audit(args.audit_output, failed_audit)
        raise
    return draft.template, {"iterations": draft.iterations, "usage": draft.usage, "transcript": draft.transcript}


def _run_build_world(args: argparse.Namespace) -> None:
    build_audit = None
    if args.template:
        raw = _read_template(args.template)
    else:
        raw, build_audit = _draft_from_brief(args)
    package = write_world_package_from_template(raw, args.output, overwrite=args.overwrite)
    result: dict[str, object] = {"status": "accepted", "package": str(package), "validation": describe_config(package)}
    if build_audit is not None:
        result["world_builder"] = {"iterations": build_audit["iterations"], "usage": build_audit["usage"]}
        if args.audit_output:
            _write_audit(args.audit_output, build_audit)
            result["audit"] = str(args.audit_output)
    if args.instance_id:
        result["db_path"] = str(create_instance(package, args.instance_id, args.runtime_root))
    print(json.dumps(result, ensure_ascii=False, indent=2))


def _run_tui(args: argparse.Namespace) -> None:
    platform = Platform(args.db)
    try:
        observer = bool(args.observer or not args.player_id)
        if not observer:
            _ensure_player(platform, str(args.player_id), args.origin, args.name)
    finally:
        platform.close()
    from .tui import run_tui
    run_tui(args.db, observer=observer, player_id=args.player_id, run_world=args.run, provider_name=args.provider)


def _run_decide(args: argparse.Namespace) -> None:
    platform = Platform(args.db)
    try:
        router = LLMRouter.from_default_config()
        name, _ = workflow_profile(platform.store.repositories.metadata.get("evolution", {}) or {}, args.role)
        provider = router.provider_for_role(name)
        engine = AgentBridge(platform, provider)
        turn = engine.run(role=args.role, actor_id=args.agent_id)
        print(json.dumps({"response": turn.response, "result": turn.result, "iterations": turn.iterations}, ensure_ascii=False))
    finally:
        platform.close()


def _run_mud(args: argparse.Namespace) -> None:
    platform = Platform(args.db)
    try:
        if not args.observer:
            if not args.player_id:
                raise SystemExit("--player-id is required in player mode")
            _ensure_player(platform, str(args.player_id), args.origin, args.name)
        reply_handler = (
            _dialogue_reply_handler(platform, str(args.player_id), args.provider)
            if not args.observer
            else None
        )
        TextWorldSession(
            platform,
            player_id=args.player_id,
            observer=args.observer,
            reply_handler=reply_handler,
        ).run()
    finally:
        platform.close()


def _run_simulate(args: argparse.Namespace) -> None:
    platform = Platform(args.db)
    try:
        report = run_simulation(
            platform,
            args.minutes,
            provider_name=args.provider,
            wait_cooldown_minutes=args.wait_cooldown,
            llm_error_cooldown_minutes=args.llm_error_cooldown,
        )
        print(json.dumps({"report": report.as_dict(), "metrics": platform.metrics()}, ensure_ascii=False))
    finally:
        platform.close()


def _run_serve(
    args: argparse.Namespace, *, open_browser: bool = False, upgrade_bundled: bool = False,
    play_stop: Path | None = None, listener: socket.socket | None = None,
    on_ready: Callable[[], None] | None = None,
) -> None:
    db_path = args.db
    if db_path is None:
        try:
            db_path = InstanceRegistry(args.runtime_root).resolve(instance_id=args.instance_id)
        except FileNotFoundError:
            # No world exists yet.  The server still starts and serves the
            # launcher, where the first world is created from a browser.
            db_path = None
    logging.basicConfig(
        level=getattr(logging, str(args.log_level).upper(), logging.WARNING),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    if upgrade_bundled and db_path is not None:
        upgrade = InstanceRegistry(args.runtime_root).upgrade_bundled_for_play(db_path)
        if upgrade:
            logging.getLogger("sim2.play").warning(
                "Upgraded save from %s to %s. Backup saved at %s",
                upgrade["from"], upgrade["to"], upgrade["snapshot"],
            )
    server_kwargs = {
        "authoring_root": args.authoring_root,
        "operator_token": args.operator_token,
    }
    if db_path is None:
        server_kwargs["runtime_root"] = args.runtime_root
    if listener is not None:
        server_kwargs["listener"] = listener
    port = listener.getsockname()[1] if listener is not None else args.port
    server = ControlHTTPServer(
        (args.host, port),
        db_path,
        **server_kwargs,
    )
    base_url = f"http://{args.host}:{port}"
    if open_browser:
        import webbrowser

        browser_host = "127.0.0.1" if str(args.host) in {"0.0.0.0", "::"} else str(args.host)
        browser_url = f"http://{browser_host}:{port}/#owner={server.operator_token}"
        # The fragment never reaches the server log and is stripped by the
        # page after it exchanges the one-time owner link for a local session.
        threading.Timer(0.6, lambda: webbrowser.open(browser_url)).start()
    handle_term = threading.current_thread() is threading.main_thread() and signal.getsignal(signal.SIGTERM) == signal.SIG_DFL
    if handle_term:
        signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        print(json.dumps({
            "status": "listening",
            "url": base_url,
            "db": str(server.database_path) if server.database_path is not None else None,
            "launcher": not server.has_world,
            "operator_token": server.operator_token,
        }, ensure_ascii=False), flush=True)
        if on_ready is not None:
            on_ready()
        if play_stop is None:
            server.serve_forever()
        else:
            serve_until_replaced(server, play_stop)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            server.close_after_serve_forever()
        finally:
            if handle_term:
                signal.signal(signal.SIGTERM, signal.SIG_DFL)


def _run_play(args: argparse.Namespace) -> None:
    with ExitStack() as launch:
        launch.enter_context(play_launch_slot(parallel=args.keep_other_worlds))
        with play_slot(args.runtime_root) as request, play_listener(args.host, args.port) as listener:
            if not args.keep_other_worlds:
                stop_other_play_servers()
            _run_serve(args, open_browser=not args.no_browser, upgrade_bundled=True,
                       play_stop=request, listener=listener, on_ready=launch.close)


def _sync_player_template(platform: Platform, args: argparse.Namespace) -> Any:
    config_dir = args.config
    if config_dir is None:
        report = platform.store.repositories.metadata.get("bootstrap_report", {}) or {}
        source = report.get("config_dir") if isinstance(report, dict) else None
        if not source:
            raise SystemExit("sync-player-template needs --config because the instance has no bootstrap_report config_dir")
        config_dir = Path(str(source))
    template_path = Path(config_dir) / "player_template.yaml"
    if not template_path.is_file():
        raise SystemExit(f"player template not found: {template_path}")
    raw_template = yaml.safe_load(template_path.read_text(encoding="utf-8")) or {}
    return platform.sync_player_template(raw_template)


def _inject_event(platform: Platform, args: argparse.Namespace) -> Any:
    payload = json.loads(args.payload)
    if not isinstance(payload, dict):
        raise ValueError("--payload must be a JSON object")
    return platform.inject_event(args.event_type, payload, args.actor_id)


# Instance commands that ask the Platform one question; the answer is printed as JSON.
_PLATFORM_COMMANDS: dict[str, Callable[[Platform, argparse.Namespace], Any]] = {
    "status": lambda platform, args: platform.status(),
    "health": lambda platform, args: platform.health(),
    "timeline": lambda platform, args: platform.timeline(limit=args.limit, after_event_id=args.after, include_ticks=args.ticks),
    "pause": lambda platform, args: platform.pause(),
    "resume": lambda platform, args: platform.resume(),
    "step": lambda platform, args: platform.step(),
    "metrics": lambda platform, args: platform.metrics(),
    "audit": lambda platform, args: platform.export_audit(),
    "snapshot": lambda platform, args: {"snapshot": str(platform.snapshot(args.destination))},
    "restore": lambda platform, args: platform.restore_snapshot(args.source),
    "enter-player": lambda platform, args: platform.enter_player(args.player_id, args.origin, name=args.name),
    "sync-player-template": _sync_player_template,
    "inject": _inject_event,
}


def _run_platform_command(args: argparse.Namespace) -> None:
    platform = Platform(args.db)
    try:
        if args.command == "map":
            print(render_topology_map(platform.map_view(observer=True)))
            return
        result = _PLATFORM_COMMANDS[args.command](platform, args)
        print(json.dumps(result, ensure_ascii=False))
    finally:
        platform.close()


def _run_compact_save(args: argparse.Namespace) -> None:
    try:
        print(json.dumps(compact_save(args.db), ensure_ascii=False))
    except (OSError, ValueError, sqlite3.Error) as exc:
        raise SystemExit(f"Could not compact the save: {exc}") from exc


_COMMANDS: dict[str, Callable[[argparse.Namespace], None]] = {
    "init": _run_init,
    "validate-world": _run_validate_world,
    "describe-world": _run_describe_world,
    "world-schema": _run_world_schema,
    "world": _run_world,
    "artwork": _run_artwork,
    "build-world": _run_build_world,
    "decide": _run_decide,
    "mud": _run_mud,
    "tui": _run_tui,
    "simulate": _run_simulate,
    "serve": _run_serve,
    "play": _run_play,
    "compact-save": _run_compact_save,
    "map": _run_platform_command,
    **{name: _run_platform_command for name in _PLATFORM_COMMANDS},
}


def main() -> None:
    args = _build_parser().parse_args()
    _COMMANDS[args.command](args)


if __name__ == "__main__":
    main()

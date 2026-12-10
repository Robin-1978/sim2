"""Check the liveness contract for worlds using the generic scheduler.

An evolution role is normally woken by events its characters produce, so a
world that has run out of productive behavior also stops producing the events
that would wake God.  The derived ``world.stagnation`` signal is the safety net
and incapacitation must not be permanent.  These tests pin that contract for
each package under ``worlds/`` instead of for one fixture world.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from sim2.bridge.agent import AgentBridge
from sim2.world.evolution.agent_roles import workflow_role
from sim2.world.agent_tools import TOOL_DEFINITIONS
from sim2.platform.instances.service import create_instance, load_yaml
from sim2.world.evolution.config import normalize_evolution_config
from sim2.platform.runtime import Platform
from sim2.bridge.simulation.runner import SimulationRunner
from sim2.world.lifecycle import recovery_rule

WORLDS = Path(__file__).parents[1] / "worlds"


def _manifest(world: Path) -> dict:
    return yaml.safe_load((world / "manifest.yaml").read_text(encoding="utf-8")) or {}


# Deterministic probes freeze their consumers. Strategy worlds settle through
# their own scheduler and have independent project and supply regressions.
def _uses_resident_scheduler(path: Path) -> bool:
    if not (path / "manifest.yaml").is_file():
        return False
    manifest = _manifest(path)
    return manifest.get("kind") != "probe" and manifest.get("runtime") != "rts"


SHIPPED = sorted(
    path for path in WORLDS.iterdir() if _uses_resident_scheduler(path)
)
STAGNATION_SUMMARY = "No character gained a new executable option for 2 days (last growth at minute 1)."


class WaitProvider:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def complete_json(self, *, system, context, tools=None, messages=None):
        self.calls.append(context)
        return {"intent_type": "wait", "reason": "The evidence needs no new content."}


def _yaml(world: Path, name: str) -> dict:
    return load_yaml(world, name, {})


def _consumer_event_types(evolution: dict, role: str) -> set[str]:
    consumer = (evolution.get("event_wake_policy") or {}).get("consumers", {}).get(role, {})
    events = set(consumer.get("direct_event_types") or [])
    for group in consumer.get("event_groups") or []:
        events.update(group.get("event_types") or [])
    return events


def test_shipped_worlds_are_discovered() -> None:
    assert {"starter_village", "aster_relay"} <= {path.name for path in SHIPPED}
    for world in SHIPPED:
        assert normalize_evolution_config(_yaml(world, "evolution.yaml"))["agent_roles"], world.name


@pytest.mark.parametrize("world", SHIPPED, ids=lambda path: path.name)
def test_world_configures_stagnation_and_wakes_god_on_it(world: Path) -> None:
    evolution = normalize_evolution_config(_yaml(world, "evolution.yaml"))
    builder = workflow_role(evolution, "structure")
    assert builder is not None, f"{world.name} has no world-structure Agent"
    assert evolution.get("stagnation", {}).get("window_minutes", 0) > 0, f"{world.name} has no stagnation window"
    assert "world.stagnation" in _consumer_event_types(evolution, builder), (
        f"{world.name} never wakes its world-structure Agent on stagnation"
    )


@pytest.mark.parametrize("world", SHIPPED, ids=lambda path: path.name)
def test_wake_tools_are_offered_to_the_woken_role(world: Path) -> None:
    evolution = normalize_evolution_config(_yaml(world, "evolution.yaml"))
    consumers = (evolution.get("event_wake_policy") or {}).get("consumers", {})
    for role, consumer in consumers.items():
        for group in consumer.get("event_groups") or []:
            allowed = set((group.get("agent_contract") or {}).get("tools") or [])
            assert allowed <= TOOL_DEFINITIONS.keys(), (
                f"{world.name} wake {group.get('id')} offers {role} unknown tools {sorted(allowed - TOOL_DEFINITIONS.keys())}"
            )


@pytest.mark.parametrize("world", SHIPPED, ids=lambda path: path.name)
def test_world_ends_incapacitation_on_its_own(world: Path) -> None:
    rules = _yaml(world, "rules.yaml")
    assert recovery_rule(rules) is not None, f"{world.name} leaves unconscious characters unconscious forever"


@pytest.mark.parametrize("world", SHIPPED, ids=lambda path: path.name)
def test_a_stagnation_signal_reaches_god_with_its_evidence(world: Path, tmp_path: Path) -> None:
    platform = Platform(create_instance(world, f"liveness-{world.name}", tmp_path / "runtime"))
    try:
        evolution = platform.store.repositories.metadata.get("evolution", {}) or {}
        builder = workflow_role(evolution, "structure")
        assert builder is not None
        event_id = platform.store.repositories.events.append_event(
            "world.stagnation", None, 1,
            {"summary": STAGNATION_SUMMARY, "window_minutes": 1440, "stagnant_windows": 1, "stagnant_minutes": 1440},
        )
        platform.wakes.configured(event_id, "world.stagnation", None, 1)
        tasks = [
            item for item in platform.ready_evolution_tasks()
            if item["role"] == builder and any(source.get("event_type") == "world.stagnation" for source in item.get("source_events") or [])
        ]
        assert len(tasks) == 1, f"{world.name}: expected one God task for the stagnation event"
        provider = WaitProvider()
        turn = AgentBridge(platform, provider).run(
            role=builder, actor_id=builder, task_type=tasks[0]["task_type"], source_events=tasks[0]["source_events"],
        )
        assert turn.result["status"] == "wait"
        assert "<triggering_evidence>" in provider.calls[0]
        assert STAGNATION_SUMMARY in provider.calls[0]
    finally:
        platform.close()


def test_windward_runner_delivers_the_named_stagnation_task_without_a_plan(tmp_path: Path) -> None:
    world = WORLDS / "windward_skyfall"
    platform = Platform(create_instance(world, "standalone-stagnation", tmp_path / "runtime"))
    try:
        config = _yaml(world, "evolution.yaml")
        del config["director"]
        with platform.store.transaction():
            platform.store.repositories.metadata.set("evolution", normalize_evolution_config(config))
            event_id = platform.store.repositories.events.append_event(
                "world.stagnation", None, 0, {"summary": STAGNATION_SUMMARY},
            )
            platform.wakes.configured(event_id, "world.stagnation", None, 0)
        provider = WaitProvider()
        report = SimulationRunner(platform, {"god": provider}).run(1)
        assert report.god_sessions == 1
        assert STAGNATION_SUMMARY in provider.calls[0]
        assert config["contracts"]["god_structural"]["purpose"] in provider.calls[0]
        assert not platform.ready_evolution_tasks()
    finally:
        platform.close()


@pytest.mark.parametrize("command", ["health", "status"])
def test_cli_probes_leave_missing_and_partial_worlds_untouched(tmp_path: Path, command: str) -> None:
    import json
    import subprocess
    import sys
    from contextlib import closing

    from sim2.infra.storage.store import WorldStore

    missing = tmp_path / "missing-dir" / "world.sqlite3"
    corrupt = tmp_path / "corrupt.sqlite3"
    corrupt.write_bytes(b"invalid SQLite file")
    partial = tmp_path / "partial.sqlite3"
    with closing(WorldStore(partial)):
        pass
    for path in (missing, partial, corrupt):
        output = subprocess.run([sys.executable, "-m", "sim2.api.cli", command, "--db", str(path)],
                                capture_output=True, text=True, timeout=20)
        assert output.returncode == 1
        result = json.loads(output.stdout)
        assert result["status"] == "unavailable" and "Traceback" not in output.stderr
        if path == corrupt:
            assert "Cannot open Sim2 world" in result["error"]
    assert corrupt.read_bytes() == b"invalid SQLite file"
    assert not missing.parent.exists()
    with closing(WorldStore(partial, read_only=True)) as store:
        assert store.repositories.metadata.instance_id() == ""


def test_cli_snapshot_reports_damaged_world_without_writing(tmp_path: Path) -> None:
    import subprocess
    import sys

    source = tmp_path / "world.sqlite3"
    source.write_bytes(b"invalid SQLite file")
    destination = tmp_path / "copy.sqlite3"
    result = subprocess.run([sys.executable, "-m", "sim2.api.cli", "snapshot", "--db", str(source),
                             "--destination", str(destination)], capture_output=True, text=True, timeout=20)
    assert result.returncode == 1 and not result.stdout
    assert result.stderr.splitlines() == ["Cannot open Sim2 world: file is not a database"]
    assert source.read_bytes() == b"invalid SQLite file"
    assert set(tmp_path.iterdir()) == {source}

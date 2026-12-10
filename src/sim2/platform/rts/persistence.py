"""Versioned strategy saves, deterministic replay and verified save forks."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from ...infra.storage.snapshots import SnapshotRepository
from ...infra.storage.store import WorldStore, json_dumps
from ...world.rts.scenario import Scenario
from .engine import Game
from .inputs import TimelineInput, apply_input
from .state import Event, Match, RuleError, require


FORMAT = 2
INPUT_KIND = "rts.replay_input"


def new_identity(scenario: Scenario) -> dict:
    return {"format": FORMAT, "scenario": scenario.fingerprint,
            "instance": f"rts-{uuid4().hex[:12]}", "epoch": uuid4().hex}


def _event_digest(events: list[Event]) -> str:
    return sha256(json_dumps([e.model_dump(mode="json") for e in events]).encode("utf-8")).hexdigest()


def _append_input(store: WorldStore, entry: TimelineInput) -> None:
    store.repositories.events.append_event(
        INPUT_KIND, entry.arguments.get("faction"), entry.second // 60,
        {"input": entry.model_dump_json(), "visibility": "private"},
    )


def write_head(store: WorldStore, state: Match, old_cursor: int, input_cursor: int) -> None:
    repositories = store.repositories
    for event in state.events[old_cursor:]:
        repositories.events.append_event(
            "rts." + event.kind, event.data.get("faction"), event.second // 60,
            {"rts_event": event.model_dump(mode="json"), "audience": list(event.audience)},
        )
    # The common metadata encoder sorts keys. Preserve scenario and state
    # iteration order, which matters to priorities and same-tick receipts.
    repositories.metadata.set("rts.state", state.model_dump_json(exclude={"events"}))
    repositories.metadata.set("rts.head", {"revision": state.revision, "events": len(state.events),
                                           "inputs": input_cursor})


def commit(store: WorldStore, state: Match, *, old_cursor: int, input_cursor: int,
           entry: TimelineInput | None) -> int:
    if entry is not None:
        require(entry.sequence == input_cursor + 1, "rts_replay_input_cursor_mismatch")
        _append_input(store, entry)
        input_cursor = entry.sequence
    write_head(store, state, old_cursor, input_cursor)
    return input_cursor


def _start(store: WorldStore, identity: dict, scenario: Scenario, state: Match, *,
           old_cursor: int = 0, base: Match | None = None, inputs: tuple[TimelineInput, ...] = ()) -> None:
    meta = store.repositories.metadata
    meta.set("instance_id", identity["instance"])
    meta.set("rts.identity", identity)
    meta.set("rts.scenario", scenario.model_dump_json())
    anchor = base if base is not None else state
    meta.set("rts.replay_base", {"state": anchor.model_dump_json(exclude={"events"}),
                               "events": len(anchor.events), "digest": _event_digest(anchor.events)})
    for entry in inputs:
        _append_input(store, entry)
    write_head(store, state, old_cursor, len(inputs))


def _logs(store: WorldStore) -> tuple[list[Event], tuple[TimelineInput, ...]]:
    events, inputs = [], []
    for row in store.repositories.events.iter_records():
        kind = row["event_type"]
        if kind == INPUT_KIND:
            entry = TimelineInput.model_validate_json(row["data"]["input"])
            require(entry.sequence == len(inputs) + 1, "rts_replay_input_cursor_mismatch")
            inputs.append(entry)
        elif kind.startswith("rts."):
            event = Event.model_validate(row["data"]["rts_event"])
            require(event.id == len(events) + 1, "rts_event_log_mismatch")
            events.append(event)
    return events, tuple(inputs)


def _read_current(store: WorldStore, identity: dict) -> tuple[Scenario, Match, tuple[TimelineInput, ...]]:
    meta = store.repositories.metadata
    require(identity and identity["format"] == FORMAT, "rts_replay_requires_current_save")
    scenario = Scenario.model_validate_json(meta.get("rts.scenario"))
    require(identity["scenario"] == scenario.fingerprint, "rts_save_scenario_mismatch")
    state = Match.model_validate_json(meta.get("rts.state"))
    state.events, inputs = _logs(store)
    head = meta.get("rts.head")
    require(head == {"revision": state.revision, "events": len(state.events), "inputs": len(inputs)},
            "rts_save_head_mismatch")
    return scenario, state, inputs


def _resume(store: WorldStore, game: Game, identity: dict, cursor: int) -> tuple[Game, dict, int]:
    upgrades = []
    if not game.materials.enabled:
        upgrades.append("start_material_tracking")
    if game.state.rules_protocol < 2:
        upgrades.append("upgrade_rules_protocol")
    for action in upgrades:
        old_cursor = len(game.state.events)
        entry = TimelineInput(sequence=cursor + 1, second=game.state.second, action=action, arguments={})
        apply_input(game, entry)
        cursor = commit(store, game.state, old_cursor=old_cursor, input_cursor=cursor, entry=entry)
    game.materials.validate()
    return game, identity, cursor


def _read_legacy(store: WorldStore) -> Match:
    meta = store.repositories.metadata
    state = Match.model_validate(meta.get("rts.state"))
    state.events, inputs = _logs(store)
    require(not inputs and len(state.events) == meta.get("rts.event_cursor", len(state.events)), "rts_event_log_mismatch")
    return state


def save_new_copy(store: WorldStore, destination: Path) -> Path:
    require(not destination.exists(), "snapshot_destination_exists")
    try:
        return SnapshotRepository(store).snapshot(destination, overwrite=False)
    except FileExistsError as exc:
        raise RuleError("snapshot_destination_exists") from exc


def snapshot_head(path: Path, destination: Path, expected: Scenario | None = None) -> Path:
    """Validate and back up one committed read snapshot without starting or upgrading a game."""
    try:
        with closing(WorldStore(path, read_only=True)) as store, store.read_snapshot():
            meta = store.repositories.metadata
            identity = meta.get("rts.identity")
            require(isinstance(identity, dict) and identity.get("instance") and identity.get("epoch")
                    and identity["instance"] == meta.instance_id(), "save_is_not_rts")
            require(identity.get("format") in {1, FORMAT} and identity.get("scenario"), "rts_save_format")
            if expected is not None:
                require(identity.get("scenario") == expected.fingerprint, "rts_scenario_changed")
            if identity.get("format") == 1:
                _read_legacy(store)
            else:
                _read_current(store, identity)
            return save_new_copy(store, destination)
    except sqlite3.DatabaseError as exc:
        raise RuleError(f"Cannot snapshot strategy save: {exc}") from exc


def open_live(store: WorldStore, expected: Scenario, *, use_saved_scenario: bool) -> tuple[Game, dict, int]:
    """Load a committed state or install the replay checkpoint for a format 1 save."""
    meta = store.repositories.metadata
    identity = meta.get("rts.identity")
    if identity is None:
        require(not meta.get("instance_id") and not meta.get("world_instance_id"), "save_is_not_rts")
        game = Game(expected)
        identity = new_identity(expected)
        _start(store, identity, expected, game.state)
        return game, identity, 0
    if identity["format"] == 1 or not use_saved_scenario:
        require(identity["scenario"] == expected.fingerprint, "rts_scenario_changed")
    if identity["format"] == 1:
        state = _read_legacy(store)
        identity = {**identity, "format": FORMAT}
        _start(store, identity, expected, state, old_cursor=len(state.events))
        meta.delete("rts.event_cursor")
        return _resume(store, Game(expected, state), identity, 0)
    require(identity["format"] == FORMAT, "rts_save_format")
    scenario, state, inputs = _read_current(store, identity)
    return _resume(store, Game(scenario, state), identity, len(inputs))


@dataclass(frozen=True)
class Replay:
    scenario: Scenario
    base: Match
    saved: Match
    inputs: tuple[TimelineInput, ...]

    @classmethod
    def read(cls, path: Path) -> Replay:
        with closing(WorldStore(path, read_only=True)) as store, store.read_snapshot():
            meta = store.repositories.metadata
            scenario, state, inputs = _read_current(store, meta.get("rts.identity"))
            anchor = meta.get("rts.replay_base")
            base = Match.model_validate_json(anchor["state"])
            cursor = anchor["events"]
            require(0 <= cursor <= len(state.events) and base.second <= state.second, "rts_replay_base_mismatch")
            base.events = state.events[:cursor]
            require(anchor["digest"] == _event_digest(base.events), "rts_replay_base_mismatch")
            previous = base.second
            for entry in inputs:
                require(previous <= entry.second <= state.second, "rts_replay_input_clock_mismatch")
                previous = entry.second
            return cls(scenario, base, state, inputs)

    def _prefix(self, through: int, after_input: int | None) -> tuple[TimelineInput, ...]:
        require(self.base.second <= through <= self.saved.second, "rts_replay_second_out_of_range")
        inputs = tuple(entry for entry in self.inputs if entry.second <= through)
        if after_input is None:
            return inputs
        require(0 <= after_input <= len(inputs)
                and all(entry.second == through for entry in inputs[after_input:]),
                "rts_replay_input_outside_second")
        return inputs[:after_input]

    def reconstruct(self, through: int, *, after_input: int | None = None) -> Match:
        inputs = self._prefix(through, after_input)
        game = Game(self.scenario, self.base.model_copy(deep=True))
        for entry in inputs:
            game.advance(entry.second - game.state.second)
            apply_input(game, entry)
        game.advance(through - game.state.second)
        require(game.state.second == through, "rts_replay_clock_stopped")
        game.materials.validate()
        return game.state

    def verify(self) -> dict:
        actual = self.reconstruct(self.saved.second)
        for index, (expected, replayed) in enumerate(zip_longest(self.saved.events, actual.events), 1):
            require(expected == replayed, f"rts_replay_event_mismatch:{index}")
        require(actual == self.saved, "rts_replay_state_mismatch")
        return {"verified": True, "from_second": self.base.second, "through_second": actual.second,
                "inputs": len(self.inputs), "events": len(actual.events), "season": actual.season}

    def fork(self, through: int, destination: Path, *, after_input: int | None = None) -> dict:
        require(not destination.exists(), "snapshot_destination_exists")
        inputs = self._prefix(through, after_input)
        self.verify()
        state = self.reconstruct(through, after_input=after_input)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".rts-fork-", dir=destination.parent) as directory:
            staged = Path(directory) / "save.sqlite"
            with closing(WorldStore(staged)) as store, store.transaction():
                _start(store, new_identity(self.scenario), self.scenario, state, base=self.base, inputs=inputs)
            try:
                destination.hardlink_to(staged)
            except FileExistsError:
                require(False, "snapshot_destination_exists")
        return {"snapshot": str(destination), "world_second": state.second, "season": state.season,
                "inputs": len(inputs), "events": len(state.events)}

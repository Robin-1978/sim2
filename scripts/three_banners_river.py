"""Season receipts for an escorted opening and a sustained river garrison."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path

from sim2.bridge.rts.competition import Competition
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command, Event


FACTION = "mabang"
WAGON = "mabang:wagon:1"
GUARD = "mabang:guard:1"
CREWS = {"mabang:worker:1", "mabang:worker:2"}


class RiverSeason(Competition):
    """Give the desktop operator time to enter orders at known world seconds."""

    def __init__(
        self, session: Session,
        checkpoints: tuple[int, ...] = (24, 121, 244, 486, 603, 663, 857, 870, 1120, 1240, 1368, 1488, 1620, 1735, 1995),
    ):
        super().__init__(session)
        self.checkpoints = iter(checkpoints)
        self.next_checkpoint = next(self.checkpoints, None)

    def advance(self, seconds: int) -> int:
        if self.next_checkpoint is None:
            return super().advance(seconds)
        now = self.session.clock()["world_second"]
        reached = super().advance(min(seconds, self.next_checkpoint - now))
        if reached == self.next_checkpoint:
            self.session.set_clock(True)
            self.next_checkpoint = next(self.checkpoints, None)
        return reached


def references(events: list[Event]) -> list[dict]:
    return [{"receipt": event.id, "second": event.second} for event in events]


def frontline_evidence(replay: Replay, alternative: Path) -> dict:
    faction, wagon, reserve = "lantern", "lantern:wagon:1", "lantern:guard:2"
    events = replay.saved.events
    held, = (e for e in events if e.kind == "freight.held" and e.data["unit"] == wagon)
    contested = next(e for e in events if e.kind == "site.contested" and e.data["node"] == "F")
    pressed = next(e for e in events if e.kind == "site.pressured" and e.data["node"] == "F")
    reformed = next(e for e in events if e.kind == "site.occupied" and e.data["node"] == "F"
                    and e.data["faction"] == faction)
    delivered, = (e for e in events if e.kind == "order.delivered" and e.data["faction"] == faction)
    expired = next(e for e in events if e.kind == "order.expired" and e.data["order"] == "order:2")
    assert pressed.data["faction"] == faction and held.data["order"] == "order:2"
    assert held.second == contested.second < pressed.second < reformed.second < expired.second < delivered.second
    assert delivered.data["order"] == "order:4" and delivered.data["grain"] == 2
    manifest = events[replay.saved.orders["order:4"].manifest - 1]
    assert manifest.data["paths"] == [["L-F", "F-C"]]
    assert len([e for e in events if e.kind == "cargo.load" and e.data["unit"] == wagon
                and e.second <= delivered.second]) == 1

    advance = next(entry for entry in replay.inputs if entry.action == "commands"
                   and entry.arguments["source"] == "player" and any(
                       command["object_id"] == reserve and command["action"] == "guard"
                       for command in entry.arguments["commands"]))
    replay.fork(advance.second, alternative, after_input=advance.sequence - 1)
    with closing(Session(replay.scenario, alternative)) as session:
        for entry in replay.inputs[advance.sequence - 1:]:
            if entry.second != advance.second or entry.action == "clock":
                break
            assert entry.action == "commands" and entry.arguments["faction"] == faction
            commands = [Command.model_validate(draft) for draft in entry.arguments["commands"]]
            commands = [cmd.model_copy(update={"parameters": {"target": "T"}})
                        if cmd.object_id == reserve else cmd for cmd in commands]
            session.submit_many(faction, "player", commands)
        session.set_clock(False)
        runner = Competition(session)
        observed = pressed.second + 5
        assert runner.advance(observed - advance.second) == observed
        view = session.view(faction)
        assert view["nodes"]["F"]["contested"] and view["units"][reserve]["node"] == "T"
        assert view["units"][wagon]["cargo"] == {"grain": 2} and view["units"][wagon]["held_since"] == held.second
        variation = {"observed_second": observed, "river_contested": view["nodes"]["F"]["contested"],
                     "beacon_contested": view["nodes"]["T"]["contested"]}
    return {"actions": references([held, contested, pressed, reformed, expired, delivered, manifest]),
            "delivery": delivered.data, "reallocated_reserve": {**variation, "replay": Replay.read(alternative).verify()}}


def river_evidence(replay: Replay) -> dict:
    state = replay.saved
    events = state.events
    player = [e for e in events if e.kind == "command.accepted" and e.data["source"] == "player"]
    assert {e.data["faction"] for e in events if e.kind == "command.accepted" and e.data["source"] == "rules"} == {
        "stone", "lantern",
    }
    detach, = [e for e in player if e.data["object"] == GUARD and e.data["action"] == "detach"]
    detached, = [e for e in events if e.kind == "job.replaced" and e.data["command"] == detach.data["command"]]
    escort, = [e for e in events if e.kind == "road.entered" and e.data["unit"] == WAGON and GUARD in e.data["group"]]
    assert escort.data["edge"] == "M-F" and escort.data["order"] == "order:1"
    assert escort.second < detach.second < detached.second == escort.data["arrives"]
    posts = [e for e in events if e.kind == "site.occupied" and e.data["node"] == "F"]
    occupation, = posts
    assert occupation.data["faction"] == FACTION and occupation.second > detached.second
    close, = [e for e in events if e.kind == "road.policy" and e.data["edge"] == "F-C" and e.data["mode"] == "closed"]
    denial = next(e for e in events if e.kind == "road.waiting" and e.data["edge"] == "F-C"
                  and e.data["faction"] != FACTION and e.data["order"] and e.data["reason"] == "permit_required")
    assert occupation.second < close.second < denial.second
    assert not any(e.kind == "guard.hungry" and e.data["unit"] == GUARD or
                   e.kind == "site.vacant" and e.data["node"] == "F" for e in events)
    assert state.sites["F"].controller == FACTION and state.sites["F"].mode == "closed"

    drops = [e for e in events if e.kind == "cargo.unload" and e.data.get("recipient") == GUARD]
    rations = [e for e in events if e.kind == "guard.ration" and e.data["unit"] == GUARD]
    supplied, = [e for e in events if e.kind == "guard.supplied" and e.data["unit"] == GUARD]
    assert len(drops) == 6 and len(rations) == 8
    assert {e.data["unit"] for e in drops} == CREWS
    for drop, ration in zip(drops, rations[supplied.data["grain"]:]):
        assert drop.data["resource"] == "grain" and drop.data["amount"] == 1
        assert drop.data["node"] == ration.data["node"] == "F" and drop.second < ration.second
    produced = [e for e in events if e.kind == "stock.produced" and e.data["unit"] in CREWS
                and e.data["node"] == "M" and e.data["resource"] == "grain"]
    for crew in CREWS:
        actions = []
        for event in player:
            if event.data["object"] != crew:
                continue
            action = event.data["action"]
            if action == "camp_order":
                order = event.data["parameters"]["order"]
                action = replay.scenario.camp_orders.actions[order].primitive
            if action != "train":
                actions.append(action)
        assert actions == ["collect", "haul", "collect", "haul", "collect", "haul", "collect"]
        assert any(e.data["unit"] == crew for e in produced)

    delivered = [e for e in events if e.kind == "order.delivered" and e.data["faction"] == FACTION]
    returns = [e for e in events if e.kind == "road.passed" and e.data["unit"] == WAGON and e.data["to"] == "M"]
    exchanges = [e for e in events if e.kind == "cargo.turnaround" and e.data["unit"] == WAGON]
    manifests = [e for e in events if e.kind == "order.manifest" and e.data["unit"] == WAGON]
    assert len(delivered) == len(returns) == len(exchanges) == len(manifests) == 2
    for delivery, returning, exchange, manifest in zip(delivered, returns, exchanges, manifests):
        assert delivery.data["grain"] == 2 and delivery.data["wood"] == exchange.data["stored"]["wood"] == 1
        assert delivery.second < returning.second < exchange.second and exchange.data["node"] == "M"
        assert manifest.data["receipt"] == delivery.id and manifest.data["paths"] == [["M-F", "F-C"]]
        assert len(manifest.data["passages"]) == 2
    closed, = [e for e in events if e.kind == "season.closed"]
    standing = closed.data["standings"][FACTION]
    assert closed.data["winner"] == FACTION and standing["qualified"] and standing["delivered"] == 2
    assert standing["entrances"] == ["F-C"] and all(path == ["M-F", "F-C"] for path in standing["routes"])
    opening = replay.base.stocks["M"][FACTION]
    trained, = [e for e in events if e.kind == "unit.trained" and e.data["unit"] in CREWS]
    sources = {"grain": sum(e.data["amount"] for e in produced),
               "wood": sum(e.data["stored"]["wood"] for e in exchanges)}
    grain_sent = sum(e.data["amount"] for e in drops)
    wagon_loaded = sum(e.data["loaded_grain"] for e in exchanges)
    spent = {"grain": trained.data["cost"]["grain"] + supplied.data["grain"] + grain_sent + wagon_loaded,
             "wood": trained.data["cost"]["wood"]}
    ending = state.stocks["M"][FACTION]
    assert ending == {kind: opening[kind] + sources[kind] - spent[kind] for kind in sources}
    assert state.squads[WAGON].node == "M" and state.squads[WAGON].cargo == {"grain": 2}

    return {"convoy": references([escort, detach, detached, occupation, close, denial]),
            "deliveries": references(delivered), "manifests": references(manifests),
            "returns": references(returns), "warehouse_turnarounds": references(exchanges),
            "relief": references(drops), "rations": references(rations), "production": references(produced),
            "book": {"receipt": closed.id, "second": closed.second, **closed.data},
            "camp": {"opening": opening, "sources": sources, "spent": spent, "ending": ending}}


def without_first_relief(replay: Replay, destination: Path) -> dict:
    first = next(entry for entry in replay.inputs if entry.action == "commands" and any(
        cmd["action"] == "haul" and cmd["parameters"].get("recipient") == GUARD
        for cmd in entry.arguments["commands"]))
    assert len(first.arguments["commands"]) == 1
    replay.fork(first.second, destination, after_input=first.sequence - 1)
    events = replay.saved.events
    starting_supply = next(e.data["grain"] for e in events if e.kind == "guard.supplied" and e.data["unit"] == GUARD)
    meals = [e.second for e in events if e.kind == "guard.ration" and e.data["unit"] == GUARD]
    at = meals[starting_supply]
    with closing(Session(replay.scenario, destination)) as session:
        for entry in replay.inputs[first.sequence:]:
            if entry.second > at:
                break
            assert session.advance(entry.second - session.clock()["world_second"]) == entry.second
            args = entry.arguments
            if entry.action == "clock":
                session.set_clock(args["paused"])
            else:
                assert entry.action == "commands"
                commands = [Command.model_validate(command) for command in args["commands"]]
                session.submit_many(args["faction"], args["source"], commands)
        assert session.advance(at - session.clock()["world_second"]) == at
        view = session.view("stone")
        assert view["nodes"]["F"]["vacant_since"] == at
        assert view["edges"]["F-C"]["access"]["F"]["allowed"]
        hunger, = [e for e in session.game.state.events if e.kind == "guard.hungry" and e.data["unit"] == GUARD]
        assert hunger.second == at
    return {"second": at, "hunger": hunger.id, "gate_allows_rival": True, "replay": Replay.read(destination).verify()}

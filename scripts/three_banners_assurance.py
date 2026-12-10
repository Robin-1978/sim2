"""Stage an ordinary two-cart race for the Godot assurance controls."""

from contextlib import closing
from pathlib import Path

from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command
from sim2.world.rts.scenario import Scenario


def assurance_opening(scenario: Scenario) -> Scenario:
    sponsor = scenario.factions["mabang"]
    sponsor = sponsor.model_copy(update={"stock": {**sponsor.stock, "F": {"wood": 1}}})
    return scenario.model_copy(update={"assurance_enabled": True, "ration_seconds": 3600,
                                       "seconds_per_wall_second": 18.0,
                                       "factions": {**scenario.factions, "mabang": sponsor}})


def stage_assurance(session: Session) -> None:
    def send(faction: str, action: str, object_id: str, **parameters) -> None:
        state = session.game.state
        unit = state.squads.get(object_id)
        current = (unit.replacement or unit.job) if unit else None
        command = Command(command_id=f"opening:{len(state.requests)}", action=action, object_id=object_id,
                          if_version=unit.version if unit else None, replaces=current.command_id if current else "",
                          controller_epoch=state.control[faction].epoch, parameters=parameters)
        session.submit(faction, "rules", command)

    session.set_clock(False)
    send("mabang", "guard", "mabang:guard:1", target="F")
    send("mabang", "claim", "mabang:wagon:1", order="order:1")
    session.advance(722)
    assert session.game.state.orders["order:1"].state == "delivered"
    send("mabang", "move", "mabang:worker:1", target="C")
    session.advance(959)
    send("lantern", "claim", "lantern:wagon:1", order="order:2", route=["L-F", "F-C"], return_node="")
    send("mabang", "claim", "mabang:wagon:1", order="order:3", route=["M-F", "F-C"])
    session.advance(1)
    send("mabang", "set_gate", "F-C", mode="restricted")
    session.advance(102)
    # The crew already on its way back from town occupies the shared lane.
    send("mabang", "move", "mabang:worker:1", target="F")
    session.advance(6)
    session.set_clock(True)
    quote, = session.view("mabang")["assurance"]["quotes"]
    assert quote["own_order"] == "order:3" and quote["order"] == "order:2"
    assert quote["estimated_finish"] == 2102 and quote["own_deadline"] == quote["deadline"] == 2160


def assurance_evidence(session: Session) -> dict:
    state = session.game.state
    contract, = state.assurances.values()
    assert contract.state == "fulfilled" and state.orders[contract.order].state == "delivered"
    commands = [e for e in state.events if e.kind == "command.accepted" and e.data["source"] == "player"]
    receipts = {e.data["action"]: e.id for e in commands}
    assert {"offer_assurance", "accept_assurance", "hold"} <= receipts.keys()
    standing = state.books[0]["standings"][contract.sponsor]
    assert standing["delivered"] == 1 and standing["score"] == 2 and standing["assisted_orders"] == [contract.order]
    assert state.orders["order:3"].state == "expired"
    return {"fixture": "River crossing, staged grain orders, one stocked gate, crew returning from town, extended rations; idle rival controllers",
            "player_commands": receipts, "settlement": contract.receipt, "fair_entry": contract.entry,
            "delivery": state.orders[contract.order].receipt, "sponsor_standing": standing,
            "wood_returned_at_gate": session.game.economy.stock(contract.sponsor, contract.node, "wood")}


def without_yielding(replay: Replay, destination: Path) -> dict:
    hold = next(entry for entry in replay.inputs if entry.action == "commands"
                and entry.arguments["commands"][0]["action"] == "hold")
    assert len(hold.arguments["commands"]) == 1
    replay.fork(hold.second, destination, after_input=hold.sequence - 1)
    with closing(Session(replay.scenario, destination)) as session:
        for entry in replay.inputs[hold.sequence:]:
            assert session.advance(entry.second - session.game.state.second) == entry.second
            args = entry.arguments
            if entry.action == "clock":
                session.set_clock(args["paused"])
            elif entry.action == "take_control":
                session.take_control(args["faction"], args["opponent"])
            else:
                assert entry.action == "commands"
                session.submit_many(args["faction"], args["source"], [Command.model_validate(c) for c in args["commands"]])
        state = session.game.state
        contract, = state.assurances.values()
        assert contract.state == "refunded" and contract.reason == "expired"
        assert state.orders["order:3"].delivered == 2085 and state.orders["order:2"].state == "expired"
        standing = state.books[0]["standings"]["mabang"]
        assert standing["qualified"] and standing["score"] == standing["delivered"] == 2
        entered = session.game.event(contract.entry)
        return {"same_signatures": True, "only_omitted_action": "hold", "fork_second": hold.second,
                "self_delivery": state.orders["order:3"].receipt, "self_delivery_second": state.orders["order:3"].delivered,
                "carrier_entry": entered.id, "carrier_entry_second": entered.second, "deadline": contract.deadline,
                "refund": contract.receipt, "carrier_order": state.orders["order:2"].state,
                "sponsor_standing": standing, "replay": Replay.read(destination).verify()}

"""Fork every consignment on one uninterrupted ten-minute command history per opening."""

import argparse
import json
from contextlib import closing
from pathlib import Path

from sim2.bridge.rts.competition import Competition
from sim2.bridge.rts.openings import create_opening
from sim2.platform.rts.engine import Game
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command
from sim2.world_builder.playability import ChoiceBudget, ChoiceObservation, evaluate_choices
from sim2.world.rts.scenario import Scenario
from worlds import world_path

FACTION = "mabang"
GUARD = "mabang:guard:1"
WORKER = "mabang:worker:1"
WAGON = "mabang:wagon:1"
RESERVE = "mabang:guard:2"


def fork(session):
    branch = Session(session.scenario, None)
    branch.game = Game(session.scenario, session.game.state.model_copy(deep=True))
    return branch


def order(session, unit, action, **params):
    state = session.game.state
    squad = state.squads.get(unit)
    prior = (squad.replacement or squad.job) if squad else None
    ticket = f"test:{state.second}:{unit}:{action}"
    return session.submit(FACTION, "player", Command(
        command_id=ticket, controller_epoch=state.control[FACTION].epoch, object_id=unit,
        action=action, parameters=params, if_version=squad.version if squad else None,
        replaces=prior.command_id if prior else "",)).command_id


def check_receipt(session, ticket):
    receipt = session.game.state.receipts[session.game.key(FACTION, ticket)]
    assert receipt.status == "accepted", (ticket, receipt.reason)
    return receipt.evidence


def camp(session):
    return session.game.fair.view(FACTION)["balance"]


def compare_lot(session, lot):
    choices = {key: bid for key, bid in lot["bids"].items() if bid["available"]}
    horizon = 1 + max(bid["seconds"] for bid in choices.values())
    outcomes = {}
    for key, bid in choices.items():
        branch = fork(session)
        ticket = order(branch, lot["id"], "take_consignment", bid=key)
        Competition(branch).advance(horizon)
        receipt = check_receipt(branch, ticket)
        job = branch.game.state.fair.jobs[lot["id"]]
        actual = branch.game.event(job.receipt)
        assert actual.data["gain"] == bid["gain"] and actual.second == job.due
        branch.game.materials.validate()
        outcomes[key] = dict(label=bid["name"], cost=bid["cost"], gain=bid["gain"], accepted=receipt,
                             settled=job.receipt, settled_at=job.due, balance=camp(branch))
    assert len({tuple(result["balance"].values()) for result in outcomes.values()}) == len(outcomes), lot
    return outcomes


def compare_tactics(session, name, choices, selected, horizon, outcome):
    """Play each intentional choice through the same clock and rule opponents."""
    rows = {}
    for label, draft in choices.items():
        with closing(fork(session)) as branch:
            before = len(branch.game.state.events)
            ticket = order(branch, draft[0], draft[1], **draft[2]) if draft else None
            Competition(branch).advance(horizon)
            evidence = outcome(branch, branch.game.state.events[before:])
            rows[label] = {**evidence, "accepted": check_receipt(branch, ticket) if ticket else None}
    if chosen := choices[selected]:
        order(session, chosen[0], chosen[1], **chosen[2])
    return {"name": name, "second": session.clock()["world_second"], "chosen": selected, "options": rows}


def choose_crossing(session, opening):
    choices = {"增援水车渡": (RESERVE, "guard", {"target": "F"}),
               "把二队留在马栈": None, "派二队守竹木场": (RESERVE, "guard", {"target": "W"})}
    selected = "增援水车渡"
    if opening == "east_detour":
        quote = session.forecast(FACTION, WAGON, "C", delivery=True, entrance="T-C")
        choices["原车走东口"] = (WAGON, "reroute", {"route": quote["route"]})
        selected = "原车走东口"

    def outcome(branch, events):
        fact, = [e for e in events if e.data.get("order") == "order:1"
                 and e.kind in {"order.delivered", "order.expired"}]
        reserve = branch.view(FACTION)["units"][RESERVE]
        return {"terminal": fact.id, "result": fact.kind, "entrance": fact.data.get("entrance", ""),
                "post": reserve["node"]}

    return compare_tactics(session, "先救粮单还是把二队留作他用", choices, selected, 580, outcome)


def choose_post(session):
    choices = {"转守竹木场": (RESERVE, "guard", {"target": "W"}),
               "转守云门烽口": (RESERVE, "guard", {"target": "T"}), "沿用原部署": None}

    def outcome(branch, events):
        view = branch.view(FACTION)
        reserve = view["units"][RESERVE]
        facts = [e.id for e in events if e.data.get("unit") == RESERVE and e.kind == "road.passed"]
        return {"post": reserve["node"], "stance": reserve["stance"], "route_receipts": facts}

    return compare_tactics(session, "主路有去向后，二队驻哪", choices, "转守竹木场", 370, outcome)


def choose_loaded_grain(session):
    unit = session.view(FACTION)["units"][WAGON]
    assert unit["node"] == "C" and not unit["leg"] and unit["cargo"].get("grain") == 2
    choices = {
        "继续卸给茶市": None,
        "放弃粮单，送一粮救前线": (WAGON, "haul", {
            "source": "C", "target": "F", "resource": "grain", "amount": 1,
            "recipient": GUARD, "already_loaded": True,
        }),
        "放弃粮单，两粮回营": (WAGON, "haul", {
            "source": "C", "target": "M", "resource": "grain", "amount": 2, "already_loaded": True,
        }),
    }

    def outcome(branch, events):
        terminal, = [e for e in events if e.data.get("order") == "order:1"
                     and e.kind in {"order.delivered", "order.cancelled", "order.expired"}]
        supply = [e for e in events if e.kind == "cargo.unload" and e.data.get("unit") == WAGON
                  and e.data.get("resource") == "grain"]
        meals = [e.id for e in events if e.kind == "guard.ration" and e.data.get("unit") == GUARD
                 and any(unload.data.get("recipient") == GUARD
                         and (unload.id in e.data.get("supply_arrivals", ()) or unload.second == e.second)
                         for unload in supply)]
        return {
            "settlement": terminal.kind, "receipt": terminal.id, "meals": meals, "fed": bool(meals),
            "home_grain": sum(e.data["amount"] for e in supply if e.data["node"] == "M"),
            "unload_receipts": [e.id for e in supply],
        }

    row = compare_tactics(session, "原车到茶市后，商单与守军争同一车粮", choices, "继续卸给茶市", 550, outcome)
    assert row["options"]["继续卸给茶市"]["settlement"] == "order.delivered"
    assert row["options"]["放弃粮单，送一粮救前线"]["fed"]
    assert row["options"]["放弃粮单，两粮回营"]["home_grain"] == 2
    return row


def choose_return(session):
    unit = session.view(FACTION)["units"][WAGON]
    origin = unit["leg"]["destination"] if unit["leg"] else unit["node"]
    move_wood = ("unload", {"resource": "wood", "amount": 1}) if origin == "W" else (
        "haul", {"source": origin, "target": "W", "resource": "wood", "amount": 1, "already_loaded": True})
    choices = {"把报酬送回马栈": None, "到下个地点停靠": (WAGON, "hold", {}),
               "送一木到竹木场": (WAGON, *move_wood)}

    def outcome(branch, events):
        unit = branch.view(FACTION)["units"][WAGON]
        unloads = [e for e in events if e.data.get("unit") == WAGON and e.kind == "cargo.unload"
                   and e.data.get("resource") == "wood"]
        return {"wood_received_at": [e.data["node"] for e in unloads], "unload_receipts": [e.id for e in unloads],
                "wood_on_wagon": unit["cargo"].get("wood", 0), "held": unit["held_since"] is not None}

    return compare_tactics(session, "首单实交后安排报酬木", choices, "把报酬送回马栈", 500, outcome)


def observation(row, category, *fields):
    return ChoiceObservation(row.get("lot", row["name"]), row["second"], category,
                             {label: [result[field] for field in fields] for label, result in row["options"].items()})


def crew_choices(session):
    # A forward timber stock can subsequently fund a depot or the ridge works at W.
    tasks = {"接济水车渡": ("haul", dict(source="M", target="F", resource="grain", amount=1,
                                         recipient=GUARD, return_node="M")),
             "把木料运到竹木场": ("haul", dict(source="M", target="W", resource="wood", amount=1)),
             "留营产粮": ("collect", dict(target="M", resource="grain", repeat=True))}
    results = {}
    for label, (action, args) in tasks.items():
        branch = fork(session)
        before = len(branch.game.state.events)
        ticket = order(branch, WORKER, action, **args)
        Competition(branch).advance(430)
        receipt = check_receipt(branch, ticket)
        game = branch.game
        facts = [e.model_dump() for e in game.state.events[before:] if
                 e.data.get("unit") in {GUARD, WORKER} and e.kind in {
                     "haul.delivered", "guard.hungry", "guard.ration", "stock.produced", "cargo.delivered"}]
        results[label] = {"accepted": receipt, "home_grain": game.economy.stock(FACTION, "M", "grain"),
                          "forward_wood": game.economy.stock(FACTION, "W", "wood"),
                          "fed": any(e["kind"] == "guard.ration" and e["data"].get("supply_arrivals")
                                     for e in facts), "events": facts}
    assert results["把木料运到竹木场"]["forward_wood"] > results["接济水车渡"]["forward_wood"], results
    assert results["接济水车渡"]["fed"] and not results["留营产粮"]["fed"], results
    assert results["留营产粮"]["home_grain"] > results["接济水车渡"]["home_grain"]
    chosen = "把木料运到竹木场"
    action, args = tasks[chosen]
    order(session, WORKER, action, **args)
    return {"name": "工队首轮调度", "chosen": chosen, "options": results,
            "second": session.game.state.second}


def build_or_harvest(session):
    game = session.game
    assert game.state.sites["W"].controller == FACTION
    assert game.economy.stock(FACTION, "W", "wood") >= 1
    actions = {"木料运回营地": ("haul", dict(source="W", target="M", resource="wood", amount=1)),
               "建补给前哨": ("depot", {"target": "W"}),
               "留给后续工程并伐木": ("collect", {"target": "W", "resource": "wood"})}
    rows = {}
    for label, (action, args) in actions.items():
        branch = fork(session)
        first = len(branch.game.state.events)
        ticket = order(branch, WORKER, action, **args)
        Competition(branch).advance(315)
        receipt = check_receipt(branch, ticket)
        facts = [e.model_dump() for e in branch.game.state.events[first:] if
                 e.data.get("unit") == WORKER and e.kind in {"depot.built", "stock.produced", "cargo.unload"}]
        assert facts, label
        rows[label] = dict(accepted=receipt, events=facts, depot=branch.game.state.outposts.get("W"),
                           timber=branch.game.economy.stock(FACTION, "W", "wood"),
                           camp_wood=branch.game.economy.stock(FACTION, "M", "wood"))
    assert rows["建补给前哨"]["depot"] == FACTION and not rows["留给后续工程并伐木"]["depot"]
    assert rows["木料运回营地"]["camp_wood"] > rows["建补给前哨"]["camp_wood"]
    assert rows["留给后续工程并伐木"]["timber"] > rows["木料运回营地"]["timber"]
    order(session, WORKER, "depot", target="W")
    return dict(second=game.state.second, name="竹木场已有旗权与实物木料", chosen="建补给前哨", options=rows)


def salvage(directory, package):
    path = directory / "expired.sqlite"
    create_opening(package, "east_detour", path, scoring="valley")
    with closing(Session(Scenario.from_package(package, scoring="valley"), path)) as session:
        session.set_clock(False)
        run = Competition(session)
        run.advance(871 - session.game.state.second)
        game = session.game
        assert game.state.orders["order:1"].state == "expired"
        assert game.state.squads[WAGON].cargo["grain"] == 2 and game.state.squads[GUARD].hungry
        ticket = order(session, WAGON, "haul", source="C", target="F", resource="grain", amount=1,
                       already_loaded=True, recipient=GUARD)
        run.advance(305)
        accepted = check_receipt(session, ticket)
        assert not game.state.squads[GUARD].hungry and game.state.squads[WAGON].cargo["grain"] == 1
        ticket = order(session, WAGON, "move", target="M")
        run.advance(120)
        returned = check_receipt(session, ticket)
        assert game.state.squads[WAGON].node == "M"
        ticket = order(session, WAGON, "unload", resource="grain", amount=1)
        run.advance(65)
        unloaded = check_receipt(session, ticket)
        assert not game.state.squads[WAGON].cargo
        events = [e.model_dump() for e in game.state.events if (e.data.get("unit") in {WAGON, GUARD}
                  and e.kind in {"guard.hungry", "cargo.unload", "guard.ration", "cargo.transfer", "haul.dropped", "cargo.hauled"})
                  or (e.kind == "order.expired" and e.data.get("order") == "order:1")]
    return dict(receipts=[accepted, returned, unloaded], events=events, replay=Replay.read(path).verify())


def verify_opening(directory, opening):
    directory.mkdir(parents=True)
    package = world_path("three_banners_tea_pass")
    save = directory / "run.sqlite"
    create_opening(package, opening, save, scoring="valley")
    with closing(Session(Scenario.from_package(package, scoring="valley"), save)) as session:
        start = session.game.state.second
        speed = session.scenario.seconds_per_wall_second
        end = start + round(600 * speed)
        competition = Competition(session)
        session.set_clock(False)
        decisions = [choose_crossing(session, opening)]
        observations = [observation(decisions[-1], "transport", "result", "entrance", "post")]
        examined_return = False
        # Keep the same reference once chosen. Counterfactual branches never supply the next decision.
        for i, entry in enumerate(session.game.state.fair.schedule.lots):
            at = start + entry.at
            competition.advance(at - session.game.state.second)
            if not examined_return and session.game.state.orders["order:1"].state == "delivered":
                decisions.append(choose_return(session))
                observations.append(observation(decisions[-1], "logistics", "wood_received_at", "wood_on_wagon", "held"))
                examined_return = True
            lot, = [row for row in session.game.fair.view(FACTION)["lots"] if row["at"] == at]
            alternatives = compare_lot(session, lot)
            chosen = next(iter(alternatives))
            order(session, lot["id"], "take_consignment", bid=chosen)
            decisions.append(dict(second=at, lot=lot["id"], trigger=lot["arrival"], name=lot["name"], chosen=chosen, options=alternatives))
            observations.append(observation(decisions[-1], "fair", "balance"))
            if i == 0:
                competition.advance(18)
                decisions.append(crew_choices(session))
                observations.append(observation(decisions[-1], "supply", "home_grain", "forward_wood", "fed"))
            if i == 5:
                decisions.append(choose_post(session))
                observations.append(observation(decisions[-1], "defense", "post", "stance"))
            if i == 10:
                decisions.append(choose_loaded_grain(session))
                observations.append(observation(decisions[-1], "supply", "settlement", "fed", "home_grain"))
            if i == 15:
                competition.advance(2)
                decisions.append(build_or_harvest(session))
                observations.append(observation(decisions[-1], "works", "depot", "timber", "camp_wood"))
        competition.advance(end - session.game.state.second)
        assert session.game.state.second == end and session.game.state.fair.closed
        closed = session.game.event(session.game.state.fair.closed).model_dump()
        delivered, = [e.model_dump() for e in session.game.state.events if
                      e.kind == "order.delivered" and e.data["order"] == "order:1"]
        for row in decisions:
            if "lot" in row:
                job = session.game.state.fair.jobs[row["lot"]]
                assert job.receipt and job.bid == row["chosen"]
                row["reference_settled"] = job.receipt
    replay = Replay.read(save).verify()
    budget = ChoiceBudget(20, 3, 60, 90, ("transport", "supply", "logistics", "defense", "works"))
    evaluation = evaluate_choices(observations, budget, start=start, end=end, speed=speed)
    assert evaluation["passed"], evaluation["findings"]
    return dict(opening=opening, start=start, end=end, seconds_at_normal_speed=600, replay=replay,
                delivery=delivered, close=closed, decisions=decisions, **evaluation)


def verify_desktop(directory: Path) -> list[dict]:
    results = []
    for name, entrance in (("west", "F-C"), ("east", "T-C")):
        trace = json.loads((directory / f"{name}.json").read_text())
        replay = Replay.read(directory / f"{name}.sqlite")
        verified = replay.verify()
        requested = {row["lot"]: row["bid"] for row in trace["orders"]}
        book = replay.saved.fair
        assert len(requested) == len(trace["orders"]) == len(book.jobs) == 20
        for lot, bid in requested.items():
            job = book.jobs[lot]
            event = replay.saved.events[job.receipt - 1]
            assert job.bid == bid and event.kind == "fair.settled" and event.data["lot"] == lot
        delivery, = [e for e in replay.saved.events if e.kind == "order.delivered" and e.data["order"] == "order:1"]
        assert delivery.data["entrance"] == entrance
        assert trace["end"] - trace["start"] >= 720 and 595000 <= trace["elapsed_ms"] <= 660000
        assert trace["close_receipt"] == book.closed and replay.saved.paused
        results.append(dict(opening=name, elapsed_seconds=trace["elapsed_ms"] / 1000,
                            game_seconds=trace["end"] - trace["start"], settled_lots=len(book.jobs),
                            delivery_second=delivery.second, delivery_receipt=delivery.id,
                            entrance=entrance, close_receipt=book.closed, replay=verified))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    task = parser.add_mutually_exclusive_group(required=True)
    task.add_argument("--output", type=Path, help="New directory for simulated reference paths")
    task.add_argument("--desktop", type=Path, help="Directory containing the two real-time desktop traces and saves")
    args = parser.parse_args()
    if args.desktop:
        rows = verify_desktop(args.desktop)
        (args.desktop / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
        print(rows)
        return
    rows = [verify_opening(args.output / name, name) for name in ("west_relief", "east_detour")]
    recovered = salvage(args.output, world_path("three_banners_tea_pass"))
    (args.output / "recovery.json").write_text(json.dumps(recovered, ensure_ascii=False, indent=2) + "\n")
    path = args.output / "report.json"
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
    print([(row["opening"], row["count"], row["longest"], row["widths"]) for row in rows])


if __name__ == "__main__":
    main()

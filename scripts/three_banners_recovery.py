"""Deterministic rivals and counterfactual for the desktop supply-loss scenario."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path

from sim2.bridge.rts.competition import Competition
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command


LAN = "lantern"
WORKER = "lantern:worker:1"
GUARD = "lantern:guard:1"
WAGON = "lantern:wagon:1"
STONE_WORKER = "stone:worker:1"
STONE_GUARD = "stone:guard:1"


def order(
    session: Session, faction: str, action: str, subject: str, *, prefix: str = "recovery", **parameters: object,
) -> None:
    view = session.view(faction)
    obj = view["units"].get(subject, view["permits"].get(subject, {}))
    job = obj.get("replacement") or obj.get("job") or {}
    control = view["control"][faction]
    session.submit(faction, control["kind"], Command(
        command_id=f"{prefix}:{view['world_second']}:{action}:{subject}", action=action, object_id=subject,
        controller_epoch=control["epoch"], if_version=obj.get("version"), replaces=job.get("command_id", ""),
        parameters=parameters,
    ))


def stage_recovery(session: Session) -> None:
    session.set_clock(False)
    order(session, LAN, "guard", GUARD, target="T")
    order(session, LAN, "haul", WORKER, source="L", target="T", resource="wood", amount=1)
    order(session, "stone", "haul", STONE_WORKER, source="S", target="T", resource="wood", amount=1)
    session.advance(301)
    order(session, LAN, "build", WORKER, project="beacon")
    session.advance(9)
    order(session, LAN, "claim", WAGON, order="order:1", route=["L-T", "T-C"], return_node="T")
    session.advance(172)
    opening = session.view(LAN)
    assert opening["nodes"]["T"]["controller"] == LAN and opening["projects"]["beacon"]["state"] == "open"
    assert opening["units"][GUARD]["supply"]["shortage_at"] == 721
    assert opening["orders"]["order:1"]["state"] == "claimed"
    session.set_clock(True)


class RecoveryOpponents(Competition):
    def _run_rules(self, second: int) -> None:
        if self.last_rules == second:
            return
        self.last_rules = second
        if second == 600:
            order(self.session, "stone", "guard", STONE_GUARD, target="T")
            order(self.session, "mabang", "guard", "mabang:guard:1", target="F")
        if second == 648:
            order(self.session, "stone", "haul", STONE_WORKER, source="S", target="T",
                  resource="grain", amount=1, recipient=STONE_GUARD)
        if second == 852:
            order(self.session, "mabang", "set_gate", "F-C", mode="closed")
        if second == 912:
            order(self.session, "stone", "set_gate", "T-C", mode="restricted")
        if second == 1032:
            order(self.session, "mabang", "haul", "mabang:worker:1", source="M", target="F",
                  resource="grain", amount=1, recipient="mabang:guard:1")
        if second == 1068:
            order(self.session, "stone", "haul", "stone:wagon:1", source="S", target="T",
                  resource="grain", amount=1, recipient=STONE_GUARD)
        for permit in self.session.view("stone")["permits"].values():
            if permit["state"] == "offered" and permit["proposed_by"] == LAN:
                order(self.session, "stone", "counter_permit", permit["id"], fee=permit["fee"],
                      units=permit["units"], direction_from=permit["direction_from"], duration=420)


def recovery_evidence(session: Session) -> dict:
    events = session.game.state.events
    hunger = next(event for event in events if event.kind == "guard.hungry" and event.data["unit"] == GUARD)
    retreat = next(event for event in events if event.kind == "guard.retreated" and event.data["unit"] == GUARD)
    late = next(event for event in events if event.kind == "road.waiting" and event.data["unit"] == WORKER
                and event.data["reason"] == "awaiting_recipient")
    returned = next(event for event in events if event.kind == "cargo.unload" and event.data["unit"] == WORKER
                    and event.data["node"] == "L" and event.data["resource"] == "grain" and event.id > late.id)
    rations = next(event for event in events if event.kind == "cargo.load" and event.data["unit"] == GUARD
                   and event.data["node"] == "L" and event.id > returned.id)
    delivered = [event for event in events if event.kind == "order.delivered" and event.data["faction"] == LAN]
    assert [event.data["order"] for event in delivered] == ["order:1", "order:2"]
    assert retreat.data["cause"] == "ordered" and hunger.second < retreat.second < late.second < returned.second
    assert returned.data["amount"] == 1 and rations.second > returned.second
    restoring = next(event for event in events if event.kind == "road.passed" and event.data["unit"] == GUARD
                     and event.data["to"] == "T" and event.id > rations.id)
    payments = [event for event in events if event.kind == "agreement.paid" and event.data["buyer"] == LAN]
    payment, = payments
    counter = next(event for event in events if event.kind == "agreement.countered" and event.data["buyer"] == LAN)
    assert session.view(LAN)["permits"][payment.data["permit"]]["units"] == [WAGON]
    assert session.view(LAN)["permits"][payment.data["permit"]]["direction_from"] == "T"
    passage = session.evidence(LAN, payment.data["passage"])
    assert passage["data"]["order"] == "order:2" and passage["data"]["edge"] == "T-C"
    assert payment.data["fee"] == 1 and payment.id < delivered[1].id
    saved = session.view(LAN)
    manifest = session.evidence(LAN, saved["orders"]["order:2"]["manifest"])
    assert manifest["data"]["paths"] == [["L-T", "T-C"]]
    return {name: {"id": event.id, "second": event.second} for name, event in [
        ("hunger", hunger), ("retreat", retreat), ("missed_resupply", late), ("returned_grain", returned), ("rations", rations),
        ("back_at_beacon", restoring), ("first_delivery", delivered[0]), ("second_delivery", delivered[1]),
        ("counter_offer", counter), ("toll", payment),
    ]}


def without_permit(replay: Replay, target: Path) -> dict:
    offer = next(entry for entry in replay.inputs if entry.action == "commands"
                 and entry.arguments["faction"] == LAN
                 and any(command["action"] == "offer_permit" for command in entry.arguments["commands"]))
    claimed, draft = next((entry, command) for entry in replay.inputs if entry.action == "commands"
                         and entry.arguments["faction"] == LAN for command in entry.arguments["commands"]
                         if command["action"] == "claim" and command["parameters"].get("order") == "order:2")
    replay.fork(offer.second, target, after_input=offer.sequence - 1)
    with closing(Session(replay.scenario, target)) as branch:
        for entry in replay.inputs[offer.sequence:claimed.sequence - 1]:
            assert branch.advance(entry.second - branch.clock()["world_second"]) == entry.second
            if entry.action == "clock":
                branch.set_clock(entry.arguments["paused"])
            else:
                assert entry.action == "commands"
                other = [Command.model_validate(command) for command in entry.arguments["commands"]
                         if command["action"] not in {"offer_permit", "counter_permit", "accept_permit"}]
                if other:
                    branch.submit_many(entry.arguments["faction"], entry.arguments["source"], other)
        assert branch.advance(claimed.second - branch.clock()["world_second"]) == claimed.second
        quote = branch.forecast(LAN, WAGON, "C", delivery=True, entrance="T-C", return_node="")
        assert not quote["reachable"] and quote["reason"] == "permit_required"
        command = Command.model_validate(draft)
        grain = branch.view(LAN)["stocks"]["L"]["grain"]
        branch.submit(LAN, claimed.arguments["source"], command)
        branch.set_clock(False)
        branch.advance(1)
        after = branch.view(LAN)
        refused = after["receipts"][command.command_id]
        assert refused["status"] == "rejected" and refused["reason"] in {
            "no_route_within_deadline", "selected_route_misses_deadline",
        }
        assert after["stocks"]["L"]["grain"] == grain
        assert after["orders"]["order:2"]["state"] == "open"
    return {"quote": quote["reason"], "decision": refused["reason"], "evidence": refused["evidence"],
            "second": refused["second"], "grain_in_camp": grain, "replay": Replay.read(target).verify()}

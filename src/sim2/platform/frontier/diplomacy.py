"""Negotiate temporary agreements backed by the towns' own goods and money."""
from __future__ import annotations

from . import charters
from .decisions import choose, name_of
from .economy import move, need, pay, stock


def agreements(game) -> list[dict]:
    return game.data.setdefault("agreements", [])


def options(game, town: str) -> list[dict]:
    c, d = game.cfg, game.data
    local = d["towns"][town]
    return [
        {"id": f"{kind}/{key}", "kind": kind, "other": key, "name": spec["name"], "duration": spec["duration"],
         "fee": spec["fee"], "goods": spec["goods"], "return_fee": spec["return_fee"], "return_goods": spec["return_goods"],
         "neighbor": neighbor["name"], "payable": town_can_offer(neighbor, spec["return_fee"], spec["return_goods"])}
        for key, neighbor in d["towns"].items() if key != town
        if not (local.get("settlement") or neighbor.get("settlement")) or charters.road_between(game, town, key)
        for kind, spec in c.get("treaties", {}).items()
        if not any(row["status"] == "active" and row["kind"] == kind and {town, key} == set(row["towns"])
                   for row in agreements(game))
        and (local["guard"] <= d["turn"] or spec["fee"] == 0 or neighbor.get("road_until", 0) > d["turn"])
    ]


def funded(account: dict, fee: int, goods: dict) -> bool:
    return account["cash"] >= fee and all(stock(account, item) >= count for item, count in goods.items())


def town_can_offer(town: dict, fee: int, goods: dict) -> bool:
    return funded(town, fee, goods) and (
        not town.get("settlement") or not goods.get("grain")
        or stock(town, "grain") - goods["grain"] >= town["households"] * 3)


def negotiate(game, town_key: str, actor: str, payer: dict, target: str) -> None:
    d = game.data
    option = next((row for row in options(game, town_key) if row["id"] == target), None)
    need(option is not None, "这项条约已生效或已经错过。")
    key = option["other"]
    other = d["towns"][key]
    covered = town_can_offer(payer, option["fee"], option["goods"]) if payer is d["towns"][town_key] else (
        funded(payer, option["fee"], option["goods"]))
    need(covered, "投送的粮和工钱不足。聚落镇库须留足本季口粮。")
    need(option["payable"], "对方镇库目前拿不出约定的资源。")
    leader = other["leader"]
    choice, reason = choose(game, "agent_decision", leader, "negotiate_route_treaty", ["accept", "decline"], {
        "partner": d["towns"][town_key]["name"], "town": other["name"], "own_cash": other["cash"],
        "own_grain": stock(other, "grain"), "households": other["households"],
        "full_season_food": other["households"] * 3, "crop_labor_cost": min(6, other["households"]),
        "own_road_status": "restricted" if other.get("road_until", 0) > d["turn"] else "open", "proposal": option,
        "risk": "粮储不足时要为过冬留下粮食，但开放商路可能带来供应。",
    })
    if choice == "decline":
        game.emit("treaty_declined", f'{name_of(game, leader)}没有接受「{option["name"]}」。{reason}',
                  actor=leader, role="agent_decision", town=key)
        return
    scout = d["actors"][game.cfg["roles"]["scout"]]
    pay(payer, scout, option["fee"])
    pay(other, scout, option["return_fee"])
    for item, amount in option["goods"].items():
        move(payer, other, item, amount)
    for item, amount in option["return_goods"].items():
        move(other, d["towns"][town_key], item, amount)
    until = d["turn"] + option["duration"]
    for town in (other, d["towns"][town_key]):
        town["guard"] = max(town["guard"], until)
        town["road_until"] = d["turn"]
        town["labor"].append("guard")
    row = {"id": f'treaty-{d["turn"]}-{len(agreements(game))}', "name": option["name"], "kind": option["kind"],
           "towns": [town_key, key], "status": "active", "opened": d["turn"], "until": until, "shipments": 0}
    agreements(game).append(row)
    game.emit("treaty_accepted", f'两镇签署「{row["name"]}」，承诺开放道路至第 {until} 班。',
              actor=leader, role="agent_decision", treaty=row["id"], town=key)


def record_receipt(game, origin: str, destination: str) -> None:
    for row in agreements(game):
        if row["status"] == "active" and {origin, destination} == set(row["towns"]):
            row["shipments"] += 1


def advance(game) -> None:
    d = game.data
    for row in agreements(game):
        if row["status"] == "active" and row["until"] <= d["turn"]:
            row["status"] = "fulfilled" if row["shipments"] else "expired"
            game.emit("treaty_closed", f'「{row["name"]}」到期，期内签收 {row["shipments"]} 趟。',
                      treaty=row["id"], delivered=row["shipments"])
    d["agreements"] = [row for row in agreements(game) if row["status"] == "active" or row["until"] + 36 > d["turn"]]


def npc_council(game) -> None:
    d = game.data
    for key, town in d["towns"].items():
        if town["guard"] > d["turn"] or town.get("road_until", 0) > d["turn"]:
            continue
        leader = town["leader"]
        offers = {row["id"]: row for row in options(game, key) if row["payable"]
                  and town_can_offer(town, row["fee"], row["goods"])}
        pressure = stock(town, "grain") < town["households"] * 2
        if offers or pressure:
            choices = [*offers, *(["restrict_freight"] if pressure else []), "wait"]
            choice, _ = choose(game, "agent_decision", leader, "road_policy", choices, {
                "town": town["name"], "grain": stock(town, "grain"), "cash": town["cash"],
                "households": town["households"], "negotiable": offers,
                "restrict_freight": "至多三班，仅调整贸易货车通行，会阻挡进口。",
            })
            if choice in offers:
                negotiate(game, key, leader, town, choice)
                return
            if choice == "restrict_freight":
                town["road_until"] = d["turn"] + 3
                game.emit("road_restricted", f'{town["name"]}暂缩紧货车通行，至第 {town["road_until"]} 班。',
                          actor=leader, role="agent_decision", town=key)
                return

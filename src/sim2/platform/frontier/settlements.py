"""Fund frontier markets, connect them to the network, and run settlement seasons."""
from __future__ import annotations

from math import dist

from .decisions import choose, request_decision, short_text
from .economy import give, move, pay, quote, stock, take, trade


def rules(game) -> dict:
    return game.cfg.get("regional", {}).get("settlements", {})


def profile(game, parent: str, site: str, town: dict, *, authored: bool) -> dict:
    region = game.data["regions"][site]
    options = rules(game)["specialties"][region["biome"]]
    suppliers = game.cfg["supplies"]
    markets = [shop for shop in game.data["shops"].values() if shop["town"] == parent]
    bids = {item: sum(quote(shop, item, suppliers)[1] for shop in markets) for item in options}
    options = ([item for item in options if bids[item]]
               or [item for item in options if any(item in shop["demand"] for shop in markets)] or options)
    fallback = {
        "item": max(options, key=bids.get),
        "resident": town["name"] + "执事",
        "road": region["name"] + "商路",
    }
    if not authored or not game.providers.get("god"):
        return fallback

    resident_names = {person["name"] for person in game.people.values()}
    road_names = {road["name"] for source in (game.cfg["regional"]["roads"], game.data.get("local_roads", {}))
                  for road in source.values()}

    def valid(answer: dict) -> dict | None:
        item = answer.get("item")
        resident = short_text(answer.get("resident"), 16)
        road = short_text(answer.get("road"), 24)
        if item in options and resident and road and resident not in resident_names and road not in road_names:
            return {"item": item, "resident": resident, "road": road}
        return None

    facts = {
        "settlement": town["name"], "households": town["households"], "grain": stock(town, "grain"),
        "parent": game.data["towns"][parent]["name"], "terrain": region["description"],
        "specialties": {item: {"name": suppliers[item]["name"], "open_demand_at_parent": bids[item]}
                        for item in options},
        "instruction": "给新任执事取姓名、给道路取名，按母镇的实际收购选择一种特产。"
                       "执事是新迁入的独立居民，不能取现有居民的名字。"
                       "仅返回一个 JSON 对象，顶层必须是 item、resident、road 三个字段，item 使用给出的货号。",
        "nearby_residents": [name for name in sorted(resident_names)[:12]],
        "nearby_roads": [name for name in sorted(road_names)[:12]],
        "response_example": {**fallback, "resident": "郁舟", "road": "沿溪驿道"},
    }
    steward = game.cfg["roles"]["steward"]
    proposal = request_decision(game, "god", steward, "settlement_market", facts, valid)
    if proposal is None and game.audit[-1][-2] == "invalid":
        proposal = request_decision(game, "god", steward, "settlement_market_repair", {
            **facts, "repair": "上次缺了正确字段。复制 response_example 的键，填入本场景的三个字符串。",
        }, valid)
    return proposal or fallback


def connect(game, key: str, parent: str, site: str, *, authored: bool) -> None:
    config = rules(game)
    if not config:
        return
    data = game.data
    town = data["towns"][key]
    if town.get("settlement"):
        return
    details = profile(game, parent, site, town, authored=authored)
    leader = "resident-" + key
    route = "road-" + key
    item = details["item"]
    person = {
        "name": details["resident"], "role": "聚落执事",
        "ultimate_goal": f'让{town["name"]}家家有口粮和住处，把{game.cfg["supplies"][item]["name"]}运到{data["towns"][parent]["name"]}换回所需。',
        "initial_state": {"location_id": key},
    }
    game.people[leader] = person
    data.setdefault("local_people", {})[leader] = person
    market = {"town": key, "stock": {}, "cash": 0, "demand": {
        key: count for key, count in config["imports"].items() if key != item
    }}
    capital = min(town["cash"], config["capital"]) if authored else min(town["cash"] // 2, config["capital"])
    pay(town, market, capital)
    data["shops"][leader] = market
    data.setdefault("local_roads", {})[route] = {"name": details["road"], "towns": [parent, key]}
    town["leader"] = leader
    town["settlement"] = {"parent": parent, "site": site, "market": leader, "road": route, "item": item,
                          "imports": 0, "exports": 0, "produced": 0}
    game.emit("settlement_market", f'{details["resident"]}在{town["name"]}开设市集，'
              f'{details["road"]}接通{data["towns"][parent]["name"]}，柜台备有 {capital} 金采购款。',
              actor=leader, role="god" if authored else "", town=key, region=site, road=route, market=leader)


def connect_legacy(game) -> None:
    if not rules(game):
        return
    data, authored = game.data, game.cfg["towns"]
    for key, town in data["towns"].items():
        if key in authored or town.get("settlement"):
            continue
        site = key.removeprefix("camp-")
        if site not in data["regions"] or data["regions"][site]["town"] != key:
            continue
        saved = next((row["town"] for row in reversed(data["issues"]) if row["region"] == site), "")
        original = saved or game.cfg["initial_regions"].get(site, {}).get("town")
        parent = original if original in data["towns"] and original != key else min(
            authored, key=lambda candidate: dist(town["point"], data["towns"][candidate]["point"]))
        connect(game, key, parent, site, authored=False)


def feed_from_market(game, key: str, town: dict) -> None:
    district = town.get("settlement")
    if not district:
        return
    market = game.data["shops"][district["market"]]
    price = game.cfg["supplies"]["grain"]["price"]
    target = town["households"] * 3 + 2
    units = min(target - stock(town, "grain"), stock(market, "grain"), town["cash"] // price)
    if units > 0:
        trade(town, market, "grain", units, price, sell=False)
        game.emit("settlement_rations", f'{town["name"]}镇库向柜台实付 {units * price} 金，买入 {units} 袋口粮。',
                  actor=town["leader"], town=key, road=district["road"], goods={"grain": units}, paid=units * price)


def invitation_requirements(game, town: dict) -> dict:
    district = town["settlement"]
    parent = game.data["towns"][district["parent"]]
    return {"housing": town["households"] < town["homes"], "trade": bool(district.get("linked")),
            "grain": stock(town, "grain") >= (town["households"] + 1) * 3,
            "parent": parent["households"] > 6 and stock(parent, "grain") >= parent["households"] * 3 + 2}


def season(game, key: str, town: dict) -> None:
    district = town.get("settlement")
    if not district:
        return
    cfg = rules(game)
    market = game.data["shops"][district["market"]]
    surplus = min(cfg["dividend"], max(0, market["cash"] - cfg["capital"]))
    if surplus:
        pay(market, town, surplus)
        game.emit("settlement_dividend", f'{town["name"]}的市集留足采购金后转给镇库 {surplus} 金。',
                  actor=town["leader"], town=key, road=district["road"], paid=surplus)
    item = district["item"]
    grain_above_reserve = stock(town, "grain") - town["households"] * 3
    qty = min(town["households"] + 1, cfg["lot"], cfg["stock_limit"] - stock(market, item))
    if item == "grain":
        qty = min(qty, grain_above_reserve)
    can_produce = qty > 0 and grain_above_reserve >= 1 and not town["short"]
    parent = game.data["towns"][district["parent"]] if all(invitation_requirements(game, town).values()) else None
    options = [*(["invite"] if parent else []), *(["produce"] if can_produce else []), "reserve"]
    choice = "reserve"
    if len(options) > 1:
        choice, _ = choose(game, "agent_decision", town["leader"], "settlement_season", options, {
            "town": town["name"], "households": town["households"], "homes": town["homes"],
            "food": stock(town, "grain"), "cash": town["cash"], "trade_imports": district["imports"],
            "trade_exports": district["exports"], "market": market["stock"], "market_cash": market["cash"],
            "produce": {"item": game.cfg["supplies"][item]["name"], "quantity": qty, "grain_cost": int(item != "grain")},
            "invite": "从母镇迁入一户，搬两粮，当前两镇均有余粮" if parent else "条件未齐",
        })
    if choice == "produce":
        if item == "grain":
            move(town, market, item, qty)
        else:
            take(town, {"grain": 1})
            give(market, {item: qty}, game.cfg["supplies"], game.data["turn"])
        district["produced"] += qty
        game.emit("settlement_output", f'{town["name"]}的市集备妥{game.describe({item: qty})}。',
                  actor=town["leader"], role="agent_decision", town=key, road=district["road"], goods={item: qty})
    elif choice == "invite":
        parent["households"] -= 1
        town["households"] += 1
        move(parent, town, "grain", 2)
        game.emit("settlement_recruit", f'一户从{parent["name"]}迁到{town["name"]}，带来两袋行粮。',
                  actor=town["leader"], role="agent_decision", town=key, road=district["road"], goods={"grain": 2})


def record_delivery(game, trip: dict) -> None:
    for endpoint, side in (("origin", "exports"), ("destination", "imports")):
        key = trip[endpoint]
        town = game.data["towns"][key]
        district = town.get("settlement")
        if not district:
            continue
        district[side] += 1
        if district.get("linked") or not (district["imports"] and district["exports"]):
            continue
        district["linked"] = game.data["turn"]
        road = district["road"]
        game.emit("settlement_linked", f'{town["name"]}已完成进出两趟货运，正式汇入沿线市集。',
                  actor=town["leader"], town=key, road=road, freight=trip["id"])
        focus, _ = choose(game, "story", town["leader"], "settlement_chronicle", ["trade", "people"], {
            "settlement": town["name"], "households": town["households"], "road": road,
            "imports": district["imports"], "exports": district["exports"], "last_item": trip["item_name"],
            "last_units": trip["delivered"],
        })
        line = (f'{town["name"]}的货簿第一次同时记下了进货和发货的签收。' if focus == "trade"
                else f'{town["name"]}的 {town["households"]} 户人已能沿商路进货和出货。')
        game.emit("settlement_chronicle", line, actor=town["leader"], role="story", town=key, road=road,
                  freight=trip["id"], focus=focus)


def view(game) -> dict:
    result = {}
    for key, town in game.data["towns"].items():
        if district := town.get("settlement"):
            result[key] = {**district, "leader": game.people[town["leader"]]["name"],
                           "buyer_budget": game.data["shops"][district["market"]]["cash"],
                           "invitation": invitation_requirements(game, town)}
    return result

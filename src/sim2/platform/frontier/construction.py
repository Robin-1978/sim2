"""Turn approved development into paid work and reserve the deliveries."""
from __future__ import annotations

from . import basic_stock, charters, freight
from .decisions import choose, merchant_resident, name_of
from .economy import expire, give, make, move, pay, stock, take, trade


def missing(town: dict, plan: dict, spec: dict) -> dict:
    return {item: gap for item, count in spec["inputs"].items()
            if (gap := count - stock(town, item) - stock(plan, item)) > 0}


def start(game, town_id: str, project: str, site: str) -> None:
    town = game.data["towns"][town_id]
    spec = game.cfg["projects"][project]
    plan = {"site": site, "project": project, "stock": {}, "opened": game.data["turn"]}
    town["construction"] = plan
    gap = missing(town, plan, spec)
    strategies = ["workshop", "market"] if any(item in game.data["recipes"] for item in spec["inputs"]) else ["market"]
    plan["priority"], reason = choose(game, "god", town["leader"], "design_construction_supply", strategies, {
        "town": town["name"], "site": game.data["regions"][site]["name"], "remaining_materials": gap,
        "public_cash": town["cash"], "construction_cost": spec["cost"],
        "recipes": {item: game.data["recipes"][item] for item in spec["inputs"] if item in game.data["recipes"]},
    })
    game.emit("construction_plan", f'{town["name"]}设立工程料场。优先{"雇当地工匠" if plan["priority"] == "workshop" else "采购现货"}。{reason}',
              actor=town["leader"], role="god", town=town_id, region=site, project=project, missing=gap)


def cash_floor(game, town: dict) -> int:
    plan = town.get("construction")
    if not plan:
        return 0
    return game.cfg["projects"][plan["project"]]["cost"] + game.cfg["construction"]["reserve"]


def shops_with_stock(game, town_id: str, item: str):
    roads = {frozenset(spec["towns"]): key for key, spec in charters.roads(game).items()}
    for seller, shop in game.data["shops"].items():
        remote = shop["town"] != town_id
        road = roads.get(frozenset((shop["town"], town_id)))
        if stock(shop, item) and (not remote or road and
                                  game.data["towns"][shop["town"]].get("road_until", 0) <= game.data["turn"]):
            yield seller, shop, road


def assignments(game, town_id: str, town: dict, plan: dict, gap: dict) -> dict:
    data, cfg = game.data, game.cfg
    budget = town["cash"] - cash_floor(game, town)
    if basic_stock.rules(game):
        # Work down the material gap as cash comes in. The full project cost
        # still has to be available at final settlement.
        budget += cfg["projects"][plan["project"]]["cost"] // 2
    work, buys = {}, {}
    for item, count in gap.items():
        recipe = data["recipes"].get(item)
        maker = recipe and recipe["maker"]
        if recipe and data["shops"][maker]["town"] == town_id and recipe["wage"] <= budget:
            shortages = {}
            for raw, units in recipe["inputs"].items():
                protected = town["households"] * 3 if raw == "grain" else 0
                have = max(0, stock(town, raw) - protected)
                if have < units:
                    shortages[raw] = units - have
            if not shortages:
                work[f"make/{item}"] = {"item": item, "kind": "make", "worker": maker,
                                        "inputs": recipe["inputs"], "units": recipe["yield"], "net_pay": recipe["wage"]}
            for raw, units in shortages.items():
                market_orders(game, town_id, buys, raw, units, budget - recipe["wage"], "input")
        market_orders(game, town_id, buys, item, count, budget, "buy")
    return {**work, **buys} if plan["priority"] == "workshop" else {**buys, **work}


def market_orders(game, town_id: str, options: dict, item: str, count: int, budget: int, kind: str) -> None:
    price = game.cfg["supplies"][item]["price"]
    for seller, shop, road in shops_with_stock(game, town_id, item):
        path = freight.travel_quote(game, None, shop["town"], town_id, road, None) if road else {"fee": 0, "turns": 0}
        units = min(count, stock(shop, item), (budget - path["fee"]) // price)
        if units > 0:
            options.setdefault(f"{kind}/{seller}/{item}", {
                "kind": kind, "item": item, "units": units, "worker": seller, "paid": units * price,
                "fee": path["fee"], "turns": path["turns"], "price": price})


def receive(game, town_id: str, town: dict, plan: dict) -> None:
    shipment = plan.get("delivery")
    if not shipment or shipment["due"] > game.data["turn"]:
        return
    item = shipment["item"]
    units = stock(shipment, item)
    if units:
        move(shipment, town if shipment["kind"] == "input" else plan, item, units)
        game.emit("construction_delivery", f'{town["name"]}签收工程货物{game.describe({item: units})}。',
                  actor=town["leader"], town=town_id, region=plan["site"], goods={item: units})
    else:
        game.emit("construction_spoiled", f'{town["name"]}的工程货物在途中失效，需要重新备料。',
                  actor=town["leader"], town=town_id, region=plan["site"])
    plan.pop("delivery")


def advance(game) -> None:
    from .world import build, can_settle, found

    d, c = game.data, game.cfg
    for town_id, town in list(d["towns"].items()):
        plan = town.get("construction")
        if not plan:
            continue
        expire(plan, d["turn"])
        if shipment := plan.get("delivery"):
            expire(shipment, d["turn"])
        receive(game, town_id, town, plan)
        key, site = plan["project"], plan["site"]
        region = d["regions"].get(site)
        active = region and region["town"] == town_id and (key == "outpost") == bool(region["camp"])
        if not active:
            if "delivery" in plan:
                continue
            for item, units in plan["stock"].items():
                if units:
                    move(plan, town, item, units)
            town.pop("construction")
            continue
        spec = c["projects"][key]
        for item, units in spec["inputs"].items():
            count = min(stock(town, item), units - stock(plan, item))
            if count:
                move(town, plan, item, count)
        gap = missing(town, plan, spec)
        plan["missing"] = gap
        plan["funding_gap"] = max(0, cash_floor(game, town) - town["cash"])
        if "delivery" in plan:
            continue
        if not gap:
            if town["cash"] < cash_floor(game, town) or (key == "outpost" and not can_settle(town, spec)):
                continue
            for item, units in plan["stock"].items():
                move(plan, town, item, units)
            town.pop("construction")
            if key == "outpost":
                found(game, town, town, site, town["leader"])
            else:
                build(game, town, town, key, site, town["leader"])
            focus, _ = choose(game, "story", town["leader"], "construction_outcome", ["workers", "travelers"], {
                "project": spec["name"], "site": region["name"], "town": town["name"], "materials_used": spec["inputs"],
                "cash_spent": spec["cost"], "settlement": f"camp-{site}" if key == "outpost" else None})
            line = (f'{town["name"]}的工程订单已结清，「{region["name"]}」的{spec["name"]}已完工。' if focus == "workers"
                    else f'「{region["name"]}」{spec["name"]}已完工，接下来可以从地图查看新驻地的道路。')
            game.emit("construction_complete", line, actor=town["leader"], role="story", town=town_id, region=site, project=key)
            continue
        if d["turn"] % c["construction"]["work_every"]:
            continue
        options = assignments(game, town_id, town, plan, gap)
        if not options:
            continue
        projects_by_worker = {}
        for option, detail in options.items():
            projects_by_worker.setdefault(detail["worker"], {})[option] = detail
        for vendor, offered in projects_by_worker.items():
            actor = merchant_resident(game, vendor)
            choice, _ = choose(game, "agent_decision", actor, "construction_job", [*offered, "wait"], {
                "town": town["name"], "project": spec["name"], "missing": gap, "jobs": offered,
                "business_cash": d["shops"][vendor]["cash"], "payment_secured": True,
            }, on_failure=next(iter(offered)))
            if choice in offered:
                fulfill(game, town_id, town, plan, vendor, offered[choice])
                break


def fulfill(game, town_id: str, town: dict, plan: dict, vendor: str, order: dict) -> None:
    data, cfg = game.data, game.cfg
    item, units = order["item"], order["units"]
    actor = merchant_resident(game, vendor)
    shop = data["shops"][vendor]
    if order["kind"] == "make":
        make(town, shop, item, data["recipes"][item], cfg["supplies"], data["turn"])
        paid = order["net_pay"]
        game.mark_frontier_use(item=item)
    else:
        receiving = town
        if order["turns"]:
            receiving = plan["delivery"] = {**order, "stock": {}, "due": data["turn"] + order["turns"]}
            # The town pays for real freight. The seller no longer owns the purchased goods.
            pay(town, data["actors"][cfg["roles"]["scout"]], order["fee"])
        # Payment and inventory have distinct recipients for a shipment.
        trade(town, shop, item, units, order["price"], sell=False)
        if receiving is not town:
            move(town, receiving, item, units)
        paid = order["paid"]
    if order["kind"] != "input" and not order.get("turns"):
        required = cfg["projects"][plan["project"]]["inputs"][item] - stock(plan, item)
        move(town, plan, item, min(required, units))
    game.emit("construction_work", f'{name_of(game, actor)}因{town["name"]}工程订单实收 {paid} 金，'
              f'{"发运" if order.get("turns") else "交付"}{game.describe({item: units})}。',
              actor=actor, role="agent_decision", town=town_id, region=plan["site"], goods={item: units},
              paid=paid, work=order["kind"], due=data["turn"] + order.get("turns", 0), merchant=vendor,
              project=plan["project"])


def extract(game) -> None:
    data, cfg = game.data, game.cfg
    commerce = cfg.get("commerce", {})
    if not commerce or data["turn"] < commerce["from_turn"]:
        return
    for vendor, production in commerce.get("extraction", {}).items():
        shop = data["shops"][vendor]
        orders = {}
        for town_id, town in data["towns"].items():
            if plan := town.get("construction"):
                needed = missing(town, plan, cfg["projects"][plan["project"]])
                for item in needed:
                    recipe = data["recipes"].get(item)
                    if recipe and data["shops"][recipe["maker"]]["town"] == town_id:
                        needed = {**recipe["inputs"], **needed}
                for item, units in production.items():
                    if needed.get(item) and stock(shop, item) < units:
                        orders[item] = {"quantity": units - stock(shop, item), "food": 1,
                                        "buyer": town["name"], "unit_price": cfg["supplies"][item]["price"]}
        if not orders or not stock(shop, "grain"):
            continue
        actor = merchant_resident(game, vendor)
        item, _ = choose(game, "agent_decision", actor, "reserve_materials_for_orders", [*orders, "wait"], {
            "market_cash": shop["cash"], "current_food": stock(shop, "grain"), "lots": orders,
            "payment": "买方在采购时按现货成交；本班消耗一粮，不扣买方金币。"})
        if item in orders:
            goods = {item: orders[item]["quantity"]}
            take(shop, {"grain": 1})
            give(shop, goods, cfg["supplies"], data["turn"])
            game.emit("regional_production", f'{name_of(game, actor)}用一粮安排采集，备妥{game.describe(goods)}待售。',
                      actor=actor, role="agent_decision", town=shop["town"], merchant=vendor, goods=goods)

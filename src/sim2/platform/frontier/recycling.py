"""Standing buyback for renewable goods and salvage, with explicit coin issuance."""
from __future__ import annotations

from . import freight
from .decisions import merchant_resident, name_of
from .economy import expire, give, move, need, pay, stock, take


def salvage_material(game, item: str, fallback: str) -> str:
    inputs = game.data["recipes"].get(item, {}).get("inputs", {})
    supplies = game.cfg["supplies"]
    durable = [key for key in inputs if key in supplies and not supplies[key].get("spoil")]
    return max(durable, key=lambda key: supplies[key]["price"], default=fallback)


def weapon_terms(game, actor: dict, item: str, fallback: str) -> dict:
    gear = game.data["gear"][item]
    material = salvage_material(game, item, fallback)
    condition = actor.get("conditions", {}).get(item, gear["durability"])
    price = max(1, game.cfg["supplies"][material]["price"] * condition // (2 * gear["durability"]))
    return {"price": price, "salvage": material}


def supply_buyback(game, item: str) -> int:
    policy = game.cfg["recycling"]
    price = game.cfg["supplies"][item]["price"]
    return max(1, price * policy["buyback_percent"] // 100, policy.get("hunt_prices", {}).get(item, 0))


def haul_value(game, goods: dict) -> int | None:
    if game.cfg.get("recycling"):
        return sum(supply_buyback(game, item) * units for item, units in goods.items())
    return None


def quote(game, actor: dict, item: str) -> dict | None:
    policy = game.cfg.get("recycling")
    if not policy or stock(actor, item) <= 0:
        return None
    if item in game.data["gear"]:
        return {**weapon_terms(game, actor, item, policy["starter_material"]), "units": 1}
    if item in game.cfg["supplies"]:
        return {"price": supply_buyback(game, item), "units": stock(actor, item)}
    return None


def stockroom(game, town: str) -> dict:
    return game.data.setdefault("recycling", {}).setdefault(town, {"stock": {}, "issued": 0})


def station_name(game, town: str) -> str:
    return f'{game.data["towns"][town]["name"]}回收站'


def workshop_stock(game, town: str) -> dict:
    return game.data.get("recycling", {}).get(town, {}).get("clearance", {"stock": {}})


def workshop_prices(game, item: str, policy: dict) -> tuple[int, int]:
    supplies = game.cfg["supplies"]
    gear = game.data["gear"].get(item)
    retail = (gear or supplies[item])["price"]
    recipe = game.data["recipes"][item]
    cost = recipe["wage"] + sum(supplies[key]["price"] * count for key, count in recipe["inputs"].items())
    terms = game.cfg["recycling"]
    if gear:
        fallback = game.cfg.get("gear_buyback", {}).get("starter_material", terms["starter_material"])
        buyback = max(weapon_terms(game, {}, item, fallback)["price"],
                      weapon_terms(game, {}, item, terms["starter_material"])["price"])
    else:
        buyback = supply_buyback(game, item)
    salvage_value = supplies[salvage_material(game, item, terms["starter_material"])]["price"]
    paid = min(retail * terms["buyback_percent"] // 100, (cost - 1) // recipe["yield"] - salvage_value)
    price = max(paid + 1, buyback + 1, retail * policy["resale_percent"] // 100)
    return paid, price


def workshop_offers(game, town: str) -> dict:
    policy = game.cfg.get("recycling", {}).get("workshops")
    if not policy:
        return {}
    return {item: {"units": units, "price": workshop_prices(game, item, policy)[1]}
            for item, units in workshop_stock(game, town)["stock"].items() if units}


def merchant_receipt(game, vendor: str, room: dict, item: str, units: int, paid: int, *, kind: str) -> None:
    shop = game.data["shops"][vendor]
    shop["cash"] += paid
    room["issued"] += paid
    actor = merchant_resident(game, vendor)
    game.emit(kind, f'{name_of(game, actor)}向回收站交付{game.describe({item: units})}，实收 {paid} 金。',
              actor=actor, town=shop["town"], merchant=vendor, goods={item: units}, issued=paid)


def clear_workshops(game) -> None:
    policy = game.cfg.get("recycling", {}).get("workshops")
    if not policy or game.data["turn"] % policy["every"]:
        return
    turn = game.data["turn"]
    for town, room in game.data.get("recycling", {}).items():
        shelf = workshop_stock(game, town)
        since = shelf.get("since", {})
        for item, stocked in list(since.items()):
            if turn - stocked >= policy["salvage_after"]:
                material = salvage_material(game, item, game.cfg["recycling"]["starter_material"])
                take(shelf, {item: 1})
                since.pop(item)
                give(room, {material: 1}, game.cfg["supplies"], turn)
                game.emit("clearance_salvage", f'回收站拆解滞留的{game.describe({item: 1})}，'
                          f'收回{game.describe({material: 1})}。', town=town, goods={material: 1})
    gear, recipes = game.data["gear"], game.data["recipes"]
    for vendor, shop in game.data["shops"].items():
        if shop["cash"] >= policy["cash_floor"]:
            continue
        town = shop["town"]
        shelf = workshop_stock(game, town)
        candidates = []
        for item, units in shop["stock"].items():
            if (units <= 1 or stock(shelf, item) or recipes.get(item, {}).get("maker") != vendor
                    or item not in gear and item not in policy["accessories"]):
                continue
            paid, price = workshop_prices(game, item, policy)
            if paid > 0 and price < (gear.get(item) or game.cfg["supplies"][item])["price"]:
                candidates.append((paid, item))
        if candidates:
            paid, item = max(candidates)
            room = stockroom(game, town)
            shelf = room.setdefault("clearance", {"stock": {}})
            move(shop, shelf, item, 1)
            shelf.setdefault("since", {})[item] = turn
            merchant_receipt(game, vendor, room, item, 1, paid, kind="workshop_clearance")


def buy_merchant_surplus(game) -> None:
    rules = game.cfg.get("recycling", {})
    policy = rules.get("staples")
    if not policy or game.data["turn"] < policy["from_turn"] or game.data["turn"] % rules["market_every"]:
        return
    for vendor, shop in game.data["shops"].items():
        if shop["cash"] >= policy["cash_floor"]:
            continue
        room = game.data.get("recycling", {}).get(shop["town"], {"stock": {}})
        offers = []
        for item, reserve in policy["reserves"].items():
            keep = max(reserve, shop["demand"].get(item, 0))
            units = min(stock(shop, item) - keep, rules["lot"], policy["shelf_limit"] - stock(room, item))
            if units > 0:
                price = supply_buyback(game, item)
                offers.append((units * price, item, units))
        if offers:
            paid, item, units = max(offers)
            room = stockroom(game, shop["town"])
            move(shop, room, item, units)
            merchant_receipt(game, vendor, room, item, units, paid, kind="merchant_surplus")


def household_food(game, town: str, need_units: int) -> int:
    policy = game.cfg.get("recycling", {}).get("staples")
    room = game.data.get("recycling", {}).get(town)
    if not policy or not room:
        return 0
    meals = {}
    for item in policy["household_food"]:
        units = min(stock(room, item), need_units)
        if units:
            meals[item] = units
            need_units -= units
    if meals:
        take(room, meals)
        game.emit("recycling_household_food", f'{game.data["towns"][town]["name"]}居民领用回收站口粮，'
                  f'本季用掉{game.describe(meals)}。', town=town, goods=meals)
    return sum(meals.values())


def sell_inputs(game, vendor: str, item: str, required: int) -> None:
    shop = game.data["shops"][vendor]
    town = shop["town"]
    room = game.data.get("recycling", {}).get(town)
    if not room or required <= 0 or not stock(room, item):
        return
    price = game.cfg["supplies"][item]["price"]
    units = min(required, stock(room, item), shop["cash"] // price)
    if units:
        pay(shop, game.data["towns"][town], units * price)
        move(room, shop, item, units)
        game.emit("recycling_market", f'{name_of(game, merchant_resident(game, vendor))}从回收站进货，'
                  f'实付 {units * price} 金，取得{game.describe({item: units})}。',
                  actor=merchant_resident(game, vendor), town=town, merchant=vendor,
                  goods={item: units}, paid=units * price)


def view(game, actor: dict) -> dict | None:
    policy = game.cfg.get("recycling")
    if not policy:
        return None
    town = actor["town"]
    room = game.data.get("recycling", {}).get(town, {})
    return {
        "name": station_name(game, town),
        "quotes": {item: offer for item in actor["stock"] if (offer := quote(game, actor, item))},
        "offers": {item: {"units": units, "price": game.cfg["supplies"][item]["price"]}
                   for item, units in room.get("stock", {}).items() if units},
        "clearance": workshop_offers(game, town),
    }


def accept(game, actor: dict, item: str, quantity: int, *, resident: str = "") -> None:
    offer = quote(game, actor, item)
    need(not actor["region"] and offer and 1 <= quantity <= offer["units"], "请在镇上交出行囊里的物品。")
    room = stockroom(game, actor["town"])
    if material := offer.get("salvage"):
        take(actor, {item: quantity})
        give(room, {material: quantity}, game.cfg["supplies"], game.data["turn"])
        actor.get("conditions", {}).pop(item, None)
    else:
        move(actor, room, item, quantity)
    amount = offer["price"] * quantity
    actor["cash"] += amount
    room["issued"] += amount
    who = name_of(game, resident) if resident else "你"
    receipt = f'{who}交给回收站{game.describe({item: quantity})}，实收 {amount} 金。'
    if not resident:
        actor["last_move"] = receipt
        game.record_opening_sale(item, quantity, offer["price"], station_name(game, actor["town"]))
    game.emit("recycling_sale", receipt,
              actor=resident or game.player, role="agent_decision" if resident else "", town=actor["town"],
              goods={item: quantity}, materials={material: quantity} if material else {}, issued=amount)


def buy(game, item: str, quantity: int) -> None:
    game.town_only()
    actor = game.actor
    town = actor["town"]
    room = game.data.get("recycling", {}).get(town, {"stock": {}})
    need(game.cfg.get("recycling") and 1 <= quantity <= stock(room, item), "回收站没有这么多现货。")
    need(sum(actor["stock"].values()) + quantity <= actor["capacity"], "行囊容量不足。")
    amount = game.cfg["supplies"][item]["price"] * quantity
    pay(actor, game.data["towns"][town], amount)
    move(room, actor, item, quantity)
    game.emit("recycling_purchase", f'你在回收站买入{game.describe({item: quantity})}，实付 {amount} 金。',
              town=town, goods={item: quantity}, paid=amount)


def buy_clearance(game, actor: dict, item: str, quantity: int, *, resident: str = "") -> None:
    town = actor["town"]
    offer = workshop_offers(game, town).get(item)
    need(not actor["region"] and offer and 1 <= quantity <= offer["units"], "本镇回收站没有这么多库存装备。")
    need(sum(actor["stock"].values()) + quantity <= actor["capacity"], "行囊容量不足。")
    amount = offer["price"] * quantity
    pay(actor, game.data["towns"][town], amount)
    shelf = workshop_stock(game, town)
    move(shelf, actor, item, quantity)
    if not stock(shelf, item):
        shelf.get("since", {}).pop(item, None)
    who = name_of(game, resident) if resident else "你"
    game.emit("clearance_purchase", f'{who}在回收站买入{game.describe({item: quantity})}，实付 {amount} 金。',
              actor=resident or game.player, role="agent_decision" if resident else "", town=town,
              goods={item: quantity}, paid=amount)


def circulate(game) -> None:
    policy = game.cfg.get("recycling")
    if not policy:
        return
    data = game.data
    for town, room in data.get("recycling", {}).items():
        expire(room, data["turn"])
        if data["turn"] % policy["market_every"]:
            continue
        inbound = freight.reserved_stock(game)
        for vendor, shop in data["shops"].items():
            if shop["town"] != town:
                continue
            for item in shop["demand"]:
                if not stock(room, item):
                    continue
                price, demand = freight.shelf_quote(game, vendor, item, inbound)
                units = min(demand, stock(room, item), policy["lot"])
                if not units:
                    continue
                pay(shop, data["towns"][town], units * price)
                move(room, shop, item, units)
                game.emit("recycling_market", f'回收站向当地柜台送去{game.describe({item: units})}，镇库入账 {units * price} 金。',
                          actor=merchant_resident(game, vendor), town=town, merchant=vendor,
                          goods={item: units}, paid=units * price)
                break

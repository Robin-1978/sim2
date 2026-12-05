"""Keep basic goods moving between existing workshops and regional suppliers."""
from __future__ import annotations

from . import charters, recycling
from .decisions import merchant_resident, name_of
from .economy import can_make, give, make, move, stock, take, trade


def rules(game) -> dict:
    config = game.cfg.get("basic_stock")
    return config if config and game.data["turn"] >= config["from_turn"] else {}


def retail_available(game, vendor: str, item: str) -> int:
    shop = game.data["shops"][vendor]
    policy = rules(game)
    levels = policy.get("workshops", {}).get(vendor, {}) | policy.get("sources", {}).get(vendor, {})
    reserve = min(levels.get(item, 0), policy.get("retail_reserve", 0))
    return max(0, stock(shop, item) - reserve)


def purchase_inputs(game, vendor: str, required: dict) -> None:
    """Trade with local sellers and existing wholesale connections above their reserves."""
    data = game.data
    shop = data["shops"][vendor]
    town_id = shop["town"]
    town = data["towns"][town_id]
    roads = {frozenset(spec["towns"]) for spec in charters.roads(game).values()}
    connected = sorted(data["shops"], key=lambda key: data["shops"][key]["town"] != town_id)
    for item, units in required.items():
        price = game.cfg["supplies"][item]["price"]
        if item == "grain":
            suppliers = sorted(data["towns"].items(), key=lambda pair: (
                pair[0] != town_id, pair[1]["households"] * 3 - stock(pair[1], item)))
            for source_id, source in suppliers:
                if source_id != town_id and (
                        frozenset((town_id, source_id)) not in roads
                        or max(town.get("road_until", 0), source.get("road_until", 0)) > data["turn"]):
                    continue
                surplus = max(0, stock(source, item) - source["households"] * 3)
                count = min(units - stock(shop, item), surplus, shop["cash"] // price)
                if count > 0:
                    buy(game, vendor, shop, source, source_id, item, count, price)
                if stock(shop, item) >= units or shop["cash"] < price:
                    break
        for seller in connected:
            source = data["shops"][seller]
            if seller == vendor:
                continue
            other_town = source["town"]
            if other_town != town_id and (
                    frozenset((town_id, other_town)) not in roads
                    or max(town.get("road_until", 0), data["towns"][other_town].get("road_until", 0)) > data["turn"]):
                continue
            available = retail_available(game, seller, item)
            count = min(units - stock(shop, item), available, shop["cash"] // price)
            if count > 0:
                buy(game, vendor, shop, source, other_town, item, count, price)
            if stock(shop, item) >= units or shop["cash"] < price:
                break
        recycling.sell_inputs(game, vendor, item, units - stock(shop, item))


def buy(game, vendor: str, shop: dict, source: dict, town_id: str, item: str, count: int, price: int) -> None:
    trade(shop, source, item, count, price, sell=False)
    actor = merchant_resident(game, vendor)
    game.emit("basic_purchase", f'{name_of(game, actor)}从{game.data["towns"][town_id]["name"]}进货，'
              f'实付 {count * price} 金，收到{game.describe({item: count})}。',
              role="agent_decision", actor=actor, town=shop["town"], merchant=vendor,
              goods={item: count}, paid=count * price)


def announce(game, vendor: str, goods: dict) -> None:
    shop = game.data["shops"][vendor]
    actor = merchant_resident(game, vendor)
    game.emit("basic_restock", f'{name_of(game, actor)}补齐柜台{game.describe(goods)}。',
              role="agent_decision", actor=actor, town=shop["town"], merchant=vendor, goods=goods)


def supply_in_kind(game, shop: dict, item: str, recipe: dict) -> int:
    town = game.data["towns"][shop["town"]]
    buffers = rules(game)["warehouse_reserve"]
    retained = recipe["yield"] // 2
    if not retained or any(stock(town, raw) - count < (
            town["households"] * 3 if raw == "grain" else buffers.get(raw, 0))
            for raw, count in recipe["inputs"].items()):
        return 0
    own_shift = {**recipe, "wage": 0}
    make(town, shop, item, own_shift, game.cfg["supplies"], game.data["turn"])
    move(town, shop, item, recipe["yield"] - retained)
    return retained


def refill(game) -> set[str]:
    """Run one standing supply shift per eligible merchant with real materials."""
    policy = rules(game)
    if not policy:
        return set()
    data, cfg = game.data, game.cfg
    worked = set()
    if data["turn"] % policy["source_every"] == 0:
        for vendor, items in policy["sources"].items():
            shop = data["shops"][vendor]
            for item, minimum in sorted(items.items(), key=lambda pair: stock(shop, pair[0]) / pair[1]):
                missing = minimum - stock(shop, item)
                if missing <= 0:
                    continue
                purchase_inputs(game, vendor, {"grain": 1})
                town = data["towns"][shop["town"]]
                own_grain = stock(shop, "grain") > 0
                units = min(missing, policy["source_batch"])
                if not own_grain and (stock(town, "grain") <= town["households"] * 3 or units < 2):
                    break
                # A field crew consumes one ration of grain for a bounded raw-material shift.
                take(shop if own_grain else town, {"grain": 1})
                retained = 0 if own_grain else units // 2
                if retained:
                    give(town, {item: retained}, cfg["supplies"], data["turn"])
                    game.emit("basic_public_share", "镇库提供一袋余粮，分得采集所得。",
                              actor=merchant_resident(game, vendor), town=shop["town"], goods={item: retained})
                goods = {item: units - retained}
                give(shop, goods, cfg["supplies"], data["turn"])
                announce(game, vendor, goods)
                worked.add(vendor)
                break
    for vendor, items in policy["workshops"].items():
        if vendor in worked:
            continue
        shop = data["shops"][vendor]
        for item, minimum in items.items():
            if stock(shop, item) >= minimum:
                continue
            recipe = data["recipes"][item]
            purchase_inputs(game, vendor, recipe["inputs"])
            # The keeper works on their own shelf. Contracted craft elsewhere still pays a wage.
            own_shift = {**recipe, "wage": 0}
            if can_make(shop, own_shift):
                make(shop, shop, item, own_shift, cfg["supplies"], data["turn"])
                announce(game, vendor, {item: recipe["yield"]})
                worked.add(vendor)
                break
            retained = supply_in_kind(game, shop, item, recipe)
            if retained:
                announce(game, vendor, {item: recipe["yield"] - retained})
                game.emit("basic_public_share", "镇库供原料并留下一部分产出。",
                          actor=merchant_resident(game, vendor), town=shop["town"], goods={item: retained})
                worked.add(vendor)
                break
            purchase_inputs(game, vendor, {item: minimum})
    return worked

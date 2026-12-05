"""Physical goods, expiring lots, cash transfers and executable production."""
from __future__ import annotations


class FrontierConflict(ValueError):
    pass


def need(condition: bool, reason: str) -> None:
    if not condition:
        raise FrontierConflict(reason)


def stock(owner: dict, item: str) -> int:
    return owner["stock"].get(item, 0)


def give(owner: dict, goods: dict, specs: dict, turn: int) -> None:
    for item, units in goods.items():
        owner["stock"][item] = stock(owner, item) + units
        life = specs.get(item, {}).get("spoil")
        if life:
            owner.setdefault("lots", {}).setdefault(item, []).append([turn + life, units])


def take(owner: dict, goods: dict) -> None:
    need(all(stock(owner, item) >= units for item, units in goods.items()), "库存不足。")
    for item, units in goods.items():
        owner["stock"][item] = stock(owner, item) - units
        lots = owner.get("lots", {}).get(item, [])
        while lots and units:
            count = min(lots[0][1], units)
            lots[0][1] -= count
            units -= count
            if not lots[0][1]:
                lots.pop(0)


def move(source: dict, target: dict, item: str, units: int) -> None:
    lots = source.get("lots", {}).get(item, [])
    moved = []
    remaining = units
    for expiry, count in lots:
        if not remaining:
            break
        count = min(count, remaining)
        moved.append([expiry, count])
        remaining -= count
    take(source, {item: units})
    target["stock"][item] = stock(target, item) + units
    if moved:
        receiving = target.setdefault("lots", {}).setdefault(item, [])
        receiving.extend(moved)
        receiving.sort()


def expire(owner: dict, turn: int) -> None:
    for item, lots in owner.get("lots", {}).items():
        dead = sum(units for timeout, units in lots if timeout <= turn)
        if dead:
            take(owner, {item: dead})


def pay(source: dict, target: dict, amount: int) -> None:
    need(0 <= amount <= source["cash"], "可用金币不足。")
    source["cash"] -= amount
    target["cash"] += amount


def quote(shop: dict, item: str, supplies: dict) -> tuple[int, int]:
    goal = shop["demand"].get(item, 0)
    price = max(1, supplies[item]["price"] - int(stock(shop, item) * 2 > goal))
    return price, min(max(0, goal - stock(shop, item)), shop["cash"] // price)


def trade(actor: dict, shop: dict, item: str, units: int, price: int, *, sell: bool) -> None:
    payer, vendor = (shop, actor) if sell else (actor, shop)
    need(stock(vendor, item) >= units, "现货数量不足。")
    pay(payer, vendor, price * units)
    move(vendor, payer, item, units)


def can_make(owner: dict, recipe: dict) -> bool:
    return owner["cash"] >= recipe["wage"] and all(stock(owner, item) >= count for item, count in recipe["inputs"].items())


def make(owner: dict, worker: dict, item: str, recipe: dict, supplies: dict, turn: int) -> None:
    need(can_make(owner, recipe), "原料或工钱不足。")
    take(owner, recipe["inputs"])
    pay(owner, worker, recipe["wage"])
    give(owner, {item: recipe["yield"]}, supplies, turn)

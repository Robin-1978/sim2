"""Turn a used road's local materials into funded, temporary freight improvements."""
from __future__ import annotations

from . import charters
from .decisions import choose
from .economy import move, need, pay, stock, take, trade


def specs(game) -> dict:
    terms = game.cfg.get("regional", {}).get("roadworks")
    if not terms:
        return {}
    return {town["settlement"]["road"]: {**terms, "town": town["settlement"]["parent"],
                                        "item": town["settlement"]["item"], "source": key,
                                        "market": town["settlement"]["market"]}
            for key, town in game.data["towns"].items() if town.get("settlement")}


def active(game, road: str) -> bool:
    return game.data.get("roadworks", {}).get(road, {}).get("until", 0) > game.data["turn"]


def public_status(game, road: str, spec: dict) -> dict:
    record = game.data.get("roadworks", {}).get(road, {})
    traffic = sum(charters.receipt_tally(game, road).values())
    remaining = max(0, spec["trip_interval"] - (traffic - record.get("serviced_at", 0)))
    return {**record, "traffic": traffic, "remaining": remaining, "active": active(game, road)}


def orders(game) -> dict:
    return game.data.setdefault("roadwork_orders", {})


def apply(game, road: str, spec: dict, status: dict, materials: dict, wages: dict,
          actor: str, *, role: str = "") -> None:
    item, units = spec["item"], spec["units"]
    take(materials, {item: units})
    pay(wages, game.data["actors"][game.cfg["roles"]["scout"]], spec["wage"])
    turn = game.data["turn"]
    until = turn + spec["duration"]
    game.data.setdefault("roadworks", {})[road] = {"serviced_at": status["traffic"], "until": until,
                                                   "repaired": turn, "actor": actor}
    name = charters.roads(game)[road]["name"]
    game.emit("road_repaired", f'「{name}」实用{game.describe({item: units})}、支付 {spec["wage"]} 金工钱。'
              f'第 {until} 班前货运加快一班。', actor=actor, role=role, road=road,
              goods={item: units}, paid=spec["wage"], until=until, traffic=status["traffic"])


def sponsor(game, road: str) -> None:
    spec = specs(game).get(road)
    need(spec is not None, "这里没有登记修整工程。")
    status = public_status(game, road, spec)
    actor = game.actor
    need(actor["town"] in charters.roads(game)[road]["towns"], "请在商路沿线出资。")
    need(not status["active"] and not status["remaining"], "先等现有养护到期并积累足够的签收记录。")
    need(road not in orders(game), "该路已有镇库托管的修路运单。")
    need(actor["cash"] >= spec["wage"] and stock(actor, spec["item"]) >= spec["units"], "工程工料或工钱不足。")
    apply(game, road, spec, status, actor, actor, game.player)


def open_order(game, road: str, spec: dict, town: dict, bid: int) -> None:
    order = {"cash": 0, "stock": {}, "wages": {"cash": 0}, "bid": bid, "status": "open",
             "due": game.data["turn"] + spec["duration"]}
    pay(town, order, bid * spec["units"])
    pay(town, order["wages"], spec["wage"])
    orders(game)[road] = order
    game.emit("roadwork_order", f'{town["name"]}托管 {order["cash"]} 金货款和 {spec["wage"]} 金工钱，'
              f'采购{game.describe({spec["item"]: spec["units"]})}修路，第 {order["due"]} 班截止。',
              actor=town["leader"], role="agent_decision", town=spec["town"], road=road, due=order["due"])


def close_order(game, road: str, *, delivered: bool) -> None:
    spec = specs(game)[road]
    town = game.data["towns"][spec["town"]]
    order = orders(game).pop(road)
    if delivered:
        apply(game, road, spec, public_status(game, road, spec), order, order["wages"], town["leader"])
    else:
        if units := stock(order, spec["item"]):
            move(order, town, spec["item"], units)
        pay(order["wages"], town, order["wages"]["cash"])
        game.emit("roadwork_expired", f'{town["name"]}撤回到期的修路采购，退还未花款项。',
                  actor=town["leader"], town=spec["town"], road=road)
    pay(order, town, order["cash"])


def expire(game) -> None:
    for road, order in list(orders(game).items()):
        if order["status"] == "open" and order["due"] <= game.data["turn"]:
            close_order(game, road, delivered=False)


def season(game) -> None:
    data = game.data
    works = specs(game)
    projects = {works[road]["town"] for road in orders(game)}
    for road, spec in works.items():
        status = public_status(game, road, spec)
        key = spec["town"]
        town = data["towns"][key]
        if status["active"] or status["remaining"] or key in projects:
            continue
        item, units = spec["item"], spec["units"]
        price = game.cfg["supplies"][item]["price"]
        direct_stock = stock(town, item)
        if item == "grain":
            # The crew's food comes from a surplus or from a paid market order.
            direct_stock = max(0, direct_stock - town["households"] * 3)
        suppliers = [shop for shop in data["shops"].values() if shop["town"] == key]
        source = max(suppliers, key=lambda shop: stock(shop, item), default=None)
        budget = town["cash"] - spec["wage"] - game.cfg["regional"]["npc_reserve"]
        buy = min(units, stock(source, item), budget // price) if source and budget > 0 else 0
        can_build = buy + direct_stock >= units and budget >= 0
        bid = price + game.cfg["freight"]["premium"]
        can_order = budget >= units * bid and stock(data["shops"][spec["market"]], item) >= units
        if not can_build and not can_order:
            continue
        projects.add(key)
        options = [*(["repair"] if can_build else []), *(["order"] if can_order else []), "wait"]
        choice, _ = choose(game, "agent_decision", town["leader"], "fund_roadworks", options, {
            "town": town["name"], "road": charters.roads(game)[road]["name"], "signed_trips": status["traffic"],
            "town_cash": town["cash"],
            "repair": {"purchase": buy, "buy_price": price, "cash_outlay": buy * price + spec["wage"]} if can_build else None,
            "order": {"origin": data["towns"][spec["source"]]["name"], "bid": bid, "units": units,
                      "cash_outlay": bid * units + spec["wage"], "expires": data["turn"] + spec["duration"]} if can_order else None,
            "material": game.cfg["supplies"][item]["name"], "units": units, "until": data["turn"] + spec["duration"],
            "effect": "repair 当班用账上工料或本地货施工；order 托管一车货款，到货才施工。",
        })
        if choice == "repair":
            if buy:
                trade(town, source, item, buy, price, sell=False)
                game.emit("roadwork_procurement", f'{town["name"]}为修路向当地柜台购买{game.describe({item: buy})}，'
                          f'实付 {buy * price} 金。', actor=town["leader"], role="agent_decision",
                          town=key, road=road, goods={item: buy}, paid=buy * price)
            apply(game, road, spec, status, town, town, town["leader"], role="agent_decision")
        elif choice == "order":
            open_order(game, road, spec, town, bid)


def view(game) -> dict:
    result = {}
    for road, spec in specs(game).items():
        result[road] = {**public_status(game, road, spec), "item": spec["item"], "units": spec["units"],
                        "wage": spec["wage"], "duration": spec["duration"], "town": spec["town"],
                        "order": orders(game).get(road)}
    return result

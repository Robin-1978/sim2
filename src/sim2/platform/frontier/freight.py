"""Cross-town freight with separately reserved goods, bids, and transit time."""
from __future__ import annotations

from collections import defaultdict

from . import charters, roadworks, settlements
from .decisions import choose
from .economy import expire, move, need, pay, quote, stock


def shipments(game) -> list[dict]:
    return game.data.setdefault("shipments", [])


def reserved_stock(game) -> dict:
    inbound = defaultdict(int)
    for trip in shipments(game):
        if trip["status"] == "transit":
            inbound[trip["dest"], trip["item"]] += stock(trip, trip["item"])
    return inbound


def shelf_quote(game, vendor: str, item: str, inbound: dict | None = None) -> tuple[int, int]:
    if inbound is None:
        inbound = reserved_stock(game)
    shop = game.data["shops"][vendor]
    price, _ = quote(shop, item, game.cfg["supplies"])
    gap = shop["demand"].get(item, 0) - stock(shop, item) - inbound.get((vendor, item), 0)
    return price, min(max(0, gap), shop["cash"] // price)


def arrival_forecast(shop: dict, item: str, units: int, due: int) -> list[int]:
    delivered = [0]
    for expiry, count in shop.get("lots", {}).get(item, ()):
        for _ in range(min(count, units + 1 - len(delivered))):
            delivered.append(delivered[-1] + int(expiry > due))
        if len(delivered) > units:
            break
    while len(delivered) <= units:
        delivered.append(delivered[-1] + 1)
    return delivered


def travel_quote(game, operator: str | None, origin: str, destination: str, road: str, term: dict | None) -> dict:
    data, rules = game.data, game.cfg["freight"]
    reputation = data["actors"].get(operator, {}).get("reputation", {})
    account = charters.reference("actor", operator) if operator else charters.reference("town", origin)
    charter = charters.freight_terms(game, term, account)
    guarded = data["towns"][destination]["guard"] > data["turn"] or charters.guarded(game, term)
    maintained = roadworks.active(game, road)
    fee = max(1, rules["fee"] + int(not guarded) - int(reputation.get(origin, 0) >= 2))
    if charter.get("guard_fee"):
        fee = max(fee, 1 + charter["guard_fee"])
    return {"origin": origin, "destination": destination, "road": road, "fee": fee,
            "origin_name": data["towns"][origin]["name"], "destination_name": data["towns"][destination]["name"],
            "turns": max(1, rules["turns"] - int(guarded) - int(maintained)),
            "guarded": guarded, "maintained": maintained, **charter}


def consignments(game, operator: str, account: str = "actor") -> list[dict]:
    if not game.cfg.get("commerce"):
        return []
    data, cfg = game.data, game.cfg
    sender = data["actors"][operator] if account == "actor" else data["towns"][operator]
    origin = sender["town"] if account == "actor" else operator
    if any(row["status"] == "transit" and row["operator"] == operator and row["account"] == account
           for row in shipments(game)):
        return []
    items = sender["stock"] if account == "actor" else {"grain": max(0, stock(sender, "grain") - sender["households"] * 3)}
    roads = {frozenset(spec["towns"]): key for key, spec in charters.roads(game).items()}
    terms = {row["road"]: row for row in charters.terms(game) if row["status"] == "active"}
    inbound = reserved_stock(game)
    offers = []
    for dest_id, buyer in data["shops"].items():
        destination = buyer["town"]
        road = roads.get(frozenset((origin, destination)))
        if not road or data["towns"][destination].get("road_until", 0) > data["turn"]:
            continue
        path = travel_quote(game, operator if account == "actor" else None, origin, destination, road, terms.get(road))
        for item, held in items.items():
            spec = cfg["supplies"].get(item)
            if not held or not spec or spec.get("spoil") or item not in buyer["demand"]:
                continue
            bid, count = shelf_quote(game, dest_id, item, inbound)
            units = min(held, count, cfg["freight"]["capacity"])
            minimum = path["fee"] // bid + 1
            if units >= minimum:
                offers.append({"id": f"consign/{dest_id}/{item}", "dest": dest_id,
                               "item": item, "item_name": spec["name"], "cost": 0, "bid": bid,
                               "units": units, "min_units": minimum, "consignment": True, **path})
    if "grain" not in cfg["supplies"]:
        return offers
    for destination in cfg["commerce"].get("granaries", ()):
        road = roads.get(frozenset((origin, destination)))
        if not road:
            continue
        town = data["towns"][destination]
        if town.get("road_until", 0) > data["turn"]:
            continue
        path = travel_quote(game, operator if account == "actor" else None, origin, destination, road, terms.get(road))
        item = "grain"
        dest = f"public-food-{destination}"
        price = cfg["supplies"][item]["price"]
        capacity = town["households"] * cfg["commerce"].get("granary_reserve_per_household", 3)
        usable = stock(town, item) + inbound.get((dest, item), 0)
        units = min(items.get(item, 0), capacity - usable, town["cash"] // price, cfg["freight"]["capacity"])
        minimum = path["fee"] // price + 1
        if units >= minimum:
            offers.append({"id": f"consign/{dest}/{item}", "dest": dest, "buyer_town": destination,
                           "item": item, "item_name": cfg["supplies"][item]["name"], "cost": 0, "bid": price,
                           "units": units, "min_units": minimum, "consignment": True, **path})
    return sorted(offers, key=lambda row: row["fee"] - row["units"] * row["bid"])


def routes(game, operator: str | None = None) -> list[dict]:
    d, cfg = game.data, game.cfg
    rules = cfg.get("freight")
    if not rules:
        return []
    rows = []
    roads = {frozenset(spec["towns"]): key for key, spec in charters.roads(game).items()}
    terms = {row["road"]: row for row in charters.terms(game) if row["status"] == "active"}
    inbound = reserved_stock(game)
    sources = defaultdict(list)
    paths = {}
    for key, shop in d["shops"].items():
        for item, count in shop["stock"].items():
            if count:
                sources[item].append((key, shop["town"], count))
    for dest_id, dest in d["shops"].items():
        dest_town = d["towns"][dest["town"]]
        if dest_town.get("road_until", 0) > d["turn"]:
            continue
        reserved_cash = dest["cash"]
        for item in dest["demand"]:
            unit_price, _ = quote(dest, item, cfg["supplies"])
            in_transit = inbound[dest_id, item]
            demand = max(0, dest["demand"][item] - stock(dest, item) - in_transit)
            extra = rules["premium"] if stock(dest, item) + in_transit < dest["demand"][item] / 2 else 0
            bid = unit_price + extra
            units = min(rules["capacity"], demand, reserved_cash // bid)
            for source_id, origin, count in sources[item]:
                if origin == dest["town"] or not units:
                    continue
                spec = cfg["supplies"][item]
                cost = spec["price"]
                road = roads.get(frozenset((origin, dest["town"])), "")
                if not road and (d["towns"][origin].get("settlement") or dest_town.get("settlement")):
                    continue
                pair = (origin, dest["town"])
                if pair not in paths:
                    paths[pair] = travel_quote(game, operator, *pair, road, terms.get(road))
                path = paths[pair]
                available = min(units, count)
                if bid <= cost or (bid - cost) * available <= path["fee"]:
                    continue
                perishable = "spoil" in spec
                forecast = arrival_forecast(d["shops"][source_id], item, available, d["turn"] + path["turns"]) if perishable else None
                rows.append({
                    "id": f"{source_id}/{dest_id}/{item}", "source": source_id, "dest": dest_id,
                    "item": item, "item_name": spec["name"], "cost": cost, "bid": bid, "units": available,
                    "perishable": perishable, "forecast": forecast, **path,
                })
    works = roadworks.specs(game)
    for road, order in roadworks.orders(game).items():
        if order["status"] != "open":
            continue
        spec = works[road]
        item, units, destination = spec["item"], spec["units"], spec["town"]
        source = spec["market"]
        cost = cfg["supplies"][item]["price"]
        path = travel_quote(game, operator, spec["source"], destination, road, terms.get(road))
        if (stock(d["shops"][source], item) < units or order["cash"] < order["bid"] * units
                or d["turn"] + path["turns"] > order["due"]
                or d["towns"][destination].get("road_until", 0) > d["turn"]):
            continue
        depot = f"public-{road}"
        rows.append({"id": f"{source}/{depot}/{item}", "source": source, "dest": depot, "item": item,
                     "item_name": cfg["supplies"][item]["name"], "cost": cost, "bid": order["bid"],
                     "units": units, "min_units": units, "forecast": None, "perishable": False,
                     "work_order": road, "order_due": order["due"], **path})
    return rows


def market_view(game, quotes: list[dict], inbound: dict) -> dict:
    data = game.data
    turn = data["turn"]
    markets = defaultdict(list)
    offered = defaultdict(set)
    for key, shop in data["shops"].items():
        markets[shop["town"]].append((key, shop))
    for row in quotes:
        offered[row["origin"], row["destination"]].add(row["item"])
    result = {}
    for road, spec in charters.roads(game).items():
        directions = result[road] = {}
        a, b = spec["towns"]
        for origin, dest in ((a, b), (b, a)):
            closed_until = data["towns"][dest].get("road_until", 0)
            projected = {}
            ready = offered[origin, dest]
            sources = {item for _, shop in markets[origin] for item, count in shop["stock"].items() if count}
            specialty = data["towns"][origin].get("settlement", {}).get("item")
            for key, shop in markets[dest]:
                for item, target in shop["demand"].items():
                    on_hand = stock(shop, item)
                    held = inbound.get((key, item), 0)
                    price, _ = quote(shop, item, game.cfg["supplies"])
                    if item in ready:
                        continue
                    if on_hand + held >= target:
                        reason = "reserved" if on_hand < target else "stocked"
                    elif shop["cash"] < price + (game.cfg["freight"]["premium"] if (on_hand + held) * 2 < target else 0):
                        reason = "budget"
                    elif item not in sources:
                        reason = "source"
                    else:
                        reason = "margin"
                    # Prefer the buyer with a real gap when multiple shops handle the same item.
                    priority = on_hand + held >= target
                    if item not in projected or priority < projected[item][0]:
                        projected[item] = (priority, reason)
            ranked = sorted(projected, key=lambda item: (item != specialty, item not in sources, projected[item][0], item))
            directions[origin] = {"destination": dest, "closed_until": closed_until if closed_until > turn else 0,
                                  "blocked": [{"item": item, "reason": projected[item][1]} for item in ranked[:3]]}
    return result


def dispatch(game, operator: str, account: str, route_id: str, quantity: int, *, consignment: bool = False) -> None:
    d, cfg = game.data, game.cfg
    available = consignments(game, operator, account) if consignment else routes(game, operator if account == "actor" else None)
    route = next((row for row in available
                  if row["id"] == route_id), None)
    need(route is not None and route.get("min_units", 1) <= quantity <= route["units"], "目的地报价、所需货量或可用货源已变化。")
    sender = d["actors"][operator] if account == "actor" else d["towns"][operator]
    need(account == "actor" and sender["town"] == route["origin"] or account == "town" and operator == route["origin"],
         "请到起运镇安排货车。")
    need(sum(row["status"] == "transit" and row["operator"] == operator and row["account"] == account
             for row in shipments(game)) < 1, "这辆货车还在路上。")
    buy_amount = route["bid"] * quantity
    cost_amount = route["cost"] * quantity
    work_order = route.get("work_order")
    buyer = shipment_buyer(game, route)
    seller = sender if consignment else d["shops"][route["source"]]
    upfront = 0 if consignment else cost_amount + route["fee"]
    need(sender["cash"] >= upfront, "可用金币不足以支付货款和车费。")
    escrow = {"cash": 0, "stock": {}}
    guard_escrow = {"cash": 0}
    pay(buyer, escrow, buy_amount)
    if not consignment:
        pay(sender, seller, cost_amount)
    guard_fee = route.get("guard_fee", 0)
    fee_source = escrow if consignment else sender
    pay(fee_source, guard_escrow, guard_fee)
    pay(fee_source, d["actors"][cfg["roles"]["scout"]], route["fee"] - guard_fee)
    move(seller, escrow, route["item"], quantity)
    if work_order:
        buyer["status"] = "transit"
    seq = d["freight_seq"] = d.get("freight_seq", 0) + 1
    row = {**route, **escrow, "guard_escrow": guard_escrow, "route": route_id, "id": f"wagon-{seq}", "quantity": quantity,
           "operator": operator, "account": account, "status": "transit", "due": d["turn"] + route["turns"]}
    shipments(game).append(row)
    game.emit("freight_departed", f'货车从{route["origin_name"]}出发，送往{route["destination_name"]}。',
              actor=operator if account == "actor" else sender["leader"], freight=row["id"],
              paid=upfront, reserved=buy_amount, deferred_fee=route["fee"] if consignment else 0,
              road=row["road"], charter=row.get("charter"))


def advance(game) -> None:
    from .commissions import record
    from .diplomacy import record_receipt

    d = game.data
    for row in shipments(game):
        if row["status"] != "transit":
            continue
        expire(row, d["turn"])
        if row["due"] > d["turn"]:
            continue
        seller = d["actors"][row["operator"]] if row["account"] == "actor" else d["towns"][row["operator"]]
        work_order = row.get("work_order")
        buyer = shipment_buyer(game, row)
        qty = stock(row, row["item"])
        pay(row, seller, row["bid"] * qty - (row["fee"] if row.get("consignment") else 0))
        pay(row, buyer, row["cash"])
        if qty:
            move(row, buyer, row["item"], qty)
            record_receipt(game, row["origin"], row["destination"])
            if row["account"] == "actor":
                record(game, row["operator"], "freight", row["route"])
        charters.finish_freight(game, row, seller, qty)
        row.update(status="delivered" if qty else "spoiled", delivered=qty,
                   net=row["bid"] * qty - row["cost"] * row["quantity"] - row["fee"] + row.get("fee_refund", 0))
        result = (f'{row["destination_name"]}签收 {qty} 件{row["item_name"]}。' if qty
                  else f'送往{row["destination_name"]}的{row["item_name"]}在途中全部过期。')
        game.emit("freight_arrived", f'{result}承运方本趟盈亏 {row["net"]} 金。',
                  actor=row["operator"] if row["account"] == "actor" else seller["leader"],
                  freight=row["id"], goods={row["item"]: qty}, net=row["net"],
                  road=row.get("road"), charter=row.get("charter"))
        if qty:
            settlements.record_delivery(game, row)
        if work_order:
            roadworks.close_order(game, work_order, delivered=qty == row["quantity"])
    d["shipments"] = [row for row in shipments(game) if row["status"] == "transit" or row["due"] + 24 > d["turn"]]


def shipment_buyer(game, route: dict) -> dict:
    if work := route.get("work_order"):
        return roadworks.orders(game)[work]
    if town := route.get("buyer_town"):
        return game.data["towns"][town]
    return game.data["shops"][route["dest"]]


def npc_dispatch(game, *, regular: bool) -> None:
    from .basic_stock import rules as staple_rules
    from .construction import cash_floor

    d = game.data
    deadlines = {key: charters.delivery_deadlines(game, charters.reference("town", key))
                 for key in d["towns"]}
    candidates = [key for key in d["towns"] if regular or deadlines[key]]
    if not candidates:
        return
    quotes = routes(game)
    keep_supplied = staple_rules(game)

    def priority(key):
        town = d["towns"][key]
        raising_funds = keep_supplied and town["cash"] < cash_floor(game, town) + 4 and town.get("construction")
        return min(deadlines[key].values(), default=float("inf")), not raising_funds

    for key in sorted(candidates, key=priority):
        town = d["towns"][key]
        if any(row["status"] == "transit" and row["operator"] == key and row["account"] == "town"
               for row in shipments(game)):
            continue
        offers = {}
        commerce = game.cfg.get("commerce", {})
        if regular and commerce and d["turn"] >= commerce["from_turn"]:
            for row in consignments(game, key, "town"):
                offers[row["id"]] = {**row, "expected_net": row["bid"] * row["units"] - row["fee"],
                                     "arrival_turn": d["turn"] + row["turns"]}
        for row in quotes:
            deadline = deadlines[key].get(row["road"])
            if row["origin"] != key or (not regular and deadline is None):
                continue
            if deadline is not None and d["turn"] + row["turns"] > deadline:
                continue
            units = min(row["units"], (town["cash"] - cash_floor(game, town) - row["fee"]) // row["cost"])
            net = (row["bid"] - row["cost"]) * units - row["fee"]
            if units >= row.get("min_units", 1) and net > 0 and (row["forecast"] is None or row["forecast"][units] == units):
                offers[row["id"]] = {**row, "units": units, "charter_delivery_due": deadline,
                                     "expected_net": net, "arrival_turn": d["turn"] + row["turns"]}
        if offers:
            offers = dict(sorted(offers.items(), key=lambda pair: pair[1]["expected_net"], reverse=True))
            choice, _ = choose(game, "agent_decision", town["leader"], "dispatch_freight",
                               [*offers, "wait"], {"available_cash": town["cash"], "routes": offers,
                                                   "charter_delivery_deadlines": deadlines[key],
                                                   "expected_net": "各路线给出按本次货量扣除货款与车费后的净利，金币不会换成其他物资。"})
            if choice in offers:
                dispatch(game, key, "town", choice, offers[choice]["units"],
                         consignment=offers[choice].get("consignment", False))
                return

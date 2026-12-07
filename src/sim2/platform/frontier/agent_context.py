"""Project Frontier state and settlement receipts for model decisions."""

from .combat import MAX_HEALTH
from .economy import stock


SETTLED_EVENTS = frozenset({"victory", "observed", "npc_retreat", "commission_complete", "expedition_result",
                            "freight_arrived", "production", "depot_used", "development_complete",
                            "construction_work", "construction_complete"})


def resident_needs(game, actor: str) -> dict:
    data = game.data
    policy = game.agent_observation
    if owner := data["actors"].get(actor):
        return {"health": owner["health"], "max_health": MAX_HEALTH, "cash": owner["cash"],
                "provisions": {item: stock(owner, item) for item in policy.get("personal_supply", ())},
                "current_trip": owner.get("travel") or owner.get("region"), "equipment_condition": owner["durability"]}
    if shop := data["shops"].get(actor):
        town = data["towns"][shop["town"]]
        return {"business_cash": shop["cash"], "local_market_stock": {
            item: sum(stock(store, item) for store in data["shops"].values() if store["town"] == shop["town"])
            for item in policy.get("retail_supply", ())},
            "local_household_stock": {item: stock(town, item) for item in policy.get("household_supply", ())},
            "households": town["households"],
            "open_customer_orders": sum(row.get("assignee") == actor and row["status"] == "accepted"
                                        for row in data.get("commissions", ()))}
    if actor in game.people and (town := data["towns"].get(game.resident_town(actor))):
        return {"public_cash": town["cash"], "households": town["households"],
                "available_homes": town["homes"] - town["households"],
                "public_stock": {item: stock(town, item) for item in policy.get("household_supply", ())},
                "active_construction": (town.get("construction") or {}).get("project")}
    return {}


def recent_retail(game, vendor: str, items: set[str], *, since: int | None = None,
                  after_receipt: int = 0) -> list[dict]:
    history = [*game.data["history"][-120:], *game.events]
    known_turn = max(0, game.data["turn"] - 12) if since is None else since
    return [
        {field: row[field] for field in ("id", "turn", "buyer", "goods", "amount") if field in row}
        for row in history if row["turn"] >= known_turn and (not after_receipt or row.get("id", 0) > after_receipt)
        and row.get("vendor") == vendor
        and row.get("direction") == "buy" and items.intersection(row.get("goods", {}))
    ][-6:]


def production_options(game, vendor: str, recipes: dict) -> dict:
    shop = game.data["shops"][vendor]
    supplies = game.cfg["supplies"]
    gear = game.data["gear"]
    options = {}
    for item, recipe in recipes.items():
        price = (gear.get(item) or supplies[item])["price"]
        inputs = {key: supplies[key]["price"] for key in recipe["inputs"]}
        batch_cost = recipe["wage"] + sum(inputs[key] * units for key, units in recipe["inputs"].items())
        sales = recent_retail(game, vendor, {item})
        options[item] = {
            "retail_price_each": price, "reference_input_prices": inputs, "batch_reference_cost": batch_cost,
            "margin_if_entire_batch_sells": price * recipe["yield"] - batch_cost,
            "recent_units_sold": sum(row["goods"][item] for row in sales),
            "recent_revenue": sum(row["amount"] for row in sales),
            "turns_until_spoilage": supplies.get(item, {}).get("spoil"),
            "shop_stock_buy_target": shop["demand"].get(item, 0),
        }
    return options


def workshop_supply(game, vendor: str, inputs: dict) -> dict:
    shops = game.data["shops"]
    shop = shops[vendor]
    shipments = game.data.get("shipments", ())
    return {
        item: {
            "required": count, "on_hand": stock(shop, item),
            "local_retail": {key: stock(other, item) for key, other in shops.items()
                             if key != vendor and other["town"] == shop["town"] and stock(other, item)},
            "arrivals": [{"quantity": row["stock"][item], "turn": row["due"]} for row in shipments
                         if row["status"] == "transit" and row.get("dest") == vendor and stock(row, item)][:4],
        }
        for item, count in inputs.items()
    }

"""Answer player conversations with current public facts about a resident's work."""
from __future__ import annotations

from typing import TYPE_CHECKING

from . import expeditions
from .economy import stock
from .freight import reserved_stock, shelf_quote
from .decisions import choose

if TYPE_CHECKING:
    from .game import Frontier


def talk(game: Frontier, resident: str) -> None:
    actor, data = game.actor, game.data
    previous = actor.get("conversation")
    if previous and previous["resident"] == resident and previous["turn"] == data["turn"]:
        return
    view = game.residents_view()[resident]
    options = public_topics(game, resident, view)
    choice, _ = choose(game, "agent_decision", resident, "town_conversation", list(options), {
        "town": data["towns"][view["town"]]["name"],
        "role": view["role"],
        "public_topics": {key: detail["text"] for key, detail in options.items()},
    })
    actor["conversation"] = {"resident": resident, "turn": data["turn"], **options[choice]}


def public_topics(game: Frontier, resident: str, view: dict) -> dict:
    data, cfg = game.data, game.cfg
    town_id = view["town"]
    town = data["towns"][town_id]
    service = view["service"]
    topics = {}
    if service in {"market", "maker"}:
        shop = data["shops"][resident]
        inbound = reserved_stock(game)
        quotes = {}
        for item in shop["demand"]:
            price, count = shelf_quote(game, resident, item, inbound)
            if count:
                quotes[item] = (price, count)
        if quotes:
            item = max(quotes, key=lambda key: (bool(stock(game.actor, key)), quotes[key][1], key))
            price, count = quotes[item]
            name = cfg["supplies"][item]["name"]
            topics["buying"] = {"text": f"我还收 {count} 件{name}，每件 {price} 金。", "action": "shop"}
        local_stock = {item: count for item, count in shop["stock"].items() if count > 0}
        if local_stock:
            item = next(iter(local_stock))
            name = (cfg["supplies"].get(item) or data["gear"][item])["name"]
            topics["stock"] = {"text": f"{name}还有 {local_stock[item]} 件，柜台可以直接拿货。", "action": "shop"}
        if service == "maker":
            item, recipe = next(((item, recipe) for item, recipe in reversed(list(data["recipes"].items()))
                                 if item in data["gear"] and recipe["maker"] == resident), (None, None))
            if item:
                topics = {"recipe": {"text": f'我能做{data["gear"][item]["name"]}，要{game.describe(recipe["inputs"])}。',
                                     "action": "craft"}, **topics}
        if not topics:
            topics["closed"] = {"text": "这班柜台没有可成交的货。", "action": "shop"}
    elif service in {"guide", "hunter"}:
        regions = [(key, row) for key, row in data["regions"].items() if row["town"] == town_id]
        if regions:
            spot, row = (max(regions, key=lambda pair: pair[1]["level"]) if service == "guide"
                         else min(regions, key=lambda pair: (game.cost(pair[1]), -pair[1]["population"])))
            cost = game.cost(row)
            travel = f'去{row["name"]}要走 {game.travel_turns(row)} 班' + (f'，带 {cost} 份口粮。' if cost else "，不用带口粮。")
            trace = f'目前能找到{row["beast"]}。' if row["population"] else "那里暂时没有新鲜足迹。"
            topics["route"] = {"text": travel + trace,
                               "action": "route", "target": spot}
    if view["recent"]:
        topics["recent"] = {"text": view["recent"]["text"]}
    if plan := town.get("construction"):
        project = cfg["projects"][plan["project"]]
        gap = {item: max(0, count - stock(plan, item) - stock(town, item)) for item, count in project["inputs"].items()}
        message = f'「{project["name"]}」的料场已经开工。'
        message += f'还在筹{game.describe(gap)}。' if any(gap.values()) else "工程料场的材料已经齐备。"
        topics["construction"] = {"text": message, "action": "town"}
    if service == "town" or resident == town["leader"] or not topics:
        topics["town"] = {"text": f'镇里住着 {town["households"]} 户，人手够不够要看这季的安排。仓里有 {stock(town, "grain")} 份粮。',
                          "action": "town"}
    return {**expeditions.topics(game, resident), **topics}

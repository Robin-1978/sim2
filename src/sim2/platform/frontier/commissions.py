"""Resident-authored work, budget reservations, proof, and settlement."""
from __future__ import annotations

import re

from .decisions import choose, name_of, request_decision, short_text
from .economy import move, need, stock


def work_board(game) -> list[dict]:
    return game.data.setdefault("commissions", [])


def owner(game, row: dict) -> dict:
    return game.data["shops"][row["sponsor"]] if row["account"] == "shop" else game.data["towns"][row["town"]]


def work_time(game, row: dict, quotes: dict) -> tuple[int, str]:
    kind, target = row["kind"], row["target"]
    if kind in {"survey", "hunt"}:
        site = game.data["regions"].get(target)
        if site is None or site["town"] != row["town"]:
            return 0, "目标已离开本镇辖区。"
        return game.travel_turns(site) + int(kind == "survey"), ""
    if kind == "craft":
        recipe = game.data["recipes"].get(target)
        return (1, "") if recipe else (0, "工坊已没有对应图样。")
    if kind == "freight":
        route = quotes.get(target)
        return (route["turns"], "") if route else (0, "目前没有这趟货运的可成交报价。")
    return 0, ""


def acceptance(game, row: dict, quotes: dict) -> dict:
    turns, reason = work_time(game, row, quotes)
    if not reason and row["kind"] == "build":
        # A missing material is harmless with time to procure it. In the last available
        # shift, require either the material, affordable local stock or a same-turn source.
        missing = {item: count - stock(game.actor, item) for item, count in row["extra"].items()
                   if stock(game.actor, item) < count}
        purchase_cost = 0
        for item, count in missing.items():
            available = sum(stock(shop, item) for shop in game.data["shops"].values() if shop["town"] == row["town"])
            if available >= count:
                purchase_cost += game.cfg["supplies"][item]["price"] * count
                continue
            recipe = game.data["recipes"].get(item)
            turns += (count + recipe["yield"] - 1) // recipe["yield"] if recipe else 2
        if purchase_cost > game.actor["cash"]:
            turns += 1
    earliest = game.data["turn"] + turns
    if not reason and row["kind"] == "survey":
        last = game.actor.get("surveys", {}).get(row["target"])
        if last is not None:
            earliest = max(earliest, last + 4)
    if not reason and earliest >= row["due"]:
        reason = f'最快第 {earliest} 班才能办理，届时委托已截止。'
    return {"earliest_turn": earliest, "blocked": reason}


def player_board(game, routes: list[dict]) -> list[dict]:
    quotes = {route["id"]: route for route in routes}
    return [{**row, "acceptance": acceptance(game, row, quotes)}
            if row["status"] == "open" and row["kind"] != "expedition" and row["town"] == game.actor["town"] else row
            for row in work_board(game)]


def opportunities(game, town: str, lane: str) -> tuple[str, str, list[dict]]:
    d, cfg = game.data, game.cfg
    roles, town_account = cfg["roles"], d["towns"][town]
    local = {key: site for key, site in d["regions"].items() if site["town"] == town}
    if lane == "exploration":
        scout = roles["scout"] if game.resident_town(roles["scout"]) == town else town_account["leader"]
        return scout, "town", [
            {"kind": kind, "target": key, "quantity": 1, "low": amount, "high": amount + 2,
             "label": site["name"], "extra": {}}
            for key, site in list(local.items())[-6:] for kind, amount in (("survey", 2), ("hunt", 4))
            if kind == "survey" or site["population"]]
    if lane in {"craft", "food"}:
        maker = roles["smith" if lane == "craft" else "cook"]
        if d["shops"][maker]["town"] != town:
            return maker, "shop", []
        items = (key for key, recipe in d["recipes"].items()
                 if recipe["maker"] == maker and not stock(d["shops"][maker], key))
        offers = []
        for key in items:
            spec = d["gear"].get(key) or cfg["supplies"][key]
            price = spec["price"]
            if price > 0 and price <= d["shops"][maker]["cash"]:
                offers.append({"kind": "craft", "target": key, "quantity": 1, "low": price,
                               "high": price + 1, "label": spec["name"], "extra": {}})
        return maker, "shop", offers[:12]
    if lane == "trade":
        from .freight import routes
        offers = [{"kind": "freight", "target": route["id"], "quantity": 1,
                   "low": 2, "high": 4, "label": f'{route["item_name"]}送往{route["destination_name"]}', "extra": {}}
                  for route in routes(game) if route["origin"] == town and not route["perishable"]][:8]
        return town_account["leader"], "town", offers
    if lane in {"civic", "defense"}:
        projects = ["canal", "homes"] if lane == "civic" else ["guard"]
        options = []
        for key in projects:
            spec = cfg["projects"][key]
            if (key == "canal" and town_account["canal"]) or (key == "guard" and town_account["guard"] > d["turn"]):
                continue
            material_value = sum(cfg["supplies"][item]["price"] * count for item, count in spec["inputs"].items())
            options.append({"kind": "build", "target": key, "quantity": 1, "low": material_value + 3,
                            "high": material_value + 7, "label": spec["name"], "extra": spec["inputs"],
                            "construction": spec["cost"]})
        return town_account["leader"], "town", options
    return town_account["leader"], "town", []


def within(value, low: int, high: int, default: int) -> int:
    if isinstance(value, str):
        number = re.fullmatch(r"([0-9]{1,3})\s*[金班]?", value.strip())
        value = int(number[1]) if number else None
    return max(low, min(value, high)) if type(value) is int else default


def publish(game, town: str, lane: str) -> bool:
    d = game.data
    active = [row for row in work_board(game) if row["status"] in {"open", "accepted"}]
    if len(active) >= 8 or any(row["town"] == town and row["lane"] == lane for row in active):
        return False
    sponsor, account, choices = opportunities(game, town, lane)
    if not choices:
        return False
    payer = owner(game, {"account": account, "sponsor": sponsor, "town": town})
    choices = [row for row in choices if row["low"] + row.get("construction", 0) <= payer["cash"]]
    if not choices:
        return False
    choices = {f'{spec["kind"]}/{spec["target"]}': {
        **spec, "high": min(spec["high"], payer["cash"] - spec.get("construction", 0))
    } for spec in choices}
    completed = {(row["kind"], row["target"]) for row in work_board(game) if row["kind"] == "survey"
                 and row["town"] == town and row["status"] == "completed" and row["due"] > d["turn"]}
    choices = {key: spec for key, spec in choices.items() if (spec["kind"], spec["target"]) not in completed}
    if not choices:
        return False
    from .freight import routes

    quotes = {route["id"]: route for route in routes(game)} if lane == "trade" else {}
    for spec in choices.values():
        turns, _ = work_time(game, {**spec, "town": town}, quotes)
        spec["min_lead"] = turns + 1

    def validate(answer: dict) -> dict | None:
        opportunity = answer.get("opportunity", answer.get("choice"))
        if opportunity == "wait":
            return {"opportunity": "wait"}
        if not isinstance(opportunity, str) or opportunity not in choices:
            return None
        spec = choices[opportunity]
        reward = within(answer.get("reward"), spec["low"], spec["high"], spec["low"])
        minimum = max(4, spec["min_lead"])
        lead_time = within(answer.get("lead_time"), minimum, max(10, minimum), max(minimum, 7))
        return {"opportunity": opportunity, "reward": reward, "lead_time": lead_time,
                "title": short_text(answer.get("title"), 32), "reason": short_text(answer.get("reason"))}

    first = next(iter(choices))
    if game.providers.get("agent_decision"):
        candidate = {"opportunity": first, "reward": choices[first]["low"], "lead_time": 7,
                     "title": choices[first]["label"], "reason": "用一句话写为什么需要这件事"}
        facts = {"lane": lane, "town": d["towns"][town]["name"], "available_cash": payer["cash"],
                 "opportunity_keys": [*choices, "wait"], "opportunities": choices, "stock": payer["stock"],
                 "response_example": candidate}
        choice = request_decision(game, "agent_decision", sponsor, "publish_commission", facts, validate)
        if choice is None and game.audit and game.audit[-1][-2] == "invalid":
            choice = request_decision(game, "agent_decision", sponsor, "repair_commission",
                                      {**facts, "repair": "请使用列出的机会键和指定 JSON 字段"}, validate)
    else:
        choice = {"opportunity": first, "reward": choices[first]["low"], "lead_time": max(7, choices[first]["min_lead"])}
    if not choice or choice["opportunity"] == "wait":
        return False
    selected = choices[choice["opportunity"]]
    reserved = selected.get("construction", 0)
    payer["cash"] -= choice["reward"] + reserved
    seq = d["commission_seq"] = d.get("commission_seq", 0) + 1
    row = {**selected, "id": f"brief-{seq}", "sponsor": sponsor, "account": account, "town": town, "lane": lane,
           "title": choice.get("title") or selected["label"], "reason": choice.get("reason") or "",
           "reward": choice["reward"], "reserve": reserved, "due": d["turn"] + choice["lead_time"],
           "status": "open", "progress": 0, "source": "agent" if game.providers.get("agent_decision") else "local"}
    work_board(game).append(row)
    game.emit("commission", f'{name_of(game, sponsor)}托管 {row["reward"]} 金，发布「{row["title"]}」。',
              actor=sponsor, role="agent_decision", commission=row["id"])
    return True


def schedule(game) -> None:
    d, c = game.data, game.cfg
    for row in work_board(game):
        if row["status"] in {"open", "accepted"} and row["due"] <= d["turn"]:
            close(game, row, "expired")
    d["commissions"] = [row for row in work_board(game) if row["due"] + 18 >= d["turn"] or
                        row["status"] in {"open", "accepted"}]
    if game.providers.get("agent_decision") and d["turn"] % 3 == 0:
        lanes = ("exploration", "craft", "trade", "civic", "food", "defense")
        cursor = (d["turn"] // 3 - 1) % len(lanes)
        local_markets = [key for key, town in d["towns"].items() if town.get("settlement")]
        town = c["home"]
        lane = lanes[cursor]
        if local_markets and d["turn"] % 6 == 0:
            round_no, index = divmod(d["turn"] // 6 - 1, len(local_markets))
            town = local_markets[index]
            local_lanes = ("exploration", "trade", "civic", "defense")
            lane = local_lanes[round_no % len(local_lanes)]
        publish(game, town, lane)


def publish_chart(game, issue: dict) -> None:
    terms = game.cfg.get("charting")
    if not terms:
        return
    d = game.data
    town = issue["town"]
    site = d["regions"][issue["region"]]
    civic = d["towns"][town]
    active = [row for row in work_board(game) if row["status"] in {"open", "accepted"}]
    if civic["cash"] < terms["reward"] or len(active) >= 8 or any(row.get("chart") and row["town"] == town for row in active):
        return
    scout = game.cfg["roles"]["scout"]
    sponsor = scout if game.resident_town(scout) == town else civic["leader"]
    seq = d["commission_seq"] = d.get("commission_seq", 0) + 1
    civic["cash"] -= terms["reward"]
    row = {"id": f"brief-{seq}", "sponsor": sponsor, "account": "town", "town": town, "lane": "exploration",
           "title": f'绘制{site["name"]}的近路', "label": site["name"], "reason": "边界刚开放，还没有经实地验证的近路。",
           "kind": "survey", "target": issue["region"], "quantity": 1, "progress": 0, "extra": {},
           "reward": terms["reward"], "reserve": 0, "due": d["turn"] + terms["lead_time"],
           "status": "open", "source": "world", "chart": terms["shortcut"]}
    work_board(game).append(row)
    issue["commission"] = row["id"]
    game.emit("commission", f'{name_of(game, sponsor)}从镇库托管 {row["reward"]} 金，征集近路图。',
              actor=sponsor, commission=row["id"], region=row["target"])


def close(game, row: dict, status: str) -> None:
    owner(game, row)["cash"] += row["reward"] + row["reserve"]
    row["reserve"] = 0
    row["status"] = status
    if row["kind"] == "expedition":
        from .expeditions import plan_status, return_demo

        return_demo(game, row)
        plan_status(game, row)
    game.emit("commission_" + status, f'「{row["title"]}」结束，款项已退回发布者。',
              actor=row["sponsor"], commission=row["id"])


def record(game, actor: str, kind: str, target: str, count: int = 1) -> None:
    for row in work_board(game):
        if row["status"] == "accepted" and row.get("assignee") == actor and (row["kind"], row["target"]) == (kind, target):
            row["progress"] = min(row["quantity"], row["progress"] + count)
            break


def access(game, action: str, target: str) -> None:
    game.town_only()
    player = game.actor
    if action == "commission_ask":
        need(target in {"exploration", "craft", "food", "trade", "civic", "defense"}, "没有这个委托方向。")
        if not publish(game, player["town"], target):
            game.emit("commission_wait", "本镇的发布者这班没有符合预算的新差事。", actor=game.player)
        return
    row = next((row for row in work_board(game) if row["id"] == target), None)
    need(row and row["town"] == player["town"] and row["due"] > game.data["turn"], "这张委托不能在这里办理。")
    need(row["kind"] != "expedition" or action == "commission_release", "请在边境远行面板选择任务或交接。")
    if action == "commission_accept":
        need(row["status"] == "open", "这张单已有承接者。")
        need(not any(r["status"] == "accepted" and r["assignee"] == game.player and r["lane"] == row["lane"]
                     for r in work_board(game)), "这一事业已有在办委托。")
        from .freight import routes

        quotes = {route["id"]: route for route in routes(game, game.player)} if row["kind"] == "freight" else {}
        timing = acceptance(game, row, quotes)
        need(not timing["blocked"], timing["blocked"])
        row.update(status="accepted", assignee=game.player)
        game.emit("commission_accept", f'你接下「{row["title"]}」，在第 {row["due"]} 班以前回镇验收。',
                  commission=row["id"])
        return
    need(row["status"] == "accepted" and row["assignee"] == game.player, "这张单没有由你承接。")
    if action == "commission_release":
        close(game, row, "released")
        return
    settle(game, row, game.player, player)


def settle(game, row: dict, actor: str, recipient: dict) -> None:
    payer = owner(game, row)
    if row["kind"] == "build":
        from .world import build
        town = game.data["towns"][row["town"]]
        need(all(stock(recipient, key) >= units for key, units in row["extra"].items()), "工程工料还没集齐。")
        for key, units in row["extra"].items():
            move(recipient, town, key, units)
        town["cash"] += row["reserve"]
        build(game, town, town, row["target"], "", actor)
        row["reserve"] = 0
    else:
        need(row["progress"] >= row["quantity"], "还缺这份委托的实际回执。")
        if row["kind"] == "craft":
            move(recipient, payer, row["target"], row["quantity"])
    row["status"] = "completed"
    recipient["cash"] += row["reward"]
    reputation = recipient.setdefault("reputation", {})
    reputation[row["town"]] = reputation.get(row["town"], 0) + 1
    game.emit("commission_complete", f'{name_of(game, actor)}完成「{row["title"]}」，实际收到 {row["reward"]} 金。',
              actor=actor, commission=row["id"], amount=row["reward"],
              region=row["target"] if row["kind"] in {"survey", "hunt", "expedition"} else "")
    if row.get("chart"):
        sign_chart(game, row, actor)


def sign_chart(game, row: dict, actor: str) -> None:
    from . import expeditions

    key = row["target"]
    region = game.data["regions"][key]
    before = game.travel_turns(region)
    region["charted"] = {"shortcut": row["chart"], "author": actor, "turn": game.data["turn"]}
    after = game.travel_turns(region)
    place = region["name"]
    author = game.people[actor]["name"] if actor in game.people else (
        game.repo.entities.get_agent(actor).get("name", actor))
    game.emit("charted_route", f'{place}近路已登记，现需 {after} 班通行。', actor=actor,
              region=key, commission=row["id"], before=before, after=after)
    focus, _ = choose(game, "story", row["sponsor"], "charted_route", ["pathfinder", "travelers"], {
        "region": place, "author": author, "turns_before": before, "turns_after": after,
        "provisions": game.cost(region), "settled_reward": row["reward"],
    })
    line = (f'{author}带回路图，{place}的近路从这一班起向所有旅人开放。' if focus == "pathfinder"
            else f'{place}的旅人现在可走{author}验证过的近路，行程为 {after} 班。')
    game.emit("chart_chronicle", line, role="story", actor=row["sponsor"], region=key,
              commission=row["id"], focus=focus)
    expeditions.schedule(game)

"""Run the regional economy and turn discoveries into usable geography and craft."""
from __future__ import annotations

import json

from ...llm.request_budget import model_request
from . import combat
from .economy import can_make, expire, give, make, move, need, pay, quote, stock, take, trade
from .progression import configure_region


def name_of(game, actor: str) -> str:
    return "你" if actor == game.player else game.people.get(actor, {}).get("name", actor)


def choose(game, role: str, actor: str, task: str, options: list[str], facts: dict) -> tuple[str, str]:
    provider = game.providers.get(role)
    if not provider:
        return options[0], ""
    system = ("你在一款持续演化的奇幻城镇游戏中。返回 JSON 对象，其中 choice 必须是给定选项之一，"
              "另可提供不超过四十字的 text。只用给定事实，不假造交易、财富或完成的事。")
    context = json.dumps({"task": task, "options": options, "facts": facts, "actor": name_of(game, actor),
                          "goal": game.people.get(actor, {}).get("ultimate_goal", "")}, ensure_ascii=False)
    try:
        with model_request(game.store, role, "frontier_" + task):
            answer = provider.complete_json(system=system, context=context)
        choice = answer.get("choice")
        valid = choice in options
        text = str(answer.get("text") or "").strip()[:40] if valid else ""
        game.audit.append((actor, role, task, system, context, {"choice": choice if valid else None, "text": text},
                           "ok" if valid else "invalid", answer.get("_usage") or {}))
        if valid:
            return choice, text
    except Exception as exc:
        game.audit.append((actor, role, task, system, context, {"error": type(exc).__name__}, "error", {}))
    game.emit("agent_retry", f"{name_of(game, actor)}暂未答复，继续执行已知安排。", actor=actor, role=role)
    return options[0], ""


def advance_world(game) -> None:
    d, c = game.data, game.cfg
    d["turn"] += 1
    turn = d["turn"]
    d["due"] = game.now + c["cadence"]
    for owner in (*d["shops"].values(), *d["actors"].values()):
        expire(owner, turn)
        if wagon := owner.get("wagon"):
            expire(wagon, turn)
    d["ground"] = {key: row for key, row in d["ground"].items() if row["until"] > turn}
    for region in d["regions"].values():
        delay = 3 if region["population"] * 2 < region["capacity"] else 1
        if turn - region["last_visit"] >= delay and region["population"] < region["capacity"]:
            region["population"] += 1
            region["last_visit"] = turn
    for row in d["orders"]:
        if row["status"] in {"open", "reserved"} and row["due"] <= turn:
            end_order(game, row, "expired")
    if turn % 2 == 0:
        run_hunter(game)
        run_market(game)
    if turn % 3 == 0:
        scout = c["roles"]["scout"]
        who = d["actors"][scout]
        choice, _ = choose(game, "agent_decision", scout, "survey", ["survey", "rest"],
                           {"known_regions": len(d["regions"]), "prospects": d["prospects"], "cash": who["cash"]})
        if choice == "survey":
            d["prospects"] = min(4, d["prospects"] + 1)
            game.emit("survey", f"{name_of(game, scout)}从荒野边界带回一处未登记的足迹。", actor=scout, role="agent_decision")
        if turn % 9 == 0:
            settle_towns(game)
    if turn % c["growth_every"] == 0:
        develop(game)
    if turn % 3 == 0:
        supply_workshop(game)
    if turn % 18 == 0:
        improve_frontier(game)


def run_hunter(game) -> None:
    d, c = game.data, game.cfg
    actor_id = c["roles"]["hunter"]
    actor = d["actors"][actor_id]
    if actor["health"] < 6:
        actor["health"] = min(6, actor["health"] + 2)
    shop = d["shops"][c["roles"]["smith"]]
    if actor["durability"] <= 2 and actor["cash"]:
        pay(actor, shop, 1)
        actor["durability"] += 2
    current = d["gear"][actor["gear"]]
    current_grade = current.get("grade", max(1, current["damage"] - 1))
    gear_options = [key for key, spec in d["gear"].items()
                    if spec["price"] and stock(shop, key) and actor["cash"] >= spec["price"] + 4
                    and spec.get("grade", max(1, spec["damage"] - 1)) > current_grade]
    gear_options.sort(key=lambda key: d["gear"][key].get("grade", 1))
    regions = [key for key, r in d["regions"].items() if r["population"] and r["town"] == actor["town"] and
               (r["cost"] <= 2 or d["gear"][actor["gear"]]["trait"] != "plain")]
    affordable = [key for key in regions if
                  stock(actor, "ration") + stock(actor, "jerky") >= game.cost(d["regions"][key])]
    targets = sorted(affordable, key=lambda key: d["regions"][key]["xp"], reverse=actor["gear"] != c["opening_gear"])
    cook = d["shops"][c["roles"]["cook"]]
    purchases = min(3 - stock(actor, "ration"), stock(cook, "ration"), actor["cash"] // c["supplies"]["ration"]["price"])
    if purchases > 0:
        trade(actor, cook, "ration", purchases, c["supplies"]["ration"]["price"], sell=False)
    if not targets:
        targets = [key for key in regions if game.cost(d["regions"][key]) <= stock(actor, "ration") + stock(actor, "jerky")]
    options = [f"buy/{key}" for key in gear_options[-2:]] + [f"hunt/{key}" for key in targets[:4]] + ["rest"]
    choice, _ = choose(game, "agent_decision", actor_id, "hunting", options, {
        "cash": actor["cash"], "health": actor["health"], "gear": actor["gear"], "stock": actor["stock"],
        "targets": {key: [d["regions"][key]["name"], game.cost(d["regions"][key])] for key in targets[:4]}})
    verb, _, key = choice.partition("/")
    if verb == "buy":
        trade(actor, shop, key, 1, d["gear"][key]["price"], sell=False)
        game.equip(actor, key)
        game.emit("npc_gear", f'{name_of(game, actor_id)}买下{d["gear"][key]["name"]}。', actor=actor_id, role="agent_decision")
    elif verb == "hunt":
        region = d["regions"][key]
        game.feed(actor, game.cost(region))
        hunt = combat.begin(key, region, actor)
        for _ in range(24):
            stance = combat.phase(region, hunt)
            trait = d["gear"][actor["gear"]]["trait"]
            profile = combat.weapon_profile(d["gear"][actor["gear"]], actor["durability"])
            allowed = combat.moves(region, hunt, profile["echo_cost"])
            clear = stance not in {"curl", "shell", "veil", "shift"} or trait == {
                "curl": "breaker", "shell": "breaker", "veil": "reveal", "shift": "tracker"}.get(stance)
            act = "observe" if "observe" in allowed else "rest"
            if act != "observe":
                act = "echo" if "echo" in allowed and clear else "probe" if clear else "rest"
                if hunt["shadow"] and clear:
                    act = "probe"
            result, _ = combat.step(region, d["gear"][actor["gear"]], actor["durability"], hunt, act)
            if result:
                break
        actor["health"] = max(1, hunt["health"])
        if result in {"victory", "observed"}:
            game.reward(actor_id, actor, key, result)
        else:
            game.emit("npc_retreat", f'{name_of(game, actor_id)}空手从{region["name"]}回来。', actor=actor_id,
                      role="agent_decision", region=key)
    elif not stock(actor, "ration"):
        # Same once-per-turn local reed resource as a stranded player.
        give(actor, {"ration": 1}, c["supplies"], d["turn"])
    for row in d["orders"]:
        buyer = d["actors"][row["buyer"]]
        if (row["status"] not in {"open", "reserved"} or row.get("seller", actor_id) != actor_id
                or row.get("next_delivery", 0) > d["turn"] or row["town"] != actor["town"]
                or stock(actor, row["item"]) < row["units"]):
            continue
        if sum(buyer["stock"].values()) + row["units"] > buyer["capacity"]:
            continue
        decision, _ = choose(game, "agent_decision", actor_id, "deliver", ["deliver", "hold"], {
            "item": row["item"], "units": row["units"], "price": row["price"], "stock": stock(actor, row["item"]),
            "market": {key: quote(shop, row["item"], c["supplies"]) for key, shop in d["shops"].items()
                       if shop["town"] == actor["town"]}})
        if decision == "deliver":
            fulfill_order(game, row, actor_id, actor)
    for item, count in sorted(actor["stock"].items()):
        if item in {"ration", "jerky"} or item not in c["supplies"] or not count:
            continue
        candidates = [(quote(vendor, item, c["supplies"]), key) for key, vendor in d["shops"].items()
                      if vendor["town"] == actor["town"]]
        (price, demand), vendor = max(candidates, key=lambda row: (bool(row[0][1]), row[0][0]))
        units = min(count, demand)
        if units:
            trade(actor, d["shops"][vendor], item, units, price, sell=True)
            game.emit("npc_trade", f'{name_of(game, actor_id)}卖出{game.describe({item: units})}，收到 {price * units} 金。',
                      actor=actor_id, role="agent_decision", vendor=vendor, goods={item: units})


def run_market(game) -> None:
    d, c = game.data, game.cfg
    cook_id, smith_id = c["roles"]["cook"], c["roles"]["smith"]
    cook, smith = d["shops"][cook_id], d["shops"][smith_id]
    town = d["towns"][c["home"]]
    if d["turn"] % 6 == 0:
        municipal_orders(game, town, cook, smith)
    # A household buys a portion only when someone can eat it and can pay for it.
    if stock(cook, "soup") and town["cash"] >= 3 and (d["turn"] % 4 == 0 or
            any(p["health"] < 6 for p in d["actors"].values() if p["town"] == c["home"])):
        pay(town, cook, 3)
        take(cook, {"soup": 1})
    if stock(cook, "grain") < 2:
        farm = next((shop for shop in d["shops"].values() if shop["town"] != c["home"] and stock(shop, "grain")), None)
        if farm:
            units = min(4, stock(farm, "grain"), cook["cash"])
            if units:
                trade(cook, farm, "grain", units, 1, sell=False)
    for actor, shop in [(cook_id, cook), (smith_id, smith)]:
        # One paid work shift per resident. Keep stock below locally useful quantities.
        options = [key for key, rec in d["recipes"].items()
                   if rec["maker"] == actor and stock(shop, key) < rec.get("target_stock", 2)
                   and (key != "bell" or not stock(shop, key)) and can_make(shop, rec)]
        if not options:
            continue
        options.sort(key=lambda key: (key not in d["gear"], d["gear"].get(key, {}).get("made", 0), stock(shop, key), key))
        choice, _ = choose(game, "agent_decision", actor, "production", options + ["wait"],
                           {"cash": shop["cash"], "inventory": shop["stock"], "recipes": {
                               key: d["recipes"][key] for key in options[:12]}})
        if choice != "wait":
            recipe = d["recipes"][choice]
            make(shop, town, choice, recipe, c["supplies"], d["turn"])
            if choice in d["gear"]:
                d["gear"][choice]["made"] = d["gear"][choice].get("made", 0) + recipe["yield"]
            game.emit("production", f'{name_of(game, actor)}制成{game.describe({choice: recipe["yield"]})}。',
                      actor=actor, role="agent_decision", goods={choice: recipe["yield"]})


def municipal_orders(game, town: dict, cook: dict, smith: dict) -> None:
    """Pay actual input/output on working-capital orders placed by the town."""
    d, c = game.data, game.cfg
    recipe = d["recipes"]["ration"]
    reserve = max(0, 4 - stock(town, "ration"))
    if reserve >= 2 and stock(town, "grain") >= town["households"] * 2 + 2:
        if stock(cook, "ration") >= 2 and town["cash"] >= 4:
            trade(town, cook, "ration", 2, 2, sell=False)
        elif town["cash"] >= 3:
            # Delivered grain and the wage advance are both accounted for.
            move(town, cook, "grain", 2)
            pay(town, cook, 3)
            make(cook, town, "ration", recipe, c["supplies"], d["turn"])
            move(cook, town, "ration", 2)
            game.emit("public_order", "镇库付三金、两粮给食铺，收到两份护路口粮。",
                      actor=c["roles"]["steward"], role="agent_decision", goods={"ration": 2})
    if stock(town, "ration") > 2:
        take(town, {"ration": 1})
        if game.data["prospects"] < 4:
            game.data["prospects"] += 1
        game.emit("provision", f'{name_of(game, c["roles"]["scout"])}领一份护路口粮补勘边界。',
                  actor=c["roles"]["scout"], role="agent_decision")
    if d["turn"] % 12 == 0 and stock(town, "plank") < 8 and stock(smith, "plank") >= 2 and town["cash"] >= 6:
        trade(town, smith, "plank", 2, 3, sell=False)
        game.emit("public_order", "镇库实付六金储备两块木板。", actor=c["roles"]["steward"],
                  role="agent_decision", goods={"plank": 2})
    if d["turn"] % 12 == 0 and stock(smith, "plank") < 2 and stock(smith, "log") < 2 and smith["cash"] >= 4:
        woods = next((shop for shop in d["shops"].values() if shop is not smith and stock(shop, "log") >= 2), None)
        if woods:
            trade(smith, woods, "log", 2, 2, sell=False)

def settle_towns(game) -> None:
    d, c = game.data, game.cfg
    d["season"] += 1
    for key, town in d["towns"].items():
        households = town["households"]
        missing = max(0, households * 3 - stock(town, "grain"))
        take(town, {"grain": min(stock(town, "grain"), households * 3)})
        if d["season"] % 4:
            crop = max(0, households * 4 + 6 * int(town["canal"]) - 6 * len(town["labor"]))
            give(town, {"grain": min(max(0, 120 - stock(town, "grain")), crop)}, c["supplies"], d["turn"])
            if key in d["shops"]:
                farm = d["shops"][key]
                move(town, farm, "grain", min(max(0, stock(town, "grain") - households * 3), max(0, 16 - stock(farm, "grain"))))
        town["labor"] = []
        town["short"] = town.get("short", 0) + 1 if missing else 0
        if town["short"] >= 2 and town["households"] > 2:
            for destination in d["towns"].values():
                if destination is not town and destination["households"] < destination["homes"] and stock(destination, "grain") >= 6:
                    town["households"] -= 1
                    destination["households"] += 1
                    game.emit("migration", f'{town["name"]}一户搬到了{destination["name"]}。', town=key)
                    break
    steward = c["roles"]["steward"]
    for key, town in d["towns"].items():
        options = ["reserve"]
        for project in ("canal", "homes"):
            if (project == "canal" and town["canal"]) or (project == "homes" and town["homes"] > town["households"] + 1):
                continue
            if can_fund(town, c["projects"][project]):
                options.insert(0, project)
        if len(options) > 1:
            choice, _ = choose(game, "agent_decision", town.get("leader", steward), "town_investment", options,
                               {"town": key, "households": town["households"], "grain": stock(town, "grain"),
                                "cash": town["cash"], "material": town["stock"]})
            if choice != "reserve":
                build(game, town, town, choice, "", town.get("leader", steward))
        game.emit("harvest", f'{town["name"]}季末余粮 {stock(town, "grain")}，现有 {town["households"]} 户。',
                  actor=steward, town=key)


def develop(game) -> None:
    d, c = game.data, game.cfg
    steward, smith_id = c["roles"]["steward"], c["roles"]["smith"]
    fresh = [key for key in c["biome_order"] if not any(r["biome"] == key for r in d["regions"].values())]
    rotation = d["growth"] % len(c["biome_order"])
    recurring = c["biome_order"][rotation:] + c["biome_order"][:rotation]
    options = (fresh or recurring) + ["observe"]
    if not d["prospects"] and d.get("dry_survey", 0):
        d["prospects"] = 1
        game.emit("survey", "退水后的河滩露出一条可以踏勘的支路。")
    d["dry_survey"] = int(not d["prospects"])
    evidence = {"surveys": d["prospects"], "regions": len(d["regions"]),
                "usage": {key: r["capacity"] - r["population"] for key, r in list(d["regions"].items())[-6:]},
                "towns": {key: {"food": stock(row, "grain"), "people": row["households"]} for key, row in d["towns"].items()},
                "workshop": d["shops"][smith_id]["stock"]}
    valid = options[:-1] if d["prospects"] >= 2 else options if d["prospects"] else ["observe"]
    agenda, _ = choose(game, "director", steward, "regional_agenda", valid, evidence)
    if agenda == "observe":
        d["deferrals"] = d.get("deferrals", 0) + 1
        if d["deferrals"] < 2 or not d["prospects"]:
            game.emit("agenda", "边界勘察与沿线补给仍在复查。", actor=steward, role="director")
            return
        agenda = options[0]
    d["deferrals"] = 0
    d["prospects"] -= 1
    number = d["growth"] + 1
    opt = c["biomes"][agenda]["names"]
    local_name, _ = choose(game, "god", steward, "form_new_region", opt,
                           {"biome": agenda, "index": number, "planned_parent": list(d["regions"])[-1], **evidence})
    d["growth"] = number
    name = f"{local_name} · {number}"
    key = f"wild-{number}"
    town = c["home"] if number <= 2 else list(d["towns"])[(number - 3) % len(d["towns"])]
    r = game.region({"name": name, "biome": agenda, "town": town, "cost": min(4, 2 + (number + 1) // 2),
                     "parent": list(d["regions"])[-1], "discovered_at": d["turn"], "point": [0.57 + (number % 3) * .16, .17 + (number % 4) * .21]})
    configure_region(c, r, number)
    # Raise the ceiling gradually while preserving a usable baseline build.
    if number > 2:
        introduce_subspecies(game, r, number)
        cycle = number % 3
        if cycle == 0:
            r["pattern"] = [*r["pattern"], "strike"]
        elif cycle == 1:
            r["pattern"] = [*r["pattern"], "rest"]
        else:
            r["pattern"] = r["pattern"][1:] + r["pattern"][:1]
    r["hp"] += min(9, (number - 1) // 2)
    r["xp"] += number
    d["regions"][key] = r
    issue = {"region": key, "town": town, "opened": d["turn"], "topic": agenda, "gear": f"gear-{number}"}
    d["issues"].append(issue)
    game.emit("agenda", f'根据勘察回报，{name_of(game, steward)}把{name}列入沿线发展议程。',
              actor=steward, role="director", **issue)
    game.emit("region", f'新猎场{name}已通行，可由{d["towns"][town]["name"]}出发。',
              actor=steward, role="god", **issue)
    research(game, r, number, key)
    focus, _ = choose(game, "story", steward, "chronicle", ["traveler", "naturalist"], {
        "found": name, "town": d["towns"][town]["name"], "cost": game.cost(r), "observed": evidence["surveys"],
        "beast": r["beast"], "trace": r["description"], "research": d["gear"][f"gear-{number}"]["name"]})
    line = (f'向导的勘察让{name}出现在{d["towns"][town]["name"]}的路图上。往返需准备 {game.cost(r)} 份口粮。'
            if focus == "traveler" else f'{name}留下了{r["beast"]}的活动迹象。{r["description"]}')
    game.emit("chronicle", line, actor=steward, role="story", region=key, focus=focus)


def supply_workshop(game) -> None:
    d, c = game.data, game.cfg
    smith_id, scout_id = c["roles"]["smith"], c["roles"]["scout"]
    smith, scout = d["shops"][smith_id], d["actors"][scout_id]
    recent = [issue for issue in reversed(d["issues"][-6:]) if not issue.get("sampled") and issue.get("gear")]
    if not recent:
        return
    town = d["towns"][scout["town"]]
    if stock(town, "ration") < 1:
        return
    # Towns can dispatch a paid survey shift with an existing ration.
    options = [issue["region"] for issue in recent] + ["wait"]
    choice, _ = choose(game, "agent_decision", scout_id, "collect_material", options, {
        "rations": stock(town, "ration"), "workshop_cash": smith["cash"],
        "sites": {issue["region"]: d["regions"][issue["region"]]["name"] for issue in recent}})
    if choice == "wait":
        return
    issue = next(issue for issue in recent if issue["region"] == choice)
    recipe = d["recipes"][issue["gear"]]
    sample = next(item for item in recipe["inputs"] if item != "plank")
    take(town, {"ration": 1})
    # A newly surveyed population carries one recoverable field specimen.
    give(smith, {sample: 1}, c["supplies"], d["turn"])
    if not stock(smith, "plank") and stock(town, "plank"):
        move(town, smith, "plank", 1)
    if smith["cash"] < recipe["wage"] and scout["cash"] >= recipe["wage"] - smith["cash"]:
        pay(scout, smith, recipe["wage"] - smith["cash"])
    issue["sampled"] = True
    game.emit("field_sample", f'{name_of(game, scout_id)}用一份实粮完成野外取样，给工坊带回{game.describe({sample: 1})}。',
              actor=scout_id, role="agent_decision", region=choice, item=sample)


def introduce_subspecies(game, region: dict, number: int) -> None:
    d, c = game.data, game.cfg
    steward = c["roles"]["steward"]
    prefixes = c["subspecies"]
    rotation = (number - 3) % len(prefixes)
    options = prefixes[rotation:] + prefixes[:rotation]
    prefix, _ = choose(game, "god", steward, "new_subspecies", options, {
        "origin": region["beast"], "biome": region["biome"], "place": region["name"],
        "patterns": region["pattern"], "regions": len(d["regions"])})
    region["beast"] = prefix + region["beast"]
    material = f"sample-{number}"
    source = next(iter(region["drops"]))
    source_spec = c["supplies"][source]
    spec = {"name": f'{region["beast"]}标本 · {number}', "price": source_spec["price"] + 1}
    d.setdefault("materials", {})[material] = spec
    c["supplies"][material] = spec
    region["drops"] = {material: 1, **region["drops"]}


def research(game, region: dict, number: int, region_id: str) -> None:
    d, c = game.data, game.cfg
    smith_id = c["roles"]["smith"]
    smith = d["shops"][smith_id]
    preferred = {"salt": "breaker", "high": "tracker", "mist": "reveal", "reed": "steady"}[region["biome"]]
    trait, _ = choose(game, "god", smith_id, "design_equipment",
                      [preferred] + [key for key in c["traits"] if key != preferred],
                      {"beast": region["beast"], "pattern": region["pattern"], "drops": region["drops"],
                       "stock": smith["stock"], "previous": list(d["gear"])[-3:]})
    detail = c["traits"][trait]
    item = f"gear-{number}"
    material = next(iter(region["drops"]))
    inputs = {material: 1, "plank": 1}
    wage = 2 + min(3, number // 3)
    grade = min(5, 2 + number // 3)
    price = sum(c["supplies"][resource]["price"] * n for resource, n in inputs.items()) + wage + 4
    d["gear"][item] = {"name": f'{detail["name"]}杖 · {number}', "description": detail["description"],
                       "generation": number, "grade": grade, "damage": 1 + grade,
                       "durability": 6 + 2 * grade, "trait": trait, "price": price}
    d["recipes"][item] = {"maker": smith_id, "inputs": inputs, "yield": 1, "wage": wage, "target_stock": 1}
    smith["demand"][material] = max(3, smith["demand"].get(material, 0))
    game.emit("research", f'{name_of(game, smith_id)}公布了{d["gear"][item]["name"]}的图样，需要{game.describe(inputs)}。',
              actor=smith_id, role="god", item=item, region=region_id, ingredients=inputs)


def improve_frontier(game) -> None:
    d, c = game.data, game.cfg
    scout = c["roles"]["scout"]
    key, town = c["home"], d["towns"][c["home"]]
    camps = [site for site, row in d["regions"].items() if row["town"] == key and row["camp"]]
    if camps and town["households"] >= 8 and stock(town, "grain") >= 24:
        site = camps[-1]
        if can_fund(town, c["projects"]["outpost"]):
            choice, _ = choose(game, "agent_decision", scout, "found_settlement", ["found", "wait"], {
                "name": d["regions"][site]["name"], "households": town["households"], "grain": stock(town, "grain"),
                "available_assets": town["stock"]})
            if choice == "found":
                found(game, town, town, site, scout)
                return
    if not camps and can_fund(town, c["projects"]["warehouse"]):
        visited = [site for site, row in d["regions"].items() if row["town"] == key and row["last_visit"] >= 0]
        if visited:
            choice, _ = choose(game, "agent_decision", scout, "site_investment", visited[:4] + ["wait"],
                               {"town": town["name"], "cash": town["cash"], "stock": town["stock"]})
            if choice != "wait":
                build(game, town, town, "warehouse", choice, scout)


def found(game, owner: dict, town: dict, site: str, actor: str) -> None:
    d, c = game.data, game.cfg
    region = d["regions"].get(site)
    spec = c["projects"]["outpost"]
    need(region and region["camp"] and f"camp-{site}" not in d["towns"] and d["towns"][region["town"]] is town,
         "先在本镇辖区建一座前哨野仓。")
    need(town["households"] >= 8 and stock(town, "grain") >= 24, "需要有粮食保障的两户愿意迁居。")
    need(can_fund(owner, spec), "建镇工程需要更多物资或工钱。")
    name = region["name"] + "营"
    new = {"name": name, "point": region["point"], "cash": 0, "stock": {}, "households": 2, "homes": 2,
           "leader": c["roles"]["scout"], "canal": False, "guard": 0, "pacts": [], "plots": {}, "labor": []}
    take(owner, spec["inputs"])
    pay(owner, new, spec["cost"])
    move(town, new, "grain", 6)
    town["households"] -= 2
    place = f"camp-{site}"
    d["towns"][place] = new
    new["point"] = [max(.05, region["point"][0] - .08), min(.92, region["point"][1] + .08)]
    region.update(town=place, parent="")
    game.emit("found", f'两户从{town["name"]}迁到{name}，带走六粮，开始经营自己的聚落。',
              actor=actor, role="agent_decision" if actor != game.player else "", town=place, region=site)


def can_fund(owner: dict, spec: dict) -> bool:
    return owner["cash"] >= spec["cost"] and all(stock(owner, key) >= n for key, n in spec["inputs"].items())


def civic(game, target: str) -> None:
    game.town_only()
    p, d, c = game.actor, game.data, game.cfg
    key, _, site = target.partition("/")
    town = d["towns"][p["town"]]
    need(key in c["projects"], "这里没有该计划。")
    if key == "outpost":
        found(game, p, town, site, game.player)
        advance_world(game)
        return
    if key == "warehouse":
        r = d["regions"].get(site)
        need(r and r["town"] == p["town"] and not r["camp"], "请选择镇辖内还没有仓的猎场。")
    elif key == "pact":
        need(site in d["towns"] and site != p["town"] and site not in town["pacts"], "请选择尚未互济的邻镇。")
        neighbor = d["towns"][site]
        if neighbor["cash"] < 2:
            need(False, "邻镇无法承担互济义务。")
        choice, _ = choose(game, "agent_decision", neighbor["leader"], "treaty", ["accept", "decline"],
                           {"grain": stock(neighbor, "grain"), "from": p["town"], "offer": 6})
        if choice == "decline":
            game.emit("decline", f'{neighbor["name"]}拒绝了互济约。', actor=neighbor["leader"], role="agent_decision")
            return
    build(game, p, town, key, site, game.player)
    advance_world(game)


def build(game, owner: dict, town: dict, key: str, site: str, actor: str) -> None:
    d, c = game.data, game.cfg
    spec = c["projects"][key]
    need(key != "canal" or not town["canal"], "水渠已经修好。")
    need(can_fund(owner, spec), "工料或工钱不足。")
    if key == "pact":
        move(owner, d["towns"][site], "grain", spec["inputs"]["grain"])
    else:
        take(owner, spec["inputs"])
    pay(owner, d["actors"][c["roles"]["scout"]], spec["cost"])
    if key == "canal":
        town["canal"] = True
    elif key == "homes":
        town["homes"] += 2
    elif key == "warehouse":
        d["regions"][site]["camp"] = True
    elif key == "guard":
        town["guard"] = max(town["guard"], d["turn"] + 1) + 3
        town["labor"].append(key)
    elif key == "pact":
        town["pacts"].append(site)
        town["guard"] = max(town["guard"], d["turn"] + 1) + 6
    town["plots"][key] = town["plots"].get(key, 0) + 1
    game.emit("project", f'{town["name"]}完成{spec["name"]}。', actor=actor, project=key, site=site)


def end_order(game, row: dict, status: str) -> None:
    buyer = game.data["actors"][row["buyer"]]
    buyer["cash"] += row.pop("held")
    row["status"] = status
    game.emit("order", "委托已结束，未交货的托管款已退回。", actor=row["buyer"], order=row["id"], status=status)


def order(game, action: str, target: str, quantity: int) -> None:
    game.town_only()
    d, p, c = game.data, game.actor, game.cfg
    if action in {"post", "supply"}:
        need(target in c["supplies"], "没有这种货物。")
        price = c["supplies"][target]["price"]
        installments = 3 if action == "supply" else 1
        held = price * quantity * installments
        need(p["cash"] >= held and sum(row["status"] in {"open", "reserved"} for row in d["orders"]) < 20, "托管金额或委托数量已达可用上限。")
        p["cash"] -= held
        key = f'order-{game.revision + 1}'
        d["orders"].append({"id": key, "buyer": game.player, "town": p["town"], "item": target, "units": quantity,
                            "status": "open", "price": price, "held": held, "installments": installments,
                            "next_delivery": d["turn"], "due": d["turn"] + (3 if installments > 1 else 6)})
        game.emit("order", f'你托管 {held} 金，求购{game.describe({target: quantity})}。', order=key)
        return
    row = next((row for row in d["orders"] if row["id"] == target), None)
    need(row and row["town"] == p["town"] and row["status"] in {"open", "reserved"}, "这笔委托已结束或不在本镇。")
    if action == "cancel":
        need(row["buyer"] == game.player and row["status"] == "open", "这笔委托现在不能撤回。")
        end_order(game, row, "cancelled")
    elif action == "accept":
        need(row["buyer"] != game.player and row["status"] == "open", "委托已有人接或由你发出。")
        row.update(status="reserved", seller=game.player)
    elif action == "deliver":
        need(row["buyer"] != game.player and row.get("seller", game.player) == game.player, "没有交付权限。")
        fulfill_order(game, row, game.player, p)


def fulfill_order(game, row: dict, seller: str, actor: dict) -> None:
    d = game.data
    buyer = d["actors"][row["buyer"]]
    need(game.data["turn"] >= row.get("next_delivery", 0), "尚未到下一次交割的班期。")
    need(sum(buyer["stock"].values()) + row["units"] <= buyer["capacity"], "买家行囊装不下，资金仍由委托托管。")
    move(actor, buyer, row["item"], row["units"])
    amount = row["price"] * row["units"]
    row["held"] -= amount
    actor["cash"] += amount
    row["installments"] = row.get("installments", 1) - 1
    row["seller"] = seller
    if row["installments"]:
        row.update(status="reserved", due=d["turn"] + 3, next_delivery=d["turn"] + 1)
    else:
        row["status"] = "delivered"
    game.emit("order", f'委托交付了{game.describe({row["item"]: row["units"]})}。', actor=seller, order=row["id"], status="delivered")

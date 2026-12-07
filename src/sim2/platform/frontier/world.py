"""Run the regional economy and turn discoveries into usable geography and craft."""
from __future__ import annotations

from . import basic_stock, charters, chronicle, combat, commissions, construction, diplomacy, expeditions, freight, habitats, recycling, roadworks, settlements
from .agent_context import production_options, workshop_supply
from .decisions import choose, choose_production, merchant_resident, name_of, reflect, request_decision
from .economy import can_make, expire, give, make, move, need, pay, stock, take, trade
from .progression import add_sample_demand, configure_region, improve_gear


def advance_world(game) -> None:
    d, c = game.data, game.cfg
    d["turn"] += 1
    turn = d["turn"]
    reflect(game)
    d["due"] = game.now + c["cadence"]
    settlements.connect_legacy(game)
    for owner in (*d["shops"].values(), *d["actors"].values()):
        expire(owner, turn)
        if wagon := owner.get("wagon"):
            expire(wagon, turn)
    d["ground"] = {key: row for key, row in d["ground"].items() if row["until"] > turn}
    commissions.schedule(game)
    freight.advance(game)
    recycling.circulate(game)
    recycling.clear_workshops(game)
    recycling.buy_merchant_surplus(game)
    roadworks.expire(game)
    diplomacy.advance(game)
    if charters.roads(game):
        charters.advance(game)
        charters.npc_manage(game)
    if turn % 9 == 0 and game.providers.get("agent_decision"):
        diplomacy.npc_council(game)
    commerce = c.get("commerce", {})
    if game.providers.get("agent_decision") or commerce and turn >= commerce["from_turn"]:
        freight.npc_dispatch(game, regular=turn % 6 == 0)
    if c.get("construction"):
        construction.advance(game)
    for region in d["regions"].values():
        delay = 3 if region["population"] * 2 < region["capacity"] else 1
        if turn - region["last_visit"] >= delay and region["population"] < region["capacity"]:
            region["population"] += 1
            region["last_visit"] = turn
    for row in d["orders"]:
        if row["status"] in {"open", "reserved"} and row["due"] <= turn:
            end_order(game, row, "expired")
    restocked = basic_stock.refill(game) if turn % 2 == 0 else set()
    journey = expeditions.resident_journey(game, c["roles"]["hunter"])
    if turn % 2 == 0 or journey and journey["eta"] <= turn:
        run_hunter(game)
    if turn % 2 == 0:
        run_market(game, restocked)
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
    expeditions.schedule(game)


def run_hunter(game) -> None:
    d, c = game.data, game.cfg
    actor_id = c["roles"]["hunter"]
    actor = d["actors"][actor_id]
    journey = expeditions.resident_journey(game, actor_id)
    if journey:
        site = d["regions"][journey["target"]]
        if site["town"] != actor["town"]:
            commissions.close(game, journey, "released")
            return
        if journey["eta"] > d["turn"]:
            return
        if journey["option"] == "supply":
            expeditions.finish(game, journey, actor_id, actor)
            return
        journey.pop("eta")
        if site["population"]:
            hunt_creature(game, actor_id, actor, journey["target"], "", collect=False)
            if journey["progress"] and (journey["option"] == "trial" or stock(actor, journey["specimen"])):
                expeditions.finish(game, journey, actor_id, actor)
        expeditions.return_demo(game, journey)
        return
    if actor["health"] < combat.MAX_HEALTH:
        actor["health"] = min(combat.MAX_HEALTH, actor["health"] + 2)
    shop = d["shops"][c["roles"]["smith"]]
    if actor["durability"] <= 2 and actor["cash"]:
        pay(actor, shop, 1)
        actor["durability"] += 2
    current = d["gear"][actor["gear"]]
    current_grade = current.get("grade", max(1, current["damage"] - 1))
    open_trial = expeditions.local_brief(game, actor["town"]) or {}
    trial_gear = open_trial.get("gear") if open_trial.get("focus") == "trial" and open_trial["status"] == "open" else None
    regions = [key for key, r in d["regions"].items() if r["population"] and r["town"] == actor["town"] and
               (r["cost"] <= 2 or d["gear"][actor["gear"]]["trait"] != "plain")]
    affordable = [key for key in regions if
                  stock(actor, "ration") + stock(actor, "jerky") >= game.cost(d["regions"][key])]
    targets = sorted(affordable, key=lambda key: d["regions"][key]["xp"], reverse=actor["gear"] != c["opening_gear"])
    cook = d["shops"][c["roles"]["cook"]]
    upgrade_budget = actor["cash"] - 4
    retail_rations = basic_stock.retail_available(game, c["roles"]["cook"], "ration")
    purchases = min(3 - stock(actor, "ration"), retail_rations, actor["cash"] // c["supplies"]["ration"]["price"])
    if purchases > 0:
        trade(actor, cook, "ration", purchases, c["supplies"]["ration"]["price"], sell=False)
        game.emit("market_sale", f'{name_of(game, actor_id)}从食铺买下{game.describe({"ration": purchases})}。',
                  actor=actor_id, role="agent_decision", vendor=c["roles"]["cook"], buyer=actor_id, direction="buy",
                  goods={"ration": purchases}, amount=purchases * c["supplies"]["ration"]["price"])
    upgrade_budget = min(upgrade_budget, actor["cash"])
    clearance = recycling.workshop_offers(game, actor["town"])
    space = sum(actor["stock"].values()) < actor["capacity"]
    gear_options = {}
    for key, spec in sorted(d["gear"].items(), key=lambda pair: pair[1].get("grade", 1)):
        if key == actor["gear"] or (key != trial_gear and spec.get("grade", max(1, spec["damage"] - 1)) <= current_grade):
            continue
        if space and key in clearance and clearance[key]["price"] <= upgrade_budget:
            gear_options[key] = (clearance[key]["price"], "recycling")
        elif spec["price"] and stock(shop, key) and spec["price"] <= upgrade_budget:
            gear_options[key] = (spec["price"], "workshop")
    if not targets:
        targets = [key for key in regions if game.cost(d["regions"][key]) <= stock(actor, "ration") + stock(actor, "jerky")]
    paths = [f"hunt/{key}" for key in targets[:4]]
    work = {}
    if game.providers.get("agent_decision"):
        paths += [f"hunt/{key}/{trail}" for key in targets[:4]
                  for trail in c["biomes"][d["regions"][key]["biome"]].get("trails", {})]
    for row in commissions.work_board(game):
        site = d["regions"].get(row["target"])
        if (not (game.providers.get("agent_decision") or row.get("chart"))
                or row["kind"] not in {"survey", "hunt"} or row["town"] != actor["town"] or not site
                or (row["status"] != "open" and not (row["status"] == "accepted" and row.get("assignee") == actor_id))
                or site["town"] != actor["town"] or row["due"] <= d["turn"]
                or row["kind"] == "hunt" and row["target"] not in targets
                or game.cost(site) > stock(actor, "ration") + stock(actor, "jerky")):
            continue
        work[f'commission/{row["id"]}'] = row
    expedition_work = expeditions.resident_options(game, actor_id, actor)
    trade_offers = {}
    commerce = c.get("commerce", {})
    if commerce and d["turn"] >= commerce["from_turn"]:
        trade_offers = {row["id"]: row for row in freight.consignments(game, actor_id)[:3]}
    upgrades = equipment_choices(game, actor, current, gear_options)
    review_threshold = c.get("gear_buyback", {}).get("npc_upgrade_xp", 0)
    committed = any(row["status"] == "accepted" for row in work.values())
    review = bool(basic_stock.rules(game) and review_threshold and actor["health"] >= 5 and not committed
                  and actor["xp"] - actor.get("last_upgrade_xp", 0) >= review_threshold
                  and any(detail["new_hunts"] for detail in upgrades.values()))
    if review:
        options = [key for key, detail in upgrades.items() if detail["new_hunts"]]
    else:
        options = [*work, *expedition_work, *trade_offers, *upgrades, *paths, "rest"]
    inbound = freight.reserved_stock(game)
    shops = [key for key, vendor in d["shops"].items() if vendor["town"] == actor["town"]]
    sale_items = {item for key in targets[:4] for item in d["regions"][key]["drops"]}
    sale_items.update(item for key in targets[:4] for trail in c["biomes"][d["regions"][key]["biome"]].get("trails", {}).values()
                      for item in trail.get("drops", {}))
    buyers = {}
    for item in sorted(sale_items):
        (price, demand), vendor = local_sale_quote(game, shops, item, inbound)
        buyers[item] = {"vendor": vendor, "unit_price": price, "quantity_limit": demand}
    choice, _ = choose(game, "agent_decision", actor_id, "hunting", options, {
        "cash": actor["cash"], "health": actor["health"], "gear": actor["gear"], "stock": actor["stock"],
        "equipment_review": review, "upgrades": upgrades,
        "export_offers": {key: {"item": row["item"], "units": row["units"],
                                "net_pay": row["units"] * row["bid"] - row["fee"], "turns": row["turns"]}
                          for key, row in trade_offers.items()},
        "weapon": {"trait": current["trait"], "remaining_durability": actor["durability"]},
        "quotes_if_goods_are_sold_after_the_hunt": buyers,
        "commissions": {key: {"action": row["kind"], "site": d["regions"][row["target"]]["name"],
                               "reward": row["reward"], "due": row["due"],
                               "provisions": game.cost(d["regions"][row["target"]])} for key, row in work.items()},
        "expeditions": {key: {"option": option, "site": row["label"], "payout": row["reward"],
                              "rations_to_deliver": row["ration_count"] if option == "supply" else 0,
                              "provisions": game.cost(d["regions"][row["target"]]), "specimen": row.get("specimen"),
                              "trial_instruction": row.get("instruction"),
                              "workshop_demo_durability": expeditions.demo_durability(game, row) if option == "trial" else None,
                              "beast": d["regions"][row["target"]]["beast"], "due": row["due"],
                              "pattern": d["regions"][row["target"]]["pattern"],
                              "beast_hp": d["regions"][row["target"]]["hp"]}
                        for key, (row, option) in expedition_work.items()},
        "targets": {key: {"name": site["name"], "provisions": game.cost(site),
                         "beast_hp": site["hp"], "pattern": site["pattern"], "rush_damage": site.get("rush_damage"),
                         "drops": site["drops"], "trails": c["biomes"][site["biome"]].get("trails", {})}
                    for key in targets[:4] if (site := game.hunting_ground(key))}})
    if choice in expedition_work:
        row, option = expedition_work[choice]
        expeditions.depart(game, row, option, actor_id, actor)
        return
    if choice in trade_offers:
        freight.dispatch(game, actor_id, "actor", choice, trade_offers[choice]["units"], consignment=True)
        return
    verb, _, key = choice.partition("/")
    brief = work.get(choice)
    if brief:
        if brief["status"] == "open":
            game.emit("commission_accept", f'{name_of(game, actor_id)}接下「{brief["title"]}」。',
                      actor=actor_id, role="agent_decision", commission=brief["id"])
        brief.update(status="accepted", assignee=actor_id)
        verb, key = "hunt", brief["target"]
    if verb == "buy":
        previous = actor["gear"]
        price, counter = gear_options[key]
        if counter == "recycling":
            recycling.buy_clearance(game, actor, key, 1, resident=actor_id)
        else:
            trade(actor, shop, key, 1, price, sell=False)
        game.equip(actor, key)
        actor["last_upgrade_xp"] = actor["xp"]
        game.emit("npc_gear", f'{name_of(game, actor_id)}买下{d["gear"][key]["name"]}。', actor=actor_id, role="agent_decision")
        if counter == "workshop":
            game.events[-1].update(vendor=c["roles"]["smith"], buyer=actor_id, direction="buy", goods={key: 1}, amount=price)
        merchant = c.get("gear_buyback", {}).get("merchant")
        if basic_stock.rules(game) and merchant and d["shops"][merchant]["town"] == actor["town"]:
            quote = game.buyback_quotes(merchant, actor).get(previous)
            if quote and quote["available"]:
                game.recycle_weapon(merchant, previous, 1, resident=actor_id)
            elif recycling.quote(game, actor, previous):
                recycling.accept(game, actor, previous, 1, resident=actor_id)
    elif verb == "hunt":
        key, _, trail = key.partition("/")
        region = game.hunting_ground(key, trail)
        game.feed(actor, game.cost(region))
        if brief and brief["kind"] == "survey":
            site = d["regions"][key]
            site["visits"] = site.get("visits", 0) + 1
            d["prospects"] = min(4, d["prospects"] + 1)
            commissions.record(game, actor_id, "survey", key)
            game.emit("npc_survey", f'{name_of(game, actor_id)}在{region["name"]}实地记录了足迹。',
                      actor=actor_id, role="agent_decision", region=key)
            commissions.settle(game, brief, actor_id, actor)
            return
        result = hunt_creature(game, actor_id, actor, key, trail)
        if brief and result == "victory":
            commissions.settle(game, brief, actor_id, actor)
        expeditions.resident_resupply(game, actor_id, actor, key)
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
            "market": {key: freight.shelf_quote(game, key, row["item"]) for key, shop in d["shops"].items()
                       if shop["town"] == actor["town"]}})
        if decision == "deliver":
            fulfill_order(game, row, actor_id, actor)
    inbound = freight.reserved_stock(game)
    for item, count in sorted(actor["stock"].items()):
        if item in {"ration", "jerky"} or item not in c["supplies"] or not count:
            continue
        (price, demand), vendor = local_sale_quote(game, shops, item, inbound)
        units = min(count, demand)
        if units:
            trade(actor, d["shops"][vendor], item, units, price, sell=True)
            game.emit("npc_trade", f'{name_of(game, actor_id)}卖出{game.describe({item: units})}，收到 {price * units} 金。',
                      actor=actor_id, role="agent_decision", vendor=vendor, goods={item: units}, amount=price * units)


def local_sale_quote(game, shops: list[str], item: str, inbound: dict) -> tuple[tuple[int, int], str]:
    candidates = [(freight.shelf_quote(game, key, item, inbound), key) for key in shops]
    return max(candidates, key=lambda row: (bool(row[0][1]), row[0][0]), default=((0, 0), ""))


def equipment_choices(game, actor: dict, current: dict, candidates: dict[str, tuple[int, str]]) -> dict:
    provisions = stock(actor, "ration") + stock(actor, "jerky")
    sites = [game.hunting_ground(key) for key, site in game.data["regions"].items()
             if site["town"] == actor["town"] and site["population"] and game.cost(site) <= provisions]
    previous = combat.TRAIT_PHASES.get(current["trait"], ())
    upgrades = {}
    for key, (price, counter) in candidates.items():
        spec = game.data["gear"][key]
        counters = combat.TRAIT_PHASES.get(spec["trait"], ())
        hunts = [site["name"] for site in sites if set(site["pattern"]).intersection(counters)
                 and not set(site["pattern"]).intersection(previous)]
        upgrades[f"buy/{key}"] = {"name": spec["name"], "price": price, "counter": counter,
                                  "damage": spec["damage"], "new_hunts": hunts[-4:]}
    if not basic_stock.rules(game):
        return dict(list(upgrades.items())[-2:])
    return dict(list(sorted(upgrades.items(), key=lambda pair: bool(pair[1]["new_hunts"])))[-3:])


def hunt_creature(game, actor_id: str, actor: dict, key: str, trail: str, *, collect: bool = True) -> str:
    site = game.data["regions"][key]
    site["visits"] = site.get("visits", 0) + 1
    region = game.hunting_ground(key, trail)
    weapon = game.data["gear"][actor["gear"]]
    profile = combat.weapon_profile(weapon, actor["durability"])
    hunt = combat.begin(key, region, actor)
    for _ in range(24):
        stance = combat.phase(region, hunt)
        allowed = combat.moves(region, hunt, profile["echo_cost"])
        clear = stance not in {"curl", "shell", "veil", "shift"} or weapon["trait"] == {
            "curl": "breaker", "shell": "breaker", "veil": "reveal", "shift": "tracker"}.get(stance)
        if "observe" in allowed and collect:
            act = "observe"
        elif "sidestep" in allowed and (hunt["hp"] > profile["echo_damage"] or "echo" not in allowed):
            act = "sidestep"
        elif not collect and weapon["trait"] == "steady" and hunt["focus"] == 0:
            act = "rest"
        elif clear:
            act = "echo" if "echo" in allowed and not hunt["shadow"] else "probe"
        else:
            act = "rest"
        result, _ = combat.step(region, weapon, actor["durability"], hunt, act)
        if result:
            break
    actor["health"] = max(1, hunt["health"])
    if result in {"victory", "observed"}:
        game.reward(actor_id, actor, key, result, trail=trail)
        if result == "victory":
            expeditions.prove_trial(game, actor_id, key, actor, hunt)
    else:
        game.emit("npc_retreat", f'{name_of(game, actor_id)}空手从{region["name"]}回来。', actor=actor_id,
                  role="agent_decision", region=key)
    return result


def run_market(game, restocked: set[str] | None = None) -> None:
    d, c = game.data, game.cfg
    cook_id, smith_id = c["roles"]["cook"], c["roles"]["smith"]
    cook, smith = d["shops"][cook_id], d["shops"][smith_id]
    town = d["towns"][c["home"]]
    if d["turn"] % 6 == 0:
        municipal_orders(game, town, cook, smith)
    # A household buys a portion only when someone can eat it and can pay for it.
    if stock(cook, "soup") and town["cash"] >= treasury_floor(game, town) + 3 and (d["turn"] % 4 == 0 or
            any(p["health"] < 6 for p in d["actors"].values() if p["town"] == c["home"])):
        pay(town, cook, 3)
        take(cook, {"soup": 1})
        game.emit("market_sale", "镇里实付三金，从食铺买下一份热汤。", actor=town["leader"], role="agent_decision",
                  vendor=cook_id, buyer=c["home"], direction="buy", goods={"soup": 1}, amount=3)
    if stock(cook, "grain") < 2:
        if treasury_floor(game, town):
            buy_local_surplus(game, town, cook)
        farm = next((shop for shop in d["shops"].values() if shop["town"] != c["home"] and stock(shop, "grain")), None)
        if farm and stock(cook, "grain") < 2:
            units = min(4 - stock(cook, "grain"), stock(farm, "grain"), cook["cash"])
            if units:
                trade(cook, farm, "grain", units, 1, sell=False)
    jobs = []
    for actor, shop in [(cook_id, cook), (smith_id, smith)]:
        if restocked and actor in restocked:
            continue
        # One paid work shift per resident. Keep stock below locally useful quantities.
        clearance = recycling.workshop_stock(game, shop["town"])
        options = [key for key, rec in d["recipes"].items()
                   if rec["maker"] == actor and stock(shop, key) + stock(clearance, key) < rec.get("target_stock", 2)
                   and (key != "bell" or not stock(shop, key)) and can_make(shop, rec)]
        if not options:
            continue
        options.sort(key=lambda key: (key not in d["gear"], d["gear"].get(key, {}).get("made", 0), stock(shop, key), key))
        options = options[:12]
        recipes = {key: d["recipes"][key] for key in options}
        jobs.append((actor, options + ["wait"], {"cash": shop["cash"], "inventory": shop["stock"], "recipes": recipes,
                                               "market": production_options(game, actor, recipes)}))
    for (actor, _, _), choice in zip(jobs, choose_production(game, jobs)):
        if choice != "wait":
            shop = d["shops"][actor]
            recipe = d["recipes"][choice]
            make(shop, town, choice, recipe, c["supplies"], d["turn"])
            game.mark_frontier_use(item=choice)
            if choice in d["gear"]:
                d["gear"][choice]["made"] = d["gear"][choice].get("made", 0) + recipe["yield"]
            game.emit("production", f'{name_of(game, actor)}制成{game.describe({choice: recipe["yield"]})}。',
                      actor=actor, role="agent_decision", goods={choice: recipe["yield"]},
                      inputs_used=recipe["inputs"].copy(), wage_paid=recipe["wage"], cash_delta=-recipe["wage"],
                      inventory_after={key: stock(shop, key) for key in (choice, *recipe["inputs"])})


def treasury_floor(game, town: dict) -> int:
    expedition = game.cfg.get("expedition_continuation", {}).get("town_reserve", 0) if town.get("first_expedition") else 0
    return max(expedition, construction.cash_floor(game, town))


def buy_local_surplus(game, town: dict, cook: dict) -> None:
    price = game.cfg["supplies"]["grain"]["price"]
    surplus = stock(town, "grain") - town["households"] * 3
    units = min(4 - stock(cook, "grain"), surplus, cook["cash"] // price)
    if units <= 0:
        return
    cook_id = game.cfg["roles"]["cook"]
    choice, _ = choose(game, "agent_decision", cook_id, "buy_public_surplus", ["buy", "leave"], {
        "market_cash": cook["cash"], "market_grain": stock(cook, "grain"), "public_surplus": surplus,
        "household_food_reserved": town["households"] * 3, "quantity": units, "price_each": price,
    })
    if choice == "buy":
        trade(cook, town, "grain", units, price, sell=False)
        game.emit("public_sale", f'{name_of(game, cook_id)}向镇库实付 {units * price} 金，购入 {units} 袋余粮。',
                  actor=cook_id, role="agent_decision", town=game.cfg["home"], goods={"grain": units}, paid=units * price)


def municipal_orders(game, town: dict, cook: dict, smith: dict) -> None:
    """Pay actual input/output on working-capital orders placed by the town."""
    d, c = game.data, game.cfg
    recipe = d["recipes"]["ration"]
    working_floor = treasury_floor(game, town)
    reserve = max(0, 4 - stock(town, "ration"))
    if reserve >= 2 and stock(town, "grain") >= town["households"] * 2 + 2:
        if basic_stock.retail_available(game, c["roles"]["cook"], "ration") >= 2 and town["cash"] >= working_floor + 4:
            trade(town, cook, "ration", 2, 2, sell=False)
        elif town["cash"] >= working_floor + 3:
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
    if (d["turn"] % 12 == 0 and stock(town, "plank") < 8 and
            basic_stock.retail_available(game, c["roles"]["smith"], "plank") >= 2 and town["cash"] >= working_floor + 6):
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
        procure_town_stock(game, key, town)
        settlements.feed_from_market(game, key, town)
        households = town["households"]
        grain_needed = households * 3 - recycling.household_food(game, key, households * 3)
        missing = max(0, grain_needed - stock(town, "grain"))
        take(town, {"grain": min(stock(town, "grain"), grain_needed)})
        if d["season"] % 4:
            commerce = c.get("commerce", {})
            yield_per_household = commerce.get("harvest_per_household", {}).get(key, 4) if (
                commerce and d["turn"] >= commerce["from_turn"]) else 4
            crop = max(0, households * yield_per_household + 6 * int(town["canal"]) - min(6, households) * len(town["labor"]))
            give(town, {"grain": min(max(0, 120 - stock(town, "grain")), crop)}, c["supplies"], d["turn"])
            if key in d["shops"]:
                farm = d["shops"][key]
                if yield_per_household == 4:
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
        settlements.season(game, key, town)
        options = ["reserve"]
        for project in ("canal", "homes"):
            if (project == "canal" and town["canal"]) or (project == "homes" and town["homes"] > town["households"] + 1):
                continue
            if not town.get("construction") and can_fund(town, c["projects"][project]):
                options.insert(0, project)
        if len(options) > 1:
            choice, _ = choose(game, "agent_decision", town.get("leader", steward), "town_investment", options,
                               {"town": key, "households": town["households"], "grain": stock(town, "grain"),
                                "cash": town["cash"], "material": town["stock"]})
            if choice != "reserve":
                build(game, town, town, choice, "", town.get("leader", steward))
        game.emit("harvest", f'{town["name"]}季末余粮 {stock(town, "grain")}，现有 {town["households"]} 户。',
                  actor=steward, town=key)
    roadworks.season(game)
    construction.extract(game)
    refinance_markets(game)


def refinance_markets(game) -> None:
    data, policy = game.data, game.cfg.get("commerce", {})
    reserve = policy.get("market_reserve", 0)
    if not reserve or data["turn"] < policy["from_turn"]:
        return
    inbound = freight.reserved_stock(game)
    for key, town in data["towns"].items():
        floor = max(policy.get("treasury_min", 0), treasury_floor(game, town))
        budget = town["cash"] - floor
        if budget <= 0 or stock(town, "grain") < town["households"] * 3:
            continue
        markets = {vendor: {"cash": shop["cash"], "capital": min(budget, reserve - shop["cash"])}
                   for vendor, shop in data["shops"].items() if shop["town"] == key and shop["cash"] < reserve
                   and any(stock(shop, item) + inbound.get((vendor, item), 0) < count
                           for item, count in shop["demand"].items())}
        if not markets:
            continue
        choice, _ = choose(game, "agent_decision", town["leader"], "market_working_capital", [*markets, "reserve"], {
            "town": town["name"], "town_cash": town["cash"], "public_reserve": floor, "buyers": markets,
            "purpose": "用现有的公共资金补齐商铺的采购周转金。先维持家庭口粮和已批准的工程。"})
        if choice in markets:
            value = markets[choice]["capital"]
            pay(town, data["shops"][choice], value)
            recipient = name_of(game, merchant_resident(game, choice))
            game.emit("market_capital", f'{town["name"]}从已留好口粮与基本周转的镇库拨 {value} 金，'
                      f'由{recipient}负责收购欠货。', actor=town["leader"], role="agent_decision",
                      town=key, merchant=choice, paid=value)


def procure_town_stock(game, key: str, town: dict) -> None:
    regional = game.cfg.get("regional", {})
    for order in regional.get("civic_stock", {}).get(key, []):
        shop = game.data["shops"][order["shop"]]
        item = order["item"]
        price = game.cfg["supplies"][item]["price"]
        reserve = regional["npc_reserve"]
        units = min(order["lot"], order["target"] - stock(town, item), stock(shop, item),
                    (town["cash"] - reserve) // price)
        if units <= 0:
            continue
        trade(town, shop, item, units, price, sell=False)
        game.emit("public_order", f'{town["name"]}镇库为{order["purpose"]}实付 {units * price} 金，'
                  f'从当地市场购入{game.describe({item: units})}。',
                  actor=town["leader"], town=key, paid=units * price, goods={item: units})


def discovery_evidence(game) -> dict:
    data = game.data
    last_opening = data["issues"][-1]["opened"] if data["issues"] else -1
    trail = [row for row in (*data["history"], *game.events)
             if row["turn"] > last_opening and row.get("region") in data["regions"]]
    signals = {}
    for row in trail:
        kind = row["kind"]
        if kind not in {"victory", "observed", "player_survey", "npc_survey", "charted_route", "commission_complete"}:
            continue
        key = row["region"]
        counts = signals.setdefault(key, {"name": data["regions"][key]["name"], "visits": data["regions"][key].get("visits", 0)})
        counts[kind] = counts.get(kind, 0) + 1
    deferred = 0
    for row in reversed(data["history"]):
        if row["kind"] != "agenda":
            continue
        if row.get("region"):
            break
        deferred += 1
    policy = game.cfg.get("discovery_review", {})
    ready = bool(policy and data["prospects"] >= policy["min_surveys"] and any(
        (site.get("player_survey") or site.get("npc_survey") or site.get("charted_route") or site.get("commission_complete"))
        and (site.get("victory") or site.get("observed")) for site in signals.values()))
    return {"sites": dict(list(signals.items())[-6:]), "consecutive_deferrals": deferred, "ready": ready,
            "must_open": ready and deferred >= policy["max_deferrals_with_evidence"]}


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
    review = discovery_evidence(game)
    evidence = {"surveys": d["prospects"], "regions": len(d["regions"]), "discovery_review": review,
                "site_activity": {key: {"visits": r.get("visits", 0), "population": r["population"], "capacity": r["capacity"]}
                                  for key, r in list(d["regions"].items())[-6:]},
                "towns": {key: {"food": stock(row, "grain"), "people": row["households"]} for key, row in d["towns"].items()},
                "workshop": d["shops"][smith_id]["stock"],
                "recent_adoption": [{"charted": bool(d["regions"].get(issue["region"], {}).get("charted")),
                                      **{field: issue[field] for field in ("region", "visits", "products") if field in issue}}
                                    for issue in d["issues"][-4:]],
                "fulfilled_work": sum(row["status"] == "completed" for row in commissions.work_board(game)),
                "freight_in_progress": sum(row["status"] == "transit" for row in freight.shipments(game)),
                "road_charters": [{"road": charters.roads(game)[row["road"]]["name"],
                                   "status": row["status"], "trips": row["holder"]["trips"]}
                                  for row in charters.terms(game)[-5:] if row["road"] in charters.roads(game)]}
    valid = ["observe"] if not d["prospects"] else options[:-1] if review["must_open"] else options
    number = d["growth"] + 1
    town = c["home"] if number <= 2 else list(d["towns"])[(number - 3) % len(d["towns"])]
    base_cost = min(4, 2 + (number + 1) // 2)
    candidates = {}
    for key in valid:
        if key == "observe":
            continue
        profile = c["biomes"][key]
        candidates[key] = {"terrain": profile["name"], "hazard": profile["beast"], "hazard_hp": profile["hp"],
                           "hazard_pattern": profile["pattern"], "drops": profile["drops"],
                           "existing_sites": sum(site["biome"] == key for site in d["regions"].values()),
                           "from_town": d["towns"][town]["name"], "base_route_cost": base_cost,
                           "workshop_drop_stock": {item: stock(d["shops"][smith_id], item) for item in profile["drops"]}}
    evidence["candidates"] = candidates
    agenda, motive = choose(game, "director", steward, "regional_agenda", valid, evidence)
    if agenda == "observe":
        game.emit("agenda", "边界勘察与沿线补给仍在复查。", actor=steward, role="director", motive=motive)
        return
    d["prospects"] -= 1
    content = habitats.propose(game, agenda, number, motive, evidence)
    d["growth"] = number
    name = f'{content["name"]} · {number}'
    key = f"wild-{number}"
    r = game.region({"name": name, "biome": agenda, "town": town, "cost": base_cost,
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
    if content.get("pattern"):
        r["pattern"] = content["pattern"]
    if challenge := content.get("challenge"):
        r["challenge"] = challenge
        r["pattern"] = [*r["pattern"], challenge["phase"], "exposed"]
    r["hp"] += min(9, (number - 1) // 2) + content.get("extra_hp", 0)
    r["xp"] += number
    d["regions"][key] = r
    issue = {"region": key, "town": town, "opened": d["turn"], "topic": agenda, "gear": f"gear-{number}",
             "motive": motive}
    d["issues"].append(issue)
    game.emit("agenda", f'根据勘察回报，{name_of(game, steward)}把{name}列入沿线发展议程。',
              actor=steward, role="director", **issue)
    report = f'新猎场{name}已通行，可由{d["towns"][town]["name"]}出发。'
    if challenge:
        report += f'现场发现「{challenge["name"]}」。{challenge["hint"]}'
    game.emit("region", report, actor=steward, role="god", **issue)
    research(game, r, number, key)
    if c.get("cuisine"):
        issue["dish"] = develop_cuisine(game, r, key, number, content.get("cuisine"))
    commissions.publish_chart(game, issue)
    chronicle.narrate_discovery(game, issue, evidence["surveys"])


def develop_cuisine(game, region: dict, region_id: str, number: int, preferred: str | None) -> str:
    d, c = game.data, game.cfg
    profiles = c["cuisine"]
    label = preferred if preferred in profiles else list(profiles)[(number - 1) % len(profiles)]
    profile = profiles[label]
    herb = f"aroma-{number}"
    dish = f"dish-{number}"
    specs = {herb: {"name": region["name"] + "的" + profile["herb"], "price": 2},
             dish: {"name": region["name"] + "的" + profile["dish"], "price": 9, "spoil": 5,
                    **{key: profile[key] for key in ("heal", "ward", "echo_bonus", "description") if key in profile}}}
    d.setdefault("materials", {}).update(specs)
    c["supplies"].update(specs)
    region["aroma"] = herb
    cook = c["roles"]["cook"]
    d["recipes"][dish] = {"inputs": {herb: 1, "meat": 1}, "yield": 2, "wage": 2, "maker": cook, "target_stock": 2}
    d["shops"][cook]["demand"][herb] = 2
    game.emit("culinary_research", f'{name_of(game, cook)}可用{specs[herb]["name"]}做{specs[dish]["name"]}。',
              actor=cook, role="god", region=region_id, recipe=dish)
    return dish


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
    aroma = d["regions"][choice].get("aroma")
    if aroma:
        cook = c["roles"]["cook"]
        give(d["shops"][cook], {aroma: 1}, c["supplies"], d["turn"])
        game.emit("food_sample", f'{name_of(game, scout_id)}为食铺带回{game.describe({aroma: 1})}。',
                  actor=scout_id, role="agent_decision", region=choice, goods={aroma: 1})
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
    source = region.get("research_material") or next(iter(region["drops"]))
    source_spec = c["supplies"][source]
    spec = {"name": f'{region["beast"]}标本 · {number}', "price": source_spec["price"] + 1}
    d.setdefault("materials", {})[material] = spec
    c["supplies"][material] = spec
    region["drops"] = {material: 1, **region["drops"]}
    region["research_material"] = material


def research(game, region: dict, number: int, region_id: str) -> None:
    d, c = game.data, game.cfg
    smith_id = c["roles"]["smith"]
    smith = d["shops"][smith_id]
    material = region.get("research_material") or next(iter(region["drops"]))
    inputs = {material: 1, "plank": 1}
    wage = 2 + min(3, number // 3)
    traits = [key for key in c["traits"] if set(region["pattern"]) & combat.TRAIT_PHASES.get(key, set())]
    if "steady" in c["traits"]:
        traits.append("steady")
    if not traits:
        traits = list(c["traits"])
    missing_inputs = {item: count - stock(smith, item) for item, count in inputs.items() if stock(smith, item) < count}
    wage_shortfall = max(0, wage - smith["cash"])

    def validate(answer: dict) -> dict | None:
        trait, missing, shortfall = answer.get("choice"), answer.get("missing_inputs"), answer.get("wage_shortfall")
        if (trait not in traits or not isinstance(missing, dict) or missing != missing_inputs
                or any(type(count) is not int for count in missing.values())
                or type(shortfall) is not int or shortfall != wage_shortfall):
            return None
        return {"choice": trait, "missing_inputs": missing, "wage_shortfall": shortfall}

    result = request_decision(game, "god", smith_id, "design_equipment", {
        "beast": region["beast"], "pattern": region["pattern"], "drops": region["drops"], "options": traits,
        "offered_traits": {trait: {"effect": c["traits"][trait]["description"],
                                    "counters_here": sorted(set(region["pattern"]) & combat.TRAIT_PHASES.get(trait, set()))}
                           for trait in traits},
        "workshop": {"cash": smith["cash"], "wage": wage, "inputs": workshop_supply(game, smith_id, inputs)},
        "field_sample": {"site": region_id, "material": material, "ration_cost": 1,
                         "town_rations": stock(d["towns"][d["actors"][c["roles"]["scout"]]["town"]], "ration")},
        "previous": list(d["gear"])[-3:],
        "response": {"choice": "Legally offered trait", "missing_inputs": "Item ids mapped to positive units still missing on hand, or {}. Exclude pending deliveries.",
                     "wage_shortfall": "Nonnegative integer: wage minus available cash, or 0 if covered."},
        "response_example": {"choice": "<one offered trait key>", "missing_inputs": missing_inputs, "wage_shortfall": wage_shortfall},
    }, validate)
    trait = result["choice"] if result else traits[0]
    detail = c["traits"][trait]
    item = f"gear-{number}"
    grade = min(5, 2 + number // 3)
    price = sum(c["supplies"][resource]["price"] * n for resource, n in inputs.items()) + wage + 4
    d["gear"][item] = {"name": f'{detail["name"]}杖 · {number}', "description": detail["description"],
                       "generation": number, "grade": grade, "damage": 1 + grade,
                       "durability": 6 + 2 * grade, "trait": trait, "price": price}
    improve_gear(c, d["gear"][item], number)
    d["recipes"][item] = {"maker": smith_id, "inputs": inputs, "yield": 1, "wage": wage, "target_stock": 1}
    smith["demand"][material] = max(3, smith["demand"].get(material, 0))
    add_sample_demand(c, d, material)
    game.emit("research", f'{name_of(game, smith_id)}公布了{d["gear"][item]["name"]}的图样，需要{game.describe(inputs)}。',
              actor=smith_id, role="god", item=item, region=region_id, ingredients=inputs,
              missing_inputs=missing_inputs, wage_shortfall=wage_shortfall)


def improve_frontier(game) -> None:
    d, c = game.data, game.cfg
    options = {}
    ranked = sorted(d["regions"].items(), key=lambda pair: (bool(pair[1]["camp"]),
                    pair[1].get("field_trials", 0) + expeditions.depot_draws(pair[1]), pair[1].get("visits", 0)),
                    reverse=True)
    for site, region in ranked:
        town = d["towns"][region["town"]]
        if town.get("construction"):
            continue
        if region["camp"]:
            if f"camp-{site}" in d["towns"] or not can_settle(town, c["projects"]["outpost"]):
                continue
            project = "outpost"
        else:
            policy = c.get("expedition_continuation", {}) if region.get("charted") else {}
            if region.get("visits", 0) < policy.get("min_camp_visits", 1):
                continue
            project = "warehouse"
        staged = c.get("construction", {})
        if can_fund(town, c["projects"][project]) or staged and d["turn"] >= staged["from_turn"]:
            options[f"{project}/{site}"] = {
                "site": region["name"], "town": town["name"], "households": town["households"],
                "grain": stock(town, "grain"), "available_cash": town["cash"],
                "visits": region.get("visits", 0), "depot_draws": expeditions.depot_draws(region),
                "field_trials": region.get("field_trials", 0), "project": c["projects"][project],
                "remaining_materials": construction.missing(town, {"stock": {}}, c["projects"][project]),
            }
        if len(options) == 6:
            break
    if not options:
        return
    agenda, reason = choose(game, "director", c["roles"]["steward"], "settlement_agenda",
                            [*options, "observe"], {"opportunities": options})
    if agenda == "observe":
        return
    project, site = agenda.split("/", 1)
    town = d["towns"][d["regions"][site]["town"]]
    leader = town["leader"]
    game.emit("settlement_agenda", f'「{options[agenda]["site"]}」列入{options[agenda]["project"]["name"]}议程。{reason}',
              actor=c["roles"]["steward"], role="director", town=d["regions"][site]["town"], region=site, project=project)
    choice, _ = choose(game, "agent_decision", leader, "settlement_investment", ["approve", "wait"], {
        **options[agenda], "town_stock": town["stock"], "town_cash": town["cash"],
    })
    if choice == "approve":
        if can_fund(town, c["projects"][project]):
            if project == "outpost":
                found(game, town, town, site, leader)
            else:
                build(game, town, town, project, site, leader)
        elif c.get("construction"):
            construction.start(game, d["regions"][site]["town"], project, site)


def found(game, owner: dict, town: dict, site: str, actor: str) -> None:
    d, c = game.data, game.cfg
    region = d["regions"].get(site)
    spec = c["projects"]["outpost"]
    need(region and region["camp"] and f"camp-{site}" not in d["towns"] and d["towns"][region["town"]] is town,
         "先在本镇辖区建一座前哨野仓。")
    need(can_settle(town, spec), "需要有粮食保障的两户愿意迁居。")
    need(can_fund(owner, spec), "建镇工程需要更多物资或工钱。")
    name = region["name"] + "营"
    parent = region["town"]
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
    settlements.connect(game, place, parent, site, authored=True)


def can_fund(owner: dict, spec: dict) -> bool:
    return owner["cash"] >= spec["cost"] and all(stock(owner, key) >= n for key, n in spec["inputs"].items())


def can_settle(town: dict, spec: dict) -> bool:
    return town["households"] >= spec.get("min_households", 8) and stock(town, "grain") >= spec.get("min_grain", 24)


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
    game.emit("project", f'{town["name"]}完成{spec["name"]}。', actor=actor, project=key,
              role="agent_decision" if actor != game.player else "", site=site)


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

"""Validate references and quantities in a frontier world pack."""
from __future__ import annotations

from typing import Any

from ..dsl.frontier import PHASES


def frontier_errors(raw: Any, locations: set[str], agents: set[str]) -> list[str]:
    maps = ("roles", "towns", "supplies", "market", "gear", "recipes", "biomes", "initial_regions", "traits", "projects")
    if not isinstance(raw, dict) or any(not isinstance(raw.get(key), dict) or not raw[key] for key in maps):
        return ["frontier requires nonempty roles, towns, supplies, market, gear, recipes, biomes, initial_regions, traits and projects"]
    errors = []

    def positive(value: Any) -> bool:
        return type(value) is int and value > 0

    def count_map(value: Any, valid: set[str]) -> bool:
        return isinstance(value, dict) and all(key in valid and positive(count) for key, count in value.items())

    observation = raw.get("agent_observation", {})
    supply_fields = {"personal_supply", "retail_supply", "household_supply"}
    text_fields = {"player_reference", "retry_text"}
    if not isinstance(observation, dict) or observation.keys() - (supply_fields | text_fields):
        errors.append("frontier agent_observation requires known inventory and text fields")
    else:
        for field in supply_fields & observation.keys():
            items = observation[field]
            if not isinstance(items, list) or any(not isinstance(item, str) or item not in raw["supplies"] for item in items):
                errors.append(f"frontier agent_observation.{field} must list known supplies")
        for field in text_fields & observation.keys():
            label = observation[field]
            if not isinstance(label, str) or not 0 < len(label.strip()) <= 160:
                errors.append(f"frontier agent_observation.{field} needs short nonempty text")

    if any(not positive(raw.get(key)) for key in ("cadence", "growth_every", "opening_cash")):
        errors.append("frontier cadence, growth_every and opening_cash must be positive integers")
    discovery = raw.get("discovery_review")
    if discovery is not None and (not isinstance(discovery, dict) or not all(
            positive(discovery.get(field)) for field in ("max_deferrals_with_evidence", "min_surveys"))):
        errors.append("frontier discovery_review requires positive max_deferrals_with_evidence and min_surveys")
    packing = raw.get("packing")
    if packing is not None and (not isinstance(packing, dict) or any(
            not positive(packing.get(key)) for key in ("base", "bag_bonus", "perk_bonus"))):
        errors.append("frontier packing must declare positive base, bag_bonus and perk_bonus")
    towns, gear, biomes, supplies = (set(raw[key]) for key in ("towns", "gear", "biomes", "supplies"))
    def valid_loot(entries: Any) -> bool:
        return isinstance(entries, list) and all(
            isinstance(row, dict) and isinstance(row.get("item"), str) and row["item"] in supplies
            and type(row.get("percent")) is int and 1 <= row["percent"] <= 100
            for row in entries)

    advanced = raw.get("advanced_loot", [])
    if not valid_loot(advanced) or any(not positive(row.get("level")) for row in advanced):
        errors.append("frontier advanced_loot must declare a known item, percent from 1 to 100 and minimum level")
    if raw.get("home") not in towns or raw.get("opening_gear") not in gear or towns - locations:
        errors.append("frontier home, town locations and opening gear must reference configured objects")
    order = raw.get("biome_order")
    if not isinstance(order, list) or not all(isinstance(value, str) for value in order) or sorted(order) != sorted(biomes):
        errors.append("frontier biome_order must list every biome exactly once")
    subspecies = raw.get("subspecies")
    if not isinstance(subspecies, list) or not subspecies or not all(isinstance(value, str) and value for value in subspecies):
        errors.append("frontier subspecies needs at least one named variant")
    if not {"hunter", "scout", "cook", "smith", "steward"} <= raw["roles"].keys() or any(
            not isinstance(value, str) or value not in agents for value in raw["roles"].values()):
        errors.append("frontier roles must reference configured residents")
    if any(not isinstance(spec, dict) for group in maps if group != "roles" for spec in raw[group].values()):
        return errors + ["frontier object definitions must be mappings"]
    buyback = raw.get("gear_buyback")
    if buyback is not None and (not isinstance(buyback, dict)
            or not isinstance(buyback.get("merchant"), str) or buyback["merchant"] not in raw["market"]
            or not isinstance(buyback.get("starter_material"), str) or buyback["starter_material"] not in supplies
            or ("npc_upgrade_xp" in buyback and not positive(buyback["npc_upgrade_xp"]))):
        errors.append("frontier gear buyback needs a configured market and a starter salvage material")
    recycling = raw.get("recycling")
    if recycling is not None and (not isinstance(recycling, dict)
            or not all(positive(recycling.get(field)) for field in ("buyback_percent", "market_every", "lot"))
            or recycling["buyback_percent"] >= 100
            or not isinstance(recycling.get("starter_material"), str)
            or recycling["starter_material"] not in supplies
            or raw["supplies"][recycling["starter_material"]].get("spoil")):
        errors.append("frontier recycling needs a discounted buyback rate, durable salvage material and market cadence")
    if isinstance(recycling, dict):
        hunt_prices = recycling.get("hunt_prices", {})
        if not count_map(hunt_prices, supplies) or any(
                not positive(raw["supplies"][item].get("price")) or price >= raw["supplies"][item]["price"]
                for item, price in hunt_prices.items()):
            errors.append("frontier hunting buyback prices must reference supplies and stay below retail")
    if isinstance(recycling, dict) and (workshops := recycling.get("workshops")) is not None:
        if (not isinstance(workshops, dict) or not all(positive(workshops.get(field))
                for field in ("every", "cash_floor", "resale_percent", "salvage_after")) or workshops["resale_percent"] >= 100
                or not isinstance(workshops.get("accessories"), list)
                or any(not isinstance(item, str) or item not in supplies or item not in raw["recipes"]
                       or raw["supplies"][item].get("spoil") for item in workshops["accessories"])):
            errors.append("frontier recycling workshops need a review interval, cash threshold, resale discount and durable equipment")
    if isinstance(recycling, dict) and (staples := recycling.get("staples")) is not None:
        if (not isinstance(staples, dict) or not all(positive(staples.get(field))
                for field in ("from_turn", "cash_floor", "shelf_limit")) or not count_map(staples.get("reserves"), supplies)
                or not isinstance(staples.get("household_food"), list)
                or any(not isinstance(item, str) or item not in supplies for item in staples["household_food"])):
            errors.append("frontier recycling staples need a cash threshold, stock limits and known household food")
    for key, row in raw["supplies"].items():
        if "camp_recovery" in row and (not positive(row["camp_recovery"]) or row["camp_recovery"] > 6 or row.get("spoil")):
            errors.append(f"frontier supply {key} must be durable and recover 1 to 6 health when camping")
    for key, row in raw["towns"].items():
        if not isinstance(row.get("leader"), str) or row["leader"] not in agents:
            errors.append(f"frontier town {key} must have a resident leader")
    for key, row in raw["market"].items():
        if row.get("town") not in towns or not positive(row.get("cash")) or not (
                count_map(row.get("stock"), gear | supplies) and count_map(row.get("demand"), supplies)):
            errors.append(f"frontier shop {key} has invalid town, cash, stock or demand")
    basic = raw.get("basic_stock")
    if basic is not None:
        if (not isinstance(basic, dict) or not all(positive(basic.get(field)) for field in
                ("from_turn", "retail_reserve", "source_every", "source_batch"))
                or basic["source_every"] % 2 or "grain" not in supplies
                or not count_map(basic.get("warehouse_reserve"), supplies)
                or any(not isinstance(basic.get(field), dict) or any(
                    vendor not in raw["market"] or not count_map(items, allowed) for vendor, items in basic[field].items())
                    for field, allowed in (("workshops", supplies & set(raw["recipes"])), ("sources", supplies)))):
            errors.append("frontier basic_stock needs known markets, supply recipes, reserves and even harvesting turns")
    for key, row in raw["gear"].items():
        if (not all(positive(row.get(field)) for field in ("durability", "damage"))
                or row.get("echo_cost", 2) not in (1, 2, 3)
                or any(not positive(row[field]) for field in ("probe_damage", "rest_guard", "reveal_turns") if field in row)):
            errors.append(f"frontier gear {key} has invalid combat statistics")
    for key, row in raw["recipes"].items():
        if key not in (gear | supplies) or row.get("maker") not in raw["market"] or not (
                positive(row.get("yield")) and positive(row.get("wage")) and count_map(row.get("inputs"), supplies)):
            errors.append(f"frontier recipe {key} has invalid output, maker, wage or inputs")
    for key, row in raw["biomes"].items():
        if not count_map(row.get("harvest", {}), supplies) or any(turns > 6 for turns in row.get("harvest", {}).values()):
            errors.append(f"frontier biome {key} needs known harvest items and renewal times of 1 to 6 turns")
        if not positive(row.get("level", 1)) or not valid_loot(row.get("bonus_loot", [])):
            errors.append(f"frontier biome {key} has invalid level or bonus_loot")
        if (material := row.get("research_material")) is not None and (
                not isinstance(material, str) or not isinstance(row.get("drops"), dict) or material not in row["drops"]):
            errors.append(f"frontier biome {key} research material must be a guaranteed drop")
        pattern = row.get("pattern")
        if (not isinstance(pattern, list) or not pattern or any(phase not in PHASES for phase in pattern)
                or not all(positive(row.get(field)) for field in ("hp", "capacity", "xp"))
                or not count_map(row.get("drops"), supplies) or not row.get("drops") or not row.get("names")):
            errors.append(f"frontier biome {key} has invalid behavior or rewards")
        trails = row.get("trails", {})
        if not isinstance(trails, dict) or any(not isinstance(trail, dict)
                or not all(isinstance(trail.get(field), str) and trail[field] for field in ("beast", "trail_name", "description"))
                or not all(positive(trail.get(field)) for field in ("hp_delta", "xp_delta"))
                or not count_map(trail.get("drops"), supplies) or not trail["drops"]
                or not isinstance(trail.get("pattern"), list) or not trail["pattern"]
                or any(not isinstance(phase, str) or phase not in PHASES for phase in trail["pattern"])
                for trail in trails.values()):
            errors.append(f"frontier biome {key} has invalid trail definitions")
    freight = raw.get("freight")
    if freight is not None and (not isinstance(freight, dict)
            or not all(positive(freight.get(key)) for key in ("capacity", "fee", "turns", "premium"))
            or not 2 <= freight["turns"] <= 8 or freight["capacity"] > 24):
        errors.append("frontier freight needs positive capacity, fee, turns and premium, with a usable travel duration")
    construction = raw.get("construction")
    if construction is not None and (
            not isinstance(construction, dict) or not all(positive(construction.get(field)) for field in ("from_turn", "work_every"))
            or type(construction.get("reserve")) is not int or construction["reserve"] < 0 or not freight):
        errors.append("frontier construction requires freight, a positive work_every and a nonnegative reserve")
    commerce = raw.get("commerce")
    if commerce is not None and (not freight or not isinstance(commerce, dict)
            or not all(positive(commerce.get(field)) for field in ("from_turn", "sample_capacity"))
            or any(not positive(commerce[field]) for field in ("market_reserve", "treasury_min", "granary_reserve_per_household")
                   if field in commerce)
            or not isinstance(commerce.get("hunt_buyers"), list)
            or any(not isinstance(shop, str) or shop not in raw["market"] for shop in commerce["hunt_buyers"])):
        errors.append("frontier commerce requires freight, known hunt_buyers and positive from_turn and sample_capacity")
    elif commerce is not None:
        if (not isinstance(commerce.get("granaries", []), list)
                or any(not isinstance(town, str) or town not in towns for town in commerce.get("granaries", []))
                or not count_map(commerce.get("harvest_per_household", {}), towns)
                or not isinstance(commerce.get("extraction", {}), dict)
                or any(vendor not in raw["market"] or not count_map(goods, supplies)
                       for vendor, goods in commerce.get("extraction", {}).items())):
            errors.append("frontier commerce granaries, harvest and extraction must reference known towns, shops and durable supplies")
    progression = raw.get("hunt_progression")
    if progression is not None and (not isinstance(progression, dict) or not all(
            positive(progression.get(field)) for field in ("threshold", "steps_per_band"))):
        errors.append("frontier hunt_progression requires a positive threshold and steps_per_band")
    if isinstance(progression, dict) and (reward := progression.get("rank_reward")) is not None:
        if (not isinstance(reward, dict) or not isinstance(reward.get("item"), str) or reward["item"] not in supplies
                or not all(positive(reward.get(field)) for field in ("base", "ranks_per_unit", "limit"))
                or reward["base"] > reward["limit"]):
            errors.append("frontier hunt rank rewards need a known supply and positive, bounded quantities")
    variants = raw.get("hunt_variants")
    if variants is not None:
        suffixes = variants.get("name_suffixes") if isinstance(variants, dict) else None
        challenges = variants.get("challenges") if isinstance(variants, dict) else None
        if (not isinstance(suffixes, list) or not suffixes or any(not isinstance(s, str) or not s.strip() for s in suffixes)
                or not isinstance(challenges, dict) or not challenges or any(
                    not isinstance(spec, dict) or not isinstance(spec.get("phase"), str)
                    or spec["phase"] not in PHASES or spec["phase"] == "exposed"
                    or any(not isinstance(spec.get(field), str) or not spec[field].strip() for field in ("name", "hint"))
                    for spec in challenges.values())):
            errors.append("frontier hunt variants need name suffixes and named challenges with legal encounter phases")
        elif len({spec["phase"] for spec in challenges.values()}) != len(challenges):
            errors.append("frontier hunt challenges must change the encounter in distinct ways")
    regional = raw.get("regional")
    if regional is not None:
        terms = ("bond", "duration", "grain", "patrol_span", "standing", "challenge_delay", "hearing",
                 "renew_window", "share", "council_every", "npc_reserve")
        if (not freight or not isinstance(freight, dict) or not positive(freight.get("fee"))
                or not isinstance(regional, dict) or not all(positive(regional.get(key)) for key in terms)
                or not 2 <= regional["patrol_span"] <= regional["duration"]
                or regional["duration"] < regional["challenge_delay"] + regional["hearing"]
                or regional["hearing"] <= regional["renew_window"] or regional["share"] > freight["fee"]
                or "grain" not in supplies or raw["supplies"]["grain"].get("spoil")):
            errors.append("frontier regional terms need freight, durable grain, bounded shares and usable hearing windows")
        else:
            roads = regional.get("roads")
            pairs = set()
            if isinstance(roads, dict) and roads:
                for key, road in roads.items():
                    ends = road.get("towns") if isinstance(road, dict) else None
                    if (not isinstance(key, str) or not key or "/" in key or not isinstance(ends, list)
                            or len(ends) != 2 or any(not isinstance(town, str) or town not in towns for town in ends)
                            or ends[0] == ends[1] or not isinstance(road.get("name"), str) or not road["name"]
                            or frozenset(ends) in pairs):
                        errors.append(f"frontier road {key} must name a unique pair of configured towns")
                    else:
                        pairs.add(frozenset(ends))
            else:
                errors.append("frontier regional terms need at least one road")
            settlements = regional.get("settlements")
            roadworks = regional.get("roadworks")
            if roadworks is not None and (not settlements or not isinstance(roadworks, dict)
                    or not all(positive(roadworks.get(key)) for key in ("trip_interval", "units", "wage", "duration"))
                    or not positive(freight.get("capacity")) or roadworks["units"] > freight["capacity"]
                    or not positive(freight.get("turns")) or roadworks["duration"] < freight["turns"]):
                errors.append("frontier roadworks need settlements and positive traffic, material, wage and duration terms")
            if settlements is not None:
                outpost = raw["projects"].get("outpost", {})
                budget = outpost.get("cost", 0)
                if (not isinstance(settlements, dict)
                        or not all(positive(settlements.get(key)) for key in ("capital", "lot", "stock_limit", "dividend"))
                        or not positive(budget) or settlements["capital"] >= budget
                        or not all(positive(outpost.get(key)) for key in ("min_households", "min_grain"))
                        or settlements["lot"] > settlements["stock_limit"]
                        or not count_map(settlements.get("imports"), supplies) or not settlements["imports"]):
                    errors.append("frontier settlement markets need funded capital, bounded production and known imports")
                else:
                    profiles = settlements.get("specialties")
                    if (not isinstance(profiles, dict) or set(profiles) != biomes or any(
                            not isinstance(items, list) or not items or any(
                                not isinstance(item, str) or item not in supplies or raw["supplies"][item].get("spoil")
                                for item in items) for items in profiles.values())):
                        errors.append("frontier settlement specialties need durable native goods for every biome")
            civic_stock = regional.get("civic_stock", {})
            if not isinstance(civic_stock, dict) or any(town not in towns or not isinstance(orders, list) or any(
                    not isinstance(order, dict) or not isinstance(order.get("shop"), str)
                    or order["shop"] not in raw["market"] or raw["market"][order["shop"]].get("town") != town
                    or not isinstance(order.get("item"), str) or order["item"] not in supplies
                    or not isinstance(order.get("purpose"), str) or not order["purpose"]
                    or not positive(order.get("target")) or not positive(order.get("lot"))
                    for order in orders) for town, orders in civic_stock.items()):
                errors.append("frontier civic stock needs local markets, known supplies and bounded purchase lots")
    treaties = raw.get("treaties", {})
    if not isinstance(treaties, dict) or any(not isinstance(row, dict) or not row.get("name")
            or not positive(row.get("duration"))
            or any(type(row.get(field)) is not int or row[field] < 0 for field in ("fee", "return_fee"))
            or any(not count_map(row.get(field), supplies) for field in ("goods", "return_goods"))
            for row in treaties.values()):
        errors.append("frontier treaties need valid durations, paired prices and goods")
    cuisine = raw.get("cuisine", {})
    if not isinstance(cuisine, dict) or any(not isinstance(row, dict)
            or not all(isinstance(row.get(field), str) and row[field] for field in ("herb", "dish", "description"))
            or not positive(row.get("heal"))
            for row in cuisine.values()):
        errors.append("frontier cuisine needs named ingredients, foods and positive recovery")
    hook = raw.get("opening_order")
    if hook is not None and (not isinstance(hook, dict) or hook.get("town") not in towns
            or hook.get("buyer") not in raw["market"] or hook.get("item") not in supplies
            or hook.get("region") not in raw["initial_regions"] or not positive(hook.get("quantity"))
            or not hook.get("purpose")):
        errors.append("frontier opening_order must name a town, buyer, item, quantity, region and purpose")
    followup = raw.get("opening_followup")
    if followup is not None and (not isinstance(hook, dict) or not isinstance(followup, dict)
            or any(not isinstance(followup.get(key), str) for key in ("craft", "buy", "destination"))
            or followup["craft"] == followup["buy"] or any(followup[key] not in raw["gear"] for key in ("craft", "buy"))
            or followup["craft"] not in raw["recipes"] or followup["destination"] not in raw["initial_regions"]
            or followup["destination"] == hook.get("region")):
        errors.append("frontier opening_followup needs an opening order, two distinct weapons, a recipe and another starting region")
    charting = raw.get("charting")
    if charting is not None and (not isinstance(charting, dict) or not positive(charting.get("reward"))
            or type(charting.get("lead_time")) is not int or not 6 <= charting["lead_time"] <= 30
            or type(charting.get("shortcut")) is not int or not 1 <= charting["shortcut"] <= 2):
        errors.append("frontier charting needs a positive reward, a lead time of 6–30 turns and a shortcut of 1–2 turns")
    expedition = raw.get("first_expedition")
    if expedition is not None and (not isinstance(charting, dict) or not isinstance(expedition, dict)
            or any(not positive(expedition.get(key)) for key in ("reward", "lead_time", "ration_count",
                                                                 "workshop_credit", "resident_head_start"))
            or expedition["ration_count"] > 6 or expedition["lead_time"] > 30
            or expedition["lead_time"] < expedition["resident_head_start"] + 5):
        errors.append("frontier first_expedition needs charting, a bounded budget and enough time for both participants")
    continuation = raw.get("expedition_continuation")
    if continuation is not None and (not isinstance(expedition, dict) or not isinstance(continuation, dict)
            or any(not positive(continuation.get(key)) for key in ("review_every", "town_reserve", "trial_reward", "min_camp_visits"))):
        errors.append("frontier expedition_continuation needs first_expedition and positive review, reserve, reward and visit values")
    for key, row in raw["initial_regions"].items():
        if row.get("biome") not in biomes or row.get("town") not in towns or not positive(row.get("cost")):
            errors.append(f"frontier region {key} has invalid biome, town or travel cost")
    hotspots = raw.get("town_hotspots", {})
    art_families = raw.get("art_families", {})
    if not isinstance(art_families, dict) or any(
            biome not in biomes or not isinstance(families, dict)
            or any(not isinstance(families.get(key), str) or not families[key].strip() for key in ("terrain", "creature"))
            for biome, families in art_families.items()):
        errors.append("frontier art families need a terrain and creature category for each listed biome")
    targets = {"shop": set(raw["market"]), "resident": agents, "region": set(raw["initial_regions"])}
    if not isinstance(hotspots, dict) or any(town not in towns or not isinstance(rows, list) or any(
            not isinstance(row, dict) or not isinstance(row.get("kind"), str) or row["kind"] not in targets
            or not isinstance(row.get("target"), str) or row["target"] not in targets[row["kind"]]
            or not isinstance(row.get("label"), str) or not row["label"].strip()
            or not isinstance(row.get("point"), list) or len(row["point"]) != 2
            or any(type(coord) not in (int, float) or not 0 <= coord <= 1 for coord in row["point"])
            for row in rows) for town, rows in hotspots.items()):
        errors.append("frontier town hotspots need a known town and targets, labels and normalized points")
    return errors

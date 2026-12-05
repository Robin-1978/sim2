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

    if any(not positive(raw.get(key)) for key in ("cadence", "growth_every", "opening_cash")):
        errors.append("frontier cadence, growth_every and opening_cash must be positive integers")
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
    for key, row in raw["towns"].items():
        if not isinstance(row.get("leader"), str) or row["leader"] not in agents:
            errors.append(f"frontier town {key} must have a resident leader")
    for key, row in raw["market"].items():
        if row.get("town") not in towns or not positive(row.get("cash")) or not (
                count_map(row.get("stock"), gear | supplies) and count_map(row.get("demand"), supplies)):
            errors.append(f"frontier shop {key} has invalid town, cash, stock or demand")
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
        if not positive(row.get("level", 1)) or not valid_loot(row.get("bonus_loot", [])):
            errors.append(f"frontier biome {key} has invalid level or bonus_loot")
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
    if hook is not None:
        if (not isinstance(hook, dict) or hook.get("town") not in towns or hook.get("buyer") not in raw["market"]
                or hook.get("item") not in supplies or hook.get("region") not in raw["initial_regions"]
                or not positive(hook.get("quantity")) or not hook.get("purpose")):
            errors.append("frontier opening_order must name a town, buyer, item, quantity, region and purpose")
    for key, row in raw["initial_regions"].items():
        if row.get("biome") not in biomes or row.get("town") not in towns or not positive(row.get("cost")):
            errors.append(f"frontier region {key} has invalid biome, town or travel cost")
    return errors

"""Validate references and quantities in a frontier world pack."""
from __future__ import annotations

from typing import Any

from ..platform.frontier.combat import PHASES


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
    for key, row in raw["initial_regions"].items():
        if row.get("biome") not in biomes or row.get("town") not in towns or not positive(row.get("cost")):
            errors.append(f"frontier region {key} has invalid biome, town or travel cost")
    return errors

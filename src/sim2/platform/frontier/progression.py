"""Project the rules that apply to fresh and previously saved hunting grounds."""
from __future__ import annotations


def expedition_turns(region: dict, guard: bool) -> int:
    return max(1, region["cost"] - int(region["camp"]) - int(guard and region["cost"] >= 3)
               - region.get("charted", {}).get("shortcut", 0))


def provisions(turns: int) -> int:
    return turns // 2


def configure_region(cfg: dict, row: dict, depth: int) -> None:
    biome = cfg["biomes"][row["biome"]]
    row["level"] = biome.get("level", 1) + max(0, depth - 1)
    row["drops"] = {**row.get("drops", {}), **biome["drops"]}
    if harvest := biome.get("harvest"):
        row["harvest"] = {**row.get("harvest", {}), **harvest}
    configured = biome.get("bonus_loot", [biome["rare"]] if "rare" in biome else ())
    bonuses = {spec["item"]: dict(spec) for spec in configured}
    for spec in cfg.get("advanced_loot", ()):
        if row["level"] >= spec["level"]:
            bonuses[spec["item"]] = {"item": spec["item"], "percent": spec["percent"]}
    row["bonus_loot"] = list(bonuses.values())


def hunt_rank(cfg: dict, key: str) -> int:
    policy = cfg.get("hunt_progression")
    suffix = key.removeprefix("wild-")
    if not policy or suffix == key or not suffix.isdecimal():
        return 0
    depth = int(suffix)
    return max(0, 1 + (depth - policy["threshold"]) // policy["steps_per_band"])


def encounter_profile(region: dict, rank: int) -> dict:
    if not rank:
        return {}
    pattern = list(region["pattern"])
    while pattern.count("rush") < (2 if rank >= 6 else 1):
        pattern.append("rush")
    sequence = []
    for index, stance in enumerate(pattern):
        sequence.append(stance)
        if stance == "rush" and pattern[(index + 1) % len(pattern)] != "exposed":
            sequence.append("exposed")
    return {"hp": region["hp"] + rank * 2, "pattern": sequence, "rush_damage": 2 + min(3, (rank + 1) // 2),
            "hunt_rank": rank}


def hunting_drops(cfg: dict, drops: dict, rank: int) -> dict:
    reward = cfg.get("hunt_progression", {}).get("rank_reward")
    if not rank or not reward:
        return drops
    item = reward["item"]
    count = min(reward["limit"], reward["base"] + (rank - 1) // reward["ranks_per_unit"])
    return {**drops, item: drops.get(item, 0) + count}


def add_sample_demand(cfg: dict, state: dict, sample: str) -> None:
    policy = cfg.get("commerce")
    if policy and sample.startswith("sample-"):
        for shop in policy["hunt_buyers"]:
            state["shops"][shop]["demand"].setdefault(sample, policy["sample_capacity"])


def improve_gear(cfg: dict, gear: dict, number: int) -> None:
    grade_bonus = (hunt_rank(cfg, f"wild-{number}") + 1) // 2
    extra = grade_bonus - gear.get("field_grade_bonus", 0)
    if extra:
        gear["grade"] += extra
        gear["damage"] += extra
        gear["durability"] += 2 * extra
        gear["field_grade_bonus"] = grade_bonus


def update_authored_content(cfg: dict, state: dict) -> None:
    for key, row in state["regions"].items():
        suffix = key.removeprefix("wild-")
        configure_region(cfg, row, int(suffix) if suffix.isdecimal() else 0)
    for key, spec in cfg["gear"].items():
        current = state["gear"].setdefault(key, spec.copy())
        current.setdefault("grade", spec.get("grade", 1))
    for key, recipe in cfg["recipes"].items():
        state["recipes"].setdefault(key, recipe.copy())
    for gear in state["gear"].values():
        if number := gear.get("generation"):
            improve_gear(cfg, gear, number)
    for key, merchant in cfg["market"].items():
        for item, count in merchant["demand"].items():
            state["shops"][key]["demand"].setdefault(item, count)
    for sample in state.get("materials", {}):
        add_sample_demand(cfg, state, sample)

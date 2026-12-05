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
    configured = biome.get("bonus_loot", [biome["rare"]] if "rare" in biome else ())
    bonuses = {spec["item"]: dict(spec) for spec in configured}
    for spec in cfg.get("advanced_loot", ()):
        if row["level"] >= spec["level"]:
            bonuses[spec["item"]] = {"item": spec["item"], "percent": spec["percent"]}
    row["bonus_loot"] = list(bonuses.values())


def update_authored_content(cfg: dict, state: dict) -> None:
    for key, row in state["regions"].items():
        suffix = key.removeprefix("wild-")
        configure_region(cfg, row, int(suffix) if suffix.isdecimal() else 0)
    for key, spec in cfg["gear"].items():
        current = state["gear"].setdefault(key, spec.copy())
        current.setdefault("grade", spec.get("grade", 1))
    for key, recipe in cfg["recipes"].items():
        state["recipes"].setdefault(key, recipe.copy())
    for key, merchant in cfg["market"].items():
        for item, count in merchant["demand"].items():
            state["shops"][key]["demand"].setdefault(item, count)

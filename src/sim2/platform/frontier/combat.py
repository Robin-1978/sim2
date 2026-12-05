"""Resolve one telegraphed encounter, for residents and visitors alike."""
from __future__ import annotations

from random import Random

PHASES = {
    "curl": ("缩团", "伤害减二；本拍不攻击", 0),
    "strike": ("舒展", "露出弱点；反击造成一点伤害", 1),
    "rest": ("歇息", "本拍不攻击", 0),
    "exposed": ("显形", "可以直接命中", 0),
    "veil": ("雾隐", "通常只受一点伤害；反击一点", 1),
    "lantern": ("亮灯", "反击一点；重击可能引来残影", 1),
    "shell": ("闭壳", "伤害减二；可以收集灯蜜", 0),
    "shift": ("闪跃", "通常打不中；可以观察落点", 1),
}
MOVES = {"probe": "试探", "echo": "回响", "rest": "调息", "observe": "观察", "flee": "撤回路标"}


def begin(region_id: str, region: dict, actor: dict) -> dict:
    return {"region": region_id, "hp": region["hp"], "focus": 3, "beat": 0,
            "seen": 0, "revealed": -1, "shadow": False, "observed": False,
            "health": actor["health"]}


def phase(region: dict, fight: dict) -> str:
    result = region["pattern"][fight["beat"] % len(region["pattern"])]
    return "exposed" if result == "veil" and fight["revealed"] >= fight["beat"] else result


def moves(region: dict, fight: dict) -> list[str]:
    allowed = ["probe", "rest", "flee"]
    if fight["focus"] >= 2:
        allowed.insert(1, "echo")
    if not fight["observed"] and region.get("observe", {}).get("phase") == phase(region, fight):
        allowed.insert(-1, "observe")
    return allowed


def step(region: dict, gear: dict, condition: int, fight: dict, action: str) -> tuple[str, str]:
    stance = phase(region, fight)
    trait = gear["trait"] if condition else "plain"
    counter = PHASES[stance][2] + int(fight["shadow"])
    damage = 0
    if action == "probe":
        damage = int(not fight["shadow"])
        counter -= int(fight["shadow"])
        fight["shadow"] = False
        fight["focus"] = min(3, fight["focus"] + 1)
    elif action == "echo":
        fight["focus"] -= 2
        damage = gear["damage"] if condition else 2
        if trait == "reveal":
            fight["revealed"] = fight["beat"] + 1
        if stance == "lantern" and damage >= 3:
            fight["shadow"] = True
    elif action == "rest":
        fight["focus"] = min(3, fight["focus"] + 2 + int(trait == "steady"))
        counter = max(0, counter - 1)
    elif action == "observe":
        fight["seen"] += 1
        if fight["seen"] >= region["observe"].get("count_phases", 1):
            fight["observed"] = True
            return "observed", "收集成功，猎物自行离开。"
    if stance in {"curl", "shell"} and not (action == "echo" and trait == "breaker"):
        damage = max(0, damage - 2)
    elif stance == "veil" and not (action == "echo" and trait == "reveal"):
        damage = min(1, damage)
    elif stance == "shift" and trait != "tracker":
        damage = 0
    fight["hp"] = max(0, fight["hp"] - damage)
    fight["beat"] += 1
    if not fight["hp"]:
        return "victory", f"造成 {damage} 点伤害，狩猎成功。"
    fight["health"] = max(0, fight["health"] - counter)
    if not fight["health"]:
        return "down", "你倒下了，被送回镇门。"
    if action == "flee":
        return "flee", f"离开遭遇，承受 {counter} 点伤害。"
    return "", f"造成 {damage} 点伤害，承受 {counter} 点。"


def loot(region: dict, seed: str) -> dict[str, int]:
    drops = dict(region["drops"])
    rare = region.get("rare")
    if rare and Random(seed).randrange(100) < rare["percent"]:
        drops[rare["item"]] = 1
    return drops

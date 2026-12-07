"""Resolve one telegraphed encounter, for residents and visitors alike."""
from __future__ import annotations

from random import Random

from ...dsl.frontier import PHASES

MAX_HEALTH = 6
MOVES = {"probe": "试探", "echo": "回响", "rest": "调息", "observe": "观察", "sidestep": "侧闪冲撞", "flee": "撤回路标"}
TRAIT_PHASES = {"breaker": {"curl", "shell"}, "reveal": {"veil"}, "tracker": {"shift"}}


def begin(region_id: str, region: dict, actor: dict) -> dict:
    return {"region": region_id, "hp": region["hp"], "focus": 3, "beat": 0,
            "seen": 0, "revealed": -1, "shadow": False, "observed": False,
            "encounter_profile": {key: region[key] for key in ("hp", "pattern", "rush_damage", "hunt_rank") if key in region},
            "health": actor["health"], **actor.pop("meal", {})}


def phase(region: dict, fight: dict) -> str:
    result = region["pattern"][fight["beat"] % len(region["pattern"])]
    return "exposed" if result == "veil" and fight["revealed"] >= fight["beat"] else result


def hint(region: dict, stance: str) -> str:
    if stance == "rush" and "rush_damage" in region:
        return f'冲撞造成 {region["rush_damage"]} 点伤害。保留一点专注侧闪，下一拍再出手。'
    challenge = region.get("challenge")
    if challenge and challenge["phase"] == stance:
        return challenge["hint"]
    return PHASES[stance][1]


def weapon_profile(gear: dict, condition: int) -> dict:
    if not condition:
        return {"echo_cost": 2, "echo_damage": 2, "probe_damage": 1, "rest_guard": 0}
    return {"echo_cost": gear.get("echo_cost", 2), "echo_damage": gear["damage"],
            "probe_damage": gear.get("probe_damage", 1), "rest_guard": gear.get("rest_guard", 0)}


def moves(region: dict, fight: dict, echo_cost: int = 2) -> list[str]:
    allowed = ["probe", "rest", "flee"]
    if fight["focus"] >= echo_cost:
        allowed.insert(1, "echo")
    if phase(region, fight) == "rush" and fight["focus"] > 0:
        allowed.insert(0, "sidestep")
    if not fight["observed"] and region.get("observe", {}).get("phase") == phase(region, fight):
        allowed.insert(-1, "observe")
    return allowed


def move_outcomes(region: dict, gear: dict, condition: int, fight: dict, actions: list[str]) -> dict[str, dict]:
    """Preview the same deterministic beat used when committing the move."""
    outcomes = {}
    for action in actions:
        simulated = dict(fight)
        result, _ = step(region, gear, condition, simulated, action)
        outcomes[action] = {"damage": fight["hp"] - simulated["hp"],
                            "injury": fight["health"] - simulated["health"],
                            "focus": simulated["focus"] - fight["focus"], "result": result}
    return outcomes


def step(region: dict, gear: dict, condition: int, fight: dict, action: str) -> tuple[str, str]:
    stance = phase(region, fight)
    trait = gear["trait"] if condition else "plain"
    profile = weapon_profile(gear, condition)
    focus_before = fight["focus"]
    counter = (region.get("rush_damage", PHASES[stance][2]) if stance == "rush" else PHASES[stance][2]) + int(fight["shadow"])
    damage = 0
    if action == "probe":
        damage = profile["probe_damage"] if not fight["shadow"] else 0
        counter -= int(fight["shadow"])
        fight["shadow"] = False
        fight["focus"] = min(3, fight["focus"] + 1)
    elif action == "echo":
        fight["focus"] -= profile["echo_cost"]
        damage = profile["echo_damage"] + fight.pop("echo_bonus", 0)
        if trait == "reveal":
            fight["revealed"] = fight["beat"] + gear.get("reveal_turns", 1)
        if stance == "lantern" and damage >= 3:
            fight["shadow"] = True
    elif action == "sidestep":
        fight["focus"] -= 1
        counter = 0
    elif action == "rest":
        fight["focus"] = min(3, fight["focus"] + 2 + int(trait == "steady"))
        counter = max(0, counter - 1)
        if profile["rest_guard"] and not fight.get("weapon_guard_used"):
            fight["ward"] = fight.get("ward", 0) + profile["rest_guard"]
            fight["weapon_guard_used"] = True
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
    if (stance in TRAIT_PHASES.get(trait, ()) and damage > 0 and (trait == "tracker" or action == "echo")
            or trait == "steady" and action == "rest" and focus_before == 0 and fight["focus"] == 3):
        fight["demonstrated"] = {"stance": stance, "move": action, "damage": damage, "focus": fight["focus"]}
    fight["hp"] = max(0, fight["hp"] - damage)
    fight["beat"] += 1
    if not fight["hp"]:
        return "victory", f"造成 {damage} 点伤害，狩猎成功。"
    if counter and fight.get("ward"):
        absorbed = min(counter, fight["ward"])
        fight["ward"] -= absorbed
        counter -= absorbed
    fight["health"] = max(0, fight["health"] - counter)
    if not fight["health"]:
        return "down", "你倒下了，被送回镇门。"
    if action == "flee":
        return "flee", f"离开遭遇，承受 {counter} 点伤害。"
    if action == "sidestep":
        return "", "你侧闪避开了冲撞。猎物下一拍露出空当。"
    return "", f"造成 {damage} 点伤害，承受 {counter} 点。"


def loot(region: dict, seed: str) -> dict[str, int]:
    drops = dict(region["drops"])
    rng = Random(seed)
    for bonus in region.get("bonus_loot", ()):
        if rng.randrange(100) < bonus["percent"]:
            item = bonus["item"]
            drops[item] = drops.get(item, 0) + 1
    return drops

"""Choose distinct names and playable challenges for newly found hunting grounds."""
from __future__ import annotations

import re
from collections import Counter
from itertools import count
from unicodedata import normalize

from .decisions import request_decision, short_text


def label_key(name: str) -> str:
    base = re.sub(r"\s*[·•]\s*\d+\s*$", "", name)
    return re.sub(r"[\W_]+", "", normalize("NFKC", base).casefold())


def unused_name(names: list[str], suffixes: list[str], used: set[str], number: int) -> str:
    start = (number - 1) % len(names)
    ordered = names[start:] + names[:start]
    for suffix in ("", *suffixes):
        for base in ordered:
            candidate = base + suffix
            if label_key(candidate) not in used:
                return candidate
    for index in count(number):
        candidate = f"{ordered[0]}第{index}段"
        if label_key(candidate) not in used:
            return candidate


def challenge_options(policy: dict, pattern: list[str], previous: list[dict]) -> dict:
    known = [site["challenge"]["id"] for site in previous if site.get("challenge")]
    choices = {key: spec for key, spec in policy.get("challenges", {}).items() if spec["phase"] not in pattern}
    if known and len(choices) > 1:
        choices.pop(known[-1], None)
    usage = Counter(known)
    least_used = min((usage[key] for key in choices), default=0)
    return {key: spec for key, spec in choices.items() if usage[key] == least_used}


def propose(game, biome: str, number: int, motive: str, facts: dict) -> dict:
    config = game.cfg
    profile = config["biomes"][biome]
    regions = sorted(game.data["regions"].values(), key=lambda site: site.get("discovered_at", -1))
    used = {label_key(site["name"]) for site in regions}
    policy = config.get("hunt_variants", {})
    peers = [site for site in regions if site["biome"] == biome]
    challenges = challenge_options(policy, profile["pattern"], peers) if peers else {}
    fallback_name = unused_name(profile["names"], policy.get("name_suffixes", []), used, number)
    phase_choices = set(profile["pattern"]) | {"rest", "strike"}
    cuisines = config.get("cuisine", {})

    def resolve_challenge(key: object) -> dict | None:
        selected = key if isinstance(key, str) and key in challenges else next(iter(challenges), None)
        return {"id": selected, **challenges[selected]} if selected else None

    def validate(answer: dict) -> dict | None:
        pattern = answer.get("pattern")
        if (not isinstance(pattern, list) or not 3 <= len(pattern) <= 5
                or not all(isinstance(phase, str) and phase in phase_choices for phase in pattern)
                or not set(profile["pattern"]) <= set(pattern)):
            return None
        hp = answer.get("extra_hp")
        if type(hp) is not int or not 0 <= hp <= 2:
            return None
        name = short_text(answer.get("name"), 14)
        normalized = label_key(name)
        cuisine = answer.get("cuisine")
        return {"name": name if normalized and normalized not in used else fallback_name,
                "pattern": pattern, "extra_hp": hp,
                "cuisine": cuisine if isinstance(cuisine, str) and cuisine in cuisines else None,
                "challenge": resolve_challenge(answer.get("challenge"))}

    result = request_decision(game, "god", config["roles"]["steward"], "form_new_region", {
        "biome": biome, "sample_names": profile["names"], "reason": motive, "index": number,
        "recent_site_names": [site["name"] for site in peers[-8:]],
        "base_pattern": profile["pattern"], "phase_choices": sorted(phase_choices),
        "challenges": challenges, "cuisine": list(cuisines),
        "agenda_evidence": {"surveys": facts["surveys"], "sites": facts["discovery_review"]["sites"],
                            "selected_candidate": facts["candidates"][biome]},
        "response": {"name": "拟一个近期地点没有用过的名字", "pattern": "3至5拍数组，必须含每个基础姿态",
                     "challenge": "从给出的对策选键，无选项时留空", "extra_hp": "0至2整数",
                     "cuisine": "适合此地材料的料理方向，可空"},
    }, validate)
    return result or {"name": fallback_name, "challenge": resolve_challenge(None)}

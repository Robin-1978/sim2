"""Give frontier chapters the evidence and playable choices from this settlement."""

from .commissions import work_board
from .decisions import request_decision, short_text
from .economy import stock


SOURCES = {"agenda", "region", "research", "commission"}


def narrate_discovery(game, issue: dict, surveys: int) -> None:
    region_id, item = issue["region"], issue["gear"]
    region = game.data["regions"][region_id]
    actor = game.cfg["roles"]["steward"]
    town = game.data["towns"][issue["town"]]["name"]
    gear = game.data["gear"][item]["name"]
    recipe = game.data["recipes"][item]
    maker = game.data["shops"][recipe["maker"]]
    cost = game.cost(region)
    sources = {row["kind"]: row["text"] for row in game.events if row.get("region") == region_id and row["kind"] in SOURCES}
    prior = next((row for row in reversed(game.data["history"]) if row["kind"] == "chronicle"), None)
    chart = next((row for row in work_board(game) if row["id"] == issue.get("commission") and row["status"] == "open"), None)
    followups = {"visit": {"region": region_id, "town": town, "rations": cost},
                 "recipe": {"item": item, "name": gear, "inputs": recipe["inputs"],
                            "maker_stock": {key: stock(maker, key) for key in recipe["inputs"]}}}
    if chart:
        followups["chart"] = {key: chart[key] for key in ("id", "title", "reward", "due")}
    required_source = {"visit": "region", "recipe": "research", "chart": "commission"}

    def validate(answer: dict) -> dict | None:
        angle = answer.get("choice")
        followup = answer.get("followup")
        refs = answer.get("source_refs")
        note = short_text(answer.get("note"), 80)
        if (angle not in ("traveler", "naturalist") or not isinstance(followup, str) or followup not in followups
                or not isinstance(refs, list) or not 1 <= len(refs) <= len(sources) or "region" not in refs
                or required_source[followup] not in refs
                or not all(isinstance(ref, str) and ref in sources for ref in refs) or not note):
            return None
        return {"choice": angle, "followup": followup, "source_refs": list(dict.fromkeys(refs)), "note": note}

    result = request_decision(game, "story", actor, "chronicle", {
        "found": region["name"], "town": town, "cost": cost, "observed": surveys, "research": gear,
        "beast": region["beast"], "trace": region["description"], "options": ["traveler", "naturalist"],
        "previous_chapter": {key: prior[key] for key in ("id", "turn", "text")} if prior else None,
        "source_refs": sources, "followups": followups,
        "required_source_by_followup": {key: required_source[key] for key in followups},
        "response": {"choice": "traveler 或 naturalist", "source_refs": "选用的回执键数组，必须含 region",
                     "note": "沿河旅人或博物志的一句旁白，最多80字，只写现场感受或对下一步的期待。款项、数字、缺货和已完成的行动留给回执核对",
                     "followup": "从已开放的选项键选择一步"},
    }, validate) or {"choice": "traveler"}
    focus = result["choice"]
    line = (f'向导的勘察让{region["name"]}出现在{town}的路图上。往返需准备 {cost} 份口粮。'
            if focus == "traveler" else f'{region["name"]}留下了{region["beast"]}的活动迹象。{region["description"]}')
    followup = result.get("followup", "chart" if chart else "visit")
    game.emit("chronicle", line, actor=actor, role="story", region=region_id, focus=focus,
              note=result.get("note", ""), cited_sources=result.get("source_refs", []),
              previous_chapter_id=prior["id"] if prior else None,
              followup_item=item if followup == "recipe" else None,
              followup_commission=chart["id"] if followup == "chart" and chart else None)

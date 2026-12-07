"""Exercise Frontier Agents with a fixed growth checkpoint and paired market prices."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from contextlib import closing
from pathlib import Path

from sim2.api.service import ControlService
from sim2.bootstrap.service import create_instance
from sim2.llm.gateway import LLMRouter
from sim2.platform.frontier.game import Frontier
from sim2.platform.frontier.decisions import reflect
from sim2.platform.frontier.world import develop, run_market
from worlds import world_path


ROLES = ("agent_decision", "agent_reflection", "director", "god", "story")


class Observe:
    def __init__(self, provider, calls: list[dict]):
        self.provider = provider
        self.config = provider.config
        self.completion_budget = provider.completion_budget
        self.calls = calls

    def complete_json(self, *, system: str, context: str) -> dict:
        capture = {"system": system, "input": json.loads(context)}
        self.calls.append(capture)
        reply = self.provider.complete_json(system=system, context=context)
        if isinstance(reply, dict):
            capture["reply_fields"] = sorted(key for key in reply if not key.startswith("_"))
            if capture["input"]["task"] == "design_equipment":
                capture["equipment_reply"] = {key: reply[key] for key in ("choice", "missing_inputs", "wage_shortfall") if key in reply}
        return reply


def trial(root: Path, provider: str) -> dict:
    root.mkdir(parents=True, exist_ok=True)
    calls = []
    router = LLMRouter.from_default_config()
    providers = {role: Observe(router.new_provider_for_name(provider, role=role), calls) for role in ROLES}
    db = create_instance(world_path("river_cities"), "frontier-agent-context", root)
    with closing(ControlService(db)) as service:
        assert service.enter_player("hero", "hunter", "猎人")["status"] == "accepted"
        game = Frontier(service.platform, "hero")
        game.command("watch", "", game.revision, 5)

        # Keep real opening-economy receipts. This fixed checkpoint has a proven
        # site and two Director deferrals, so the third review must offer growth.
        game = Frontier(service.platform, "hero", providers)
        game.data.update(turn=17, prospects=3)
        game.data["regions"]["mist"]["visits"] = 2
        with game.store.transaction():
            for kind, turn, actor, role in (
                ("player_survey", 5, "hero", ""), ("victory", 5, "hero", ""),
                ("agenda", 6, "steward", "director"), ("agenda", 12, "steward", "director"),
            ):
                row = {"kind": kind, "turn": turn, "actor": actor, "role": role, "text": kind}
                if actor == "hero":
                    row["region"] = "mist"
                row["id"] = game.repo.events.append_event("frontier." + kind, actor, game.now, row)
                game.data["history"].append(row)
            game.repo.metadata.set(game.key, game.data)

        game.command("wait", "", game.revision)
        frontier = Frontier(service.platform, "hero", providers)
        projections = {call["input"]["task"]: call["input"] for call in calls}
        reflection = projections["review_actual_outcome"]
        actor = reflection["resident_profile"]["id"]
        receipt = reflection["facts"]["outcome"]["id"]
        view = frontier.command("talk", actor, frontier.revision)

        market_result = {}
        for price in (1, 12):
            shop_turn = Frontier(service.platform, "hero", {"agent_decision": providers["agent_decision"]})
            shop_turn.data["turn"] += 1  # Between municipal order shifts in both branches.
            shop_turn.cfg["supplies"]["soup"]["price"] = price
            shop_turn.data["recipes"] = {key: shop_turn.data["recipes"][key] for key in ("ration", "soup")}
            shop_turn.data["shops"]["cook"]["stock"].update(soup=0, ration=0, grain=4, meat=4)
            run_market(shop_turn, {"smith"})
            row = next((row for row in shop_turn.events if row["kind"] == "production"), {})
            decision = next(call for call in shop_turn.audit if call.task == "production")
            market_result[price] = {"choice": next(iter(row.get("goods", {})), "wait"),
                                    "status": decision.status, "cost": row.get("cash_delta"),
                                    "inventory_after": row.get("inventory_after")}

        saved = Frontier(service.platform, "hero")
        duplicate = Frontier(service.platform, "hero", {"agent_reflection": providers["agent_reflection"]})
        duplicate.data["history"] = [row for row in duplicate.data["history"] if row["id"] == receipt]
        before_repeat = len(calls)
        reflect(duplicate)
        deferred_reflection = len(calls) == before_repeat

        thin = Frontier(service.platform, "hero", {"director": providers["director"]})
        thin.data.update(prospects=0, dry_survey=0)
        before_regions = set(thin.data["regions"])
        develop(thin)
        thin_decision, = thin.audit

        (root / "frontier-prompts.jsonl").write_text(
            "".join(json.dumps(call, ensure_ascii=False) + "\n" for call in calls), encoding="utf-8",
        )
        first_by_task = {}
        for call in calls:
            first_by_task.setdefault(call["input"]["task"], call["input"])
        snapshots = {task: call["facts"] for task, call in first_by_task.items()}
        history = {row["id"]: row for row in view["history"]}
        rows = game.store.connection.execute("SELECT role,task_type,status,response_json FROM llm_call").fetchall()
        outcomes = Counter((row["role"], row["status"]) for row in rows)
        decisions = {row["task_type"].removeprefix("frontier_"): json.loads(row["response_json"])
                     for row in rows if row["status"] == "ok"}
        region = view["regions"].get("wild-1", {})
        formation = decisions.get("form_new_region", {})
        equipment = decisions.get("design_equipment", {})
        workshop = snapshots.get("design_equipment", {}).get("workshop", {})
        research = next((row for row in history.values() if row["kind"] == "research" and row.get("item") == "gear-1"), {})
        chapter = next((row for row in history.values() if row["kind"] == "chronicle" and row["region"] == "wild-1"), {})
        source_kinds = {history[key]["kind"] for key in chapter.get("source_event_ids", ()) if key in history}
        story = decisions.get("chronicle", {})
        followup = story.get("followup")
        selected_chart = next((row for row in view["commissions"] if row["id"] == chapter.get("followup_commission")), {})
        reflect_outcome = reflection["facts"]["outcome"]
        decisions_quality = {
            "agent_decision": {
                "input": {"has_market_quotes": bool(snapshots.get("hunting", {}).get("quotes_if_goods_are_sold_after_the_hunt")),
                          "different_residents_use_their_own_config": first_by_task["hunting"]["identity"]["traits"]
                              == saved.people["field_hunter"]["traits"] and first_by_task["production"]["identity"]["traits"]
                              == saved.people["cook"]["traits"] and saved.people["field_hunter"]["traits"] != saved.people["cook"]["traits"]},
                "output": {"reverses_under_price_change": market_result[1]["choice"] == "ration" and market_result[12]["choice"] == "soup",
                           "both_proposals_passed": all(row["status"] == "ok" for row in market_result.values())},
                "outcome": {"actual_cost_and_output": all(
                    row["cost"] == -1 and (row["inventory_after"] or {}).get(row["choice"], 0) > 0
                    for row in market_result.values())},
            },
            "agent_reflection": {
                "input": {"receipt_belongs_to_reflector": history.get(receipt, {}).get("actor") == actor,
                          "sales_after_production_only": all(row["id"] > receipt for row in reflection["facts"].get("same_shop_sales_since_outcome", []))},
                "output": {"lesson_cites_own_receipt": decisions.get("review_actual_outcome", {}).get("event_id") == receipt},
                "outcome": {"used_in_next_prompt": any(lesson["source"] == receipt for lesson in first_by_task["town_conversation"]["learned_outcomes"]),
                            "same_evidence_costs_no_call": deferred_reflection},
            },
            "director": {
                "input": {"strong_evidence_and_candidate_tradeoffs": snapshots["regional_agenda"]["discovery_review"]["must_open"]
                              and set(snapshots["regional_agenda"]["candidates"]) == set(snapshots["regional_agenda"]["options"]),
                          "visits_separate_from_population": snapshots["regional_agenda"]["site_activity"]["mist"]["visits"] == 2,
                          "thin_evidence_only_allows_observation": json.loads(thin_decision.context)["facts"]["options"] == ["observe"]},
                "output": {"defers_when_blocked": thin_decision.status == "ok" and thin_decision.response.get("choice") == "observe",
                           "picks_an_explained_new_direction": bool(decisions.get("regional_agenda", {}).get("text"))},
                "outcome": {"strong_grows_thin_does_not": bool(region) and set(thin.data["regions"]) == before_regions},
            },
            "god": {
                "input": {"selected_agenda_passed_on": snapshots.get("form_new_region", {}).get("biome") == decisions.get("regional_agenda", {}).get("choice"),
                          "workshop_requirements_present": bool(workshop.get("inputs")),
                          "each_trait_has_its_real_effect": all(row.get("effect") for row in snapshots.get("design_equipment", {}).get("offered_traits", {}).values())
                              and set(snapshots.get("design_equipment", {}).get("offered_traits", {}))
                              == set(snapshots.get("design_equipment", {}).get("options", []))},
                "output": {"valid_design_keeps_ecology": bool(formation) and set(snapshots["form_new_region"]["base_pattern"]) <= set(formation["pattern"]),
                           "selects_supported_trait": equipment.get("choice") in snapshots.get("design_equipment", {}).get("options", []),
                           "states_real_material_and_wage_shortfalls": bool(workshop) and equipment.get("missing_inputs") == {
                               item: rule["required"] - rule["on_hand"] for item, rule in workshop["inputs"].items()
                               if rule["required"] > rule["on_hand"]} and equipment.get("wage_shortfall") == max(0, workshop["wage"] - workshop["cash"])},
                "outcome": {"actual_playable_site_and_recipe": bool(region) and region.get("name") == f"{formation.get('name')} · 1"
                              and region.get("pattern") == formation.get("pattern")
                              and view["gear"].get("gear-1", {}).get("trait") == equipment.get("choice") and "gear-1" in view["recipes"],
                            "recorded_shortfalls_agree": bool(equipment) and research.get("missing_inputs") == equipment["missing_inputs"]
                                and research.get("wage_shortfall") == equipment["wage_shortfall"]},
            },
            "story": {
                "input": {"canonical_sources_and_options": {"agenda", "region", "research"} <= snapshots.get("chronicle", {}).get("source_refs", {}).keys()
                          and bool(snapshots.get("chronicle", {}).get("followups"))},
                "output": {"followup_cites_its_source": snapshots.get("chronicle", {}).get("required_source_by_followup", {}).get(followup)
                           in story.get("source_refs", [])},
                "outcome": {"real_chapter_and_receipts": bool(chapter.get("note")) and {"agenda", "region", "research"} <= source_kinds,
                            "followup_currently_available": ((followup == "visit" and bool(region))
                                or (followup == "recipe" and chapter.get("followup_item") in view["recipes"])
                                or (followup == "chart" and selected_chart.get("status") == "open" and not selected_chart.get("acceptance", {}).get("blocked")))},
            },
        }
        for role in ROLES:
            requests = [call["input"] for call in calls if call["input"]["role"] == role]
            decisions_quality[role]["input"]["clear_goal_and_identity"] = bool(requests) and all(
                call.get("objective") and call.get("completion_evidence") and (
                    call.get("resident_profile") and call.get("goal") if role.startswith("agent_") else
                    call["actor"] == role and call["source_participant"] and not call["goal"])
                for call in requests)
            decisions_quality[role]["output"]["no_provider_or_contract_failures"] = outcomes[role, "ok"] > 0 and all(
                status == "ok" for row_role, status in outcomes if row_role == role)
        passed = all(value for role in decisions_quality.values() for section in role.values() for value in section.values())
        return {"passed": passed, "model": providers["agent_decision"].config.model, "quality": decisions_quality,
                "calls": {role: outcomes[role, "ok"] for role in ROLES}, "site": region.get("name"),
                "chapter_sources": sorted(source_kinds), "market": market_result, "reflection_kind": reflect_outcome["kind"],
                "cache": game.repo.llm.llm_cache_metrics()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", default="remote")
    parser.add_argument("--runtime-dir", type=Path, required=True)
    args = parser.parse_args()
    result = trial(args.runtime_dir, args.provider)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

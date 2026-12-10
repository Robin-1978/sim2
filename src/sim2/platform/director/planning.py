"""Validate the Director's next evolution plan and follow its observed outcome.

The Director owns intent, not content.  It reads the shared growth ledger and
writes one renewable ``season_plan`` (target cell, baseline, expiry).  Story
uses the plan for narrative direction; God receives the same target in its
context and its configured structural task. A world proposal cannot substitute a
research source for the requested structural cell.

"""

from __future__ import annotations

from dataclasses import dataclass

import hashlib
import json
from typing import TYPE_CHECKING, Any, Callable

from ...world.agent_policies import objective_contract, objective_instructions, role_protocol
from ..action_pacing import generated_action_pacing
from ...world.agent_tools import PLAN_SUBMIT_TOOL
from ...world.evolution.model_task import ModelTask
from ...world.evolution.agent_roles import growth_task, planning_role, role_tools, workflow_profile
from ...world.evolution.observation import observation_receipts

from ..growth import build_growth_ledger, growth_count, growth_outcome_evidence
from ...world.growth_evidence import GrowthEvidence
from ..growth import match_growth_evidence
from ..service import PlatformService


if TYPE_CHECKING:
    from ..events import EventService
    from ..rule_runtime import RuntimeRules


@dataclass(eq=False, repr=False)
class DirectorService(PlatformService):
    """Plan structural work and review its observed outcomes."""

    events: EventService
    rules: RuntimeRules

    def current_plan_id(self) -> str | None:
        return (self.store.repositories.metadata.get("season_plan", {}) or {}).get("plan_id")

    def _counts(self, config: dict[str, Any]) -> dict[str, int]:
        store = self.store
        targets = config.get("targets", [])
        behavior_action = config.get("behavior_action")
        ledger = build_growth_ledger(store) if not behavior_action or set(targets) != {"verb"} else None
        return {
            target: growth_count(store, target, behavior_action=behavior_action, ledger=ledger)
            for target in targets
        }

    def _plan_due(self, minute: int, config: dict[str, Any]) -> bool:
        current = self.store.repositories.metadata.get("season_plan", {}) or {}
        metric_changed = (
            current.get("status") == "active"
            and current.get("target_cell") == "verb"
            and current.get("behavior_action") != config.get("behavior_action")
        )
        return (metric_changed or bool(self._replan_event(config, current))
                or self._should_kickoff(minute, config) or minute % int(config["cadence_minutes"]) == 0)

    def _replan_event(self, config: dict[str, Any], plan: dict[str, Any]) -> int | None:
        if plan.get("status") != "active":
            return None
        observe = plan.get("observe")
        expected = {stage["event"] for stage in [observe, *observe.get("then", [])]} if observe else set()
        # An expected outcome advances this plan, even if it also wakes later reviews.
        event_types = [kind for kind in config.get("replan_on", []) if kind not in expected]
        if not event_types:
            return None
        newest = self.store.repositories.events.recent_events_by_types(event_types, limit=1)
        if newest and newest[0]["event_id"] > int(plan.get("event_cursor") or 0):
            return newest[0]["event_id"]
        return None

    def _plan_followup(self, config: dict, plan: dict) -> dict | None:
        review = (config.get("followups") or {}).get(plan.get("target_cell")) or plan.get("followup")
        if not review:
            return None
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        role, profile = workflow_profile(evolution, review["role"])
        if profile.get("profile") in {"structure", "narrative"}:
            return {**review, "role": role}
        return None

    @staticmethod
    def _use_review_due(plan: dict, review: dict, evidence: GrowthEvidence, minute: int) -> bool:
        reviews = plan.get("use_review_count", int("use_review_minute" in plan))
        return (evidence.registration is not None and reviews < review.get("max_reviews", 1)
                and minute >= plan.get("use_review_minute", evidence.registered_minute) + review["after_minutes"])

    @staticmethod
    def _first_use_window_due(plan: dict, review: dict, evidence: GrowthEvidence) -> bool:
        return bool(review.get("observe_after_first_use") and evidence.first_use and not plan.get("first_use_event_id"))

    def _followup_due(self, config: dict, plan: dict, minute: int) -> bool:
        if plan.get("observe") or not plan.get("evidence"):
            return False
        review = self._plan_followup(config, plan)
        if review is None:
            return False
        evidence = match_growth_evidence(self.store, plan, plan["evidence"])
        return (evidence.outcome is not None or self._first_use_window_due(plan, review, evidence)
                or self._use_review_due(plan, review, evidence, minute))

    def _advance_plan(self, minute: int, config: dict[str, Any], counts: dict[str, int]) -> dict[str, Any] | None:
        store = self.store
        metadata = store.repositories.metadata
        with store.transaction():
            plan = dict(metadata.get("season_plan", {}) or {})
            if plan.get("status") != "active":
                return None
            target = plan.get("target_cell")
            replan_event = self._replan_event(config, plan)
            metric_changed = target == "verb" and plan.get("behavior_action") != config.get("behavior_action")
            growth = not metric_changed and counts.get(target, 0) > int(plan.get("baseline", 0) or 0)
            evidence = None
            if observe := plan.get("observe"):
                mainline = plan.get("mainline") or {}
                source_id = mainline.get("source_event_id", plan["event_cursor"])
                sources = store.repositories.events.events_by_ids([source_id])
                receipts, complete = observation_receipts(
                    store.repositories.events, observe, sources[0], through_minute=minute, public_only=True,
                ) if sources else ([], False)
                outcome_event = receipts[-1] if complete else None
                if receipts and not plan.get("first_use_event_id"):
                    plan["first_use_event_id"] = receipts[0]
                    metadata.set("season_plan", plan)
                if complete:
                    plan["use_event_ids"] = receipts
            elif growth:
                evidence = growth_outcome_evidence(store, plan)
                outcome_event = evidence.outcome
            else:
                outcome_event = None
            review = self._plan_followup(config, plan)
            if review and evidence and not outcome_event and self._first_use_window_due(plan, review, evidence):
                plan["first_use_event_id"] = evidence.first_use
                plan["expires_minute"] = max(plan["expires_minute"], evidence.first_use_minute + review["observe_after_first_use"])
                metadata.set("season_plan", plan)
            if outcome_event:
                plan.update(status="completed", completed_minute=minute, outcome_event_id=outcome_event,
                            attribution="observed_outcome")
                if evidence and evidence.commission_task_id:
                    attribution = ("commissioned_rule_observed" if target == "rule" and not plan.get("evidence")
                                   else "commissioned_registration_used")
                    plan.update(attribution=attribution, commission_task_id=evidence.commission_task_id)
                if evidence:
                    plan.update(registration_event_id=evidence.registration, first_use_event_id=evidence.first_use,
                                use_event_ids=evidence.use_event_ids)
                metadata.set("last_completed_season_plan", plan)
                if plan.get("mainline", {}).get("gap_id"):
                    outcomes = store.repositories.events.events_by_ids([outcome_event])
                    outcome = outcomes[0] if outcomes else {}
                    self.events.publish(
                        "director.plan.completed", plan.get("role") or planning_role(metadata.get("evolution", {})), minute,
                        {
                            "plan_id": plan["plan_id"], "target_cell": target, "outcome_event_id": outcome_event, **plan["mainline"],
                            "attribution": plan["attribution"],
                            **{key: plan[key] for key in ("commission_task_id", "registration_event_id") if key in plan},
                            **{key: outcome[key] for key in ("summary", "location_id", "paid", "units") if key in outcome},
                        },
                        wake="configured",
                    )
            elif metric_changed or replan_event or int(plan.get("expires_minute", 0) or 0) <= minute:
                plan.update(status="expired", completed_minute=minute)
                if replan_event:
                    plan.update(closure_reason="world stage changed", replan_event_id=replan_event)
                elif metric_changed:
                    plan["closure_reason"] = "growth metric changed"
                elif observe:
                    plan["closure_reason"] = "expected outcome was not observed"
                elif growth:
                    plan["closure_reason"] = "registered content has no verified use"
            else:
                if review and evidence and self._use_review_due(plan, review, evidence, minute):
                    reviews = plan.get("use_review_count", int("use_review_minute" in plan))
                    plan["use_review_minute"] = minute
                    plan["use_review_count"] = reviews + 1
                    plan["use_review_subject"] = evidence.subject
                    metadata.set("season_plan", plan)
                    task_id = f"director:use:{plan['plan_id']}" + (f":{reviews + 1}" if reviews else "")
                    store.repositories.evolution.put_evolution_task(
                        task_id, review["role"], review["role"], review["task"],
                        minute, 0, status="ready", data={"season_plan": plan, "source_event_id": evidence.registration, "use_review": True},
                    )
                self._ensure_plan_task(plan, minute)
                return plan
            metadata.set("season_plan", plan)
            self._remember_plan(plan)
        return None

    def _context_reason(self, config: dict[str, Any]) -> str:
        """Compact world context the Director uses for its plan brief."""

        world = self.store.repositories.metadata.get("world_properties", {}) or {}
        parts = [
            f"{key}={world.get(key)}"
            for key in (config.get("context_properties") or [])
            if key in world
        ]
        return ", ".join(parts)

    def _resident_context(self, config: dict, minute: int, gaps: list[dict]) -> list[dict[str, Any]]:
        # Sample perspectives, never outcomes. Reopening the same save at the
        # same planning minute presents the same witnesses to the Director.
        store = self.store
        limit = config["context_residents"]
        salt = f"{store.repositories.metadata.get('instance_id')}:{minute}:"
        resident_ids = store.repositories.entities.agent_ids(exclude_player=True)
        resident_ids.sort(key=lambda actor: hashlib.sha256((salt + actor).encode()).digest())
        # Funders and workers in the freshest evidence get the first seats.
        evidence = sorted((row for gap in gaps for row in gap["events"]), key=lambda row: -row["event_id"])
        parties = list(dict.fromkeys(
            row[field] for row in evidence for field in ("actor_id", "target_id", "buyer_id", "resident", "counterparty_id")
            if isinstance(row.get(field), str) and row[field] in resident_ids
        ))[:max(1, limit - 1)]
        stakeholders = []
        relations = config.get("context_relations", [])
        relationships = {}
        for actor in parties:
            for edge in store.repositories.entities.get_related_relationships(actor, limit=50):
                if edge.get("person") in resident_ids and edge.get("relation_strength", 0) != 0:
                    relationships.setdefault(actor, []).append({key: edge[key] for key in
                        ("person", "relation", "description", "direction") if key in edge})
                    if edge.get("relation") in relations:
                        stakeholders.append((relations.index(edge["relation"]), edge["person"]))
        by_interest = [person for _, person in sorted(stakeholders)]
        interested = list(dict.fromkeys([*parties, *by_interest]))[:max(1, limit - 1)]
        ranked = list(dict.fromkeys([*interested, *resident_ids]))
        result = []
        for actor in ranked[:limit]:
            resident = store.repositories.entities.get_agent(actor)
            state = resident.get("initial_state") or {}
            result.append({
                "name": str(resident.get("name") or actor)[:80], "role": str(resident.get("role") or "")[:80],
                "goal": str(resident.get("ultimate_goal") or "")[:180],
                "location": str(state.get("location_id") or "")[:80],
                "id": actor, "relationships": relationships.get(actor, [])[:4],
                "activity": str(state.get("active_behavior_id") or "")[:80],
            })
        return result

    def _should_kickoff(self, minute: int, config: dict[str, Any]) -> bool:
        """Create the first plan immediately when a short world needs direction."""

        if not config.get("kickoff") or minute <= 0:
            return False
        metadata = self.store.repositories.metadata
        if metadata.get("season_plan"):
            return False
        if metadata.get("last_completed_season_plan"):
            return False
        if metadata.get("season_plan_history"):
            return False
        return True

    def _remember_plan(self, plan: dict[str, Any]) -> None:
        """Keep a bounded plan history so a long run can be audited exactly."""

        store = self.store
        with store.transaction():
            history = dict(store.repositories.metadata.get("season_plan_history", {}) or {})
            history[str(plan.get("plan_id") or "")] = plan
            if len(history) > 50:
                ordered = sorted(history.items(), key=lambda item: int(item[1].get("created_minute", 0) or 0))
                history = dict(ordered[-50:])
            store.repositories.metadata.set("season_plan_history", history)

    def _eligible_targets(self, config: dict[str, Any], counts: dict[str, int]) -> list[str]:
        """Targets that have not reached the configured per-cell unit cap."""

        targets = [str(item) for item in config.get("targets", [])]
        limit = int(config.get("max_cell_units", 0) or 0)
        if limit <= 0:
            return targets
        return [target for target in targets if int(counts.get(target, 0) or 0) < limit]

    def _mark_saturated(self, config: dict[str, Any], minute: int) -> None:
        store = self.store
        limit = int(config.get("max_cell_units", 0) or 0)
        with store.transaction():
            store.repositories.metadata.set("season_plan", {
                "status": "saturated",
                "target_cell": None,
                "saturated_minute": int(minute),
                "max_cell_units": limit,
                "reason": f"all target cells reached max_cell_units={limit}",
            })

    def _eligible_gaps(self, config: dict[str, Any], minute: int, targets: list[str]) -> list[dict[str, Any]]:
        store = self.store
        metadata = store.repositories.metadata
        source_cursors: dict[str, int] = {}
        observed_sources: set[tuple[str, int]] = set()
        for prior in (metadata.get("season_plan_history", {}) or {}).values():
            mainline = prior.get("mainline") or {}
            gap_id = mainline.get("gap_id")
            if gap_id and prior.get("observe"):
                observed_sources.add((gap_id, mainline["source_event_id"]))
            elif gap_id:
                source = int(mainline.get("evidence_cursor") or mainline.get("source_event_id") or 0)
                source_cursors[gap_id] = max(source, source_cursors.get(gap_id, 0))
        world = metadata.world_properties()
        gaps = []
        for spec in config.get("gaps", []):
            cells = [cell for cell in spec["targets"] if cell in targets]
            if not cells or not self.rules.conditions.evaluate(spec.get("when", ""), agent={}, world=world):
                continue
            observe = spec.get("observe", {})
            source_fields = {name for stage in [observe, *observe.get("then", [])]
                             for name in stage.get("match_source", {}).values()}
            distinct = spec.get("distinct_by", "event_id")
            witnesses = {}
            lower = source_cursors.get(spec["id"], 0)
            before = None
            newest = None
            while len(witnesses) < spec["count"] + 2:
                observations = store.repositories.events.recent_events_by_types(
                    spec["events"], since_minute=max(0, minute - spec["within_minutes"]),
                    after_event_id=lower, before_event_id=before, limit=48, through_minute=minute, public_only=True,
                )
                if not observations:
                    break
                for item in observations:
                    if minute - item["world_minute"] < spec.get("settle_for_minutes", 0):
                        continue
                    if not all(item.get(field) == expected for field, expected in spec.get("match", {}).items()):
                        continue
                    if any(type(item.get(name)) not in (str, int, float) for name in source_fields):
                        continue
                    if observe and ((spec["id"], item["event_id"]) in observed_sources or observation_receipts(
                        store.repositories.events, observe, item, through_minute=minute, public_only=True,
                    )[1]):
                        continue
                    key = item.get(distinct)
                    if not isinstance(key, (int, float, str)):
                        continue
                    if newest is None:
                        newest = item["event_id"]
                    witnesses.setdefault(key, item)
                    if len(witnesses) >= spec["count"] + 2:
                        break
                if len(observations) < 48:
                    break
                before = observations[-1]["event_id"]
            if len(witnesses) < spec["count"]:
                continue
            gaps.append({
                "gap_id": spec["id"], "label": spec["label"], "targets": cells,
                "count": len(witnesses), "events": list(witnesses.values()),
                "evidence_cursor": newest,
                **{key: spec[key] for key in ("observe", "observation_choice", "location_routes") if key in spec},
            })
        return gaps

    def _write_plan(
        self, minute: int, target: str, counts: dict[str, int], reason: str,
        *, role: str, config: dict[str, Any], mainline: dict[str, Any] | None = None,
        observe: dict[str, Any] | None = None, location_routes: dict[str, float] | None = None,
    ) -> dict[str, Any] | None:
        store = self.store
        plan = {
            "plan_id": f"plan:{int(minute)}:{target}",
            "target_cell": target,
            "baseline": int(counts.get(target, 0)),
            "created_minute": int(minute),
            "expires_minute": int(minute) + int(config.get("window_minutes", 4320)),
            "reason": reason,
            "role": role,
            "status": "active",
        }
        if target == "verb" and config.get("behavior_action"):
            plan["behavior_action"] = config["behavior_action"]
        if observe:
            plan["observe"] = observe
        elif target in config.get("evidence", {}):
            plan["evidence"] = config["evidence"][target]
        if target in config.get("followups", {}):
            plan["followup"] = config["followups"][target]
        if mainline:
            plan["mainline"] = mainline
        if location_routes:
            plan["location_routes"] = location_routes
        # The LLM Director calls its provider outside the transaction; the
        # write itself stays atomic with the queued God task.
        with store.transaction():
            metadata = store.repositories.metadata
            evolution = metadata.get("evolution", {}) or {}
            if planning_role(evolution) != role or PLAN_SUBMIT_TOOL not in role_tools(evolution, role, "director_plan"):
                return None
            current = metadata.get("season_plan", {}) or {}
            if current.get("status") == "active":
                self._ensure_plan_task(current, minute)
                return current
            if self._config() != config or self._counts(config) != counts:
                metadata.set("director_review", {"status": "stale_evidence", "minute": minute})
                return None
            if observe and mainline:
                source = store.repositories.events.events_by_ids([mainline["source_event_id"]])
                if not source or observation_receipts(
                    store.repositories.events, observe, source[0], through_minute=minute, public_only=True,
                )[1]:
                    return None
            metadata.set("director_review", {"status": "planned", "minute": minute})
            plan["event_cursor"] = store.repositories.events.latest_event_id()
            metadata.set("season_plan", plan)
            self._remember_plan(plan)
            if mainline:
                self.events.publish(
                    "director.plan.started", role, minute,
                    {"plan_id": plan["plan_id"], "target_cell": target, **mainline},
                    wake="configured",
                )
            self._ensure_plan_task(plan, minute)
        return plan

    def _ensure_plan_task(self, plan: dict[str, Any], minute: int) -> None:
        """Keep a task attached to this plan, including plans saved before this invariant."""

        if plan.get("observe"):
            return
        store = self.store
        binding = growth_task(store.repositories.metadata.get("evolution", {}) or {})
        if binding is None:
            return
        role, task = binding["role"], binding["task"]
        task_id = f"world-plan:growth:{plan['plan_id']}"
        row = store.repositories.evolution.get_task(task_id)
        if row is None:
            data = {"season_plan": plan}
            if routes := plan.get("location_routes"):
                data["location_routes"] = routes
            store.repositories.evolution.put_evolution_task(
                task_id, role, role, task, minute, 0,
                status="ready", data=data,
            )

    def review_direction(self, execute: Callable[[ModelTask], dict], minute: int) -> dict[str, Any] | None:
        """Let a separately configured Director model choose the next target cell.

        The provider is called before the plan is written so the SQLite write
        lock is never held across a network request.  The persisted plan
        and its world buildout task are committed together.
        """

        config = self._config()
        if config is None or minute <= 0:
            return None
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        role = planning_role(evolution)
        task = "director_plan"
        submit_tool = PLAN_SUBMIT_TOOL
        if role is None or submit_tool not in role_tools(evolution, role, task):
            return None
        store = self.store
        metadata = store.repositories.metadata
        previous = metadata.get("director_review", {}) or {}
        new_evidence = False
        if previous.get("status") == "wait" and minute < previous["review_at"]:
            new_evidence = bool(store.repositories.events.recent_events_by_types(
                previous["watch"], after_event_id=previous["event_cursor"], limit=1,
            ))
            if not new_evidence:
                return previous
        if not new_evidence and not self._plan_due(minute, config) and not (
            previous.get("status") == "wait" and minute >= previous["review_at"]
        ):
            return None
        counts = self._counts(config)
        active = self._advance_plan(minute, config, counts)
        if active is not None:
            return active
        targets = self._eligible_targets(config, counts)
        if not targets:
            self._mark_saturated(config, minute)
            return None
        review_cursor = store.repositories.events.latest_event_id()
        gaps = self._eligible_gaps(config, minute, targets) if config.get("gaps") else []
        if growth_task(evolution) is None:
            gaps = [gap for gap in gaps if gap.get("observe")]
            if not gaps:
                return None
        if config.get("gaps"):
            if not gaps:
                with store.transaction():
                    metadata.set("director_review", {"status": "no_candidates", "minute": minute})
                return None
            targets = [cell for cell in targets if any(cell in gap["targets"] for gap in gaps)]
        last = metadata.get("last_completed_season_plan", {}) or {}
        last_target = str(last.get("target_cell") or "")
        instruction = (
            "Eligible target cells: "
            + ", ".join(targets)
            + ". Current counts: "
            + ", ".join(f"{cell}={counts.get(cell, 0)}" for cell in targets)
            + ". World context: "
            + (self._context_reason(config) or "none")
        )
        prompt = store.repositories.memory.get_prompt("agent", {}) or {}
        _, profile = workflow_profile(evolution, role)
        objective = objective_contract(prompt, "planning", task, profile=role)
        objective["role_objective"] = profile["objective"]
        instruction = f"{objective_instructions(objective)}\n{instruction}"
        if previous.get("correction"):
            instruction += f"\nPrevious submission: {previous['correction']}"
        source_ids = set()
        if config.get("context_events"):
            events = store.repositories.events.recent_events_by_types(config["context_events"], limit=8, public_only=True)
            source_ids = {event["event_id"] for event in events}
            facts = [
                {key: str(event[key])[:180] for key in (
                    "event_id", "event_type", "world_minute", "actor_id", "summary", "fact", "result",
                    "entity_id", "definition_id", "beat_id", "rule_id", "source_event_id", "source_event_type",
                ) if event.get(key) is not None}
                for event in reversed(events)
            ]
            instruction += (
                " World events in chronological order: "
                + json.dumps(facts, ensure_ascii=False)
            )
        if gaps:
            source_ids = {event["event_id"] for gap in gaps for event in gap["events"]}
            options = []
            for gap in gaps:
                events = [{key: event[key] for key in ("event_id", "event_type", "actor_id", "resident", "location_id", "units", "paid")
                           if key in event} for event in gap["events"]]
                options.append({key: gap[key] for key in ("gap_id", "label", "targets", "count", "observe", "observation_choice") if key in gap} | {"events": events})
            instruction += (
                ' Select one of these open gaps. Include its "gap_id", one of its "targets", and a "source_event_id"'
                ' from that gap. A gap with "observe" follows existing actions and closes only on its listed receipts.'
                ' An observation_choice is the existing player choice for that gap; do not invent another action.'
                ' Other gaps can commission a new structural capability.'
                ' Open gaps: '
                + json.dumps(options, ensure_ascii=False)
            )
        if config.get("context_residents"):
            residents = self._resident_context(config, minute, gaps)
            instruction += (
                " Resident perspectives: "
                + json.dumps(residents, ensure_ascii=False)
            )
        if config.get("context_events"):
            history = sorted((metadata.get("season_plan_history") or {}).values(),
                             key=lambda plan: plan.get("created_minute", 0))
            closed = [{key: str(plan[key])[:180] for key in
                       ("target_cell", "reason", "status", "closure_reason", "outcome_event_id") if key in plan}
                      | ({"objective": plan["mainline"]["objective"]} if plan.get("mainline") else {})
                      for plan in history if plan.get("status") in {"completed", "expired"}]
            if closed:
                instruction += (
                    " Recent closed plans: " + json.dumps(closed[-3:], ensure_ascii=False)
                )
        if last_target in targets:
            instruction += f" Last completed: {last_target}."
        store = self.store
        if generated_action_pacing(store):
            activity = store.repositories.activity.recent_generated_resident_actions(max(0, minute - config["window_minutes"]))
            if activity:
                instruction += (
                    " Recent resident completions of generated Actions: " + json.dumps(activity, ensure_ascii=False)
                )
        fields = ["target_cell (one exact eligible cell)", "reason (one sentence, at most 240 characters)"]
        if gaps:
            fields.append("gap_id (one exact open gap matching that cell)")
        if config.get("narrative_direction") and source_ids:
            fields.extend([
                "objective (a concrete development in the world language)",
                "player_choice (one short STRING naming two feasible alternatives and their tradeoff)",
                "source_event_id (an integer from the selected evidence)",
            ])
        instruction += " Return JSON fields: " + ", ".join(fields) + "."
        instruction += ' For wait use target_cell "wait".'
        system = "\n".join(role_protocol(prompt, role, fallback_role="planning"))
        outcome = execute(ModelTask(role, task, system, instruction, submit_tool, {}))
        if outcome.get("status") == "skipped" or outcome.get("failed_check") in {"context_budget", "model_request_budget"}:
            return None
        if outcome.get("failed_check") == "llm_response":
            with store.transaction():
                metadata.set("director_review", {"status": "provider_error", "minute": minute})
            raise RuntimeError(outcome.get("message", "Growth review provider failed."))
        response = outcome.get("submission") or {}
        target = response.get("target_cell")
        reason = response.get("reason")

        def correct(message: str) -> None:
            with store.transaction():
                metadata.set("director_review", {"status": "invalid_response", "minute": minute, "correction": message})

        if not isinstance(target, str) or not isinstance(reason, str) or not reason.strip() or len(reason) > 240:
            correct("Use a text target_cell and a nonempty reason of at most 240 characters.")
            return None
        target, reason = target.strip(), reason.strip()
        if target == "wait":
            watch = set(config.get("replan_on", []))
            for spec in config["gaps"]:
                watch.update(spec["events"])
                if observation := spec.get("observe"):
                    watch.update(stage["event"] for stage in [observation, *observation.get("then", [])])
            review = {"status": "wait", "minute": minute, "reason": reason,
                      "review_at": minute + config["cadence_minutes"], "event_cursor": review_cursor, "watch": sorted(watch)}
            with store.transaction():
                current_evolution = metadata.get("evolution", {}) or {}
                if planning_role(current_evolution) != role or submit_tool not in role_tools(current_evolution, role, task):
                    return None
                current = metadata.get("season_plan", {}) or {}
                if current.get("status") == "active":
                    return current
                metadata.set("director_review", review)
            return review
        if target not in targets:
            correct("Choose one eligible target_cell from the current briefing or submit wait.")
            return None
        brief = None
        if config.get("narrative_direction"):
            source_id = response.get("source_event_id")
            objective = response.get("objective")
            choice = response.get("player_choice")
            if isinstance(choice, dict):
                parts = [choice.get(key) for key in ("option_a", "option_b", "tradeoff")]
                if all(isinstance(part, str) and part.strip() for part in parts):
                    choice = " / ".join(part.strip()[:100] for part in parts)
            if (type(source_id) is int and source_id in source_ids
                    and isinstance(objective, str) and objective.strip()
                    and isinstance(choice, str) and choice.strip()):
                brief = {"source_event_id": source_id, "objective": objective.strip()[:240],
                         "player_choice": choice.strip()[:320]}
        observe = None
        location_routes = None
        if gaps:
            source_id = response.get("source_event_id")
            requested = response.get("gap_id")
            matches = [
                gap for gap in gaps if (not requested or gap["gap_id"] == requested)
                and target in gap["targets"] and type(source_id) is int and any(item["event_id"] == source_id for item in gap["events"])
            ]
            if len(matches) != 1:
                correct("Choose one shown gap, an eligible cell for that gap, and a source event shown for it.")
                return None
            gap, = matches
            if "observation_choice" in gap:
                brief = {"source_event_id": source_id, "objective": gap["label"], "player_choice": gap["observation_choice"]}
            if not brief:
                correct("Supply a concrete objective and a player choice tied to the selected source event.")
                return None
            brief.update(gap_id=gap["gap_id"], evidence_cursor=gap["evidence_cursor"])
            observe = gap.get("observe")
            location_routes = gap.get("location_routes")
        plan = self._write_plan(minute, target, counts, reason, role=role, config=config, mainline=brief,
                                observe=observe, location_routes=location_routes)
        return plan

    def _config(self) -> dict[str, Any] | None:
        root = self.store.repositories.metadata.get("evolution", {}) or {}
        if planning_role(root) is None:
            return None
        root = root.get("evolution", root) if isinstance(root, dict) else {}
        config = root.get("director") if isinstance(root, dict) else None
        if not isinstance(config, dict) or int(config.get("cadence_minutes", 0) or 0) <= 0:
            return None
        return config

    def tick(self, minute: int) -> dict[str, Any] | None:
        """Advance an active plan at a review boundary or on follow-up evidence."""

        config = self._config()
        if config is None or minute <= 0:
            return None
        plan = self.store.repositories.metadata.get("season_plan", {}) or {}
        if plan.get("status") == "active" and (self._plan_due(minute, config) or self._followup_due(config, plan, minute)):
            return self._advance_plan(minute, config, self._counts(config))
        return None

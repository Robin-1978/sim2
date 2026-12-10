from __future__ import annotations

from dataclasses import dataclass

from typing import TYPE_CHECKING, Any
from uuid import uuid4

from .intent_receipts import record_rejected_intent
from .memory.receipts import OUTCOME_STATES, receipt_fields, receipt_summary
from .view.action_text import choice_key
from ..world.visibility import can_cite_event
from .service import PlatformService


if TYPE_CHECKING:
    from .events import EventService
    from .memory.service import MemoryService


@dataclass(eq=False, repr=False)
class LearningService(PlatformService):
    """Experience, capability, goal and progress service."""

    events: EventService
    memory: MemoryService

    def submit_experience(self, actor_id: str, event_ref: str, summary: str, confidence: float, claim_status: str = "inferred") -> dict[str, Any]:
        summary = str(summary).strip()
        claim_status = str(claim_status or "inferred").strip().casefold()
        data = {"event_ref": event_ref, "summary": summary, "confidence": confidence, "claim_status": claim_status}
        intent_id = str(uuid4())
        if not summary.strip():
            return record_rejected_intent(self.store, intent_id, actor_id, "record_experience", data, {"status": "rejected", "message": "Experience summary is required.", "failed_check": "summary", "retryable": True})
        if len(summary) > 500:
            return record_rejected_intent(self.store, intent_id, actor_id, "record_experience", data, {"status": "rejected", "message": "Experience summary must be at most 500 characters.", "failed_check": "summary_length", "retryable": True})
        if not 0 <= confidence <= 1:
            return record_rejected_intent(self.store, intent_id, actor_id, "record_experience", data, {"status": "rejected", "message": "Confidence must be between 0 and 1.", "failed_check": "confidence", "retryable": True})
        allowed_claims = {"observed", "confirmed", "reported", "promised", "inferred", "disputed", "false", "failed"}
        if claim_status not in allowed_claims:
            return record_rejected_intent(self.store, intent_id, actor_id, "record_experience", data, {"status": "rejected", "message": "claim_status must be observed, confirmed, reported, promised, inferred, disputed, false, or failed.", "failed_check": "claim_status", "retryable": True})
        world_minute = int(self.store.repositories.metadata.get("world_minute", 0))
        with self.store.transaction():
            agent = self.store.repositories.entities.get_agent(actor_id)
            state = agent.get("initial_state", {}) or {}
            location_name = ""
            try:
                location_name = str(self.store.repositories.entities.get_entity(str(state.get("location_id"))).get("name", "")) if state.get("location_id") else ""
            except KeyError:
                location_name = ""
            data.update({
                "location": location_name,
                "goal": str(agent.get("ultimate_goal", "")),
                "goal_tags": list(agent.get("goal_tags", []) or []),
                "behavior": str(event_ref or ""),
            })
            source_event = self._resolve_experience_source(actor_id, event_ref)
            if not self._ground_experience(data, source_event):
                return record_rejected_intent(
                    self.store,
                    intent_id, actor_id, "record_experience", data,
                    {"status": "rejected", "message": "This claim needs a visible receipt that supports its status. Use inferred for a conclusion or reported for testimony.",
                     "failed_check": "claim_evidence", "retryable": True},
                )
            summary = data["summary"]
            similarity = self.memory.experience_match(actor_id, summary)
            if similarity["duplicate"]:
                result = {
                    "status": "rejected",
                    "message": "This experience is too similar to a retained lesson; return wait or submit a genuinely new lesson.",
                    "failed_check": "similar_experience",
                    "similarity": similarity,
                    "retryable": True,
                }
                self.store.repositories.evolution.create_intent(intent_id, actor_id, "record_experience", data, world_minute)
                self.store.repositories.evolution.finish_intent(intent_id, "rejected", result)
                return result
            if self.store.repositories.memory.has_experience(actor_id, summary.strip()):
                result = {"status": "rejected", "message": "This experience is already retained; return wait or submit a genuinely new lesson.", "failed_check": "duplicate_experience", "retryable": True}
                self.store.repositories.evolution.create_intent(intent_id, actor_id, "record_experience", data, world_minute)
                self.store.repositories.evolution.finish_intent(intent_id, "rejected", result)
                return result
            self.store.repositories.evolution.create_intent(intent_id, actor_id, "record_experience", data, world_minute)
            memory_id = self.store.repositories.memory.put_memory(actor_id, "experience", {**data, "world_minute": world_minute})
            self.events.append("memory.experience_recorded", actor_id, world_minute, {"memory_id": memory_id, **data})
            result = {"status": "accepted", "intent_id": intent_id, "memory_id": memory_id}
            self.store.repositories.evolution.finish_intent(intent_id, "accepted", result)
        return result

    def _ground_experience(self, data: dict[str, Any], event: dict[str, Any] | None) -> bool:
        status = data["claim_status"]
        factual = status in {"observed", "confirmed", "failed", "disputed", "false"}
        if not event:
            data.pop("behavior", None)
            data.pop("event_ref", None)
            return not factual
        event_type = event["event_type"]
        if factual:
            rules = self.store.repositories.metadata.config_fields("rules", "memory_receipts")
            policy = (rules.get("memory_receipts") or {}).get(event_type, {})
            actual = policy.get("status", OUTCOME_STATES.get(event_type))
            if status != actual and not (status == "observed" and actual in {"confirmed", "failed"}):
                return False
            summary = receipt_summary(event)
            if not summary:
                return False
            fields = policy.get("fields", ["actor_id", "target_id", "location_id", "paid", "amount", "units", "item_id", "result"])
            data.update(summary=summary, confidence=1.0, source_type="platform_receipt",
                        receipt=receipt_fields(event, fields))
        data.update(source_event_id=event["event_id"], source_event_type=event_type,
                    source_world_minute=event["world_minute"])
        return True

    def _resolve_experience_source(self, actor_id: str, event_ref: str) -> dict[str, Any] | None:
        """Resolve a short model-facing event reference to one real event."""

        reference = str(event_ref or "").strip().casefold()
        if not reference:
            return None
        events = self.store.repositories.events
        identifier = reference.removeprefix("event:")
        exact = reference.startswith("event:") or identifier.isdecimal()
        if exact:
            if not identifier.isascii() or not identifier.isdecimal() or len(identifier) > 19 or int(identifier) >= 2**63:
                return None
            candidates = events.events_by_ids([int(identifier)])
        else:
            candidates = events.recent_events(limit=500)
        for event in candidates:
            event_type = str(event.get("event_type") or "").casefold()
            if event_type == "world_minute.advanced":
                continue
            if not can_cite_event(event, actor_id):
                continue
            behavior_id = str(event.get("behavior_id") or "").casefold()
            if exact or event_type in reference or (behavior_id and behavior_id in reference):
                return event
        return None

    def submit_capability_update(self, actor_id: str, capability: str, delta: float, evidence: str) -> dict[str, Any]:
        """Apply a personal capability change only after Agent evidence review."""

        intent_id = str(uuid4())
        capability = str(capability).strip()
        evidence = str(evidence).strip()
        data = {"capability": capability, "delta": delta, "evidence": evidence}
        definitions = {str(item.get("id")): item for item in self.store.repositories.entities.get_definitions("capability_def")}
        if capability not in definitions:
            return record_rejected_intent(self.store, intent_id, actor_id, "update_capability", data, {"status": "rejected", "message": "Capability is not configured.", "failed_check": "capability", "retryable": True})
        if not 0 < float(delta) <= 0.2 or len(evidence) < 12:
            return record_rejected_intent(self.store, intent_id, actor_id, "update_capability", data, {"status": "rejected", "message": "Capability delta or evidence is invalid.", "failed_check": "evidence", "retryable": True})
        rules = self.store.repositories.metadata.get("rules", {}) or {}
        progression = (rules.get("capability_progression", {}) or {}).get(capability)
        if not isinstance(progression, dict):
            return record_rejected_intent(self.store, intent_id, actor_id, "update_capability", data, {"status": "rejected", "message": "This capability has no configured progression rule.", "failed_check": "capability_progression", "retryable": False})
        minimum = max(1, int(progression.get("minimum_completed_outcomes", 3) or 3))
        maximum_delta = min(0.2, float(progression.get("max_delta", 0.1) or 0.1))
        if float(delta) > maximum_delta:
            return record_rejected_intent(self.store, intent_id, actor_id, "update_capability", data, {"status": "rejected", "message": "Capability delta exceeds the configured review bound.", "failed_check": "delta_limit", "retryable": True})
        try:
            agent = self.store.repositories.entities.get_agent(actor_id)
        except KeyError:
            return record_rejected_intent(self.store, intent_id, actor_id, "update_capability", data, {"status": "rejected", "message": "Capability updates require an individual Agent.", "failed_check": "actor", "retryable": False})
        if capability not in (agent.get("capabilities") or {}) and not bool(definitions[capability].get("acquirable", False)):
            return record_rejected_intent(self.store, intent_id, actor_id, "update_capability", data, {"status": "rejected", "message": "The character has no configured path to this capability.", "failed_check": "capability_ownership", "retryable": False})
        last = self.store.repositories.activity.last_capability_update(actor_id, capability)
        start = int(last) if last is not None else -1
        evidence_events = self.store.repositories.activity.capability_evidence(actor_id, capability, after_minute=start)
        completed = len(evidence_events)
        if completed < minimum:
            return record_rejected_intent(self.store, intent_id, actor_id, "update_capability", data, {"status": "rejected", "message": f"More matching capability evidence is required before updating {capability}.", "failed_check": "insufficient_evidence", "completed_outcomes": completed, "required_outcomes": minimum, "retryable": True})
        world_minute = int(self.store.repositories.metadata.get("world_minute", 0))
        current = float((agent.get("capabilities") or {}).get(capability, 0) or 0)
        maximum = float(progression.get("max_value", 1.0) or 1.0)
        after = min(maximum, current + float(delta))
        applied_delta = after - current
        if applied_delta <= 0:
            return record_rejected_intent(self.store, intent_id, actor_id, "update_capability", data, {"status": "rejected", "message": "Capability is already at its configured maximum.", "failed_check": "capability_max", "retryable": False})
        with self.store.transaction():
            agent.setdefault("capabilities", {})[capability] = after
            self.store.repositories.evolution.create_intent(intent_id, actor_id, "update_capability", data, world_minute)
            self.store.repositories.entities.update_agent(actor_id, agent)
            source_event_ids = [int(item["event_id"]) for item in evidence_events]
            self.store.repositories.activity.put_capability_progress(actor_id, capability, applied_delta, "agent_review", world_minute, {"evidence": evidence, "completed_outcomes": completed, "source_event_ids": source_event_ids})
            event_id = self.events.append("capability.updated", actor_id, world_minute, {"capability": capability, "before": current, "after": after, "delta": applied_delta, "evidence": evidence, "completed_outcomes": completed, "source_event_ids": source_event_ids})
            result = {"status": "accepted", "intent_id": intent_id, "event_id": event_id, "capability": capability, "before": current, "after": after, "delta": applied_delta}
            self.store.repositories.evolution.finish_intent(intent_id, "accepted", result)
        return result

    def submit_world_progress(
        self,
        actor_id: str,
        progress_key: str,
        delta: float | None,
        evidence: str,
        *,
        source_event_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        """Record public progress proposed by Story or God from real outcomes."""

        intent_id = str(uuid4())
        progress_key = str(progress_key).strip()
        evidence = str(evidence).strip()
        data = {"progress_key": progress_key, "evidence": evidence}
        rules = self.store.repositories.metadata.get("rules", {}) or {}
        definitions = rules.get("civilization_progress", {}) or {}
        definition = definitions.get(progress_key) if isinstance(definitions, dict) else None
        if not isinstance(definition, dict):
            return record_rejected_intent(self.store, intent_id, actor_id, "record_world_progress", data, {"status": "rejected", "message": "World progress key is not configured.", "failed_check": "progress_key", "retryable": True})
        contribution = float(definition.get("evidence_value", 1) or 1)
        if contribution <= 0 or contribution > 5 or len(evidence) < 12:
            return record_rejected_intent(self.store, intent_id, actor_id, "record_world_progress", data, {"status": "rejected", "message": "The configured progress contribution or submitted evidence is invalid.", "failed_check": "evidence", "retryable": True})
        if delta is not None and abs(float(delta) - contribution) > 1e-9:
            return record_rejected_intent(self.store, intent_id, actor_id, "record_world_progress", {**data, "requested_delta": delta}, {"status": "rejected", "message": "Platform derives progress from the configured evidence value; do not choose a delta.", "failed_check": "progress_delta", "retryable": True})
        source_events = (
            self.store.repositories.events.events_by_ids(list(source_event_ids or []))
            if source_event_ids
            else self.store.repositories.events.recent_events(limit=200)
        )
        if not source_events:
            return record_rejected_intent(self.store, intent_id, actor_id, "record_world_progress", data, {"status": "rejected", "message": "A public progress update needs a recent behavior outcome.", "failed_check": "insufficient_evidence", "retryable": True})
        allowed_events = {str(item) for item in (definition.get("evidence_event_types") or [])}
        allowed_behaviors = {str(item) for item in (definition.get("evidence_behaviors") or [])}
        source_clauses = [item for item in (definition.get("evidence_sources") or []) if isinstance(item, dict)]

        def source_matches(item: dict[str, Any]) -> bool:
            if source_clauses:
                identifiers = {
                    str(item.get(key)) for key in ("entity_id", "object_id", "source_id", "target_id", "resource_id")
                    if item.get(key) is not None
                }
                for clause in source_clauses:
                    event_types = {str(value) for value in (clause.get("event_types") or ([clause["event_type"]] if clause.get("event_type") else []))}
                    behavior_ids = {str(value) for value in (clause.get("behavior_ids") or ([clause["behavior_id"]] if clause.get("behavior_id") else []))}
                    action_ids = {str(value) for value in (clause.get("action_ids") or ([clause["action_id"]] if clause.get("action_id") else []))}
                    entity_ids = {str(value) for value in (clause.get("entity_ids") or ([clause["entity_id"]] if clause.get("entity_id") else []))}
                    if event_types and str(item.get("event_type") or "") not in event_types:
                        continue
                    if behavior_ids and str(item.get("behavior_id") or "") not in behavior_ids:
                        continue
                    if action_ids and str(item.get("action_id") or "") not in action_ids:
                        continue
                    if entity_ids and not identifiers & entity_ids:
                        continue
                    return True
                return False
            return (
                not allowed_events and not allowed_behaviors
            ) or (
                str(item.get("event_type") or "") in allowed_events
                or str(item.get("behavior_id") or "") in allowed_behaviors
            )

        matching_sources = [
            item for item in source_events
            if source_matches(item)
        ]
        if not matching_sources:
            description = str(definition.get("description") or progress_key.replace("_", " "))
            return record_rejected_intent(self.store, intent_id, actor_id, "record_world_progress", data, {
                "status": "rejected",
                "message": f"The triggering result is not configured evidence for {description}. Choose a matching progress category or wait.",
                "failed_check": "progress_evidence_mismatch",
                "retryable": True,
            })
        source_event = matching_sources[-1] if source_event_ids else matching_sources[0]
        data.update({
            "source_event_id": int(source_event.get("event_id", 0) or 0),
            "source_event_type": str(source_event.get("event_type") or ""),
            "source_behavior_id": str(source_event.get("behavior_id") or ""),
            "delta": contribution,
        })
        if self.store.repositories.events.recent_events_by_types(
            ("civilization.progressed", "civilization.milestone"), limit=1,
            payload_fields={"progress_key": progress_key, "source_event_id": data["source_event_id"]},
        ):
            return record_rejected_intent(self.store, intent_id, actor_id, "record_world_progress", data, {"status": "rejected", "message": "This source event has already contributed to that progress category.", "failed_check": "duplicate_progress_evidence", "retryable": False})
        world_minute = int(self.store.repositories.metadata.get("world_minute", 0))
        world_id = str(self.store.repositories.metadata.get("world_id", "world"))
        required = float(definition.get("required", 1) or 1)
        with self.store.transaction():
            self.store.repositories.evolution.create_intent(intent_id, actor_id, "record_world_progress", data, world_minute)
            progress = self.store.repositories.activity.advance_progress(world_id, progress_key, contribution, required, world_minute, {
                "evidence": evidence,
                "source_agent": actor_id,
                "source_event_id": data["source_event_id"],
                "source_event_type": data["source_event_type"],
                "source_behavior_id": data["source_behavior_id"],
            })
            event_type = "civilization.milestone" if progress["completed"] else "civilization.progressed"
            event_id = self.events.append(event_type, actor_id, world_minute, {"progress": progress, **data, "source_agent": actor_id})
            result = {
                "status": "accepted",
                "intent_id": intent_id,
                "event_id": event_id,
                "progress": progress,
                "milestone": bool(progress["completed"]),
                "source_event_id": data["source_event_id"],
                "source_event_type": data["source_event_type"],
                "source_behavior_id": data["source_behavior_id"],
            }
            if progress["completed"]:
                wake = list(definition.get("wake") or [])
                self.events.wake(event_id, event_type, actor_id, world_minute, wake={"wake": wake})
                for role in wake:
                    self.store.repositories.evolution.mark_evolution_task_ready(f"{role}:event:{event_id}")
            self.store.repositories.evolution.finish_intent(intent_id, "accepted", result)
        return result


    def submit_belief_update(self, actor_id: str, belief_id: str, statement: str, confidence: float, reason: str, *, previous_statement: str = "", event_ref: str = "") -> dict[str, Any]:
        statement = statement.strip()
        data = {"belief_id": belief_id, "statement": statement, "confidence": confidence, "reason": reason}
        if previous_statement:
            data["previous_statement"] = previous_statement
        intent_id = str(uuid4())
        if not statement and not belief_id and not previous_statement:
            return record_rejected_intent(self.store, intent_id, actor_id, "update_belief", data, {"status": "rejected", "message": "A belief id or statement is required.", "failed_check": "belief", "retryable": True})
        if not 0 <= confidence <= 1:
            return record_rejected_intent(self.store, intent_id, actor_id, "update_belief", data, {"status": "rejected", "message": "Confidence must be between 0 and 1.", "failed_check": "confidence", "retryable": True})
        world_minute = int(self.store.repositories.metadata.get("world_minute", 0))
        with self.store.transaction():
            agent = self.store.repositories.entities.get_agent(actor_id)
            beliefs = list(agent.get("beliefs", []))
            source = None
            if event_ref:
                data["event_ref"] = event_ref
                if event_ref.startswith("event:"):
                    source = self._resolve_experience_source(actor_id, event_ref)
                if source is None:
                    return record_rejected_intent(
                        self.store, intent_id, actor_id, "update_belief", data,
                        {"status": "rejected", "failed_check": "belief_source", "retryable": True,
                         "message": "Cite an exact visible event:<id>, or omit the source for a personal judgment."},
                    )

            def wording(text: str) -> str:
                return " ".join(text.split()).casefold()

            if belief_id:
                match = next((belief for belief in beliefs if belief.get("id") == belief_id), None)
            else:
                old_key = wording(previous_statement or statement)
                match = next((belief for belief in beliefs if wording(belief.get("statement", "")) == old_key), None)
            if previous_statement and match is None:
                return record_rejected_intent(self.store, intent_id, actor_id, "update_belief", data, {"status": "rejected", "message": "Choose an existing belief to revise.", "failed_check": "previous_statement", "retryable": True})
            if match is None:
                if not statement:
                    return record_rejected_intent(self.store, intent_id, actor_id, "update_belief", data, {"status": "rejected", "message": "A new belief requires a statement.", "failed_check": "belief", "retryable": True})
                match = {"statement": statement}
                beliefs.append(match)
            else:
                statement = statement or match.get("statement", "")
                if wording(match.get("statement", "")) != wording(statement):
                    match.pop("source_event_id", None)
                duplicate_keys = {wording(match.get("statement", "")), wording(statement)}
                beliefs = [belief for belief in beliefs if belief is match or wording(belief.get("statement", "")) not in duplicate_keys]
                match["statement"] = statement
            data["statement"] = statement
            match["id"] = match.get("id") or belief_id or f"belief_{uuid4().hex[:8]}"
            data["belief_id"] = match["id"]
            if source:
                match["source_event_id"] = source["event_id"]
            if match.get("source_event_id"):
                data["source_event_id"] = match["source_event_id"]
            data["basis"] = match["basis"] = "cited_event" if match.get("source_event_id") else "personal_judgment"
            match["confidence"] = confidence
            match["updated_world_minute"] = world_minute
            agent["beliefs"] = beliefs
            self.store.repositories.evolution.create_intent(intent_id, actor_id, "update_belief", data, world_minute)
            self.store.repositories.entities.update_agent(actor_id, agent)
            self.events.append("belief.updated", actor_id, world_minute, data)
            result = {"status": "accepted", "intent_id": intent_id, "belief_id": match["id"], "confidence": confidence}
            self.store.repositories.evolution.finish_intent(intent_id, "accepted", result)
        return result

    def submit_goal_update(self, actor_id: str, goal_id: str, statement: str, status: str, priority: float) -> dict[str, Any]:
        intent_id = str(uuid4())
        data = {"goal_id": goal_id, "statement": statement, "status": status, "priority": priority}
        if not statement.strip():
            return record_rejected_intent(self.store, intent_id, actor_id, "update_goal", data, {"status": "rejected", "message": "Goal statement is required.", "failed_check": "statement", "retryable": True})
        if not 0 <= priority <= 1:
            return record_rejected_intent(self.store, intent_id, actor_id, "update_goal", data, {"status": "rejected", "message": "Goal priority must be between 0 and 1.", "failed_check": "priority", "retryable": True})
        world_minute = int(self.store.repositories.metadata.get("world_minute", 0))
        with self.store.transaction():
            agent = self.store.repositories.entities.get_agent(actor_id)
            if goal_id in {"", "ultimate_goal"}:
                agent["ultimate_goal"] = statement
            else:
                goals = list(agent.get("goals", []))
                match = next((goal for goal in goals if goal.get("id") == goal_id), None)
                if match is None:
                    match = {"id": goal_id}
                    goals.append(match)
                match.update({"statement": statement, "status": status, "priority": priority, "updated_world_minute": world_minute})
                agent["goals"] = goals
            self.store.repositories.evolution.create_intent(intent_id, actor_id, "update_goal", data, world_minute)
            self.store.repositories.entities.update_agent(actor_id, agent)
            self.events.append("goal.updated", actor_id, world_minute, data)
            result = {"status": "accepted", "intent_id": intent_id, "goal_id": goal_id or "ultimate_goal"}
            self.store.repositories.evolution.finish_intent(intent_id, "accepted", result)
        return result

    def submit_behavior_proposal(self, actor_id: str, proposal: dict[str, Any]) -> dict[str, Any]:
        intent_id = str(uuid4())
        action_ids = list(proposal.get("action_ids") or [])
        action_defs = {x["id"]: x for x in self.store.repositories.entities.get_definitions("action_def")}
        if not action_ids and proposal.get("actions"):
            actions = proposal["actions"]
            for name in actions:
                key = choice_key(name)
                matches = [identifier for identifier, action in action_defs.items()
                           if key in {choice_key(identifier), choice_key(action.get("description"))}]
                if len(matches) != 1:
                    return {"status": "rejected", "failed_check": "action_name", "retryable": True,
                            "message": "Use exact names from the registered action list.", "unknown_actions": actions}
                action_ids.append(matches[0])
            proposal = {**proposal, "action_ids": action_ids}
            del proposal["actions"]
        errors: list[str] = []
        if not proposal.get("goal"):
            errors.append("goal is required")
        if not action_ids:
            errors.append("at least one action_id is required")
        if len(action_ids) > 16:
            errors.append("a behavior may contain at most 16 actions")
        errors.extend(f"unknown action: {action_id}" for action_id in action_ids if action_id not in action_defs)
        behavior_id = str(proposal.get("behavior_id") or f"proposed_{uuid4().hex[:10]}")
        if any(x["id"] == behavior_id for x in self.store.repositories.entities.get_definitions("bt_def")):
            errors.append(f"behavior already exists: {behavior_id}")
        proposed_label = str(proposal.get("agent_label") or proposal.get("summary") or proposal.get("goal") or "").casefold()
        proposed_actions = list(action_ids)
        for existing in self.store.repositories.entities.get_definitions("bt_def"):
            existing_label = str(existing.get("agent_label") or existing.get("summary") or existing.get("id", "").replace("_", " ")).casefold()
            existing_actions = [node.get("action_id") for node in existing.get("nodes", []) if node.get("type") == "action"]
            if proposed_label and existing_label == proposed_label and existing_actions == proposed_actions:
                errors.append("an equivalent behavior is already registered")
                break
        data = {**proposal, "behavior_id": behavior_id, "actor_id": actor_id}
        if errors:
            return record_rejected_intent(self.store, intent_id, actor_id, "propose_behavior", data, {"status": "rejected", "message": "Behavior proposal failed validation.", "errors": errors, "retryable": True})
        estimated = 0
        nodes = []
        for action_id in action_ids:
            action = action_defs[action_id]
            duration = action.get("duration", {}).get("minutes", 0)
            try:
                estimated += int(duration)
            except (TypeError, ValueError):
                pass
            nodes.append({"type": "action", "action_id": action_id})
        definition = {
            "id": behavior_id, "version": 1, "definition_version": 1, "scope": "personal", "summary": proposal.get("summary") or proposal["goal"],
            "agent_label": proposal.get("agent_label") or proposal.get("summary") or proposal["goal"],
            "entry_conditions": proposal.get("entry_conditions", []), "estimated_minutes": estimated,
            "success_results": proposal.get("success_results", []), "failure_results": proposal.get("failure_results", []),
            "nodes": nodes, "definition_source": "agent_proposal", "kind": "proposed", "validation_status": "validated",
        }
        world_minute = int(self.store.repositories.metadata.get("world_minute", 0))
        with self.store.transaction():
            agent = self.store.repositories.entities.get_agent(actor_id)
            self.store.repositories.evolution.create_intent(intent_id, actor_id, "propose_behavior", data, world_minute)
            self.store.repositories.entities.put_definition("bt_def", behavior_id, definition)
            ids = list(agent.get("initial_bt_ids", []))
            if behavior_id not in ids:
                ids.append(behavior_id)
            agent["initial_bt_ids"] = ids
            self.store.repositories.entities.update_agent(actor_id, agent)
            self.events.append("behavior.registered", actor_id, world_minute, {"behavior_id": behavior_id, "source": "agent_proposal"})
            result = {"status": "accepted", "intent_id": intent_id, "behavior_ref": f"behavior:{behavior_id}", "registered": True}
            self.store.repositories.evolution.finish_intent(intent_id, "accepted", result)
        return result

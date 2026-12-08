from __future__ import annotations

from dataclasses import dataclass

import json
import math
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from .intent_receipts import record_rejected_intent
from ..world.actions.institutions import describe_institution_terms
from ..world.resources import entity_quantity
from ..world.behavior.controllers import controller_mode
from ..world.evolution.agent_roles import role_has_workflow
from ..world.lifecycle import can_interact
from .resident_conversations import conversation_line
from .service import PlatformService

_ALLOCATION_FIELDS = frozenset({"minimum_per_subject", "contribution_share", "category"})
_LEDGER_FIELDS = frozenset({"period", "selectors"})
_SELECTOR_SOURCE_FIELDS = ("event_types", "behavior_ids", "action_ids")
_SELECTOR_FIELDS = frozenset({*_SELECTOR_SOURCE_FIELDS, "category", "points", "amount"})
_SELECTOR_LIMIT = 16


def _finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _short_label(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 60


def institution_term_errors(policy: Any = None, ledger: Any = None) -> list[str]:
    """Return why an institution's allocation policy or ledger would be unusable.

    The same contract guards a new proposal and a later revision, so terms
    that cannot be settled (a negative minimum, a share above one) or that
    would credit every event (a selector without a source) never enter the
    world.  ``None`` and ``{}`` mean "nothing to validate".
    """

    errors: list[str] = []
    if policy not in (None, {}):
        if not isinstance(policy, dict):
            errors.append("policy must be an object")
        else:
            unknown = sorted(str(key) for key in policy if key != "allocation")
            if unknown:
                errors.append(f"policy has unknown field(s): {', '.join(unknown)}; the supported field is allocation")
            allocation = policy.get("allocation")
            if allocation is not None and not isinstance(allocation, dict):
                errors.append("policy.allocation must be an object")
            elif isinstance(allocation, dict):
                unknown = sorted(str(key) for key in allocation if key not in _ALLOCATION_FIELDS)
                if unknown:
                    errors.append(f"policy.allocation has unknown field(s): {', '.join(unknown)}")
                if not _finite_number(allocation.get("minimum_per_subject", 0)) or float(allocation.get("minimum_per_subject", 0)) < 0:
                    errors.append("policy.allocation.minimum_per_subject must be a number of at least 0")
                if not _finite_number(allocation.get("contribution_share", 0)) or not 0 <= float(allocation.get("contribution_share", 0)) <= 1:
                    errors.append("policy.allocation.contribution_share must be a number from 0 to 1")
                if allocation.get("category") is not None and not _short_label(allocation.get("category")):
                    errors.append("policy.allocation.category must be a short non-empty string")
    if ledger not in (None, {}):
        if not isinstance(ledger, dict):
            errors.append("ledger must be an object")
            return errors
        unknown = sorted(str(key) for key in ledger if key not in _LEDGER_FIELDS)
        if unknown:
            errors.append(f"ledger has unknown field(s): {', '.join(unknown)}; use period and selectors")
        period = ledger.get("period")
        if period is not None and not (_short_label(period) or (_finite_number(period) and float(period) > 0)):
            errors.append("ledger.period must be a calendar name such as day or week, or a positive number of minutes")
        selectors = ledger.get("selectors")
        if selectors is not None:
            if not isinstance(selectors, list) or not selectors:
                errors.append("ledger.selectors must be a non-empty list")
            elif len(selectors) > _SELECTOR_LIMIT:
                errors.append(f"ledger.selectors may contain at most {_SELECTOR_LIMIT} entries")
            else:
                for index, selector in enumerate(selectors):
                    label = f"ledger.selectors[{index}]"
                    if not isinstance(selector, dict):
                        errors.append(f"{label} must be an object")
                        continue
                    unknown = sorted(str(key) for key in selector if key not in _SELECTOR_FIELDS)
                    if unknown:
                        errors.append(f"{label} has unknown field(s): {', '.join(unknown)}")
                    named = [selector.get(key) for key in _SELECTOR_SOURCE_FIELDS if selector.get(key)]
                    if not named or not all(
                        (isinstance(value, str) and value.strip())
                        or (isinstance(value, list) and all(isinstance(item, str) and item.strip() for item in value))
                        for value in named
                    ):
                        errors.append(f"{label} must name event_types, behavior_ids or action_ids; a selector without a source would credit every event")
                    if not _finite_number(selector.get("points", selector.get("amount", 1))) or float(selector.get("points", selector.get("amount", 1))) <= 0:
                        errors.append(f"{label}.points must be a positive number")
                    if selector.get("category") is not None and not _short_label(selector.get("category")):
                        errors.append(f"{label}.category must be a short non-empty string")
    return errors


if TYPE_CHECKING:
    from .events import EventService
    from .rule_runtime import RuntimeRules
    from .targets import TargetResolver


@dataclass(eq=False, repr=False)
class SocialService(PlatformService):
    """Dialogue, trade and institution service."""

    events: EventService
    rules: RuntimeRules
    targets: TargetResolver

    def apply_relationship_effect(self, agent: dict[str, Any], target: dict[str, Any], effect: dict[str, Any], minute: int) -> None:
        target_id = str(target.get("id") or target.get("entity_id") or "") if isinstance(target, dict) else ""
        if not target_id or target_id == agent["id"]:
            return
        relation_type = str(effect.get("relation") or "related")
        delta = float(effect.get("delta", effect.get("value", 0)) or 0)
        current = next((item for item in self.store.repositories.entities.list_relationships() if item.get("from") == agent["id"] and item.get("to") == target_id and item.get("type") == relation_type), None)
        data = dict(current or {})
        for key in ("from", "to", "type"):
            data.pop(key, None)
        before = float(data.get("relation_strength", 0) or 0)
        data["relation_strength"] = max(-1.0, min(1.0, before + delta))
        data["last_changed_minute"] = int(minute)
        description = str(effect.get("description") or "").strip()
        if description:
            data["description"] = description
        self.store.repositories.entities.put_relationship(agent["id"], target_id, relation_type, data)
        self.events.append("relationship.changed", agent["id"], minute, {
            "target_id": target_id, "relation": relation_type, "delta": delta,
            "actual_delta": data["relation_strength"] - before, "relationship_created": current is None,
            "relation_strength": data["relation_strength"], **({"description": description} if description else {}),
        })

    def count_verified_evidence(self, selectors: list[dict[str, Any]] | None) -> int:
        """Count unique persisted events matching declarative evidence selectors."""

        matched: set[int] = set()
        for clause in selectors or []:
            if not isinstance(clause, dict):
                continue
            event_types = clause.get("event_types", [])
            if isinstance(event_types, str):
                event_types = [event_types]
            behavior_ids = clause.get("behavior_ids", [])
            if isinstance(behavior_ids, str):
                behavior_ids = [behavior_ids]
            action_ids = clause.get("action_ids", [])
            if isinstance(action_ids, str):
                action_ids = [action_ids]
            event_types = [str(item) for item in (event_types or [])]
            behavior_ids = {str(item) for item in (behavior_ids or [])}
            action_ids = {str(item) for item in (action_ids or [])}
            if not event_types and not behavior_ids and not action_ids:
                continue
            if event_types:
                placeholders = ",".join("?" for _ in event_types)
                rows = self.store.connection.execute(
                    f"SELECT event_id,data_json FROM event_log WHERE event_type IN ({placeholders})",
                    tuple(event_types),
                ).fetchall()
            else:
                rows = self.store.connection.execute("SELECT event_id,data_json FROM event_log").fetchall()
            for row in rows:
                try:
                    payload = json.loads(row["data_json"] or "{}")
                except (TypeError, json.JSONDecodeError):
                    continue
                if behavior_ids and str(payload.get("behavior_id") or "") not in behavior_ids:
                    continue
                if action_ids and str(payload.get("action_id") or "") not in action_ids:
                    continue
                matched.add(int(row["event_id"]))
        return len(matched)

    def submit_institution_proposal(self, actor_id: str, proposal: dict[str, Any]) -> dict[str, Any]:
        """Record a proposed social institution without activating it.

        A proposal is world data, not a state mutation.  It creates no metric
        values and no ledger rows until an authorized world decision activates
        it later.
        """

        intent_id = str(uuid4())
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        if not role_has_workflow(evolution, str(actor_id), "structure"):
            return record_rejected_intent(
                self.store,
                intent_id,
                actor_id,
                "propose_institution",
                proposal,
                {
                    "status": "rejected",
                    "message": "This role cannot create a world institution. Grant the world-buildout capability or let a configured event wake an authorized role.",
                    "failed_check": "institution_authority",
                    "retryable": False,
                },
            )
        name = str(proposal.get("name") or "").strip()
        purpose = str(proposal.get("purpose") or "").strip()
        if len(name) < 2 or len(name) > 120:
            return record_rejected_intent(self.store, intent_id, actor_id, "propose_institution", proposal, {"status": "rejected", "message": "Institution name must be 2 to 120 characters.", "failed_check": "name", "retryable": True})
        if len(purpose) < 12 or len(purpose) > 500:
            return record_rejected_intent(self.store, intent_id, actor_id, "propose_institution", proposal, {"status": "rejected", "message": "Institution purpose must be 12 to 500 characters.", "failed_check": "purpose", "retryable": True})
        term_errors = institution_term_errors(proposal.get("policy") or None, proposal.get("ledger") or None)
        if term_errors:
            return record_rejected_intent(self.store, intent_id, actor_id, "propose_institution", proposal, {
                "status": "rejected",
                "message": "The institution's policy or ledger could not be settled as written.",
                "failed_check": "institution_terms",
                "errors": term_errors,
                "retryable": True,
            })
        evidence_count = 0
        evidence_sources = [item for item in (proposal.get("evidence_sources") or []) if isinstance(item, dict)]
        minimum_evidence = max(1, int(proposal.get("minimum_evidence", 1) or 1))
        matched_evidence_ids: set[int] = set()
        if evidence_sources:
            for clause in evidence_sources:
                event_types = [str(item) for item in (clause.get("event_types") or [])]
                behavior_ids = [str(item) for item in (clause.get("behavior_ids") or [])]
                if not event_types and not behavior_ids:
                    continue
                if event_types:
                    placeholders = ",".join("?" for _ in event_types)
                    rows = self.store.connection.execute(
                        f"SELECT event_id,data_json FROM event_log WHERE event_type IN ({placeholders})",
                        tuple(event_types),
                    ).fetchall()
                else:
                    # A behavior-only selector is useful for generic evidence
                    # such as any completed run of one BT.  Do not require an
                    # event type merely because the first implementation did.
                    rows = self.store.connection.execute("SELECT event_id,data_json FROM event_log").fetchall()
                for row in rows:
                    try:
                        payload = json.loads(row["data_json"] or "{}")
                    except (TypeError, json.JSONDecodeError):
                        continue
                    if behavior_ids and str(payload.get("behavior_id") or "") not in behavior_ids:
                        continue
                    matched_evidence_ids.add(int(row["event_id"]))
            evidence_count = len(matched_evidence_ids)
        if not evidence_sources or evidence_count < minimum_evidence:
            return record_rejected_intent(self.store, intent_id, actor_id, "propose_institution", proposal, {
                "status": "rejected",
                "message": "An institution needs configured evidence sources and the required number of verified events.",
                "failed_check": "institution_evidence",
                "retryable": True,
                "required_evidence": minimum_evidence,
                "observed_evidence": evidence_count,
            })
        existing = self.store.repositories.social.list_institutions(limit=200)
        if any(str(item.get("name", "")).casefold() == name.casefold() and item.get("status") in {"proposed", "active"} for item in existing):
            return record_rejected_intent(self.store, intent_id, actor_id, "propose_institution", proposal, {"status": "rejected", "message": "An institution with this name is already proposed or active.", "failed_check": "duplicate_institution", "retryable": False})
        institution_id = f"institution:{uuid4().hex[:16]}"
        minute = int(self.store.repositories.metadata.get("world_minute", 0))
        data = {
            "name": name,
            "purpose": purpose,
            "scope": str(proposal.get("scope") or "world"),
            "evidence": str(proposal.get("evidence") or ""),
            "evidence_sources": evidence_sources,
            "minimum_evidence": minimum_evidence,
            "evidence_count_at_creation": evidence_count,
            "ledger": dict(proposal.get("ledger") or {}) if isinstance(proposal.get("ledger"), dict) else {},
            "policy": dict(proposal.get("policy") or {}) if isinstance(proposal.get("policy"), dict) else {},
            "proposed_by": actor_id,
        }
        with self.store.transaction():
            self.store.repositories.social.put_institution(institution_id, "proposed", data, minute)
            event_id = self.events.publish("institution.proposed", actor_id, minute, {"institution": {"name": name, "purpose": purpose, "scope": data["scope"]}, "status": "proposed"}, wake="configured")
            if role_has_workflow(
                self.store.repositories.metadata.get("evolution", {}) or {},
                actor_id,
                "structure",
            ):
                self.store.repositories.memory.remember_role(actor_id, "institution_decision", {
                    "summary": f"Proposed institution {name}: {purpose}.",
                    "institution": name,
                    "status": "proposed",
                }, memory_key=f"{actor_id}:institution-proposed:{institution_id}", source_event_id=event_id)
            self.store.repositories.evolution.create_intent(intent_id, actor_id, "propose_institution", {**data, "institution_name": name}, minute)
            result = {"status": "accepted", "intent_id": intent_id, "event_id": event_id, "institution": {"name": name, "status": "proposed"}}
            self.store.repositories.evolution.finish_intent(intent_id, "accepted", result)
        return result

    def activate_institution(self, actor_id: str, institution: str, reason: str = "") -> dict[str, Any]:
        """Activate one pending institution after a world-level decision."""

        intent_id = str(uuid4())
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        if not role_has_workflow(evolution, str(actor_id), "structure"):
            return record_rejected_intent(
                self.store,
                intent_id,
                actor_id,
                "approve_institution",
                {"institution": institution, "reason": reason},
                {
                    "status": "rejected",
                    "message": "This role cannot activate a world institution.",
                    "failed_check": "institution_authority",
                    "retryable": False,
                },
            )
        choice = str(institution or "").strip()
        candidates = [item for item in self.store.repositories.social.list_institutions(status="proposed", limit=200) if str(item.get("name", "")).casefold() == choice.casefold() or str(item.get("institution_id", "")) == choice]
        if len(candidates) != 1:
            return record_rejected_intent(self.store, intent_id, actor_id, "activate_institution", {"institution": choice, "reason": reason}, {"status": "rejected", "message": "Choose one exact pending institution name.", "failed_check": "institution_choice", "retryable": True, "available_choices": [str(item.get("name", "")) for item in self.store.repositories.social.list_institutions(status="proposed", limit=20)]})
        selected = candidates[0]
        minute = int(self.store.repositories.metadata.get("world_minute", 0))
        with self.store.transaction():
            institution_data = {key: value for key, value in selected.items() if key not in {"institution_id", "status", "created_minute", "activated_minute"}}
            self.store.repositories.social.put_institution(str(selected["institution_id"]), "active", institution_data, int(selected.get("created_minute", minute)), minute)
            event_id = self.events.publish("institution.activated", actor_id, minute, {"institution": {"name": selected.get("name"), "purpose": selected.get("purpose")}, "reason": reason, "status": "active"}, wake="configured")
            if role_has_workflow(
                self.store.repositories.metadata.get("evolution", {}) or {},
                actor_id,
                "structure",
            ):
                self.store.repositories.memory.remember_role(actor_id, "institution_decision", {
                    "summary": f"Activated institution {selected.get('name')}: {selected.get('purpose') or ''}.",
                    "institution": selected.get("name"),
                    "status": "active",
                    "reason": reason,
                }, memory_key=f"{actor_id}:institution-activated:{selected.get('institution_id')}", source_event_id=event_id)
            self.store.repositories.evolution.create_intent(intent_id, actor_id, "activate_institution", {"institution": choice, "reason": reason}, minute)
            result = {"status": "accepted", "intent_id": intent_id, "event_id": event_id, "institution": {"name": selected.get("name"), "status": "active"}}
            self.store.repositories.evolution.finish_intent(intent_id, "accepted", result)
        return result

    def _institution_operations_since_revision(self, selected: dict[str, Any]) -> int:
        """Count settled operations (ledger entries, applied allocations) after the latest revision.

        A revision is judged against recorded results, so each one needs fresh
        operating evidence from the terms it replaces.  Event ids are strictly
        increasing, which keeps two revisions in one minute from sharing the
        same evidence.
        """

        baseline = int(selected.get("last_revision_event_id", 0) or 0)
        since = int(selected.get("activated_minute") or 0)
        identities = {str(selected.get("name") or "").casefold(), str(selected.get("institution_id") or "").casefold()} - {""}
        rows = self.store.connection.execute(
            "SELECT data_json FROM event_log WHERE event_id>? AND world_minute>=? "
            "AND event_type IN ('institution.allocation_applied','institution.ledger_entry')",
            (baseline, since),
        ).fetchall()
        count = 0
        for row in rows:
            try:
                payload = json.loads(row["data_json"] or "{}")
            except (TypeError, json.JSONDecodeError):
                continue
            reference = payload.get("institution")
            label = reference.get("name") if isinstance(reference, dict) else reference
            if str(label or "").casefold() in identities:
                count += 1
        return count

    def revise_institution(
        self,
        actor_id: str,
        institution: str,
        *,
        policy: Any = None,
        ledger: Any = None,
        reason: str = "",
    ) -> dict[str, Any]:
        """Revise the allocation policy or ledger selectors of one active institution.

        An institution is world data that must be able to follow its own
        results.  The revision is declarative, validated like a proposal, and
        allowed only after the institution has operated since its latest
        terms.  The ledger period is fixed once active because settlements
        and verified totals are keyed by it.
        """

        intent_id = str(uuid4())
        choice = str(institution or "").strip()
        data = {"institution": choice, "policy": policy, "ledger": ledger, "reason": reason}
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        if not role_has_workflow(evolution, str(actor_id), "structure"):
            return record_rejected_intent(self.store, intent_id, actor_id, "revise_institution", data, {
                "status": "rejected",
                "message": "This role cannot revise a world institution.",
                "failed_check": "institution_authority",
                "retryable": False,
            })
        active = self.store.repositories.social.list_institutions(status="active", limit=200)
        candidates = [
            item for item in active
            if str(item.get("name", "")).casefold() == choice.casefold() or str(item.get("institution_id", "")) == choice
        ]
        if len(candidates) != 1:
            return record_rejected_intent(self.store, intent_id, actor_id, "revise_institution", data, {
                "status": "rejected",
                "message": "Choose one exact active institution name.",
                "failed_check": "institution_choice",
                "retryable": True,
                "available_choices": [str(item.get("name", "")) for item in active[:20]],
            })
        selected = candidates[0]
        reason_text = str(reason or "").strip()
        if len(reason_text) < 12 or len(reason_text) > 500:
            return record_rejected_intent(self.store, intent_id, actor_id, "revise_institution", data, {
                "status": "rejected",
                "message": "Revision reason must cite the recorded result in 12 to 500 characters.",
                "failed_check": "reason",
                "retryable": True,
            })
        if not policy and not ledger:
            return record_rejected_intent(self.store, intent_id, actor_id, "revise_institution", data, {
                "status": "rejected",
                "message": "Provide a replacement policy, replacement ledger selectors, or both.",
                "failed_check": "institution_terms",
                "retryable": True,
            })
        errors = institution_term_errors(policy or None, ledger or None)
        old_policy = dict(selected.get("policy") or {}) if isinstance(selected.get("policy"), dict) else {}
        old_ledger = dict(selected.get("ledger") or {}) if isinstance(selected.get("ledger"), dict) else {}
        new_policy = old_policy
        new_ledger = old_ledger
        if policy:
            if isinstance(policy, dict) and not policy.get("allocation"):
                errors.append("policy.allocation is required when replacing the policy")
            new_policy = dict(policy) if isinstance(policy, dict) else old_policy
        if ledger and isinstance(ledger, dict):
            if not ledger.get("selectors"):
                errors.append("ledger.selectors is required when replacing the ledger")
            if "period" in ledger and old_ledger.get("period") not in (None, ledger.get("period")):
                errors.append(f"the ledger period cannot change after activation (it is {old_ledger.get('period')}); omit period")
            new_ledger = {**old_ledger, "selectors": list(ledger.get("selectors") or [])}
            if "period" in ledger:
                new_ledger["period"] = ledger["period"]
            new_ledger.pop("evidence", None)
        if errors:
            return record_rejected_intent(self.store, intent_id, actor_id, "revise_institution", data, {
                "status": "rejected",
                "message": "The revised terms could not be settled as written.",
                "failed_check": "institution_terms",
                "errors": errors,
                "retryable": True,
            })
        if new_policy == old_policy and new_ledger == old_ledger:
            return record_rejected_intent(self.store, intent_id, actor_id, "revise_institution", data, {
                "status": "rejected",
                "message": "The revision does not change the institution's current terms.",
                "failed_check": "institution_unchanged",
                "retryable": True,
            })
        operations = self._institution_operations_since_revision(selected)
        if operations < 1:
            return record_rejected_intent(self.store, intent_id, actor_id, "revise_institution", data, {
                "status": "rejected",
                "message": "An institution can be revised only after it has settled or recorded something under its current terms.",
                "failed_check": "institution_evidence",
                "retryable": True,
                "observed_operations": operations,
            })
        minute = int(self.store.repositories.metadata.get("world_minute", 0))
        revision = int(selected.get("revision", 0) or 0) + 1
        changed_before: dict[str, Any] = {}
        changed_after: dict[str, Any] = {}
        if new_policy != old_policy:
            changed_before["policy"], changed_after["policy"] = old_policy, new_policy
        if new_ledger != old_ledger:
            changed_before["ledger"] = {"selectors": old_ledger.get("selectors", [])}
            changed_after["ledger"] = {"selectors": new_ledger.get("selectors", [])}
        with self.store.transaction():
            terms = {key: value for key, value in selected.items() if key not in {"institution_id", "status", "created_minute", "activated_minute"}}
            terms.update({"policy": new_policy, "ledger": new_ledger, "revision": revision, "last_revised_minute": minute})
            event_id = self.events.append("institution.revised", actor_id, minute, {
                "institution": {"name": selected.get("name"), "purpose": selected.get("purpose")},
                "before": changed_before,
                "after": changed_after,
                "reason": reason_text,
                "revision": revision,
                "summary": f"{selected.get('name')} was revised: {describe_institution_terms({**terms})}.",
            })
            terms["last_revision_event_id"] = event_id
            self.store.repositories.social.put_institution(
                str(selected["institution_id"]), "active", terms,
                int(selected.get("created_minute", minute)), int(selected["activated_minute"]) if selected.get("activated_minute") is not None else minute,
            )
            self.events.wake(event_id, "institution.revised", actor_id, minute, wake="configured")
            self.store.repositories.memory.remember_role(actor_id, "institution_decision", {
                "summary": f"Revised institution {selected.get('name')}: {reason_text}",
                "institution": selected.get("name"),
                "status": "active",
                "reason": reason_text,
            }, memory_key=f"{actor_id}:institution-revised:{selected.get('institution_id')}:{revision}", source_event_id=event_id)
            self.store.repositories.evolution.create_intent(intent_id, actor_id, "revise_institution", data, minute)
            result = {
                "status": "accepted",
                "intent_id": intent_id,
                "event_id": event_id,
                "institution": {"name": selected.get("name"), "status": "active", "revision": revision},
                "terms": describe_institution_terms(terms),
            }
            self.store.repositories.evolution.finish_intent(intent_id, "accepted", result)
        return result

    def institution_ledger(self, institution: str, period: str | None = None) -> dict[str, Any]:
        """Return a public aggregate for an active institution."""

        candidates = [item for item in self.store.repositories.social.list_institutions(status="active", limit=200) if str(item.get("name", "")).casefold() == str(institution).casefold() or str(item.get("institution_id", "")) == str(institution)]
        if len(candidates) != 1:
            return {"status": "rejected", "message": "Choose one exact active institution name.", "failed_check": "institution_choice", "retryable": True}
        selected = candidates[0]
        return {"status": "ok", "institution": {"name": selected.get("name"), "status": selected.get("status")}, "entries": self.store.repositories.social.institution_ledger_totals(str(selected["institution_id"]), period)}

    def _institution_period_key(self, period: Any, minute: int) -> str:
        if isinstance(period, (int, float)) and not isinstance(period, bool) and float(period) > 0:
            size = max(1, int(period))
            return f"block:{int(minute) // size}"
        calendar = (self.store.repositories.metadata.get("setting", {}) or {}).get("calendar", {}) or {}
        key = str(period or "world").casefold()
        sizes = {
            "day": int(calendar.get("minutes_per_day", 1440) or 1440),
            "week": int(calendar.get("minutes_per_week", 10080) or 10080),
            "month": int(calendar.get("minutes_per_month", 43200) or 43200),
        }
        if key in sizes:
            return f"{key}:{int(minute) // max(1, sizes[key])}"
        return f"{key}:{int(minute)}"

    @staticmethod
    def _institution_selector_matches(selector: dict[str, Any], event_type: str, payload: dict[str, Any]) -> bool:
        event_types = selector.get("event_types", [])
        if isinstance(event_types, str):
            event_types = [event_types]
        if event_types and str(event_type) not in {str(item) for item in event_types}:
            return False
        behavior_ids = selector.get("behavior_ids", [])
        if isinstance(behavior_ids, str):
            behavior_ids = [behavior_ids]
        if behavior_ids and str(payload.get("behavior_id", "")) not in {str(item) for item in behavior_ids}:
            return False
        action_ids = selector.get("action_ids", [])
        if isinstance(action_ids, str):
            action_ids = [action_ids]
        if action_ids and str(payload.get("action_id", "")) not in {str(item) for item in action_ids}:
            return False
        return True

    def record_institution_entries(self, event_id: int, event_type: str, actor_id: str, minute: int, payload: dict[str, Any]) -> None:
        """Apply active, declarative ledger selectors to one verified event."""

        for institution in self.store.repositories.social.list_institutions(status="active", limit=200):
            ledger = institution.get("ledger") if isinstance(institution.get("ledger"), dict) else {}
            selectors = ledger.get("selectors", [])
            if not isinstance(selectors, list):
                continue
            # Multiple selectors often describe the same evidence in two
            # equivalent ways (for example an outcome event and its behavior
            # envelope). One verified event/category must contribute once;
            # distinct configured categories remain independent.
            matched_categories: set[str] = set()
            for raw_selector in selectors:
                if not isinstance(raw_selector, dict) or not self._institution_selector_matches(raw_selector, event_type, payload):
                    continue
                category = str(raw_selector.get("category") or "general").strip()
                amount = float(raw_selector.get("points", raw_selector.get("amount", 1)) or 0)
                if not category or amount <= 0:
                    continue
                if category in matched_categories:
                    continue
                matched_categories.add(category)
                period = self._institution_period_key(ledger.get("period", "world"), minute)
                entry_id = self.store.repositories.social.append_institution_ledger_entry(
                    str(institution["institution_id"]), actor_id, period, category, amount,
                    int(event_id), "verified", {"event_type": event_type, "source": payload.get("behavior_id") or payload.get("action_id") or event_type}, minute,
                )
                if entry_id is not None:
                    ledger_event_id = self.events.append(
                        "institution.ledger_entry", actor_id, minute,
                        {"institution": {"name": institution.get("name"), "category": category}, "period": period, "amount": amount, "source_event_id": int(event_id), "status": "verified"},
                    )
                    # The package decides whether a ledger accumulation is
                    # enough to wake God or Story. Event groups apply their
                    # own evidence count and cooldown; this call does not
                    # hard-code any institution or quota semantics.
                    self.events.wake(ledger_event_id, "institution.ledger_entry", actor_id, minute, wake="configured")

    def calculate_institution_allocation(
        self,
        institution: str,
        subjects: list[str],
        available_pool: float,
        period: str | None = None,
    ) -> dict[str, Any]:
        """Calculate, but do not apply, a declarative resource allocation.

        The policy must explicitly define a minimum allocation and the share of
        the remaining pool that may use verified ledger totals.  This keeps an
        emergent contribution institution safe before a world-specific
        settlement Action is configured.
        """

        candidates = [item for item in self.store.repositories.social.list_institutions(status="active", limit=200) if str(item.get("name", "")).casefold() == str(institution).casefold() or str(item.get("institution_id", "")) == str(institution)]
        if len(candidates) != 1:
            return {"status": "rejected", "message": "Choose one exact active institution name.", "failed_check": "institution_choice", "retryable": True}
        selected = candidates[0]
        policy = selected.get("policy") if isinstance(selected.get("policy"), dict) else {}
        allocation = policy.get("allocation") if isinstance(policy.get("allocation"), dict) else {}
        minimum = float(allocation.get("minimum_per_subject", 0) or 0)
        contribution_share = float(allocation.get("contribution_share", 0) or 0)
        if minimum < 0 or not 0 <= contribution_share <= 1:
            return {"status": "rejected", "message": "The active institution has an invalid allocation policy.", "failed_check": "allocation_policy", "retryable": False}
        subject_ids = [str(item) for item in subjects if str(item)]
        if not subject_ids:
            return {"status": "accepted", "institution": {"name": selected.get("name")}, "period": period or "world", "allocations": [], "unallocated": float(available_pool)}
        pool = max(0.0, float(available_pool))
        base_total = minimum * len(subject_ids)
        if base_total > pool + 1e-9:
            return {"status": "rejected", "message": "The available pool cannot satisfy the configured minimum allocation.", "failed_check": "minimum_allocation", "retryable": True, "required": base_total, "available": pool}
        remaining = pool - base_total
        bonus_pool = remaining * contribution_share
        totals = self.store.repositories.social.institution_ledger_totals(str(selected["institution_id"]), period)
        category = allocation.get("category")
        weights = {
            subject: sum(
                float(row.get("total", 0) or 0)
                for row in totals
                if str(row.get("subject_id")) == subject and (not category or str(row.get("category")) == str(category))
            )
            for subject in subject_ids
        }
        weight_total = sum(weights.values())
        rows = []
        for subject in subject_ids:
            bonus = bonus_pool * weights[subject] / weight_total if weight_total > 0 else 0.0
            rows.append({"subject": subject, "minimum": minimum, "bonus": bonus, "total": minimum + bonus, "verified_weight": weights[subject]})
        return {"status": "accepted", "institution": {"name": selected.get("name")}, "period": period or "world", "allocations": rows, "unallocated": remaining - bonus_pool}

    def apply_institution_allocation(
        self,
        institution: str,
        pool_entity: str,
        item: str,
        period: str | None,
        actor_id: str,
        minute: int,
        subjects: list[str] | None = None,
    ) -> dict[str, Any]:
        """Apply a declarative institution allocation through one transaction.

        The institution supplies the policy and ledger selectors. The Action
        supplies only the resource pool and output item, so this primitive is
        reusable for food, water, fuel, wages, or any other configured stock.
        """

        try:
            pool = self.store.repositories.entities.get_entity(str(pool_entity))
        except KeyError:
            return {"status": "rejected", "failed_check": "pool_entity", "message": "The configured allocation pool does not exist."}
        state = dict(pool.get("initial_state") or {})
        available = entity_quantity(pool)
        subject_ids = [str(value) for value in (subjects or []) if str(value)]
        if not subject_ids or subject_ids == ["all_agents"]:
            subject_ids = [str(agent["id"]) for agent in self.store.repositories.entities.list_agents()]
        result = self.calculate_institution_allocation(institution, subject_ids, available, period)
        if result.get("status") != "accepted":
            return result
        allocations = list(result.get("allocations") or [])
        consumed = sum(float(row.get("total", 0) or 0) for row in allocations)
        if consumed > available + 1e-9:
            return {"status": "rejected", "failed_check": "pool_capacity", "message": "The allocation exceeds the current pool."}
        with self.store.transaction():
            new_amount = available - consumed
            if "amount" in pool:
                pool["amount"] = new_amount
            else:
                state["quantity"] = new_amount
                pool["initial_state"] = state
            self.store.repositories.entities.put_entity(
                pool["id"], pool["entity_type"], pool["name"],
                {key: value for key, value in pool.items() if key not in {"id", "entity_type", "name"}},
            )
            self.events.append(
                "resource.changed", actor_id, minute,
                {"resource_id": pool["id"], "before": available, "after": new_amount, "delta": -consumed, "source": "institution_allocation"},
            )
            for row in allocations:
                subject_id = str(row.get("subject"))
                try:
                    recipient = self.store.repositories.entities.get_agent(subject_id)
                except KeyError:
                    continue
                inventory = dict(recipient.get("inventory") or {})
                quantity = float(row.get("total", 0) or 0)
                inventory[str(item)] = float(inventory.get(str(item), 0) or 0) + quantity
                recipient["inventory"] = inventory
                self.store.repositories.entities.update_agent(subject_id, recipient)
                self.events.append(
                    "institution.allocation_applied", actor_id, minute,
                    {"institution": institution, "subject_id": subject_id, "item": str(item), "amount": quantity, "period": period or "world", "verified_weight": row.get("verified_weight", 0)},
                )
        return {"status": "accepted", "institution": institution, "institution_name": result["institution"]["name"], "pool_entity": pool["id"], "item": str(item), "period": period or "world", "allocations": allocations, "consumed": consumed, "remaining": available - consumed}

    @staticmethod
    def _valid_transfer(bundle: dict[str, Any]) -> bool:
        return bool(bundle) and all(isinstance(item, str) and item and isinstance(quantity, (int, float)) and not isinstance(quantity, bool) and quantity > 0 for item, quantity in bundle.items())

    @staticmethod
    def _has_inventory(agent: dict[str, Any], bundle: dict[str, Any]) -> bool:
        inventory = agent.get("inventory", {}) or {}
        return all(float(inventory.get(item, 0)) >= float(quantity) for item, quantity in bundle.items())

    @staticmethod
    def _same_public_location(first: dict[str, Any], second: dict[str, Any]) -> bool:
        first_state = first.get("initial_state", {}) or {}
        second_state = second.get("initial_state", {}) or {}
        return bool(first_state.get("location_id")) and first_state.get("location_id") == second_state.get("location_id")

    def _available_for_instant_interaction(self, agent: dict[str, Any]) -> bool:
        return can_interact(agent, action_definition=self.store.repositories.entities.action_definition)

    def _canonical_agent_id(self, value: Any) -> str | None:
        """Resolve an agent id or exact name to its canonical agent id."""

        raw = str(value or "").strip()
        if not raw:
            return None
        try:
            canonical = self.targets.canonical_id(raw)
        except Exception:
            canonical = None
        for candidate in ([str(canonical)] if canonical else []) + [raw]:
            if not candidate:
                continue
            try:
                agent = self.store.repositories.entities.get_agent(candidate)
            except KeyError:
                continue
            agent_id = str(agent.get("id") or candidate)
            if agent_id:
                return agent_id
        return None

    def _agent_id_hint(self, limit: int = 20) -> list[str]:
        try:
            agents = self.store.repositories.entities.list_agents()
        except Exception:
            return []
        return sorted(str(item.get("id")) for item in agents if item.get("id"))[:max(1, int(limit))]

    def testimony_metadata(self, speaker: dict[str, Any], listener: dict[str, Any]) -> dict[str, Any]:
        """Attach a configured credibility prior without deciding truth."""

        rules = self.store.repositories.metadata.get("rules", {}) or {}
        policy = rules.get("social_credibility", {}) or {}
        base = float(policy.get("base", 0.5) or 0.5)
        trust_weight = float(policy.get("trust_weight", 0.35) or 0.0)
        reputation_weight = float(policy.get("reputation_weight", 0.15) or 0.0)
        trust_relations = {str(item) for item in (policy.get("trust_relations", ["trust"]) or [])}
        trust_values = [
            float(item.get("relation_strength", item.get("value", 0)) or 0)
            for item in self.store.repositories.entities.get_relationships(str(listener.get("id")))
            if str(item.get("relation")) in trust_relations
        ]
        trust = max(-1.0, min(1.0, trust_values[0] if trust_values else 0.0))
        state = speaker.get("initial_state", {}) or {}
        reputation_key = str(policy.get("reputation_attribute", "reputation") or "reputation")
        reputation = float(state.get(reputation_key, 0) or 0)
        rep_min = float(policy.get("reputation_min", -100) or -100)
        rep_max = float(policy.get("reputation_max", 100) or 100)
        midpoint = (rep_min + rep_max) / 2.0
        half_range = max(1e-9, (rep_max - rep_min) / 2.0)
        reputation_signal = max(-1.0, min(1.0, (reputation - midpoint) / half_range))
        trait_signals: dict[str, float] = {}
        for config_key, weight_key, sign in (
            ("honesty_trait", "honesty_weight", 1.0),
            ("deception_trait", "deception_weight", -1.0),
        ):
            trait_key = policy.get(config_key)
            if not trait_key:
                continue
            value = float((speaker.get("traits", {}) or {}).get(str(trait_key), 0) or 0)
            bounded = max(0.0, min(1.0, value))
            trait_signals[str(trait_key)] = bounded
            base += sign * float(policy.get(weight_key, 0.0) or 0.0) * bounded
        credibility = max(0.0, min(1.0, base + trust_weight * trust + reputation_weight * reputation_signal))
        return {
            "statement_kind": "reported",
            "verification_status": "unverified",
            "credibility": round(credibility, 3),
            "credibility_basis": {
                "listener_trust": round(trust, 3),
                "speaker_reputation": round(reputation, 3),
                "trait_signals": trait_signals,
            },
        }

    def submit_dialogue(self, speaker_id: str, listener_id: str, topic: str, message: str, *, offline: bool = False,
                        reply_to: str | None = None) -> dict[str, Any]:
        """Record a direct, permission-checked text exchange."""

        intent_id = str(uuid4())
        raw_speaker = str(speaker_id or "").strip()
        raw_listener = str(listener_id) if listener_id is not None else ""
        raw_listener = str(raw_listener).strip()
        speaker = self._canonical_agent_id(raw_speaker)
        listener = self._canonical_agent_id(raw_listener)
        if reply_to and listener != reply_to:
            return {"status": "rejected", "failed_check": "interaction_recipient", "retryable": True,
                    "message": "Reply to the sender shown in the incoming interaction."}
        topic = str(topic).strip()
        message = str(message).strip()
        if not speaker or not listener or not topic or not message or speaker == listener:
            if not speaker or not listener:
                missing = raw_speaker if not speaker else raw_listener
                return {"status": "rejected", "message": f"Dialogue participant does not exist: {missing}.", "failed_check": "participant", "retryable": False, "missing": missing, "allowed_values": self._agent_id_hint()}
            return {"status": "rejected", "message": "speaker, listener, topic and message are required.", "failed_check": "dialogue", "retryable": True}
        if len(message) > 1000:
            return {"status": "rejected", "message": "message must be at most 1000 characters.", "failed_check": "message_length", "retryable": True}
        try:
            speaker_agent = self.store.repositories.entities.get_agent(speaker)
            listener_agent = self.store.repositories.entities.get_agent(listener)
        except KeyError:
            return {"status": "rejected", "message": "Both participants must exist.", "failed_check": "participant", "retryable": False}
        if not self._same_public_location(speaker_agent, listener_agent):
            return {"status": "rejected", "message": "Both participants must be at the same location.", "failed_check": "location", "retryable": True}
        if not self._available_for_instant_interaction(speaker_agent) or not self._available_for_instant_interaction(listener_agent):
            return {"status": "rejected", "message": "A participant is busy with an action that does not allow instant interaction.", "failed_check": "participant_busy", "retryable": True}
        minute = int(self.store.repositories.metadata.get("world_minute", 0))
        testimony = self.testimony_metadata(speaker_agent, listener_agent)
        # Runtime loop protection may suppress repeated NPC-to-NPC messages.
        # An explicit player message is a deliberate command, so preserve that
        # origin separately and let the recipient's Agent decide how to answer.
        origin = "player" if str(speaker_agent.get("role") or "").casefold() == "player" else "agent"
        with self.store.transaction():
            self.store.repositories.evolution.create_intent(intent_id, speaker, "send_message", {"target_id": listener, "topic": topic, "message": message, "origin": origin}, minute)
            exchange_id = self.store.repositories.social.put_dialogue_exchange(speaker, listener, topic, minute, {"message": message, "source": "direct_text", "origin": origin})
            self.store.repositories.memory.put_memory(speaker, "dialogue", {"topic": topic, "message": message, "target_id": listener, "world_minute": minute, "dialogue_id": exchange_id, "importance": 0.35, "claim_status": "observed", "source_type": "own_statement"})
            self.store.repositories.memory.put_memory(listener, "testimony", {"topic": topic, "message": message, "speaker_id": speaker, "world_minute": minute, "dialogue_id": exchange_id, "importance": 0.45, "claim_status": "reported", "source_type": "testimony", **testimony})
            reply_id = None
            offer_id = None
            conversations = (self.store.repositories.metadata.rules().get("resident_conversations") or {}) if offline else {}
            authored = controller_mode(listener_agent) == "bt" or (offline and conversations.get("llm_offline_topics"))
            if origin == "player" and authored:
                line = conversation_line(self.store, self.rules.conditions, listener_agent, topic, speaker_id=speaker, message=message)
                reply = line.get("text")
                if terms := line.get("offer"):
                    offer_id = self.store.repositories.social.open_offer_for_terms(listener, speaker, terms["give"], terms["want"])
                    if not offer_id:
                        offer = self.create_trade_offer(listener, speaker, terms["give"], terms["want"])
                        offer_id = offer.get("offer_id")
                    if not offer_id:
                        reply = None
                if reply:
                    reply_id = self.store.repositories.social.put_dialogue_exchange(
                        listener, speaker, topic, minute,
                        {"message": reply, "source": "resident_conversation", "in_reply_to": exchange_id},
                    )
            self._apply_configured_need_effect(speaker_agent, "dialogue.completed")
            self._apply_configured_need_effect(listener_agent, "dialogue.completed")
            self.apply_configured_relationship_effect(speaker_agent, listener_agent, "dialogue.completed", minute)
            self.store.repositories.entities.update_agent(speaker, speaker_agent)
            self.store.repositories.entities.update_agent(listener, listener_agent)
            event_data = {"dialogue_id": exchange_id, "target_id": listener, "topic": topic,
                          "summary": "A direct exchange was recorded as unverified testimony.",
                          "activation": "recipient_next_decision_or_reflection", "duration_minutes": 0, "priority": "normal", **testimony}
            if offline:
                event_data["reply_mode"] = "offline"
            event_id = self.events.append("dialogue.completed", speaker, minute, event_data)
            result = {"status": "accepted", "intent_id": intent_id, "dialogue_id": exchange_id, "event_id": event_id, "topic": topic}
            if reply_id is not None:
                result["reply"] = {"status": "completed", "dialogue_id": reply_id}
            if offer_id:
                result["reply"]["offer_id"] = offer_id
            self.store.repositories.evolution.finish_intent(intent_id, "accepted", result)
        return result

    def _apply_configured_need_effect(self, agent: dict[str, Any], event_type: str) -> None:
        """Apply package-declared social/interaction need outcomes."""

        rules = self.store.repositories.metadata.get("rules", {}) or {}
        effects = (rules.get("need_effects", {}) or {}).get(event_type, [])
        if isinstance(effects, dict):
            effects = [{"type": "need_delta", "need": key, "delta": value} for key, value in effects.items()]
        for effect in effects or []:
            self.rules.effects.apply(agent, dict(effect))

    def apply_configured_relationship_effect(self, source: dict[str, Any], target: dict[str, Any], event_type: str, minute: int) -> None:
        """Apply package-declared relationship changes for completed interactions."""

        rules = self.store.repositories.metadata.get("rules", {}) or {}
        effects = (rules.get("relationship_effects", {}) or {}).get(event_type, [])
        if isinstance(effects, dict):
            effects = [effects]
        for effect in effects or []:
            self.apply_relationship_effect(source, target, dict(effect), minute)

    def create_trade_offer(self, offerer_id: str, recipient_id: str, give: dict[str, Any], want: dict[str, Any]) -> dict[str, Any]:
        """Create a two-phase item offer; no inventory moves until acceptance."""

        give = dict(give or {})
        want = dict(want or {})
        raw_offerer = str(offerer_id or "").strip()
        raw_recipient = str(recipient_id) if recipient_id is not None else ""
        raw_recipient = str(raw_recipient).strip()
        offerer = self._canonical_agent_id(raw_offerer)
        recipient = self._canonical_agent_id(raw_recipient)
        if not offerer or not recipient:
            missing = raw_offerer if not offerer else raw_recipient
            return {"status": "rejected", "message": f"Trade participant does not exist: {missing}.", "failed_check": "participant", "retryable": False, "missing": missing, "allowed_values": self._agent_id_hint()}
        if recipient == offerer or not self._valid_transfer(give) or not self._valid_transfer(want):
            return {"status": "rejected", "message": "A trade needs two participants and positive give/want quantities.", "failed_check": "trade_schema", "retryable": True}
        try:
            offerer_agent = self.store.repositories.entities.get_agent(offerer)
            recipient_agent = self.store.repositories.entities.get_agent(recipient)
        except KeyError:
            return {"status": "rejected", "message": "Both traders must exist.", "failed_check": "participant", "retryable": False}
        if not self._same_public_location(offerer_agent, recipient_agent):
            return {"status": "rejected", "message": "Both traders must be at the same location.", "failed_check": "location", "retryable": True}
        if not self._available_for_instant_interaction(offerer_agent) or not self._available_for_instant_interaction(recipient_agent):
            return {"status": "rejected", "message": "A participant is busy with an action that does not allow instant trade.", "failed_check": "participant_busy", "retryable": True}
        if not self._has_inventory(offerer_agent, give):
            return {"status": "rejected", "message": "The offerer lacks an offered item.", "failed_check": "offer_inventory", "retryable": True}
        minute = int(self.store.repositories.metadata.get("world_minute", 0))
        offer_id = str(uuid4())
        intent_id = str(uuid4())
        with self.store.transaction():
            self.store.repositories.evolution.create_intent(intent_id, offerer, "create_trade_offer", {"recipient_id": recipient, "give": give, "want": want}, minute)
            self.store.repositories.social.put_trade_offer(offer_id, offerer, recipient, give, want, minute)
            self.store.repositories.memory.put_memory(recipient, "trade_offer", {"offer_id": offer_id, "offerer_id": offerer, "give": give, "want": want, "world_minute": minute, "pending_decision": True, "importance": 0.6})
            self.store.repositories.memory.put_memory(offerer, "trade_offer", {"offer_id": offer_id, "recipient_id": recipient, "give": give, "want": want, "world_minute": minute, "pending_decision": True, "importance": 0.45})
            event_id = self.events.append("trade.offer_created", offerer, minute, {"offer_id": offer_id, "recipient_id": recipient, "give": give, "want": want, "activation": "recipient_next_decision", "duration_minutes": 0, "priority": "normal"})
            result = {"status": "accepted", "intent_id": intent_id, "offer_id": offer_id, "event_id": event_id, "trade_status": "open"}
            self.store.repositories.evolution.finish_intent(intent_id, "accepted", result)
        return result

    def accept_trade_offer(self, recipient_id: str, offer_id: str) -> dict[str, Any]:
        raw_recipient = str(recipient_id or "").strip()
        recipient_id = self._canonical_agent_id(raw_recipient) or raw_recipient
        if not self._canonical_agent_id(raw_recipient):
            return {"status": "rejected", "message": f"Trade participant does not exist: {raw_recipient}.", "failed_check": "participant", "retryable": False, "missing": raw_recipient, "allowed_values": self._agent_id_hint()}
        offer = self.store.repositories.social.get_trade_offer(offer_id)
        if offer is None:
            return {"status": "rejected", "message": "Trade offer does not exist.", "failed_check": "offer_id", "retryable": False}
        if offer["status"] != "open":
            return {"status": "rejected", "message": "Trade offer is no longer open.", "failed_check": "offer_status", "retryable": False}
        if offer["recipient_id"] != recipient_id:
            return {"status": "rejected", "message": "Only the named recipient can accept this offer.", "failed_check": "recipient", "retryable": False}
        try:
            offerer = self.store.repositories.entities.get_agent(offer["offerer_id"])
            recipient = self.store.repositories.entities.get_agent(recipient_id)
        except KeyError:
            return {"status": "rejected", "message": "Both traders must still exist.", "failed_check": "participant", "retryable": False}
        if not self._same_public_location(offerer, recipient):
            return {"status": "rejected", "message": "Both traders must still be at the same location.", "failed_check": "location", "retryable": True}
        if not self._available_for_instant_interaction(offerer) or not self._available_for_instant_interaction(recipient):
            return {"status": "rejected", "message": "A participant is busy with an action that does not allow instant trade.", "failed_check": "participant_busy", "retryable": True}
        if not self._has_inventory(offerer, offer["give"]):
            return {"status": "rejected", "message": "The offered items are no longer available.", "failed_check": "offer_inventory", "retryable": False}
        if not self._has_inventory(recipient, offer["want"]):
            return {"status": "rejected", "message": "The requested items are no longer available.", "failed_check": "request_inventory", "retryable": True}
        minute = int(self.store.repositories.metadata.get("world_minute", 0))
        intent_id = str(uuid4())
        with self.store.transaction():
            self.store.repositories.evolution.create_intent(intent_id, recipient_id, "accept_trade_offer", {"offer_id": offer_id}, minute)
            for item, quantity in offer["give"].items():
                offerer.setdefault("inventory", {})[item] = offerer["inventory"].get(item, 0) - quantity
                recipient.setdefault("inventory", {})[item] = recipient["inventory"].get(item, 0) + quantity
            for item, quantity in offer["want"].items():
                recipient.setdefault("inventory", {})[item] = recipient["inventory"].get(item, 0) - quantity
                offerer.setdefault("inventory", {})[item] = offerer["inventory"].get(item, 0) + quantity
            self._apply_configured_need_effect(offerer, "trade.completed")
            self._apply_configured_need_effect(recipient, "trade.completed")
            self.apply_configured_relationship_effect(offerer, recipient, "trade.completed", minute)
            self.store.repositories.entities.update_agent(offerer_id := offer["offerer_id"], offerer)
            self.store.repositories.entities.update_agent(recipient_id, recipient)
            result = {"status": "accepted", "offer_id": offer_id, "trade_status": "completed", "give": offer["give"], "want": offer["want"]}
            self.store.repositories.social.finish_trade_offer(offer_id, "completed", minute, result)
            self.store.repositories.memory.put_memory(offerer_id, "trade_result", {"offer_id": offer_id, "trade_status": "completed", "world_minute": minute, "importance": 0.55})
            self.store.repositories.memory.put_memory(recipient_id, "trade_result", {"offer_id": offer_id, "trade_status": "completed", "world_minute": minute, "importance": 0.55})
            event_id = self.events.append("trade.completed", recipient_id, minute, {"offer_id": offer_id, "offerer_id": offerer_id, "recipient_id": recipient_id, "give": offer["give"], "want": offer["want"], "activation": "both_next_reflection", "duration_minutes": 0, "priority": "normal"})
            result["intent_id"] = intent_id
            result["event_id"] = event_id
            self.store.repositories.evolution.finish_intent(intent_id, "accepted", result)
        return result

    def counter_trade_offer(self, counterparty_id: str, offer_id: str, give: dict[str, Any], want: dict[str, Any]) -> dict[str, Any]:
        """Close an offer and create the counterparty's next-round offer."""

        raw_counterparty = str(counterparty_id or "").strip()
        counterparty_id = self._canonical_agent_id(raw_counterparty) or raw_counterparty
        if not self._canonical_agent_id(raw_counterparty):
            return {"status": "rejected", "message": f"Trade participant does not exist: {raw_counterparty}.", "failed_check": "participant", "retryable": False, "missing": raw_counterparty, "allowed_values": self._agent_id_hint()}
        offer = self.store.repositories.social.get_trade_offer(offer_id)
        if offer is None or offer["status"] != "open" or offer["recipient_id"] != counterparty_id:
            return {"status": "rejected", "message": "Only the open offer recipient can counter it.", "failed_check": "offer", "retryable": False}
        if int(offer.get("round", 1)) >= 8:
            return {"status": "rejected", "message": "The negotiation reached its round limit.", "failed_check": "round_limit", "retryable": False}
        give = dict(give or {})
        want = dict(want or {})
        if not self._valid_transfer(give) or not self._valid_transfer(want):
            return {"status": "rejected", "message": "A counteroffer needs positive give/want quantities.", "failed_check": "trade_schema", "retryable": True}
        try:
            counterparty = self.store.repositories.entities.get_agent(counterparty_id)
            original_offerer = self.store.repositories.entities.get_agent(offer["offerer_id"])
        except KeyError:
            return {"status": "rejected", "message": "Both traders must still exist.", "failed_check": "participant", "retryable": False}
        if not self._same_public_location(counterparty, original_offerer):
            return {"status": "rejected", "message": "Both traders must still be at the same location.", "failed_check": "location", "retryable": True}
        if not self._available_for_instant_interaction(counterparty) or not self._available_for_instant_interaction(original_offerer):
            return {"status": "rejected", "message": "A participant is busy with an action that does not allow instant trade.", "failed_check": "participant_busy", "retryable": True}
        if not self._has_inventory(counterparty, give):
            return {"status": "rejected", "message": "The counterparty lacks the counteroffer items.", "failed_check": "offer_inventory", "retryable": True}
        minute = int(self.store.repositories.metadata.get("world_minute", 0))
        counter_id = str(uuid4())
        with self.store.transaction():
            self.store.repositories.social.finish_trade_offer(offer_id, "countered", minute, {"status": "accepted", "trade_status": "countered", "counter_offer_id": counter_id})
            self.store.repositories.social.put_trade_offer(counter_id, counterparty_id, offer["offerer_id"], give, want, minute, parent_offer_id=offer_id, round_number=int(offer.get("round", 1)) + 1)
            self.store.repositories.memory.put_memory(offer["offerer_id"], "trade_offer", {"offer_id": counter_id, "parent_offer_id": offer_id, "offerer_id": counterparty_id, "give": give, "want": want, "world_minute": minute, "pending_decision": True, "importance": 0.6})
            event_id = self.events.append("trade.countered", counterparty_id, minute, {"offer_id": counter_id, "parent_offer_id": offer_id, "recipient_id": offer["offerer_id"], "give": give, "want": want, "activation": "recipient_next_decision", "duration_minutes": 0, "priority": "normal"})
        return {"status": "accepted", "offer_id": counter_id, "parent_offer_id": offer_id, "trade_status": "open", "event_id": event_id}

    def reject_trade_offer(self, recipient_id: str, offer_id: str) -> dict[str, Any]:
        raw_recipient = str(recipient_id or "").strip()
        recipient_id = self._canonical_agent_id(raw_recipient) or raw_recipient
        if not self._canonical_agent_id(raw_recipient):
            return {"status": "rejected", "message": f"Trade participant does not exist: {raw_recipient}.", "failed_check": "participant", "retryable": False, "missing": raw_recipient, "allowed_values": self._agent_id_hint()}
        offer = self.store.repositories.social.get_trade_offer(offer_id)
        if offer is None or offer["recipient_id"] != recipient_id or offer["status"] != "open":
            return {"status": "rejected", "message": "The trade offer cannot be rejected by this participant.", "failed_check": "offer", "retryable": False}
        minute = int(self.store.repositories.metadata.get("world_minute", 0))
        with self.store.transaction():
            result = {"status": "accepted", "offer_id": offer_id, "trade_status": "rejected"}
            self.store.repositories.social.finish_trade_offer(offer_id, "rejected", minute, result)
            self.events.append("trade.rejected", recipient_id, minute, {"offer_id": offer_id, "offerer_id": offer["offerer_id"], "recipient_id": recipient_id, "activation": "offerer_next_decision_or_reflection", "duration_minutes": 0, "priority": "normal"})
        return result

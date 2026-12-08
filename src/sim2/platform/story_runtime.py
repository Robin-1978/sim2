from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from .intent_receipts import record_rejected_intent
from ..world.evolution.agent_roles import role_has_workflow, role_tools, workflow_actor_ids
from ..world.evolution.story import eligible_story_beats, select_story_source, story_beat_status, story_evidence_event_types
from ..world.lifecycle import trim_unlocked_behaviors, unlocked_behavior_limit
from .service import PlatformService

_NUMBER = re.compile(r"(?<![A-Za-z0-9])\d+(?:\.\d+)?")
_NO_FOLLOWUP = ("<no-explicit-followup>",)
_PROPOSAL_TEXT_FIELDS = ("beat", "summary", "fact", "goal_hint", "research_source", "reason")


def _visible_label(value: Any) -> str:
    text = str(value or "").strip()
    # Models sometimes serialize a visible name with one extra pair of quotes
    # inside the JSON string. Remove only wrapping quotes; exact Platform name
    # resolution still decides whether it exists.
    for _ in range(2):
        if len(text) >= 2 and text[0] == text[-1] and text[0] in {"\"", "'"}:
            text = text[1:-1].strip()
        else:
            break
    return text


def _fold(value: Any) -> str:
    return "".join(char for char in str(value).casefold() if char.isalnum())


def _signature(value: Any) -> str:
    return "".join(char for char in str(value or "").casefold() if char.isalnum())


def _narrative_signature(value: Any) -> str:
    return "".join(char for char in str(value or "") if not char.isdigit() and char.isalnum()).casefold()


def _beat_key(beat: dict[str, Any]) -> str:
    return _fold(beat.get("agent_label") or beat.get("summary") or beat.get("id", ""))


def _source_identity(event: dict[str, Any]) -> str:
    """Research results use source_id, while generic creation events identify
    their distinct object with entity_id.  Keeping that identity in a story
    signature lets separate creations each carry a grounded continuation
    without allowing a retry to create a duplicate."""

    return str(event.get("source_id") or event.get("entity_id") or event.get("object_id") or event.get("area_id") or "")


@dataclass
class _Submission:
    """One story beat proposal moving through the validation gates."""

    intent_id: str
    actor_id: str
    proposal: dict[str, Any]
    story_root: dict[str, Any]
    beats: list[dict[str, Any]]
    state: dict[str, Any]
    recent: list[dict[str, Any]]
    source_event: dict[str, Any] | None
    observed_events: set[str]
    observed_facts: set[str]
    scoped_beats: list[dict[str, Any]]
    # Filled in by the gates, in order.
    beat: dict[str, Any] = field(default_factory=dict)
    beat_id: str = ""
    emergent: bool = False
    minute: int = 0
    audience: list[str] = field(default_factory=list)
    research_source_id: str = ""
    registered: set[str] = field(default_factory=set)
    requested_unlocks: list[str] = field(default_factory=list)
    labels: dict[str, str] = field(default_factory=dict)


if TYPE_CHECKING:
    from .events import EventService
    from .targets import TargetResolver
    from .view.compiler import AgentViewCompiler


@dataclass(eq=False, repr=False)
class StoryService(PlatformService):
    """Evidence-grounded Story beat service."""

    events: EventService
    targets: TargetResolver
    view: AgentViewCompiler

    def submit_story_beat(
        self,
        actor_id: str,
        proposal: dict[str, Any],
        *,
        source_event_ids: list[int] | None = None,
        origin_role: str | None = None,
        task_type: str = "",
    ) -> dict[str, Any]:
        """Activate one configured story beat after Platform checks its evidence.

        Read the evidence and chapter state under the same write transaction
        that commits the activation, audience effects, and follow-up wakes.
        """

        with self.store.transaction():
            evolution = self.store.repositories.metadata.get("evolution", {}) or {}
            identity = str(actor_id)
            if ((origin_role is not None and origin_role != identity)
                    or not role_has_workflow(evolution, identity, "narrative")
                    or "propose_story_beat" not in role_tools(evolution, identity, task_type)):
                return record_rejected_intent(self.store, str(uuid4()), actor_id, "propose_story_beat", proposal, {
                    "status": "rejected", "failed_check": "story_authority",
                    "message": "This narrative role and task are not authorized to propose a story beat.",
                    "retryable": False,
                })
            self.expire_story_beats(self.store.repositories.metadata.world_minute())
            submission = self._open_submission(identity, proposal, source_event_ids)
            if source_event_ids and submission.source_event is None:
                return self._reject(submission, "source_event", "The selected source event does not exist.", True)
            for gate in (
                self._choose_beat,
                self._check_beat_state,
                self._check_emergent_evidence,
                self._check_research_source_evidence,
                self._check_beat_triggers,
                self._resolve_audience,
                self._resolve_research_source,
                self._resolve_followups,
                self._check_followups_executable,
                self._check_duplicate_continuation,
            ):
                verdict = gate(submission)
                if verdict is not None:
                    return verdict
            return self._commit_beat(submission)

    # ----------------------------------------------------------------- intake

    def _open_submission(self, actor_id: str, proposal: dict[str, Any], source_event_ids: list[int] | None) -> _Submission:
        intent_id = str(uuid4())
        proposal = dict(proposal or {})
        for key in _PROPOSAL_TEXT_FIELDS:
            if key in proposal and isinstance(proposal[key], str):
                proposal[key] = _visible_label(proposal[key])
        if isinstance(proposal.get("audience"), list):
            proposal["audience"] = [_visible_label(item) for item in proposal["audience"]]
        if isinstance(proposal.get("unlock_choices"), list):
            proposal["unlock_choices"] = [_visible_label(item) for item in proposal["unlock_choices"]]
        story_root = self.store.repositories.metadata.get("story", {}) or {}
        story_root = story_root.get("story", story_root) if isinstance(story_root, dict) else {}
        beats = list(story_root.get("beats", []) or []) if isinstance(story_root, dict) else []
        state = dict(self.store.repositories.metadata.get("story_state", {}) or {})
        recent = self.store.repositories.events.recent_events(limit=500)
        bound_sources = self.store.repositories.events.events_by_ids([int(item) for item in (source_event_ids or []) if int(item) > 0])
        ignored = workflow_actor_ids(
            self.store.repositories.metadata.get("evolution", {}) or {},
            "planning", "structure", "narrative",
        )
        source_event = next(reversed(bound_sources), None) if source_event_ids is not None else select_story_source(
            recent[:80], story_root, ignored_actor_ids=ignored,
        )
        observed_events = {str(item.get("event_type", "")) for item in recent[:80]}
        observed_events.update(story_evidence_event_types(source_event))
        observed_facts = self.store.repositories.memory.fact_keys()
        scoped_beats = eligible_story_beats(
            beats,
            state,
            source_event_type=story_evidence_event_types(source_event),
            observed_events=observed_events,
            observed_facts=observed_facts,
            world_minute=self.store.repositories.metadata.world_minute(),
        )
        return _Submission(
            intent_id, actor_id, proposal, story_root, beats, state, recent,
            source_event, observed_events, observed_facts, scoped_beats,
        )

    def expire_story_beats(self, minute: int) -> None:
        """Close or expire a beat whose configured lifetime has elapsed.

        Global beats have no audience follow-up, so without a lifetime they
        stay ``active`` forever and block the same configured beat from being
        used again.  A one-shot beat becomes ``completed``; a repeatable beat
        becomes ``expired`` and can be activated by a later validated event.
        """

        metadata = self.store.repositories.metadata
        story_root = metadata.get("story", {}) or {}
        story_root = story_root.get("story", story_root)
        timed_beats = {
            str(item["id"]): item
            for item in (story_root.get("beats") or [])
            if isinstance(item, dict) and item.get("id") and item.get("ttl_minutes")
        }
        if not timed_beats:
            return
        state = dict(metadata.get("story_state", {}) or {})
        changed = False
        for beat_id, definition in timed_beats.items():
            entry = state.get(beat_id)
            if not isinstance(entry, dict) or entry.get("status") != "active":
                continue
            status = story_beat_status(definition, entry, minute)
            if status == "active":
                continue
            entry = dict(entry)
            entry["status"] = status
            entry["completed_minute"] = int(minute)
            state[beat_id] = entry
            self.store.repositories.memory.update_role_memory_status(
                str(entry.get("actor_id") or "story"), beat_id=beat_id, status=entry["status"], world_minute=minute,
            )
            changed = True
        if changed:
            metadata.set("story_state", state)

    def block_failed_followups(
        self,
        actor_id: str,
        behavior_id: str,
        minute: int,
        source_event_id: int,
        result: str,
    ) -> None:
        """Stop a failed story goal from forcing the same action forever.

        A failed institution settlement or other follow-up is evidence that the
        current continuation is blocked.  Close that branch as blocked, clear
        its copied goal, and wake Story with the real failure so it can choose
        a different executable continuation.  This is generic lifecycle logic;
        the world package still decides what the replacement is.
        """

        try:
            state = dict(self.store.repositories.metadata.get("story_state", {}) or {})
            agent = self.store.repositories.entities.get_agent(actor_id)
        except (KeyError, TypeError):
            return
        story_root = self.store.repositories.metadata.get("story", {}) or {}
        story_root = story_root.get("story", story_root) if isinstance(story_root, dict) else {}
        definitions = self.store.repositories.entities.behavior_catalog()
        beats = {str(item.get("id")): item for item in (story_root.get("beats", []) or []) if isinstance(item, dict)}
        beats.update({str(item.get("id")): item for item in (state.get("emergent_beats", []) or []) if isinstance(item, dict) and item.get("id")})

        def matches(declaration: Any) -> bool:
            key = "".join(char for char in str(declaration or "").casefold() if char.isalnum())
            if not key:
                return False
            if str(declaration) in definitions:
                return str(declaration) == str(behavior_id)
            definition = definitions.get(str(behavior_id), {})
            candidates = {str(behavior_id)} | {
                str(definition.get(field) or "")
                for field in ("agent_label", "summary", "description")
            }
            return any(key == "".join(char for char in candidate.casefold() if char.isalnum()) for candidate in candidates if candidate)

        changed = False
        cleared_goals: set[str] = set()
        for beat_id, entry in list(state.items()):
            if beat_id == "emergent_beats" or not isinstance(entry, dict) or entry.get("status") != "active":
                continue
            audience = {str(item) for item in (entry.get("audience", []) or [])}
            if str(actor_id) not in audience:
                continue
            beat = beats.get(str(beat_id), {})
            followups = entry.get("followup_behaviors", beat.get("followup_behaviors"))
            if str(beat_id).startswith("emergent:") and not followups:
                continue
            if followups is not None and not any(matches(item) for item in (followups if isinstance(followups, list) else [followups])):
                continue
            entry = dict(entry)
            entry.update({"status": "blocked", "blocked_minute": int(minute), "blocked_by_behavior": str(behavior_id), "blocked_result": str(result)})
            state[beat_id] = entry
            self.store.repositories.memory.update_role_memory_status(
                str(entry.get("actor_id") or "story"),
                beat_id=str(beat_id),
                status="blocked",
                world_minute=minute,
                behavior_id=behavior_id,
            )
            changed = True
            goal_hint = str(beat.get("goal_hint") or "").strip()
            if goal_hint:
                cleared_goals.add(goal_hint)
            self.events.append("story.beat.blocked", actor_id, minute, {"beat_id": beat_id, "behavior_id": behavior_id, "result": result})
        if not changed:
            return
        if cleared_goals:
            agent["story_goals"] = [item for item in (agent.get("story_goals", []) or []) if str(item) not in cleared_goals]
            self.store.repositories.entities.update_agent(actor_id, agent)
        self.store.repositories.metadata.set("story_state", state)
        self.events.wake(source_event_id, "behavior.failed", actor_id, minute, wake="story_source")

    def complete_followups(
        self, actor_id: str, behavior_id: str, minute: int, behavior_event_id: int | None = None, result: str = "",
    ) -> None:
        """Close active audience beats after a matching follow-up behavior.

        Beats are one-shot narrative threads.  When a beat declares
        ``followup_behaviors``, only those behaviors close it, so a chapter
        stays open until its dramatically relevant action happens.  Beats
        without a declared followup keep the legacy close-on-any-behavior
        rule.  Either way the story catalog cannot fill with stale threads
        and Story gets a verifiable close-out.
        """

        try:
            state = dict(self.store.repositories.metadata.get("story_state", {}) or {})
        except Exception:
            return
        story_root = self.store.repositories.metadata.get("story", {}) or {}
        story_root = story_root.get("story", story_root) if isinstance(story_root, dict) else {}
        package_beats = {str(item.get("id")): item for item in (story_root.get("beats", []) or []) if isinstance(item, dict)}
        for item in state.get("emergent_beats", []) or []:
            if isinstance(item, dict) and item.get("id"):
                package_beats.setdefault(str(item["id"]), item)
        definitions = self.store.repositories.entities.behavior_catalog()

        def declared_followups(beat_id: str) -> list[str] | None:
            beat = package_beats.get(str(beat_id))
            raw = state[beat_id].get("followup_behaviors", (beat or {}).get("followup_behaviors"))
            if raw is None:
                # Emergent Story beats are open chapters.  An unrelated
                # maintenance action must not close the chapter before its
                # grounded goal is attempted. Configured package beats keep
                # the historical close-on-any-behavior behavior when they do
                # not declare a follow-up.
                if str(beat_id).startswith("emergent:"):
                    return None
                return None
            return [str(item) for item in (raw if isinstance(raw, list) else [raw])]

        def behavior_matches(behavior_id: str, declaration: str) -> bool:
            key = "".join(char for char in str(declaration or "").casefold() if char.isalnum())
            if not key:
                return False
            if str(declaration) in definitions:
                return str(declaration) == str(behavior_id)
            candidates = {str(behavior_id)}
            definition = definitions.get(str(behavior_id), {})
            candidates.update(str(definition.get(field) or "") for field in ("agent_label", "summary", "description"))
            return any(key == "".join(char for char in str(candidate).casefold() if char.isalnum()) for candidate in candidates if candidate)

        changed = False
        for beat_id, entry in list(state.items()):
            if beat_id == "emergent_beats" or not isinstance(entry, dict):
                continue
            if entry.get("status") != "active":
                continue
            audience = [str(item) for item in (entry.get("audience", []) or [])]
            try:
                agent_name = str(self.store.repositories.entities.get_agent(actor_id).get("name", actor_id))
            except KeyError:
                agent_name = str(actor_id)
            if str(actor_id) not in audience and agent_name not in audience:
                continue
            followups = declared_followups(beat_id)
            if str(beat_id).startswith("emergent:") and followups is None:
                continue
            if followups and not any(behavior_matches(behavior_id, item) for item in followups):
                continue
            entry = dict(entry)
            entry["status"] = "completed"
            entry["completed_minute"] = int(minute)
            entry["completed_by_behavior"] = str(behavior_id)
            state[beat_id] = entry
            self.store.repositories.memory.update_role_memory_status(
                str(entry.get("actor_id") or "story"),
                beat_id=str(beat_id),
                status="completed",
                world_minute=minute,
                behavior_id=behavior_id,
            )
            changed = True
            self.events.publish("story.beat.completed", actor_id, minute, {
                "beat_id": beat_id, "behavior_id": behavior_id,
                "chapter_title": package_beats.get(str(beat_id), {}).get("agent_label") or entry.get("summary", ""),
                "behavior_label": definitions.get(behavior_id, {}).get("agent_label", behavior_id),
                "behavior_event_id": behavior_event_id, "result": result,
            }, wake="configured")
        if changed:
            self.store.repositories.metadata.set("story_state", state)

    def _reject(self, submission: _Submission, failed_check: str, message: str, retryable: bool, **extra: Any) -> dict[str, Any]:
        return record_rejected_intent(
            self.store,
            submission.intent_id,
            submission.actor_id,
            "propose_story_beat",
            submission.proposal,
            {"status": "rejected", "message": message, "failed_check": failed_check, "retryable": retryable, **extra},
        )

    # ------------------------------------------------------------- beat choice

    def _choose_beat(self, submission: _Submission) -> dict[str, Any] | None:
        proposal = submission.proposal
        choice = str(proposal.get("beat", "")).strip()
        key = _fold(choice)
        all_matches = [beat for beat in submission.beats if isinstance(beat, dict) and key == _beat_key(beat)]
        matches = [beat for beat in submission.scoped_beats if isinstance(beat, dict) and key == _beat_key(beat)]
        emergent_summary = str(proposal.get("summary") or proposal.get("fact") or "").strip()
        if not matches and not all_matches and not submission.scoped_beats and emergent_summary:
            if len(emergent_summary) < 8 or len(emergent_summary) > 500:
                return self._reject(submission, "story_summary", "An emergent story beat summary must be 8 to 500 characters.", True)
            proposal.setdefault("summary", emergent_summary)
            matches = [self._emergent_beat(proposal, choice, emergent_summary)]
            submission.emergent = True
        if len(matches) != 1:
            return self._reject(
                submission, "story_beat_choice", "Choose one exact configured story beat from the current story view.", True,
                available_choices=[str(beat.get("agent_label") or beat.get("summary") or beat.get("id", "")) for beat in submission.scoped_beats if isinstance(beat, dict)],
            )
        submission.beat = matches[0]
        submission.beat_id = str(submission.beat.get("id", ""))
        return None

    @staticmethod
    def _emergent_beat(proposal: dict[str, Any], choice: str, summary: str) -> dict[str, Any]:
        beat = {
            "id": f"emergent:{uuid4().hex[:12]}",
            "agent_label": choice or summary[:80],
            "summary": summary,
            "audience": list(proposal.get("audience", []) or []),
            "fact": str(proposal.get("fact", "")).strip(),
            "goal_hint": str(proposal.get("goal_hint", "")).strip(),
            "research_source": str(proposal.get("research_source", "")).strip(),
            "unlock_choices": list(proposal.get("unlock_choices", []) or []),
            "public_event": "story.emergent_beat",
        }
        return beat

    def _check_beat_state(self, submission: _Submission) -> dict[str, Any] | None:
        current = submission.state.get(submission.beat_id) if isinstance(submission.state.get(submission.beat_id), dict) else {}
        if current.get("status") in {"active", "completed"}:
            return self._reject(submission, "story_beat_state", "This story beat is already active or completed.", False)
        if submission.emergent and submission.source_event is None:
            return self._reject(submission, "story_evidence", "An emergent beat needs a recent discovery, research, recovery, or relationship result.", True)
        return None

    # ---------------------------------------------------------- evidence gates

    def _check_emergent_evidence(self, submission: _Submission) -> dict[str, Any] | None:
        """An emergent beat may interpret a validated result, never invent one."""

        source_event = submission.source_event
        if not (submission.emergent and source_event):
            return None
        beat = submission.beat
        prior_emergent = list(submission.state.get("emergent_beats", []) or [])
        if (
            any(item.get("source_event_id") == source_event["event_id"] for item in prior_emergent if isinstance(item, dict))
            or self.store.repositories.events.has_emergent_story_activation(source_event["event_id"])
        ):
            return {"status": "wait", "reason": "This validated result already has an active emergent story beat; wait for a new discovery or relationship result."}
        beat["source_event_id"] = int(source_event.get("event_id"))
        beat["source_event_type"] = str(source_event.get("event_type") or "validated.result")
        beat["source_event_source_id"] = _source_identity(source_event)
        beat["source_event_stage_id"] = str(source_event.get("stage_id") or "")
        # A new event does not automatically make a new story beat useful.
        # Repeated water-safety or pact-stability outcomes often arrive as
        # separate validated events but carry the same fact. Keep one durable
        # narrative thread until the fact itself changes; the source event
        # remains in the audit log for causal analysis.
        candidate_signature = _signature(beat.get("fact") or beat.get("summary"))
        if len(candidate_signature) >= 16 and any(
            _signature(item.get("fact") or item.get("summary")) == candidate_signature
            for item in prior_emergent
            if isinstance(item, dict)
        ):
            return {"status": "wait", "reason": "A materially identical validated result already has a story beat; wait for new evidence or a changed result."}
        return self._check_narrative_claims(submission, source_event)

    def _check_narrative_claims(self, submission: _Submission, source_event: dict[str, Any]) -> dict[str, Any] | None:
        """Keep numbers and later actions out of story state unless the source chain has them."""

        proposal = submission.proposal
        narrative = " ".join(str(proposal.get(key, "")) for key in ("summary", "fact", "goal_hint"))
        source_text = " ".join(
            str(source_event.get(key, ""))
            for key in ("event_type", "summary", "fact", "result", "actor_id", "location")
        )
        unsupported = sorted(set(_NUMBER.findall(narrative)) - set(_NUMBER.findall(source_text)))
        if unsupported:
            return self._reject(
                submission, "story_unverified_numeric_detail",
                f"The validated source event does not support these numbers: {', '.join(unsupported)}. "
                "Remove them from the narrative or wait for a confirming observation.",
                True,
            )
        # An emergent beat may not silently invent a later delivery, public
        # reading, gathering, or movement: those claims need a matching event
        # in the same chain.
        claim_guard = submission.story_root.get("narrative_claim_guard", {}) or {}
        guarded_sources = claim_guard.get("source_event_types") or []
        action_claims = tuple(str(item).casefold() for item in (claim_guard.get("terms") or []))
        guarded_text = narrative
        if guarded_sources:
            if source_event.get("event_type") not in guarded_sources:
                return None
            guarded_text += f" {proposal.get('title', '')} {proposal.get('agent_label', '')}"
        if any(term in guarded_text.casefold() for term in action_claims) and self._claim_followup(submission, source_event, claim_guard) is None:
            return self._reject(
                submission, "story_unverified_action_claim",
                "This emergent beat claims a later delivery, meeting, reading, or movement that is not present in a validated follow-up event. State only the source fact or wait until the action occurs.",
                True,
            )
        return None

    def _claim_followup(self, submission: _Submission, source_event: dict[str, Any], claim_guard: dict[str, Any]) -> dict[str, Any] | None:
        source_actor = str(source_event.get("actor_id") or "")
        source_event_id = int(source_event.get("event_id", 0) or 0)
        followup_event_types = {str(item) for item in (claim_guard.get("followup_event_types") or [])}
        followup_behavior_tags = {str(item) for item in (claim_guard.get("followup_behavior_tags") or [])}
        behaviors = self.store.repositories.entities.behavior_catalog()

        def supports_claim(item: dict[str, Any]) -> bool:
            if str(item.get("event_type", "")) in followup_event_types:
                return True
            if str(item.get("event_type", "")) != "behavior.completed":
                return False
            behavior = behaviors.get(str(item.get("behavior_id", "")), {})
            tags = {
                str(value)
                for key in ("tags", "goal_tags", "drive_tags")
                for value in (behavior.get(key) or [])
            }
            return bool(tags & followup_behavior_tags)

        return next(
            (
                item for item in submission.recent
                if int(item.get("event_id", 0) or 0) > source_event_id
                and str(item.get("actor_id") or "") == source_actor
                and supports_claim(item)
            ),
            None,
        )

    def _check_research_source_evidence(self, submission: _Submission) -> dict[str, Any] | None:
        requested_research_source = str(submission.proposal.get("research_source") or "").strip()
        source_event = submission.source_event
        if not (requested_research_source and source_event):
            return None
        requested_source_id = str(self.targets.canonical_id(requested_research_source) or "")
        if not requested_source_id or not self.store.repositories.memory.research_discoveries(requested_source_id):
            return self._reject_research_source(submission)
        source_event_id = str(source_event.get("source_id") or "")
        source_event_type = str(source_event.get("event_type") or "")
        # A research result already names the source that produced it. Story
        # may assign a source for a non-research event, but it may not retell
        # one research result as if it came from another object. This is a
        # causal check, not a vocabulary check.
        if source_event_type == "research.completed" and (not source_event_id or requested_source_id != source_event_id):
            return self._reject(
                submission, "story_research_source_evidence",
                "The assigned research source must match the source named by the validated research result.",
                True,
            )
        return None

    def _reject_research_source(self, submission: _Submission) -> dict[str, Any]:
        return self._reject(
            submission, "story_research_source",
            "research_source must be an exact visible configured source with research stages.",
            True,
        )

    def _check_beat_triggers(self, submission: _Submission) -> dict[str, Any] | None:
        beat = submission.beat
        trigger_events = {str(item) for item in (beat.get("trigger_events", []) or [])}
        if trigger_events and not trigger_events & submission.observed_events:
            return self._reject(submission, "story_trigger", "The configured story beat has no observed trigger event yet.", True)
        required_facts = {str(item) for item in (beat.get("trigger_facts", []) or [])}
        if required_facts and not required_facts <= submission.observed_facts:
            return self._reject(
                submission, "story_facts", "The configured story beat is missing one or more required facts.", True,
                missing_facts=sorted(required_facts - submission.observed_facts),
            )
        return None

    # ----------------------------------------------------- audience and unlocks

    def _resolve_audience(self, submission: _Submission) -> dict[str, Any] | None:
        beat = submission.beat
        submission.minute = int(self.store.repositories.metadata.get("world_minute", 0))
        raw_audience = [str(item) for item in (beat.get("audience", []) or [])]
        resolved_audience: list[str] = []
        for value in raw_audience[:8]:
            canonical = self.targets.canonical_id(value)
            if canonical and self.store.repositories.entities.agent_exists(canonical):
                resolved_audience.append(canonical)
        if raw_audience and not resolved_audience:
            return self._reject(submission, "story_audience", "An emergent beat needs at least one exact visible character audience.", True)
        submission.audience = resolved_audience
        if submission.emergent:
            beat["audience"] = list(submission.audience)
        return None

    def _resolve_research_source(self, submission: _Submission) -> dict[str, Any] | None:
        beat = submission.beat
        requested_source = str(submission.proposal.get("research_source") or beat.get("research_source") or "").strip()
        if not requested_source:
            return None
        research_source_id = str(self.targets.canonical_id(requested_source) or "")
        if not research_source_id or not self.store.repositories.memory.research_discoveries(research_source_id):
            return self._reject_research_source(submission)
        submission.research_source_id = research_source_id
        beat["research_source_id"] = research_source_id
        return None

    def _resolve_followups(self, submission: _Submission) -> dict[str, Any] | None:
        beat = submission.beat
        definitions = self.store.repositories.entities.get_definitions("bt_def")
        submission.registered = {item["id"] for item in definitions}
        submission.labels = {_fold(item.get("agent_label") or item.get("summary") or item.get("id", "")): str(item.get("id")) for item in definitions}
        labels = submission.labels
        submission.requested_unlocks = [str(value) for value in (beat.get("unlock_choices", []) or [])]
        unresolved_unlocks = [value for value in submission.requested_unlocks if _fold(value) not in labels]
        if unresolved_unlocks:
            return self._reject(
                submission, "story_followup_choice",
                "Every follow-up must be an exact visible behavior already registered in the audience catalog.",
                True,
                invalid_choices=unresolved_unlocks,
            )
        configured_ids = [str(value) for value in (beat.get("unlock_behavior_ids") or [])]
        unknown_ids = [value for value in configured_ids if value not in submission.registered]
        if unknown_ids:
            return self._reject(
                submission, "story_followup_choice", "A configured unlock references an unknown behavior.", True,
                invalid_choices=unknown_ids,
            )
        selected = [labels[_fold(value)] for value in submission.requested_unlocks]
        beat["unlock_behavior_ids"] = list(dict.fromkeys(configured_ids + selected))
        if submission.emergent and selected:
            beat["followup_behaviors"] = selected
        return None

    def _check_followups_executable(self, submission: _Submission) -> dict[str, Any] | None:
        """A continuation is useful only when a named audience member can start it now.

        Checking the same executable catalog exposed to NPC decisions prevents
        a Story beat from assigning research, crafting, or institution work to
        a character who has no such behavior or lacks its prerequisites.
        """

        beat, audience = submission.beat, submission.audience
        if not (submission.emergent and audience and beat.get("unlock_behavior_ids")):
            return None
        unavailable_followups: list[dict[str, Any]] = []
        for behavior_id in beat["unlock_behavior_ids"]:
            executable_for = []
            for audience_id in audience:
                candidate = self.view.build_decision_view(audience_id, role="agent_decision", include_diagnostics=True)
                if any(str(item.get("ref")) == f"behavior:{behavior_id}" for item in candidate.get("executable_behaviors", [])):
                    executable_for.append(audience_id)
            if not executable_for:
                unavailable_followups.append({
                    "behavior": next((str(value) for value in submission.requested_unlocks if submission.labels.get(_fold(value)) == behavior_id), behavior_id),
                    "audience": list(audience),
                })
        if unavailable_followups:
            return self._reject(
                submission, "story_followup_executable",
                "Every story follow-up must be executable by at least one audience member now.",
                True,
                unavailable_followups=unavailable_followups,
            )
        return None

    def _check_duplicate_continuation(self, submission: _Submission) -> dict[str, Any] | None:
        source_event, beat = submission.source_event, submission.beat
        if not (submission.emergent and source_event):
            return None
        candidate_followup_values = tuple(sorted(str(item) for item in (beat.get("unlock_behavior_ids") or [])))
        candidate_followups = candidate_followup_values or _NO_FOLLOWUP
        candidate_content = "" if candidate_followup_values else _narrative_signature(
            " ".join(str(beat.get(key) or "") for key in ("summary", "fact", "goal_hint"))
        )
        source_type = str(source_event.get("event_type") or "")
        source_id = _source_identity(source_event)
        stage_id = str(source_event.get("stage_id") or "")
        audience_key = tuple(sorted(str(item) for item in submission.audience))
        summary_signature = _signature(beat.get("summary"))
        for prior in submission.state.get("emergent_beats", []) or []:
            if not isinstance(prior, dict):
                continue
            prior_audience = tuple(sorted(str(item) for item in (prior.get("audience") or [])))
            if prior_audience != audience_key:
                continue
            if len(summary_signature) >= 16 and _signature(prior.get("summary")) == summary_signature:
                return {"status": "wait", "reason": "A materially identical chapter already reached this audience; wait for new evidence."}
            if (
                str(prior.get("source_event_type") or "") == source_type
                and str(prior.get("source_event_source_id") or "") == source_id
                and str(prior.get("source_event_stage_id") or "") == stage_id
                and (tuple(sorted(str(item) for item in (prior.get("unlock_behavior_ids") or []))) or _NO_FOLLOWUP) == candidate_followups
                and (candidate_followup_values or _narrative_signature(" ".join(str(prior.get(key) or "") for key in ("summary", "fact", "goal_hint"))) == candidate_content)
            ):
                return {"status": "wait", "reason": "This validated result already has the same audience and continuation; wait for a different outcome, stage, or executable follow-up."}
        return None

    # ------------------------------------------------------------------ commit

    def _commit_beat(self, submission: _Submission) -> dict[str, Any]:
        beat, beat_id, proposal, state = submission.beat, submission.beat_id, submission.proposal, submission.state
        actor_id, minute, audience = submission.actor_id, submission.minute, submission.audience
        source_event = submission.source_event or {}
        metadata = self.store.repositories.metadata
        direction = metadata.get("season_plan", {}) or {}
        if direction.get("status") != "active":
            direction = metadata.get("last_completed_season_plan", {}) or {}
        thread = {}
        if direction.get("plan_id"):
            thread = {
                "direction_id": str(direction["plan_id"]),
                "direction_status": str(direction.get("status") or ""),
            }
        with self.store.transaction():
            self.store.repositories.evolution.create_intent(submission.intent_id, actor_id, "propose_story_beat", proposal, minute)
            state[beat_id] = {
                "status": "active",
                "started_minute": minute,
                "actor_id": actor_id,
                "audience": list(audience),
                "followup_behaviors": beat.get("followup_behaviors"),
                # Persist the Story Agent's public continuation so a later
                # God review can consume the same grounded thread without
                # reading private memory or reconstructing lost prose.
                "summary": str(beat.get("summary") or ""),
                "fact": str(beat.get("fact") or proposal.get("fact") or ""),
                "goal_hint": str(beat.get("goal_hint") or proposal.get("goal_hint") or ""),
            }
            if submission.research_source_id:
                state[beat_id]["research_source_id"] = submission.research_source_id
            if submission.emergent:
                emergent_beats = list(state.get("emergent_beats", []) or [])
                emergent_beats.append({key: value for key, value in beat.items() if key != "unlock_choices"})
                state["emergent_beats"] = emergent_beats[-64:]
            if thread:
                state[beat_id].update(thread)
            self.store.repositories.metadata.set("story_state", state)
            for audience_id in audience:
                self._grant_to_audience_member(submission, audience_id)
            event_id = self.events.publish("story.beat.activated", actor_id, minute, {
                "beat_id": beat_id,
                **thread,
                **({"source_event_id": source_event["event_id"], "source_event_type": source_event["event_type"]}
                   if source_event else {}),
                "title": str(beat.get("agent_label") or beat.get("summary") or beat_id),
                "summary": beat.get("summary", ""),
                "fact": beat.get("fact") or proposal.get("fact") or "",
                "goal_hint": beat.get("goal_hint") or proposal.get("goal_hint") or "",
                "audience": audience,
                "research_source_id": submission.research_source_id,
                "public_event": beat.get("public_event"),
                "reason": proposal.get("reason", ""),
            }, wake="configured")
            self.store.repositories.memory.remember_role(submission.actor_id, "story_thread", {
                "summary": str(beat.get("summary") or beat.get("fact") or ""),
                "beat_id": beat_id,
                "goal_hint": str(beat.get("goal_hint") or proposal.get("goal_hint") or ""),
                "audience": list(audience),
                "source_event_type": str((source_event or {}).get("event_type") or ""),
                "status": "active",
            }, memory_key=f"{submission.actor_id}:beat:{beat_id}:{source_event.get('event_id') if isinstance(source_event, dict) else event_id}", source_event_id=int((source_event or {}).get("event_id") or event_id))
            self.store.repositories.evolution.finish_intent(submission.intent_id, "accepted", {"status": "accepted", "intent_id": submission.intent_id, "beat": beat.get("agent_label") or beat_id, "event_id": event_id, "activated": True})
        return {"status": "accepted", "intent_id": submission.intent_id, "beat": beat.get("agent_label") or beat_id, "event_id": event_id, "activated": True}

    def _grant_to_audience_member(self, submission: _Submission, audience_id: str) -> None:
        """Give one audience member the goal, unlocked behaviors, research target and story fact."""

        beat, beat_id, proposal = submission.beat, submission.beat_id, submission.proposal
        try:
            target = self.store.repositories.entities.get_agent(audience_id)
        except KeyError:
            return
        goal_hint = str(beat.get("goal_hint") or proposal.get("goal_hint") or "").strip()
        if goal_hint:
            goals = list(target.get("story_goals", []) or [])
            if goal_hint not in goals:
                goals.append(goal_hint)
            target["story_goals"] = goals[-8:]
        for behavior_id in beat.get("unlock_behavior_ids", []) or []:
            behavior_id = str(behavior_id)
            if behavior_id in submission.registered:
                unlocked = list(target.get("unlocked_bt_ids", []) or [])
                if behavior_id not in unlocked and behavior_id not in (target.get("initial_bt_ids", []) or []):
                    unlocked.append(behavior_id)
                target["unlocked_bt_ids"] = trim_unlocked_behaviors(
                    {**target, "unlocked_bt_ids": unlocked},
                    unlocked_behavior_limit(self.store.repositories.metadata.get("rules", {}) or {}),
                )
        if submission.research_source_id:
            targets = list(target.get("research_targets", []) or [])
            if submission.research_source_id not in targets:
                targets.append(submission.research_source_id)
            target["research_targets"] = targets[-16:]
        fact = str(beat.get("fact") or proposal.get("fact") or "").strip()
        if not fact and not submission.emergent:
            # Behavior entry conditions may depend on the public
            # ``story:<beat_id>`` key.  A configured beat must grant it even
            # when the model supplies no separate fact text.
            fact = str(beat.get("summary") or beat.get("agent_label") or "").strip()
        if fact:
            self.store.repositories.memory.merge_knowledge_fact(target["id"], f"story:{beat_id}", {"fact": fact, "source_type": "story", "source_id": beat_id, "confidence": 0.9, "observed_at": submission.minute})
        self.store.repositories.entities.update_agent(target["id"], target)

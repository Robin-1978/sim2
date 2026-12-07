"""Evidence-driven Director reviews and independent observation of their outcomes."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from math import isfinite
from typing import Any, Callable

from ...agents.context.agenda import EVENT_FIELDS, director_briefing, project_event, public_evidence, receipt_links
from ...agents.prompts.agenda import SYSTEM
from ...world.evolution.observation import observation_receipts, observed_completion, validate_observation_stage
from ...world.agent_tools import AGENDA_HISTORY_TOOL, AGENDA_SUBMIT_TOOL
from ...world.evolution.model_task import ModelTask
from ...world.evolution.agent_roles import agenda_followup, role_tools, workflow_profile
from ...world.evolution.agenda_progress import observation_progress
from ...world.lifecycle import BUSY_STATUSES, is_inactive
from ...world.agent_policies import objective_contract
from ...infra.models.request_budget import model_request_available


ACTIVE = {"observing", "waiting_god", "waiting_world"}
OUTCOME_KINDS = ("payment", "execution", "other")


class AgendaReview:
    def __init__(self, host: Any):
        self.host = host
        self.store = host.store
        self.repo = self.store.repositories
        self.events = host._services["events"]

    def state(self) -> dict:
        return self.repo.metadata.get("director_agenda", {}) or {}

    def _save(self, state: dict) -> None:
        self.repo.metadata.set("director_agenda", state)

    def advance(self, minute: int, config: dict) -> dict:
        state = self.state()
        latest = self.repo.events.latest_event_id(minute)
        binding = self._followup("intervention")
        if (state and state.get("advanced_event") == latest and minute < state.get("next_expiry", 0)
                and state.get("intervention_binding") == binding):
            return state
        with self.store.transaction():
            state = self.state()
            issues = state.setdefault("issues", {})
            # Visit each issue independently. An incomplete ordered match is
            # cheap to replay and retains its original evidence boundary.
            for issue in issues.values():
                if issue["status"] not in ACTIVE:
                    continue
                first_progress = not issue.get("progress")
                updated_observations = []
                milestone_reached = False
                for index, observation in enumerate(issue["observations"]):
                    key = str(index)
                    boundary = min(minute, issue["expires"])
                    cursor = issue.get("observation_cursors", {}).get(key, issue["cursor"])
                    previous = issue.get("progress", {}).get(key, {})
                    progress = observation_progress(self.repo.events, observation, cursor, boundary, previous)
                    if progress and progress is not previous:
                        issue.setdefault("progress", {})[key] = progress
                        updated_observations.append(key)
                        milestone_reached |= (observation.get("phase") == "progress"
                                              and bool(progress.get("complete")) and not previous.get("complete"))
                    candidates = issue.get("candidates", {})
                    if key in candidates or observation.get("phase") == "progress":
                        continue
                    origin = max(cursor, issue.get("dismissed_through", {}).get(key, 0))
                    ids = observed_completion(progress, observation) if origin == cursor else None
                    if ids is None and progress.get("complete"):
                        ids, finished = observation_receipts(
                            self.repo.events, observation, {"event_id": origin}, through_minute=boundary, public_only=True,
                        )
                        if not finished:
                            ids = None
                    if ids:
                        receipt, = self.repo.events.events_by_ids(ids[-1:])
                        result = receipt.get("summary") or receipt.get("fact") or receipt.get("result") or receipt["event_type"]
                        candidate = {"label": observation["label"], "receipt_ids": ids, "fact": str(result)[:260]}
                        issue.setdefault("candidates", {})[key] = candidate
                        issue["version"] += 1
                if updated_observations:
                    issue["version"] += 1
                    self._advance_intervention(issue, issues, updated_observations, minute)
                    if first_progress or milestone_reached:
                        self._publish(issue, "progress", minute, narrate=milestone_reached)
                grace = config["cadence_minutes"] if issue.get("candidates") else 0
                if minute >= issue["expires"] + grace:
                    expiry = ("pending_review" if issue.get("candidates") else "partial_progress" if issue.get("progress")
                              else "no_verified_result" if issue["observations"] else "no_observation")
                    issue.update(status="expired", expiry_reason=expiry, resolved_minute=minute, version=issue["version"] + 1)
                    self._publish(issue, "expired", minute, narrate=False)
                    self._cancel_chronicle(issue)
                    self._retire_intervention(issue, issues)
            self._queue_interventions(issues, minute)
            state["intervention_binding"] = binding
            state["advanced_event"] = latest
            state["next_expiry"] = min((x["expires"] + (config["cadence_minutes"] if x.get("candidates") else 0)
                                        for x in issues.values() if x["status"] in ACTIVE),
                                       default=minute + config["cadence_minutes"])
            self._save(state)
            return state

    def _resolve(self, issue: dict, candidate: dict, minute: int) -> None:
        issue.update(status="resolved", result=candidate["fact"], observed_condition=candidate["label"],
                     receipt_ids=candidate["receipt_ids"], resolved_minute=minute)
        self._publish(issue, "resolved", minute)

    def _publish(self, issue: dict, change: str, minute: int, *, narrate: bool = True) -> int:
        evidence = (sorted({key for row in issue.get("progress", {}).values() for key in row["receipt_ids"]})[-12:]
                    if change == "progress" else issue.get("receipt_ids") or issue["evidence_ids"])
        event_id = self.events.publish(f"director.issue.{change}", "director", minute, {
            "agenda_id": issue["id"], "question": issue["question"], "summary": issue["question"],
            "status": issue["status"], "result": issue.get("result"), "source_event_ids": evidence,
            "source_event_id": evidence[-1] if evidence else None, "location_id": issue.get("location_id"),
            "previous_agenda_event_id": issue.get("event_id"), "audience": [],
            "resolution_kind": issue.get("outcome_kind") if change == "resolved" else None,
            "progress": list(issue.get("progress", {}).values()) if change == "progress" else [],
        })
        issue["event_id"] = event_id
        if change in {"resolved", "expired", "closed", "merged"}:
            self._end_chapter(issue, minute)
        if narrate and evidence:
            self._queue_chronicle(event_id, minute)
        return event_id

    def _followup(self, phase: str) -> dict[str, str] | None:
        return agenda_followup(self.repo.metadata.get("evolution", {}) or {}, phase)

    def _queue_chronicle(self, event_id: int, minute: int) -> None:
        binding = self._followup("chronicle")
        if binding is None:
            return
        role, task = binding["role"], binding["task"]
        source, = self.repo.events.events_by_ids([event_id])
        issue_id = source["agenda_id"]
        self.repo.evolution.cancel_agenda_tasks(issue_id, "chronicle")
        self.repo.evolution.put_evolution_task(
            f"agenda:chronicle:{event_id}", role, role, task, minute, 0, status="ready",
            data={"source_event_id": event_id, "agenda_id": issue_id, "agenda_phase": "chronicle",
                  "agenda_priority": {"director.issue.resolved": 3, "director.issue.progress": 2}.get(source["event_type"], 1)},
        )

    def _cancel_chronicle(self, issue: dict) -> None:
        self.repo.evolution.cancel_agenda_tasks(issue["id"], "chronicle")

    def _retire_intervention(self, issue: dict, issues: dict) -> None:
        task = issue.get("task_id")
        if task and not any(x is not issue and x["status"] == "waiting_god" and x.get("task_id") == task
                            for x in issues.values()):
            self.repo.evolution.cancel_task(task)

    def _advance_intervention(self, issue: dict, issues: dict, updated: list[str], minute: int) -> None:
        progress = issue["progress"]
        ready_result = bool(issue.get("candidates")) and self._required_complete(issue)
        latest_ids = [progress[key]["last_id"] for key in updated]
        if issue["status"] == "waiting_god" and issue.get("task_id"):
            if ready_result:
                self._retire_intervention(issue, issues)
                issue.update(status="waiting_world", task_id=None,
                             god_result={"status": "superseded", "receipt_ids": latest_ids})
                return
            # Refresh the queued task in place at dispatch. Preserve its position
            # while fresh progress still leaves a required part of the question open.
            issue["god_pending_receipts"] = sorted({*issue.get("god_pending_receipts", []), *latest_ids})[-12:]
        review = (issue.get("god_result") or {}).get("assessment", {})
        if (issue["status"] == "waiting_world" and review.get("state") in {"blocked", "unclassified"}
                and not ready_result and minute >= review.get("review_minute", 0)
                and any(("wake_observation" not in review or str(review["wake_observation"]) == key)
                        and progress[key]["last_id"] > review.get("after_event_id", 0) for key in updated)):
            issue.update(status="waiting_god", task_id=None)

    @staticmethod
    def _required_complete(issue: dict) -> bool:
        return all(issue.get("progress", {}).get(str(index), {}).get("complete")
                   for index, stage in enumerate(issue["observations"]) if stage.get("required"))

    def _end_chapter(self, issue: dict, minute: int) -> None:
        state = self.repo.metadata.get("story_state", {}) or {}
        chapter = (state.get("agenda_chapters") or {}).get(issue["id"], {})
        beat_id = chapter.get("beat_id")
        if beat_id in state:
            status = "completed" if issue["status"] == "resolved" else "expired"
            state[beat_id].update(status=status, agenda_status=issue["status"], resolved_by_event_id=issue["event_id"])
            self.repo.metadata.set("story_state", state)
            self.store.repositories.memory.update_role_memory_status("story", beat_id=beat_id, status=status, world_minute=minute)

    def _queue_interventions(self, issues: dict, minute: int) -> None:
        binding = self._followup("intervention")
        for issue in issues.values():
            if issue["status"] != "waiting_god":
                continue
            if task_id := issue.get("task_id"):
                previous = self.repo.evolution.get_task(task_id)
                if binding and previous and (previous["role"], previous["task_type"]) == (binding["role"], binding["task"]):
                    continue
                self.repo.evolution.cancel_task(task_id)
                issue.update(task_id=None, version=issue["version"] + 1)
            if binding is None:
                issue["status"] = "observing"
        if binding is None:
            return
        role, task = binding["role"], binding["task"]
        limit = (self.repo.metadata.get("evolution", {}) or {})
        limit = limit.get("evolution", limit).get("limits", {}).get("max_ready_god_tasks", 1)
        queued = self.store.connection.execute(
            "SELECT count(*) FROM evolution_task WHERE role=? AND status IN ('ready','claimed','scheduled') "
            "AND task_id LIKE 'agenda:intervention:%'", (role,)
        ).fetchone()[0]
        waiting = sorted(
            (x for x in issues.values() if x["status"] == "waiting_god" and not x.get("task_id")),
            key=lambda x: (-(x["priority"] + (minute - x["created"]) // 480), x["created"], x["id"]),
        )
        for issue in waiting[:max(0, limit - queued)]:
            shared = next((x for x in issues.values() if x["id"] != issue["id"] and x.get("task_id")
                           and x["status"] == "waiting_god" and self._obstacle_key(x) == self._obstacle_key(issue)), None)
            task_id = shared["task_id"] if shared else f"agenda:intervention:{issue['id']}:{issue['version']}"
            issue["task_id"] = task_id
            if not shared:
                self.repo.evolution.put_evolution_task(
                    task_id, role, role, task, minute, 0, status="ready",
                    data={"agenda_id": issue["id"], "agenda_phase": "intervention", "source_event_id": issue["event_id"],
                          "agenda_priority": min(2, issue["priority"]),
                          "source_events": [{"event_id": key} for key in issue["evidence_ids"]]},
                )

    @staticmethod
    def _obstacle_key(issue: dict) -> tuple:
        return (tuple(issue["subjects"]), " ".join(issue.get("obstacle", "").casefold().split()))

    def _god_assessment(self, issue: dict, result: dict, minute: int) -> dict:
        assessment = result.get("assessment", {})
        state = assessment.get("state")
        baseline = {"after_event_id": self.repo.events.latest_event_id(minute), "review_minute": minute}
        if result["status"] == "accepted":
            return {"state": "intervened", **baseline}
        if state == "already_done":
            receipt_id = assessment.get("receipt_id")
            if (self._required_complete(issue) and any(receipt_id in row["receipt_ids"]
                    for row in issue.get("candidates", {}).values())):
                return {"state": state, "receipt_id": receipt_id, **baseline}
        if state == "existing_path":
            actor_id = self.host.targets.canonical_id(assessment.get("actor_id") or "")
            behavior = (assessment.get("behavior_id") or "").strip()
            try:
                actor = self.repo.entities.get_agent(actor_id) if actor_id else {}
            except KeyError:
                actor = {}
            actor_state = actor.get("initial_state") or {}
            if (actor and actor.get("role") != "player" and behavior and actor_state.get("status") not in BUSY_STATUSES
                    and not is_inactive(actor_state)):
                choices = self.host.view.build_decision_view(actor_id)["executable_behaviors"]
                available = next((row for row in choices if behavior in {
                    row["ref"].removeprefix("behavior:"), row.get("choice"), row.get("name")
                }), None)
                if available:
                    return {"state": state, "actor_id": actor_id,
                            "behavior_id": available["ref"].removeprefix("behavior:"), **baseline}
        if state == "blocked" and assessment.get("condition"):
            blocked = {"state": state, "condition": assessment["condition"], **baseline}
            wake = assessment.get("wake_observation")
            if type(wake) is int and 0 <= wake < len(issue["observations"]):
                blocked["wake_observation"] = wake
            return blocked
        return {"state": "unclassified", **baseline}

    def finish_intervention(self, task_id: str, result: dict) -> None:
        with self.store.transaction():
            state = self.state()
            minute = self.repo.metadata.world_minute()
            for issue in state.get("issues", {}).values():
                if issue.get("task_id") == task_id and issue["status"] == "waiting_god":
                    assessment = self._god_assessment(issue, result, minute)
                    issue.pop("god_pending_receipts", None)
                    issue.update(status="waiting_world", version=issue["version"] + 1, god_result={
                        **{key: result[key] for key in ("status", "reason", "event_id", "entity_id", "definition_id",
                                                      "bound_behavior_id") if key in result},
                        "assessment": assessment,
                    })
                    self.events.publish("director.issue.intervention", "director", minute, {
                        "agenda_id": issue["id"], "source_event_id": result.get("event_id"),
                        "status": issue["status"], "location_id": issue.get("location_id"),
                        "question": issue["question"], "result": assessment["state"],
                    })
            state["next_expiry"] = 0
            self._save(state)

    def commit_intervention(self, task_id: str, submit: Callable[[], dict]) -> dict:
        # Commit the proposal and its handoff together. A recovered claimed
        # task cannot create the same content a second time.
        with self.store.transaction():
            issues = self.state().get("issues", {})
            pending = [issue for issue in issues.values()
                       if issue.get("task_id") == task_id and issue["status"] == "waiting_god"]
            binding = self._followup("intervention")
            task = self.repo.evolution.get_task(task_id)
            if (not pending or not binding or not task
                    or (task["role"], task["task_type"]) != (binding["role"], binding["task"])):
                return {"status": "wait", "reason": "This issue no longer needs this review."}
            result = submit()
            if result.get("status") == "wait" and result.get("assessment"):
                minute = self.repo.metadata.world_minute()
                if self._god_assessment(pending[0], result, minute)["state"] == "unclassified":
                    return {"status": "rejected", "failed_check": "agenda_assessment", "retryable": True,
                            "message": "An existing path needs an actor who can start that action now. "
                                       "Give the exact current action, the missing condition, or the confirmed result receipt."}
            if result.get("status") in {"accepted", "wait"}:
                self.finish_intervention(task_id, result)
            return result

    def review(
        self, execute: Callable[[ModelTask], dict], minute: int, config: dict,
        observation_gaps: Callable[[], list[dict]],
    ) -> dict | None:
        state = self.advance(minute, config)
        if not model_request_available(self.store, "director", "director_agenda"):
            return None
        cadence = config["cadence_minutes"]
        last = state.get("review_minute", 0)
        urgent = self.repo.events.recent_events_by_types(
            config.get("replan_on", []), after_event_id=state.get("review_cursor", 0), limit=4,
        )
        pending_result = any(x["status"] in ACTIVE and x.get("candidates") for x in state["issues"].values())
        if minute - last < cadence and not (minute - last >= min(60, cadence) and
                                             (pending_result or any(public_evidence(x) for x in urgent))):
            return None
        latest = self.repo.events.latest_event_id(minute)
        briefing, evidence, fields = director_briefing(self.repo, config, state, minute, latest, ACTIVE)
        prompt = self.repo.memory.get_prompt("agent", {}) or {}
        briefing["world_objective"] = objective_contract(prompt, "director", "director_agenda")
        name, profile = workflow_profile(self.repo.metadata.get("evolution", {}) or {}, "director")
        if profile:
            if name != "director":
                briefing["role_name"] = name
            briefing["world_objective"]["role_objective"] = profile["objective"]
        due = any(x["status"] in ACTIVE and x.get("review_at", x["created"] + cadence) <= minute
                  for x in state["issues"].values())
        if not due and not pending_result and not any(key > state.get("review_cursor", 0) for key in evidence):
            return None
        if links := receipt_links(observation_gaps(), evidence, fields):
            briefing["configured_receipt_links"] = links

        def read_history(args: dict) -> dict:
            rows = self._history(args, briefing, fields, latest)
            evidence.update((row["event_id"], row) for row in rows)
            return {"status": "ok", "receipts": [
                {**project_event(row), "evidence_ref": row["event_id"]} for row in rows
            ]}

        outcome = execute(ModelTask(
            "director", "director_agenda", SYSTEM, briefing,
            AGENDA_SUBMIT_TOOL, {AGENDA_HISTORY_TOOL: read_history},
        ))
        if outcome.get("status") == "skipped":
            return None
        if outcome.get("failed_check") in {"context_budget", "model_request_budget"}:
            self._defer_review(last, minute)
            return None
        if outcome.get("failed_check") == "llm_response":
            self._defer_review(last, minute)
            raise RuntimeError(outcome.get("message", "Agenda provider failed."))
        public_answer = outcome.get("submission") or {}
        try:
            if ("changes" in public_answer) == ("wait" in public_answer):
                raise ValueError("Submit one changes array or one wait reason.")
            changes = public_answer.get("changes")
            if changes is None and isinstance(public_answer.get("wait"), str):
                changes = []
            if not isinstance(changes, list) or len(changes) > 6:
                raise ValueError("return at most six changes or wait")
            opened, warnings, applied = self._apply(changes, last, minute, latest, config, evidence, fields, briefing)
            status = "response" if changes else "wait"
            if warnings:
                status = "partial_response" if applied else "invalid_response"
        except ValueError as exc:
            status = "invalid_response"
            opened = []
            self._defer_review(last, minute, str(exc))
        return {"agenda_opened": opened, "status": status}

    def _history(self, args: dict, briefing: dict, fields: dict, latest: int) -> list[dict]:
        subject, event_type = args.get("subject"), args.get("event_type")
        if not isinstance(subject, str) or subject not in briefing["entities"] or not isinstance(event_type, str) or event_type not in fields:
            return []
        kwargs = {"before_event_id": latest + 1, "through_minute": briefing["minute"], "public_only": True, "limit": 6}
        rows = self.repo.events.recent_events_by_types([event_type], participant_id=subject, **kwargs)
        if not rows:
            rows = self.repo.events.recent_events_by_types([event_type], location_id=subject, **kwargs)
        return [row for row in rows if public_evidence(row)]

    def _defer_review(self, last: int, minute: int, feedback: str = "") -> None:
        with self.store.transaction():
            state = self.state()
            if state.get("review_minute", 0) == last:
                state["review_minute"] = minute
                state["validation_error"] = feedback
                self._save(state)

    def _apply(self, changes: list, last: int, minute: int, latest: int, config: dict,
               evidence: dict, fields: dict, briefing: dict) -> tuple[list[str], list[str], bool]:
        with self.store.transaction():
            evolution = self.repo.metadata.get("evolution", {}) or {}
            if AGENDA_SUBMIT_TOOL not in role_tools(evolution, "director", "director_agenda"):
                return [], ["The configured agenda submission grant was revoked."], False
            state = self.state()
            if state.get("review_minute", 0) != last:
                return [], [], False
            issues = state["issues"]
            opened = []
            warnings = []
            applied = False
            edit_groups: dict[str, list[tuple[int, dict]]] = {}
            open_changes = []
            for index, change in enumerate(changes, start=1):
                if not isinstance(change, dict):
                    warnings.append(f"Change {index}: expected an object")
                    continue
                if change.get("op") == "open":
                    open_changes.append((index, change))
                    continue
                key = change.get("id")
                if not isinstance(key, str):
                    warnings.append(f"Change {index}: issue ID required")
                    continue
                edit_groups.setdefault(key, []).append((index, change))
            for group in edit_groups.values():
                snapshot = deepcopy(issues)
                self.store.connection.execute("SAVEPOINT agenda_edit")
                try:
                    indexed = self._review_edits(group)
                    for index, change in indexed:
                        expected = change.get("version")
                        if change.pop("_after_dismiss", False):
                            change["version"] = expected + 1
                        self._edit(change, issues, evidence, fields, minute, latest, config)
                except ValueError as exc:
                    self.store.connection.execute("ROLLBACK TO agenda_edit")
                    issues.clear()
                    issues.update(snapshot)
                    warnings.append(f"Change {index}: {exc}")
                else:
                    applied = True
                finally:
                    self.store.connection.execute("RELEASE agenda_edit")
            for index, change in open_changes:
                try:
                    issue = self._open(change, issues, evidence, fields, minute, latest, config)
                except ValueError as exc:
                    warnings.append(f"Change {index}: {exc}")
                    continue
                if issue:
                    issues[issue["id"]] = issue
                    opened.append(issue["id"])
                    self._publish(issue, "opened", minute, narrate=False)
                applied = True
            for entry in briefing["issues"]:
                if issue := issues.get(entry["id"]):
                    issue["review_at"] = minute + config["cadence_minutes"]
            if opened:
                lead = max((issues[key] for key in opened), key=lambda issue: issue["priority"])
                self._queue_chronicle(lead["event_id"], minute)
            self._queue_interventions(issues, minute)
            state.update(review_minute=minute, review_cursor=latest if not warnings or applied else state.get("review_cursor", 0),
                         next_expiry=0, validation_error=" ".join(warnings),
                         previous_world_conditions={"minute": minute, "event_cursor": latest,
                                                    "values": briefing["world_conditions"]})
            self._save(state)
            return opened, warnings, applied

    @staticmethod
    def _review_edits(group: list[tuple[int, dict]]) -> list[tuple[int, dict]]:
        edits = [(index, {key: value for key, value in change.items() if isinstance(key, str) and not key.startswith("_")})
                 for index, change in group]
        for _, change in edits:
            if change.get("op") == "resolve" and change.get("coverage") in ("partial", "unrelated"):
                change["op"] = "dismiss_receipt"
        if len(edits) == 2:
            (_, first), (_, second) = edits
            if (first.get("op") == "dismiss_receipt" and second.get("op") == "revise"
                    and type(first.get("version")) is int and first["version"] == second.get("version")):
                second["_after_dismiss"] = True
        return edits

    def _open(self, change: dict, issues: dict, evidence: dict, fields: dict, minute: int,
              latest: int, config: dict) -> dict | None:
        ids, subjects = self._ground(change, evidence)
        observations = []
        watch_notes = []
        raw_observations = change.get("observe") or []
        if not isinstance(raw_observations, list) or len(raw_observations) > 3:
            raise ValueError("provide at most three observation alternatives")
        for observation in raw_observations:
            try:
                observations.extend(self._observations([observation], fields, subjects))
            except ValueError as exc:
                watch_notes.append(str(exc))
        question = self._text(change.get("question"), 220)
        reason = self._text(change.get("reason"), 360)
        obstacle = self._text(change["obstacle"], 320) if change.get("obstacle") else ""
        parent = change.get("parent_id")
        if parent is not None and (not isinstance(parent, str) or parent not in issues):
            raise ValueError("unknown parent issue")
        scope = change.get("scope_id")
        topic = change.get("topic_key")
        if topic is not None or scope is not None:
            if not isinstance(topic, str) or not re.fullmatch(r"[a-z][a-z0-9_]{1,47}", topic) or scope not in subjects:
                raise ValueError("topic_key needs a stable identifier and scope_id must be an evidenced subject")
            previous = max((x for x in issues.values() if x.get("topic_key") == topic and x.get("scope_id") == scope),
                           key=lambda x: (x["created"], x.get("event_id", 0)), default=None)
            if previous and previous["status"] in ACTIVE:
                raise ValueError(f"reuse active issue {previous['id']} with revise instead of opening a duplicate")
            if previous:
                known = {*previous["evidence_ids"], *(i for row in previous.get("progress", {}).values() for i in row["receipt_ids"])}
                if parent != previous["id"] or not any(i not in known and i > previous.get("event_id", 0) for i in ids):
                    raise ValueError(f"continue {previous['id']} only with its parent_id and new evidence after closure")
        signature = json.dumps([ids, subjects, [dict(x, label="") for x in observations]], sort_keys=True, ensure_ascii=False)
        fingerprint = self._watch_key(observations)
        if topic is None and fingerprint:
            preceding = max((x for x in issues.values() if x["status"] not in ACTIVE and x["subjects"] == subjects
                             and self._watch_key(x["observations"]) == fingerprint),
                             key=lambda x: (x["created"], x.get("event_id", 0)), default=None)
            if preceding and (parent != preceding["id"] or not any(i > preceding.get("event_id", 0) for i in ids)):
                raise ValueError(f"continue {preceding['id']} only with its parent_id and new evidence after closure")
        if any(x.get("signature") == signature or (x["status"] in ACTIVE and x["subjects"] == subjects
               and (x["question"] == question or (fingerprint and fingerprint == self._watch_key(x["observations"]))))
               for x in issues.values()):
            return None
        if sum(x["status"] in ACTIVE for x in issues.values()) >= config["agenda_max_active"]:
            raise ValueError("close or merge an issue before opening more")
        where = next((evidence[x].get("location_id") for x in reversed(ids) if evidence[x].get("location_id")), None)
        return {"id": f"issue:{minute}:{len(issues) + 1}", "version": 1, "question": question, "reason": reason,
                "priority": self._priority(change), "subjects": subjects, "evidence_ids": ids, "location_id": where,
                "observations": observations, "observation_feedback": watch_notes,
                "outcome_kind": self._outcome_kind(change, default=None), "topic_key": topic, "scope_id": scope,
                "obstacle": obstacle, "parent_id": parent, "signature": signature,
                "created": minute, "expires": minute + config["window_minutes"], "status": "waiting_god" if obstacle and self._followup("intervention") else "observing",
                "cursor": latest, "opened_cursor": latest, "review_at": minute + config["cadence_minutes"]}

    def _ground(self, change: dict, evidence: dict) -> tuple[list[int], list[str]]:
        ids = change.get("evidence_ids")
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 8
                or any(type(x) is not int or x not in evidence for x in ids)):
            raise ValueError("open issues require evidence IDs from this briefing")
        ids = sorted(set(ids))
        subjects = change.get("subjects")
        if not isinstance(subjects, list) or not 1 <= len(subjects) <= 8 or any(not isinstance(x, str) for x in subjects):
            raise ValueError("issue subjects must be world IDs")
        anchored = {event[key] for event in (project_event(evidence[x]) for x in ids) for key in EVENT_FIELDS
                    if key.endswith("_id") and isinstance(event.get(key), str)}
        for subject in subjects:
            if subject not in anchored:
                raise ValueError("issue subjects must appear in its own evidence")
            try:
                self.repo.entities.get_entity(subject)
            except KeyError as exc:
                raise ValueError("unknown issue subject") from exc
        return ids, sorted(set(subjects))

    @staticmethod
    def _watch_key(observations: list[dict]) -> tuple[str, ...]:
        return tuple(sorted(json.dumps({k: v for k, v in item.items() if k != "label"}, sort_keys=True)
                            for item in observations))

    def _edit(self, change: dict, issues: dict, evidence: dict, fields: dict, minute: int, latest: int, config: dict) -> None:
        key = change.get("id")
        issue = issues.get(key) if isinstance(key, str) else None
        if not issue or issue["status"] not in ACTIVE or change.get("version") != issue["version"]:
            raise ValueError("issue version has changed")
        reason = self._text(change.get("reason"), 360)
        op = change.get("op")
        issue.setdefault("history", []).append({k: issue[k] for k in
                                                ("version", "reason", "status", "priority", "observations", "evidence_ids", "cursor")})
        issue.update(version=issue["version"] + 1, reason=reason, review_at=minute + config["cadence_minutes"])
        if op == "revise":
            if "evidence_ids" in change or "subjects" in change:
                ids, subjects = self._ground(change, evidence)
                if "observe" not in change and subjects != issue["subjects"]:
                    raise ValueError("when subjects change, submit new observations or an empty list")
                issue.update(evidence_ids=ids, subjects=subjects)
            if "topic_key" in change or "scope_id" in change:
                topic, scope = change.get("topic_key"), change.get("scope_id")
                if not isinstance(topic, str) or not re.fullmatch(r"[a-z][a-z0-9_]{1,47}", topic) or scope not in issue["subjects"]:
                    raise ValueError("topic_key needs a stable identifier and scope_id must be an evidenced subject")
                if any(other is not issue and other["status"] in ACTIVE and
                       (other.get("topic_key"), other.get("scope_id")) == (topic, scope) for other in issues.values()):
                    raise ValueError("merge with the active issue for that topic and scope")
                issue.update(topic_key=topic, scope_id=scope)
            if issue.get("scope_id") and issue["scope_id"] not in issue["subjects"]:
                raise ValueError("update the scope when its subject changes")
            if "priority" in change:
                issue["priority"] = self._priority(change)
            if "outcome_kind" in change:
                issue["outcome_kind"] = self._outcome_kind(change)
            if "observe" in change:
                revised = self._observations(change["observe"], fields, issue["subjects"])
                if revised != issue["observations"] or change.get("recheck") is True:
                    self._revise_observations(issue, revised, latest, recheck=change.get("recheck") is True)
            if change.get("obstacle"):
                obstacle = self._text(change["obstacle"], 320)
                if obstacle != issue.get("obstacle"):
                    self._retire_intervention(issue, issues)
                    issue.update(obstacle=obstacle, task_id=None,
                                 status="waiting_god" if self._followup("intervention") else "observing")
        elif op in ("resolve", "dismiss_receipt"):
            ids = change.get("receipt_ids")
            candidate_id = change.get("candidate_id")
            if isinstance(candidate_id, str):
                candidate = issue.get("candidates", {}).get(candidate_id)
                choice = (candidate_id, candidate) if candidate and (ids is None or candidate["receipt_ids"] == ids) else None
            else:
                if not isinstance(ids, list) or any(type(x) is not int for x in ids):
                    raise ValueError("select candidate_id or its exact receipt list")
                choice = next(((index, candidate) for index, candidate in issue.get("candidates", {}).items()
                               if candidate["receipt_ids"] == ids), None)
            if choice is None:
                raise ValueError("select one complete candidate receipt list from this issue")
            index, candidate = choice
            kind = self._outcome_kind(change, default=issue.get("outcome_kind"))
            if kind is None or issue.get("outcome_kind") not in {None, kind}:
                raise ValueError("use the issue's outcome_kind or revise it before resolving")
            if op == "resolve":
                required = [issue.get("progress", {}).get(str(i), {}) for i, stage in enumerate(issue["observations"])
                            if stage.get("required")]
                if any(not row.get("complete") for row in required):
                    raise ValueError("some required milestones remain incomplete")
                kind = self._check_resolution(candidate, kind, change.get("coverage"), [issue["observations"][int(index)]])
                ids = sorted({*candidate["receipt_ids"], *(i for row in required for i in row["receipt_ids"])})
                facts = dict.fromkeys([*(row["fact"] for row in required), candidate["fact"]])
                candidate = {**candidate, "receipt_ids": ids, "fact": " ".join(facts)[:400]}
            issue["outcome_kind"] = kind
            issue.setdefault("candidate_history", []).append({**candidate, "reason": reason, "decision": op})
            if op == "resolve":
                self._resolve(issue, candidate, minute)
                self._retire_intervention(issue, issues)
            else:
                issue["dismissed_through"] = {**issue.get("dismissed_through", {}), index: candidate["receipt_ids"][-1]}
                issue["candidates"].pop(index)
        elif op == "close":
            issue.update(status="closed", resolved_minute=minute)
            self._publish(issue, "closed", minute, narrate=False)
            self._cancel_chronicle(issue)
            self._retire_intervention(issue, issues)
        elif op == "merge":
            into = change.get("into")
            other = issues.get(into) if isinstance(into, str) else None
            if not other or other is issue or other["status"] not in ACTIVE:
                raise ValueError("merge requires a different open issue")
            other.setdefault("merged_from", []).append(key)
            other["version"] += 1
            issue.update(status="merged", merged_into=into, resolved_minute=minute)
            self._publish(issue, "merged", minute, narrate=False)
            self._cancel_chronicle(issue)
            self._retire_intervention(issue, issues)
        else:
            raise ValueError("unknown agenda operation")
        if (op in ("revise", "dismiss_receipt") and issue.get("obstacle")
                and (issue.get("god_result") or {}).get("status") == "superseded"
                and (not issue.get("candidates") or not self._required_complete(issue))):
            issue.update(status="waiting_god", task_id=None)

    @staticmethod
    def _revise_observations(issue: dict, revised: list[dict], latest: int, *, recheck: bool) -> None:
        opened = issue.get("opened_cursor", issue["history"][0]["cursor"])
        existing = {AgendaReview._watch_key([stage]): str(i) for i, stage in enumerate(issue["observations"])}
        cursors, progress, candidates, dismissed = {}, {}, {}, {}
        for index, stage in enumerate(revised):
            key = str(index)
            prior = existing.get(AgendaReview._watch_key([stage]))
            if prior is None:
                cursors[key] = opened if recheck else latest
                continue
            original = issue.get("observation_cursors", {}).get(prior, issue["cursor"])
            cursors[key] = opened if recheck else original
            if original == cursors[key]:
                if row := issue.get("progress", {}).get(prior):
                    progress[key] = {**row, "label": stage["label"]}
                if row := issue.get("candidates", {}).get(prior):
                    candidates[key] = {**row, "label": stage["label"]}
                if event_id := issue.get("dismissed_through", {}).get(prior):
                    dismissed[key] = event_id
        issue.update(observations=revised, cursor=opened if recheck else latest, opened_cursor=opened,
                     observation_cursors=cursors, observation_feedback=[], progress=progress, candidates=candidates,
                     dismissed_through=dismissed)

    @staticmethod
    def _observations(raw: list, fields: dict, subjects: list) -> list[dict]:
        if not isinstance(raw, list) or len(raw) > 3:
            raise ValueError("provide at most three observation alternatives")
        result = []
        for item in raw:
            if not isinstance(item, dict):
                raise ValueError("invalid observation")
            phase = item.get("phase", "result")
            if phase not in ("progress", "result"):
                raise ValueError("observe phase must be progress or result")
            required = item.get("required", False)
            if type(required) is not bool:
                raise ValueError("observation required must be boolean")
            stage = {k: v for k, v in item.items() if k not in {"label", "then", "phase", "required"}}
            then = item.get("then", [])
            if not isinstance(then, list) or len(then) > 4:
                raise ValueError("a receipt can require at most four subsequent stages")
            for entry in [stage, *then]:
                AgendaReview._validate_watch_stage(entry, fields, subjects)
            if then:
                stage["then"] = then
            result.append({"label": AgendaReview._text(item.get("label"), 120), **stage,
                           **({"phase": phase} if phase == "progress" else {}),
                           **({"required": True} if required else {})})
        return result

    def _check_resolution(self, candidate: dict, kind: str, coverage: Any, observations: list[dict]) -> str:
        if coverage != "complete":
            raise ValueError("confirm complete coverage or dismiss this candidate")
        receipts = self.repo.events.events_by_ids(candidate["receipt_ids"])
        paid = any(type(event.get("paid")) in (int, float) and event["paid"] > 0 for event in receipts)
        payment_observed = any("paid" in stage.get("match", {}) for observation in observations
                               if observation.get("phase") != "progress" for stage in (observation, *observation.get("then", [])))
        if (kind == "payment" or payment_observed) and not paid:
            raise ValueError("payment confirmation requires a positive paid field in a verified receipt")
        if kind == "execution" and not any(event["event_type"] in {"behavior.completed", "action.completed", "route.used"}
                                          or event.get("execution_id") for event in receipts):
            raise ValueError("execution confirmation requires a completed execution or use receipt")
        return "payment" if payment_observed or (kind == "other" and paid) else kind

    @staticmethod
    def _outcome_kind(change: dict, *, default: str | None = None) -> str | None:
        kind = change.get("outcome_kind", default)
        if kind is not None and kind not in OUTCOME_KINDS:
            raise ValueError("outcome_kind must be payment, execution or other")
        return kind

    @staticmethod
    def _validate_watch_stage(stage: Any, fields: dict, subjects: list) -> None:
        validate_observation_stage(stage)
        match = stage.get("match", {})
        allowed = fields.get(stage["event"], {})
        if (not match or any(allowed.get(k) != type(v).__name__ and
                             {allowed.get(k), type(v).__name__} != {"int", "float"} for k, v in match.items())
                or not set(subjects).intersection(match.values())):
            raise ValueError("observe a known receipt with fields binding it to an issue subject")
        if stage["event"].startswith("behavior.") and not {"behavior_id", "action_id"}.intersection(match):
            raise ValueError("behavior observations must bind the exact behavior_id or action_id")
        if stage["event"] in {"entity.created", "definition.registered", "behavior.registered"}:
            raise ValueError("registration receipts are evidence of availability only; observe real use")
        if any(type(v) is float and not isfinite(v) for v in match.values()):
            raise ValueError("invalid numeric observation")

    @staticmethod
    def _text(value: Any, limit: int) -> str:
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValueError(f"expected text between 1 and {limit} characters")
        return value.strip()

    @staticmethod
    def _priority(change: dict) -> int:
        value = change.get("priority", 2)
        if type(value) is not int or value not in (1, 2, 3):
            raise ValueError("priority must be 1–3")
        return value

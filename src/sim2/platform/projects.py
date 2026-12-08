"""Validate Agent projects and advance them using committed world receipts."""

from __future__ import annotations

from dataclasses import dataclass

from typing import TYPE_CHECKING, Any

from .view.action_text import choice_key
from ..world.behavior.controllers import controller_mode
from ..world.evolution.agent_roles import project_profiles, role_tools, workflow_instance, workflow_profile
from ..world.evolution.observation import matches_receipt_window, observable_scalar, receipt_matches, receipt_value
from ..world.evolution.project import BEHAVIOR_RECEIPT, PROJECT_TOOL, project_milestones, public_receipt
from .service import PlatformService


_FOCUSED = {"active", "blocked"}
_PENDING = _FOCUSED | {"paused", "queued"}
_PRIORITIES = {
    (True, True): "important_urgent",
    (True, False): "important",
    (False, True): "urgent",
    (False, False): "routine",
}


def _text(value: Any, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"Expected nonempty text of up to {limit} characters.")
    return value.strip()


if TYPE_CHECKING:
    from ..infra.storage.uow import UnitOfWork
    from .view.compiler import AgentViewCompiler


@dataclass(eq=False, repr=False)
class ProjectService(PlatformService):
    def _profile(self, role: str) -> tuple[str, dict, dict]:
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        key = workflow_instance(evolution, role)
        return key, workflow_profile(evolution, key)[1], evolution

    uow: UnitOfWork
    view: AgentViewCompiler

    def view_for(self, role: str, actor: str) -> dict | None:
        key, definition, _ = self._profile(role)
        profile = definition.get("planning")
        if not profile:
            return None
        owner = actor if profile["scope"] == "actor" else ""
        direction = definition["objective"]
        if owner:
            try:
                direction = self.store.repositories.entities.get_agent(actor).get("ultimate_goal") or direction
            except KeyError:
                return None
        repo = self.store.repositories.projects
        project = repo.get(key, owner)
        minute = self.store.repositories.metadata.world_minute()
        return {
            "direction": direction, "receipt_fields": profile["receipts"],
            "max_steps": profile["max_steps"], "max_minutes": profile["max_minutes"], "max_projects": profile["max_projects"],
            "revision": repo.revision(key, owner), "project": self._project_view(project, minute, profile),
            "candidates": [self._summary(item, minute, profile) for item in repo.unfinished(key, owner)
                           if item["key"] != (project or {}).get("key")],
            "milestones": repo.milestones(key, owner),
        }

    def review_view(self, role: str, task_type: str, task_id: str) -> dict | None:
        with self.store.read_transaction():
            repo = self.store.repositories
            _, profile, _ = self._profile(role)
            planning = profile.get("planning") or {}
            task = repo.evolution.get_task(task_id)
            if (planning.get("review_task") != task_type or not task or task["status"] != "claimed"
                    or (task["role"], task["task_type"]) != (role, task_type)):
                return None
            rows = repo.events.events_by_ids([task["source_event_id"]])
            source = rows[0] if rows else {}
            event_type = source.get("event_type", "")
            brief = self.view_for(role, role) or {}
            brief["world_language"] = repo.metadata.config_fields("setting", "locale").get("locale", "en")
            if public_receipt(event_type, source):
                brief["source"] = {"type": event_type, **{
                    key: value for key in planning["receipts"].get(event_type, [])
                    if observable_scalar(value := receipt_value(source, key))
                }}
            return brief

    @staticmethod
    def _summary(project: dict, minute: int, profile: dict) -> dict:
        result = {key: project[key] for key in ("key", "title", "objective", "status", "deadline", "importance")}
        result["minutes_left"] = max(0, project["deadline"] - minute)
        result["urgent"] = project["status"] in _PENDING and result["minutes_left"] <= profile["urgent_within"]
        result["priority"] = _PRIORITIES[(project["importance"] >= profile["important_at"], result["urgent"])]
        if step := next(iter(project["remaining"]), None):
            result["next_step"] = {key: step[key] for key in ("label", "choice") if key in step}
        return result

    def _project_view(self, project: dict | None, minute: int, profile: dict, *, public: bool = False) -> dict | None:
        if project is None:
            return None
        result = self._summary(project, minute, profile)
        result.update({key: project[key] for key in ("direction", "revision", "completed")}, milestones=project_milestones(project))
        if not public:
            result.update(next_step=next(iter(project["remaining"]), None), remaining=project["remaining"], reason=project.get("reason"))
        else:
            for key in ("importance", "urgent", "priority", "minutes_left"):
                result.pop(key)
            for key in ("completed", "milestones"):
                result[key] = [{k: row[k] for k in ("label", "minute")} for row in result[key]]
            if project["remaining"]:
                result["next_step"] = {"label": project["remaining"][0]["label"]}
        return result

    def public_projects(self) -> list[dict]:
        profiles = project_profiles(self.store.repositories.metadata.get("evolution", {}) or {})
        minute = self.store.repositories.metadata.world_minute()
        projects = [{"role": role, "actor": owner or None, **self._project_view(plan, minute, profiles[role], public=True)}
                    for role, owner, plan in self.store.repositories.projects.all_current()
                    if profiles.get(role, {}).get("public")]
        return sorted(projects, key=lambda item: (item["status"] not in _FOCUSED, -item["revision"]))

    def submit(self, role: str, actor: str, task: str, data: dict) -> dict:
        repo = self.store.repositories
        with self.store.transaction():
            key, definition, evolution = self._profile(role)
            profile = definition.get("planning") or {}
            if PROJECT_TOOL not in role_tools(evolution, key, task) or not profile:
                return {"status": "rejected", "failed_check": "project_permission", "message": "This task cannot edit projects."}
            owner = actor if profile["scope"] == "actor" else ""
            direction = definition["objective"]
            if profile["scope"] == "actor":
                try:
                    resident = repo.entities.get_agent(owner)
                    if resident.get("role") == "player" or controller_mode(resident) != "llm":
                        raise KeyError(owner)
                    direction = resident.get("ultimate_goal") or direction
                except KeyError:
                    return {"status": "rejected", "failed_check": "project_owner", "message": "No model-controlled resident."}
            elif actor != key:
                return {"status": "rejected", "failed_check": "project_owner", "message": "This review belongs to another role."}
            revision = repo.projects.revision(key, owner)
            if type(data.get("revision")) is not int or data["revision"] != revision:
                return {"status": "rejected", "failed_check": "project_revision", "revision": revision,
                        "message": "The project changed. Use the latest revision and current step."}
            if data.get("operation") == "wait":
                return {"status": "wait", "reason": str(data.get("reason") or "Await a qualifying receipt.")[:220]}
            minute = repo.metadata.world_minute()
            try:
                operation = data.get("operation")
                focus = repo.projects.get(key, owner)
                project_key = data.get("project_key", "")
                if not isinstance(project_key, str) or (operation == "save" and project_key):
                    raise ValueError("Start a new project without a key. Use a displayed key to edit one.")
                project = repo.projects.get(key, owner, project_key) if project_key else focus
                if operation == "save":
                    open_projects = [item for item in repo.projects.unfinished(key, owner) if item["deadline"] > minute]
                    if len(open_projects) >= profile["max_projects"]:
                        raise ValueError("The project limit is reached. Complete or abandon a project first.")
                    project = None
                elif project_key and project is None:
                    raise ValueError("That project does not belong to this role or resident.")
                if operation == "resume" and owner and (resident.get("initial_state") or {}).get("active_bt_instance"):
                    return {"status": "rejected", "failed_check": "project_in_flight",
                            "message": "Finish or interrupt the running behavior before resuming a project."}
                updated = self._edit(data, project, profile, owner, revision, minute, direction)
            except ValueError as exc:
                return {"status": "rejected", "failed_check": "project_contract", "retryable": True, "message": str(exc)}
            if data["operation"] == "revise" and project["status"] == "active" and all(
                updated[field] == project[field] for field in ("title", "objective", "importance", "deadline", "remaining")
            ):
                return {"status": "wait", "reason": "The project is already current."}
            if focus and focus["status"] in _FOCUSED and focus["key"] != updated["key"]:
                if operation == "save":
                    updated["status"] = "queued"
                elif operation == "resume":
                    focus.update(status="paused", reason="Another project was selected.", revision=revision + 1)
                    repo.projects.save(key, owner, focus)
                    self._publish(key, owner, profile, focus, minute, "updated")
                    updated["revision"] += 1
            repo.projects.save(key, owner, updated)
            self._publish(key, owner, profile, updated, minute, "updated")
            return {"status": "accepted", "project": self._project_view(updated, minute, profile)}

    def _edit(self, data: dict, project: dict | None, profile: dict, owner: str, revision: int, minute: int,
              direction: str) -> dict:
        op = data.get("operation")
        live = project is not None and project["status"] in _PENDING and minute < project["deadline"]
        if op != "save" and not live:
            raise ValueError("No active project. Use save with a new objective.")
        if op in ("save", "revise"):
            remaining = self._steps(data.get("steps"), profile, owner) if "steps" in data or not live else project["remaining"]
            importance = data.get("importance", project["importance"] if live else 0.5)
            if type(importance) not in (int, float) or not 0 <= importance <= 1:
                raise ValueError("Importance must be a number between zero and one.")
            limit = profile["max_minutes"]
            minutes = data.get("minutes", limit if not live else project["deadline"] - minute)
            if type(minutes) is not int or not 1 <= minutes <= limit:
                raise ValueError("Use a project deadline within the configured duration.")
            result = {"key": project["key"] if live else f"project-{revision + 1}",
                      "title": _text(data.get("title", (project or {}).get("title")), 120),
                      "objective": _text(data.get("objective", (project or {}).get("objective")), 260),
                      "deadline": minute + minutes,
                      "status": project["status"] if live and project["status"] in {"paused", "queued"} else "active",
                      "remaining": remaining,
                      "completed": project["completed"] if live else [],
                      "direction": project["direction"] if live else direction,
                      "importance": importance,
                      "review_at": (max(minute + 1, minute + minutes - profile["urgent_within"])
                                    if profile.get("review_task") else None),
                      "cursor": (project["cursor"] if live and project["remaining"] == remaining
                                 else self.store.repositories.events.latest_event_id(minute))}
        elif op in ("pause", "resume", "abandon"):
            allowed = {"pause": _FOCUSED, "resume": {"paused", "blocked", "queued"}, "abandon": _PENDING}
            if project["status"] not in allowed[op]:
                raise ValueError("That change is unavailable in the current project state.")
            result = {**project, "status": {"pause": "paused", "resume": "active", "abandon": "abandoned"}[op]}
            if op == "resume":
                result["cursor"] = self.store.repositories.events.latest_event_id(minute)
        else:
            raise ValueError("Use save, revise, pause, resume or abandon.")
        result["reason"] = _text(data["reason"], 220) if "reason" in data else ""
        result["revision"] = revision + 1
        return result

    def _steps(self, raw_steps: Any, profile: dict, owner: str) -> list[dict]:
        if not isinstance(raw_steps, list) or not 1 <= len(raw_steps) <= profile["max_steps"]:
            raise ValueError("Submit a nonempty sequence within the configured step limit.")
        options = self.view.project_behavior_options(self.view.build_decision_view(owner, include_diagnostics=True)) if owner else []
        choices = {choice_key(item["choice"]): item for item in options if item.get("choice") and item.get("ref")}
        steps = []
        for raw in raw_steps:
            if not isinstance(raw, dict) or set(raw) - {"label", "event", "match", "choice"}:
                raise ValueError("Each step needs a label, event and supported exact bindings.")
            event = raw.get("event")
            fields = profile["receipts"].get(event) if isinstance(event, str) else None
            match = raw.get("match", {})
            if fields is None or not isinstance(match, dict) or any(key not in fields or not observable_scalar(value) for key, value in match.items()):
                raise ValueError("Use an authorized event and its configured scalar fields.")
            step = {"label": _text(raw.get("label"), 120), "event": event, "match": dict(match)}
            if owner and event == BEHAVIOR_RECEIPT:
                choice = choices.get(choice_key(_text(raw.get("choice"), 180)))
                if choice is None:
                    raise ValueError("Choose an exact visible executable or blocked behavior.")
                step["choice"] = choice["choice"]
                step["match"]["behavior_id"] = choice["ref"].removeprefix("behavior:")
            elif "choice" in raw or not match:
                raise ValueError("Receipt steps require exact identifying fields. Only personal behavior steps take a choice.")
            steps.append(step)
        return steps

    def observe(self, event: str, actor: str | None, minute: int, event_id: int, data: dict,
                profiles: dict[str, dict], *, verified_behavior: bool = False) -> None:
        if event == BEHAVIOR_RECEIPT and not verified_behavior:
            return
        repo = self.store.repositories
        changed = set()
        receipt = {**data, "event_id": event_id, "world_minute": minute, "actor_id": actor}
        publicly_visible = public_receipt(event, data)
        for role, owner, project in repo.projects.watching(event, actor):
            profile = profiles.get(role)
            if not profile or event not in profile["receipts"] or (not owner and not publicly_visible):
                continue
            if (not matches_receipt_window(receipt, after=project["cursor"], through_minute=project["deadline"])
                    or (owner and verified_behavior and data["start_cursor"] < project["cursor"])
                    or data.get("status") in ("failed", "rejected") or data.get("actual_delta") == 0
                    or ("before" in data and "after" in data and data["before"] == data["after"])
                    or not receipt_matches(receipt, project["remaining"][0]["match"])):
                continue
            step = project["remaining"].pop(0)
            proof = {"label": step["label"], "receipt": event_id, "minute": minute}
            project["completed"] = [*project["completed"], proof][-24:]
            project.update(revision=repo.projects.revision(role, owner) + 1, cursor=event_id, reason="")
            project["status"] = "active" if project["remaining"] else "completed"
            repo.projects.save(role, owner, project)
            self._publish(role, owner, profile, project, minute, "advanced")
            changed.add(role)
        if publicly_visible:
            for role, profile in profiles.items():
                if event in profile["wake_on"] or role in changed:
                    self._queue(role, profile, event, event_id, minute)

    def _queue(self, role: str, profile: dict, event: str, event_id: int, minute: int, *, urgent: bool = False) -> None:
        if not (task := profile.get("review_task")):
            return
        repo = self.store.repositories
        task_id = f"project-review:{role}"
        current = repo.evolution.get_task(task_id)
        if current and current["status"] in ("ready", "claimed"):
            return
        if current and current["status"] == "scheduled" and not urgent:
            return
        repo.evolution.put_evolution_task(task_id, role, role, task, minute + (1 if urgent else profile["review_delay"]), 0, data={
            "project_review": True, "source_event_id": event_id, "source_event_type": event,
        })

    def finish_behavior(self, event: str, actor: str, minute: int, event_id: int, behavior_id: str,
                        parameters: dict, start_cursor: int, *, completed: bool, reason: str) -> None:
        profiles = project_profiles(self.store.repositories.metadata.get("evolution", {}) or {})
        if not profiles:
            return
        data = {"behavior_id": behavior_id, "parameters": parameters, "start_cursor": start_cursor,
                "event_id": event_id, "world_minute": minute, "actor_id": actor}
        if completed:
            self.observe(event, actor, minute, event_id, data, profiles, verified_behavior=True)
            return
        repo = self.store.repositories
        for role, owner, plan in repo.projects.watching(BEHAVIOR_RECEIPT, actor):
            profile = profiles.get(role)
            if (not owner or not profile or start_cursor < plan["cursor"] or not matches_receipt_window(
                    data, after=plan["cursor"], through_minute=plan["deadline"])):
                continue
            if receipt_matches(data, plan["remaining"][0]["match"]):
                plan.update(status="blocked", reason=reason[:220], revision=repo.projects.revision(role, owner) + 1, cursor=event_id)
                repo.projects.save(role, owner, plan)
                self._publish(role, owner, profile, plan, minute, "blocked")

    def expire(self, minute: int) -> None:
        repo = self.store.repositories
        profiles = project_profiles(repo.metadata.get("evolution", {}) or {})
        if not profiles:
            return
        for role, owner, project in repo.projects.due(minute):
            project.update(status="expired", revision=repo.projects.revision(role, owner) + 1)
            repo.projects.save(role, owner, project)
            if profile := profiles.get(role):
                event_id = self._publish(role, owner, profile, project, minute, "expired")
                self._queue(role, profile, "project.expired", event_id, minute)
        for role, owner, project in repo.projects.reviews_due(minute):
            project["review_at"] = None
            repo.projects.save(role, owner, project)
            if profile := profiles.get(role):
                event_id = self._publish(role, owner, profile, project, minute, "review_due")
                self._queue(role, profile, "project.review_due", event_id, minute, urgent=True)

    def _publish(self, role: str, owner: str, profile: dict, project: dict, minute: int, op: str) -> int:
        return self.uow.events.append(f"project.{op}", owner or role, minute, {
            "status": project["status"], "revision": project["revision"],
            "visibility": "public" if profile.get("public") else "private",
            **({"summary": project["title"], "project_key": project["key"]} if profile.get("public") else {}),
        })

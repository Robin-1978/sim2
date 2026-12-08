from __future__ import annotations

from dataclasses import dataclass

from typing import TYPE_CHECKING, Any

from ..world.evolution.agent_roles import has_narrative_wake, wake_consumers
from ..world.lifecycle import trim_unlocked_behaviors, unlocked_behavior_limit
from .service import PlatformService

if TYPE_CHECKING:
    from .events import EventService
    from .social import SocialService


@dataclass(eq=False, repr=False)
class ActionInformation(PlatformService):
    """Record facts, exploration, research progress and dialogue from Actions."""

    events: EventService
    social: SocialService

    def _advance_information_progress(self, agent: dict[str, Any], action: dict[str, Any], parameters: dict[str, Any], minute: int) -> dict[str, Any] | None:
        definition = action.get("progress") or {}
        if not isinstance(definition, dict) or not definition.get("key"):
            return None
        source_id = str(parameters.get("source_id") or "")
        discoveries = self.store.repositories.memory.research_discoveries(source_id) if source_id else []
        source = {}
        if source_id:
            try:
                source = self.store.repositories.entities.get_entity(source_id)
            except KeyError:
                source = {}
        source_state = source.get("initial_state") if isinstance(source.get("initial_state"), dict) else {}
        # Research effort belongs to the source definition, not to the
        # generic Action.  A source can require a different number of
        # completed work units without creating another Action or BT.
        source_required = source.get("research_required")
        if source_required is None:
            source_required = source_state.get("research_required")
        if source_required is None:
            source_required = (self.store.repositories.metadata.get("rules", {}) or {}).get("research_default_required")
        try:
            source_required = max(1.0, float(source_required)) if source_required is not None else None
        except (TypeError, ValueError):
            source_required = None
        known_fact_keys = {
            str(item.get("fact_key"))
            for item in self.store.repositories.memory.list_knowledge_facts(agent["id"], limit=1000)
            if item.get("fact_key")
        }
        pending = [
            item for item in discoveries
            if str(item.get("id") or "") not in known_fact_keys
            and str(item.get("status") or "active").casefold() not in {"obsolete", "disabled"}
        ]
        discovery = pending[0] if pending else None
        key = str(definition["key"])
        for name, value in parameters.items():
            key = key.replace("{" + str(name) + "}", str(value))
        # Preserve the original key for one-stage legacy sources.  Multi-stage
        # sources receive an independent progress record per question, so a
        # completed stage never consumes the entire source.
        if discovery and len(discoveries) > 1:
            key = f"{key}:{discovery['id']}"
        scope = str(definition.get("scope", "agent"))
        owner = str(self.store.repositories.metadata.get("world_id", "world")) if scope == "world" else str(agent["id"])
        required_value = (discovery or {}).get("required")
        if required_value is None:
            required_value = source_required
        if required_value is None:
            required_value = 1
        try:
            required = max(1.0, float(required_value))
        except (TypeError, ValueError):
            required = 1.0
        progress = self.store.repositories.activity.advance_progress(owner, key, float(definition.get("amount", 1) or 1), required, minute, {"source_action": action.get("id"), "source_agent": agent["id"], "stage_id": (discovery or {}).get("id")})
        event_type = "research.completed" if progress["completed"] else "research.progressed"
        event_id = self.events.append(event_type, agent["id"], minute, {"progress_key": key, "progress": progress, "source_action": action.get("id"), "parameters": parameters, "source_id": source_id, "stage_id": (discovery or {}).get("id"), "discovery_status": (discovery or {}).get("status", "active")})
        if progress["completed"]:
            self.store.repositories.memory.update_research_gap(
                source_id,
                stage_id=(discovery or {}).get("id"),
                completed=True,
                progress=progress,
                fact=str((discovery or {}).get("fact") or ""),
                event_id=event_id,
                world_minute=minute,
            )
        # Partial work is retained in SQLite for the next attempt. Story
        # feedback is a completion boundary, so an incomplete sample does not
        # pause the world or wake the Story Agent without a new fact.
        if progress["completed"]:
            wake = definition.get("wake")
            wake_spec: str | dict[str, Any] = "story_source" if wake is None else {"wake": wake}
            self.events.wake(event_id, event_type, agent["id"], minute, wake=wake_spec)
        return {**progress, "discovery": discovery, "stage_id": (discovery or {}).get("id"), "progress_key": key}

    def record(self, agent: dict[str, Any], action: dict[str, Any], parameters: dict[str, Any], minute: int) -> dict[str, Any]:
        """Persist information produced by configured information channels."""

        information = action.get("information", {}) or {}
        configured_event = information.get("event_type")
        result: dict[str, Any] = {}
        area_id = parameters.get("area_id") or information.get("area_parameter") and parameters.get(information["area_parameter"])
        source_id = parameters.get("source_id") or information.get("source_parameter") and parameters.get(information["source_parameter"])
        target_id = parameters.get("target_id")
        topic = parameters.get("topic")
        message = str(parameters.get("message") or "").strip()
        if area_id:
            area_id = str(area_id)
            authored_exploration = configured_event == "exploration.completed"
            if authored_exploration:
                configured_event = None
            if area_id not in self.store.repositories.memory.explored_areas(agent["id"]):
                result_id = self.store.repositories.activity.put_exploration_result(agent["id"], area_id, minute, {"source": action.get("id"), "parameters": parameters})
                area = self.store.repositories.entities.get_entity(area_id) if area_id else {}
                discoveries = list(area.get("discoveries", []) or []) if isinstance(area, dict) else []
                discoveries = [{"id": f"explored:{area_id}", "fact": f"Area {area_id} was explored."}, *discoveries]
                for discovery in discoveries:
                    discovery_id = str(discovery.get("id") or f"explored:{area_id}")
                    fact = str(discovery.get("fact") or f"Area {area_id} was explored.")
                    self.store.repositories.memory.merge_knowledge_fact(agent["id"], discovery_id, {"fact": fact, "source_type": "exploration", "source_id": result_id, "behavior": action.get("id"), "confidence": 0.8, "observed_at": minute})
                    unlocks = discovery.get("unlocks", []) if isinstance(discovery, dict) else []
                    for unlock in unlocks or []:
                        behavior_id = str(unlock.get("behavior_id") if isinstance(unlock, dict) else unlock)
                        if not behavior_id:
                            continue
                        registered = any(item.get("id") == behavior_id for item in self.store.repositories.entities.get_definitions("bt_def"))
                        if not registered:
                            continue
                        unlocked = list(agent.get("unlocked_bt_ids", []) or [])
                        if behavior_id not in unlocked:
                            unlocked.append(behavior_id)
                            agent["unlocked_bt_ids"] = trim_unlocked_behaviors(
                                {**agent, "unlocked_bt_ids": unlocked},
                                unlocked_behavior_limit(self.store.repositories.metadata.get("rules", {}) or {}),
                            )
                            self.events.append("behavior.unlocked", agent["id"], minute, {"behavior_id": behavior_id, "discovery_id": discovery_id, "source": "exploration"})
                payload = {"area_id": area_id, "result_id": result_id, "discoveries": [str(item.get("id")) for item in discoveries]}
                wake: str | dict[str, Any] = "story_source"
                if authored_exploration:
                    payload = {**(information.get("data") or {}), **payload, "action_id": action.get("id"), "parameters": parameters}
                    if information.get("summary"):
                        payload["summary"] = str(information["summary"])
                    if information.get("configured") or information.get("wake"):
                        wake = information
                event_id = self.events.publish("exploration.completed", agent["id"], minute, payload, wake=wake)
                result = {"result": "exploration_completed", "event_id": event_id}
        if source_id:
            source_id = str(source_id)
            progress = self._advance_information_progress(agent, action, parameters, minute)
            if progress is not None and not progress["completed"]:
                result = {"result": "research_progressed", "progress": progress}
            else:
                discovery = (progress or {}).get("discovery") if isinstance(progress, dict) else None
                if discovery is None:
                    candidates = [item for item in self.store.repositories.memory.research_discoveries(source_id) if str(item.get("id") or "") not in {str(row.get("fact_key")) for row in self.store.repositories.memory.list_knowledge_facts(agent["id"], limit=1000)}]
                    discovery = candidates[0] if candidates else None
                if discovery is not None or source_id not in self.store.repositories.memory.researched_sources(agent["id"]):
                    self.store.repositories.entities.get_entity(source_id)
                    discovery = discovery or {}
                    fact_key = str(discovery.get("id") or f"researched:{source_id}")
                    fact = str(discovery.get("fact") or f"Source {source_id} was researched.")
                    self.store.repositories.memory.merge_knowledge_fact(agent["id"], fact_key, {"fact": fact, "source_type": "research", "source_id": source_id, "behavior": action.get("id"), "confidence": 0.8, "observed_at": minute, "status": str(discovery.get("status") or "active"), "supersedes": discovery.get("supersedes", [])})
                    # A configured progress action already emitted the
                    # completion event; without progress keep the legacy
                    # single-attempt event contract.
                    if progress is None:
                        event_id = self.events.publish("research.completed", agent["id"], minute, {"source_id": source_id, "fact": fact}, wake="story_source")
                        self.store.repositories.memory.update_research_gap(
                            source_id,
                            completed=True,
                            fact=fact,
                            event_id=event_id,
                            world_minute=minute,
                        )
                        result = {"result": "research_completed", "event_id": event_id, "progress": progress}
                    elif progress is not None:
                        result = {"result": "research_completed", "progress": progress}
        object_id = parameters.get("object_id") or information.get("object_parameter") and parameters.get(information["object_parameter"])
        # An information channel is an observation by default. Recovery is a
        # stronger world fact and must be explicitly declared by the Action;
        # otherwise an inspection would emit ``object.recovered`` on every
        # repeat and falsely wake Story with the same evidence.
        if object_id and information.get("record_object_discovery", False):
            object_id = str(object_id)
            try:
                discovered_object = self.store.repositories.entities.get_entity(object_id)
            except KeyError:
                discovered_object = {}
            discovery = (discovered_object.get("recovery_discovery") or {}) if isinstance(discovered_object, dict) else {}
            fact_key = str(discovery.get("id") or f"recovered:{object_id}")
            fact = str(discovery.get("fact") or f"Object {object_id} was recovered.")
            self.store.repositories.memory.merge_knowledge_fact(
                agent["id"], fact_key,
                {"fact": fact, "source_type": "recovery", "source_id": object_id, "object_id": object_id, "behavior": action.get("id"), "confidence": 0.9, "observed_at": minute},
            )
            event_id = self.events.publish("object.recovered", agent["id"], minute, {"object_id": object_id, "fact": fact}, wake="story_source")
            result = {"result": "object_recovered", "event_id": event_id}
        if target_id and topic:
            target_id = str(target_id)
            try:
                listener = self.store.repositories.entities.get_agent(target_id)
            except KeyError:
                listener = None
            testimony = self.social.testimony_metadata(agent, listener) if listener else {}
            dialogue_id = self.store.repositories.social.put_dialogue_exchange(agent["id"], target_id if listener else None, str(topic), minute, {"source": action.get("id"), "message": message, "parameters": parameters})
            self.store.repositories.memory.put_memory(agent["id"], "dialogue", {"topic": str(topic), "message": message, "target_id": target_id, "world_minute": minute, "dialogue_id": dialogue_id, "claim_status": "observed", "source_type": "own_statement"})
            if listener:
                self.store.repositories.memory.put_memory(target_id, "testimony", {"topic": str(topic), "message": message, "speaker_id": agent["id"], "world_minute": minute, "dialogue_id": dialogue_id, "claim_status": "reported", "source_type": "testimony", **testimony})
                self.social.apply_configured_relationship_effect(agent, listener, "dialogue.completed", minute)
                self.store.repositories.entities.update_agent(listener["id"], listener)
            event_id = self.events.append("dialogue.completed", agent["id"], minute, {"target_id": target_id, "topic": str(topic), "message": message, "dialogue_id": dialogue_id, **testimony})
            result = {"result": "dialogue_recorded", "event_id": event_id}
        observed: dict[str, Any] = {}
        observed_id = parameters.get("object_id") or parameters.get("entity_id") or parameters.get("item_id") or parameters.get("source_id") or parameters.get("area_id")
        if observed_id:
            try:
                entity = self.store.repositories.entities.get_entity(str(observed_id))
            except KeyError:
                entity = {}
            if entity:
                entity_state = entity.get("initial_state") if isinstance(entity.get("initial_state"), dict) else {}
                amount = entity.get("amount", entity_state.get("quantity", entity_state.get("amount")))
                observed = {
                    "name": entity.get("name", observed_id),
                    "entity_type": entity.get("entity_type"),
                    "amount": amount,
                    "location": entity_state.get("location_id") or entity.get("location_id"),
                    "status": {key: value for key, value in entity_state.items() if key in {"recovered", "created", "readable", "durability"}},
                }
        if configured_event:
            event_data = dict(information.get("data") or {})
            event_data.update({"action_id": action.get("id"), "parameters": parameters})
            if observed:
                event_data["observed"] = observed
            if information.get("summary"):
                event_data["summary"] = str(information["summary"])
            if information.get("trend") is True:
                event_data["trend"] = True
            consumers = wake_consumers(information)
            if consumers and has_narrative_wake(self.store.repositories.metadata.get("evolution", {}) or {}, consumers):
                event_data["story_source"] = True
            event_id = self.events.publish(str(configured_event), agent["id"], minute, event_data, wake=information)
            result.setdefault("event_id", event_id)
            result.setdefault("result", str(information.get("result") or "information_recorded"))
        fact_template = information.get("fact_template")
        if fact_template:
            template_values = {"id": observed_id or "", **observed}
            try:
                fact = str(fact_template).format_map(template_values)
            except (KeyError, ValueError):
                fact = str(fact_template)
        else:
            fact = information.get("fact") or information.get("knowledge_fact")
        if fact:
            fact_key = str(information.get("fact_key") or f"{action.get('id', 'action')}:{parameters.get('object_id') or parameters.get('source_id') or parameters.get('area_id') or 'result'}")
            self.store.repositories.memory.merge_knowledge_fact(agent["id"], fact_key, {"fact": str(fact), "source_type": str(information.get("source_type") or "action"), "source_id": str(action.get("id", "action")), "behavior": str(action.get("id", "action")), "confidence": float(information.get("confidence", 0.8)), "observed_at": minute})
            result.setdefault("result", str(information.get("result") or "information_recorded"))
        return result

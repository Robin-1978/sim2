"""Wire contracts for the operations an Agent can be granted."""

from typing import Any

from .definition_schema import propose_definition_schema
from .evolution.project import PROJECT_TOOL


ROLE_HISTORY_TOOL = "read_role_history"
ROLE_RESULT_TOOL = "submit_role_result"
AGENDA_SUBMIT_TOOL = "submit_review"
AGENDA_HISTORY_TOOL = "review_history"
PLAN_SUBMIT_TOOL = "submit_growth_plan"
AGENDA_TOOLS = frozenset({AGENDA_HISTORY_TOOL, AGENDA_SUBMIT_TOOL, PLAN_SUBMIT_TOOL})

HISTORY_TOOL = {"type": "function", "function": {
    "name": "review_history", "description": "Read up to six public receipts involving a displayed subject.",
    "parameters": {"type": "object", "properties": {
        "subject": {"type": "string"}, "event_type": {"type": "string"},
    }, "required": ["subject", "event_type"], "additionalProperties": False},
}}
RECEIPT_FIELDS = {
    "event": {"type": "string"},
    "match": {"type": "object", "additionalProperties": {"type": ["string", "number"]}},
    "count": {"type": "integer", "minimum": 1, "maximum": 12},
}
SUBMIT_TOOL = {"type": "function", "function": {
    "name": "submit_review", "description": "Submit changes to the agenda or give a reason to wait.",
    "parameters": {"type": "object", "properties": {
        "wait": {"type": "string"},
        "changes": {"type": "array", "maxItems": 6, "items": {"type": "object", "properties": {
            "op": {"enum": ["open", "revise", "close", "merge", "resolve", "dismiss_receipt"]},
            "id": {"type": "string"}, "version": {"type": "integer"}, "into": {"type": "string"},
            "parent_id": {"type": "string"},
            "question": {"type": "string", "minLength": 1, "maxLength": 220},
            "reason": {"type": "string", "minLength": 1, "maxLength": 360},
            "topic_key": {"type": "string"}, "scope_id": {"type": "string"},
            "priority": {"type": "integer", "minimum": 1, "maximum": 3},
            "recheck": {"type": "boolean"},
            "evidence_ids": {"type": "array", "items": {"type": "integer"}},
            "receipt_ids": {"type": "array", "items": {"type": "integer"}},
            "candidate_id": {"type": "string"},
            "outcome_kind": {"enum": ["payment", "execution", "other"]},
            "coverage": {"enum": ["complete", "partial", "unrelated"]},
            "subjects": {"type": "array", "items": {"type": "string"}},
            "obstacle": {"type": "string", "maxLength": 320}, "observe": {"type": "array", "maxItems": 3, "items": {
                "type": "object", "properties": {
                    "label": {"type": "string", "minLength": 1, "maxLength": 120}, **RECEIPT_FIELDS,
                    "phase": {"enum": ["progress", "result"]}, "required": {"type": "boolean"},
                    "then": {"type": "array", "maxItems": 4, "items": {
                        "type": "object", "properties": RECEIPT_FIELDS,
                        "required": ["event", "match"], "additionalProperties": False,
                    }},
                }, "required": ["label", "event", "match"], "additionalProperties": False,
            }},
        }, "required": ["op", "reason"], "additionalProperties": False}},
    }, "additionalProperties": False},
}}


TOOL_DEFINITIONS: dict[str, dict[str, Any]] = {
    PROJECT_TOOL: {
        "kind": "intent",
        "purpose": "Save, revise, pause, resume or abandon a project. Platform advances steps using actual receipts.",
        "parameters": {
            "type": "object", "additionalProperties": False,
            "required": ["operation", "revision"],
            "properties": {
                "operation": {
                    "enum": ["save", "revise", "pause", "resume", "abandon", "wait"],
                    "description": "Save creates a new project. Revise edits an existing one. Resume selects a queued, paused or blocked project.",
                },
                "revision": {"type": "integer", "minimum": 0, "description": "Exact current revision, or zero before the first project."},
                "project_key": {"type": "string", "maxLength": 32, "description": "Exact displayed key for an existing project. Omit when saving a new project."},
                "title": {"type": "string", "maxLength": 120},
                "objective": {"type": "string", "maxLength": 260, "description": "One measurable outcome supporting the long-term direction."},
                "reason": {"type": "string", "maxLength": 220},
                "minutes": {"type": "integer", "minimum": 1},
                "importance": {"type": "number", "minimum": 0, "maximum": 1, "description": "How strongly this outcome serves the long-term direction."},
                "steps": {"type": "array", "maxItems": 8, "items": {
                    "type": "object", "additionalProperties": False, "required": ["label", "event"],
                    "properties": {
                        "label": {"type": "string", "maxLength": 120},
                        "event": {"type": "string"},
                        "choice": {"type": "string", "description": "For behavior.completed, copy an exact executable or blocked choice."},
                        "match": {"type": "object", "description": "Match configured fields only. For behavior.completed, the choice supplies the behavior identifier."},
                    },
                }},
            },
        },
    },
    AGENDA_HISTORY_TOOL: {
        "kind": "read",
        "purpose": HISTORY_TOOL["function"]["description"],
        "parameters": HISTORY_TOOL["function"]["parameters"],
    },
    AGENDA_SUBMIT_TOOL: {
        "kind": "intent",
        "purpose": SUBMIT_TOOL["function"]["description"],
        "parameters": {
            **SUBMIT_TOOL["function"]["parameters"],
            "oneOf": [
                {"required": ["wait"], "not": {"required": ["changes"]}},
                {"required": ["changes"], "not": {"required": ["wait"]}},
            ],
        },
    },
    PLAN_SUBMIT_TOOL: {
        "kind": "intent",
        "purpose": "Choose an eligible growth target or wait using the cited briefing.",
        "parameters": {
            "type": "object", "additionalProperties": False,
            "required": ["target_cell", "reason"],
            "properties": {
                "target_cell": {"type": "string"},
                "reason": {"type": "string", "minLength": 1, "maxLength": 240},
                "gap_id": {"type": "string"},
                "objective": {"type": "string"},
                "player_choice": {"type": ["string", "object"]},
                "source_event_id": {"type": "integer"},
            },
        },
    },
    ROLE_HISTORY_TOOL: {
        "kind": "read",
        "purpose": "Read earlier public receipts of the triggering event type, using the task's declared fields.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    ROLE_RESULT_TOOL: {
        "kind": "intent",
        "purpose": "Submit one currently available choice for the task's exact triggering receipt.",
        "parameters": {
            "type": "object",
            "properties": {"choice": {"type": "string"}, "source_event_id": {"type": "integer", "minimum": 1}},
            "required": ["choice", "source_event_id"],
            "additionalProperties": False,
        },
    },
    "observe_nearby": {
        "purpose": "Read visible facts and entities at the current location.",
        "kind": "read",
        "parameters": {
            "type": "object",
            "properties": {"question": {"type": "string", "description": "What you need to know."}},
            "required": [],
            "additionalProperties": False,
        },
    },
    "inspect_entity": {
        "purpose": "Read permitted public details about a known or visible entity.",
        "kind": "read",
        "parameters": {
            "type": "object",
            "properties": {
                "entity": {"type": "string", "description": "The visible or known entity name."},
                "question": {"type": "string", "description": "The detail you need."},
            },
            "required": ["entity"],
            "additionalProperties": False,
        },
    },
    "listen": {
        "purpose": "Read recent public events that can be heard at the current location.",
        "kind": "read",
        "parameters": {
            "type": "object",
            "properties": {"question": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 8}},
            "required": [],
            "additionalProperties": False,
        },
    },
    "send_message": {
        "purpose": "Send testimony to a visible participant; no state transfer or physical details.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {
                "recipient": {"type": "string", "description": "The visible participant name."},
                "topic": {"type": "string"},
                "message": {"type": "string", "maxLength": 240, "description": "At most two concise sentences grounded in visible evidence."},
            },
            "required": ["recipient", "topic", "message"],
            "additionalProperties": False,
        },
    },
    "create_trade_offer": {
        "purpose": "Offer item bundles; transfer only on acceptance.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {
                "recipient": {"type": "string", "description": "The visible participant name."},
                "give": {"type": "object", "description": "item to positive quantity"},
                "want": {"type": "object", "description": "item to positive quantity"},
            },
            "required": ["recipient", "give", "want"],
            "additionalProperties": False,
        },
    },
    "accept_trade_offer": {
        "purpose": "Accept one open offer.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {"offer": {"type": "string", "description": "The exact open offer choice from the current interaction list."}},
            "required": ["offer"],
            "additionalProperties": False,
        },
    },
    "counter_trade_offer": {
        "purpose": "Replace one open offer with a counteroffer.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {"offer": {"type": "string", "description": "The exact open offer choice from the current interaction list."}, "give": {"type": "object"}, "want": {"type": "object"}},
            "required": ["offer", "give", "want"],
            "additionalProperties": False,
        },
    },
    "reject_trade_offer": {
        "purpose": "Reject one open offer.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {"offer": {"type": "string", "description": "The exact open offer choice from the current interaction list."}},
            "required": ["offer"],
            "additionalProperties": False,
        },
    },
    "read_public_record": {
        "purpose": "Read a public document, location or faction record.",
        "kind": "read",
        "parameters": {
            "type": "object",
            "properties": {"record": {"type": "string", "description": "The visible public record name."}, "question": {"type": "string"}},
            "required": ["record"],
            "additionalProperties": False,
        },
    },
    "query_known_fact": {
        "purpose": "Search facts already known by this agent.",
        "kind": "read",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 8}},
            "required": [],
            "additionalProperties": False,
        },
    },
    "query_history": {
        "purpose": "Find world events by type, actor, text or time.",
        "kind": "read",
        "parameters": {
            "type": "object",
            "properties": {
                "event_type": {"type": "string", "description": "Exact event type, e.g. research.completed."},
                "actor": {"type": "string", "description": "Visible character name."},
                "contains": {"type": "string", "description": "Text within event details."},
                "since_minute": {"type": "integer", "minimum": 0, "description": "First world minute, inclusive."},
                "until_minute": {"type": "integer", "minimum": 0, "description": "Last world minute, inclusive."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 12},
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    "query_knowledge_gaps": {
        "purpose": "Find open and answered research questions.",
        "kind": "read",
        "parameters": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "enum": ["active", "resolved", "all"], "description": "Active questions lack answers."},
                "contains": {"type": "string", "description": "Text in the question or source name."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 12},
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    "query_world_index": {
        "purpose": "Page the structural index by cell or keyword.",
        "kind": "read",
        "parameters": {
            "type": "object",
            "properties": {
                "cell": {"type": "string", "enum": ["place", "verb", "social", "rule", "resource"], "description": "Optional structural cell to list."},
                "query": {"type": "string", "description": "Optional word or phrase from a visible name, summary, effect or operation."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                "offset": {"type": "integer", "minimum": 0},
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    "inspect_definition": {
        "purpose": "Read one Action, behavior or rule by visible name.",
        "kind": "read",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "The exact visible Action, behavior tree or rule name."},
                "kind": {"type": "string", "enum": ["any", "action", "behavior", "intent", "offer", "bt_template", "rule"]},
                "variant": {"type": "string", "description": "Read one registered Action kind with its settlement terms."},
                "variant_offset": {"type": "integer", "minimum": 0, "description": "Page through the registered kind names."},
            },
            "required": ["name"],
            "additionalProperties": False,
        },
    },
    "recall_memory": {
        "purpose": "Recall the agent's own retained experiences and knowledge.",
        "kind": "read",
        "parameters": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 8},
                "scope": {"type": "string", "enum": ["all", "short_term", "long_term"], "description": "Use short_term for current working context or long_term for durable lessons."},
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    "query_behavior_catalog": {
        "purpose": "Find registered behaviors by name or summary, including options not currently offered.",
        "kind": "read",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Words to match in a behavior name or summary; empty lists offered options."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 12, "description": "Maximum matches; defaults to 8."},
                "offset": {"type": "integer", "minimum": 0, "description": "Start after this many matches; use the previous result's next_offset."},
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    "preview_behavior": {
        "purpose": "Show an offered behavior's requirements, time, costs and outcomes.",
        "kind": "read",
        "parameters": {
            "type": "object",
            "properties": {
                "choice": {"type": "string", "description": "The exact visible behavior name from the current executable list."},
                "target": {"type": "object", "description": "Optional target; use {name: exact visible participant or entity name}.", "properties": {"name": {"type": "string"}}, "additionalProperties": False},
            },
            "required": ["choice"],
            "additionalProperties": False,
        },
    },
    "request_behavior": {
        "purpose": "Start one exact visible behavior.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {
                "choice": {"type": "string", "description": "The exact visible behavior name from the current executable list."},
                "target": {"type": "object", "description": "Optional target details using visible names, never database identifiers."},
                "parameters": {"type": "object", "description": "Only configured user-facing parameters; use visible names."},
                "reason": {"type": "string"},
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            },
            "required": ["choice"],
            "additionalProperties": False,
        },
    },
    "record_experience": {
        "purpose": "Retain a personal lesson, a report, or a visible platform receipt.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {
                "event": {"type": "string", "description": "Cite the visible event:<id> from the outcome review when available."},
                "summary": {"type": "string", "maxLength": 500},
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                "claim_status": {"type": "string", "enum": ["observed", "confirmed", "reported", "promised", "inferred", "disputed", "false", "failed"], "description": "Use inferred for a lesson and reported or promised for testimony. Factual statuses require a matching visible receipt and store its verified wording."},
            },
            "required": ["summary"],
            "additionalProperties": False,
        },
    },
    "update_capability": {
        "purpose": "Propose a bounded capability gain with evidence.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {
                "capability": {"type": "string", "description": "A configured capability name."},
                "delta": {"type": "number", "minimum": 0, "maximum": 0.2},
                "evidence": {"type": "string", "description": "A concise explanation grounded in recent completed outcomes."},
            },
            "required": ["capability", "delta", "evidence"],
            "additionalProperties": False,
        },
    },
    "record_world_progress": {
        "purpose": "Assign one configured progress key.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {
                "progress_key": {"type": "string", "description": "A configured world progress name."},
                "evidence": {"type": "string", "description": "A concise public result that supports this progress."},
            },
            "required": ["progress_key", "evidence"],
            "additionalProperties": False,
        },
    },
    "propose_institution": {
        "purpose": "Propose a new social institution without activating it or changing world state.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "A short visible institution name."},
                "purpose": {"type": "string", "description": "What public problem the institution is meant to solve."},
                "scope": {"type": "string", "description": "Who or what the institution covers."},
                "evidence": {"type": "string", "description": "The observed problem or event motivating the proposal."},
                "evidence_sources": {"type": "array", "items": {"type": "object"}, "description": "Optional when this is an event-triggered task; Platform supplies the task's verified evidence contract. If supplied, use persisted event selectors only."},
                "minimum_evidence": {"type": "integer", "minimum": 1, "description": "Optional evidence threshold; the triggering task threshold is used when omitted."},
                "ledger": {"type": "object", "description": "Optional future ledger. Use {period:'week', selectors:[{event_types:[...], behavior_ids:[...], action_ids:[...], category:'civic_work', points:1}]}; it is inert until activation."},
                "policy": {"type": "object", "description": "Optional allocation policy. If allocating a shared pool, use {allocation:{minimum_per_subject:1, contribution_share:0.5, category:'civic_work'}}; it changes nothing until a validated settlement behavior runs."},
            },
            "required": ["name", "purpose"],
            "additionalProperties": False,
        },
    },
    "approve_institution": {
        "purpose": "Activate one pending institution after the world-level review accepts it.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {
                "institution": {"type": "string", "description": "The exact visible pending institution name."},
                "reason": {"type": "string", "description": "Short evidence-backed approval reason."},
            },
            "required": ["institution"],
            "additionalProperties": False,
        },
    },
    "revise_institution": {
        "purpose": "Revise one active institution's policy or ledger selectors.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {
                "institution": {"type": "string", "description": "The exact visible active institution name."},
                "policy": {"type": "object", "description": "Replacement allocation policy; omit to keep the current policy."},
                "ledger": {"type": "object", "description": "Replacement ledger selectors; omit to keep the current selectors."},
                "reason": {"type": "string", "description": "The recorded result that justifies the change, 12 to 500 characters."},
            },
            "required": ["institution", "reason"],
            "additionalProperties": False,
        },
    },
    "update_belief": {
        "purpose": "Revise an existing belief by quoting it in previous_statement, or add a belief on a new subject.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {
                "belief": {"type": "string", "description": "The belief statement to create or update."},
                "statement": {"type": "string"},
                "previous_statement": {"type": "string", "description": "Copy the existing belief verbatim for any revision. With confidence alone, keep its wording."},
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                "reason": {"type": "string"},
            },
            "required": ["confidence"],
            "additionalProperties": False,
        },
    },
    "update_goal": {
        "purpose": "Submit a change to the agent's goal or goal progress.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {
                "goal": {"type": "string", "description": "The goal statement to create or update."},
                "statement": {"type": "string"},
                "status": {"type": "string"},
                "priority": {"type": "number", "minimum": 0, "maximum": 1},
            },
            "required": ["statement"],
            "additionalProperties": False,
        },
    },
    "propose_behavior": {
        "purpose": "Propose a small behavior made only from registered actions for validation.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "A short human-readable name for the proposed behavior."},
                "summary": {"type": "string"},
                "goal": {"type": "string"},
                "actions": {"type": "array", "items": {"type": "string"}, "description": "Visible action names in execution order."},
                "entry_conditions": {"type": "array", "items": {"type": "string"}, "description": "Durable predicates only, e.g. actor.alive; [] if none."},
                "success_results": {"type": "array", "items": {"type": "string"}, "description": "Short observable result labels, not sentences that claim unperformed effects."},
                "failure_results": {"type": "array", "items": {"type": "string"}, "description": "Short observable failure labels, not free-form conditions."},
            },
            "required": ["goal", "actions"],
            "additionalProperties": False,
        },
    },
    "propose_entity": {
        "purpose": "Propose a new evidence-backed world entity for Platform validation. God may create people, places, factions, objects, or empty resource nodes needed by the evolving story.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {
                "entity_type": {"type": "string", "description": "agent, or configured type: location, faction, object, material, resource."},
                "name": {"type": "string"},
                "location": {"type": "string", "description": "A visible location name."},
                "state": {"type": "object", "description": "Initial state. A location must include non-empty routes naming existing locations and may include positive route_distances; Platform creates reciprocal route links atomically. For an agent, include role, ultimate_goal, initial_bt_ids, capabilities, needs, inventory, and initial_state with a visible location and status. Platform initializes configured defaults and validates every reference."},
                "description": {"type": "string"},
                "interactions": {"type": "array", "items": {"type": "string"},
                                 "description": "Optional interaction profiles from this world's entity creation catalog."},
            },
            "required": ["entity_type", "name"],
            "additionalProperties": False,
        },
    },
    "propose_definition": {
        "purpose": "Propose a declarative definition.",
        "kind": "intent",
        "parameters": propose_definition_schema(),
    },
    "propose_world_change": {
        "purpose": "Propose an evidence-backed rule, relationship, route connection, existing-faction change, or narrative event. Behavior outcomes own resources and personal/social value changes.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {
                "change_type": {"type": "string", "enum": ["world_property", "rule", "relationship", "route", "faction", "event"], "description": "Choose one change type."},
                "summary": {"type": "string"},
                "scope": {"type": "string"},
                "conditions": {"type": "array", "items": {"type": "string"}},
                "effects": {"type": "array", "items": {"type": "string"}, "description": "Observable effects; a signal only records or wakes, it does not block or hold."},
                "expected_effects": {"type": "array", "items": {"type": "string"}, "description": "Short effects to compare with the next outcome."},
                "evaluation_window_minutes": {"type": "integer", "minimum": 1, "maximum": 43200, "description": "Minutes before God reviews outcomes."},
                "property": {"type": "string"},
                "value": {},
                "rule": {
                    "type": "object",
                    "description": "Declarative policy: signal, deny or behavior_constraint.",
                    "properties": {
                        "id": {"type": "string", "description": "Short unique rule name."},
                        "label": {"type": "string", "description": "Visible policy name."},
                        "description": {"type": "string", "description": "One sentence."},
                        "condition": {"type": "string", "description": "Machine condition, e.g. world[\"water quality\"] < 0.5 or event.recent.facility.inspected == true."},
                        "effect": {"description": "{type: signal|deny|behavior_constraint, ...}. Only a typed effect enforces; prose does not."},
                        "wake": {"type": "array", "items": {"type": "string"}, "description": "Optional roles to wake: god or story."},
                        "behavior_names": {"type": "array", "items": {"type": "string"}, "description": "Visible behavior names; behavior_constraint blocks every listed behavior."},
                        "action_names": {"type": "array", "items": {"type": "string"}, "description": "Visible Action names blocked by a deny effect."},
                    },
                    "required": ["id", "condition", "effect"],
                    "additionalProperties": False,
                },
                "route": {
                    "type": "object",
                    "description": "Connect two visible locations with a weighted edge; travel still takes time.",
                    "properties": {
                        "from": {"type": "string", "description": "Visible origin location."},
                        "to": {"type": "string", "description": "Visible destination location."},
                        "distance": {"type": "number", "minimum": 0.1, "description": "Positive distance units."},
                    },
                    "required": ["from", "to", "distance"],
                    "additionalProperties": False,
                },
                "relationship": {
                    "type": "object",
                    "description": "Record a relationship between two visible participants; never use internal IDs.",
                    "properties": {
                        "from": {"type": "string", "description": "First visible participant."},
                        "to": {"type": "string", "description": "Second visible participant."},
                        "type": {"type": "string", "description": "Relationship kind, e.g. trust."},
                        "description": {"type": "string"},
                        "delta": {"type": "number"},
                    },
                    "required": ["from", "to", "type"],
                    "additionalProperties": False,
                },
                "faction": {"type": "object", "description": "Use visible member or location names."},
            },
            "required": ["change_type", "summary"],
            "additionalProperties": False,
        },
    },
    "propose_story_beat": {
        "purpose": "Activate or propose one grounded story beat.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {
                "beat": {"type": "string", "description": "Copy one visible configured beat exactly, or give a short new label when no configured beat is listed."},
                "audience": {"type": "array", "items": {"type": "string"}, "description": "For an emergent beat, provide at least one exact character name from audience_candidates. A configured beat may use its configured audience."},
                "summary": {"type": "string", "description": "Optional short summary for an emergent beat; when omitted, fact is used as the summary."},
                "fact": {"type": "string", "description": "A short evidence-grounded fact to deliver to the audience and use as the emergent summary when summary is omitted."},
                "goal_hint": {"type": "string", "description": "A short next objective for the audience."},
                "research_source": {"type": "string", "description": "Optional exact visible research source to assign to the audience. The existing generic research behavior is used."},
                "unlock_choices": {"type": "array", "items": {"type": "string"}, "description": "Visible registered behavior choices that carry this beat forward. Use at least one exact executable follow-up when the audience has a next action; do not invent a new BT for a new research object."},
                "reason": {"type": "string"},
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    "wait": {
        "purpose": "End this bounded session without changing the world.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {
                "reason": {"type": "string", "maxLength": 240},
                "assessment": {
                    "type": "object", "required": ["state"], "additionalProperties": False,
                    "properties": {
                        "state": {"enum": ["existing_path", "blocked", "already_done"]},
                        "actor_id": {"type": "string"}, "behavior_id": {"type": "string"},
                        "receipt_id": {"type": "integer"}, "wake_observation": {"type": "integer", "minimum": 0},
                        "condition": {"type": "string", "maxLength": 240},
                    },
                },
            },
            "required": [],
            "additionalProperties": False,
        },
    },
}

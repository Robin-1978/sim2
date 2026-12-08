"""Compose the prompt sections for one role and fit the result into its size limit."""

from __future__ import annotations

import json
from typing import Any

from .compaction import context_metrics, fit_to_limit, missing_sections, section_sizes, strip_world_scaffolding
from .sections_character import (
    activity_lines,
    character_lines,
    directive_lines,
    executable_behavior_lines,
    knowledge_lines,
    reflection_lines,
    registered_action_lines,
    scene_lines,
    violation_lines,
)
from .sections_common import (
    institution_lines,
    interaction_lines,
    protocol_lines,
    session_lines,
    world_rule_lines,
    world_state_lines,
)
from .sections_structure import structure_lines
from .sections_narrative import open_question_lines, recent_history_lines, narrative_lines
from ...world.evolution.prompt_sections import DEFAULT_PROMPT_SECTIONS


def _project_lines(context: dict[str, Any]) -> list[str]:
    project = context.get("project_view")
    if not project:
        return []
    brief = json.dumps(project, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return ["<project_view>", brief, "</project_view>"]


def _configured_section_lines(context: dict[str, Any], task: str, profile: str) -> list[str]:
    """Render the section list compiled by the Platform-side agent bridge."""

    role = str(context.get("role") or "agent_decision")
    sections = context.get("prompt_sections") or DEFAULT_PROMPT_SECTIONS.get(profile, ())
    renderers = {
        "protocol": lambda: protocol_lines(context),
        "world_state": lambda: world_state_lines(context),
        "project": lambda: _project_lines(context),
        "world_history": lambda: recent_history_lines(context),
        "world_questions": lambda: open_question_lines(context),
        "interaction": lambda: interaction_lines(context),
        "world_rules": lambda: world_rule_lines(context),
        "character": lambda: character_lines(context),
        "scene": lambda: scene_lines(context),
        "knowledge": lambda: knowledge_lines(context, role),
        "directives": lambda: directive_lines(context),
        "activity": lambda: activity_lines(context),
        "violations": lambda: violation_lines(context),
        "reflection": lambda: reflection_lines(context) if role == "agent_reflection" else [],
        "structure": lambda: structure_lines(context),
        "narrative": lambda: narrative_lines(context),
        "institutions": lambda: institution_lines(context, profile),
        "executable_behaviors": lambda: executable_behavior_lines(context) if role == "agent_decision" else [],
        "registered_actions": lambda: registered_action_lines(context) if role == "agent_reflection" else [],
        "session": lambda: session_lines(context, task, role),
    }
    unknown = [name for name in sections if name not in renderers]
    if unknown:
        raise ValueError("unknown prompt section(s): " + ", ".join(unknown))
    lines: list[str] = []
    for name in sections:
        lines.extend(renderers[name]())
    return lines


def _render_sections(context: dict[str, Any], task: str) -> str:
    role = context.get("role", "agent_decision")
    prompt_profile = context.get("prompt_profile") or role
    lines: list[str] = []
    if "task_briefing" in context:
        lines.extend(protocol_lines(context))
        lines.extend(world_state_lines(context))
        briefing = context["task_briefing"]
        brief = briefing if isinstance(briefing, str) else json.dumps(briefing, ensure_ascii=False, separators=(",", ":"))
        lines.extend(["<task_briefing>", brief.replace("<", "\\u003c").replace(">", "\\u003e"), "</task_briefing>"])
        lines.extend(session_lines(context, task, role))
        return "\n".join(lines)
    if "role_brief" in context:
        lines.extend(protocol_lines(context))
        lines.extend(world_state_lines(context))
        brief = json.dumps(context["role_brief"], ensure_ascii=False, indent=2).replace("<", "\\u003c").replace(">", "\\u003e")
        lines.extend(["<role_brief>", brief, "</role_brief>"])
        lines.extend(session_lines(context, task, role))
        return "\n".join(lines)
    if (profile := context.get("role_profile")) and profile["name"] != role:
        lines.extend(["<role_profile>", json.dumps(profile, ensure_ascii=False).replace("<", "\\u003c"), "</role_profile>"])
    lines.extend(_configured_section_lines(context, task, prompt_profile))
    return strip_world_scaffolding("\n".join(lines), prompt_profile)


def default_context_chars(role: str) -> int:
    return 20000 if role in {"planning", "structure", "narrative"} else 16000


def render_context_with_metrics(
    context: dict[str, Any],
    task: str,
    *,
    max_chars: int | None = None,
    max_tokens: int | None = None,
    protect_required: bool = False,
) -> tuple[str, dict[str, Any]]:
    """Render the prompt and return the exact text plus its budget metrics."""

    role = context.get("role", "agent_decision")
    profile = context.get("prompt_profile") or role
    world_projection = profile in {"planning", "structure", "narrative"}
    if max_chars is None:
        # World reviewers carry catalogs, trends and proposal contracts; the
        # old one-size character budget silently evicted their evidence.
        max_chars = default_context_chars(profile)
    rendered = _render_sections(context, task)
    required: set[str] = set()
    if profile == "structure" and context.get("world_index"):
        required.update(("evolution_trigger", "season_plan", "world_growth_ledger", "world_behavior_catalog", "world_action_catalog"))
    if protect_required:
        required.update((
            "protocol", "platform_rules", "allowed_intents_and_tools", "world_state", "decision", "interaction_history",
            "triggering_evidence", "decision_briefs", "evolution_trigger", "season_plan", "platform_correction",
            "executable_behaviors", "access_authority", "denial_memory", "active_execution",
            "outcome_review", "incoming_interaction", "interaction", "story_state", "rule_condition_fields",
            "role_brief", "role_profile", "task_briefing", "project_view",
        ))
        if profile == "structure":
            required.add("world_proposal_contract")
        if role == "agent_decision" and context.get("self") and not context.get("interaction"):
            required.update(("self", "state_attributes", "needs_and_state"))
        if role in {"agent_decision", "agent_reflection"} and any((context.get("identity") or {}).values()):
            required.add("identity")
        if role == "agent_reflection" and context.get("memories"):
            required.add("knowledge_and_memory")
        if profile == "narrative" and context.get("validated_source"):
            required.add("validated_source")
            if context.get("audience_candidates"):
                required.add("audience_candidates")
        if context.get("open_trade_offers") and (context.get("interaction") or {}).get("offer_id"):
            required.add("open_trade_offers")
    visible_required = frozenset(required & set(section_sizes(rendered))) if required else frozenset()
    fitted = fit_to_limit(rendered, profile, max_chars, max_tokens=max_tokens, required_sections=visible_required if protect_required else frozenset())
    history = context.get("interaction_history") or []
    if protect_required and len(history) > 2 and missing_sections(fitted, visible_required):
        # Native requests retain the latest tool exchange separately. In the
        # rendered snapshot, keep its latest entries and platform correction
        # when older exchanges would displace the current task.
        reduced = _render_sections({**context, "interaction_history": history[-2:]}, task)
        fitted = fit_to_limit(reduced, profile, max_chars, max_tokens=max_tokens, required_sections=visible_required)
    metrics = context_metrics(
        rendered,
        fitted,
        role=role,
        max_chars=max_chars,
        max_tokens=max_tokens,
    )
    if required:
        metrics["required_sections"] = sorted(visible_required)
        metrics["omitted_required"] = missing_sections(fitted, visible_required)
    return fitted, metrics


def render_context(
    context: dict[str, Any],
    task: str,
    *,
    max_chars: int | None = None,
    max_tokens: int | None = None,
) -> str:
    """Render a stable XML-like prefix followed by dynamic Agent state.

    The system policy and native tool schemas are stable.  This user message
    puts static protocol/tool explanations first, dynamic world state next,
    the current decision at the end, and appends ReAct history last.
    """

    return render_context_with_metrics(context, task, max_chars=max_chars, max_tokens=max_tokens)[0]

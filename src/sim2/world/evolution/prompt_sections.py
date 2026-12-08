"""Stable names for configured prompt projections."""

PROMPT_SECTION_NAMES = (
    "protocol",
    "world_state",
    "project",
    "world_history",
    "world_questions",
    "interaction",
    "world_rules",
    "character",
    "scene",
    "knowledge",
    "directives",
    "activity",
    "violations",
    "reflection",
    "structure",
    "narrative",
    "institutions",
    "executable_behaviors",
    "registered_actions",
    "session",
)

DEFAULT_PROMPT_SECTIONS = {
    "agent_decision": (
        "protocol", "world_state", "project", "interaction", "world_rules", "character",
        "scene", "knowledge", "directives", "activity", "violations", "institutions",
        "executable_behaviors", "session",
    ),
    "agent_reflection": (
        "protocol", "world_state", "project", "interaction", "world_rules", "character",
        "scene", "knowledge", "directives", "activity", "violations", "reflection",
        "institutions", "registered_actions", "session",
    ),
    "planning": (
        "protocol", "world_state", "project", "world_history", "world_questions", "interaction",
        "world_rules", "character", "scene", "knowledge", "directives", "activity",
        "violations", "institutions", "session",
    ),
    "structure": (
        "protocol", "world_state", "project", "world_history", "world_questions", "interaction",
        "world_rules", "character", "scene", "knowledge", "directives", "activity",
        "violations", "structure", "institutions", "session",
    ),
    "narrative": (
        "protocol", "world_state", "project", "world_history", "world_questions", "interaction",
        "world_rules", "character", "scene", "knowledge", "directives", "activity",
        "violations", "narrative", "institutions", "session",
    ),
}

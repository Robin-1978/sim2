"""Function schemas for the creation-time WorldBuilder session."""

from ..platform.instances.service import world_template_schema
from ..world.schema_text import concise_schema, concise_text


TOOLS = {
    "validate_world_template": {
        "purpose": "Validate a declarative world template without creating an instance.",
        "kind": "read",
        "parameters": {
            "type": "object",
            "properties": {
                "template": {**world_template_schema(), "description": "Complete declarative template."},
                "opening_check": {
                    "type": "object", "description": "When the brief specifies a numeric world outcome, verify its change during opening execution.",
                    "properties": {"property": {"type": "string"}, "direction": {"type": "string", "enum": ["increase", "decrease"]}},
                    "required": ["property", "direction"], "additionalProperties": False,
                },
            },
            "required": ["template"],
            "additionalProperties": False,
        },
    },
    "submit_world_template": {
        "purpose": "Submit a validated world template for a new SQLite instance.",
        "kind": "intent",
        "parameters": {
            "type": "object",
            "properties": {
                "digest": {"type": "string", "description": "Copy the digest from successful validation."},
                "template": {"type": "object", "description": "Alternatively repeat the exact validated template."},
            },
            "anyOf": [{"required": ["digest"]}, {"required": ["template"]}],
            "additionalProperties": False,
        },
    },
}


def native_tool(name: str) -> dict:
    definition = TOOLS[name]
    return {"type": "function", "function": {
        "name": name,
        "description": concise_text(definition["purpose"]),
        "parameters": concise_schema(definition["parameters"]),
    }}

import json

import pytest

from sim2.agents.engine import AgentEngine, AgentTask, AgentTool


RESULT_SCHEMA = {
    "type": "object", "properties": {"amount": {"type": "integer"}},
    "required": ["amount"], "additionalProperties": False,
}
EMPTY_ARGUMENTS = {"type": "object", "properties": {}, "additionalProperties": False}


@pytest.mark.parametrize("native", [True, False])
def test_standalone_agent_reads_a_tool_and_corrects_invalid_output(native):
    called = []

    def read_amount(arguments):
        called.append(arguments)
        return {"amount": 12}

    class NativeProvider:
        def complete_json(self, *, system, context, messages, tools, role):
            assert (system, role) == ("Read the amount and return JSON.", "reporter")
            assert tools[0]["function"]["name"] == "read_amount"
            if len(messages) == 2:
                return {"tool_calls": [{
                    "id": "read", "type": "function",
                    "function": {"name": "read_amount", "arguments": "{}"},
                }]}
            if messages[-1]["role"] == "tool":
                assert messages[-1]["tool_call_id"] == "read"
                assert json.loads(messages[-1]["content"]) == {"amount": 12}
                return {"amount": "12"}
            assert "output_schema" in messages[-1]["content"]
            return {"amount": 12}

    class ContextProvider:
        def complete_json(self, *, system, context):
            if "Latest conversation exchange:" not in context:
                assert "Available functions:" in context and "read_amount" in context
                return {"tool": "read_amount"}
            if "output_schema" not in context:
                assert "Tool results:" in context and "12" in context
                return {"amount": "12"}
            return {"amount": 12}

    turn = AgentEngine(NativeProvider() if native else ContextProvider()).run(AgentTask(
        system="Read the amount and return JSON.", context="Produce the amount report.",
        tools=(AgentTool("read_amount", "Read the recorded amount.", EMPTY_ARGUMENTS, read_amount),),
        output_schema=RESULT_SCHEMA, role="reporter",
    ))

    assert turn.result == {"status": "accepted", "output": {"amount": 12}}
    assert (turn.role, turn.iterations) == ("reporter", 3)
    assert called == [{}]


def test_standalone_agent_bounds_tool_batch_and_omits_tools_after_budget():
    invoked = []
    tool = AgentTool("count", "Count one.", EMPTY_ARGUMENTS, lambda args: invoked.append(args) or {"count": 1})

    class Provider:
        def complete_json(self, *, system, context, tools, messages):
            if tools:
                return {"tool_uses": [{"name": "count"}, {"name": "count"}, {"name": "undeclared"}]}
            assert "tool_budget" in messages[-1]["content"]
            return {"amount": 1}

    turn = AgentEngine(Provider()).run(AgentTask("Count.", "Count once.", (tool,), RESULT_SCHEMA, max_tool_calls=1))

    assert invoked == [{}]
    assert turn.result["output"] == {"amount": 1}

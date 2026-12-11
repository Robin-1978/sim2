"""Authored camp orders and the idle worker's single-order priority selector."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, PrivateAttr, model_validator

from ...dsl.evaluation import evaluate_tree
from ...dsl.expressions import BinaryExpression, LiteralExpression, ReferenceExpression, UnaryExpression, parse_expression
from ..behavior.plan import compile_behavior_plan
from ..library import load_library


FACT_TYPES = {
    "camp.grain": int, "camp.wood": int, "camp.workers": int,
    "camp.committed_wagons": int, "camp.committed_guards": int, "camp.can_recruit_guard": bool,
    "worker.at_home": bool, "season.elapsed": int, "season.valley": bool,
}


def predicate_type(node: object) -> type:
    if isinstance(node, ReferenceExpression) and node.path in FACT_TYPES:
        return FACT_TYPES[node.path]
    if isinstance(node, LiteralExpression) and type(node.value) in (int, bool):
        return type(node.value)
    if isinstance(node, UnaryExpression) and node.operator == "not" and predicate_type(node.operand) is bool:
        return bool
    if isinstance(node, BinaryExpression):
        left, right = predicate_type(node.left), predicate_type(node.right)
        if left is right and (node.operator in {"==", "!="}
                or left is int and node.operator in {"<", "<=", ">", ">="}
                or left is bool and node.operator in {"and", "or"}):
            return bool
    raise ValueError(f"Invalid camp predicate operand: {node}")


def matches(expression: str, facts: dict) -> bool:
    return evaluate_tree(parse_expression(expression), facts.__getitem__, lambda path, index: None) is True


class CampDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CampAction(CampDefinition):
    label: str = Field(min_length=1)
    requires: str = "true"

    @property
    def entry_condition(self) -> str:
        return self.requires


class Collect(CampAction):
    primitive: Literal["collect"]
    resource: Literal["grain", "wood"]
    until_stock: PositiveInt

    @property
    def entry_condition(self) -> str:
        return f"({self.requires}) and camp.{self.resource} < {self.until_stock}"

    def parameters(self, home: str) -> dict:
        return {"target": home, "resource": self.resource, "repeat": True, "until_stock": self.until_stock}


class Train(CampAction):
    primitive: Literal["train"]
    kind: Literal["worker", "guard", "wagon"]

    def parameters(self, home: str) -> dict:
        return {"kind": self.kind}


class Branch(CampDefinition):
    when: str
    action: str


class CampProgram(CampDefinition):
    @model_validator(mode="before")
    @classmethod
    def expand_library(cls, value):
        if isinstance(value, dict) and value.get("use") == "standard" and set(value) == {"use"}:
            return {**load_library("rts_camp.yaml"), "native_commands": True}
        return value

    native_commands: bool = False
    actions: dict[str, Annotated[Collect | Train, Field(discriminator="primitive")]] = Field(min_length=1)
    behavior_trees: dict[Literal["idle", "expand_convoy", "staff_defense"], Annotated[tuple[Branch, ...], Field(min_length=1)]]
    _plans: dict[str, list[dict]] = PrivateAttr(default_factory=dict)

    @model_validator(mode="after")
    def compile_selectors(self) -> CampProgram:
        if "idle" not in self.behavior_trees:
            raise ValueError("Camp orders require an idle worker selector")
        definitions = {key: order.model_dump() for key, order in self.actions.items()}
        expressions = [order.requires for order in self.actions.values()]
        for name, selector in self.behavior_trees.items():
            branches = []
            for branch in selector:
                if branch.action not in self.actions:
                    raise ValueError(f"Unknown camp action: {branch.action}")
                expressions.append(branch.when)
                branches.append({"type": "sequence", "children": [
                    {"type": "condition", "expression": branch.when},
                    {"type": "condition", "expression": self.actions[branch.action].entry_condition},
                    {"type": "action", "action_id": branch.action},
                ]})
            behavior = {"nodes": [{"type": "selector", "children": branches}]}
            self._plans[name] = compile_behavior_plan(name, {name: behavior}, definitions)
        for expression in expressions:
            if predicate_type(parse_expression(expression)) is not bool:
                raise ValueError(f"Camp predicate must return a boolean: {expression}")
        return self

    def choose(self, name: str, facts: dict) -> str:
        steps = self._plans[name]
        cursor = 0
        while cursor < len(steps):
            step = steps[cursor]
            if "action_id" in step:
                return step["action_id"]
            if step["type"] == "jump":
                cursor = step["to"]
            elif matches(step["expression"], facts):
                cursor += 1
            else:
                cursor = step.get("on_failure", len(steps))
        return ""

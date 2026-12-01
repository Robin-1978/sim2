"""A tiny, world-neutral expression parser for declarative predicates.

The world package owns the names that may appear in a path.  This module only
owns syntax and produces a safe expression tree; it never resolves or executes
a path.  Runtime evaluators supply the path resolver and therefore keep world
state access behind their existing permission and projection boundaries.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Iterator


class ExpressionSyntaxError(ValueError):
    """Raised when a configured expression is outside the supported grammar."""


class Expression:
    """Marker base class for the expression IR."""


@dataclass(frozen=True)
class LiteralExpression(Expression):
    value: Any


@dataclass(frozen=True)
class ReferenceExpression(Expression):
    path: str


@dataclass(frozen=True)
class IndexedReference(Expression):
    path: str
    key: LiteralExpression | ReferenceExpression


@dataclass(frozen=True)
class UnaryExpression(Expression):
    operator: str
    operand: Expression


@dataclass(frozen=True)
class BinaryExpression(Expression):
    operator: str
    left: Expression
    right: Expression


@dataclass(frozen=True)
class NumericCall(Expression):
    function: str
    arguments: tuple[Expression, ...]


@dataclass(frozen=True)
class _Token:
    kind: str
    text: str
    position: int


# Bare words intentionally allow Unicode, colon and hyphen.  They are data
# keys/labels from a world package, not Python identifiers. A hyphen before
# a number or a qualified operand starts subtraction. Quote ambiguous keys.
_TOKEN_RE = re.compile(
    r"""
    (?P<space>\s+)
    |(?P<string>\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')
    |(?P<number>(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)
    |(?P<operator>==|!=|>=|<=|>|<|\+|-|\*|/|\(|\)|\[|\]|,)
    |(?P<word>(?:[^\s()\[\],=!<>+*/-]|-(?!\d|[\w:]+\.|(?:min|max|floor)\s*\()(?=[\w:]))+)
    """,
    re.VERBOSE | re.UNICODE,
)


def _tokens(source: str) -> Iterator[_Token]:
    position = 0
    while position < len(source):
        match = _TOKEN_RE.match(source, position)
        if match is None:
            raise ExpressionSyntaxError(f"unexpected character at position {position}")
        position = match.end()
        kind = match.lastgroup
        if kind == "space":
            continue
        if kind == "operator":
            yield _Token("operator", match.group(kind), match.start())
        else:
            yield _Token(kind or "", match.group(kind), match.start())
    yield _Token("eof", "", len(source))


# A word with dotted segments (``context.limit``, ``supply.level``) names a
# value; a bare word without a dot (``pathfinder``) is a label.  The syntax
# alone decides, so a world may introduce any root without touching the parser:
# the evaluator resolves the path and treats an unknown one as unavailable.
_DOTTED_PATH = re.compile(r"[^\W\d][\w:\-]*(?:\.[\w:\-]+)+", re.UNICODE)
_INDEXED_PATHS = frozenset({"world", "actor.inventory", "actor.state", "actor.needs", "actor.need", "target.inventory", "target.state"})


def _looks_like_reference(value: str) -> bool:
    return _DOTTED_PATH.fullmatch(value) is not None


class _Parser:
    def __init__(self, source: str):
        self.source = source
        self.items = list(_tokens(source))
        self.index = 0

    def current(self) -> _Token:
        return self.items[self.index]

    def advance(self) -> _Token:
        token = self.current()
        self.index += 1
        return token

    def accept(self, *, kind: str | None = None, text: str | None = None) -> _Token | None:
        token = self.current()
        if kind is not None and token.kind != kind:
            return None
        if text is not None and token.text != text:
            return None
        self.index += 1
        return token

    def expect(self, *, kind: str | None = None, text: str | None = None) -> _Token:
        token = self.accept(kind=kind, text=text)
        if token is None:
            expected = text or kind or "token"
            actual = self.current().text or "end of expression"
            raise ExpressionSyntaxError(f"expected {expected} at position {self.current().position}, got {actual!r}")
        return token

    def parse(self) -> Expression:
        if self.current().kind == "eof":
            raise ExpressionSyntaxError("expression is empty")
        result = self.parse_or()
        if self.current().kind != "eof":
            raise ExpressionSyntaxError(f"unexpected token {self.current().text!r} at position {self.current().position}")
        return result

    def parse_or(self) -> Expression:
        result = self.parse_and()
        while self.accept(kind="word", text="or"):
            result = BinaryExpression("or", result, self.parse_and())
        return result

    def parse_and(self) -> Expression:
        result = self.parse_not()
        while self.accept(kind="word", text="and"):
            result = BinaryExpression("and", result, self.parse_not())
        return result

    def parse_not(self) -> Expression:
        if self.accept(kind="word", text="not"):
            return UnaryExpression("not", self.parse_not())
        return self.parse_comparison()

    def parse_comparison(self) -> Expression:
        left = self.parse_additive(reference=True)
        token = self.current()
        if token.kind == "operator" and token.text in {"==", "!=", ">=", "<=", ">", "<"}:
            operator = self.advance().text
            return BinaryExpression(operator, left, self.parse_additive(reference=False))
        if token.kind == "word" and token.text in {"in", "not_in"}:
            operator = self.advance().text
            return BinaryExpression(operator, left, self.parse_primary(reference=False, collection=True))
        return left

    def parse_additive(self, *, reference: bool) -> Expression:
        result = self.parse_multiplicative(reference=reference)
        while self.current().kind == "operator" and self.current().text in {"+", "-"}:
            operator = self.advance().text
            result = BinaryExpression(operator, result, self.parse_multiplicative(reference=False))
        return result

    def parse_multiplicative(self, *, reference: bool) -> Expression:
        result = self.parse_unary(reference=reference)
        while self.current().kind == "operator" and self.current().text in {"*", "/"}:
            operator = self.advance().text
            result = BinaryExpression(operator, result, self.parse_unary(reference=False))
        return result

    def parse_unary(self, *, reference: bool) -> Expression:
        if self.current().kind == "operator" and self.current().text in {"+", "-"}:
            operator = self.advance().text
            return UnaryExpression(operator, self.parse_unary(reference=reference))
        return self.parse_primary(reference=reference)

    def parse_primary(self, *, reference: bool, collection: bool = False) -> Expression:
        if self.accept(kind="operator", text="("):
            result = self.parse_or()
            self.expect(kind="operator", text=")")
            return result
        if collection and self.accept(kind="operator", text="["):
            values: list[Expression] = []
            if not self.accept(kind="operator", text="]"):
                while True:
                    values.append(self.parse_primary(reference=False))
                    if self.accept(kind="operator", text="]"):
                        break
                    self.expect(kind="operator", text=",")
            return LiteralExpression(tuple(item.value if isinstance(item, LiteralExpression) else item for item in values))
        token = self.advance()
        if token.kind == "string":
            if token.text.startswith('"'):
                try:
                    return LiteralExpression(json.loads(token.text))
                except json.JSONDecodeError as exc:
                    raise ExpressionSyntaxError(f"invalid string at position {token.position}") from exc
            inner = token.text[1:-1]
            return LiteralExpression(inner.replace("\\'", "'").replace("\\\\", "\\"))
        if token.kind == "number":
            try:
                number: int | float = float(token.text) if any(char in token.text for char in ".eE") else int(token.text)
            except ValueError as exc:
                raise ExpressionSyntaxError(f"invalid number at position {token.position}") from exc
            return LiteralExpression(number)
        if token.kind != "word":
            raise ExpressionSyntaxError(f"expected value at position {token.position}")
        if self.accept(kind="operator", text="("):
            if token.text not in {"min", "max", "floor"}:
                raise ExpressionSyntaxError(f"unsupported function at position {token.position}")
            arguments = [self.parse_additive(reference=True)]
            while self.accept(kind="operator", text=","):
                arguments.append(self.parse_additive(reference=True))
            self.expect(kind="operator", text=")")
            if token.text == "floor" and len(arguments) != 1:
                raise ExpressionSyntaxError("floor expects one argument")
            return NumericCall(token.text, tuple(arguments))
        if self.accept(kind="operator", text="["):
            if token.text not in _INDEXED_PATHS:
                raise ExpressionSyntaxError(f"unsupported indexed path at position {token.position}")
            key = self.parse_primary(reference=True)
            if not (
                isinstance(key, LiteralExpression) and isinstance(key.value, str)
                or isinstance(key, ReferenceExpression) and key.path.startswith("context.")
            ):
                raise ExpressionSyntaxError(f"expected a quoted key or context path at position {token.position}")
            self.expect(kind="operator", text="]")
            return IndexedReference(token.text, key)
        if token.text == "true":
            return LiteralExpression(True)
        if token.text == "false":
            return LiteralExpression(False)
        if token.text in {"null", "none"}:
            return LiteralExpression(None)
        if reference or _looks_like_reference(token.text):
            return ReferenceExpression(token.text)
        return LiteralExpression(token.text)


def parse_expression(source: str) -> Expression:
    """Parse one expression into an immutable tree shared by all bindings."""

    return _parse_expression(str(source or "").strip())


@lru_cache(maxsize=4096)
def _parse_expression(source: str) -> Expression:
    return _Parser(source).parse()


@lru_cache(maxsize=1024)
def numeric_formula(source: str, roots: tuple[str, ...]) -> Expression:
    """Compile the arithmetic subset and check where this consumer can read values."""
    tree = parse_expression(source)

    def check(node: Expression) -> None:
        if isinstance(node, LiteralExpression) and type(node.value) in (int, float):
            return
        if isinstance(node, ReferenceExpression) and node.path.partition(".")[0] in roots and "." in node.path:
            return
        if isinstance(node, IndexedReference) and node.path in roots and isinstance(node.key, LiteralExpression):
            return
        if isinstance(node, NumericCall):
            for argument in node.arguments:
                check(argument)
            return
        if isinstance(node, UnaryExpression) and node.operator in {"+", "-"}:
            check(node.operand)
            return
        if isinstance(node, BinaryExpression) and node.operator in {"+", "-", "*", "/"}:
            check(node.left)
            check(node.right)
            return
        raise ExpressionSyntaxError(f"expected arithmetic over numeric values from {', '.join(roots)}")

    check(tree)
    return tree


def bind_condition_parameters(source: str, parameters: dict[str, Any]) -> str:
    """Bind explicit Action arguments in an inherited predicate, preserving ambient context."""
    if not isinstance(source, str):
        raise ExpressionSyntaxError("inherited action condition must be a string")
    if "context.args." not in source:
        return source
    fragments = []
    end = 0
    for token in _tokens(source):
        if token.kind != "word" or not token.text.startswith("context.args."):
            continue
        key = token.text.removeprefix("context.args.")
        if key not in parameters:
            raise ExpressionSyntaxError(f"inherited condition requires a binding for {key}")
        value = parameters[key]
        if isinstance(value, str) and value.startswith("context."):
            if not _DOTTED_PATH.fullmatch(value):
                raise ExpressionSyntaxError(f"invalid context reference for {key}")
            operand = value
        else:
            if value is not None and not isinstance(value, (bool, str, int, float)):
                raise ExpressionSyntaxError(f"condition parameter {key} must be a scalar")
            operand = json.dumps(value, ensure_ascii=False, allow_nan=False)
        fragments.extend((source[end:token.position], operand))
        end = token.position + len(token.text)
    return "".join([*fragments, source[end:]])


def reference_paths(tree: Expression) -> Iterator[str]:
    """Yield references to validate, excluding quoted scalar values."""

    if isinstance(tree, ReferenceExpression):
        yield tree.path
    elif isinstance(tree, IndexedReference):
        if isinstance(tree.key, LiteralExpression):
            yield f"{tree.path}.{tree.key.value}"
        else:
            yield tree.key.path
    elif isinstance(tree, UnaryExpression):
        yield from reference_paths(tree.operand)
    elif isinstance(tree, BinaryExpression):
        yield from reference_paths(tree.left)
        yield from reference_paths(tree.right)
    elif isinstance(tree, NumericCall):
        for argument in tree.arguments:
            yield from reference_paths(argument)
    elif isinstance(tree, LiteralExpression) and isinstance(tree.value, tuple):
        for item in tree.value:
            if isinstance(item, Expression):
                yield from reference_paths(item)

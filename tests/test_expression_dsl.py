from __future__ import annotations

import pytest

from sim2.world.actions.conditions import ConditionEngine
from sim2.world.actions.effects import EffectPipeline
from sim2.dsl.expressions import BinaryExpression, ExpressionSyntaxError, LiteralExpression, ReferenceExpression, parse_expression


def test_condition_parser_preserves_precedence_and_parentheses() -> None:
    tree = parse_expression("actor.state.energy < 10 or actor.alive and not actor.stunned")
    assert isinstance(tree, BinaryExpression)
    assert tree.operator == "or"

    engine = ConditionEngine()
    agent = {"initial_state": {"energy": 20, "conditions": [], "status": "alive"}, "needs": {}, "inventory": {}}
    assert engine.evaluate("actor.state.energy < 10 or actor.alive and not actor.stunned", agent=agent)
    assert not engine.evaluate("(actor.state.energy < 10 or actor.alive) and actor.stunned", agent=agent)


def test_condition_parser_handles_configured_paths_literals_and_tri_state() -> None:
    engine = ConditionEngine()
    agent = {
        "role": "pathfinder",
        "faction_ids": ["watch"],
        "initial_state": {"location_id": "old_well", "status": "alive", "conditions": []},
        "needs": {"hydration": 2},
        "inventory": {},
    }
    context = {"destination_id": "old_well", "hydration_alert_threshold": 5}
    assert engine.evaluate("actor.role == pathfinder", agent=agent, context=context)
    assert engine.evaluate("actor.faction_id not_in [root_keepers]", agent=agent, context=context)
    assert engine.evaluate("actor.state.location_id == context.destination_id", agent=agent, context=context)
    assert engine.evaluate("actor.need.hydration <= context.hydration_alert_threshold", agent=agent, context=context)
    assert engine.evaluate_known("actor.unknown_field", agent=agent) is None


def test_dotted_operands_are_references_whatever_their_root() -> None:
    """The parser keeps no vocabulary of roots: dotted words are values, bare words are labels."""

    comparison = parse_expression("actor.state.fuel < supply.level")
    assert comparison.right == ReferenceExpression("supply.level")
    arithmetic = parse_expression("actor.state.fuel - burn.rate > 0")
    assert arithmetic.left.right == ReferenceExpression("burn.rate")
    membership = parse_expression("actor.role in [pilot, navigator]")
    assert membership.right.value == ("pilot", "navigator")
    assert parse_expression("actor.role == pathfinder").right == LiteralExpression("pathfinder")
    assert parse_expression('actor.role == "relay.keeper"').right == LiteralExpression("relay.keeper")
    assert parse_expression("actor.state.depth > 2.5").right == LiteralExpression(2.5)


def test_a_world_supplied_root_resolves_and_an_undeclared_one_fails_validation() -> None:
    engine = ConditionEngine()
    agent = {"initial_state": {"fuel": 20, "conditions": [], "status": "alive"}, "needs": {}, "inventory": {}}
    assert engine.evaluate("actor.state.fuel < supply.level", agent=agent, context={"supply": {"level": 50}})
    assert not engine.evaluate("actor.state.fuel < supply.level", agent=agent, context={"supply": {"level": 5}})
    # Without the value the comparison is false, never a string compare against the path text.
    assert not engine.evaluate("actor.state.fuel < supply.level", agent=agent)
    # Authoring-time validation reports the unknown root instead of treating it as a string.
    assert engine.evaluate_known("actor.state.fuel < supply.level", agent=agent) is None
    assert engine.evaluate_known("actor.state.fuel < context.limit", agent=agent, context={"limit": 50}) is True


def test_effect_formula_rejects_a_reference_root_it_cannot_resolve() -> None:
    effects = EffectPipeline()
    agent = {"combat_stats": {"attack_power": 9}, "initial_state": {}, "inventory": {}}
    assert effects._formula("actor.attack_power + weapon.bonus", agent, {"weapon": {"bonus": 3}}) == 12
    assert effects._formula("actor.attack_power + tool.bonus", agent, {"tool": {"bonus": 3}}) == 0


def test_expression_parser_rejects_code_and_unsupported_syntax() -> None:
    for expression in ("__import__('os').system('id')", "actor.state.energy; SQL", "actor.state.energy ** 2"):
        with pytest.raises(ExpressionSyntaxError):
            parse_expression(expression)


def test_cached_expression_reuses_one_tree_for_independent_bindings() -> None:
    expression = "world[context.slot] == null"
    assert parse_expression(expression) is parse_expression(f" {expression} ")
    engine = ConditionEngine()
    world = {"open": None, "closed": 1}
    assert engine.evaluate(expression, agent={}, world=world, context={"slot": "open"})
    assert not engine.evaluate(expression, agent={}, world=world, context={"slot": "closed"})
    assert engine.evaluate("world.placeholder != 'ready'", agent={}, world={"placeholder": 0})
    assert engine.evaluate_known("actor.alive and (", agent={}) is False


def test_effect_formula_uses_the_same_restricted_expression_ir() -> None:
    effects = EffectPipeline()
    agent = {"combat_stats": {"attack_power": 9}, "initial_state": {}, "inventory": {}}
    assert effects._formula("(actor.attack_power + 3) * target.defense / 2", agent, {"defense": 2}) == 12
    assert effects._formula("target.defense / 0", agent, {"defense": 2}) == 0
    assert effects._formula("actor.attack_power.__class__", agent, {}) == 0


def test_inherited_action_parameters_bind_operands_and_keep_literal_text():
    from sim2.world.behavior.bindings import departure_conditions
    from sim2.world.definition_compiler import compile_definition_shape

    _, errors = compile_definition_shape("action", "Drink", {
        "parameters": {"stock": "string"}, "preconditions": ["world[context.args.stok] > 0"],
    })
    assert any("context.args.stok must name a declared Action parameter" in error for error in errors)
    here = "actor.state.location_id == context.args.site"
    stock = "world[context.args.stock] >= context.args.units"
    quoted = """context.location_id != 'context.args.site'"""
    args = {"site": "north_shed", "stock": "tea", "units": "context.requested", "location_id": "elsewhere"}
    assert departure_conditions([here, stock, quoted], "north_shed", args) == [
        'world["tea"] >= context.requested', quoted,
    ]
    with pytest.raises(ExpressionSyntaxError, match="binding for stock"):
        departure_conditions([stock], None, {"units": 2})


def test_reservations_evaluate_only_numeric_world_operands():
    from sim2.world.reservation_amounts import reserve_amount, reserve_formula

    world = {"price": 6, "units": 2, "enabled": True}
    assert reserve_amount('floor(min(world["price"], 10) * world.units / 3)', world) == 4
    for expression in ("3 + 1 / 0", "3 + world.missing", "3 + world.enabled", "max(1, 10 / 0)", "1 / 2"):
        assert reserve_amount(expression, world) is None
    for expression in ("world.price > 0", "2 + true", "'3'", "actor.inventory.coin", "world[context.stock]"):
        with pytest.raises(ExpressionSyntaxError):
            reserve_formula(expression)


def test_attribute_formulas_use_the_same_numeric_functions_and_validation():
    from sim2.world.definition_compiler import effect_payload_error

    effect = {"type": "attribute_delta", "attribute": "energy", "formula": "min(10, floor(actor.power / 2))"}
    assert effect_payload_error(effect) is None
    assert EffectPipeline._formula(effect["formula"], {"initial_state": {"power": 9}}, {}) == 4
    assert effect_payload_error({**effect, "formula": "world.price + 1"})
    assert EffectPipeline._formula("2 + target.defense / 0", {}, {"defense": 4}) == 2


def test_quote_operators_and_bound_quantity():
    from sim2.world.reservation_amounts import reservation_errors, reserve_amount

    spec = {"units": {"type": "integer", "minimum": 1, "maximum": 4}}
    world = {"unit-price": 7}
    formula = 'world.unit-price*context.args.units+2/2-1'
    for units in range(1, 5):
        assert reserve_amount(formula, world, {"units": units}, spec) == 7 * units
    assert reserve_amount(formula, world, {}, spec) is None
    assert reserve_amount('world["old/key"]+1', {"old/key": 4}) == 5
    assert reserve_amount("world.price-2", {"price": 6}) == 4
    assert reserve_amount("world.unit-price-floor(1)", world) == 6
    assert reserve_amount("world.unit-price-world.discount", {**world, "discount": 2}) == 5
    for invalid in (0, 5, True, 1.5, "2", None):
        assert reserve_amount(formula, world, {"units": invalid}, spec) is None
    reserve = {"coin": {"formula": formula}}
    assert not reservation_errors(reserve, spec)
    assert reservation_errors(reserve, {})
    assert reservation_errors(reserve, {"units": "string"})
    assert reservation_errors(reserve, {"units": {"type": "integer", "minimum": 4, "maximum": 1}})


def test_settlement_receipts_require_a_declared_hold():
    from sim2.world.definition_compiler import compile_definition_shape

    _, errors = compile_definition_shape("action", "Delivery", {
        "duration": {"minutes": 1}, "costs": {"reserve": {"wood": 1}},
        "effects": [{"type": "public_event", "event": "order.filled", "data": {"items": ["reserved.wod"]}}],
        "success": {"result": "filled"}, "failure": {"result": "cancelled"},
    })
    assert errors == ["effects[0].data: reserved.wod does not name a reserved input"]


def test_integer_thresholds_distinguish_adjacent_large_quantities():
    engine = ConditionEngine()
    world = {"balance": 1_000_000_000}
    assert engine.evaluate("world.balance < 1000000001", agent={}, world=world)
    assert not engine.evaluate("world.balance >= 1000000001", agent={}, world=world)
    assert not engine.evaluate("world.balance == 1000000001", agent={}, world=world)

"""Publish concrete authored choices from the faction's authorized view."""

from functools import lru_cache

from ...world.behavior.offers import bind_offer, common_template
from ...world.behavior.plan import compile_behavior_plan
from ..view.choices import assign_choices


def compile_order_sequence(drafts: list[dict]) -> list[dict]:
    """Bind a faction's selected group behavior to the orders in its authorized snapshot."""
    steps = [{"action": draft["action"], "params": {k: v for k, v in draft.items() if k != "action"}}
             for draft in drafts]
    name = "commander_orders"
    behavior = bind_offer({"id": name, "args": {"steps": steps}}, common_template("common.action_sequence"))
    actions = {draft["action"]: {"id": draft["action"]} for draft in drafts}
    plan = compile_behavior_plan(name, {name: behavior}, actions)
    return [{"action": step["action_id"], **step["parameters"]} for step in plan]


@lru_cache(maxsize=512)
def _bound_action(action: str, port: str, value: str) -> tuple[str, str, str]:
    # The same common.act template binds an authored camp order or bid to a native operation.
    bound = bind_offer({"id": value, "args": {"operation": {"action": action, "params": {port: value}}}},
                       common_template("common.act"))
    step, = compile_behavior_plan(value, {value: bound}, {action: {"id": action}})
    return step["action_id"], port, step["parameters"][port]


OFFER_ACTIONS = frozenset({"camp_order", "take_consignment"})


def command_opportunities(units: dict, fair: dict) -> dict:
    result = {}
    for unit in units.values():
        if unit.get("camp_orders") and not unit["leg"]:
            options = [{"label": row["label"], "parameters": {"order": row["id"]}, "available": True,
                        "cost": row.get("cost", {}), "operation": row["action"], "effect": row["parameters"]}
                       for row in unit["camp_orders"]["choices"]]
            result.setdefault("camp_order", []).append({"object_id": unit["id"], "options": options})
    if fair and not fair["closed"]:
        result["take_consignment"] = [
            {"object_id": lot["id"], "label": lot["name"], "arrival": lot["arrival"], "deadline": lot["deadline"],
             "balance": fair["balance"], "closing_rates": fair["closing_rates"],
             "options": [{"parameters": {"bid": key}, "label": row["name"], "cost": row["cost"],
                          "gain": row["gain"], "seconds": row["seconds"], "available": row["available"]}
                         for key, row in lot["bids"].items()]}
            for lot in fair["lots"]
        ]
    for action, groups in result.items():
        for group in groups:
            group["options"] = assign_choices([{**option, "name": option["label"]} for option in group["options"]])
            for option in group["options"]:
                (port, value), = option.pop("parameters").items()
                verb, port, value = _bound_action(action, port, value)
                option["draft"] = {"action": verb, "object_id": group["object_id"], "parameters": {port: value}}
                del option["name"], option["label"]
    return result

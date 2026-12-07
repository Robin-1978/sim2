"""Deterministic LLM-facing projection of compiled offers and recent history.

Offers keep business facts, not a second prose copy.  This module turns the
bound facts plus entity names and the event log into the short lines an Agent
needs: what the route pays, why it matters now, and how it went last time.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Any

from ...world.decision_facts import FreightFacts, RetailFacts
from .decision_frame import DecisionFrame, Simulation


def _number(value: Any) -> str:
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (int, float)):
        return f"{value:g}"
    return str(value)


class DecisionProjectionMixin:
    """Methods of ``AgentViewCompiler`` for this concern."""

    def _behavior_history(self, frame: DecisionFrame, behavior_id: str) -> list[str]:
        minute = int(self.store.repositories.metadata.get("world_minute", 0) or 0)
        if frame.behavior_history is None:
            frame.behavior_history = self.events_repo.behavior_history(frame.agent_id, minute)
        row = frame.behavior_history.get(behavior_id)
        if not row:
            return ["你还没有这项行动的执行记录。"]
        status = {"behavior.completed": "完成", "behavior.failed": "失败", "behavior.interrupted": "中断"}
        return [
            f"近 24 小时你完成 {row['completed']} 次、失败 {row['failed']} 次、中断 {row['interrupted']} 次。"
            f"上次在世界第 {row['last_minute']} 分钟{status[row['last_type']]}。"
        ]

    def _stock_visible(self, frame: DecisionFrame, stock: str, public_stocks: Collection[str] = ()) -> bool:
        if stock in public_stocks:
            return True
        try:
            entity = self.entities_repo.get_entity(stock)
        except KeyError:
            return False
        state = entity.get("initial_state") or {}
        location = state.get("location_id") or entity.get("location_id")
        return bool(entity.get("public") or stock in frame.known_fact_keys or (location and location == frame.location_id))

    def _project_behavior(self, frame: DecisionFrame, bt_id: str, bt: dict, sim: Simulation) -> dict:
        facts = sim.decision_facts
        if isinstance(facts, FreightFacts):
            return self._project_freight(frame, bt_id, facts)
        if isinstance(facts, RetailFacts):
            return self._project_retail(frame, bt_id, facts)
        if not ({"trade", "work"} & set(bt.get("goal_tags", []))) or not sim.business_steps:
            return {}
        operation = sim.business_steps[-1]
        location = sim.location.get("name")
        terms = list(dict.fromkeys(sim.business_terms))
        return {
            "summary": "；".join([operation, *terms[:3]]),
            "purpose": f"在{location}完成：{operation}" if location else operation,
            "why_now": terms[:2] or [f"已满足当前步骤的开工条件：{operation}"],
            "history": self._behavior_history(frame, bt_id),
        }

    def _project_retail(self, frame: DecisionFrame, bt_id: str, facts: RetailFacts) -> dict:
        location = self._entity_name(facts.location)
        item = self._entity_name(facts.item)
        stock = facts.stock
        price = facts.price
        if isinstance(price, str) and price.startswith("world."):
            price = frame.world.get(price.removeprefix("world."))
        pack = facts.pack
        quote = f"{location}现价 {price:g} 分，每份含 {pack:g} {item}。" if isinstance(price, (int, float)) else ""
        visible_quantity = frame.world.get(stock) if self._stock_visible(frame, stock, facts.public_stocks) else None
        why_now = [quote] if quote else []
        if isinstance(visible_quantity, (int, float)):
            why_now.append(f"当前可见库存 {visible_quantity:g}。")
        return {
            "summary": quote,
            "why_now": why_now,
            "history": self._behavior_history(frame, bt_id),
        }

    def _project_freight(
        self, frame: DecisionFrame, bt_id: str, facts: FreightFacts,
    ) -> dict[str, Any]:
        from_name = self._entity_name(facts.route.origin)
        to_name = self._entity_name(facts.route.destination)
        units = _number(facts.units)
        unit = facts.unit_label
        payment = _number(facts.payment)
        wage = _number(facts.wage)
        supplier_payment = _number(facts.supplier_payment)
        stage = facts.stage
        prefix = "验收" if stage == "receive" else "线路"
        if stage == "return":
            summary = f"退回：{from_name}到{to_name}，{units} 份{unit}；托管 {payment} 分原路退回。"
        elif supplier_payment in {"0", "0.0"}:
            summary = f"{prefix}：{from_name}到{to_name}，{units} 份{unit}；总款 {payment} 分，全部作为承运工钱。"
        else:
            summary = (
                f"{prefix}：{from_name}到{to_name}，{units} 份{unit}；"
                f"总款 {payment} 分，承运 {wage} 分，供货方 {supplier_payment} 分。"
            )

        source = self._entity_name(facts.stock) or "货源仓"
        destination = self._entity_name(facts.receiving_stock) or "收货仓"
        payer = self._entity_name(facts.payer) or "付款方"
        supplier = self._entity_name(facts.supplier) or "供货方"
        cargo = f"{units} 份{unit}"
        if stage == "load":
            cost = [f"{source}预留 {cargo}", f"{payer}预留 {payment} 分"]
            impact = [f"承运人装入 {cargo}", f"运单托管收到 {payment} 分"]
        elif stage == "return":
            cost = [f"交还在途 {cargo}", f"动用托管 {payment} 分"]
            impact = [f"{source}收回 {cargo}", f"{payer}收回 {payment} 分"]
        else:
            cost = [f"交付在途 {cargo}", f"动用托管 {payment} 分"]
            impact = [f"{destination}收到 {cargo}", f"承运人收到 {wage} 分"]
            if supplier_payment not in {"0", "0.0"}:
                impact.append(f"{supplier}收到 {supplier_payment} 分")

        why_now: list[str] = []
        world = frame.world or {}
        if stage == "return":
            why_now.append(f"{units} 份{unit}在途，托管 {payment} 分；退货可原路退回。")
            stock = facts.stock or ""
            stock_value = world.get(stock) if self._stock_visible(frame, stock, facts.public_stocks) else None
            if isinstance(stock_value, (int, float)) and facts.return_limit is not None:
                why_now.append(f"{source}当前 {_number(stock_value)}，退货验收前库存上限 {_number(facts.return_limit)}。")
        else:
            receiving = facts.receiving_stock or ""
            stock = facts.stock or ""
            receiving_value = world.get(receiving) if self._stock_visible(frame, receiving, facts.public_stocks) else None
            receiving_name = self._entity_name(receiving)
            if stage == "receive":
                why_now.append(f"本单已有 {cargo}在途，验收后结算托管 {payment} 分。")
                if isinstance(receiving_value, (int, float)) and facts.receive_limit is not None:
                    why_now.append(
                        f"{receiving_name}当前 {_number(receiving_value)}，卸货前库存上限 {_number(facts.receive_limit)}。"
                    )
            else:
                if isinstance(receiving_value, (int, float)) and facts.dispatch_limit is not None:
                    threshold = "低于补货线" if receiving_value < facts.dispatch_limit else "补货线"
                    why_now.append(
                        f"{receiving_name}当前 {_number(receiving_value)}，{threshold} {_number(facts.dispatch_limit)}；"
                        f"本单可补 {cargo}。"
                    )
                stock_value = world.get(stock) if self._stock_visible(frame, stock, facts.public_stocks) else None
                if isinstance(stock_value, (int, float)):
                    why_now.append(f"{source}当前 {_number(stock_value)} 份{unit}，装货需要 {cargo}。")
        return {
            "summary": summary,
            "why_now": why_now[:2],
            "history": self._behavior_history(frame, bt_id),
            "cost": cost,
            "impact": impact,
        }

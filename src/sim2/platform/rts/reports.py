"""Public source selection and factual copy for the valley chronicle."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .engine import Game
    from .state import Event


def related_facts(game: Game, fact: Event) -> list[Event]:
    """Only explicit milestones of this project or receipt-linked delivery can enter a public note."""
    if fact.kind == "valley.honor" or fact.kind == "season.closed" and "honors" in fact.data:
        sources = (fact.data.get("sources") if fact.kind == "valley.honor"
                   else fact.data["honor_receipts"].values())
        return [game.event(i) for i in dict.fromkeys(sources) if i < fact.id and not game.event(i).audience][-5:]
    project = fact.data.get("project")
    if not project or fact.kind not in {"project.opened", "project.adopted"}:
        return []
    kinds = {"project.invested", "project.approved"} if fact.kind == "project.opened" else {"project.opened"}
    matches = [event for event in game.state.events[:fact.id - 1]
               if not event.audience and event.kind in kinds and event.data.get("project") == project]
    if delivery := fact.data.get("delivery"):
        event = game.event(delivery)
        if not event.audience and event.kind == "order.delivered":
            matches.append(event)
    return matches[-5:]


def report_text(game: Game, kind: str, data: dict) -> tuple[str, str]:
    scenario = game.scenario

    def name(items: dict, key: str) -> str:
        return items[key].name if key in items else key

    def road(edge: str) -> str:
        if edge not in scenario.edges:
            return edge
        return "—".join(name(scenario.nodes, node) for node in scenario.edges[edge].ends)

    faction = name(scenario.factions, data.get("faction", ""))
    node = name(scenario.nodes, data.get("node", ""))
    key = data.get("project", "")
    project = name(scenario.projects, key)
    if kind.startswith("industry."):
        law = game.state.charters[data["charter"]]
        if kind == "industry.chartered":
            return law.statute + "公布", f"新业「{law.industry}」准许符合条件的营地建造{law.building}。"
        if kind == "industry.opened":
            return node + law.building + "落成", f"{faction}依照{law.statute}设坊，可生产{law.product}。"
        if kind == "industry.adopted":
            return faction + "首次使用" + law.product, f"{node}的{law.building}已完成首批生产和使用。"
    order = str(data.get("order", "")).removeprefix("order:")
    honor_names = {"commerce": "经营商牌", "defense": "守土功", "works": "工务功"}
    if kind == "defense.qualified":
        return f"{faction}双岗达标", f"{node}与{name(scenario.nodes, data['other'])}连续同守 {data['seconds']} 秒，守军已吃到前线接济。"
    if kind == "valley.honor":
        honor = honor_names[data["track"]]
        return f"第 {data['season']} 季{honor}", f"{faction}获得{honor}。" if faction else f"本季{honor}空缺。"
    if kind == "works.benefit":
        owner = name(scenario.factions, data["steward"])
        user = name(scenario.factions, data["beneficiary"])
        return f"{user}实际使用{road(data['edge'])}", f"{owner}主理的设施记录了{user}的一项已完成用途。"
    if kind in {"works.signed", "works.inspected", "works.worn", "works.repaired"}:
        label = {"works.signed": "登记署名", "works.inspected": "巡检完成",
                 "works.worn": "路面待修", "works.repaired": "养护完工"}[kind]
        return f"{road(data['edge'])}{label}", f"{road(data['edge'])}已登记{label}。"
    if kind == "market.diversion_offered":
        return "集镇出木招分流", f"上季有 {data['orders']} 单经{road(data['avoid'])}入镇，集镇押出 1 木征集其他入口的实交粮单。"
    if kind == "market.diversion_paid":
        return f"{faction}领到分流悬赏", f"粮单 {order} 经其他入口实交，1 木已存入{faction}在{node}的货位。"
    if kind == "market.diversion_expired":
        return "分流悬赏到期", f"{node}收回本季未兑现的 1 木悬赏。"
    if kind == "order.delivered":
        return f"{faction}交付粮单 {order}", f"粮单 {order} · 卸下 {data.get('grain', 0)} 粮，领取 {data.get('wood', 0)} 木报酬。"
    if kind == "project.review_deferred":
        reason = {"await_site_wood": "现场木料不足", "site_contested": "工地仍在争夺",
                  "worksite_occupied": "养护工队仍占用工位"}.get(data["reason"], "工队尚未到场")
        return f"{project}暂缓复核", f"{reason}，第 {data['revisit']} 秒起可再审。"
    if kind == "project.issue":
        if wear := data.get("wear"):
            return f"{project}立题", (f"第 {wear['season']} 季有 {wear['uses']} 项实际用途经{road(wear['edge'])}，"
                                    f"入口进入待修名单，已登记替代路线工程。")
        if loads := data.get("contested_loads"):
            return f"{project}立题", f"{road(data['edge'])}因争夺阻住了 {loads} 批实物运输，已登记替代路线工程。"
        if usage := data.get("concentration"):
            return f"{project}立题", (f"第{usage['season']}季全镇实交 {usage['total']} 单，"
                    f"其中 {usage['orders']} 单经{road(usage['edge'])}。各家可出资另建{project}。")
        return f"{project}立题", f"{road(data.get('edge', ''))}有 {data.get('order_count', 0)} 张不同运单留下受阻凭证，已登记{project}议题。"
    if kind == "project.approved":
        return f"{project}获准筹建", f"工地在{node}，需 {data.get('wood', 0)} 木，施工 {data.get('work_seconds', 0)} 秒。"
    if kind == "project.invested":
        return f"{faction}出资", f"{faction}为{project}投入 {data.get('wood', 0)} 木。"
    if kind == "project.opened":
        effects = []
        for edge, spec in sorted(scenario.edges.items()):
            if spec.project == key:
                effects.append(f"{road(edge)}通车")
            if spec.widen == key:
                effects.append(f"{road(edge)}增设对向车道")
        return f"{project}完工", "，".join(effects) + "。" if effects else f"{node}的{project}已完工。"
    if kind == "project.adopted":
        return f"{project}首次实交", f"{faction}经{project}交付粮单 {order}，工程首次采用已登记。"
    if kind == "season.closed":
        if "honors" in data:
            awards = "，".join(f"{honor_names[key]}{name(scenario.factions, winner) or '空缺'}"
                              for key, winner in data["honors"].items())
            return f"第 {data['season']} 季封账", f"{awards}。"
        winner = data.get("winner", "")
        details = "；".join(f"{name(scenario.factions, actor)}实交 {row['delivered']} 单"
                           + (f"、得 {row['score']} 分" if "score" in row else "")
                           for actor, row in sorted(data.get("standings", {}).items()))
        award = f"{name(scenario.factions, winner)}获授经营牌" if winner else "本季无人获授经营牌"
        return f"第 {data['season']} 季结算", f"{award}。{details}。"
    if kind == "campaign.completed":
        if "edition" in data:
            result = "并列夺冠" if len(data["winners"]) > 1 else "夺冠"
            return f"{faction}第 {data['edition']} 届{result}", f"本届共 {data['seasons']} 个获功季，取得 {data['honors']} 项荣誉。"
        entrances = "、".join(road(edge) for edge in data.get("entrances", []))
        return f"{faction}完成战役", f"{faction}取得 {data.get('titles', 0)} 枚经营牌，实交入口为{entrances}。"
    if kind == "site.occupied":
        return f"{faction}控制{node}", f"{node}已登记{faction}的驻守旗权。"
    if kind == "guard.retreated":
        return f"{faction}守备撤退", f"{faction}守备从{node}撤往{name(scenario.nodes, data.get('refuge', ''))}。"
    if kind in {"road.obstructed", "road.reopened"}:
        state = "受阻" if kind == "road.obstructed" else "恢复通行"
        route = road(data.get("edge", ""))
        return f"{route}{state}", f"{route}已登记{state}。"
    if kind.startswith("assurance."):
        sponsor = name(scenario.factions, data.get("sponsor", ""))
        carrier = name(scenario.factions, data.get("carrier", ""))
        state = "履约" if kind == "assurance.fulfilled" else "违约"
        return f"粮单 {order} 保通约{state}", f"{sponsor}为{carrier}作保的粮单 {order} 已登记{state}。"
    if kind.startswith("agreement."):
        state = "结清" if kind == "agreement.paid" else "违约"
        return f"路条{state}", f"{node}路条已登记{state}。"
    if kind in {"exchange.completed", "exchange.settled"}:
        return "交换已交割", f"{node}的交换已完成交割。"
    return "", ""


def present_report(game: Game, data: dict) -> None:
    title, body = report_text(game, data["event"], data["subject"])
    if title:
        data["title"], data["body"] = title, body
    for receipt in data.get("sources", [])[:-1]:
        event = game.event(receipt)
        if not event.audience:
            linked_title, _ = report_text(game, event.kind, event.data)
            if linked_title:
                data["body"] += f" 参见{linked_title}（#{receipt}）。"

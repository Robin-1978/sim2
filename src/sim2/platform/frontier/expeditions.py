"""Turn charted routes and verified use into funded Frontier work."""
from __future__ import annotations

from . import combat, commissions, construction
from .decisions import choose, name_of
from .economy import move, need, stock, take, trade


TRIAL_INSTRUCTIONS = {"breaker": "用回响击穿缩团或闭壳并获胜", "reveal": "在雾隐时用回响命中并获胜",
                      "tracker": "在闪跃时命中并获胜", "steady": "专注为零时调息回满三点并获胜"}


def local_brief(game, town: str) -> dict | None:
    return next((row for row in reversed(commissions.work_board(game))
                 if row["town"] == town and row["kind"] == "expedition" and row["status"] in {"open", "accepted"}), None)


def resident_options(game, actor_id: str, actor: dict) -> dict:
    row = local_brief(game, actor["town"])
    if (not row or row["resident_eligible"] > game.data["turn"] or row["due"] <= game.data["turn"]
            or row["status"] == "accepted" and row.get("assignee") != actor_id
            or any(work is not row and work.get("assignee") == actor_id and work["status"] == "accepted"
                   and work["lane"] == row["lane"] for work in commissions.work_board(game))):
        return {}
    site = game.data["regions"][row["target"]]
    if site["town"] != actor["town"] or game.data["turn"] + game.travel_turns(site) >= row["due"]:
        return {}
    rations = stock(actor, "ration")
    cost = game.cost(site)
    options = {}
    allowed = row.get("allowed", ("supply", "sample"))
    if "supply" in allowed and rations >= row["ration_count"] + cost and row.get("option", "supply") == "supply":
        options[f'expedition/{row["id"]}/supply'] = (row, "supply")
    can_hunt = rations + stock(actor, "jerky") >= cost and site["population"]
    if "sample" in allowed and can_hunt and row.get("option", "sample") == "sample":
        options[f'expedition/{row["id"]}/sample'] = (row, "sample")
    if "trial" in allowed and can_hunt and (actor["gear"] == row["gear"] and actor["durability"] or demo_durability(game, row)):
        options[f'expedition/{row["id"]}/trial'] = (row, "trial")
    return options


def demo_durability(game, row: dict) -> int:
    shop = game.data["shops"][row["maker"]]
    item = row["gear"]
    return shop.get("trial_stock", {}).get(item, 0) or (game.data["gear"][item]["durability"] if stock(shop, item) else 0)


def checkout_demo(game, row: dict, actor: dict) -> None:
    item = row["gear"]
    if actor["gear"] == item and actor["durability"]:
        return
    durability = demo_durability(game, row)
    if not durability:
        return
    shop = game.data["shops"][row["maker"]]
    if not shop.get("trial_stock", {}).pop(item, 0):
        take(shop, {item: 1})
    row["loan"] = {"gear": actor["gear"], "durability": actor["durability"]}
    actor.update(gear=item, durability=durability)
    game.emit("expedition_demo", f'工坊把实际在库的{game.data["gear"][item]["name"]}借给{actor_name(game, row["assignee"])}试装。',
              actor=row["maker"], region=row["target"], commission=row["id"], item=item)


def return_demo(game, row: dict) -> None:
    original = row.pop("loan", None)
    if not original:
        return
    actor = game.data["actors"][row["assignee"]]
    game.data["shops"][row["maker"]].setdefault("trial_stock", {})[row["gear"]] = actor["durability"]
    actor.update(original)


def resident_journey(game, actor_id: str) -> dict | None:
    return next((row for row in commissions.work_board(game) if row["kind"] == "expedition" and row["status"] == "accepted"
                 and row.get("assignee") == actor_id and row.get("eta") is not None), None)


def depart(game, row: dict, option: str, actor_id: str, actor: dict) -> None:
    if row["status"] == "open":
        accept(game, row, actor_id, option)
    if option == "trial":
        checkout_demo(game, row, actor)
    site = game.data["regions"][row["target"]]
    game.feed(actor, game.cost(site))
    row["departed"] = game.data["turn"]
    row["eta"] = row["departed"] + game.travel_turns(site)
    game.emit("expedition_departed", f'{name_of(game, actor_id)}出发前往{site["name"]}，预计第 {row["eta"]} 班走完行程。',
              actor=actor_id, role="agent_decision", region=row["target"], commission=row["id"], eta=row["eta"])


def schedule(game) -> None:
    terms = game.cfg.get("first_expedition")
    if not terms:
        return
    data = game.data
    active = [row for row in commissions.work_board(game) if row["status"] in {"open", "accepted"}]
    if len(active) >= 8:
        return
    continuation = game.cfg.get("expedition_continuation")
    occupied = {row["town"] for row in active if row["kind"] == "expedition"}
    ready_towns = {town for town, civic in data["towns"].items() if (continuation or not civic.get("first_expedition"))
                   and town not in occupied and data["turn"] >= civic.get("expedition_review", 0)}
    if not ready_towns:
        return
    eligible = {}
    for issue in data["issues"]:
        key = issue["region"]
        site = data["regions"].get(key)
        if site and site.get("charted") and site["town"] in ready_towns:
            eligible.setdefault(site["town"], []).append(issue)
    for town, issues in eligible.items():
        if len(active) >= 8:
            break
        civic = data["towns"][town]
        if civic.get("first_expedition"):
            row = continue_development(game, town, issues, terms, continuation)
            if row:
                active.append(row)
            continue
        if civic["cash"] - construction.cash_floor(game, civic) < terms["reward"]:
            continue
        row = next((usable for issue in issues if (usable := field_offer(game, issue)) and
                    data["regions"][issue["region"]]["population"]), None)
        if not row:
            continue
        key, gear, specimen = row["target"], row["gear"], row["specimen"]
        site = data["regions"][key]
        sponsor = civic["leader"]
        choice, motive = choose(game, "director", sponsor, "first_expedition", ["sponsor", "defer"], {
            "region": site["name"], "charted_by": site["charted"]["author"], "travel_turns": game.travel_turns(site),
            "town_cash": civic["cash"], "public_budget": terms["reward"], "ration_count": terms["ration_count"],
            "ration_stock": {key: stock(shop, "ration") for key, shop in data["shops"].items() if shop["town"] == town},
            "specimen": game.cfg["supplies"][specimen]["name"], "beast": site["beast"],
            "forge_project": data["gear"][gear]["name"],
        })
        if choice == "defer":
            civic["expedition_review"] = data["turn"] + game.cfg["growth_every"]
            continue
        detail = f'{site["name"]}已有近路，镇库托管 {terms["reward"]} 金，可补给或取样。'
        opened = publish(game, town, terms, {**row, "title": f'{site["name"]}的第一趟远行',
                          "focus": "open_route", "reward": terms["reward"], "detail": detail}, motive)
        active.append(opened)
        civic["first_expedition"] = site["first_expedition"] = opened["id"]
        if continuation:
            civic["expedition_review"] = data["turn"] + continuation["review_every"]


def field_offer(game, issue: dict) -> dict | None:
    key, gear = issue["region"], issue["gear"]
    site = game.data["regions"][key]
    recipe = game.data["recipes"][gear]
    maker = recipe["maker"]
    specimen = next((item for item in recipe["inputs"] if item in site["drops"]), None)
    if not specimen or game.data["shops"][maker]["town"] != site["town"]:
        return None
    return {"target": key, "gear": gear, "specimen": specimen, "maker": maker,
            "credit": min(recipe["wage"], game.cfg["first_expedition"]["workshop_credit"])}


def publish(game, town: str, terms: dict, spec: dict, motive: str) -> dict:
    data = game.data
    civic = data["towns"][town]
    seq = data["commission_seq"] = data.get("commission_seq", 0) + 1
    civic["cash"] -= spec["reward"]
    row = {"id": f"brief-{seq}", "town": town, "sponsor": civic["leader"], "account": "town", "lane": "exploration",
           "label": data["regions"][spec["target"]]["name"], "reason": motive or spec["detail"],
           "kind": "expedition", "quantity": 1, "progress": 0, "extra": {}, "status": "open", "source": "world",
           "reserve": 0, "due": data["turn"] + terms["lead_time"], "resident_eligible": data["turn"] + terms["resident_head_start"],
           "ration_count": terms["ration_count"], **spec}
    commissions.work_board(game).append(row)
    civic["frontier_plan"] = {"focus": row["focus"], "text": row["detail"], "status": "open", "region": row["target"],
                             "commission": row["id"], "turn": data["turn"]}
    game.emit("expedition_agenda", spec["detail"], role="director", actor=row["sponsor"], region=row["target"],
              commission=row["id"], amount=row["reward"], focus=row["focus"])
    return row


def depot_draws(site: dict) -> int:
    depot = site.get("depot")
    if not depot:
        return 0
    initial = site.get("expedition_result", {}).get("goods", {}).get("ration", 0)
    return depot.get("draws", max(0, initial - stock(depot, "ration")))


def continue_development(game, town: str, issues: list[dict], terms: dict, policy: dict) -> dict | None:
    data = game.data
    civic = data["towns"][town]
    civic["expedition_review"] = data["turn"] + policy["review_every"]
    options = {}
    deferred = []
    for issue in issues:
        site = data["regions"][issue["region"]]
        field = field_offer(game, issue)
        draws = depot_draws(site)
        latest = site.get("expedition_result", {})
        sample = site.get("sample_delivery") or (latest if latest.get("option") == "sample" else {})
        depot = site.get("depot")
        visited_again = bool(latest and site.get("visits", 0) > latest.get("visits", 0))
        label = site["name"]
        price = game.cfg["supplies"]["ration"]["price"]
        haul_reward = max(terms["reward"], (terms["ration_count"] + game.cost(site)) * price + 1)
        related = {"previous_commission": latest.get("commission"), "target": issue["region"]}
        if depot and not stock(depot, "ration") and draws > depot.get("funded_draws", 0):
            options[f'restock/{issue["region"]}'] = {**related, "focus": "restock", "allowed": ["supply"], "reward": haul_reward,
                "title": f'{label}的续粮单', "detail": f'{label}已有 {draws} 份补给被取用，路棚空了。镇库托管 {haul_reward} 金继续补给。'}
        if (sample or issue.get("sampled")) and field and site["population"]:
            gear = data["gear"][field["gear"]]
            trait = gear["trait"]
            repeated = gear.get("missed_trial_builds") == gear.get("made")
            if gear.get("made") and not repeated and not gear.get("tested") and (trait == "steady" or any(
                    phase in combat.TRAIT_PHASES.get(trait, ()) for phase in site["pattern"])):
                detail = f'工坊做出了{gear["name"]}，{label}有可验的实战机会。{TRIAL_INSTRUCTIONS[trait]}，报酬 {policy["trial_reward"]} 金。'
                options[f'trial/{issue["region"]}'] = {**field, **related, "focus": "trial", "allowed": ["trial"],
                    "instruction": TRIAL_INSTRUCTIONS[trait], "reward": policy["trial_reward"],
                    "title": f'{gear["name"]}的实战验收', "detail": detail}
        if field and not sample and site["population"] and depot and (draws or visited_again):
            label_sample = game.cfg["supplies"][field["specimen"]]["name"]
            options[f'sample/{issue["region"]}'] = {**field, **related, "focus": "sample", "allowed": ["sample"],
                "reward": terms["reward"], "title": f'{label}的工坊采样',
                "detail": f'{label}的近路和路棚已经有人使用，工坊还缺一份现场{label_sample}。'}
        if not depot and sample and visited_again:
            options[f'supply/{issue["region"]}'] = {**related, "focus": "supply", "allowed": ["supply"], "reward": haul_reward,
                "title": f'{label}的公共补给', "detail": f'{label}已有人取样并再次到访，有必要给下一趟留粮。'}
        if field and not site.get("first_expedition") and site["population"]:
            deferred.append((f'route/{issue["region"]}', {**field, "focus": "open_route", "reward": haul_reward,
                             "title": f'{label}的第一次远行', "detail": f'{label}的近路已实地核验，可先送粮或采样。'}))
    options = {**options, **dict(deferred)}
    reserve = max(policy["town_reserve"], construction.cash_floor(game, civic))
    affordable = {key: option for key, option in options.items() if civic["cash"] - option["reward"] >= reserve}
    if not affordable:
        if options:
            civic["frontier_plan"] = {"status": "review", "text": f'下一项议题已有现场证据。镇库现有 {civic["cash"]} 金，'
                                      f'暂缓拨款，保留 {reserve} 金给日常周转和已立项工程。'}
        return None
    visible = dict(list(affordable.items())[:8])
    decision, motive = choose(game, "director", civic["leader"], "continue_frontier", [*visible, "defer"], {
        "town": civic["name"], "cash": civic["cash"], "budget_floor": reserve,
        "previous": civic.get("frontier_plan"), "opportunities": visible,
        "region_context": [{"name": other["name"], "households": other["households"], "food": stock(other, "grain"),
                            "cash": other["cash"]} for other in list(data["towns"].values())[:8]],
    })
    if decision == "defer":
        civic["frontier_plan"] = {"status": "review", "text": motive or "本轮暂缓，下一次研判会重新读取状态。"}
        return None
    opened = publish(game, town, terms, visible[decision], motive)
    if opened["focus"] == "open_route":
        data["regions"][opened["target"]]["first_expedition"] = opened["id"]
    return opened


def get_brief(game, key: str) -> dict:
    row = next((row for row in commissions.work_board(game) if row["id"] == key and row["kind"] == "expedition"), None)
    need(row and row["due"] > game.data["turn"], "这份边境委托已结束。")
    return row


def accept(game, row: dict, actor_id: str, option: str) -> None:
    need(option in row.get("allowed", ("supply", "sample")), "请选择本轮开放的远行目标。")
    need(row["status"] == "open", "这笔预算已有承接者。")
    need(not any(r.get("assignee") == actor_id and r["status"] == "accepted" and r["lane"] == row["lane"]
                 for r in commissions.work_board(game)), "已有在办的勘察或狩猎委托。")
    row.update(status="accepted", assignee=actor_id, option=option)
    plan_status(game, row)
    task = {"supply": "送补给", "sample": "带实地样本回镇", "trial": "带试装结果回镇"}[option]
    game.emit("expedition_accept", f'{name_of(game, actor_id)}接下{row["label"]}的{task}委托。', actor=actor_id,
              role="agent_decision" if actor_id != game.player else "", region=row["target"], commission=row["id"], option=option)


def sample(game, actor_id: str, region: str, goods: dict) -> None:
    for row in commissions.work_board(game):
        if (row["kind"] == "expedition" and row["status"] == "accepted" and row.get("option") == "sample"
                and row.get("assignee") == actor_id and row["target"] == region and goods.get(row["specimen"], 0) > 0):
            row["progress"] = 1
            return


def prove_trial(game, actor_id: str, region: str, actor: dict, fight: dict) -> None:
    proof = fight.get("demonstrated")
    if not proof:
        return
    row = local_brief(game, actor["town"])
    if (not row or row["status"] != "accepted" or row.get("option") != "trial" or row.get("assignee") != actor_id
            or row["target"] != region or row["gear"] != actor["gear"] or row["progress"]):
        return
    row.update(progress=1, proof=proof)
    game.emit("expedition_proof", f'{name_of(game, actor_id)}在指定打法下验证了{game.data["gear"][row["gear"]]["name"]}。',
              actor=actor_id, region=region, commission=row["id"], **proof)


def plan_status(game, row: dict) -> None:
    plan = game.data["towns"][row["town"]].get("frontier_plan", {})
    if plan.get("commission") == row["id"]:
        plan["status"] = row["status"]
    site = game.data["regions"][row["target"]]
    if row["status"] in {"expired", "released"} and site.get("first_expedition") == row["id"]:
        site.pop("first_expedition")
    if row["status"] in {"expired", "released"} and row.get("focus") == "trial":
        gear = game.data["gear"][row["gear"]]
        gear["missed_trial_builds"] = gear.get("made", 0)


def finish(game, row: dict, actor_id: str, actor: dict) -> None:
    need(row["status"] == "accepted" and row.get("assignee") == actor_id, "这份委托没有由你承接。")
    key = row["target"]
    site = game.data["regions"][key]
    option = row["option"]
    goods = {}
    if option == "supply":
        units = row["ration_count"]
        depot = site.setdefault("depot", {"stock": {}})
        depot["funded_draws"] = depot["draws"] = depot_draws(site)
        move(actor, depot, "ration", units)
        goods = {"ration": units}
        row["progress"] = 1
        result = f'{site["name"]}的路棚收到 {units} 份干粮，往来的旅人可取用。'
    elif option == "sample":
        need(row["progress"] >= 1, "需要本次承接后在指定地点猎得的实物样本。")
        move(actor, game.data["shops"][row["maker"]], row["specimen"], 1)
        actor.setdefault("workshop_credit", {})[row["gear"]] = row["credit"]
        goods = {row["specimen"]: 1}
        result = f'{game.people[row["maker"]]["name"]}收下样本，给交样人留了 {row["credit"]} 金工钱减免。'
    else:
        need(row["progress"] >= 1 and row.get("proof"), "需要指定武器、招式命中窗口和胜利回执。")
        gear = game.data["gear"][row["gear"]]
        need(not gear.get("tested"), "这个图样已经完成实战验收。")
        gear["tested"] = {"region": key, "actor": actor_id, "turn": game.data["turn"], **row["proof"]}
        site["field_trials"] = site.get("field_trials", 0) + 1
        result = f'{gear["name"]}的实战用法已由{actor_name(game, actor_id)}验证，工坊有了可复用的训练案例。'
    commissions.settle(game, row, actor_id, actor)
    return_demo(game, row)
    plan_status(game, row)
    previous = site.get("expedition_result") or {}
    if previous.get("option") == "sample":
        site.setdefault("sample_delivery", previous)
    site["expedition_result"] = {"actor": actor_id, "name": actor_name(game, actor_id), "option": option, "title": row["title"],
                                 "gear": row.get("gear"), "maker": row.get("maker"), "sponsor": row["sponsor"],
                                 "turn": game.data["turn"], "visits": site.get("visits", 0), "commission": row["id"],
                                 "goods": goods, "text": result}
    if option == "sample":
        site["sample_delivery"] = site["expedition_result"]
    game.emit("expedition_result", result, actor=actor_id, region=key, commission=row["id"], goods=goods, focus=row.get("focus"))
    first = row.get("focus", "open_route") == "open_route"
    perspective, _ = choose(game, "story", row["sponsor"], "first_expedition_result" if first else "expedition_continuation",
                            ["resident", "traveler"], {
        "place": site["name"], "carrier": actor_name(game, actor_id), "result": result, "route": option,
        "sample_or_supply": goods, "payout": row["reward"], "previous_result": previous.get("text"),
        "playable_followup": "取用路棚存粮" if option == "supply" else "查看工坊图样和猎场",
    })
    line = (f'{actor_name(game, actor_id)}走完了近路的{"第一趟" if first else "这一趟"}远行。{result}' if perspective == "traveler"
            else f'{site["name"]}{"头一回凭这条近路接上镇里的营生" if first else "的远行已有新的结果"}。{result}')
    game.emit("expedition_chronicle", line, actor=row["sponsor"], role="story", region=key, commission=row["id"],
              previous_commission=row.get("previous_commission"), followup_item=row.get("gear") if option != "supply" else None)


def actor_name(game, actor_id: str) -> str:
    return (game.people.get(actor_id) or game.repo.entities.get_agent(actor_id))["name"]


def access(game, action: str, target: str, quantity: int) -> None:
    actor = game.actor
    if action == "expedition_resupply":
        key = actor["region"]
        site = game.data["regions"].get(key, {})
        need(site.get("depot") and stock(site["depot"], "ration"), "这里的路棚没有干粮了。")
        need(not actor.get("resupplied") and sum(actor["stock"].values()) < actor["capacity"], "这趟已取过补给或行囊已满。")
        draw_ration(site, actor)
        actor["resupplied"] = True
        game.emit("depot_used", f'你从{site["name"]}的路棚取了一份干粮。', region=key, goods={"ration": 1})
        return
    key, _, option = target.partition("/")
    row = get_brief(game, key)
    need(game.data["regions"][row["target"]]["town"] == row["town"] == actor["town"], "这趟远行须在发单地区办理。")
    if action == "expedition_accept":
        game.town_only()
        accept(game, row, game.player, option)
        return
    if action == "expedition_buy":
        game.town_only()
        need(row["status"] == "accepted" and row.get("assignee") == game.player and row.get("option") == "supply",
             "镇库的备粮供补给承接者购买。")
        site = game.data["regions"][row["target"]]
        shortfall = row["ration_count"] + game.cost(site) - stock(actor, "ration")
        need(quantity <= shortfall and sum(actor["stock"].values()) + quantity <= actor["capacity"], "已备足这趟口粮或行囊空间不足。")
        price = game.cfg["supplies"]["ration"]["price"]
        trade(actor, game.data["towns"][row["town"]], "ration", quantity, price, sell=False)
        game.emit("expedition_purchase", f'你向镇库买了 {quantity} 份干粮，实付 {price * quantity} 金。',
                  region=row["target"], commission=row["id"], goods={"ration": quantity}, amount=price * quantity)
        return
    need(actor["region"] == (row["target"] if row.get("option") == "supply" else ""), "请到约定地点交接。")
    finish(game, row, game.player, actor)


def resident_resupply(game, actor_id: str, actor: dict, region: str) -> None:
    site = game.data["regions"][region]
    if (stock(actor, "ration") or not site.get("depot") or not stock(site["depot"], "ration")
            or sum(actor["stock"].values()) >= actor["capacity"]):
        return
    choice, _ = choose(game, "agent_decision", actor_id, "restock_on_the_road", ["take", "leave"], {
        "place": site["name"], "depot_rations": stock(site["depot"], "ration"), "own_stock": actor["stock"],
    })
    if choice == "take":
        draw_ration(site, actor)
        game.emit("depot_used", f'{name_of(game, actor_id)}从{site["name"]}的路棚取了一份干粮。',
                  actor=actor_id, role="agent_decision", region=region, goods={"ration": 1})


def draw_ration(site: dict, actor: dict) -> None:
    used = depot_draws(site)
    move(site["depot"], actor, "ration", 1)
    site["depot"]["draws"] = used + 1


def topics(game, resident: str) -> dict:
    active = local_brief(game, game.resident_town(resident))
    if active and active["status"] == "open":
        allowed = active.get("allowed", ("supply", "sample"))
        if "trial" in allowed and resident == active.get("maker"):
            kit = game.data["gear"][active["gear"]]["name"]
            return {"expedition": {"text": f'{kit}已经做出来了。去{active["label"]}{active["instruction"]}，让我看看实战结果。',
                                    "action": "expedition"}}
        if "sample" in allowed and resident == active.get("maker"):
            name = game.cfg["supplies"][active["specimen"]]["name"]
            kit = game.data["gear"][active["gear"]]["name"]
            return {"expedition": {"text": f'若肯去{active["label"]}，我正等一件{name}试做{kit}。带回来，我给你减 {active["credit"]} 金工钱。',
                                    "action": "expedition"}}
        if "supply" in allowed and resident in {active["sponsor"], game.cfg["roles"]["scout"]}:
            return {"expedition": {"text": f'路图有了。再把 {active["ration_count"]} 份干粮留在{active["label"]}，后到的人能领粮。镇库已留 {active["reward"]} 金。',
                                    "action": "expedition"}}
    for key, site in reversed(list(game.data["regions"].items())):
        result = site.get("expedition_result")
        if not result or game.resident_town(resident) != site["town"] or resident not in {result["sponsor"], result["maker"], game.cfg["roles"]["scout"]}:
            continue
        if result["option"] == "trial" and resident == result["maker"]:
            return {"expedition": {"text": result["text"], "action": "craft", "target": result["gear"]}}
        if result["option"] == "sample" and resident == result["maker"]:
            kit = game.data["gear"][result["gear"]]["name"]
            credit = game.actor.get("workshop_credit", {}).get(result["gear"], 0)
            text = (f'那件样本是你交给我的。做{kit}，你的工钱还能减 {credit} 金。' if credit
                    else f'{result["name"]}的样本已经入库，{kit}的图样在这里。')
            return {"expedition": {"text": text, "action": "craft", "target": result["gear"]}}
        if result["option"] == "supply":
            author = "你" if result["actor"] == game.player else result["name"]
            return {"expedition": {"text": f'{author}送过第一批粮。{site["name"]}路棚还有 {stock(site["depot"], "ration")} 份。',
                                    "action": "route", "target": key}}
    return {}

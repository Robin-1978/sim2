"""Road stewardship, rival claims and evidence-based terms."""
from __future__ import annotations


from .decisions import choose
from .economy import need, pay, stock, take


def roads(game) -> dict:
    return game.cfg.get("regional", {}).get("roads", {}) | game.data.get("local_roads", {})


def road_between(game, origin: str, destination: str) -> str:
    pair = {origin, destination}
    return next((key for key, road in roads(game).items() if set(road["towns"]) == pair), "")


def terms(game) -> list[dict]:
    return game.data.setdefault("charters", [])


def current(game, road: str) -> dict | None:
    return next((row for row in reversed(terms(game)) if row["road"] == road and row["status"] == "active"), None)


def receipt_ledger(game) -> dict:
    records = game.data.get("road_receipts")
    if records is None:
        records = game.data["road_receipts"] = {}
        # Bring forward recent completed trips from saves made before road charters.
        for trip in game.data.get("shipments", []):
            key = road_between(game, trip["origin"], trip["destination"])
            if key and trip["status"] == "delivered":
                record_traffic(records.setdefault(key, {}), trip)
    return records


def receipt_tally(game, road: str) -> dict:
    return receipt_ledger(game).setdefault(road, {})


def record_traffic(tally: dict, trip: dict) -> None:
    ref = reference(trip["account"], trip["operator"])
    tally[ref] = tally.get(ref, 0) + 1


def reference(kind: str, key: str) -> str:
    return f"{kind}:{key}"


def owner(game, ref: str) -> dict:
    kind, key = ref.split(":", 1)
    return game.data["actors" if kind == "actor" else "towns"][key]


def public_name(game, ref: str) -> str:
    kind, key = ref.split(":", 1)
    if kind == "town":
        return game.data["towns"][key]["name"] + "镇库"
    return game.repo.entities.get_agent(key).get("name") or key


def agent(game, ref: str) -> str:
    kind, key = ref.split(":", 1)
    return key if kind == "actor" else owner(game, ref)["leader"]


def receipt_detail(game, road: str, ref: str) -> dict:
    all_stats = game.data.setdefault("road_service", {}).setdefault(road, {})
    return all_stats.setdefault(ref, {"fulfilled": 0, "income": 0})


def qualified(game, road: str, ref: str) -> bool:
    standing = owner(game, ref).get("reputation", {})
    return receipt_tally(game, road).get(ref, 0) > 0 or any(
        standing.get(town, 0) >= game.cfg["regional"]["standing"] for town in roads(game)[road]["towns"])


def ready(party: dict) -> bool:
    return party["patrols"] > 0 and party["trips"] > 0


def fulfilled(party: dict) -> bool:
    return bool(party["patrols"] and (party["trips"] or party.get("escorted", 0) >= 2))


def score(party: dict) -> int:
    return 2 * party["patrols"] + party["trips"]


def participant(term: dict, ref: str) -> dict | None:
    return next((p for p in (term["holder"], term["challenger"]) if p and p["ref"] == ref), None)


def action_errors(game, road: str, ref: str, town: str) -> dict:
    spec, turn = game.cfg["regional"], game.data["turn"]
    if town not in roads(game)[road]["towns"]:
        return {key: "请到商路任一端的城镇办理。" for key in ("claim", "challenge", "patrol", "renew")}
    account = owner(game, ref)
    cash_error = "" if account["cash"] >= spec["bond"] else f'需要 {spec["bond"]} 金保证金。'
    access_error = "" if qualified(game, road, ref) else (
        f'先在本路完成一趟货运，或在沿线任一镇取得 {spec["standing"]} 点委托信誉。')
    term = current(game, road)
    if not term:
        return {"claim": access_error or cash_error}
    party = participant(term, ref)
    if not party:
        if term["challenger"]:
            return {"challenge": "这条路已有一场待裁决的异议。"}
        if ref in term["heard"]:
            return {"challenge": "你的本期异议已经裁决。"}
        if turn < term["opened"] + spec["challenge_delay"]:
            return {"challenge": f'第 {term["opened"] + spec["challenge_delay"]} 班起可提出异议。'}
        if turn + spec["hearing"] > term["until"]:
            return {"challenge": "本期剩余班次不足以听证。"}
        return {"challenge": access_error or cash_error}

    patrol_error = ""
    if party["guard_until"] > turn + 1:
        patrol_error = f'第 {party["guard_until"] - 1} 班可补给换防。'
    elif stock(account, "grain") < spec["grain"]:
        patrol_error = f'需要 {spec["grain"]} 袋粮。'
    actions = {"patrol": patrol_error}
    if party is term["holder"]:
        if term["renew"]:
            actions["renew"] = "已登记续期。"
        elif term["challenger"]:
            actions["renew"] = "先等争议裁决。"
        elif not fulfilled(party):
            actions["renew"] = "本期须驻守一次，再完成一趟自营签收或两趟第三方护送签收。"
        elif turn < term["until"] - spec["renew_window"]:
            actions["renew"] = f'第 {term["until"] - spec["renew_window"]} 班起可登记。'
        else:
            actions["renew"] = ""
    return actions


def new_party(ref: str) -> dict:
    return {"ref": ref, "cash": 0, "patrols": 0, "trips": 0, "escorted": 0, "guard_until": 0}


def open_term(game, road: str, holder: dict) -> dict:
    data, spec = game.data, game.cfg["regional"]
    seq = data["charter_seq"] = data.get("charter_seq", 0) + 1
    term = {"id": seq, "road": road, "opened": data["turn"], "until": data["turn"] + spec["duration"],
            "holder": new_party(holder["ref"]), "challenger": None, "renew": False,
            "evidence": None, "heard": [], "status": "active"}
    pay(holder, term["holder"], holder["cash"])
    term["holder"]["guard_until"] = holder["guard_until"]
    terms(game).append(term)
    return term


def enact(game, action: str, road: str, ref: str, town: str, reason: str = "") -> None:
    need(road in roads(game), "这条商路没有旗印。")
    errors = action_errors(game, road, ref, town)
    need(action in errors and not errors[action], errors.get(action) or "此时无法办理这项路权行动。")
    spec, turn = game.cfg["regional"], game.data["turn"]
    term = current(game, road)
    banner = roads(game)[road]["name"]
    party = participant(term, ref) if term else None
    caretaker = public_name(game, ref)
    if action == "claim":
        bond = new_party(ref)
        pay(owner(game, ref), bond, spec["bond"])
        term = open_term(game, road, bond)
        message = f'{caretaker}立起「{banner}」旗印，托管 {spec["bond"]} 金，任期至第 {term["until"]} 班。'
    elif action == "challenge":
        rival = new_party(ref)
        pay(owner(game, ref), rival, spec["bond"])
        term.update(challenger=rival, evidence={"opened": turn, "due": turn + spec["hearing"],
                     "holder": new_party(term["holder"]["ref"]), "challenger": new_party(ref)})
        term["heard"].append(ref)
        message = f'{caretaker}对「{banner}」提出异议，第 {term["evidence"]["due"]} 班按驻守与签收裁决。'
    elif action == "patrol":
        take(owner(game, ref), {"grain": spec["grain"]})
        party["patrols"] += 1
        party["guard_until"] = turn + spec["patrol_span"]
        if term["evidence"]:
            side = "holder" if party is term["holder"] else "challenger"
            term["evidence"][side]["patrols"] += 1
        message = f'{caretaker}用 {spec["grain"]} 袋粮驻守「{banner}」，至第 {party["guard_until"]} 班换旗。'
    else:
        term["renew"] = True
        message = f'{caretaker}登记续守「{banner}」，本期保证金届时转入新任期。'
    game.emit("charter_" + action, message + reason, actor=agent(game, ref),
              role="agent_decision" if ref.startswith("town:") else "", road=road, charter=term["id"])


def guarded(game, term: dict | None) -> bool:
    return bool(term and min(term["until"], term["holder"]["guard_until"]) > game.data["turn"])


def freight_terms(game, term: dict | None, ref: str) -> dict:
    if not term:
        return {}
    beneficiary = term["holder"]["ref"]
    earning = guarded(game, term) and ref != beneficiary
    return {"charter": term["id"], "hearing": term["evidence"]["opened"] if term["evidence"] else None,
            "beneficiary": beneficiary if earning else "", "guard_fee": game.cfg["regional"]["share"] if earning else 0}


def delivery_deadlines(game, ref: str) -> dict:
    result = {}
    for term in terms(game):
        if term["status"] != "active" or not (party := participant(term, ref)):
            continue
        evidence = term["evidence"]
        if evidence:
            side = "holder" if party is term["holder"] else "challenger"
            if not evidence[side]["trips"]:
                result[term["road"]] = evidence["due"]
        elif not party["trips"] and party.get("escorted", 0) < 2:
            result[term["road"]] = term["until"]
    return result


def finish_freight(game, trip: dict, sender: dict, delivered: int) -> None:
    road = road_between(game, trip["origin"], trip["destination"])
    escrow = trip.get("guard_escrow")
    fee = escrow["cash"] if escrow else 0
    if fee:
        recipient = owner(game, trip["beneficiary"]) if delivered else sender
        pay(escrow, recipient, fee)
        if delivered:
            stats = receipt_detail(game, road, trip["beneficiary"])
            stats["income"] += fee
            game.emit("charter_income", f'{public_name(game, trip["beneficiary"])}取得本趟守路费 {fee} 金。',
                      actor=agent(game, trip["beneficiary"]), road=road, freight=trip["id"], amount=fee)
        else:
            trip["fee_refund"] = fee
    if not road or not delivered:
        return
    ref = reference(trip["account"], trip["operator"])
    record_traffic(receipt_tally(game, road), trip)
    term = current(game, road)
    if term and term["id"] == trip.get("charter"):
        if fee and trip["beneficiary"] == term["holder"]["ref"]:
            holder = term["holder"]
            holder["escorted"] = holder.get("escorted", 0) + 1
        party = participant(term, ref)
        if party:
            party["trips"] += 1
            evidence = term["evidence"]
            if evidence and evidence["opened"] == trip.get("hearing"):
                side = "holder" if party is term["holder"] else "challenger"
                evidence[side]["trips"] += 1


def resolve(game, term: dict) -> None:
    evidence = term["evidence"]
    before, after = evidence["holder"], evidence["challenger"]
    incumbent, rival = term["holder"], term["challenger"]
    scores = {"holder": score(before), "challenger": score(after)}
    result = "holder"
    arbitrator = ""
    reason = ""
    if ready(after):
        if scores["challenger"] > scores["holder"]:
            result = "challenger"
        elif scores["challenger"] == scores["holder"]:
            neutral = next((town for key, town in game.data["towns"].items()
                            if key not in roads(game)[term["road"]]["towns"]), None)
            if neutral:
                arbitrator = neutral["leader"]
                result, reason = choose(game, "agent_decision", arbitrator, "arbitrate_road_charter",
                                        ["holder", "challenger"], {
                    "road": roads(game)[term["road"]]["name"], "scores": scores,
                    "holder": public_name(game, incumbent["ref"]), "challenger": public_name(game, rival["ref"]),
                    "evidence": {side: {key: evidence[side][key] for key in ("patrols", "trips")}
                                 for side in ("holder", "challenger")},
                    "question": "两方同分。根据在案的实际驻守与签收，应由哪方接续本路守护？",
                })
    winner = incumbent if result == "holder" else rival
    loser = rival if result == "holder" else incumbent
    pay(loser, owner(game, loser["ref"]), loser["cash"])
    term.update(challenger=None, evidence=None)
    term["verdict"] = {"winner": winner["ref"], "scores": scores, "turn": game.data["turn"],
                       "challenger_ready": ready(after), "reason": reason}
    if result == "challenger":
        term["status"] = "transferred"
        open_term(game, term["road"], rival)
    finding = "" if ready(after) else "异议方未同时提交驻守和签收。"
    game.emit("charter_verdict", f'「{roads(game)[term["road"]]["name"]}」裁决：'
              f'现任 {scores["holder"]} 分，异议方 {scores["challenger"]} 分，'
              f'由{public_name(game, winner["ref"])}持旗。{finding}{reason}',
              actor=arbitrator or agent(game, winner["ref"]),
              role="agent_decision" if arbitrator and game.providers.get("agent_decision") else "",
              road=term["road"], charter=term["id"], **term["verdict"])
    chronicle(game, term, winner, evidence)


def chronicle(game, term: dict, winner: dict, evidence: dict) -> None:
    road = roads(game)[term["road"]]["name"]
    steward = game.cfg["roles"]["steward"]
    verdict = term["verdict"]
    caretaker = public_name(game, winner["ref"])
    focus, _ = choose(game, "story", steward, "road_chronicle", ["carriers", "council"], {
        "road": road, "winner": caretaker, "ruling": verdict["scores"],
        "patrols": {side: evidence[side]["patrols"] for side in ("holder", "challenger")},
        "actual_trips": {side: evidence[side]["trips"] for side in ("holder", "challenger")},
        "previous_holder": public_name(game, term["holder"]["ref"]), "hearing_opened": evidence["opened"],
    })
    deliveries = evidence["holder"]["trips"] + evidence["challenger"]["trips"]
    if focus == "carriers":
        text = f'「{road}」听证期间，两方共拿出 {deliveries} 趟新货运回执。商路的旗交由{caretaker}掌管。'
    else:
        text = (f'「{road}」裁决在城镇账册上记为 {verdict["scores"]["holder"]} 比 '
                f'{verdict["scores"]["challenger"]}。{caretaker}取得后续驻守与承运的职责。')
    game.emit("road_chronicle", text, actor=steward, role="story", road=term["road"], charter=term["id"],
              focus=focus, hearing_opened=evidence["opened"])


def advance(game) -> None:
    turn = game.data["turn"]
    for term in list(terms(game)):
        if term["status"] != "active":
            continue
        if term["evidence"] and term["evidence"]["due"] <= turn:
            resolve(game, term)
        if term["status"] != "active" or term["until"] > turn:
            continue
        holder, road = term["holder"], term["road"]
        delivered = fulfilled(holder)
        term["status"] = "fulfilled" if delivered else "defaulted"
        if delivered:
            receipt_detail(game, road, holder["ref"])["fulfilled"] += 1
            if term["renew"]:
                open_term(game, road, holder)
            else:
                pay(holder, owner(game, holder["ref"]), holder["cash"])
        else:
            towns = game.data["towns"]
            first, second = roads(game)[road]["towns"]
            pay(holder, towns[first], holder["cash"] // 2)
            pay(holder, towns[second], holder["cash"])
        outcome = ("履约并续期。" if term["renew"] else "履约，退还保证金。") if delivered else "失约，保证金划入沿线镇库。"
        game.emit("charter_closed", f'{public_name(game, holder["ref"])}的「{roads(game)[road]["name"]}」{outcome}',
                  actor=agent(game, holder["ref"]), road=road, charter=term["id"], status=term["status"])
    game.data["charters"] = [row for row in terms(game) if row["status"] == "active" or row["until"] + 36 > turn]


def view(game) -> list[dict]:
    if not roads(game):
        return []
    p = game.actor
    ref = reference("actor", game.player)
    result = []
    for key, spec in roads(game).items():
        term = current(game, key)
        defended = guarded(game, term)
        status = "open"
        if term:
            status = "contested" if term["challenger"] else "guarded" if defended else "active"
        result.append({
            **spec, "id": key, "status": status, "term": term, "guarded": defended,
            "road_traffic": sum(receipt_tally(game, key).values()),
            "player_service": game.data.get("road_service", {}).get(key, {}).get(ref, {"fulfilled": 0, "income": 0}),
            "local": p["town"] in spec["towns"],
            "holder_name": public_name(game, term["holder"]["ref"]) if term else "",
            "challenger_name": public_name(game, term["challenger"]["ref"]) if term and term["challenger"] else "",
            "latest": next((row for row in reversed(terms(game)) if row["road"] == key and row["status"] != "active"), None),
            "actions": action_errors(game, key, ref, p["town"]) if p["town"] in spec["towns"] else {},
        })
    return result


def npc_manage(game) -> None:
    from .freight import routes

    turn = game.data["turn"]
    spec = game.cfg.get("regional", {})
    if not spec or turn % spec["council_every"] or not game.providers.get("agent_decision"):
        return
    freight = routes(game)
    candidates = []
    for key, town in game.data["towns"].items():
        ref = reference("town", key)
        options = {}
        for road, route in roads(game).items():
            if key not in route["towns"]:
                continue
            term = current(game, road)
            if not term and any(row["status"] == "active" and row["holder"]["ref"] == ref for row in terms(game)):
                continue
            quotes = [offer for offer in freight if offer["road"] == road and offer["origin"] == key
                      and not offer["perishable"] and town["cash"] >= offer["cost"] + offer["fee"]]
            for action, error in action_errors(game, road, ref, key).items():
                if error:
                    continue
                if action in {"claim", "challenge"} and town["cash"] - spec["bond"] < spec["npc_reserve"]:
                    continue
                if action == "challenge" and not any(offer["turns"] <= spec["hearing"]
                        and offer["cost"] + offer["fee"] <= town["cash"] - spec["bond"] for offer in quotes):
                    continue
                food_reserve = town["households"] * (3 if town.get("settlement") else 1)
                if action == "patrol" and stock(town, "grain") - spec["grain"] < food_reserve:
                    continue
                evidence = term["evidence"] if term else None
                options[f"{action}/{road}"] = {
                    "action": action, "road": route["name"], "road_traffic": sum(receipt_tally(game, road).values()),
                    "own_trips": receipt_tally(game, road).get(ref, 0),
                    "current_offers": [{"item": offer["item_name"], "capacity": offer["units"], "turns": offer["turns"],
                                        "buy": offer["cost"], "deliver": offer["bid"], "fee": offer["fee"]} for offer in quotes],
                    "holder": public_name(game, term["holder"]["ref"]) if term else "",
                    "expires": term["until"] if term else None,
                    "hearing_due": evidence["due"] if evidence else None,
                    "hearing_score": {side: score(evidence[side]) for side in ("holder", "challenger")} if evidence else {},
                }
        if options:
            candidates.append((key, ref, town, options))
    if candidates:
        key, ref, town, options = candidates[(turn // spec["council_every"]) % len(candidates)]
        choice, reason = choose(game, "agent_decision", town["leader"], "manage_road_charter", ["wait", *options], {
            "town": town["name"], "cash": town["cash"], "grain": stock(town, "grain"), "households": town["households"],
            "bond": spec["bond"], "patrol_grain_cost": spec["grain"], "opportunities": options,
            "terms": f'每任须驻守一次，并有一趟自营签收或两趟第三方护送签收。异议方须在 {spec["hearing"]} 班内驻守并自营交货。',
        })
        if choice in options:
            action, road = choice.split("/", 1)
            enact(game, action, road, ref, key, reason)

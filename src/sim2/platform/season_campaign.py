"""Play a persistent seasonal economy by advancing to the next decision window."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..world.drives import DriveCalculator

if TYPE_CHECKING:
    from .scheduled_transport import ScheduledTransport


PLAYER = "@player"


class SeasonCampaign:
    def __init__(self, session: ScheduledTransport):
        self.session = session
        self.cfg = session.config["campaign"]
        self.data = session.state.get("campaign", {})

    def start(self) -> None:
        if not self.data:
            c = self.cfg
            self.data = {
                "season": 1, "turn": 1, "elapsed": 0, "plan": "", "target": "", "path": "company",
                "cash": {**dict.fromkeys(c["residents"], c["household_cash"]), PLAYER: c["opening_cash"]},
                "markets": {key: {"stock": row["demand"], "backup_stock": row["demand"], "reserve": 0, "short": 0, "trust": {},
                                   "holder": "", "until": 0} for key, row in c["markets"].items()},
                "signals": {"shortages": 0, "deliveries": 0, "lessons": 0, "depletion": 0}, "projects": {},
                "habitats": {key: row["initial"] for key, row in c["habitats"].items()},
                "skills": {}, "shifts": {}, "ambitions": {}, "settled": {}, "mandates": {}, "initiatives": {}, "crews": list(c["crews"]), "seasons": [], "record": self.new_record(),
            }
            self.session.state["campaign"] = self.data
            # A signed tutorial delivery gives its actual receiver a reference for this captain.
            for key, row in c["markets"].items():
                receipts = [r for r in self.session.state["history"]
                            if r["kind"] == "delivery" and r["actor"] == row["buyer"]]
                if receipts:
                    self.data["markets"][key]["trust"][PLAYER] = 1
                    self.event("reference", "此前的签收人成了你的第一位保人。", sources=receipts[-1:])
        self.session.state["campaign_active"] = True

    @staticmethod
    def new_record() -> dict:
        return {"profit": 0, "delegated": 0, "renewals": 0, "winter": [], "rulings": 0,
                "maintenance": False, "supported": False, "signed": False, "workers": []}

    @property
    def winter(self) -> bool:
        return self.data["turn"] > self.cfg["season_length"] - self.cfg["winter_turns"]

    def name(self, actor: str) -> str:
        return "你" if actor == PLAYER else self.session.config["people"][actor]["name"]

    def event(self, kind: str, text: str, *, actor: str = "", role: str = "", sources=None, **facts) -> dict:
        self.session.emit("campaign_" + kind, actor=self.session.player if actor == PLAYER else actor or self.session.player,
                          role=role, text=text, based_on=sources, season=self.data["season"],
                          turn=self.data["turn"], **facts)
        return self.session.events[-1]

    def choice(self, role: str, actor: str, options: list[str], task: str, **facts) -> str:
        return self.session.choose(role, actor, options, task, facts)

    def transfer(self, payer: str, recipient: str, amount: int) -> None:
        cash = self.data["cash"]
        if amount < 0 or cash[payer] < amount:
            from .scheduled_transport import TransportConflict
            raise TransportConflict("这笔支出超过了付款人的余额。")
        cash[payer] -= amount
        cash[recipient] += amount

    def ports(self) -> dict:
        return {key: port for key, port in self.cfg["ports"].items()
                if port.get("opens_after", 0) < self.data["season"]
                and self.data["signals"]["deliveries"] >= port.get("requires_deliveries", 0)}

    def markets(self) -> dict:
        return {key: row for key, row in self.cfg["markets"].items()
                if {row["origin"], row["destination"]} <= self.ports().keys()}

    def quote(self, key: str) -> int:
        market = self.cfg["markets"][key]
        short = self.data["markets"][key]["short"]
        return market["freight"] + min(short, 3) * 2

    def view(self) -> dict:
        d, c = self.data, self.cfg
        orders = []
        for key, row in self.markets().items():
            book = d["markets"][key]
            quote = self.quote(key)
            orders.append({"id": key, "name": row["title"], "cargo": row["cargo"],
                           "from": c["ports"][row["origin"]]["name"], "to": c["ports"][row["destination"]]["name"],
                           "origin": row["origin"], "destination": row["destination"],
                           "map_via": row.get("map_via"), "map_detour": row.get("map_detour"),
                           "cargo_sprite": row.get("cargo_sprite"),
                           "quote": quote, "net": quote - c["fee"] - c["wage"], "stock": book["stock"],
                           "short": book["short"], "holder": self.name(book["holder"]) if book["holder"] else "",
                           "disputed": bool(self.dispute(key)), "until": max(0, book["until"] - d["elapsed"])})
        projects = []
        for key, issue in d["projects"].items():
            spec = self.project(key)
            projects.append({**issue, "id": key, "domain": spec["domain"], "port": spec.get("port"),
                             "activity": spec["activity"], "cost": spec["cost"]})
        return {"title": c["title"], "brief": c["brief"], "season": d["season"], "turn": d["turn"],
                "length": c["season_length"], "winter": self.winter, "plan": d["plan"], "target": d["target"],
                "capital": d["cash"][PLAYER], "orders": orders, "projects": projects,
                "habitats": {c["habitats"][key]["name"]: [value, c["habitats"][key]["capacity"]]
                             for key, value in d["habitats"].items()}, "paths": c["paths"],
                "path_goals": c["path_goals"], "path": d["path"], "stake": c["stake"], "hire": c["hire_cost"], "fee": c["fee"], "wage": c["wage"],
                "record": d["record"], "seasons": d["seasons"][-3:],
                "ports": self.ports(),
                "skills": {self.name(k): n for k, n in d["skills"].items()}}

    def action(self, command: str, target: str) -> None:
        from .scheduled_transport import TransportConflict
        d, c = self.data, self.cfg
        if command == "season_path" and target in c["paths"]:
            d["path"] = target
        elif command in {"season_step", "season_watch"}:
            remaining = c["season_length"] - d["turn"] + 1 if command == "season_watch" else 1
            for _ in range(remaining):
                self.step()
        elif command == "season_plan":
            plan, _, key = target.partition("/")
            if plan in {"bid", "hire", "guarantee", "detour", "source", "appeal", "compensate"}:
                if plan in {"appeal", "compensate"} and (key not in self.markets() or not self.dispute(key)):
                    raise TransportConflict("没有尚待处理的缺供凭据。")
                if key not in self.markets() or (plan != "appeal" and d["cash"][PLAYER] < c["stake"]):
                    raise TransportConflict("当前没有可担保的这张委托，或周转金不足。")
            elif plan == "fund":
                if key not in d["projects"] or d["projects"][key]["status"] != "proposed":
                    raise TransportConflict("这项提案已换届或尚未提出。")
                if d["cash"][PLAYER] < self.project(key)["cost"]:
                    raise TransportConflict("周转金不足以资助这项提案。")
            elif plan not in {"work", "wait"} or key:
                raise TransportConflict("这一潮没有这项安排。")
            d.update(plan=plan, target=key)
        else:
            raise TransportConflict("当前无法执行这项战役行动。")

    def project(self, key: str) -> dict:
        if key in self.data["initiatives"]:
            return self.data["initiatives"][key]
        base, _, successor = key.partition("/")
        spec = self.cfg["projects"][base]
        return {**spec, "participant": successor} if successor else spec

    def adopted(self, effect: str) -> list[tuple[str, dict]]:
        return [(key, issue) for key, issue in self.data["projects"].items()
                if self.project(key)["effect"] == effect and issue["status"] == "adopted"]

    def use(self, key: str, actor: str, source: dict) -> dict:
        issue = self.data["projects"][key]
        spec = self.project(key)
        issue["uses"] += 1
        issue["last_used"] = self.data["elapsed"]
        return self.event("use", f"{self.name(actor)}实际完成了「{spec['activity']}」，累计 {issue['uses']} 次。",
                          actor=actor, project=key, sources=[source], uses=issue["uses"])

    def priorities(self, actor: str, skills: int) -> list[dict]:
        rules = {"needs": [{"id": "income", "target": self.cfg["household_cash"]},
                           {"id": "independence", "target": 3}]}
        return DriveCalculator(rules).calculate({"needs": {"income": self.data["cash"][actor],
                                                            "independence": skills}})

    def dispute(self, key: str) -> list[dict]:
        rows = [r for r in self.session.state["history"] if r["kind"] == "campaign_shortage" and r.get("market") == key]
        return rows[-1:] if rows and rows[-1]["id"] > self.data["settled"].get(key, 0) else []

    def settlement(self) -> None:
        d, c = self.data, self.cfg
        plan, key = d["plan"], d["target"]
        if plan not in {"appeal", "compensate"}:
            return
        evidence = self.dispute(key)
        if not evidence:
            return
        row = self.markets()[key]
        official = c["civic_fund"]
        if plan == "compensate":
            self.transfer(PLAYER, row["buyer"], c["stake"])
            d["record"]["profit"] -= c["stake"]
            text = f"你向{row['title']}支付{c['stake']}分补偿，双方结清这笔欠单。"
            who = PLAYER
        else:
            verdict = self.choice("agent_decision", official, ["priority", "deny"], "hear_petition",
                                  receipt=evidence[0]["text"], petitioner=self.name(row["buyer"]))
            text = f"{self.name(official)}复核缺供单，" + ("裁定本潮优先调度。" if verdict == "priority" else "维持原先次序。")
            if verdict == "priority":
                d["mandates"][key] = d["elapsed"]
            who = official
        d["settled"][key] = evidence[0]["id"]
        self.event("ruling", text, actor=who, role="" if who == PLAYER else "agent_decision",
                   sources=evidence, market=key)

    def ship(self, key: str, available: list[str], quantity: int, stock: str, player_worked: bool) -> tuple[bool, bool]:
        d, c = self.data, self.cfg
        public, record = c["public_market"], d["record"]
        row, book = c["markets"][key], d["markets"][key]
        buyer, seller = row["buyer"], row["seller"]
        protected = self.adopted("reserve")
        if protected:
            protected = [min(protected, key=lambda item: (item[1]["uses"], item[1].get("adopted_at", 0), item[0]))]
        production = self.adopted("production") if key == c["workshop_market"] else []
        alternative = d["target"] == key and d["plan"] in {"source", "detour"}
        quote = self.quote(key)
        offered = d["plan"] in {"bid", "hire", "detour", "source"} and d["target"] == key
        carriers = list(available)
        if offered:
            carriers.insert(0, PLAYER)
        trust = book["trust"]
        incumbent = book["holder"] if book["until"] > d["elapsed"] else ""
        carriers.sort(key=lambda a: (a != incumbent, -trust.get(a, 0),
                                     not (a == PLAYER and offered)))
        # A guarantee underwrites a real crew and gives a first-time carrier access.
        guarantee = d["plan"] == "guarantee" and d["target"] == key
        if protected and self.winter and key == public:
            # A public rotation can supersede an incumbent during winter.
            rested = [a for a in available if a not in record["workers"]]
            if rested:
                carriers.insert(0, carriers.pop(carriers.index(rested[0])))
        if guarantee:
            carriers.insert(0, carriers.pop(carriers.index(available[-1])))
        alternate_seller = next((a for a in c["residents"] if a not in {buyer, seller}), seller)
        unit_price = row["price"]
        if alternative and d["plan"] == "source":
            seller = alternate_seller
            unit_price += 2
        cost = quote + unit_price * quantity
        if d["cash"][buyer] < cost:
            return False, player_worked
        carrier = self.choice("agent_decision", buyer, [*carriers, "defer"], "award_contract",
                              market=row["title"], trust=trust, incumbent=incumbent, guarantee=guarantee,
                              fee=quote, treasury=d["cash"][buyer])
        if carrier == "defer":
            return False, player_worked
        worker = carrier if carrier != PLAYER else available[0]
        hired = carrier == PLAYER and d["plan"] == "hire"
        wage = c["hire_cost"] if hired else c["wage"]
        drives = self.priorities(worker, d["skills"].get(worker, 0))
        wants_raise = self.winter and d["shifts"].get(worker, 0) >= c["charter_term"]
        terms = ["counter", "accept", "decline"] if wants_raise else ["accept", "counter", "decline"]
        choice = self.choice("agent_decision", worker, terms, "accept_contract",
                             wage=wage, old_contract=incumbent, guarantee=guarantee,
                             drives=drives)
        if choice == "counter":
            premium = c["fee"]
            can_pay = d["cash"][buyer] >= cost + premium
            agreement = self.choice("agent_decision", buyer, ["accept", "decline"], "answer_counteroffer",
                                    worker=self.name(worker), premium=premium, shortage=book["short"]) if can_pay else "decline"
            if agreement == "accept":
                quote += premium
                wage += premium
                self.event("counteroffer", f"{self.name(worker)}要求加薪{premium}分，{row['title']}同意增加运费。",
                           actor=buyer, role="agent_decision", market=key)
            choice = agreement
        if choice != "accept":
            self.event("refusal", f"{self.name(worker)}拒绝了{row['title']}这班{wage}分的差事。",
                       actor=worker, role="agent_decision", market=key)
            return False, player_worked
        if d["plan"] == "work" and carrier != PLAYER and not player_worked:
            hand = PLAYER
            player_worked = True
        else:
            hand = worker
        if alternative:
            self.transfer(PLAYER, c["civic_fund"], c["stake"])
            record["profit"] -= c["stake"]
        self.transfer(buyer, seller, unit_price * quantity)
        self.transfer(buyer, carrier, quote)
        self.transfer(carrier, hand, wage)
        self.transfer(carrier, c["civic_fund"], c["fee"])
        if guarantee:
            self.transfer(PLAYER, worker, c["stake"])
        last_holder = book["holder"]
        if carrier != last_holder or not incumbent:
            book.update(holder=carrier, until=d["elapsed"] + c["charter_term"])
            if last_holder == carrier == PLAYER:
                record["renewals"] += 1
        trust[carrier] = min(4, trust.get(carrier, 0) + 1)
        book[stock] -= quantity
        book["reserve"] += quantity
        d["signals"]["deliveries"] += 1
        available.remove(worker)
        d["shifts"][worker] = d["shifts"].get(worker, 0) + 1
        if carrier == PLAYER:
            record["profit"] += quote - wage - c["fee"]
            record["delegated"] += int(hired)
        if guarantee and key == public:
            record["supported"] = True
        if key == public and self.winter and (guarantee or protected):
            record["winter"].append(d["turn"])
            if worker not in record["workers"]:
                record["workers"].append(worker)
        net = quote - wage - c["fee"]
        receipt = self.event("trade", f"{self.name(carrier)}承运，{row['title']}签收{quantity}份{row['cargo']}。"
                             f"运费{quote}分，工钱{wage}分，泊费{c['fee']}分，承运结余{net}分。",
                             actor=buyer, role="agent_decision", market=key, carrier=carrier,
                             seller=seller, purchase=unit_price * quantity, guarantee=guarantee,
                             origin=row["origin"], destination=row["destination"],
                             route=d["plan"] if alternative else "regular",
                             worker=worker, units=quantity, wage=wage, wage_to=hand, net=net, freight=quote)
        if guarantee:
            record["profit"] -= c["stake"]
        if production and quantity > row["demand"]:
            project, _ = min(production, key=lambda entry: entry[1]["uses"])
            self.use(project, seller, receipt)
        for project, _issue in self.adopted("crew"):
            if self.project(project)["participant"] == worker:
                self.use(project, worker, receipt)
        if key == public and protected and self.winter:
            self.use(protected[0][0], buyer, receipt)
            record["rulings"] += 1
            if protected[0][1].get("patron") == PLAYER:
                record["charter_used"] = True
        return True, player_worked

    def harvest(self, key: str, requested: int) -> int:
        spec = self.cfg["habitats"].get(key)
        if not spec:
            return requested
        d = self.data
        growth = spec["winter_regrowth"] if self.winter else spec["regrowth"]
        available = min(spec["capacity"], d["habitats"][key] + growth)
        harvested = min(available, requested)
        remaining = available - harvested
        d["habitats"][key] = remaining
        if harvested < requested:
            d["signals"]["depletion"] += 1
            self.event("depletion", f"{spec['name']}仅供采收{harvested}份，仓库比计划少进{requested - harvested}份。",
                       market=key)
        rotation = self.adopted("restore")
        if rotation and remaining < spec["capacity"] // 2:
            project, _ = rotation[d["elapsed"] % len(rotation)]
            who = self.project(project)["participant"]
            decision = self.choice("agent_decision", who, ["restore", "rest"], "restore_habitat",
                                   site=spec["name"], reserves=remaining, capacity=spec["capacity"])
            if decision == "restore":
                d["habitats"][key] = min(spec["capacity"], remaining + spec["restoration"])
                source = self.latest(project, "adopt")[0]
                self.use(project, who, source)
        return harvested

    def trade(self) -> None:
        d, c = self.data, self.cfg
        markets = self.markets()
        public = c["public_market"]
        protected = self.adopted("reserve")
        keys = sorted(markets, key=lambda k: (-d["markets"][k]["short"], -self.quote(k)))
        if protected and self.winter and public in keys:
            keys.remove(public)
            keys.insert(0, public)
        for key in reversed(keys.copy()):
            if d["mandates"].get(key) == d["elapsed"]:
                keys.remove(key)
                keys.insert(0, key)
        available = sorted(d["crews"], key=lambda who: (d["cash"][who], -d["skills"].get(who, 0)))
        slots = max(1, len(available) - int(self.winter))
        if d["elapsed"] == 0:
            slots = min(slots, c["opening_slots"])
        player_worked = False
        for key in keys:
            row, book = markets[key], d["markets"][key]
            buyer = row["buyer"]
            production = self.adopted("production") if key == c["workshop_market"] else []
            book["stock"] += self.harvest(key, row["demand"] + bool(production))
            book["backup_stock"] = min(2 * row["demand"], book["backup_stock"] + 1)
            # Producers keep up to three tides of output. Surplus stays in the origin warehouse.
            book["stock"] = min(book["stock"], 3 * row["demand"])
            stock = "backup_stock" if d["target"] == key and d["plan"] == "source" else "stock"
            qty = min(book[stock], row["demand"] + bool(production))
            units_needed = row["demand"]
            alternative = d["target"] == key and d["plan"] in {"source", "detour"}
            if qty and (slots or alternative) and available:
                sailed, player_worked = self.ship(key, available, qty, stock, player_worked)
                slots = max(0, slots - int(sailed))
            consumed = min(units_needed, book["reserve"])
            book["reserve"] -= consumed
            # Residents buy finished goods and services, replenishing the purchasing institution.
            if consumed:
                retail = (row["price"] + self.quote(key) // row["demand"]) * consumed
                customers = sorted((who for who in c["residents"] if who != buyer),
                                   key=lambda who: -d["cash"][who])
                for who in customers:
                    spend = min(retail, max(0, d["cash"][who] - c["stake"]), max(c["wage"], retail // 2))
                    self.transfer(who, buyer, spend)
                    retail -= spend
            if consumed < units_needed:
                book["short"] += 1
                d["signals"]["shortages"] += 1
                self.event("shortage", f"{row['title']}少了{units_needed - consumed}份{row['cargo']}，"
                           f"下一班报价{self.quote(key)}分。", actor=buyer, market=key)
            else:
                book["short"] = 0
        if d["plan"] == "work" and not player_worked:
            fund = c["civic_fund"]
            paid = min(c["wage"], d["cash"][fund])
            self.transfer(fund, PLAYER, paid)
            self.event("wage", f"你替公共值守领到{paid}分。", actor=PLAYER)

    def ambitions(self) -> list[str]:
        """Residents can pursue a new calling after lived experience and actual uptake."""
        d, c = self.data, self.cfg
        candidates = []
        stages = d.setdefault("ambitions", {})
        for who, wishes in c.get("ambitions", {}).items():
            stage = stages.get(who, 0)
            if stage >= len(wishes):
                continue
            key = f"calling-{who}-{stage}"
            existing = d["projects"].get(key)
            if existing:
                if existing["uses"] > 0:
                    stages[who] = stage + 1
                continue
            if key in d["initiatives"]:
                candidates.append(key)
                continue
            wish = wishes[stage]
            skills, shifts = d["skills"].get(who, 0), d["shifts"].get(who, 0)
            if skills < wish["lessons"] or shifts < wish["shifts"]:
                continue
            choice = self.choice("agent_decision", who, ["pursue", "wait"], "choose_life_goal",
                                 experience=skills, shifts=shifts, wish=wish["title"],
                                 needs=self.priorities(who, skills))
            if choice != "pursue":
                continue
            spec = self.project(wish["capability"])
            sponsor = next(a for a in [spec["sponsor"], *c["residents"]] if a != who)
            d["initiatives"][key] = {**spec, "participant": who, "sponsor": sponsor,
                                     "question": wish["title"], "proposal": wish["proposal"]}
            sources = [r for r in [*self.session.state["history"], *self.session.events]
                       if (r["kind"] == "campaign_trade" and r.get("worker") == who)
                       or (r["kind"] == "campaign_learning" and r.get("actor") == who)]
            self.event("ambition", wish["title"], actor=who, role="agent_decision",
                       project=key, sources=sources[-2:])
            candidates.append(key)
        return candidates

    def director(self) -> None:
        d, c = self.data, self.cfg
        issues = d["projects"]
        # Revisit yesterday's proposal even when a new line of development opens.
        for key, issue in list(issues.items()):
            spec = self.project(key)
            if issue["status"] == "observing" and d["elapsed"] >= issue["review_at"]:
                issue["review_at"] += c["charter_term"]
                review = self.choice("director", "director", ["revisit", "observe"], "review_open_question",
                                     question=issue["title"], evidence=d["signals"], prior=issue["baseline"])
                if review == "revisit":
                    action = self.choice("god", "god", ["propose", "observe"], "season_institution",
                                         issue=issue["title"], proposal=spec["proposal"], cost=spec["cost"])
                    if action == "propose":
                        issue.update(status="proposed", proposal=spec["proposal"])
                        self.event("proposal", spec["proposal"], role="god", actor="god", project=key,
                                   sources=self.latest(key, "agenda"))
                continue
            if (issue["status"] == "adopted" and d["elapsed"] >= issue["review_at"]
                    and (spec["effect"] != "reserve" or d["turn"] == c["season_length"])):
                used = issue["uses"] - issue.get("previous_uses", 0)
                options = ["continue"] if used else ["revise", "observe"]
                verdict = self.choice("director", "director", options, "review_society",
                                      original_question=issue["title"], actual_uses=used,
                                      total_uses=issue["uses"], first_season=issue["opened"])
                issue.update(previous_uses=issue["uses"], review_at=d["elapsed"] + c["charter_term"])
                reason = f"复核期间居民实际采用{used}次。" if used else "复核期无人采用，须重谈运行条件。"
                report = self.event("review", issue["title"] + reason, actor="director", role="director",
                                    project=key, sources=self.latest(key, "use") or self.latest(key, "adopt"))
                if verdict == "revise":
                    issue["status"] = "proposed"
                    if spec["effect"] == "crew" and spec["participant"] not in c["crews"] and not any(
                            self.project(other)["participant"] == spec["participant"] for other, _ in self.adopted("crew")):
                        d["crews"].remove(spec["participant"])
                    self.event("proposal", f"原约到期，重新征集「{spec['proposal']}」的出资人。",
                               project=key, sources=[report])
                continue
            if issue["status"] != "proposed":
                continue
            sponsored = d["plan"] == "fund" and d["target"] == key
            payer = PLAYER if sponsored else spec["sponsor"]
            participant = spec["participant"]
            if d["cash"][payer] < spec["cost"]:
                continue
            if payer != PLAYER:
                sponsor = self.choice("agent_decision", payer, ["support", "defer"], "sponsor_institution",
                                      proposal=spec["proposal"], cost=spec["cost"], balance=d["cash"][payer])
                if sponsor == "defer":
                    continue
            approve = self.choice("agent_decision", participant, ["adopt", "decline"], "ratify_proposal",
                                  proposal=spec["proposal"], payer=self.name(payer), cost=spec["cost"],
                                  experience=d["skills"].get(participant, 0))
            if approve == "decline":
                issue["reviews"] += 1
                self.event("decline", f"{self.name(participant)}暂缓「{spec['proposal']}」。", actor=participant,
                           role="agent_decision", project=key)
                continue
            if spec["effect"] == "reserve":
                parties = {c["markets"][k]["buyer"] for k in (c["public_market"], c["workshop_market"])}
                objector = None
                for party in sorted(parties):
                    vote = self.choice("agent_decision", party, ["sign", "object"], "approve_right_of_access",
                                       proposal=spec["proposal"], share_with=self.name(participant),
                                       winter_windows=c["winter_turns"])
                    if vote == "object":
                        objector = party
                        break
                if objector:
                    issue["reviews"] += 1
                    self.event("objection", "受影响的一方要求重议准入条款，本潮沿用原来的次序。",
                               role="agent_decision", actor=objector, project=key)
                    continue
            self.transfer(payer, participant, spec["cost"])
            issue.update(status="adopted", patron=payer, adopted_at=d["elapsed"], review_at=d["elapsed"] + c["charter_term"])
            adoption = self.event("adopt", f"{self.name(payer)}出资{spec['cost']}分，{self.name(participant)}承办「{spec['proposal']}」。",
                                  role="agent_decision", actor=participant, project=key, sponsored=sponsored,
                                  sources=self.latest(key, "proposal"))
            if sponsored:
                d["record"]["profit"] -= spec["cost"]
            if spec["effect"] == "reserve":
                d["record"]["signed"] = sponsored
            if spec["effect"] == "crew" and participant not in d["crews"]:
                d["crews"].append(participant)
                self.learn(participant, adoption)

        evening = set(c["residents"])
        for key, issue in sorted(self.adopted("teach"), key=lambda item: item[1]["uses"]):
            spec = self.project(key)
            teacher = spec["participant"]
            people = [who for who in c["residents"] if who in evening and who != teacher]
            if teacher not in evening or not people:
                continue
            student = min(people, key=lambda a: d["skills"].get(a, 0))
            join = self.choice("agent_decision", student, ["attend", "work"], "community_lesson",
                               skill=d["skills"].get(student, 0), teacher=spec["participant"])
            if join == "attend":
                evening.difference_update((teacher, student))
                source = self.latest(key, "adopt")[0]
                lesson = self.use(key, student, source)
                self.learn(student, lesson)

        candidates = [key for key, spec in c["projects"].items() if key not in issues
                      and d["signals"][spec["signal"]] >= spec["threshold"]]
        candidates.extend(self.ambitions())
        # After adoption, a trained resident can found a successor institution.
        if not candidates and set(c["projects"]) <= issues.keys() and d["turn"] == 1:
            for base, spec in c["projects"].items():
                if issues[base]["uses"] < 2:
                    continue
                for who, level in d["skills"].items():
                    key = base + "/" + who
                    if level >= 2 and who not in {spec["sponsor"], spec["participant"]} and key not in issues:
                        candidates.append(key)
        # A model may originate a direction grounded in a public event even after
        # all authored starting opportunities have been settled.
        facts = [r for r in self.session.events if r["kind"] in {
            "campaign_trade", "campaign_shortage", "campaign_learning", "campaign_use", "campaign_depletion"
        } and r["season"] == d["season"] and r["turn"] == d["turn"]]
        can_invent = bool(self.session.providers and facts and (not issues or d["turn"] == 1)
                          and not any(i["status"] == "proposed" for i in issues.values()))
        if can_invent:
            candidates.append("initiative")
        if not candidates:
            return
        key = self.choice("director", "director", candidates + ["observe"], "season_agenda",
                          candidates={k: self.project(k)["question"] if k != "initiative" else "从公开事实创议新方向，自拟议题" for k in candidates},
                          observations=[r["text"] for r in facts][-8:], signals=d["signals"],
                          prior=[(i["title"], i["uses"]) for i in issues.values()][-6:],
                          season=d["season"])
        if key == "observe":
            return
        director_title = self.session.authored_text
        if key == "initiative":
            if not director_title:
                return
            key = self.originate(director_title, facts)
            if not key:
                return
        spec = self.project(key)
        title = director_title or spec["question"]
        if "/" in key:
            title = self.name(spec["participant"]) + " · " + title
        signals = {"deliveries": "trade", "shortages": "shortage", "lessons": "learning", "depletion": "depletion"}
        if key.startswith("calling-"):
            evidence = self.latest(key, "ambition")
        elif key in d["initiatives"]:
            evidence = facts[-8:]
        else:
            kind = signals[spec["signal"]]
            evidence = [row for row in facts[-8:] if row["kind"] == "campaign_" + kind] or self.latest("", kind)
        agenda = self.event("agenda", title, role="director", actor="director", project=key, sources=evidence)
        decision = self.choice("god", "god", ["propose", "observe"], "season_institution",
                               issue=title, proposal=spec["proposal"], cost=spec["cost"],
                               implementer=spec["participant"], existing=list(issues))
        issues[key] = {"title": title, "status": "proposed", "uses": 0, "reviews": 0,
                       "opened": d["season"], "proposal": spec["proposal"]}
        if decision == "observe":
            issues[key].update(status="observing", baseline=dict(d["signals"]),
                               review_at=d["elapsed"] + c["charter_term"])
            self.event("observation", "先观察已有办法，届时按实际结果复议。",
                       role="god", actor="god", project=key, sources=[agenda])
        else:
            self.event("proposal", spec["proposal"], role="god", actor="god", project=key, sources=[agenda])

    def originate(self, question: str, facts: list[dict]) -> str:
        d, c = self.data, self.cfg
        if any(i["title"] == question for i in d["projects"].values()):
            return ""
        options = {p["effect"]: p for p in c["projects"].values()}
        effect = self.choice("god", "god", list(options), "design_institution",
                             question=question, observations=[r["text"] for r in facts][-8:],
                             capabilities={k: v["activity"] for k, v in options.items()})
        proposal = self.session.authored_text or options[effect]["proposal"]
        actor = self.choice("god", "god", c["residents"], "identify_implementer", proposal=proposal,
                            skills=d["skills"], roles={k: v["goal"] for k, v in self.session.config["people"].items()})
        sponsors = [who for who in c["residents"] if who != actor]
        sponsor = self.choice("god", "god", sponsors, "identify_sponsor", implementer=actor, proposal=proposal)
        key = f"initiative-{d['elapsed']}"
        d["initiatives"][key] = {**options[effect], "question": question, "proposal": proposal,
                                 "participant": actor, "sponsor": sponsor}
        return key

    def latest(self, project: str, kind: str) -> list[dict]:
        for rows in (self.session.events, self.session.state["history"]):
            for row in reversed(rows):
                if row["kind"] == "campaign_" + kind and (not project or row.get("project") == project):
                    return [row]
        return []

    def learn(self, who: str, source: dict) -> None:
        d = self.data
        outcome = self.choice("agent_reflection", who, ["learn", "practice"], "remember_practice",
                              evidence=source["text"], skill=d["skills"].get(who, 0))
        if outcome == "learn":
            d["skills"][who] = d["skills"].get(who, 0) + 1
            d["signals"]["lessons"] += 1
            self.event("learning", f"{self.name(who)}从这次经历学得一项经验，目前熟练度{d['skills'][who]}。",
                       role="agent_reflection", actor=who, sources=[source])

    def step(self) -> None:
        d, c = self.data, self.cfg
        season, turn = d["season"], d["turn"]
        opening_cash = d["cash"][PLAYER]
        first_event = len(self.session.events)
        before_ports = self.ports()
        self.settlement()
        self.trade()
        self.director()
        current = [r for r in self.session.events if r.get("season") == d["season"] and r.get("turn") == d["turn"]]
        if current:
            records = {str(i): r["text"] for i, r in enumerate(current)}
            selected = self.choice("story", "story", list(reversed(records)), "season_chapter",
                                   records=records, previous=[r["text"] for r in self.latest("", "chapter")])
            source = current[int(selected)]
            earlier = self.latest(source.get("project", ""), "chapter") if source.get("project") else []
            self.event("chapter", self.session.authored_text or source["text"], actor="story", role="story",
                       sources=[*earlier, source], project=source.get("project", ""))
        if d["turn"] == c["season_length"]:
            r = d["record"]
            public = self.adopted("reserve")
            if public and d["cash"][c["civic_fund"]] >= c["fee"]:
                self.transfer(c["civic_fund"], self.project(public[0][0])["participant"], c["fee"])
                r["maintenance"] = True
            goals = {"company": r["profit"] > 0 and r["delegated"] > 0 and r["renewals"] > 0,
                     "service": (r["supported"] or any(i.get("patron") == PLAYER for _, i in public)) and len(set(r["winter"])) >= c["winter_turns"] and len(r["workers"]) >= 2 and r["maintenance"],
                     "charter": bool(r.get("charter_used"))}
            d["seasons"].append({"season": d["season"], "path": c["paths"][d["path"]], "goals": goals,
                                 "won": goals[d["path"]], **r})
            self.event("season", f"第{d['season']}季收束，{c['paths'][d['path']]}"
                       + ("达成。" if goals[d["path"]] else "尚待完成。"))
            d.update(season=d["season"] + 1, turn=1, record=self.new_record())
        else:
            d["turn"] += 1
        for key in self.ports().keys() - before_ports.keys():
            self.event("market_open", f"{c['ports'][key]['name']}凭往季实绩开市，新的买主开始收货。",
                       sources=self.latest("", "trade"), port=key)
        changes = self.session.events[first_event:]
        feedback = self.player_feedback(d["plan"], d["target"], changes)
        self.event("tide_result", f"第{season}季第{turn}潮结算。", sources=changes,
                   settled_season=season, settled_turn=turn, plan=d["plan"], target=d["target"],
                   opening_cash=opening_cash, closing_cash=d["cash"][PLAYER], feedback=feedback)
        d["elapsed"] += 1
        d.update(plan="", target="")

    def player_feedback(self, plan: str, target: str, events: list[dict]) -> str:
        if plan == "fund":
            for event in events:
                if event.get("project") != target:
                    continue
                if event.get("sponsored") or event["kind"] in {"campaign_decline", "campaign_objection"}:
                    return event["text"]
            return "本潮尚未核准出资，周转金未扣除。"
        if plan in {"bid", "hire", "detour", "source", "guarantee", "appeal", "compensate"}:
            for event in events:
                if event.get("market") != target:
                    continue
                if event["kind"] == "campaign_ruling":
                    return event["text"]
                if event["kind"] == "campaign_trade":
                    if event.get("guarantee"):
                        return f"担保费 {self.cfg['stake']} 分已付。{event['text']}"
                    if plan in {"bid", "hire"} and event["carrier"] != PLAYER:
                        return f"你的报价未成交。{event['text']}"
                    if plan in {"detour", "source"} and event["route"] == plan:
                        return f"费用 {self.cfg['stake']} 分已付。{event['text']}"
                    return event["text"]
                if event["kind"] == "campaign_refusal":
                    return event["text"]
            return "本潮没有为这项安排结算。"
        if plan == "work":
            for event in events:
                if event.get("wage_to") == PLAYER:
                    return f"你参与了交割，工钱 {event['wage']} 分已到账。"
                if event["kind"] == "campaign_wage":
                    return event["text"]
        return "本潮由居民自行安排。"

"""Authoritative shared frontier state and revision-checked player commands."""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from . import charters, combat, commissions, diplomacy, expeditions, freight, recycling, roadworks, settlements
from .economy import FrontierConflict, give, move, need, pay, stock, take, trade
from .progression import encounter_profile, expedition_turns, hunt_rank, hunting_drops, provisions, update_authored_content


def make_actor(cash: int, town: str, gear: str, durability: int) -> dict:
    return {"cash": cash, "stock": {"ration": 1}, "town": town, "region": "", "gear": gear,
            "durability": durability, "health": combat.MAX_HEALTH, "xp": 0, "perks": [], "journal": {},
            "fight": None, "lost": {}, "capacity": 6}


def level(xp: int) -> int:
    from math import isqrt
    return max(1, (isqrt(1 + 4 * (xp // 4 + 2)) - 1) // 2)


class Frontier:
    key = "frontier_world"

    def __init__(self, platform: Any, player: str | None = None, providers: dict | None = None):
        self.platform = platform
        self.store = platform.store
        self.repo = self.store.repositories
        setting = self.repo.metadata.get("setting", {})
        self.cfg = deepcopy(setting.get("frontier"))
        self.locale = setting.get("locale", "en")
        self.agent_observation = (self.cfg or {}).get("agent_observation", {})
        self.agent_prompt = self.repo.memory.get_prompt("agent", {}) or {}
        self.presentation = {"art": deepcopy((setting.get("ui") or {}).get("frontier_art", {}))}
        need(bool(self.cfg), "此世界没有荒野探索玩法。")
        self.presentation["town_hotspots"] = self.cfg.get("town_hotspots", {})
        self.presentation["art_families"] = self.cfg.get("art_families", {})
        if player:
            need(self.repo.entities.get_agent(player).get("role") == "player", "没有可操作的猎人。")
        self.player = player
        self.providers = providers or {}
        self.data = deepcopy(self.repo.metadata.get(self.key) or self.initial())
        if charters.roads(self):
            charters.receipt_ledger(self)
        self.cfg["supplies"].update(self.data.get("materials", {}))
        update_authored_content(self.cfg, self.data)
        self.revision = self.data["revision"]
        self.events: list[dict] = []
        self.audit: list[tuple] = []
        self.people = {key: self.repo.entities.get_agent(key) for key in self.cfg["roles"].values()}
        self.people.update(self.data.get("local_people", {}))
        self.now = self.repo.metadata.world_minute()
        for key, actor in self.data["actors"].items():
            if key not in self.people:
                self.update_pack_capacity(actor)

    def initial(self) -> dict:
        c = self.cfg
        gear = c["opening_gear"]
        d = {"revision": 0, "turn": 0, "due": c["cadence"], "towns": deepcopy(c["towns"]),
             "shops": deepcopy(c["market"]), "actors": {}, "gear": deepcopy(c["gear"]),
             "recipes": deepcopy(c["recipes"]), "regions": {}, "history": [], "growth": 0,
             "prospects": 0, "issues": [], "ground": {}, "orders": [], "materials": {}, "season": 0}
        for key in ("hunter", "scout"):
            d["actors"][c["roles"][key]] = make_actor(8, c["home"], gear, c["gear"][gear]["durability"])
        for key, raw in c["initial_regions"].items():
            d["regions"][key] = self.region(raw)
        for town in d["towns"].values():
            town.update(cash=town.pop("treasury"), stock=town.pop("build"), canal=False, guard=0,
                        pacts=[], plots={}, labor=[], seen=False)
            town["stock"]["grain"] = town.pop("grain")
        return d

    def region(self, raw: dict) -> dict:
        r = deepcopy(self.cfg["biomes"][raw["biome"]])
        r.update(raw)
        r["population"] = r["capacity"]
        r["last_visit"] = -4
        r["camp"] = False
        return r

    @property
    def actor(self) -> dict:
        key = self.cfg["opening_gear"]
        if self.player not in self.data["actors"]:
            actor = make_actor(self.cfg["opening_cash"], self.cfg["home"], key, self.data["gear"][key]["durability"])
            self.update_pack_capacity(actor)
            self.data["actors"][self.player] = actor
        return self.data["actors"][self.player]

    def update_pack_capacity(self, actor: dict) -> None:
        packing = self.cfg.get("packing", {})
        actor["capacity"] = (packing.get("base", 6)
                             + packing.get("bag_bonus", 2) * bool(actor.get("bag"))
                             + packing.get("perk_bonus", 2) * ("pack" in actor["perks"]))

    def resident_town(self, resident: str) -> str:
        owner = self.data["actors"].get(resident) or self.data["shops"].get(resident)
        if owner:
            return owner["town"]
        return self.people[resident]["initial_state"]["location_id"]

    def residents_view(self) -> dict:
        history = {}
        for event in reversed(self.data["history"]):
            if event["role"] not in {"director", "god", "story"} and event["kind"] != "agent_retry":
                history.setdefault(event["actor"], event)
        roles = self.cfg["roles"]
        return {
            key: {"name": person["name"], "role": person["role"], "town": self.resident_town(key),
                  "shop": key if key in self.data["shops"] else None,
                  "service": ("maker" if key == roles["smith"] else "market" if key in self.data["shops"]
                              else "guide" if key == roles["scout"] else "hunter" if key == roles["hunter"]
                              else "town"),
                  "recent": history.get(key), **{field: self.data["actors"][key][field]
                                                 for field in ("cash", "gear", "xp") if key in self.data["actors"]}}
            for key, person in self.people.items()
        }

    def emit(self, kind: str, text: str, *, actor: str | None = None, role: str = "", **facts: Any) -> None:
        self.events.append({"kind": kind, "text": text, "actor": actor or self.player or self.cfg["roles"]["steward"],
                            "role": role, "turn": self.data["turn"], **facts})

    def hunting_ground(self, key: str, trail: str = "", fight: dict | None = None) -> dict:
        region = self.data["regions"][key]
        if trail:
            spec = self.cfg["biomes"][region["biome"]]["trails"][trail]
            region = {**region, **spec, "challenge": None, "hp": region["hp"] + spec.get("hp_delta", 0),
                      "xp": region["xp"] + spec.get("xp_delta", 0)}
        rank = hunt_rank(self.cfg, key)
        profile = fight.get("encounter_profile", {}) if fight is not None else encounter_profile(region, rank)
        return {**region, **profile, "drops": hunting_drops(self.cfg, region["drops"], rank)}

    def pack_regions(self) -> dict:
        regions = {}
        for key, region in self.data["regions"].items():
            ground = self.hunting_ground(key)
            trails = {}
            for trail, spec in self.cfg["biomes"][region["biome"]].get("trails", {}).items():
                drops = self.hunting_ground(key, trail)["drops"]
                trails[trail] = {**spec, "drops": drops, "recycling_value": recycling.haul_value(self, drops)}
            regions[key] = {**ground, "cost": self.cost(region), "travel_turns": self.travel_turns(region),
                            "trails": trails, "recycling_value": recycling.haul_value(self, ground["drops"])}
        return regions

    def opening_order(self, inbound: dict | None = None) -> dict | None:
        hook = self.cfg.get("opening_order")
        if not hook or self.actor["town"] != hook["town"] or self.actor.get("opening_sale", 0) >= hook["quantity"]:
            return None
        buyer, item = hook["buyer"], hook["item"]
        price, units = freight.shelf_quote(self, buyer, item, inbound)
        remaining = hook["quantity"] - self.actor.get("opening_sale", 0)
        offer = {**hook, "held": stock(self.actor, item)}
        if units:
            return {**offer, "action": "sell", "target": f"{buyer}/{item}", "price": price, "count": min(units, remaining),
                    "buyer_name": self.people[buyer]["name"]}
        if self.cfg.get("recycling"):
            return {**offer, "action": "recycle", "target": item, "price": recycling.supply_buyback(self, item),
                    "count": remaining, "buyer_name": recycling.station_name(self, hook["town"])}
        return None

    def record_opening_sale(self, item: str, quantity: int, price: int, buyer: str) -> None:
        hook = self.cfg.get("opening_order")
        if not hook or item != hook["item"] or self.actor["town"] != hook["town"]:
            return
        actor = self.actor
        sold = actor.get("opening_sale", 0)
        if sold >= hook["quantity"]:
            return
        actor["opening_sale"] = min(hook["quantity"], sold + quantity)
        previous = actor.get("opening_receipt", {})
        buyers = dict.fromkeys(filter(None, [*previous.get("buyer", "").split("、"), buyer]))
        actor["opening_receipt"] = {"goods": {item: previous.get("goods", {}).get(item, 0) + quantity},
                                   "amount": previous.get("amount", 0) + quantity * price, "buyer": "、".join(buyers)}

    def opening_followup(self) -> dict | None:
        followup = self.cfg.get("opening_followup")
        if not followup:
            return None
        hook = self.cfg["opening_order"]
        actor = self.actor
        destination = followup["destination"]
        if (actor["town"] != hook["town"] or actor["region"] or actor.get("opening_sale", 0) < hook["quantity"]
                or actor.get("opening_second_hunt")
                or any(actor["journal"].get(f"{destination}/{result}") for result in ("victory", "observed"))):
            return None
        return {**followup, "source": hook["region"], "receipt": actor.get("opening_receipt")}

    def fight_view(self, actor: dict) -> dict | None:
        fight = actor["fight"]
        if not fight:
            return None
        region = self.hunting_ground(fight["region"], fight.get("trail", ""), fight)
        stance = combat.phase(region, fight)
        gear = self.data["gear"][actor["gear"]]
        condition = actor["durability"]
        profile = combat.weapon_profile(gear, condition)
        actions = combat.moves(region, fight, profile["echo_cost"])
        return {**fight, "weapon": profile, "biome": region["biome"], "beast": region["beast"],
                "trail_name": region.get("trail_name"), "level": region["level"], "max_hp": region["hp"], "stance": stance,
                "label": combat.PHASES[stance][0], "hint": combat.hint(region, stance),
                "weapon_trait": gear["trait"] if condition else "plain",
                "moves": {key: combat.MOVES[key] for key in actions},
                "move_outcomes": combat.move_outcomes(region, gear, condition, fight, actions)}

    def view(self) -> dict:
        d, p, c = self.data, self.actor, self.cfg
        inbound = freight.reserved_stock(self)
        shops = {}
        for key, shop in d["shops"].items():
            quotes = {item: freight.shelf_quote(self, key, item, inbound) for item in shop["demand"]}
            shops[key] = {"name": self.people.get(key, {}).get("name") or d["towns"][shop["town"]]["name"] + "市集",
                          "town": shop["town"], "cash": shop["cash"], "offers": {
                              item: [units, d["gear"].get(item, c["supplies"].get(item))["price"]]
                              for item, units in shop["stock"].items() if units and item in (c["supplies"] | d["gear"])},
                          "quotes": quotes, "buyback": self.buyback_quotes(key, p)}
        regions = self.pack_regions()
        regional = c.get("regional")
        routes = freight.routes(self, self.player)
        herbs = {region.get("aroma") for region in d["regions"].values()}
        dishes = {issue.get("dish") for issue in d["issues"]}
        materials = {
            key: {"art_category": "harvest" if key in herbs else "meal" if key in dishes else "trophy", **spec}
            for key, spec in d.get("materials", {}).items()
        }
        return {"revision": self.revision, "turn": d["turn"], "season": d["season"], "towns": d["towns"], "shops": shops,
                "regions": regions, "actor": {**p, "fight": self.fight_view(p), "level": level(p["xp"]),
                "points": level(p["xp"]) - 1 - len(p["perks"])}, "home": c["home"], "gear": d["gear"],
                "supplies": {**c["supplies"], **materials}, "projects": c["projects"], "recipes": d["recipes"],
                "recycling": recycling.view(self, p),
                "basic_stock": {field: c.get("basic_stock", {}).get(field, {}) for field in ("workshops", "sources")},
                "gathering": self.gathering_view(),
                "presentation": self.presentation,
                "history": d["history"][-80:], "issues": d["issues"][-12:], "orders": d["orders"],
                "residents": self.residents_view(), "packing": self.cfg.get("packing", {}),
                "frontier_review": self.review_view(), "opening_order": self.opening_order(inbound),
                "opening_followup": self.opening_followup(),
                "commissions": commissions.player_board(self, routes), "routes": routes,
                "consignments": freight.consignments(self, self.player) if not p["region"] and not p.get("travel") else [],
                "shipments": freight.shipments(self), "agreements": diplomacy.agreements(self),
                "treaty_options": diplomacy.options(self, p["town"]),
                "road_charters": charters.view(self),
                "road_market": freight.market_view(self, routes, inbound) if c.get("freight") else {},
                "roadworks": roadworks.view(self),
                "delivery_deadlines": charters.delivery_deadlines(self, charters.reference("actor", self.player)),
                "settlements": settlements.view(self),
                "road_terms": {key: regional[key] for key in ("bond", "duration", "grain", "patrol_span", "hearing", "share")}
                if regional else None,
                "ground": d["ground"].get(self.player)}

    def mark_frontier_use(self, *, region: str = "", item: str = "") -> None:
        issue = next((row for row in reversed(self.data["issues"])
                      if (region and row["region"] == region) or (item and item in (row.get("gear"), row.get("dish")))), None)
        if issue is None:
            return
        field = "visits" if region else "products"
        issue[field] = issue.get(field, 0) + 1

    def review_view(self) -> dict:
        from .world import discovery_evidence

        d = self.data
        cadence = self.cfg["growth_every"]
        latest = next((row for row in reversed(d["issues"]) if row.get("region") in d["regions"]), None)
        agenda = next((row for row in reversed(d["history"]) if row["kind"] == "agenda"), None)
        return {"next_review": (d["turn"] // cadence + 1) * cadence, "surveys": d["prospects"],
                "latest": latest, "agenda": agenda, "discovery": discovery_evidence(self)}

    def travel_turns(self, region: dict) -> int:
        protected = self.data["towns"][region["town"]]["guard"] > self.data["turn"]
        return expedition_turns(region, protected)

    def cost(self, region: dict) -> int:
        return provisions(self.travel_turns(region))

    def feed(self, actor: dict, count: int) -> None:
        dry = min(count, stock(actor, "ration"))
        take(actor, {"ration": dry, "jerky": count - dry})

    def pack(self, actor: dict, items: dict) -> dict:
        spare = actor["capacity"] - sum(actor["stock"].values())
        carried = {}
        for item, count in items.items():
            fit = min(count, max(spare, 0))
            if fit:
                carried[item] = fit
                spare -= fit
        give(actor, carried, self.cfg["supplies"], self.data["turn"])
        return {item: count - carried.get(item, 0) for item, count in items.items() if count > carried.get(item, 0)}

    def town_only(self) -> None:
        need(not self.actor["region"], "先返回镇上。")

    def _hunt_move(self, action: str) -> None:
        p = self.actor
        fight = p["fight"]
        region = self.hunting_ground(fight["region"], fight.get("trail", ""), fight)
        gear = self.data["gear"][p["gear"]]
        echo_cost = combat.weapon_profile(gear, p["durability"])["echo_cost"]
        need(action in combat.moves(region, fight, echo_cost), "这一拍无法使用该动作。")
        result, message = combat.step(region, gear, p["durability"], fight, action)
        if action == "rest" and "breath" in p["perks"] and not fight.get("steady_used"):
            fight["focus"] = min(3, fight["focus"] + 1)
            fight["steady_used"] = True
        p["health"] = fight["health"]
        p["last_move"] = message
        if not result:
            return
        p["fight"] = None
        key = fight["region"]
        if result == "down":
            self.rescue(key)
        elif result in {"victory", "observed"}:
            self.reward(self.player, p, key, result, trail=fight.get("trail", ""))
            if result == "victory":
                expeditions.prove_trial(self, self.player, key, p, fight)

    def reward(self, actor_id: str, actor: dict, key: str, result: str, *, trail: str = "") -> None:
        from .decisions import name_of
        r = self.data["regions"][key]
        r["last_visit"] = self.data["turn"]
        self.mark_frontier_use(region=key)
        encounter = self.hunting_ground(key, trail)
        if result == "victory":
            r["population"] = max(0, r["population"] - 1)
            actor["durability"] = max(0, actor["durability"] - 1)
            actor["xp"] += encounter["xp"]
            opening = self.cfg.get("opening_order")
            followup = self.cfg.get("opening_followup")
            if (actor_id == self.player and opening and followup and key == opening["region"]
                    and actor["gear"] == followup["craft"] and actor.get("opening_sale", 0) >= opening["quantity"]):
                actor["opening_second_hunt"] = key
            commissions.record(self, actor_id, "hunt", key)
            items = combat.loot(encounter, f'{key}/{actor_id}/{actor["xp"]}/{self.data["turn"]}')
        else:
            observe = r["observe"]
            items = {observe["item"]: observe["count"]}
        flag = f"{key}/{result}"
        actor["journal"][flag] = actor["journal"].get(flag, 0) + 1
        carried = items
        if actor_id == self.player:
            if result == "victory":
                items = dict(sorted(items.items(), key=lambda pair: -self.cfg["supplies"][pair[0]]["price"]))
            overflow = self.pack(actor, items)
            if overflow:
                self.data["ground"][actor_id] = {"region": key, "items": overflow, "until": self.data["turn"] + 2}
            carried = {item: count - overflow.get(item, 0) for item, count in items.items()}
        else:
            give(actor, items, self.cfg["supplies"], self.data["turn"])
        expeditions.sample(self, actor_id, key, items)
        self.emit(result, f'{name_of(self, actor_id)}在{r["name"]}取得{self.describe(items)}。', actor=actor_id,
                  role="agent_decision" if actor_id != self.player else "", region=key, goods=items,
                  recycling_value=recycling.haul_value(self, carried))

    def describe(self, goods: dict) -> str:
        return "、".join(f'{count} {self.cfg["supplies"].get(item, self.data["gear"].get(item))["name"]}'
                        for item, count in goods.items() if count)

    def rescue(self, key: str) -> None:
        p = self.actor
        supplies = self.cfg["supplies"]
        goods = [item for item, units in p["stock"].items()
                 if units > 0 and item in supplies and item not in {"ration", "jerky"}]
        town = self.data["towns"][p["town"]]["name"]
        text = f"你倒下了，守林人把你送回{town}。"
        lost = {}
        if goods:
            item = max(reversed(goods), key=lambda key: supplies[key]["price"])
            lost = {item: 1}
            take(p, lost)
            until = self.data["turn"] + self.travel_turns(self.data["regions"][key]) + 2
            self.data["ground"][self.player] = {"region": key, "items": lost, "until": until}
            text += f"遗落{self.describe(lost)}，可在第 {until} 班以前回原路标取回。"
        p.update(region="", health=3, last_move=text)
        self.emit("rescue", text, region=key, goods=lost)

    def command(self, action: str, target: str, revision: int, quantity: int = 1, *, scheduled: bool = False) -> dict:
        from .world import advance_world

        need(1 <= quantity <= 99, "数量必须在 1 至 99 之间。")
        need(revision == self.revision, "世界已经变化，请重读地图后再下令。")
        if scheduled:
            advance_world(self)
        else:
            self.act(action, target, quantity)
        with self.store.transaction():
            current = self.repo.metadata.get(self.key) or {}
            need(current.get("revision", 0) == revision, "世界已经变化，请重读地图后再下令。")
            if self.audit:
                from ...agents.audit import AgentAudit

                audit = AgentAudit(self.platform)
                for call in self.audit:
                    audit.record(call.actor, call.role, "frontier_" + call.task, 1, call.system + call.context,
                                 call.response, call.status, usage=call.usage, static_prefix=call.system,
                                 context_metrics=call.budget)
            self.revision += 1
            self.data["revision"] = self.revision
            for event in self.events:
                if event["kind"] == "chronicle":
                    required = {"region", "agenda", "research", *event.pop("cited_sources", ())}
                    event["source_event_ids"] = [row["id"] for row in self.data["history"]
                                                 if row["turn"] == event["turn"] and row.get("region") == event["region"]
                                                 and row["kind"] in required]
                if event["kind"] == "chart_chronicle":
                    event["source_event_ids"] = [row["id"] for row in self.data["history"][-240:]
                                                 if row.get("region") == event["region"] and
                                                 row["kind"] in {"region", "commission_complete", "charted_route"}]
                if event["kind"] == "expedition_chronicle":
                    event["source_event_ids"] = [row["id"] for row in self.data["history"][-240:]
                                                 if (row.get("commission") == event["commission"] and row["kind"] in {
                                                     "expedition_agenda", "expedition_accept", "expedition_departed", "expedition_demo",
                                                     "expedition_proof", "expedition_result"}) or (
                                                     event.get("previous_commission") and row["kind"] == "expedition_result"
                                                     and row.get("commission") == event["previous_commission"])]
                if event["kind"] == "road_chronicle":
                    event["source_event_ids"] = [row["id"] for row in self.data["history"][-80:]
                                                 if row.get("charter") == event["charter"]
                                                 and row["turn"] >= event["hearing_opened"]
                                                 and row["kind"] in {"charter_patrol", "charter_challenge",
                                                                     "freight_arrived", "charter_verdict"}][-12:]
                if event["kind"] == "settlement_chronicle":
                    event["source_event_ids"] = [row["id"] for row in self.data["history"][-120:]
                                                 if row.get("road") == event["road"]
                                                 and row["kind"] in {"settlement_market", "freight_arrived",
                                                                     "settlement_linked"}][-12:]
                if event["kind"] == "construction_complete":
                    event["source_event_ids"] = [row["id"] for row in self.data["history"][-120:]
                                                 if event["region"] == row.get("region") and row["kind"] in {
                                                     "settlement_agenda", "construction_plan", "construction_work",
                                                     "construction_delivery", "found"}][-12:]
                event["id"] = self.repo.events.append_event(
                    "frontier." + event["kind"], event["actor"], self.now, {**event, "summary": event["text"]})
                self.data["history"].append(event)
            self.data["history"] = self.data["history"][-240:]
            self.repo.metadata.set(self.key, self.data)
        return {} if scheduled else self.view()

    def act(self, action: str, target: str, quantity: int) -> None:
        from .world import advance_world, civic, order

        p, d, c = self.actor, self.data, self.cfg
        if p["fight"]:
            need(action == "move", "先完成遭遇或撤回。")
            self._hunt_move(target)
            return
        if action == "travel":
            r = d["regions"].get(target)
            need(r and r["town"] == p["town"], "先前往该地所属的小镇。")
            need(not p["region"] or d["regions"][p["region"]].get("camp"), "先回镇，或从前哨续行。")
            turns = self.travel_turns(r)
            self.feed(p, provisions(turns))
            for _ in range(turns):
                advance_world(self)
            p.update(region=target, last_move="", resupplied=False)
            r["last_visit"] = d["turn"]
            r["visits"] = r.get("visits", 0) + 1
            self.emit("arrive", f'你循迹抵达{r["name"]}。', region=target)
        elif action == "return":
            need(bool(p["region"]), "你已在镇上。")
            p.update(region="", last_move="")
        elif action == "town":
            self.town_only()
            need(target in d["towns"] and target != p["town"], "请选择另一座镇。")
            advance_world(self)
            p["town"] = target
            if p.get("wagon"):
                p["wagon"]["town"] = target
        elif action == "hunt":
            need(bool(p["region"]), "先循迹进入猎场。")
            r = d["regions"][p["region"]]
            need(r["population"] > 0 and (r["last_visit"] < d["turn"] or
                 p.get("last_hunt") != [p["region"], d["turn"]]), "这一班的足迹已经断了，等一班再找。")
            trails = c["biomes"][r["biome"]].get("trails", {})
            need(not target or target in trails, "这里没有这条足迹。")
            region = self.hunting_ground(p["region"], target)
            p["fight"] = combat.begin(p["region"], region, p)
            if target:
                p["fight"]["trail"] = target
            p["last_move"] = ""
            p["last_hunt"] = [p["region"], d["turn"]]
        elif action == "forage" and not p["region"]:
            self.emergency_ration()
        elif action in {"forage", "gather_aroma"}:
            source, _, effort = target.partition("/")
            gather = action if source in {"", "wait"} else f"{action}/{source}"
            pick = self.gathering_view().get(gather)
            need(pick, "这里没有这种可以采集的物品。")
            item, wait = pick["item"], pick["wait"]
            state = "这里的食材还没长出来" if action == "gather_aroma" else "这里刚采过"
            need(not wait or target == "wait" or effort == "wait", f"{state}，第 {d['turn'] + wait} 班可以再采。")
            need(sum(p["stock"].values()) < p["capacity"], "行囊已满。")
            for _ in range(wait):
                advance_world(self)
            need(not self.pack(p, {item: 1}), "行囊已满。")
            if gather == "forage":
                p["last_forage"] = d["turn"]
            elif action == "gather_aroma":
                p.setdefault("aroma_harvests", {})[item] = d["turn"]
            else:
                p.setdefault("field_harvests", {}).setdefault(p["region"], {})[item] = d["turn"]
            p["last_move"] = f'你采到{self.describe({item: 1})}，行囊现有 {stock(p, item)} 件。'
            self.emit("foraged", p["last_move"], region=p["region"], goods={item: 1})
        elif action == "field_survey":
            need(bool(p["region"]), "先前往需要勘察的猎场。")
            studied = p.setdefault("surveys", {})
            need(studied.get(p["region"], -4) + 3 <= d["turn"], "本处勘察已有新鲜记录。")
            site = p["region"]
            studied[site] = d["turn"]
            d["prospects"] = min(4, d["prospects"] + 1)
            commissions.record(self, self.player, "survey", site)
            self.mark_frontier_use(region=site)
            self.emit("player_survey", f'你在{d["regions"][site]["name"]}记录了新足迹。', region=site)
            advance_world(self)
        elif action in {"commission_ask", "commission_accept", "commission_release", "commission_claim"}:
            commissions.access(self, action, target)
        elif action in {"expedition_accept", "expedition_buy", "expedition_deliver", "expedition_resupply"}:
            expeditions.access(self, action, target, quantity)
        elif action in {"freight_dispatch", "freight_consignment"}:
            self.town_only()
            freight.dispatch(self, self.player, "actor", target, quantity, consignment=action == "freight_consignment")
        elif action == "repair_road":
            self.town_only()
            roadworks.sponsor(self, target)
        elif action == "treaty_offer":
            self.town_only()
            diplomacy.negotiate(self, p["town"], self.player, p, target)
        elif action in {"charter_claim", "charter_patrol", "charter_challenge", "charter_renew"}:
            self.town_only()
            charters.enact(self, action.removeprefix("charter_"), target, charters.reference("actor", self.player), p["town"])
        elif action == "recover":
            ground = d["ground"].get(self.player)
            need(ground and ground["region"] == p["region"] and ground["until"] > d["turn"], "遗物不在此处。")
            ground["items"] = self.pack(p, ground["items"])
            if not ground["items"]:
                del d["ground"][self.player]
        elif action == "wait":
            advance_world(self)
            if not p["region"]:
                p["health"] = min(combat.MAX_HEALTH, p["health"] + 1)
        elif action == "camp_rest":
            item = c["supplies"].get(target, {})
            need(p["region"], "在镇上可以直接休整。")
            need(item.get("camp_recovery") and stock(p, target), "行囊里没有可用的露营装备。")
            recovery = min(6 - p["health"], item["camp_recovery"])
            need(recovery > 0, "生命已满。")
            advance_world(self)
            p["health"] += recovery
            p["last_move"] = f'你用{item["name"]}扎营休整了一班，恢复 {recovery} 点生命。'
            self.emit("camp_rest", p["last_move"], region=p["region"], item=target, recovery=recovery)
        elif action == "watch":
            self.town_only()
            need(quantity <= 6, "一次最多托管六班。")
            for _ in range(quantity):
                advance_world(self)
            p["health"] = min(combat.MAX_HEALTH, p["health"] + quantity)
        elif action == "talk":
            from .residents import talk

            self.town_only()
            need(target in self.people and self.resident_town(target) == p["town"], "这位居民目前不在这座镇。")
            talk(self, target)
        elif action in {"wagon", "load", "unload"}:
            self.use_wagon(action, target, quantity)
        elif action in {"buy", "sell"}:
            self.player_trade(action, target, quantity)
        elif action == "recycle":
            recycling.accept(self, p, target, quantity)
        elif action == "buy_reclaimed":
            recycling.buy(self, target, quantity)
        elif action == "buy_clearance":
            recycling.buy_clearance(self, p, target, quantity)
        elif action == "repair":
            self.town_only()
            gear = d["gear"][p["gear"]]
            need(p["durability"] < gear["durability"], "器具已经修好了。")
            pay(p, d["shops"][c["roles"]["smith"]], 1)
            p["durability"] = min(gear["durability"], p["durability"] + 2)
        elif action == "eat":
            self.eat(target)
        elif action == "perk":
            need(target in {"tracking", "pack", "breath"} and target not in p["perks"]
                 and level(p["xp"]) - 1 > len(p["perks"]), "没有可用的专长点。")
            p["perks"].append(target)
            if target == "pack":
                self.update_pack_capacity(p)
        elif action == "craft":
            self.town_only()
            recipe = d["recipes"].get(target)
            need(bool(recipe), "工坊没有这张图样。")
            need(d["shops"][recipe["maker"]]["town"] == p["town"], "这一镇没有对应的工坊。")
            used = sum(recipe["inputs"].values())
            need(sum(p["stock"].values()) - used + recipe["yield"] <= p["capacity"], "没有位置装成品。")
            from .economy import make
            credits = p.get("workshop_credit", {})
            wage = max(0, recipe["wage"] - credits.get(target, 0))
            make(p, d["shops"][recipe["maker"]], target, {**recipe, "wage": wage}, c["supplies"], d["turn"])
            credits.pop(target, None)
            commissions.record(self, self.player, "craft", target, recipe["yield"])
            self.mark_frontier_use(item=target)
            if target in d["gear"]:
                d["gear"][target]["made"] = d["gear"][target].get("made", 0) + recipe["yield"]
            advance_world(self)
            self.emit("crafted", f'你的委托完工：{self.describe({target: recipe["yield"]})}。')
        elif action == "drop":
            need(target in (c["supplies"] | d["gear"]), "没有这件物品。")
            take(p, {target: 1})
        elif action == "equip":
            if target == "bag":
                need(not p.get("bag"), "已装备行囊。")
                take(p, {"bag": 1})
                p["bag"] = True
                self.update_pack_capacity(p)
            else:
                self.equip(p, target)
        elif action == "project":
            civic(self, target)
        elif action in {"post", "supply", "accept", "cancel", "deliver"}:
            order(self, action, target, quantity)
        elif action == "job":
            self.town_only()
            town = d["towns"][p["town"]]
            need(p.get("last_job") != d["turn"] and town["cash"] >= 2, "现在没有已备工钱的搬运班。")
            advance_world(self)
            pay(town, p, 2)
            p["last_job"] = d["turn"]
            self.emit("job", "你替镇里理货，实收两金。")
        else:
            raise FrontierConflict("未知动作。")

    def equip(self, p: dict, item: str) -> None:
        need(item in self.data["gear"] and stock(p, item) > 0, "行囊中没有这件武器。")
        take(p, {item: 1})
        give(p, {p["gear"]: 1}, self.cfg["supplies"], self.data["turn"])
        saved = p.setdefault("conditions", {})
        saved[p["gear"]] = p["durability"]
        p.update(gear=item, durability=saved.pop(item, self.data["gear"][item]["durability"]))

    def eat(self, item: str) -> None:
        p = self.actor
        food = self.cfg["supplies"].get(item, {})
        need("heal" in food, "这件物品不可食用。")
        take(p, {item: 1})
        p["health"] = min(combat.MAX_HEALTH, p["health"] + food["heal"])
        effects = {key: food[key] for key in ("ward", "echo_bonus") if key in food}
        if effects:
            p["meal"] = effects
        self.emit("meal", f'你吃下{food["name"]}。' + food.get("description", ""), item=item)

    def gathering_view(self) -> dict:
        p, d = self.actor, self.data
        region = d["regions"].get(p["region"], {})
        options = {}
        if item := region.get("forage"):
            options["forage"] = {"item": item, "wait": max(0, p.get("last_forage", -1) + 1 - d["turn"])}
        if item := region.get("aroma"):
            previous = p.get("aroma_harvests", {}).get(item, -3)
            options["gather_aroma"] = {"item": item, "wait": max(0, previous + 3 - d["turn"])}
        for item, cadence in region.get("harvest", {}).items():
            previous = p.get("field_harvests", {}).get(p["region"], {}).get(item, -cadence)
            options[f"forage/{item}"] = {"item": item, "wait": max(0, previous + cadence - d["turn"])}
        return options

    def emergency_ration(self) -> None:
        p, d = self.actor, self.data
        need(p.get("last_forage") != d["turn"], "这班可采的东西已找过了。")
        need(not (stock(p, "ration") or stock(p, "jerky")), "手里还有出行口粮。")
        need(not self.pack(p, {"ration": 1}), "行囊已满。")
        p["last_forage"] = d["turn"]
        self.emit("foraged", f"取得{self.describe({'ration': 1})}。", goods={"ration": 1})

    def use_wagon(self, action: str, item: str, quantity: int) -> None:
        self.town_only()
        p, d, c = self.actor, self.data, self.cfg
        wagon = p.get("wagon")
        if action == "wagon":
            need(not wagon, "已经拥有一辆货车。")
            shop = d["shops"][c["roles"]["smith"]]
            need(shop["town"] == p["town"] and shop.get("wagons", 1) > 0, "这里没有可购买的货车。")
            pay(p, shop, 12)
            shop["wagons"] = shop.get("wagons", 1) - 1
            p["wagon"] = {"stock": {}, "town": p["town"]}
            self.emit("wagon", "你买下一辆六格货车。")
            return
        need(wagon and item in c["supplies"], "此地没有你的货车或货物。")
        donor, recipient, limit = (p, wagon, 6) if action == "load" else (wagon, p, p["capacity"])
        need(sum(recipient["stock"].values()) + quantity <= limit, "剩余容量不足。")
        move(donor, recipient, item, quantity)

    def buyback_quotes(self, vendor: str, actor: dict) -> dict:
        policy = self.cfg.get("gear_buyback", {})
        if vendor != policy.get("merchant"):
            return {}
        shop = self.data["shops"][vendor]
        quotes = {}
        for item, units in actor["stock"].items():
            if not units or item not in self.data["gear"]:
                continue
            offer = recycling.weapon_terms(self, actor, item, policy["starter_material"])
            quotes[item] = {**offer, "available": shop["cash"] >= offer["price"]}
        return quotes

    def recycle_weapon(self, vendor: str, item: str, quantity: int, *, resident: str = "") -> None:
        from .decisions import name_of

        actor = self.data["actors"][resident] if resident else self.actor
        quote = self.buyback_quotes(vendor, actor).get(item)
        need(quantity == 1 and quote and quote["available"], "先卸下武器，并确认工坊有收购预算。")
        supplies = self.cfg["supplies"]
        material = quote["salvage"]
        shop = self.data["shops"][vendor]
        take(actor, {item: 1})
        pay(shop, actor, quote["price"])
        give(shop, {material: 1}, supplies, self.data["turn"])
        actor.get("conditions", {}).pop(item, None)
        seller = name_of(self, resident) if resident else "你"
        self.emit("weapon_buyback", f'工坊回收{self.data["gear"][item]["name"]}，{seller}实收 {quote["price"]} 金。',
                  actor=resident or self.player, role="agent_decision" if resident else "",
                  vendor=vendor, item=item, amount=quote["price"], goods={material: 1})

    def player_trade(self, action: str, target: str, quantity: int) -> None:
        self.town_only()
        p, d, c = self.actor, self.data, self.cfg
        vendor, _, item = target.partition("/")
        shop = d["shops"].get(vendor)
        need(shop and shop["town"] == p["town"] and (item in c["supplies"] or item in d["gear"]), "此地没有这笔买卖。")
        if action == "sell" and item in d["gear"]:
            self.recycle_weapon(vendor, item, quantity)
            return
        if action == "sell":
            need(item in c["supplies"], "当前商户只收材料与货品。")
            price, units = freight.shelf_quote(self, vendor, item)
            need(quantity <= units, "买家余额或需求已变化。")
        else:
            need(sum(p["stock"].values()) + quantity <= p["capacity"], "行囊容量不足。")
            price = (d["gear"].get(item) or c["supplies"][item])["price"]
        trade(p, shop, item, quantity, price, sell=action == "sell")
        hook = c.get("opening_order")
        if action == "sell" and hook and (vendor, item) == (hook["buyer"], hook["item"]):
            self.record_opening_sale(item, quantity, price, self.people[vendor]["name"])
        verb, settlement = ("卖出", "实收") if action == "sell" else ("买入", "实付")
        self.emit("trade", f'你{verb}{self.describe({item: quantity})}，{settlement} {quantity * price} 金。',
                  goods={item: quantity}, amount=quantity * price, vendor=vendor, direction=action,
                  buyer=self.player if action == "buy" else vendor)

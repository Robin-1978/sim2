"""Configuration-driven transport sessions advanced at player decision points."""

from __future__ import annotations

from copy import deepcopy
import json
from typing import Any

from ..llm.request_budget import model_request
from .season_campaign import SeasonCampaign


class TransportConflict(ValueError):
    """An intent no longer fits the current transport session."""


def transport_config(platform: Any) -> dict:
    return platform.store.repositories.metadata.get("setting", {}).get("scheduled_transport") or {}


class ScheduledTransport:
    def __init__(self, platform: Any, player: str | None, providers: dict | None = None):
        self.platform = platform
        self.store = platform.store
        self.repo = self.store.repositories
        self.config = transport_config(platform)
        if not self.config or (player is not None and self.repo.entities.get_agent(player).get("role") != "player"):
            raise TransportConflict("这个存档没有可操作的排班。")
        self.seat = player
        self.player = player if player is not None else self.config["campaign"]["civic_fund"]
        self.clock = self.repo.metadata.get("campaign_clock", {})
        self.providers = providers or {}
        self.key = f"scheduled_transport:{player}" if player is not None else "campaign_before_arrival"
        self.state = self.repo.metadata.get(self.key) or self.initial_state()
        self.original_revision = self.state["revision"]
        self.events: list[dict] = []
        self.audit: list[tuple] = []
        self.authored_text = ""

    def initial_state(self) -> dict:
        return {
            "revision": 0, "night": 0, "minute": self.config["time"]["start"],
            "stock": {kind: row["units"] for kind, row in self.config["cargo"].items()},
            "oil": self.config["initial_oil"], "delivered": {kind: 0 for kind in self.config["cargo"]},
            "history": [], "location": self.config["origin"], "berth": "", "repair": False,
            "crossings": 0, "berth_uses": 0, "quick_crossings": 0, "independent_sailings": 0, "experience": {}, "flags": {},
        }

    @property
    def flags(self) -> dict:
        return self.state["flags"]

    @property
    def council(self) -> dict:
        agenda = self.config.get("council", {})
        return agenda if self.state["night"] + 1 == agenda.get("night") else {}

    @property
    def time(self) -> dict:
        return self.config["time"]

    @property
    def boat_cargo(self) -> str:
        return self.config["boat_cargo"]

    def signs(self) -> int:
        limit = 1 if self.state["night"] + 1 == len(self.config["nights"]) else 2
        return limit - sum(bool(self.flags.get(key)) for key in ("bridge_sign", "boat_sign"))

    def place(self, place_id: str) -> str:
        return self.config["places"][place_id]["name"]

    def emit(self, kind: str, *, actor: str | None = None, role: str = "", text: str = "",
             based_on: list[dict] | None = None, **fields: Any) -> None:
        message = text or self.config["messages"].get(kind, kind).format(**fields)
        row = {"night": self.state["night"] + 1, "minute": self.state["minute"], "kind": kind,
               "text": message, "role": role, "actor": actor or self.player, **fields}
        if based_on:
            row["_sources"] = based_on
        self.events.append(row)

    def choose(self, role: str, actor: str, options: list[str], task: str, facts: dict) -> str:
        self.authored_text = ""
        if not self.providers:
            return options[0]
        provider = self.providers.get(role)
        if provider is None:
            raise TransportConflict(self.config["labels"]["model_error"])
        system = ("You are a role in a transport simulation. Return JSON with just a choice field. "
                  "Select an exact value from options. Consider the actor's goal and the observed records. "
                  "Never invent permissions, cargo, places, or actions.")
        compose = task in {"season_agenda", "season_chapter", "design_institution"}
        if compose:
            system = ("Return JSON with choice (an exact options value) and text (a short Chinese "
                      "public question for an agenda, an implementable proposal for an institution, or a factual sentence for a chapter). Ground "
                      "the text solely in the selected facts. Do not assume an outcome.")
        person = self.config["people"].get(actor, {})
        context = json.dumps({"task": task, "goal": person.get("goal", ""), "options": options, "facts": facts,
                              "past": [row for row in self.state["history"][-10:]
                                       if row["kind"] != "campaign_tide_result"][-5:]}, ensure_ascii=False)
        try:
            with model_request(self.store, role, f"transport_{task}"):
                answer = provider.complete_json(system=system, context=context)
            choice = answer.get("choice")
            valid = choice in options
            if compose and valid and isinstance(answer.get("text"), str):
                self.authored_text = answer["text"].strip()[:160]
            result = {"choice": choice if valid else None}
            if self.authored_text:
                result["text"] = self.authored_text
            self.audit.append((actor, role, task, system, context, result,
                               "ok" if valid else "invalid", answer.get("_usage") or {}))
        except Exception as exc:
            self.audit.append((actor, role, task, system, context, {"error": type(exc).__name__}, "error", {}))
            raise TransportConflict(self.config["labels"]["model_error"]) from exc
        if not valid:
            raise TransportConflict(self.config["labels"]["model_error"])
        return choice

    def eligible(self) -> dict[str, str]:
        s, f, t = self.state, self.flags, self.time
        if s.get("campaign_active"):
            return {"season_watch": "托管至季末", "season_step": "推进一潮", "season_plan": "安排本潮", "season_path": "选择志向", "season_leave": "回到序章"}
        current = s["minute"]
        on_quay = s["location"] == self.config["origin"]
        preparing = current <= t["lock"] - t["action"]
        allowed = set()
        if preparing and on_quay:
            if f.get("bridge") and not f.get("second") and not f.get("independent"):
                allowed.update(("reschedule", "cancel"))
            if f.get("bridge") and not f.get("second") and (s["repair"] or s["night"] + 1 == self.config["extra_slot_night"]):
                if f.get("relief") != "accept" and any(units for key, units in s["stock"].items() if key != f["bridge"]):
                    allowed.add("second")
            if not f.get("bridge") and (self.signs() > 0 or f.get("relief") == "accept"):
                allowed.add("commit")
            if "pilot" not in f and s["stock"][self.boat_cargo]:
                allowed.add("ask_pilot")
            if "relief" not in f and not f.get("bridge"):
                allowed.add("ask_relief")
            if "apprentice" not in f and f.get("pilot") in {"both", "one_way"}:
                allowed.add("ask_apprentice")
            if f.get("pilot") in {"both", "one_way"} and not f.get("prepared") and s["oil"] and s["night"] + 1 != self.config["restricted_walk_night"]:
                allowed.add("walk")
            if f.get("bridge") == self.boat_cargo and s["oil"] and not f.get("oil_sent") and not f.get("council") == "clinic":
                allowed.add("oil")
            if s["stock"][self.config["repair_cargo"]] and "owner" not in f:
                allowed.add("followup")
            if s["night"] + 1 == self.config["upkeep_night"] and s["berth"] == "open" and not f.get("maintenance"):
                allowed.add("maintenance")
            if s["night"] == len(self.config["nights"]) - 1 and not f.get("bridge") and "commit" in allowed:
                allowed.add("autonomy")
        if preparing and not on_quay and not f.get("prepared") and s["oil"] and self.signs() > 0:
            allowed.add("prepare")
        if preparing and on_quay and f.get("apprentice") == "accept" and not f.get("prepared") and s["oil"] and self.signs() > 0:
            allowed.add("prepare")
        if f.get("boat_loaded") and current < t["return"] and not on_quay and not f.get("received"):
            allowed.add("receive")
        if t["land"] <= current <= t["return"] and f.get("received") and not on_quay and f.get("pilot") == "both":
            allowed.add("return")
        if current < t["close"]:
            allowed.add("advance")
        if self.council and s["oil"] and not f.get("council"):
            if not f.get("oil_sent"):
                allowed.add("council_clinic")
            if not f.get("review") and not s["berth"]:
                allowed.add("council_berth")
        if self.council and f.get("council") == "berth":
            if s["berth"] == "pending":
                allowed.add("inspect")
            if (s["berth"] == "open" and preparing and on_quay and not f.get("prepared")
                    and not f.get("dispatch_declined") and s["stock"][self.boat_cargo]
                    and s["stock"][self.boat_cargo] > (f["bridge_units"] if f.get("bridge") == self.boat_cargo else 0)):
                allowed.add("council_dispatch")
        if current == t["close"]:
            allowed.add("next")
            if s["night"] and s["crossings"] and not s["berth"] and not f.get("review"):
                allowed.add("review")
            if s["berth"] == "pending":
                allowed.add("inspect")
            if s["delivered"][self.config["repair_cargo"]] >= self.config["repair_quantity"] and not s["repair"] and not f.get("repair_refused"):
                allowed.add("repair")
        if s.get("finished"):
            allowed.clear()
        return {key: label for key, label in self.config["commands"].items() if key in allowed}

    def preview(self, cargo: str, *, relief: bool = False) -> dict:
        if cargo not in self.config["cargo"]:
            raise TransportConflict("请选择有效泊位。")
        s, f, t = self.state, self.flags, self.time
        spec = self.config["cargo"][cargo]
        units = min(s["stock"][cargo], self.config["bridge_capacity"] // spec["load"] * spec["units"])
        reasons = []
        commands = self.eligible()
        if ("commit" not in commands and "reschedule" not in commands) or not units:
            reasons.append("货架无货，或当前时段无法签发。")
        if cargo == self.boat_cargo and f.get("prepared") and units > s["stock"][self.boat_cargo] - 1:
            units = max(0, units - 1)
        if f.get("pilot") == "one_way" and cargo == self.config["repair_cargo"] and not relief and f.get("relief") != "accept" and f.get("apprentice") != "accept":
            reasons.append("池鹭只接单程。若亲自接箱须另找收桥人，也可以放弃小舟。")
        if s["night"] + 1 == self.config["upkeep_night"] and s["berth"] == "open" and not f.get("maintenance"):
            reasons.append("本夜公共栈桥等待保养，小舟暂按旧梯靠岸。")
        return {"revision": s["revision"], "cargo": cargo, "destination": spec["destination"], "units": units,
                "leave": {key: qty - (units if key == cargo else 0) for key, qty in s["stock"].items()},
                "signed_at": s["minute"] + t["action"], "reasons": reasons}

    def next_milestone(self, commands: dict) -> dict | None:
        if "advance" not in commands:
            return None
        flags, time = self.flags, self.time
        if not flags.get("tide_locked"):
            stage, minute = "lock", time["lock"]
        elif self.state["minute"] < time["land"]:
            stage, minute = "land", time["land"]
        elif flags.get("second") and not flags.get("second_done") and self.state["minute"] < time["close"] - 2:
            stage, minute = "second", time["close"] - 2
        else:
            stage, minute = "close", time["close"]
        warning = next((key for key in ("receive", "return") if key in commands), "")
        if not warning and stage == "lock" and "commit" in commands and "autonomy" not in commands:
            warning = "unplanned"
        return {"stage": stage, "minute": minute, "warning": warning}

    def view(self) -> dict:
        ui = self.repo.metadata.get("setting", {}).get("ui", {})
        commands = self.eligible()
        return {
            "status": "ok", "state": {key: value for key, value in self.state.items() if key != "campaign"}, "night": self.config["nights"][self.state["night"]],
            "commands": commands, "next_milestone": self.next_milestone(commands),
            "campaign_entry": self.config.get("campaign", {}).get("title"),
            "campaign": SeasonCampaign(self).view() if self.state.get("campaign_active") else None,
            "guidance": self.config.get("guidance", {}), "council": self.council, "labels": self.config["labels"], "places": self.config["places"],
            "people": self.config["people"], "portrait_art": ui.get("portrait_art", {}),
            "art": ui.get("cover_art"), "sprite_art": ui.get("feature_art", {}), "boat_cargo": self.boat_cargo, "cargo": self.config["cargo"], "supplies": self.config["supplies"],
            "origin": self.config["origin"], "landing": self.config["landing"], "berth": self.config["berth"],
            "bridge_point": self.config["bridge_point"], "boat_point": self.config["boat_point"],
            "close": self.time["close"], "lock": self.time["lock"], "total_nights": len(self.config["nights"]),
            "available_signs": self.signs(),
            "previews": {key: self.preview(key) for key in self.config["cargo"]},
        }

    def _decision(self, key: str, options: list[str]) -> str:
        actor = self.config["roles"][key]
        choice = self.choose("agent_decision", actor, options, key, {
            "minute": self.state["minute"], "flags": self.flags, "oil": self.state["oil"],
            "experience": self.state["experience"].get(actor, ""),
            "shortage": self.state["stock"], "night": self.state["night"] + 1,
        })
        self.flags[key] = choice
        self.emit(key, actor=actor, role="agent_decision",
                  choice=self.config["labels"].get(choice, {"accept": "同意", "decline": "暂缓"}.get(choice, choice)))
        return choice

    def _commit(self, target: str, *, independent: bool = False, approved: bool = False) -> None:
        preview = self.preview(target)
        if not preview["units"] or "commit" not in self.eligible():
            raise TransportConflict("现在无法签发该班次。")
        if not independent and not approved:
            keeper = self.config["roles"]["keeper"]
            delegated = self.flags.get("relief") == "accept"
            closer = self.config["roles"]["relief"] if delegated else self.player
            decision = self.choose("agent_decision", keeper, ["accept", "decline"], "sign_bridge",
                                   {"target": preview, "relief": self.flags.get("relief"),
                                    "closing_commitment": {"actor": closer, "player_pledges_sign": not delegated,
                                                           "due": self.time["close"]}})
            if decision != "accept":
                self.emit("relief", actor=keeper, role="agent_decision", choice="暂缓签发")
                self.flags["keeper_declined"] = target
                return
        self.flags.update(bridge=target, bridge_units=preview["units"], independent=bool(independent),
                          bridge_status="promised", bridge_sign=not (self.flags.get("relief") == "accept" or independent))
        self.emit("signed", actor=self.config["roles"]["keeper"], place=self.place(preview["destination"]),
                  destination=preview["destination"], role="agent_decision")

    def _change_shift(self, target: str | None) -> None:
        original = self.flags["bridge"]
        if target is not None and (target == original or target not in self.config["cargo"] or not self.preview(target)["units"]):
            raise TransportConflict("请选择有货且不同的泊位。")
        keeper = self.config["roles"]["keeper"]
        receiver = self.config["roles"]["receiver" if original == self.boat_cargo else "owner"]
        s = self.state
        facts = {"old_cargo": original, "new_cargo": target, "rescheduled_at": s["minute"] + self.time["action"]}
        accepted = all(
            self.choose("agent_decision", who, ["accept", "decline"], "change_shift", facts) == "accept"
            for who in (receiver, keeper)
        )
        if not accepted:
            self.emit("relief", actor=keeper, role="agent_decision", choice="当前班次继续")
            return
        if self.flags.pop("oil_sent", False):
            s["oil"] += 1
        for key in ("bridge", "bridge_units", "bridge_sign", "bridge_status"):
            self.flags.pop(key, None)
        if target is None:
            self.emit("cancelled", actor=keeper, role="agent_decision")
        else:
            self._commit(target, approved=True)
            self.emit("rescheduled", actor=keeper, role="agent_decision")

    def _delivery(self, kind: str, units: int, *, by_boat: bool = False) -> None:
        spec = self.config["cargo"][kind]
        self.state["stock"][kind] -= units
        self.state["delivered"][kind] += units
        self.emit("delivery", actor=self.config["roles"]["receiver" if kind == self.boat_cargo else "owner"],
                  units=units, cargo=spec["label"], cargo_id=kind, place=self.place(spec["destination"]),
                  destination=spec["destination"], by_boat=by_boat,
                  via=self.flags.get("boat_landing") if by_boat else None)
        if kind == self.boat_cargo and self.flags.get("council") == "clinic":
            self._light_clinic()
        if by_boat:
            self.state["crossings"] += 1
            if self.flags.get("boat_landing") == self.config["berth"]:
                self.state["berth_uses"] = self.state.get("berth_uses", 0) + 1
            self.flags.update(received=True, boat_sign=False, boat_loaded=False)

    def _advance(self) -> None:
        s, f = self.state, self.flags
        commands = self.eligible()
        milestone = self.next_milestone(commands)
        stage = milestone["stage"]
        if stage == "lock":
            if "autonomy" in commands:
                self._act("autonomy", "")
            f["tide_locked"] = True
            s["minute"] = milestone["minute"]
            f["departed"] = bool(f.get("bridge"))
            f["boat_departed"] = bool(f.get("prepared") and s["stock"][self.boat_cargo] > 0)
            public = s["berth"] == "open" and f.get("apprentice") == "accept"
            if s["night"] + 1 == self.config["upkeep_night"] and not f.get("maintenance"):
                public = False
            f["boat_landing"] = self.config["berth"] if public else self.config["landing"]
        elif stage == "land":
            s["minute"] = milestone["minute"]
            if f.get("departed"):
                kind = f["bridge"]
                maximum = s["stock"][kind] - int(kind == self.boat_cargo and f.get("boat_departed", False))
                units = min(f["bridge_units"], maximum)
                if units > 0:
                    self._delivery(kind, units)
                    if kind == self.boat_cargo and f.get("oil_sent"):
                        f["clinic_light"] = True
                        f["night_clinic"] = f.get("apprentice") != "accept"
            if f.get("boat_departed"):
                f["boat_loaded"] = True
                self.emit("land", actor=self.config["roles"]["pilot"], destination=f["boat_landing"])
                if f.get("apprentice") == "accept" and s["location"] == self.config["origin"]:
                    self._delivery(self.boat_cargo, 1, by_boat=True)
        elif stage == "second":
            s["minute"] = milestone["minute"]
            kind = f["second"]
            quantity = min(s["stock"][kind] - int(kind == self.boat_cargo and bool(f.get("boat_loaded"))),
                           self.config["cargo"][kind]["units"])
            if quantity > 0:
                self._delivery(kind, quantity)
            f["second_done"] = True
        else:
            s["minute"] = milestone["minute"]
            if f.get("bridge"):
                fulfilled = s["location"] == self.config["origin"] or f.get("relief") == "accept" or f.get("independent")
                f.update(bridge_status="fulfilled" if fulfilled else "failed", bridge_sign=False)
                if fulfilled and f.get("independent"):
                    s["independent_sailings"] += 1
            f["boat_status"] = ("fulfilled" if f.get("received") else "failed") if f.get("prepared") else ""
            f["boat_sign"] = False
            self.emit("close", bridge_status=f.get("bridge_status"), boat_status=f["boat_status"])
            self._recap()

    def _recap(self) -> None:
        deliveries = [row for row in [*self.state["history"], *self.events]
                      if row["night"] == self.state["night"] + 1 and row["kind"] == "delivery"]
        if not deliveries:
            return
        receipts = [{"destination": row["destination"], "units": row["units"], "cargo": row["cargo"]} for row in deliveries]
        lines = [f"{self.place(row['destination'])}收了{row['units']}份{row['cargo']}" for row in receipts]
        story = self.choose("story", "story", ["到岸的货", "灯下的签收"], "recap", {"deliveries": receipts})
        first_crossing = next((row for row in self.state["history"] if row.get("by_boat")), None)
        public = any(row.get("via") == self.config["berth"] for row in deliveries)
        adoption = bool(public and first_crossing and first_crossing["night"] < self.state["night"] + 1)
        sources = [first_crossing, *deliveries] if adoption else deliveries
        closing = "。另有一班已经从公共泊位交货。" if adoption else "。"
        self.emit("story", role="story", text=f"《{story}》" + "，".join(lines) + closing,
                  receipts=receipts, based_on=sources)
        actor = self.config["roles"]["pilot" if self.flags.get("pilot") else "keeper"]
        experience = self.choose("agent_reflection", actor, ["先确认交接人", "先确认返程"], "experience",
                                 {"deliveries": receipts, "commitment": self.flags.get("bridge_status")})
        self.state["experience"][actor] = experience
        self.emit("reflection", actor=actor, role="agent_reflection", text=f"下次我会{experience}。", based_on=deliveries)

    def _review(self) -> None:
        s, f = self.state, self.flags
        history = [row for row in s["history"] if row["night"] < s["night"] + 1 and row["kind"] in {"delivery", "close"}]
        evidence = history[-3:]
        self.emit("request", actor=self.config["roles"]["apprentice"], destination=self.config["landing"],
                  text=self.council.get("review", ""), based_on=evidence)
        focus = self.choose("director", "director", ["核查公共交接点", "等待新的靠泊凭据"], "agenda",
                            {"crossings": s["crossings"], "current_access": "single-use"})
        f["review"] = True
        self.emit("review", role="director", text=f"港务议题 · {focus}", destination=self.config["landing"],
                  based_on=[self.events[-1]])
        if focus == "核查公共交接点":
            result = self.choose("god", "god", ["设立待验泊位", "保留现有接货权限"], "proposal",
                                 {"anchors": [self.config["berth"]], "history_of_use": s["crossings"]})
            if result == "设立待验泊位":
                s["berth"] = "pending"
                self.emit("build", role="god", destination=self.config["berth"], based_on=[self.events[-1]])

    def _light_clinic(self) -> None:
        if self.flags.get("clinic_light") or self.state["delivered"][self.boat_cargo] < 1:
            return
        self.flags.update(clinic_light=True, night_clinic=True)
        self.emit("clinic_lit", actor=self.config["roles"]["receiver"], text=self.council["lit"],
                  destination=self.config["cargo"][self.boat_cargo]["destination"])

    def _council_decision(self, branch: str) -> None:
        s, f = self.state, self.flags
        if branch == "berth":
            self._review()
            if s["berth"] != "pending":
                self.emit("council_deferred", text=self.council["deferred"])
                return
            message = self.council["reserve"]
        else:
            message = self.council["clinic"]
        s["oil"] -= 1
        f["council"] = branch
        self.emit("council_" + branch, text=message)
        if branch == "clinic":
            self._light_clinic()

    def _council_dispatch(self) -> None:
        s, f = self.state, self.flags
        crew = self.config["roles"]
        facts = {"berth": self.config["berth"], "open": s["berth"] == "open", "cargo": self.boat_cargo}
        accepts = all(self.choose("agent_decision", crew[role], ["accept", "decline"], "public_dispatch", facts) == "accept"
                      for role in ("pilot", "apprentice"))
        s["minute"] += self.time["action"]
        if not accepts:
            f["dispatch_declined"] = True
            self.emit("public_dispatch_refused", text=self.council["declined"], role="agent_decision")
            return
        f.update(prepared=True, pilot="one_way", apprentice="accept")
        self.emit("public_dispatch", actor=crew["pilot"], role="agent_decision",
                  text=self.council["dispatch"], destination=self.config["berth"])

    def _next(self) -> None:
        s = self.state
        if s["night"] + 1 == len(self.config["nights"]):
            s["finished"] = True
            return
        s["night"] += 1
        spec = self.config["nights"][s["night"]]
        for key in s["stock"]:
            s["stock"][key] += spec[key]
        s["oil"] += spec["oil"]
        s.update(minute=self.time["start"], location=self.config["origin"], flags={})
        self.emit("next")

    def _act(self, command: str, target: str) -> None:
        s, f, t = self.state, self.flags, self.time
        if command == "season_enter" and self.config.get("campaign") and not s.get("campaign_active"):
            if self.clock.get("owner") not in (None, self.seat):
                raise TransportConflict("这个世界的船行已有经营者，请从角色入口继续其存档。")
            if not s.get("campaign") and self.seat is not None:
                prior = self.repo.metadata.get("campaign_before_arrival", {})
                if prior.get("campaign"):
                    s["campaign"] = prior["campaign"]
                    s["history"].extend(prior["history"])
            SeasonCampaign(self).start()
            return
        if command not in self.eligible():
            raise TransportConflict("当前阶段无法进行这项行动。")
        if s.get("campaign_active"):
            if command == "season_leave":
                s["campaign_active"] = False
            else:
                SeasonCampaign(self).action(command, target)
            return
        if command in {"ask_pilot", "ask_relief", "ask_apprentice", "followup"}:
            key = {"ask_pilot": "pilot", "ask_relief": "relief", "ask_apprentice": "apprentice", "followup": "owner"}[command]
            options = ["both", "one_way", "refuse"] if key == "pilot" else ["accept", "decline"]
            s["minute"] += t["action"]
            self._decision(key, options)
        elif command == "commit":
            self._commit(target)
            s["minute"] += t["action"]
        elif command in {"reschedule", "cancel"}:
            self._change_shift(target if command == "reschedule" else None)
            s["minute"] += t["action"]
        elif command == "walk":
            s.update(location=self.config["landing"], minute=s["minute"] + t["action"])
            self.emit("walk", destination=self.config["landing"])
        elif command in {"prepare", "oil"}:
            s["minute"] += t["action"]
            s["oil"] -= 1
            f.update(prepared=True, boat_sign=True) if command == "prepare" else f.update(oil_sent=True)
            self.emit(command)
        elif command == "receive":
            self._delivery(self.boat_cargo, 1, by_boat=True)
        elif command == "return":
            s.update(location=self.config["origin"], minute=t["back"])
            self.emit("return", destination=self.config["origin"])
        elif command == "advance":
            self._advance()
        elif command == "review":
            self._review()
        elif command in {"council_clinic", "council_berth"}:
            self._council_decision(command.removeprefix("council_"))
        elif command == "council_dispatch":
            self._council_dispatch()
        elif command == "inspect":
            s["berth"] = "open"
            self.emit("inspect", destination=self.config["berth"])
        elif command == "second":
            who = self.config["roles"]["relief"]
            choices = [key for key, count in s["stock"].items() if count and key != f["bridge"]]
            choice = self.choose("agent_decision", who, [*choices, "decline"], "second_shift",
                                 {"stock": s["stock"], "primary": f["bridge"]})
            s["minute"] += t["action"]
            if choice == "decline":
                self.emit("relief", actor=who, role="agent_decision", choice="暂缓")
            else:
                f["second"] = choice
                self.emit("second", actor=who, role="agent_decision",
                          place=self.place(self.config["cargo"][choice]["destination"]))
        elif command == "repair":
            who = self.config["roles"]["owner"]
            choice = self.choose("agent_decision", who, ["repair", "decline"], "repair",
                                 {"delivered": s["delivered"][self.config["repair_cargo"]]})
            s["repair"] = choice == "repair"
            f["repair_refused"] = not s["repair"]
            self.emit("repair" if s["repair"] else "close", actor=who, role="agent_decision",
                      text="" if s["repair"] else self.config["messages"]["pending_repair"])
        elif command == "maintenance":
            s["minute"] += t["action"]
            f["maintenance"] = True
            self.emit("maintenance", actor=self.config["roles"]["relief"])
        elif command == "next":
            self._next()
        elif command == "autonomy":
            who = self.config["roles"]["keeper"]
            options = [key for key, count in s["stock"].items() if count] + ["wait"]
            choice = self.choose("agent_decision", who, options, "autonomy",
                                 {"crossings": s["crossings"], "stock": s["stock"], "repaired": s["repair"]})
            if choice == "wait":
                self.emit("review", actor=who, role="agent_decision", text=self.config["messages"]["retire"])
            else:
                self._commit(choice, independent=True)
                self.emit("autonomy", actor=who, role="agent_decision")
            s["minute"] += t["action"]

    def command(self, action: str, target: str, revision: int, *, clock_tick: bool = False) -> dict:
        from ..agents.audit import AgentAudit

        if revision != self.original_revision:
            raise TransportConflict("班表已经更新，请重新预览。")
        try:
            if clock_tick:
                if not self.state.get("campaign"):
                    SeasonCampaign(self).start()
                SeasonCampaign(self).step()
            else:
                self._act(action, target)
        finally:
            if self.audit:
                with self.store.transaction():
                    audit = AgentAudit(self.platform)
                    for actor, role, task, system, context, response, status, usage in self.audit:
                        audit.record(actor, role, f"transport_{task}", 1, system + context, response,
                                     status, usage=usage, static_prefix=system)
        with self.store.transaction():
            current = self.repo.metadata.get(self.key) or {}
            if current.get("revision", 0) != revision:
                raise TransportConflict("班表已经更新，请重新预览。")
            if clock_tick or action in {"season_enter", "season_watch", "season_step"}:
                clock = self.repo.metadata.get("campaign_clock", {})
                if clock != self.clock:
                    raise TransportConflict("世界已经走到下一潮，请重读潮图。")
                cadence = self.config["campaign"]["tide_minutes"]
                now = self.repo.metadata.world_minute()
                due = now + cadence
                if action == "season_enter" and clock:
                    due = clock["due"]
                self.repo.metadata.set("campaign_clock", {"owner": self.seat, "due": due})
            self.state["revision"] += 1
            for event in self.events:
                sources = event.pop("_sources", [])
                if sources:
                    event["source_event_ids"] = [source["id"] for source in sources]
                if event["role"]:
                    event["source_mode"] = "provider" if self.providers else "offline"
                event["id"] = self.repo.events.append_event(
                    f"transport.{event['kind']}", event["actor"], self.repo.metadata.world_minute(),
                    {**event, **({"audience": [self.player]} if self.seat is not None else {}), "summary": event["text"]},
                )
                self.state["history"].append(deepcopy(event))
            self.repo.metadata.set(self.key, self.state)
        return {} if clock_tick else self.view()


def run_campaign_tide(platform: Any, providers: dict, minute: int, cadence: int) -> dict[str, int]:
    """Resolve a due tide even before the first captain arrives; recover at the same boundary."""
    clock = platform.store.repositories.metadata.get("campaign_clock", {})
    if minute < clock.get("due", cadence):
        return {}
    game = ScheduledTransport(platform, clock.get("owner"), providers)
    if game.clock != clock:
        return {}
    game.command("season_step", "", game.original_revision, clock_tick=True)
    counts = {}
    for _, role, _, _, _, _, status, _ in game.audit:
        if status == "ok":
            counts[role] = counts.get(role, 0) + 1
    counts["agendas"] = sum(row["kind"] == "campaign_agenda" for row in game.events)
    return counts

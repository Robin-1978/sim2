"""Collect route, labor and settlement evidence from a deterministic balance trial."""

from __future__ import annotations

from collections import Counter, defaultdict

from ...platform.rts.state import Event, Match


MARKET = {"order.published", "order.claimed", "order.delivered", "order.expired", "order.cancelled"}
TRAFFIC = {"road.entered", "road.passed", "road.waiting", "road.travel_suspended", "road.travel_resumed",
           "dispatch.waiting", "cargo.reserved", "cargo.load", "cargo.unloading", "cargo.turnaround"}
ECONOMY = {"stock.produced", "market.demand", "market.reward_produced", "cargo.unload", "cargo.transfer",
           "guard.ration", "guard.supplied", "guard.hungry", "unit.trained", "exchange.settled"}
CONFLICT = {"site.contested", "site.cleared", "site.occupied", "site.vacant", "site.flag_removed",
            "site.pressured", "guard.retreated", "road.policy", "road.obstructed", "road.reopened"}
DECISIONS = {"command.accepted", "command.rejected", "job.replaced", "job.replacement_failed"}


def receipt(event: Event) -> dict:
    return {"receipt": event.id, "second": event.second, "kind": event.kind, "data": event.data}


class TrialEvidence:
    """Observe committed ticks in a local simulation without submitting commands."""

    def __init__(self, sites: set[str]):
        self.sites = sites
        self.worker_seconds: Counter[tuple[int, str, str]] = Counter()
        self.idle_wagon_seconds: Counter[tuple[int, str]] = Counter()
        self.wait_seconds: Counter[tuple[int, str, str, str]] = Counter()
        self.control_seconds: Counter[tuple[int, str, str, str]] = Counter()
        self.windows: list[dict] = []
        self.open_routes: dict[tuple[str, tuple[str, ...]], dict] = {}

    def observe(self, state: Match) -> None:
        season = state.season
        for unit in state.squads.values():
            if unit.blocked_reason:
                self.wait_seconds[season, unit.id, unit.blocked_edge, unit.blocked_reason] += 1
            if unit.kind == "worker":
                activity = ("travel" if unit.leg else "idle" if unit.job is None else
                            unit.job.kind if unit.job.finish is not None else "waiting")
                self.worker_seconds[season, unit.id, activity] += 1
            if unit.kind == "wagon" and unit.job is None and unit.leg is None and not unit.order_id:
                self.idle_wagon_seconds[season, unit.id] += 1
        for node in self.sites:
            site = state.sites[node]
            mode = "contested" if site.contested else "vacant" if site.vacant_since is not None else site.mode
            self.control_seconds[season, node, site.controller, mode] += 1

        running = {}
        for order in state.orders.values():
            if order.season != season or order.state != "delivered":
                continue
            routes = [(route.edges, route.open_since) for route in order.operating_routes]
            for edges, since in routes or [(order.route, order.open_since)]:
                if since is not None:
                    running[order.id, tuple(edges)] = since
        for key in self.open_routes.keys() - running.keys():
            self.open_routes.pop(key)["closed_at"] = state.second
        for key, since in running.items():
            if key in self.open_routes and self.open_routes[key]["open_since"] == since:
                continue
            if previous := self.open_routes.get(key):
                previous["closed_at"] = since
            row = {"order": key[0], "route": list(key[1]), "open_since": since, "closed_at": None, "season": season}
            self.windows.append(row)
            self.open_routes[key] = row

    def settle(self, state: Match, initial_stocks: dict) -> dict:
        seasons = defaultdict(list)
        for event in state.events:
            seasons[event.season].append(event)
        return {
            "initial_stocks": initial_stocks,
            "final_stocks": state.stocks,
            "seasons": [season_evidence(book, seasons[book["season"]]) for book in state.books],
            "worker_seconds": duration_rows(self.worker_seconds, ("season", "worker", "activity")),
            "idle_wagon_seconds": duration_rows(self.idle_wagon_seconds, ("season", "wagon")),
            "waiting_seconds": duration_rows(self.wait_seconds, ("season", "unit", "edge", "reason")),
            "control_seconds": duration_rows(self.control_seconds, ("season", "node", "controller", "mode")),
            "operating_windows": self.windows,
        }


def duration_rows(counts: Counter, fields: tuple[str, ...]) -> list[dict]:
    return [{**dict(zip(fields, key)), "seconds": count} for key, count in sorted(counts.items())]


def season_evidence(book: dict, events: list[Event]) -> dict:
    groups = {"market": [], "traffic": [], "economy": [], "control": [], "contracts": [], "projects": [], "commands": []}
    published, claims, loads = {}, {}, {}
    loading = []
    deliveries: dict[str, list[dict]] = defaultdict(list)
    for event in events:
        kind, data = event.kind, event.data
        if kind in MARKET:
            groups["market"].append(receipt(event))
        if kind in TRAFFIC:
            groups["traffic"].append(receipt(event))
        if kind in ECONOMY:
            groups["economy"].append(receipt(event))
        if kind in CONFLICT:
            groups["control"].append(receipt(event))
        if kind.startswith("agreement.") or kind.startswith("exchange."):
            groups["contracts"].append(receipt(event))
        if kind.startswith("project.") or kind == "world.transport_pressure":
            groups["projects"].append(receipt(event))
        if kind in DECISIONS:
            groups["commands"].append(receipt(event))
        if kind == "order.published" and data.get("exclusive_for"):
            published[data["order"]] = event
        elif kind == "order.claimed":
            claims.setdefault(data["order"], event)
        elif kind == "cargo.reserved":
            loads[data["unit"], data["order"]] = event
            if data["grain"] == 0:
                loading.append({"unit": data["unit"], "order": data["order"], "reserved": event.id,
                                "loaded": None, "seconds": 0})
        elif kind == "cargo.load" and (reserved := loads.get((data["unit"], data.get("order")))):
            loading.append({"unit": data["unit"], "order": data["order"], "reserved": reserved.id,
                            "loaded": event.id, "seconds": event.second - reserved.second})
        elif kind == "order.delivered":
            deliveries[data["faction"]].append(receipt(event))

    invitations = []
    for order, publication in published.items():
        claim = claims.get(order)
        used = bool(claim and claim.data["faction"] == publication.data["exclusive_for"]
                    and claim.second < publication.data["exclusive_until"])
        invitations.append({"order": order, "publication": publication.id, "used": used,
                            "claim": claim.id if claim else None})
    eligible = [result for result in book["standings"].values() if result["qualified"]]
    return {
        "season": book["season"], "winner": book["winner"], "standings": book["standings"],
        "no_title_reason": "" if book["winner"] else "tied" if eligible else "no_qualified_faction",
        "first_two_deliveries": {side: deliveries[side][:2] for side in book["standings"]},
        "invitation_use": invitations, "loading": loading, **groups,
    }

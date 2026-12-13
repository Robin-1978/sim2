"""Interpret one versioned faction command for the authoritative game."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .camp import resolve_order
from .state import CARGO_KINDS, ROUTABLE_JOBS, UNIT_ACTIONS, Command, RuleError, Squad, require

if TYPE_CHECKING:
    from .engine import Game


class Parameters:
    def __init__(self, data: dict[str, Any]):
        self.data = dict(data)

    def value(self, name: str, expected: type, default: Any) -> Any:
        value = self.data.pop(name, default)
        require(type(value) is expected, f"invalid_{name}")
        return value

    def string(self, name: str, default: str = "") -> str:
        return self.value(name, str, default)

    def integer(self, name: str, default: int, minimum: int = 0) -> int:
        value = self.value(name, int, default)
        require(value >= minimum, f"invalid_{name}")
        return value

    def flag(self, name: str, default: bool = False) -> bool:
        return self.value(name, bool, default)

    def strings(self, name: str) -> list[str] | None:
        if name not in self.data:
            return None
        values = self.value(name, list, [])
        require(all(type(v) is str and v for v in values), f"invalid_{name}")
        # A job consumes route segments as it travels. Keep the command and its log intact.
        return list(values)

    def done(self) -> None:
        require(not self.data, "unknown_parameters")


class Orders:
    def __init__(self, game: Game):
        self.game = game

    def _node(self, value: str, *, optional: bool = False) -> str:
        require(value in self.game.scenario.nodes or optional and not value, "unknown_node")
        return value

    def _path(
        self, unit: Squad, target: str, route: list[str] | None, *, survey: bool = False,
    ) -> None:
        navigation = self.game.navigation
        if route is not None:
            require(navigation.route(unit, target, strict=False, explicit=route, survey=survey) is not None,
                    "invalid_route")
        else:
            require(navigation.route(unit, target, strict=False, survey=survey) is not None, "no_route")

    def _require_passage(self, unit: Squad, args: Parameters, *routes: list[str] | None) -> bool:
        id_ = args.string("requires_permit")
        if not id_:
            return False
        game = self.game
        permit = game.state.permits.get(id_)
        require(permit and permit.state == "active" and permit.buyer == unit.faction
                and (not permit.units or unit.id in permit.units)
                and game.territory.active_owner(permit.node) == permit.seller
                and game.state.second < permit.starts + permit.duration
                and any(route and permit.edge in route for route in routes),
                "required_permit_inactive")
        return True

    def issue(self, faction: str, command: Command) -> None:
        game = self.game
        action, id_ = command.action, command.object_id
        args = Parameters(command.parameters)
        if action in {"inspect", "maintain"}:
            require(game.scenario.valley, "unknown_action")
        if action in UNIT_ACTIONS:
            unit = game.state.squads.get(id_)
            require(unit and unit.faction == faction, "unknown_owned_unit")
            require(command.if_version == unit.version, "stale_unit_version")
            previous = unit.replacement.command_id if unit.replacement else unit.job.command_id if unit.job else ""
            require(command.replaces == previous, "stale_or_missing_replacement")
            if action == "camp_order":
                action, parameters = resolve_order(game, unit, args.string("order"))
                args.done()
                command = command.model_copy(update={"action": action, "parameters": parameters})
                args = Parameters(parameters)
            if action == "resume" and unit.replacement and unit.replacement.action == "hold":
                args.done()
                unit.replacement = None
                unit.version += 1
                game.emit("freight.hold_revoked", {"unit": unit.id, "command": previous, "node": unit.node}, faction)
                return
            if unit.leg:
                require(action != "claim", "requires_wagon_at_node")
                # Dry-run against the destination to validate shape and ownership.
                original_node, original_leg = unit.node, unit.leg
                unit.node, unit.leg = unit.leg.destination, None
                saved = game.checkpoint()
                try:
                    self._unit(unit, command, args)
                    args.done()
                finally:
                    game.restore(saved)
                unit = game.state.squads[unit.id]
                unit.node, unit.leg = original_node, original_leg
                unit.replacement = command
                game.emit("job.replacement_pending", {"unit": unit.id, "old_command": previous,
                                                       "command": command.command_id}, faction)
            else:
                self._unit(unit, command, args)
                args.done()
            unit.version += 1
            return

        if action == "compact":
            terms = {k: args.string(k) for k in ("choice", "sponsor", "guest")}
            terms.update(signature=args.integer("signature", 0), revision=args.integer("revision", -1))
            args.done()
            game.compacts.respond(faction, id_, terms)
        elif action == "establish":
            game.industry.establish(faction, id_, args.string("charter"), args.string("prior"))
        elif action == "regulate":
            game.industry.regulate(faction, id_, args.string("charter"), args.integer("version", 0),
                                   args.flag("enabled"))
        elif action == "take_consignment":
            game.fair.take(faction, id_, args.string("bid"))
        elif action == "offer_assurance":
            game.assurances.offer(faction, id_, args.string("edge"), args.string("project"))
        elif action in {"accept_assurance", "decline_assurance", "withdraw_assurance"}:
            game.assurances.respond(faction, id_, command.if_version, action)
        elif action == "set_gate":
            game.territory.set_gate(faction, id_, args.string("mode"))
        elif action == "offer_permit":
            partner = args.string("partner")
            game.territory.offer(faction, id_, partner, **self._terms(args))
        elif action in {"counter_permit", "accept_permit", "terminate_permit"}:
            permit = game.territory.permit(faction, id_, command.if_version)
            if action == "counter_permit":
                game.territory.counter(faction, permit, **self._terms(args))
            elif action == "accept_permit":
                game.territory.accept(faction, permit)
            else:
                game.territory.terminate(faction, permit)
        elif action == "invest":
            game.projects.invest(faction, id_, args.integer("wood", 1, 1))
        elif action == "offer_exchange":
            game.exchanges.offer(faction, id_, args.string("partner"), args.value("give", dict, {}),
                                 args.value("take", dict, {}), args.string("project"))
        elif action in {"accept_exchange", "counter_exchange", "cancel_exchange"}:
            deal = game.exchanges.lookup(faction, id_, command.if_version)
            if action == "accept_exchange":
                game.exchanges.accept(faction, deal)
            elif action == "counter_exchange":
                game.exchanges.counter(faction, deal, args.value("give", dict, {}), args.value("take", dict, {}))
            else:
                game.exchanges.close(deal)
        else:
            raise RuleError("unknown_action")
        args.done()

    def _terms(self, args: Parameters) -> dict:
        game = self.game
        return {
            "units": args.strings("units") or [],
            "direction": args.string("direction_from"),
            "delivery_order": args.string("delivery_order"),
            "duration": args.integer("duration", game.scenario.permit_seconds, 1),
            "fee": args.integer("fee", game.scenario.permit_fee),
            "start": args.integer("starts", 0),
        }

    def install_replacements(self) -> None:
        game = self.game
        for id_ in sorted(game.state.squads):
            unit = game.state.squads[id_]
            if not unit.replacement or unit.leg:
                continue
            command = unit.replacement
            unit.replacement = None
            args = Parameters(command.parameters)
            saved = game.checkpoint()
            try:
                self._unit(unit, command, args)
                args.done()
            except RuleError as error:
                game.restore(saved)
                game.emit("job.replacement_failed", {
                    "unit": unit.id, "command": command.command_id, "reason": str(error),
                }, unit.faction)
            else:
                unit.version += 1
                game.emit("job.replaced", {"unit": unit.id, "command": command.command_id,
                                           "previous": command.replaces}, unit.faction)

    def _release_order(self, unit: Squad, *, preserve_dispatch: bool = False) -> None:
        game = self.game
        if unit.order_id:
            game.market.cancel(unit)
        if not preserve_dispatch:
            unit.dispatch.clear()

    def _unit(self, unit: Squad, command: Command, args: Parameters) -> None:
        game = self.game
        eco = game.economy
        home = game.scenario.factions[unit.faction].home
        action, id_ = command.action, command.command_id
        faction = unit.faction
        if action in {"hold", "resume"}:
            require(unit.kind == "wagon", "requires_wagon")
            held = action == "hold"
            require((unit.held_since is None) == held, "freight_already_held" if held else "freight_not_held")
            unit.held_since = game.state.second if held else None
            game.navigation._clear_wait(unit)
            game.emit("freight.held" if held else "freight.resumed",
                      {"unit": unit.id, "node": unit.node, "order": unit.order_id, "command": id_}, faction)
            return
        if action == "reroute":
            require(unit.job and unit.job.kind in ROUTABLE_JOBS
                    and unit.job.finish is None, "requires_travelling_order")
            target = eco.destination(unit)
            route = args.strings("route")
            self._require_passage(unit, args, route)
            self._path(unit, target, route)
            unit.job.route, unit.job.route_locked, unit.job.command_id = route or [], route is not None, id_
            game.navigation._clear_wait(unit)
            return
        if action not in {"escort", "detach"}:
            unit.escort = ""
            unit.held_since = None

        if action == "cancel":
            self._release_order(unit)
            key = args.string("memory")
            if key and key in unit.work_memory:
                node, _, resource = key.partition(":")
                if resource == "wood" and node != home:
                    game.state.sites[node].timber += game.scenario.forest_wood_yield
                unit.work_memory.pop(key, None)
            eco.clear_job(unit, abandon=args.flag("abandon"))
            return

        if action in {"escort", "detach"}:
            require(unit.kind == "guard", "requires_guard")
            if action == "escort":
                wagon_id = args.string("wagon")
                wagon = game.state.squads.get(wagon_id)
                require(wagon and wagon.kind == "wagon" and wagon.faction == faction
                        and not wagon.leg and wagon.node == unit.node, "requires_wagon_at_same_node")
                require(not any(other.id != unit.id and other.escort == wagon_id
                                for other in game.state.squads.values()), "escort_already_assigned")
                eco.clear_job(unit)
                unit.escort = wagon_id
            else:
                require(unit.escort, "not_escorting")
                unit.escort = ""
            return

        self._release_order(unit)
        eco.clear_job(unit)
        if action == "retreat":
            require(unit.kind == "guard", "requires_guard")
            game.territory.retreat(unit, cause="ordered", command_id=id_)
            return
        if action in {"move", "guard"}:
            target = self._node(args.string("target"))
            require(action == "move" or unit.kind == "guard" and game.scenario.nodes[target].contestable,
                    "requires_guard_and_contestable_site")
            route = args.strings("route")
            self._path(unit, target, route)
            job = eco.install(unit, action, id_, target=target, route=route)
            eco.at_destination(unit, job)
            return
        if action == "collect":
            resource = args.string("resource", "grain")
            target = self._node(args.string("target", home))
            forest = resource == "wood" and game.scenario.nodes[target].timber > 0
            require(unit.kind == "worker" and resource in {"grain", "wood"} and (target == home or forest),
                    "requires_compatible_work_site")
            repeat = args.flag("repeat")
            until = args.integer("until_stock", 0)
            job = eco.install(unit, action, id_, target=target, repeat=repeat, until_stock=until,
                              resource=resource, forest=forest)
            if unit.node == target and not game.state.sites[target].contested:
                eco.begin_collect(unit, job)
            return
        if action == "train":
            kind = args.string("kind")
            rally = args.string("rally")
            require(unit.kind == "worker" and (unit.node == home or rally) and kind in game.scenario.units,
                    "requires_home_worker_and_unit_type")
            if rally:
                require(kind == "guard" and self.game.scenario.nodes[self._node(rally)].contestable,
                        "requires_guard_and_contestable_site")
                self._path(unit, home, None)
            job = eco.install(unit, action, id_, target=kind, **({"rally": rally} if rally else {}))
            eco.start_training(unit, job, kind)
            return
        if action in {"load", "unload", "transfer"}:
            resource = args.string("resource", "grain")
            require(resource in {"grain", "wood"}, "invalid_resource")
            amount = args.integer("amount", 1, 1)
            target = args.string("recipient") if action == "transfer" else ""
            require(target != unit.id, "invalid_recipient")
            job = eco.install(unit, action, id_, target=target, resource=resource, amount=amount)
            eco.begin_local_transfer(unit, job)
            return
        if action == "haul":
            resource = args.string("resource", "wood")
            amount = args.integer("amount", 1, 1)
            source = self._node(args.string("source", unit.node))
            target = self._node(args.string("target"))
            recipient = args.string("recipient")
            repeat = args.flag("repeat")
            returning = self._node(args.string("return_node", source if repeat else ""), optional=True)
            require(resource in {"grain", "wood"} and unit.kind in CARGO_KINDS, "requires_cargo_unit")
            loaded = args.flag("already_loaded")
            project_id = args.string("project")
            require((source != target or project_id and loaded and unit.node == source)
                    and (not repeat or returning == source), "invalid_haul_route")
            require(unit.cargo.get(resource, 0) >= amount if loaded else eco.cargo_room(unit, resource) >= amount,
                    "cargo_capacity")
            other = game.state.squads.get(recipient)
            require(not recipient or other and other.faction == faction and other.id != unit.id,
                    "invalid_recipient")
            require((loaded or eco.can_stock(faction, source)) and (recipient or eco.can_stock(faction, target)),
                    "stock_unavailable")
            lead = args.flag("build_after_funding")
            construction = {}
            if project_id:
                project = game.state.projects.get(project_id)
                require(project and project.state == "approved" and game.projects.wood_needed(project_id) > 0,
                        "project_not_accepting_investment")
                spec = game.scenario.projects[project_id]
                require(resource == "wood" and target == spec.site and not recipient and not repeat,
                        "invalid_project_haul")
                require(not lead or unit.kind == "worker" and not returning and
                        (project.surveyed or not spec.survey_node), "requires_ready_project_crew")
                construction = {"project": project_id, "build_after_funding": lead}
                if args.flag("joint"):
                    require(lead and game.scenario.valley, "requires_joint_crew")
                    construction["joint"] = True
            else:
                require(not lead, "invalid_project_haul")
            eco.install(unit, action, id_, target=target, source=source, repeat=repeat, return_node=returning,
                        phase="drop" if loaded else "pickup", resource=resource, amount=amount, recipient=recipient,
                        **construction)
            return
        if action in {"claim", "dispatch"}:
            if action == "claim":
                guard_id = args.string("escort")
                guard_version = args.integer("escort_version", 0)
                if guard_id:
                    guard = game.state.squads.get(guard_id)
                    require(guard and guard.faction == faction and guard.kind == "guard" and guard.node == unit.node
                            and not (guard.leg or guard.job or guard.replacement or guard.escort or guard.hungry)
                            and guard.stance == "idle", "escort_unavailable")
                    # The enclosing command rolls back the guard assignment if the freight claim fails.
                    self.issue(faction, command.model_copy(update={"action": "escort", "object_id": guard_id,
                               "if_version": guard_version, "replaces": "", "parameters": {"wagon": unit.id}}))
            self._freight(unit, action, id_, args)
            return
        if action in {"inspect", "maintain"}:
            game.works.order(unit, action, args.string("edge"), id_)
            return
        if action == "depot":
            require(unit.kind == "worker", "requires_worker")
            target = self._node(args.string("target", unit.node))
            require(game.scenario.nodes[target].contestable, "requires_occupied_site")
            job = eco.install(unit, action, id_, target=target)
            if unit.node == target:
                eco.start_depot(unit, job)
            return

        project_id = args.string("project")
        project = game.state.projects.get(project_id)
        require(unit.kind == "worker" and project and project.state in {"approved", "building"},
                "requires_worker_and_approved_project")
        spec = game.scenario.projects[project_id]
        if action == "survey":
            require(spec.survey_node and not project.surveyed, "survey_unavailable")
            self._path(unit, spec.survey_node, None, survey=True)
            job = eco.install(unit, action, id_, target=spec.survey_node, project=project_id, returning=False)
            eco.at_destination(unit, job)
        else:
            require(project.surveyed or not spec.survey_node, "survey_required")
            joint = args.flag("joint")
            require(not joint or game.scenario.valley, "requires_joint_crew")
            job = eco.install(unit, action, id_, target=spec.site, project=project_id,
                              **({"joint": True, "funded_only": True} if joint else {}))
            if unit.node == spec.site:
                if joint:
                    eco.at_destination(unit, job)
                else:
                    game.projects.start(unit, job)

    def _freight(self, unit: Squad, action: str, id_: str, args: Parameters) -> None:
        game = self.game
        home = game.scenario.factions[unit.faction].home
        route = args.strings("route")
        returning = self._node(args.string("return_node", home), optional=action == "claim")
        return_route = args.strings("return_route")
        town = game.scenario.market.node
        if return_route is not None:
            require(returning and game.navigation.route(unit, returning, origin=town, explicit=return_route,
                                                         strict=False, queue=False) is not None,
                    "invalid_return_route")
        min_grain = args.integer("min_grain", 0)
        max_fee = args.integer("max_fee", 4)
        if action == "claim":
            licensed = self._require_passage(unit, args, route, return_route)
            game.market.claim(unit, args.string("order"), id_, route=route, return_node=returning,
                              return_route=return_route, min_grain=min_grain, max_fee=max_fee,
                              complete_circuit=licensed and bool(returning))
            return
        source = self._node(args.string("source", home))
        preload = args.flag("preload")
        require(unit.kind == "wagon" and source == returning and (not preload or source != town),
                "requires_wagon_and_return_to_source")
        require(game.economy.can_stock(unit.faction, source), "stock_unavailable")
        if route is not None:
            require(game.navigation.route(unit, town, origin=source, explicit=route,
                                         strict=False) is not None, "invalid_route")
        unit.dispatch = {
            "source": source, "return_node": returning, "min_grain": min_grain, "max_fee": max_fee,
            "route": route, "return_route": return_route, "command_id": id_,
        }
        if key := args.string("compact"):
            until, revision = args.integer("until", 0), args.integer("revision", 0)
            require(game.scenario.valley and game.compacts.pending_use(unit.faction, key), "compact_changed")
            pact = game.compacts.records[key]
            require(pact["revision"] == revision and route and route[-1] == pact["edge"]
                    and source == home == unit.node and not preload and not unit.cargo.get("wood")
                    and min_grain >= 1 and max_fee == 0
                    and not any(other.faction == unit.faction and other.dispatch.get("compact")
                                for other in game.state.squads.values())
                    and game.state.second <= until < game.season_end
                    and until <= game.state.second + 2 * game.scenario.market.demand_seconds,
                    "invalid_compact_trip")
            unit.dispatch.update(compact=key, until=until, revision=revision)
        if "wait_until" in args.data:
            until = args.integer("wait_until", 0)
            require(not key and not preload and source == home == unit.node and not unit.cargo.get("wood")
                    and game.state.second <= until < game.season_end,
                    "invalid_dispatch_window")
            unit.dispatch["wait_until"] = until
        if preload:
            unit.dispatch["preload"] = True
        if unit.node != source or unit.cargo.get("wood", 0):
            game.market.return_for_dispatch(unit)

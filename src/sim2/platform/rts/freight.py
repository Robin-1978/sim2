"""Evidence for the actual material accepted by a town delivery."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .state import MaterialLot

if TYPE_CHECKING:
    from .engine import Game


def _trace_lot(game: Game, faction: str, lot: MaterialLot) -> dict:
    home = game.scenario.factions[faction].home
    town = game.scenario.market.node
    nodes: list[str] = []
    edges: list[str] = []
    passages: list[int] = []
    visible: list[int] = []
    entrance = ""
    for receipt in lot.receipts:
        event = game.event(receipt)
        if not event.audience or faction in event.audience:
            visible.append(receipt)
        if event.kind != "road.passed":
            continue
        data = event.data
        origin, target = data["from"], data["to"]
        if data["faction"] != faction:
            nodes, edges, passages = [], [], []
            entrance = ""
            continue
        entrance = data["edge"] if target == town else ""
        if origin == home:
            nodes, edges, passages = [home], [], []
        if not nodes or nodes[-1] != origin:
            nodes, edges, passages = [], [], []
        elif target in nodes:
            index = nodes.index(target)
            nodes, edges, passages = nodes[:index + 1], edges[:index], passages[:index]
        else:
            nodes.append(target)
            edges.append(data["edge"])
            passages.append(receipt)
    complete = bool(nodes and nodes[-1] == town)
    return {"number": lot.number, "amount": lot.amount, "receipts": visible,
            "path": edges if complete else [], "passages": passages if complete else [], "entrance": entrance}


def delivery_traces(game: Game, faction: str, lots: list[MaterialLot]) -> tuple[list[dict], dict[tuple[str, ...], list[int]]]:
    batches = [_trace_lot(game, faction, lot) for lot in lots]
    paths = {}
    if all(batch["path"] for batch in batches):
        for batch in batches:
            paths.setdefault(tuple(batch["path"]), batch["passages"])
    return batches, paths

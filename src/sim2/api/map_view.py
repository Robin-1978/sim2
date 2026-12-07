from __future__ import annotations

from collections import deque
from typing import Any

def render_topology_map(view: dict[str, Any]) -> str:
    """Render a compact spanning-tree map plus explicit cross routes.

    This representation remains readable in narrow terminals and for worlds
    without authored coordinates.  Clients that want a canvas can use the
    same nodes/edges JSON and optional node positions.
    """

    nodes = {str(item["id"]): item for item in (view.get("nodes") or []) if isinstance(item, dict) and item.get("id")}
    if not nodes:
        return "No visible locations."
    adjacency: dict[str, set[str]] = {node_id: set() for node_id in nodes}
    for edge in view.get("edges") or []:
        left, right = str(edge.get("from") or ""), str(edge.get("to") or "")
        if left in adjacency and right in adjacency:
            adjacency[left].add(right)
            adjacency[right].add(left)

    root = max(nodes, key=lambda node_id: (len(adjacency[node_id]), nodes[node_id].get("safe", False), node_id))
    parent: dict[str, str | None] = {root: None}
    children: dict[str, list[str]] = {node_id: [] for node_id in nodes}
    queue: deque[str] = deque([root])
    while queue:
        current = queue.popleft()
        for neighbor in sorted(adjacency[current], key=lambda value: str(nodes[value].get("name") or value)):
            if neighbor in parent:
                continue
            parent[neighbor] = current
            children[current].append(neighbor)
            queue.append(neighbor)
    # Disconnected regions are legitimate.  Show each as another root.
    roots = [root]
    for node_id in sorted(nodes):
        if node_id not in parent:
            parent[node_id] = None
            roots.append(node_id)

    lines: list[str] = []

    def label(node_id: str) -> str:
        node = nodes[node_id]
        occupants = ", ".join(str(item.get("name") or item.get("id")) for item in node.get("occupants") or [])
        flags = []
        if node.get("safe"):
            flags.append("safe")
        if occupants:
            flags.append(occupants)
        suffix = f"  [{'; '.join(flags)}]" if flags else ""
        return f"{node.get('name', node_id)}{suffix}"

    def visit(node_id: str, prefix: str, last: bool, is_root: bool = False) -> None:
        connector = "" if is_root else ("└─ " if last else "├─ ")
        lines.append(f"{prefix}{connector}● {label(node_id)}")
        next_prefix = prefix + ("   " if last and not is_root else "│  " if not is_root else "")
        values = children[node_id]
        for index, child in enumerate(values):
            visit(child, next_prefix, index == len(values) - 1)

    for index, root_id in enumerate(roots):
        if index:
            lines.append("")
        visit(root_id, "", True, True)

    tree_edges = {tuple(sorted((node_id, parent_id))) for node_id, parent_id in parent.items() if parent_id}
    cross = []
    for edge in view.get("edges") or []:
        pair = tuple(sorted((str(edge.get("from")), str(edge.get("to")))))
        if pair not in tree_edges:
            edge = next((item for item in (view.get("edges") or []) if tuple(sorted((str(item.get("from")), str(item.get("to"))))) == pair), {})
            suffix = f" · {edge.get('distance')} distance · {edge.get('minutes')} min" if edge else ""
            cross.append(f"{nodes[pair[0]].get('name', pair[0])} ↔ {nodes[pair[1]].get('name', pair[1])}{suffix}")
    if cross:
        lines.extend(["", "Other routes:", *[f"  • {item}" for item in sorted(set(cross))]])
    return "\n".join(lines)

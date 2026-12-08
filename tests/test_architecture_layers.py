"""Package layering guard.

Module-level imports between ``sim2`` packages must stay acyclic.  Imports
inside functions and ``TYPE_CHECKING`` blocks are lazy by design and are not
counted here.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).parents[1] / "src" / "sim2"
# ``services["intent"]._reject_intent(...)``: a private method of another service.
CROSS_SERVICE_PRIVATE_CALL = re.compile(r"""\[\s*["'][a-z_]+["']\s*\]\._[a-z]""")


def _module_names(path: Path, node: ast.Import | ast.ImportFrom) -> list[str]:
    if isinstance(node, ast.Import):
        return [item.name for item in node.names]
    parts = ["sim2", *path.relative_to(SRC).parent.parts]
    prefix = parts[: len(parts) - node.level + 1] if node.level else []
    parent = [*prefix, *((node.module or "").split(".") if node.module else [])]
    return [".".join([*parent, item.name]) for item in node.names]


def _package(name: str) -> str | None:
    parts = name.split(".")
    return parts[1] if len(parts) > 1 and parts[0] == "sim2" else None


def _package_edges() -> dict[str, set[str]]:
    edges: dict[str, set[str]] = {}
    for path in SRC.rglob("*.py"):
        parts = path.relative_to(SRC).parts
        if len(parts) < 2:
            continue
        source = parts[0]
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            nodes = [node]
            if isinstance(node, ast.If) and "TYPE_CHECKING" not in ast.dump(node.test):
                nodes = list(node.body) + list(node.orelse)
            for statement in nodes:
                if not isinstance(statement, (ast.Import, ast.ImportFrom)):
                    continue
                for name in _module_names(path, statement):
                    target = _package(name)
                    if target and target != source and (SRC / target).is_dir():
                        edges.setdefault(source, set()).add(target)
    return edges


def _cycles(edges: dict[str, set[str]]) -> list[list[str]]:
    """Strongly connected components with more than one package (Tarjan)."""

    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    found: list[list[str]] = []

    def visit(node: str) -> None:
        index[node] = low[node] = len(index)
        stack.append(node)
        on_stack.add(node)
        for neighbour in sorted(edges.get(node, ())):
            if neighbour not in index:
                visit(neighbour)
                low[node] = min(low[node], low[neighbour])
            elif neighbour in on_stack:
                low[node] = min(low[node], index[neighbour])
        if low[node] == index[node]:
            component = []
            while True:
                member = stack.pop()
                on_stack.discard(member)
                component.append(member)
                if member == node:
                    break
            if len(component) > 1:
                found.append(sorted(component))

    for node in sorted(edges):
        if node not in index:
            visit(node)
    return found


def test_module_level_imports_between_packages_are_acyclic():
    assert _cycles(_package_edges()) == []


def test_world_configuration_package_depends_on_nothing_above_the_dsl():
    for path in (SRC / "world").rglob("*.py"):
        for node, name in _runtime_imports(path):
            target = _package(name)
            assert not target or not (SRC / target).is_dir() or target in {"world", "dsl"}, (path, node.lineno)


def test_platform_has_no_agent_or_application_dependencies():
    for path in (SRC / "platform").rglob("*.py"):
        for node, name in _runtime_imports(path):
            assert _package(name) not in {"agents", "bridge", "api"}, (path, node.lineno)


def test_agent_has_no_simulation_dependencies():
    for path in (SRC / "agents").rglob("*.py"):
        for node, name in _runtime_imports(path):
            target = _package(name)
            assert not target or not (SRC / target).is_dir() or target in {"agents", "infra"}, (path, node.lineno)
            assert name != "sqlite3" and not name.startswith(("sqlite3.", "sim2.infra.storage")), (path, node.lineno)


def _runtime_imports(path: Path):
    tree = ast.parse(path.read_text())
    typing_only = {node for block in ast.walk(tree) if isinstance(block, ast.If)
                   and isinstance(block.test, ast.Name) and block.test.id == "TYPE_CHECKING"
                   for statement in block.body for node in ast.walk(statement)}
    return ((node, name) for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom)) and node not in typing_only
            for name in _module_names(path, node))


def test_platform_services_call_each_other_through_public_methods():
    offenders = [
        f"{path.relative_to(SRC)}:{number}"
        for path in sorted(SRC.rglob("*.py"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if CROSS_SERVICE_PRIVATE_CALL.search(line)
    ]
    assert offenders == []


def test_bridge_uses_public_platform_operations():
    storage_details = {"store", "repositories", "uow", "connection", "transaction", "read_transaction", "_services",
                       "targets", "conditions", "attribute_schema", "rule_compiler"}
    for path in (SRC / "bridge").rglob("*.py"):
        for node, name in _runtime_imports(path):
            assert name != "sqlite3" and not name.startswith(("sqlite3.", "sim2.infra.storage")), (path, node.lineno)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Attribute):
                assert node.attr not in storage_details, (path, node.lineno)
                if isinstance(node.value, ast.Attribute) and node.value.attr in {"view", "perception", "memory", "scheduling", "residents"}:
                    assert not node.attr.startswith("_"), (path, node.lineno)


@pytest.mark.parametrize("module", ["agents", "platform"])
def test_runtime_works_in_a_process_without_the_other_module(tmp_path: Path, module: str):
    check = """
from importlib.abc import MetaPathFinder
from pathlib import Path
from contextlib import closing
import sys

module, world, runtime = sys.argv[1:]
blocked = ('sim2.bridge', 'sim2.api') + (
    ('sim2.platform', 'sim2.world', 'sim2.infra.storage') if module == 'agents'
    else ('sim2.agents', 'sim2.infra.models.gateway')
)

class BlockImports(MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if any(fullname == name or fullname.startswith(name + '.') for name in blocked):
            raise ImportError(fullname)

sys.meta_path.insert(0, BlockImports())
if module == 'agents':
    from sim2.agents import AgentEngine, AgentTask, AgentTool
    class Provider:
        def complete_json(self, *, system, context):
            return {'amount': 12} if 'Tool results:' in context else {'tool': 'read_amount'}

    tool = AgentTool('read_amount', 'Read an amount.', {'type': 'object'}, lambda args: {'amount': 12})
    result = AgentEngine(Provider()).run(AgentTask('Read the value.', 'Read it.', (tool,), {'type': 'object'}))
    assert result.result == {'status': 'accepted', 'output': {'amount': 12}}
else:
    from sim2.platform.instances.service import create_instance
    from sim2.platform.runtime import Platform
    with closing(Platform(create_instance(Path(world), 'standalone', Path(runtime)))) as platform:
        result = platform.residents.start_background_behavior('ashi')
        assert result['status'] == 'accepted', result
        for _ in range(result['remaining_minutes'] + 1):
            platform.step()
        event, _ = platform.behavior_outcome_evidence('ashi', result['execution_id'])
        assert event['event_type'] == 'behavior.completed', event
"""
    world = SRC.parents[1] / "worlds" / "riverbend_market"
    run = subprocess.run([sys.executable, "-c", check, module, str(world), str(tmp_path)],
                         capture_output=True, text=True, timeout=40)
    assert run.returncode == 0, run.stderr

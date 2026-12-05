"""Every third-party module the app imports must be a runtime dependency, not a dev-only one.

The production image installs with `uv sync --no-dev --extra vertex`; a module that is only
present through a dev dependency works in tests but fails on Cloud Run.
"""

from __future__ import annotations

import ast
import sys
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[1]
EXTRAS = {"vertex"}  # installed in the image


def _norm(name: str) -> str:
    return name.lower().replace("_", "-").replace(".", "-")


def _runtime_closure() -> set[str]:
    seen: set[str] = set()
    todo: list[tuple[str, set[str]]] = [("kaam-saathi", EXTRAS)]
    while todo:
        dist, extras = todo.pop()
        if _norm(dist) in seen:
            continue
        seen.add(_norm(dist))
        try:
            reqs = metadata.requires(dist) or []
        except metadata.PackageNotFoundError:
            continue
        for raw in reqs:
            req = Requirement(raw)
            env = {"extra": ""}
            if req.marker and not any(
                req.marker.evaluate({**env, "extra": e}) for e in (extras or {""})
            ):
                continue
            todo.append((req.name, set(req.extras)))
    return seen


def _imports() -> set[str]:
    mods: set[str] = set()
    for path in (ROOT / "kaam_saathi").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                mods |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                mods.add(node.module.split(".")[0])
    return {m for m in mods if m not in sys.stdlib_module_names and m != "kaam_saathi"}


def test_app_imports_are_runtime_dependencies() -> None:
    owners = metadata.packages_distributions()
    runtime = _runtime_closure()
    missing = {
        mod: owners.get(mod, ["?"])
        for mod in _imports()
        if not any(_norm(d) in runtime for d in owners.get(mod, []))
    }
    assert not missing, f"imported by the app but not installed in production: {missing}"

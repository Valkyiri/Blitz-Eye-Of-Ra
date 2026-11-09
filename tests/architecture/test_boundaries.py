"""Module boundary checks by static import analysis (ARCHITECTURE.md §1).

import-linter enforces the same contracts in CI.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT

PACKAGE = REPO_ROOT / "src" / "eye_of_ra"
pytestmark = pytest.mark.architecture


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def top_level(module: str) -> str:
    return module.partition(".")[0]


def layer_of(module: str) -> str | None:
    parts = module.split(".")
    return parts[1] if len(parts) > 1 and parts[0] == "eye_of_ra" else None


def test_domain_imports_only_the_standard_library_and_itself() -> None:
    for path in (PACKAGE / "domain").glob("*.py"):
        for module in imported_modules(path):
            if module.startswith("eye_of_ra."):
                assert module.startswith("eye_of_ra.domain"), f"{path.name} imports {module}"
            else:
                assert top_level(module) in sys.stdlib_module_names, (
                    f"{path.name} imports third-party {module}"
                )


@pytest.mark.parametrize(
    ("layer", "forbidden"),
    [
        ("application", {"adapters", "interfaces", "config"}),
        ("adapters", {"application", "interfaces", "config"}),
        ("config", {"adapters", "application", "interfaces", "domain"}),
    ],
)
def test_layers_do_not_import_upwards_or_sideways(layer: str, forbidden: set[str]) -> None:
    for path in (PACKAGE / layer).glob("*.py"):
        for module in imported_modules(path):
            assert layer_of(module) not in forbidden, f"{layer}/{path.name} imports {module}"


def test_every_layer_package_exists_with_a_docstring() -> None:
    for layer in ("domain", "application", "adapters", "interfaces", "config"):
        init = PACKAGE / layer / "__init__.py"
        assert init.exists(), layer
        assert ast.get_docstring(ast.parse(init.read_text(encoding="utf-8"))), layer

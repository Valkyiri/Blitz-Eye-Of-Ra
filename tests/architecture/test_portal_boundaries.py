"""Architecture of the partner portal (tourism product T5): what keeps it apart and closed.

- PRODUCT_SPEC.md T5 "Corpus": business content can never reach the evidence corpus or the answer layer.
  The import contract that says so must exist and name the portal's modules (``lint-imports`` enforces it).
- No HTTP route issues a token, signs anyone in or accepts a password: tokens come from the command line.
- The store builds no SQL from values: every value is a parameter.
"""

from __future__ import annotations

import ast
import re
import tomllib

from eye_of_ra.adapters import portal_store
from tests.conftest import REPO_ROOT

PORTAL_MODULES = {
    "eye_of_ra.domain.tenancy",
    "eye_of_ra.domain.dev_tokens",
    "eye_of_ra.domain.portal_ports",
    "eye_of_ra.application.portal",
    "eye_of_ra.adapters.portal_store",
    "eye_of_ra.interfaces.portal_api",
    "eye_of_ra.interfaces.cli_portal",
    # tourism product T6: guest guides, their codes, QR codes and figures
    "eye_of_ra.domain.guest_guides",
    "eye_of_ra.application.guest",
    "eye_of_ra.adapters.qr_codes",
    "eye_of_ra.interfaces.guest_api",
}


def test_the_corpus_and_answer_layer_cannot_import_the_portal() -> None:
    project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    contracts = project["tool"]["importlinter"]["contracts"]
    (contract,) = [c for c in contracts if c["name"].startswith("Business content never reaches")]
    assert contract["type"] == "forbidden"
    assert set(contract["forbidden_modules"]) == PORTAL_MODULES
    for module in (
        "eye_of_ra.application.pipeline",
        "eye_of_ra.adapters.corpus",
        "eye_of_ra.adapters.retrievers",
        "eye_of_ra.domain.answer_generation",
        "eye_of_ra.domain.grounding",
        "eye_of_ra.domain.evidence",
        "eye_of_ra.domain.ports",
    ):
        assert module in contract["source_modules"], module


def test_no_route_issues_a_token_or_takes_a_password() -> None:
    source = (REPO_ROOT / "src/eye_of_ra/interfaces/portal_api.py").read_text(encoding="utf-8")
    routes = re.findall(r'@app\.(get|post|put|patch|delete)\(\s*f?"([^"]+)"', source)
    assert routes, "the portal routes are declared with @app"
    for _method, path in routes:
        assert not re.search(r"token|login|signin|session|password|auth", path, re.IGNORECASE), path
    assert "issue(" not in source  # the module verifies tokens; it never makes one
    assert "set_cookie" not in source and "cookies" not in source


def test_the_guest_routes_take_no_credential_and_keep_nothing_of_the_request() -> None:
    """Tourism product T6: a guest's routes read no token, header, cookie or client address, issue nothing
    and set no cookie; the event route takes the request only to drop it."""
    source = (REPO_ROOT / "src/eye_of_ra/interfaces/guest_api.py").read_text(encoding="utf-8")
    routes = re.findall(r'@app\.(get|post|put|patch|delete)\(\s*f?"([^"]+)"', source)
    assert [path for _method, path in routes] == [
        "{GUEST_PREFIX}/guides/{{code}}",
        "{GUEST_PREFIX}/guides/{{code}}/events",
    ]
    tree = ast.parse(source)
    attributes = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    assert not attributes & {"cookies", "set_cookie", "client", "headers", "user_agent"}, attributes
    assert not names & {"Header", "AuthorizationHeader", "verify", "issue"}, names
    assert "del request" in source


def test_the_store_passes_every_value_as_a_parameter() -> None:
    tree = ast.parse((REPO_ROOT / "src/eye_of_ra/adapters/portal_store.py").read_text(encoding="utf-8"))
    formatted = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in {"execute", "_one", "_all", "executescript"}
            and node.args
            and isinstance(node.args[0], ast.JoinedStr)
        ):
            formatted.append(ast.unparse(node.args[0]))
    # the only formatted statements: a constant PRAGMA and the schema script, neither holding a value
    assert formatted == [
        "f'PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}'",
        "f'BEGIN IMMEDIATE;\\n{SCHEMA}\\nPRAGMA user_version = {SCHEMA_VERSION};\\nCOMMIT;'",
    ]
    assert isinstance(portal_store.BUSY_TIMEOUT_MS, int) and isinstance(portal_store.SCHEMA_VERSION, int)

"""Contract tests verifying pure domain isolation and layer boundaries."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

_FORBIDDEN_DOMAIN_ROOTS = frozenset(
    {
        "pydantic",
        "fastapi",
        "uvicorn",
        "httpx",
        "typer",
        "textual",
        "rich",
        "mcp",
        "sqlite3",
        "pdfplumber",
        "pypdfium2",
        "PIL",
        "networkx",
        "structlog",
        "opentelemetry",
        "platformdirs",
        "keyring",
        "pydantic_ai",
        "subprocess",
        "socket",
        "urllib",
        "http",
        "pathlib",
    }
)


@pytest.mark.contract
def test_domain_has_no_forbidden_imports() -> None:
    domain_root = Path(__file__).resolve().parents[2] / "src" / "itera_lab_report" / "domain"
    py_files = sorted(domain_root.rglob("*.py"))
    assert py_files, "Expected pure domain modules under src/itera_lab_report/domain"

    for path in py_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    assert top not in _FORBIDDEN_DOMAIN_ROOTS, (
                        f"Forbidden import {alias.name} in {path}"
                    )
                    assert not alias.name.startswith("itera_lab_report.") or alias.name.startswith(
                        "itera_lab_report.domain"
                    ), f"Cross-layer import {alias.name} in {path}"
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                top = node.module.split(".", 1)[0]
                assert top not in _FORBIDDEN_DOMAIN_ROOTS, (
                    f"Forbidden import-from {node.module} in {path}"
                )
                assert not node.module.startswith("itera_lab_report.") or node.module.startswith(
                    "itera_lab_report.domain"
                ), f"Cross-layer import-from {node.module} in {path}"

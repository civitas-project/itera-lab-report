"""Sphinx configuration for LAPRAK public API and runbook documentation."""

from __future__ import annotations

project = "LAPRAK"
copyright = "2026, Dzulkifli Anwar and ITERA Lab Report contributors (AGPL-3.0-only)"
author = "Dzulkifli Anwar"
release = "0.1.0a1"

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
]

exclude_patterns = ["_build", "Thumbs.db", ".DS_Store", "assurance/**", "adr/**", "diagrams/**"]
html_theme = "alabaster"
nitpicky = True

# Prevent Sphinx autodoc reload passes from re-initializing FastAPI/Pydantic OpenAPI globals.
autodoc_mock_imports = ["fastapi", "uvicorn"]
autodoc_typehints_format = "short"

nitpick_ignore = [
    ("py:class", "annotated_types.MinLen"),
    ("py:class", "annotated_types.MaxLen"),
    ("py:class", "annotated_types.Gt"),
    ("py:class", "annotated_types.Ge"),
    ("py:class", "annotated_types.Lt"),
    ("py:class", "annotated_types.Le"),
    ("py:class", "trace.Span"),
    ("py:class", "structlog.stdlib.BoundLogger"),
    ("py:class", "datetime.datetime"),
    ("py:class", "Path"),
]

nitpick_ignore_regex = [
    (r"py:class", r"(?:pathlib\.)?Path"),
    (r"py:class", r"(?:collections\.abc\.)?(?:Mapping|Iterable).*"),
    (r"py:class", r"tuple\[.*"),
    (r"py:class", r"(?:decimal\.)?Decimal"),
    (r"py:class", r"0\.0|600\.0"),
    (
        r"py:class",
        r"(?:AttemptId|TaskId|DecisionId|ReportId|GapId|EvidenceId|OperationId|"
        r"ClockPort|IdGeneratorPort|PluginHandler|JsonValue|"
        r"ProtectedRef|ProtectionDomain|RiskTier|DecisionStatus|EventEnvelope|CommandEnvelope|"
        r"SQLiteEventStore|CasProtectedStore|"
        r"CredentialRegistry|LocalAuthorityBundle)",
    ),
    (r"py:class", r"laprak\.(?:domain|ports|adapters|services|plugins).*"),
]

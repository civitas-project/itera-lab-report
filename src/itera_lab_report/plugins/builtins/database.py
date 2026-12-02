"""Built-in Database course plugin (B5, static SQL analysis & bwrap-isolated SQLite run)."""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from typing import TYPE_CHECKING

from itera_lab_report.contracts.worker import PluginManifestContract, PluginTier, ResourceLimits
from itera_lab_report.domain.ir import ComposedTemplate, TemplateLayer, compose_template_config
from itera_lab_report.domain.values import JsonValue, canonical_sha256_hex
from itera_lab_report.plugins.registry import PluginExecutionResult
from itera_lab_report.ports.isolation import SandboxExecutionSpec

if TYPE_CHECKING:
    from pathlib import Path

    from itera_lab_report.plugins.registry import PluginInvocationContext
    from itera_lab_report.ports.isolation import SandboxRunnerPort

DB_PLUGIN_ID = "itera_lab_report.course.database"
DB_MANIFEST = PluginManifestContract(
    plugin_id=DB_PLUGIN_ID,
    version="1.0.0",
    api_version="1.0.0",
    plugin_hash=canonical_sha256_hex({"plugin_id": DB_PLUGIN_ID, "version": "1.0.0"}),
    course_keys=("database",),
    tier=PluginTier.TIER_1_ISOLATED,
    requested_capabilities=("produce", "verify", "verify_sql"),
    supported_platforms=("linux-x86_64",),
    declared_tools={"sqlite3": "isolated_bwrap", "external_dbms": "manual_attestation"},
    resource_limits=ResourceLimits(max_wall_seconds=15.0, max_memory_mb=256),
)

_FORBIDDEN_SQL_RE = re.compile(r"\b(?:ATTACH\s+DATABASE|DETACH\s+DATABASE|LOAD_EXTENSION)\b", re.I)
_CREATE_TABLE_RE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z_][A-Za-z0-9_]*)",
    re.I,
)


@dataclass(frozen=True, slots=True)
class SqlVerificationResult:
    """Outcome of static SQL checks and sandboxed SQLite schema/query execution."""

    passed: bool
    table_names: tuple[str, ...]
    query_columns: tuple[str, ...]
    query_rows: tuple[tuple[str, ...], ...]
    diagnostics: tuple[str, ...]
    external_dbms_notice: str | None = None


def database_template_config(
    *,
    version: str = "1.0.0",
    course_fields: dict[str, JsonValue] | None = None,
) -> ComposedTemplate:
    """Build composed B5 ITERA template locked for Database Systems."""
    base = TemplateLayer(
        layer_name="itera-b5-base",
        version=version,
        fields={
            "paper_format": "B5",
            "page_width_mm": 176.0,
            "page_height_mm": 250.0,
            "margin_top_pt": 72.0,
            "margin_bottom_pt": 72.0,
            "margin_left_pt": 72.0,
            "margin_right_pt": 72.0,
            "max_table_width_mm": 125.0,
            "min_body_font_pt": 12.0,
            "body_font_family": "Liberation Serif",
            "line_leading_em": 0.75,
            "paragraph_spacing_em": 0.75,
            "required_sections": ("summary", "documentation", "tools", "tasks", "references"),
        },
        overridable_fields=frozenset({"course_code", "course_name", "body_font_family"}),
    )
    course = TemplateLayer(
        layer_name="database-course",
        version=version,
        fields={
            "course_key": "database",
            "course_code": "IF25-22001",
            "course_name": "Basis Data",
            **(course_fields or {}),
        },
        overridable_fields=frozenset(),
    )
    return compose_template_config(
        template_id="itera-b5-database",
        version=version,
        institution_base=base,
        course_layer=course,
    )


def analyze_sql_static(sql_script: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Inspect SQL statically for forbidden directives, table definitions, and balance."""
    diags: list[str] = []
    if _FORBIDDEN_SQL_RE.search(sql_script):
        diags.append("Forbidden ATTACH/DETACH/LOAD_EXTENSION directive detected")
    if sql_script.count("(") != sql_script.count(")"):
        diags.append("Unbalanced parentheses in SQL script")
    tables = tuple(_CREATE_TABLE_RE.findall(sql_script))
    if tables and "PRIMARY KEY" not in sql_script.upper():
        diags.append("CREATE TABLE present without an explicit PRIMARY KEY constraint")
    return tables, tuple(diags)


def verify_sql_in_sandbox(
    *,
    ddl_and_seed_sql: str,
    verification_query: str,
    sandbox: SandboxRunnerPort,
    work_dir: Path,
    require_external_dbms: str | None = None,
) -> SqlVerificationResult:
    """Execute SQL inside isolated bubblewrap Python ``:memory:`` SQLite instance."""
    combined = f"{ddl_and_seed_sql}\n{verification_query}"
    tables, static_diags = analyze_sql_static(combined)
    if any("Forbidden" in d or "Unbalanced" in d for d in static_diags):
        return SqlVerificationResult(
            passed=False,
            table_names=tables,
            query_columns=(),
            query_rows=(),
            diagnostics=static_diags,
        )

    ext_notice: str | None = None
    if require_external_dbms is not None:
        has_client = shutil.which(require_external_dbms) is not None
        if not has_client:
            ext_notice = (
                f"BLK-TOOLS-EXTERNAL: External DBMS binary {require_external_dbms!r} absent; "
                "manual execution proof required when MySQL/PostgreSQL dialect is mandatory"
            )

    runner_code = (
        "import json, sqlite3, sys\n"
        "payload = json.loads(sys.stdin.read())\n"
        "conn = sqlite3.connect(':memory:')\n"
        "conn.execute('PRAGMA foreign_keys = ON')\n"
        "conn.executescript(payload['ddl'])\n"
        "cur = conn.execute(payload['query'])\n"
        "cols = [d[0] for d in (cur.description or [])]\n"
        "rows = [[str(c) for c in row] for row in cur.fetchall()]\n"
        "print(json.dumps({'cols': cols, 'rows': rows}))\n"
    )
    payload_bytes = json.dumps({"ddl": ddl_and_seed_sql, "query": verification_query}).encode(
        "utf-8"
    )
    res = sandbox.run(
        SandboxExecutionSpec(
            command=("/usr/bin/python3", "-I", "-c", runner_code),
            work_dir=work_dir,
            limits=DB_MANIFEST.resource_limits,
            stdin_bytes=payload_bytes,
        )
    )
    if res.returncode != 0 or res.timed_out:
        err_msg = res.stderr.decode("utf-8", errors="replace").strip() or "SQL execution failed"
        return SqlVerificationResult(
            passed=False,
            table_names=tables,
            query_columns=(),
            query_rows=(),
            diagnostics=(*static_diags, err_msg),
            external_dbms_notice=ext_notice,
        )

    parsed = json.loads(res.stdout.decode("utf-8"))
    cols = tuple(str(c) for c in parsed.get("cols", []))
    rows = tuple(tuple(str(cell) for cell in r) for r in parsed.get("rows", []))
    passed = ext_notice is None and not any("Forbidden" in d for d in static_diags)
    return SqlVerificationResult(
        passed=passed,
        table_names=tables,
        query_columns=cols,
        query_rows=rows,
        diagnostics=static_diags,
        external_dbms_notice=ext_notice,
    )


def handle_db_plugin(ctx: PluginInvocationContext) -> PluginExecutionResult:
    """Verify SQL script staged inside ``ctx.input_dir`` in bubblewrap sandbox."""
    if ctx.sandbox is None:
        return PluginExecutionResult(
            plugin_id=DB_PLUGIN_ID,
            capability_name=ctx.capability_name,
            outcome="failed",
            diagnostics=("Bubblewrap sandbox runner required for database plugin",),
        )
    spec_path = ctx.input_dir / "spec.json"
    if not spec_path.is_file():
        return PluginExecutionResult(
            plugin_id=DB_PLUGIN_ID,
            capability_name=ctx.capability_name,
            outcome="failed",
            diagnostics=("Missing spec.json for database verification",),
        )
    raw = json.loads(spec_path.read_text(encoding="utf-8"))
    res = verify_sql_in_sandbox(
        ddl_and_seed_sql=str(raw.get("ddl", "")),
        verification_query=str(raw.get("query", "SELECT 1")),
        sandbox=ctx.sandbox,
        work_dir=ctx.work_dir,
        require_external_dbms=(
            str(raw["require_external_dbms"])
            if raw.get("require_external_dbms") is not None
            else None
        ),
    )
    out = json.dumps(
        {
            "passed": res.passed,
            "tables": list(res.table_names),
            "columns": list(res.query_columns),
            "rows": [list(r) for r in res.query_rows],
            "diagnostics": list(res.diagnostics),
            "external_dbms_notice": res.external_dbms_notice,
        },
        sort_keys=True,
    ).encode("utf-8")
    diags = list(res.diagnostics)
    if res.external_dbms_notice:
        diags.append(res.external_dbms_notice)
    return PluginExecutionResult(
        plugin_id=DB_PLUGIN_ID,
        capability_name=ctx.capability_name,
        outcome="verified" if res.passed else "failed",
        output_artifacts={"db_sql_report.json": out},
        diagnostics=tuple(diags),
        telemetry={"row_count": len(res.query_rows)},
    )

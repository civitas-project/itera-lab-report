"""Built-in OOP course plugin (A4, bwrap Java compiler/runner, UML SVG, root .java ZIP)."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from itera_lab_report.adapters.diagrams import PlantUmlSvgAdapter
from itera_lab_report.contracts.worker import PluginManifestContract, PluginTier, ResourceLimits
from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.ir import ComposedTemplate, TemplateLayer, compose_template_config
from itera_lab_report.domain.values import JsonValue, canonical_sha256_hex
from itera_lab_report.plugins.registry import PluginExecutionResult
from itera_lab_report.ports.isolation import SandboxExecutionSpec

if TYPE_CHECKING:
    from collections.abc import Mapping

    from itera_lab_report.plugins.registry import PluginInvocationContext
    from itera_lab_report.ports.isolation import SandboxRunnerPort
    from itera_lab_report.ports.pipeline import PackagedSubmissionResult, SubmissionPackagerPort

OOP_PLUGIN_ID = "itera_lab_report.course.object_oriented_programming"
OOP_MANIFEST = PluginManifestContract(
    plugin_id=OOP_PLUGIN_ID,
    version="1.0.0",
    api_version="1.0.0",
    plugin_hash=canonical_sha256_hex({"plugin_id": OOP_PLUGIN_ID, "version": "1.0.0"}),
    course_keys=("object-oriented-programming",),
    tier=PluginTier.TIER_1_ISOLATED,
    requested_capabilities=("produce", "verify", "compile_run_java", "render_uml_svg"),
    supported_platforms=("linux-x86_64",),
    declared_tools={"javac": "isolated_bwrap", "java": "isolated_bwrap", "uml": "offline_svg"},
    resource_limits=ResourceLimits(
        max_wall_seconds=25.0,
        max_memory_mb=1024,
        enforce_address_space=False,
    ),
)


@dataclass(frozen=True, slots=True)
class JavaExecutionResult:
    """Empirical output of isolated ``javac`` compilation and ``java`` execution."""

    compiled: bool
    executed: bool
    returncode: int
    stdout: str
    stderr: str
    class_files: tuple[str, ...]
    diagnostics: tuple[str, ...]


def oop_template_config(
    *,
    version: str = "1.0.0",
    course_fields: dict[str, JsonValue] | None = None,
) -> ComposedTemplate:
    """Build composed ISO A4 template locked for Object-Oriented Programming."""
    base = TemplateLayer(
        layer_name="itera-a4-base",
        version=version,
        fields={
            "paper_format": "A4",
            "page_width_mm": 210.0,
            "page_height_mm": 297.0,
            "margin_top_pt": 72.89,
            "margin_bottom_pt": 72.0,
            "margin_left_pt": 72.0,
            "margin_right_pt": 72.0,
            "max_table_width_mm": 155.0,
            "min_body_font_pt": 12.0,
            "body_font_family": "Liberation Serif",
            "line_leading_em": 0.66,
            "paragraph_spacing_em": 0.66,
            "required_sections": ("summary", "documentation", "tools", "tasks", "references"),
        },
        overridable_fields=frozenset({"course_code", "course_name", "body_font_family"}),
    )
    course = TemplateLayer(
        layer_name="oop-course",
        version=version,
        fields={
            "course_key": "object-oriented-programming",
            "course_code": "IF25-21007",
            "course_name": "Pemrograman Berorientasi Objek",
            **(course_fields or {}),
        },
        overridable_fields=frozenset(),
    )
    return compose_template_config(
        template_id="itera-a4-oop",
        version=version,
        institution_base=base,
        course_layer=course,
    )


def _resolve_jdk_home() -> Path:
    javac_bin = shutil.which("javac")
    if javac_bin is None:
        raise DomainError("TOOL_MISSING", "Java compiler 'javac' not found on host")
    resolved = Path(javac_bin).resolve()
    jdk_home = resolved.parent.parent
    if not (jdk_home / "bin" / "java").is_file():
        raise DomainError("TOOL_MISSING", f"JDK bin/java missing under {jdk_home}")
    return jdk_home


def _validate_java_filename(name: str) -> str:
    p = Path(name)
    if p.is_absolute() or len(p.parts) != 1 or not name.endswith(".java") or ".." in name:
        raise DomainError(
            "SECURITY_ERROR",
            f"OOP source filename must be a flat root *.java file (got {name!r})",
        )
    return name


def compile_and_run_java_in_sandbox(
    sources: Mapping[str, str],
    main_class: str,
    *,
    sandbox: SandboxRunnerPort,
    work_dir: Path,
    limits: ResourceLimits | None = None,
) -> JavaExecutionResult:
    """Compile and run Java files inside bubblewrap mounting JDK strictly read-only."""
    if not sources:
        raise DomainError("VALIDATION_ERROR", "At least one .java source file is required")
    if not main_class or not all(ch.isalnum() or ch in "._$" for ch in main_class):
        raise DomainError("VALIDATION_ERROR", f"Invalid main_class identifier: {main_class!r}")

    jdk_home = _resolve_jdk_home()
    work_dir.mkdir(parents=True, exist_ok=True)
    src_names: list[str] = []
    for raw_name, code in sorted(sources.items()):
        clean_name = _validate_java_filename(raw_name)
        (work_dir / clean_name).write_text(code, encoding="utf-8")
        src_names.append(f"/work/{clean_name}")

    active_limits = limits or OOP_MANIFEST.resource_limits
    compile_res = sandbox.run(
        SandboxExecutionSpec(
            command=("/opt/jdk/bin/javac", "-d", "/work", *src_names),
            work_dir=work_dir,
            ro_binds=((jdk_home, "/opt/jdk"),),
            limits=active_limits,
            env_overrides={"PATH": "/opt/jdk/bin:/usr/bin:/bin"},
        )
    )
    if compile_res.returncode != 0 or compile_res.timed_out:
        err = compile_res.stderr.decode("utf-8", errors="replace").strip()
        return JavaExecutionResult(
            compiled=False,
            executed=False,
            returncode=compile_res.returncode,
            stdout=compile_res.stdout.decode("utf-8", errors="replace"),
            stderr=err,
            class_files=(),
            diagnostics=(f"javac failed (rc={compile_res.returncode}): {err}",),
        )

    class_files = tuple(sorted(p.name for p in work_dir.glob("*.class")))
    run_res = sandbox.run(
        SandboxExecutionSpec(
            command=("/opt/jdk/bin/java", "-Xmx256m", "-cp", "/work", main_class),
            work_dir=work_dir,
            ro_binds=((jdk_home, "/opt/jdk"),),
            limits=active_limits,
            env_overrides={"PATH": "/opt/jdk/bin:/usr/bin:/bin"},
        )
    )
    stdout_str = run_res.stdout.decode("utf-8", errors="replace")
    stderr_str = run_res.stderr.decode("utf-8", errors="replace")
    diags = (
        () if run_res.returncode == 0 else (f"java exited with {run_res.returncode}: {stderr_str}",)
    )
    return JavaExecutionResult(
        compiled=True,
        executed=(run_res.returncode == 0 and not run_res.timed_out),
        returncode=run_res.returncode,
        stdout=stdout_str,
        stderr=stderr_str,
        class_files=class_files,
        diagnostics=diags,
    )


def package_oop_submission(
    packager: SubmissionPackagerPort,
    *,
    pdf_path: Path,
    output_zip: Path,
    pdf_archive_name: str,
    java_sources: Mapping[str, bytes],
) -> PackagedSubmissionResult:
    """Package OOP submission PDF alongside root-level ``.java`` source files only."""
    clean_java: dict[str, bytes] = {}
    for name, raw in sorted(java_sources.items()):
        clean_name = _validate_java_filename(name)
        clean_java[clean_name] = raw
    return packager.package(
        pdf_path=pdf_path,
        output_zip=output_zip,
        pdf_archive_name=pdf_archive_name,
        extra_root_files=clean_java,
    )


def handle_oop_plugin(ctx: PluginInvocationContext) -> PluginExecutionResult:
    """Handle Java compile+run and/or offline UML SVG rendering inside isolated workspace."""
    if ctx.sandbox is None:
        return PluginExecutionResult(
            plugin_id=OOP_PLUGIN_ID,
            capability_name=ctx.capability_name,
            outcome="failed",
            diagnostics=("Bubblewrap sandbox runner required for OOP plugin",),
        )
    spec_path = ctx.input_dir / "spec.json"
    if not spec_path.is_file():
        return PluginExecutionResult(
            plugin_id=OOP_PLUGIN_ID,
            capability_name=ctx.capability_name,
            outcome="failed",
            diagnostics=("Missing spec.json for OOP verification",),
        )
    raw = json.loads(spec_path.read_text(encoding="utf-8"))
    artifacts: dict[str, bytes] = {}
    diags: list[str] = []
    ok = True

    has_puml = "puml" in raw and isinstance(raw["puml"], str) and bool(raw["puml"].strip())
    has_sources_key = "sources" in raw
    if has_sources_key and (not isinstance(raw["sources"], dict) or not raw["sources"]):
        return PluginExecutionResult(
            plugin_id=OOP_PLUGIN_ID,
            capability_name=ctx.capability_name,
            outcome="failed",
            diagnostics=(
                "Empty OOP execution specification: 'sources' must be a non-empty mapping",
            ),
        )
    if not has_puml and not has_sources_key:
        return PluginExecutionResult(
            plugin_id=OOP_PLUGIN_ID,
            capability_name=ctx.capability_name,
            outcome="failed",
            diagnostics=(
                "Empty OOP execution specification: "
                "at least one of 'puml' or 'sources' is required",
            ),
        )

    if has_puml:
        uml_res = PlantUmlSvgAdapter().render_svg(raw["puml"])
        artifacts["diagram.svg"] = uml_res.svg_bytes

    if has_sources_key:
        sources_map: dict[str, str] = {str(k): str(v) for k, v in raw["sources"].items()}
        main_cls = str(raw.get("main_class", "Main"))
        jres = compile_and_run_java_in_sandbox(
            sources_map,
            main_cls,
            sandbox=ctx.sandbox,
            work_dir=ctx.work_dir,
            limits=ctx.limits,
        )
        artifacts["java_run.json"] = json.dumps(
            {
                "compiled": jres.compiled,
                "executed": jres.executed,
                "returncode": jres.returncode,
                "stdout": jres.stdout,
                "stderr": jres.stderr,
                "class_files": list(jres.class_files),
            },
            sort_keys=True,
        ).encode("utf-8")
        if not jres.executed:
            ok = False
            diags.extend(jres.diagnostics)

    return PluginExecutionResult(
        plugin_id=OOP_PLUGIN_ID,
        capability_name=ctx.capability_name,
        outcome="verified" if ok else "failed",
        output_artifacts=artifacts,
        diagnostics=tuple(diags),
    )

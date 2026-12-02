"""Threat-model negative security tests across DB, logs, CAS, ZIP, and transports (M6)."""

from __future__ import annotations

import json
import sqlite3
from typing import TYPE_CHECKING

import pytest

from itera_lab_report.adapters.diagrams import PlantUmlSvgAdapter
from itera_lab_report.adapters.packaging import DeterministicZipPackager
from itera_lab_report.adapters.persistence import CasProtectedStore, SQLiteEventStore
from itera_lab_report.application.authority_service import AuthorityService
from itera_lab_report.contracts import CommandRequest, ResultStatus
from itera_lab_report.domain import AcademicPolicyStatus, CommandKind, DomainError, ProtectionDomain
from itera_lab_report.infrastructure.clock import ManualClock, UuidIdGenerator
from itera_lab_report.infrastructure.observability import correlated_span, get_logger

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.conformance
def test_threat_model_no_plaintext_secrets_or_nim_in_sqlite_events_or_logs(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db_path = tmp_path / "sec.sqlite3"
    cas = CasProtectedStore(tmp_path / "cas", db_path)
    store = SQLiteEventStore(db_path, cas_store=cas)
    svc = AuthorityService(store, cas, ManualClock(), UuidIdGenerator())

    sensitive_nim = "123140999"
    sensitive_name = "Mahasiswa_Rahasia_Fixture"
    sensitive_tok = "itera_lab_report_tok_DO_NOT_LOG_OR_PERSIST"

    # Direct PII fields inside event payloads must reject fail-closed.
    for bad_key, bad_val in [
        ("nim", sensitive_nim),
        ("student_name", sensitive_name),
        ("token", sensitive_tok),
        ("secret", "s3cr3t"),
        ("password", "hunter2"),
    ]:
        res = svc.submit_command(
            CommandRequest(
                command_id=f"cmd_leak_{bad_key}",
                correlation_id="corr_sec",
                scope_ref="ws/ws1",
                expected_revisions={},
                command_kind=CommandKind.CREATE_WORKSPACE,
                payload={
                    "workspace_id": "ws1",
                    "owner_actor": "human_1",
                    "grant_expires_at_utc": "2030-01-01T00:00:00+00:00",
                    "active_profile_id": "linux-x86_64",
                    bad_key: bad_val,
                },
            ),
            authenticated_actor_ref="human_1",
        )
        assert res.status == ResultStatus.REJECTED
        assert res.diagnostics[0].code == "PROTECTED_PAYLOAD_REQUIRED"

    # Valid flow stores PII solely inside CAS domain=sensitive & emits opaque ref in events
    pii_blob = svc.stage_protected_bytes(
        json.dumps({"name": sensitive_name, "nim": sensitive_nim}).encode("utf-8"),
        domain=ProtectionDomain.SENSITIVE,
        content_type="application/json",
    )
    assert (
        svc.submit_command(
            CommandRequest(
                command_id="cmd_ws_ok",
                correlation_id="corr_sec",
                scope_ref="ws/ws1",
                expected_revisions={},
                command_kind=CommandKind.CREATE_WORKSPACE,
                payload={
                    "workspace_id": "ws1",
                    "owner_actor": "human_1",
                    "grant_expires_at_utc": "2030-01-01T00:00:00+00:00",
                    "active_profile_id": "linux-x86_64",
                },
            ),
            authenticated_actor_ref="human_1",
        ).status
        == ResultStatus.ACCEPTED
    )

    log = get_logger("itera_lab_report.security.audit")
    with correlated_span("sec.audit", correlation_id="corr_sec", actor_ref="human_1"):
        log.info(
            "audit.check",
            token=sensitive_tok,
            nim=sensitive_nim,
            student_name=sensitive_name,
            ref_id=pii_blob.protected_ref.ref_id,
        )

    captured = capsys.readouterr()
    assert sensitive_nim not in captured.err
    assert sensitive_name not in captured.err
    assert sensitive_tok not in captured.err

    # Inspect raw SQLite bytes / JSON tables directly to prove zero leakage into DB
    conn = sqlite3.connect(db_path)
    raw_rows = str(conn.execute("SELECT payload_json FROM events").fetchall())
    conn.close()
    assert sensitive_nim not in raw_rows
    assert sensitive_name not in raw_rows
    assert sensitive_tok not in raw_rows


@pytest.mark.conformance
def test_threat_model_zip_traversal_private_patterns_and_plantuml_include_blocked(
    tmp_path: Path,
) -> None:
    pdf_stub = tmp_path / "dummy.pdf"
    pdf_stub.write_bytes(b"%PDF-1.4\n%test\n")
    packager = DeterministicZipPackager()

    for bad_path in ("../escape.txt", "/etc/passwd", "sub\\win.txt"):
        with pytest.raises(DomainError) as trav_exc:
            packager.package(
                pdf_path=pdf_stub,
                output_zip=tmp_path / "bad_trav.zip",
                pdf_archive_name="ok.pdf",
                extra_root_files={bad_path: b"x"},
            )
        assert trav_exc.value.code == "SECURITY_ERROR"

    for leaked_name in (
        "assurance/ledger.md",
        ".itera-lab-report/state.json",
        "materials/module.pdf",
        "x.sqlite3",
    ):
        with pytest.raises(DomainError) as leak_exc:
            packager.package(
                pdf_path=pdf_stub,
                output_zip=tmp_path / "bad_leak.zip",
                pdf_archive_name="ok.pdf",
                extra_root_files={leaked_name: b"x"},
            )
        assert leak_exc.value.code == "SECURITY_ERROR"

    uml = PlantUmlSvgAdapter()
    with pytest.raises(DomainError) as puml_exc:
        uml.render_svg("@startuml\n!pragma graphviz_dot jdot\nclass A\n@enduml")
    assert puml_exc.value.code == "SECURITY_ERROR"
    _ = AcademicPolicyStatus

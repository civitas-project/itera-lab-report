"""Security, isolation, capability broker, and bind policy conformance tests (M3)."""

from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from fastapi.testclient import TestClient

from itera_lab_report.adapters.persistence import CasProtectedStore, SQLiteEventStore
from itera_lab_report.adapters.transport import CredentialRegistry, validate_bind_security
from itera_lab_report.adapters.transport.authority_http import create_authority_fastapi_app
from itera_lab_report.application.authority_service import AuthorityService
from itera_lab_report.contracts import CommandRequest, ResultStatus
from itera_lab_report.contracts.worker import PluginManifestContract, PluginTier, ResourceLimits
from itera_lab_report.domain import (
    ActorRole,
    CapabilityOperation,
    CommandKind,
    DomainError,
    ProtectionDomain,
    RiskTier,
    canonical_sha256_hex,
)
from itera_lab_report.infrastructure.clock import ManualClock, UuidIdGenerator
from itera_lab_report.plugins import (
    BubblewrapSandboxRunner,
    PluginExecutionResult,
    PluginRegistry,
    validate_sandbox_prereqs,
)
from itera_lab_report.ports.isolation import SandboxExecutionSpec
from itera_lab_report.services.authority import AuthorityRuntime

if TYPE_CHECKING:
    from itera_lab_report.plugins import PluginInvocationContext


def _make_runtime(tmp_path: Path) -> tuple[AuthorityRuntime, str, str]:
    db_path = tmp_path / "events.sqlite3"
    cas = CasProtectedStore(tmp_path / "cas", db_path)
    store = SQLiteEventStore(db_path, cas_store=cas)
    clock = ManualClock()
    id_gen = UuidIdGenerator()
    svc = AuthorityService(store, cas, clock, id_gen)
    creds = CredentialRegistry()
    human_tok = creds.issue_ephemeral_token(actor_ref="human_1", role=ActorRole.HUMAN_OPERATOR)
    worker_tok = creds.issue_ephemeral_token(actor_ref="worker_1", role=ActorRole.WORKER_NODE)
    runtime = AuthorityRuntime(service=svc, clock=clock, id_gen=id_gen, credentials=creds)
    assert (
        runtime.submit_command(
            CommandRequest(
                command_id="c_ws",
                correlation_id="corr_s",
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
    assert (
        runtime.submit_command(
            CommandRequest(
                command_id="c_gw",
                correlation_id="corr_s",
                scope_ref="ws/ws1",
                expected_revisions={"grants:ws1": 1},
                command_kind=CommandKind.ISSUE_GRANT,
                payload={
                    "workspace_id": "ws1",
                    "grant_id": "gw1",
                    "target_actor_ref": "worker_1",
                    "role": ActorRole.WORKER_NODE.value,
                    "scope_ref": "ws/ws1",
                    "ops": [CapabilityOperation.TASK_EXECUTE.value],
                    "max_risk": RiskTier.LOW.value,
                    "expires_at_utc": "2030-01-01T00:00:00+00:00",
                },
            ),
            authenticated_actor_ref="human_1",
        ).status
        == ResultStatus.ACCEPTED
    )
    return runtime, human_tok, worker_tok


@pytest.mark.conformance
def test_non_loopback_bind_without_tls_rejected_and_confused_deputy_blocked(tmp_path: Path) -> None:
    # Remote bind without TLS MUST fail closed
    with pytest.raises(DomainError) as sec_exc:
        validate_bind_security("0.0.0.0", tls_certfile=None, tls_keyfile=None)  # noqa: S104
    assert sec_exc.value.code == "SECURITY_ERROR"

    with pytest.raises(DomainError) as remote_exc:
        validate_bind_security("192.0.2.55", tls_certfile=None, tls_keyfile=None)
    assert remote_exc.value.code == "SECURITY_ERROR"

    runtime, human_tok, worker_tok = _make_runtime(tmp_path)
    secret_blob = runtime.stage_protected_bytes(
        b"SECRET_NIM=123456789",
        domain=ProtectionDomain.SENSITIVE.value,
        content_type="text/plain",
    )
    app = create_authority_fastapi_app(runtime)
    with TestClient(app) as raw_cli:
        # Missing auth -> 401
        assert raw_cli.get("/v1/health").status_code == 401

        # Confused-deputy: worker cannot read unrelated sensitive blob -> 403
        unauth_blob = raw_cli.get(
            f"/v1/blobs/sensitive/{secret_blob.protected_ref.ref_id}",
            headers={"Authorization": f"Bearer {worker_tok}"},
        )
        assert unauth_blob.status_code == 403

        # Client cannot inject forged actor_ref into CommandRequest (extra field rejected -> 422)
        forged = raw_cli.post(
            "/v1/commands",
            headers={"Authorization": f"Bearer {worker_tok}"},
            json={
                "command_id": "cmd_forge",
                "correlation_id": "corr_f",
                "scope_ref": "ws/ws1",
                "expected_revisions": {},
                "command_kind": "CreateWorkspace",
                "actor_ref": "human_1",
                "payload": {},
            },
        )
        assert forged.status_code == 422

        # Scoped authorization: a merely-staged blob (not yet referenced by
        # any report) is not readable over the transport by anyone — the
        # owning report must reference it first (see remediation A3 test).
        auth_blob = raw_cli.get(
            f"/v1/blobs/sensitive/{secret_blob.protected_ref.ref_id}",
            headers={"Authorization": f"Bearer {human_tok}"},
        )
        assert auth_blob.status_code == 403


@pytest.mark.conformance
def test_bubblewrap_isolation_blocks_host_paths_env_secrets_network_and_runaways(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host_secret = tmp_path / "host_secret.txt"
    host_secret.write_text("TOP_SECRET_CREDENTIAL", encoding="utf-8")
    work_dir = tmp_path / "bwrap_work"
    runner = BubblewrapSandboxRunner()

    # Verify host files, environment variables, and outbound network stay unreachable.
    attack_script = (
        "import os, pathlib, socket\n"
        f"secret_exists = pathlib.Path({str(host_secret)!r}).exists()\n"
        "has_token = 'ITERA_LAB_REPORT_SECRET' in os.environ\n"
        "net_blocked = False\n"
        "try:\n"
        "    s = socket.create_connection(('192.0.2.1', 80), timeout=0.5)\n"
        "    s.close()\n"
        "except OSError:\n"
        "    net_blocked = True\n"
        "assert not secret_exists, 'Host secret visible inside sandbox!'\n"
        "assert not has_token, 'Host env leaked inside sandbox!'\n"
        "assert net_blocked, 'Network socket unexpectedly succeeded!'\n"
        "print('CONFINEMENT_VERIFIED')\n"
    )
    monkeypatch.setenv("ITERA_LAB_REPORT_SECRET", "must-not-leak")
    res = runner.run(
        SandboxExecutionSpec(
            command=("/usr/bin/python3", "-I", "-c", attack_script),
            work_dir=work_dir,
            limits=ResourceLimits(max_wall_seconds=5.0, max_memory_mb=256),
        )
    )
    assert res.returncode == 0, res.stderr.decode()
    assert b"CONFINEMENT_VERIFIED" in res.stdout

    # Verify memory bomb exceeding prlimit address-space cap fails cleanly.
    mem_res = runner.run(
        SandboxExecutionSpec(
            command=(
                "/usr/bin/python3",
                "-I",
                "-c",
                "buf = bytearray(450 * 1024 * 1024); print(len(buf))",
            ),
            work_dir=work_dir,
            limits=ResourceLimits(max_wall_seconds=5.0, max_memory_mb=128),
        )
    )
    assert mem_res.returncode != 0

    # Verify CPU infinite loop stops at the configured wall timeout.
    timeout_res = runner.run(
        SandboxExecutionSpec(
            command=("/usr/bin/python3", "-I", "-c", "while True: pass"),
            work_dir=work_dir,
            limits=ResourceLimits(max_wall_seconds=1.2, max_memory_mb=256),
        )
    )
    assert timeout_res.timed_out is True


@pytest.mark.conformance
def test_sandbox_fails_closed_when_non_linux_or_bwrap_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    with pytest.raises(DomainError) as exc_os:
        validate_sandbox_prereqs()
    assert exc_os.value.code == "POLICY_BLOCKER"

    monkeypatch.setattr(sys, "platform", "linux")

    def _missing_which(_cmd: str) -> None:
        return None

    monkeypatch.setattr("shutil.which", _missing_which)
    with pytest.raises(DomainError) as exc_bin:
        validate_sandbox_prereqs()
    assert exc_bin.value.code == "TOOL_MISSING"


@pytest.mark.conformance
def test_plugin_registry_version_hash_traversal_capability_and_revocation(tmp_path: Path) -> None:
    reg = PluginRegistry(host_platform="linux-x86_64")

    def _noop(ctx: PluginInvocationContext) -> PluginExecutionResult:
        _ = ctx
        return PluginExecutionResult(plugin_id="p1", capability_name="produce", outcome="verified")

    # Incompatible API version rejected
    bad_api = PluginManifestContract(
        plugin_id="p_bad_api",
        version="1.0.0",
        api_version="2.0.0",
        plugin_hash=canonical_sha256_hex({"p": 1}),
        course_keys=("database",),
        tier=PluginTier.TIER_0_NATIVE,
        requested_capabilities=("produce",),
    )
    with pytest.raises(DomainError) as api_exc:
        reg.register(bad_api, _noop)
    assert api_exc.value.code == "PLUGIN_INCOMPATIBLE"

    # Hash mismatch rejected
    good_manifest = PluginManifestContract(
        plugin_id="p1",
        version="1.0.0",
        api_version="1.0.0",
        plugin_hash=canonical_sha256_hex({"p": "real"}),
        course_keys=("database",),
        tier=PluginTier.TIER_0_NATIVE,
        requested_capabilities=("produce",),
    )
    with pytest.raises(DomainError) as hash_exc:
        reg.register(good_manifest, _noop, expected_hash="wrong_digest_1234567890")
    assert hash_exc.value.code == "SECURITY_ERROR"

    reg.register(good_manifest, _noop, expected_hash=good_manifest.plugin_hash)

    # Path traversal in staged inputs rejected
    with pytest.raises(DomainError) as trav_exc:
        reg.invoke(
            "p1",
            "produce",
            attempt_id="a1",
            operation_id="o1",
            granted_capabilities=frozenset({"produce"}),
            input_bytes={"../pwned.txt": b"x"},
            attempt_root=tmp_path / "att_trav",
        )
    assert trav_exc.value.code == "SECURITY_ERROR"

    # Revocation immediately blocks further use
    reg.revoke("p1", reason="CVE-test-revocation")
    with pytest.raises(DomainError) as rev_exc:
        reg.invoke(
            "p1",
            "produce",
            attempt_id="a2",
            operation_id="o1",
            granted_capabilities=frozenset({"produce"}),
            input_bytes={},
            attempt_root=tmp_path / "att_rev",
        )
    assert rev_exc.value.code == "POLICY_BLOCKER"


@pytest.mark.contract
def test_worker_and_plugins_never_import_sqlite_or_persistence_adapters() -> None:
    root = Path(__file__).resolve().parents[2] / "src" / "itera_lab_report"
    targets = [
        *(root / "services" / "worker").rglob("*.py"),
        *(root / "plugins").rglob("*.py"),
    ]
    assert targets
    for path in targets:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert "sqlite" not in alias.name
                    assert not alias.name.startswith("itera_lab_report.adapters.persistence")
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                assert "sqlite" not in node.module
                assert not node.module.startswith("itera_lab_report.adapters.persistence")


@pytest.mark.conformance
def test_credential_registry_short_token_rejected_and_revocation_works() -> None:
    creds = CredentialRegistry()
    with pytest.raises(DomainError) as short_exc:
        creds.register_token(token="short", actor_ref="w1", role=ActorRole.WORKER_NODE)
    assert short_exc.value.code == "SECURITY_ERROR"

    tok = creds.issue_ephemeral_token(actor_ref="w_ephem", role=ActorRole.WORKER_NODE)
    assert creds.authenticate_bearer(f"Bearer {tok}").actor_ref == "w_ephem"
    assert creds.revoke_actor("w_ephem") == 1
    with pytest.raises(DomainError) as rev_exc:
        creds.authenticate_bearer(f"Bearer {tok}")
    assert rev_exc.value.code == "UNAUTHORIZED"

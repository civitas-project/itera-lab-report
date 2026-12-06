"""Infrastructure wiring factory separating outer interfaces from adapters/SQLite."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import keyring
from platformdirs import user_data_dir

from itera_lab_report.adapters.packaging import DeterministicZipPackager
from itera_lab_report.adapters.pdf import PdfPlumberPyPdfiumIngestor
from itera_lab_report.adapters.persistence import (
    BackupManifest,
    CasProtectedStore,
    RestoreResult,
    SQLiteEventStore,
    create_consistent_backup,
    restore_backup_with_erasure_barrier,
)
from itera_lab_report.adapters.rendering import TypstRendererAdapter
from itera_lab_report.adapters.transport import (
    AuthorityClientConfig,
    CredentialRegistry,
    HttpAuthorityClient,
    validate_bind_security,
)
from itera_lab_report.application.authority_service import AuthorityService
from itera_lab_report.domain.values import ActorRole
from itera_lab_report.infrastructure.clock import SystemClock, UuidIdGenerator
from itera_lab_report.plugins import BubblewrapSandboxRunner, PluginRegistry
from itera_lab_report.plugins.builtins import register_builtin_plugins
from itera_lab_report.services.authority import AuthorityRuntime
from itera_lab_report.verification import PdfSvgDocumentVerifier

if TYPE_CHECKING:
    from collections.abc import Mapping

    from itera_lab_report.adapters.transport.server import UvicornAuthorityServer
    from itera_lab_report.ports.clock import ClockPort, IdGeneratorPort
    from itera_lab_report.ports.pipeline import (
        DocumentVerifierPort,
        PdfIngestorPort,
        SubmissionPackagerPort,
        TypstRendererPort,
    )
    from itera_lab_report.ports.transport import AuthorityTransportPort


def default_data_dir() -> Path:
    """Resolve XDG/OS-appropriate default ITERA Lab Report state directory."""
    env_dir = os.environ.get("ITERA_LAB_REPORT_DATA_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return Path(user_data_dir("itera-lab-report")).resolve()


@dataclass(frozen=True, slots=True)
class LocalAuthorityBundle:
    """Self-contained local single-authority runtime with stores and adapters."""

    data_dir: Path
    db_path: Path
    cas_root: Path
    service: AuthorityService
    runtime: AuthorityRuntime
    event_store: SQLiteEventStore
    cas_store: CasProtectedStore
    clock: ClockPort
    id_gen: IdGeneratorPort
    pdf_ingestor: PdfIngestorPort
    typst_renderer: TypstRendererPort
    doc_verifier: DocumentVerifierPort
    zip_packager: SubmissionPackagerPort
    plugins: PluginRegistry


def open_local_authority(
    data_dir: Path | None = None,
    *,
    supervisor_actor_ref: str = "human_operator",
) -> LocalAuthorityBundle:
    """Open or initialize SQLite event store, CAS, and single-authority runtime."""
    root = (data_dir or default_data_dir()).resolve()
    root.mkdir(parents=True, exist_ok=True)
    db_path = root / "authority.sqlite3"
    cas_root = root / "cas"

    cas = CasProtectedStore(cas_root, db_path)
    store = SQLiteEventStore(db_path, cas_store=cas)
    clock = SystemClock()
    id_gen = UuidIdGenerator()
    svc = AuthorityService(store, cas, clock, id_gen)
    creds = CredentialRegistry()
    runtime = AuthorityRuntime(
        service=svc,
        clock=clock,
        id_gen=id_gen,
        credentials=creds,
        supervisor_actor_ref=supervisor_actor_ref,
    )
    plugins = PluginRegistry()
    register_builtin_plugins(plugins)
    # Crash recovery for unified erasure: complete any CAS deletion whose
    # erasure event committed before a crash (idempotent, fail-safe).
    svc.reconcile_erasure_barriers()
    return LocalAuthorityBundle(
        data_dir=root,
        db_path=db_path,
        cas_root=cas_root,
        service=svc,
        runtime=runtime,
        event_store=store,
        cas_store=cas,
        clock=clock,
        id_gen=id_gen,
        pdf_ingestor=PdfPlumberPyPdfiumIngestor(),
        typst_renderer=TypstRendererAdapter(),
        doc_verifier=PdfSvgDocumentVerifier(),
        zip_packager=DeterministicZipPackager(),
        plugins=plugins,
    )


def create_remote_transport(*, base_url: str, bearer_token: str) -> AuthorityTransportPort:
    """Construct authenticated HTTPX transport client for remote Authority."""
    return HttpAuthorityClient(AuthorityClientConfig(base_url=base_url, bearer_token=bearer_token))


def ensure_bind_security(
    host: str,
    *,
    tls_certfile: Path | None = None,
    tls_keyfile: Path | None = None,
) -> None:
    """Validate network bind security via transport policy."""
    validate_bind_security(host, tls_certfile=tls_certfile, tls_keyfile=tls_keyfile)


def start_authority_http_server(
    runtime: AuthorityRuntime,
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    tls_certfile: Path | None = None,
    tls_keyfile: Path | None = None,
) -> UvicornAuthorityServer:
    """Start fail-closed authenticated Authority Uvicorn server."""
    from itera_lab_report.adapters.transport.server import UvicornAuthorityServer

    validate_bind_security(host, tls_certfile=tls_certfile, tls_keyfile=tls_keyfile)
    srv = UvicornAuthorityServer(
        runtime,
        host=host,
        port=port,
        tls_certfile=tls_certfile,
        tls_keyfile=tls_keyfile,
    )
    srv.start()
    return srv


def save_runtime_connection_descriptor(
    data_dir: Path,
    *,
    base_url: str,
    pid: int,
    token: str,
) -> Path:
    """Write restricted 0600 connection metadata without persisting tokens in events or logs."""
    runtime_file = data_dir / "service.runtime.json"
    token_file = data_dir / "service.token"
    token_file.write_text(token, encoding="utf-8")
    os.chmod(token_file, 0o600)
    payload = {
        "pid": pid,
        "base_url": base_url,
        "token_file": str(token_file),
        "keyring_backend": type(keyring.get_keyring()).__name__,
    }
    runtime_file.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    os.chmod(runtime_file, 0o600)
    return runtime_file


def read_runtime_connection_descriptor(data_dir: Path) -> Mapping[str, object] | None:
    """Read local Authority daemon metadata if present."""
    runtime_file = data_dir / "service.runtime.json"
    if not runtime_file.is_file():
        return None
    raw = json.loads(runtime_file.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return None
    return {str(k): v for k, v in raw.items()}


def create_sandbox_runner() -> BubblewrapSandboxRunner:
    """Create fail-closed bubblewrap sandbox runner."""
    return BubblewrapSandboxRunner()


def issue_service_tokens(
    runtime: AuthorityRuntime,
    *,
    operator_actor: str = "human_operator",
    worker_actor: str = "worker_node_1",
    agent_actor: str = "mcp_external_agent",
) -> dict[str, str]:
    """Mint cryptographically random session tokens bound to server roles."""
    return {
        "operator": runtime.credentials.issue_ephemeral_token(
            actor_ref=operator_actor, role=ActorRole.HUMAN_OPERATOR
        ),
        "worker": runtime.credentials.issue_ephemeral_token(
            actor_ref=worker_actor, role=ActorRole.WORKER_NODE
        ),
        "external_agent": runtime.credentials.issue_ephemeral_token(
            actor_ref=agent_actor, role=ActorRole.EXTERNAL_AGENT
        ),
    }


def backup_authority(data_dir: Path, backup_dir: Path) -> BackupManifest:
    """Create consistent online SQLite + CAS backup preserving erasure barriers."""
    root = data_dir.resolve()
    return create_consistent_backup(
        db_path=root / "authority.sqlite3",
        cas_root=root / "cas",
        backup_dir=backup_dir.resolve(),
        now_utc=SystemClock().now_utc_iso(),
    )


def restore_authority(
    backup_dir: Path,
    data_dir: Path,
    *,
    trusted_erasure_horizon_path: Path | None = None,
    fresh_target_erasure_ack: bool = False,
) -> RestoreResult:
    """Verify backup digests and restore state enforcing pre-existing erasure barriers."""
    root = data_dir.resolve()
    return restore_backup_with_erasure_barrier(
        backup_dir=backup_dir.resolve(),
        target_db_path=root / "authority.sqlite3",
        target_cas_root=root / "cas",
        now_utc=SystemClock().now_utc_iso(),
        trusted_erasure_horizon_path=trusted_erasure_horizon_path,
        fresh_target_erasure_ack=fresh_target_erasure_ack,
    )

"""FastAPI HTTP transport adapter for single-authority remote & local IPC."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse

from itera_lab_report.contracts import CommandRequest, ResultStatus
from itera_lab_report.contracts.worker import (
    ClaimLeaseRequest,
    LeaseHeartbeatRequest,
    StageBlobResponse,
    SubmitAttemptOutcomeRequest,
)
from itera_lab_report.domain.errors import DomainError

if TYPE_CHECKING:
    from itera_lab_report.adapters.transport.auth import CredentialEntry
    from itera_lab_report.services.authority.app import AuthorityRuntime


_MAX_STAGE_BODY_BYTES = 128 * 1024 * 1024  # mirrors CAS blob cap


async def read_bounded_body(request: Request, *, limit: int) -> bytes:
    """Stream a request body with a hard byte cap enforced while reading."""
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise DomainError(
                "PAYLOAD_TOO_LARGE",
                f"Request body exceeds {limit} byte streaming cap",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _http_status_for_result(res_status: ResultStatus) -> int:
    if res_status == ResultStatus.ACCEPTED:
        return status.HTTP_200_OK
    if res_status == ResultStatus.CONFLICT:
        return status.HTTP_409_CONFLICT
    if res_status == ResultStatus.BLOCKED:
        return status.HTTP_403_FORBIDDEN
    if res_status == ResultStatus.REJECTED:
        return status.HTTP_422_UNPROCESSABLE_CONTENT
    if res_status == ResultStatus.UNKNOWN:
        return status.HTTP_202_ACCEPTED
    return status.HTTP_500_INTERNAL_SERVER_ERROR


def create_authority_fastapi_app(runtime: AuthorityRuntime) -> FastAPI:
    """Create FastAPI application enforcing fail-closed bearer authentication."""
    app = FastAPI(
        title="ITERA Lab Report Authority API",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
    )

    def require_actor(
        authorization: str | None = Header(default=None),
    ) -> CredentialEntry:
        try:
            return runtime.authenticate_bearer(authorization)
        except DomainError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"code": exc.code, "reason": exc.message},
            ) from exc

    actor_dep = Depends(require_actor)

    @app.get("/v1/health")
    def health(actor: CredentialEntry = actor_dep) -> dict[str, object]:
        telemetry = runtime.get_health()
        telemetry["actor_role"] = actor.role.value
        return telemetry

    @app.post("/v1/commands")
    def post_command(
        req: CommandRequest,
        actor: CredentialEntry = actor_dep,
    ) -> JSONResponse:
        res = runtime.submit_command(
            req,
            authenticated_actor_ref=actor.actor_ref,
            authenticated_actor_role=actor.role,
        )
        return JSONResponse(
            content=res.model_dump(mode="json"),
            status_code=_http_status_for_result(res.status),
        )

    @app.post("/v1/blobs/stage")
    async def stage_blob(
        request: Request,
        domain: str = Query(default="workspace"),
        content_type: str = Query(default="application/octet-stream"),
        pin_ttl_seconds: int = Query(default=300, ge=10, le=86400),
        scope_ref: str | None = Query(default=None),
        purpose: str = Query(default="evidence"),
        attempt_id: str | None = Query(default=None),
        actor: CredentialEntry = actor_dep,
    ) -> StageBlobResponse:
        try:
            raw_bytes = await read_bounded_body(request, limit=_MAX_STAGE_BODY_BYTES)
            staged = runtime.stage_protected_bytes(
                raw_bytes,
                domain=domain,
                content_type=content_type,
                pin_ttl_seconds=pin_ttl_seconds,
                actor=actor,
                scope_ref=scope_ref,
                purpose=purpose,
                attempt_id=attempt_id,
            )
        except DomainError as exc:
            http_code = (
                status.HTTP_413_CONTENT_TOO_LARGE
                if exc.code == "PAYLOAD_TOO_LARGE"
                else status.HTTP_403_FORBIDDEN
                if exc.code in ("UNAUTHORIZED", "POLICY_BLOCKER")
                else status.HTTP_400_BAD_REQUEST
            )
            raise HTTPException(
                status_code=http_code,
                detail={"code": exc.code, "reason": exc.message},
            ) from exc
        return StageBlobResponse(
            ref_id=staged.protected_ref.ref_id,
            domain=staged.protected_ref.domain,
            pin_id=staged.pin_id,
            size_bytes=staged.size_bytes,
            sha256_hex=staged.sha256_hex,
        )

    @app.get("/v1/blobs/{domain}/{ref_id}")
    def get_blob(
        domain: str,
        ref_id: str,
        actor: CredentialEntry = actor_dep,
    ) -> Response:
        try:
            raw = runtime.read_blob_authorized(domain=domain, ref_id=ref_id, actor=actor)
        except DomainError as exc:
            code = (
                status.HTTP_403_FORBIDDEN
                if exc.code in ("UNAUTHORIZED", "POLICY_BLOCKER")
                else status.HTTP_404_NOT_FOUND
            )
            raise HTTPException(
                status_code=code,
                detail={"code": exc.code, "reason": exc.message},
            ) from exc
        return Response(content=raw, media_type="application/octet-stream")

    @app.post("/v1/workers/lease/claim")
    def claim_lease(
        req: ClaimLeaseRequest,
        actor: CredentialEntry = actor_dep,
    ) -> JSONResponse:
        res, lease = runtime.claim_lease(req, authenticated_actor_ref=actor.actor_ref)
        if lease is None:
            return JSONResponse(
                content=res.model_dump(mode="json"),
                status_code=_http_status_for_result(res.status),
            )
        return JSONResponse(content=lease.model_dump(mode="json"), status_code=status.HTTP_200_OK)

    @app.post("/v1/workers/lease/heartbeat")
    def heartbeat_lease(
        req: LeaseHeartbeatRequest,
        actor: CredentialEntry = actor_dep,
    ) -> JSONResponse:
        hb = runtime.heartbeat_lease(req, authenticated_actor_ref=actor.actor_ref)
        http_code = status.HTTP_200_OK if hb.active else status.HTTP_409_CONFLICT
        return JSONResponse(content=hb.model_dump(mode="json"), status_code=http_code)

    @app.post("/v1/workers/attempts/{attempt_id}/outcome")
    def submit_attempt_outcome(
        attempt_id: str,
        req: SubmitAttemptOutcomeRequest,
        actor: CredentialEntry = actor_dep,
    ) -> JSONResponse:
        if req.attempt_id != attempt_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail={"code": "VALIDATION_ERROR", "reason": "attempt_id mismatch in path"},
            )
        res = runtime.submit_attempt_outcome(req, authenticated_actor_ref=actor.actor_ref)
        return JSONResponse(
            content=res.model_dump(mode="json"),
            status_code=_http_status_for_result(res.status),
        )

    def _query_or_403(call: object) -> object:
        try:
            return call()  # type: ignore[operator]
        except DomainError as exc:
            raise HTTPException(
                status_code=(
                    status.HTTP_403_FORBIDDEN
                    if exc.code == "UNAUTHORIZED"
                    else status.HTTP_400_BAD_REQUEST
                ),
                detail={"code": exc.code, "reason": exc.message},
            ) from exc

    @app.get("/v1/reports/{report_id}")
    def get_report(
        report_id: str,
        actor: CredentialEntry = actor_dep,
    ) -> JSONResponse:
        row = _query_or_403(lambda: runtime.query_report(report_id, actor=actor))
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"code": "NOT_FOUND", "reason": f"Report {report_id!r} not found"},
            )
        return JSONResponse(content=dict(row), status_code=status.HTTP_200_OK)  # type: ignore[arg-type]

    @app.get("/v1/reports/{report_id}/tasks")
    def get_report_tasks(
        report_id: str,
        actor: CredentialEntry = actor_dep,
    ) -> list[dict[str, object]]:
        rows = _query_or_403(lambda: runtime.query_report_tasks(report_id, actor=actor))
        return [dict(r) for r in rows]  # type: ignore[union-attr]

    @app.get("/v1/reports/{report_id}/gaps")
    def get_report_gaps(
        report_id: str,
        actor: CredentialEntry = actor_dep,
    ) -> list[dict[str, object]]:
        rows = _query_or_403(lambda: runtime.query_report_gaps(report_id, actor=actor))
        return [dict(r) for r in rows]  # type: ignore[union-attr]

    @app.get("/v1/reports/{report_id}/overview")
    def get_report_overview(
        report_id: str,
        changes_since_position: int = 0,
        max_events: int = 25,
        max_bytes: int = 65536,
        actor: CredentialEntry = actor_dep,
    ) -> JSONResponse:
        overview = _query_or_403(
            lambda: runtime.query_report_overview(
                report_id,
                actor=actor,
                changes_since_position=changes_since_position,
                max_events=max_events,
                max_bytes=max_bytes,
            )
        )
        return JSONResponse(content=dict(overview), status_code=status.HTTP_200_OK)  # type: ignore[arg-type]

    @app.get("/v1/reports/{report_id}/decisions")
    def get_report_decisions(
        report_id: str,
        actor: CredentialEntry = actor_dep,
    ) -> list[dict[str, object]]:
        rows = _query_or_403(lambda: runtime.query_report_decisions(report_id, actor=actor))
        return [dict(r) for r in rows]  # type: ignore[union-attr]

    return app

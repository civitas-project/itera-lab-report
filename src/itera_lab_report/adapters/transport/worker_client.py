"""HTTPX client adapter communicating exclusively with authenticated Authority API."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

import httpx

from itera_lab_report.contracts import CommandRequest, ResultEnvelope
from itera_lab_report.contracts.worker import (
    ClaimLeaseRequest,
    ClaimLeaseResponse,
    LeaseHeartbeatRequest,
    LeaseHeartbeatResponse,
    StageBlobResponse,
    SubmitAttemptOutcomeRequest,
)
from itera_lab_report.domain.errors import DomainError

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(frozen=True, slots=True)
class AuthorityClientConfig:
    """Configuration for connecting to an Authority HTTP(S) endpoint."""

    base_url: str
    bearer_token: str
    timeout_seconds: float = 15.0
    ca_bundle_path: Path | None = None


class HttpAuthorityClient:
    """Authenticated HTTPX client implementing ``AuthorityTransportPort``."""

    def __init__(
        self,
        config: AuthorityClientConfig,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._config = config
        verify_opt: bool | str = str(config.ca_bundle_path) if config.ca_bundle_path else True
        self._client = httpx.Client(
            base_url=config.base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {config.bearer_token}"},
            timeout=config.timeout_seconds,
            verify=verify_opt,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> HttpAuthorityClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _raise_if_unauthorized(self, response: httpx.Response) -> None:
        if response.status_code == 401:
            raise DomainError("UNAUTHORIZED", "Authority rejected bearer credential (401)")

    def health(self) -> dict[str, object]:
        resp = self._client.get("/v1/health")
        self._raise_if_unauthorized(resp)
        resp.raise_for_status()
        raw = cast("object", resp.json())
        if not isinstance(raw, dict):
            raise DomainError("TRANSPORT_ERROR", "Malformed health JSON payload")
        raw_dict: dict[object, object] = raw
        return {str(k): v for k, v in raw_dict.items()}

    def submit_command(self, request: CommandRequest) -> ResultEnvelope:
        resp = self._client.post("/v1/commands", json=request.model_dump(mode="json"))
        self._raise_if_unauthorized(resp)
        if resp.status_code in (200, 202, 403, 409, 422):
            return ResultEnvelope.model_validate_json(resp.content)
        resp.raise_for_status()
        return ResultEnvelope.model_validate_json(resp.content)

    def stage_blob(
        self,
        data: bytes,
        *,
        domain: str = "workspace",
        content_type: str = "application/octet-stream",
        pin_ttl_seconds: int = 300,
        scope_ref: str | None = None,
        purpose: str = "evidence",
        attempt_id: str | None = None,
    ) -> StageBlobResponse:
        params: dict[str, str | int] = {
            "domain": domain,
            "content_type": content_type,
            "pin_ttl_seconds": pin_ttl_seconds,
            "purpose": purpose,
        }
        if scope_ref is not None:
            params["scope_ref"] = scope_ref
        if attempt_id is not None:
            params["attempt_id"] = attempt_id
        resp = self._client.post("/v1/blobs/stage", params=params, content=data)
        self._raise_if_unauthorized(resp)
        if resp.status_code == 403:
            raise DomainError("UNAUTHORIZED", "Blob staging denied for scope")
        if resp.status_code == 413:
            raise DomainError("PAYLOAD_TOO_LARGE", "Blob staging body exceeds cap")
        if resp.status_code >= 400:
            raise DomainError("VALIDATION_ERROR", f"Blob stage failed ({resp.status_code})")
        return StageBlobResponse.model_validate_json(resp.content)

    def download_blob(self, *, domain: str, ref_id: str) -> bytes:
        resp = self._client.get(f"/v1/blobs/{domain}/{ref_id}")
        self._raise_if_unauthorized(resp)
        if resp.status_code == 403:
            raise DomainError("UNAUTHORIZED", f"Access denied to blob {ref_id!r}")
        if resp.status_code == 404:
            raise DomainError("NOT_FOUND", f"Blob {ref_id!r} not found")
        resp.raise_for_status()
        return resp.content

    def claim_lease(
        self, request: ClaimLeaseRequest
    ) -> tuple[ResultEnvelope | None, ClaimLeaseResponse | None]:
        resp = self._client.post("/v1/workers/lease/claim", json=request.model_dump(mode="json"))
        self._raise_if_unauthorized(resp)
        if resp.status_code == 200:
            return None, ClaimLeaseResponse.model_validate_json(resp.content)
        if resp.status_code in (403, 409, 422, 202):
            return ResultEnvelope.model_validate_json(resp.content), None
        resp.raise_for_status()
        return None, ClaimLeaseResponse.model_validate_json(resp.content)

    def heartbeat_lease(self, request: LeaseHeartbeatRequest) -> LeaseHeartbeatResponse:
        resp = self._client.post(
            "/v1/workers/lease/heartbeat", json=request.model_dump(mode="json")
        )
        self._raise_if_unauthorized(resp)
        if resp.status_code in (200, 409):
            return LeaseHeartbeatResponse.model_validate_json(resp.content)
        resp.raise_for_status()
        return LeaseHeartbeatResponse.model_validate_json(resp.content)

    def submit_attempt_outcome(self, request: SubmitAttemptOutcomeRequest) -> ResultEnvelope:
        resp = self._client.post(
            f"/v1/workers/attempts/{request.attempt_id}/outcome",
            json=request.model_dump(mode="json"),
        )
        self._raise_if_unauthorized(resp)
        if resp.status_code in (200, 202, 403, 409, 422):
            return ResultEnvelope.model_validate_json(resp.content)
        resp.raise_for_status()
        return ResultEnvelope.model_validate_json(resp.content)

    def get_report(self, report_id: str) -> dict[str, Any] | None:
        resp = self._client.get(f"/v1/reports/{report_id}")
        self._raise_if_unauthorized(resp)
        if resp.status_code == 403:
            raise DomainError("UNAUTHORIZED", f"Access denied to report {report_id!r}")
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        raw = cast("object", resp.json())
        if not isinstance(raw, dict):
            return None
        raw_dict: dict[object, object] = raw
        return {str(k): v for k, v in raw_dict.items()}

    def _get_report_rows(self, report_id: str, suffix: str) -> tuple[dict[str, Any], ...]:
        resp = self._client.get(f"/v1/reports/{report_id}/{suffix}")
        self._raise_if_unauthorized(resp)
        if resp.status_code == 403:
            raise DomainError("UNAUTHORIZED", f"Access denied to report {report_id!r}")
        resp.raise_for_status()
        raw = cast("object", resp.json())
        if not isinstance(raw, list):
            return ()
        rows: list[dict[str, Any]] = []
        for item in raw:
            if isinstance(item, dict):
                item_dict: dict[object, object] = item
                rows.append({str(k): v for k, v in item_dict.items()})
        return tuple(rows)

    def get_report_tasks(self, report_id: str) -> tuple[dict[str, Any], ...]:
        """Fetch projected tasks for one report over the remote transport."""
        return self._get_report_rows(report_id, "tasks")

    def get_report_gaps(self, report_id: str) -> tuple[dict[str, Any], ...]:
        """Fetch projected gaps for one report over the remote transport."""
        return self._get_report_rows(report_id, "gaps")

    def get_report_decisions(self, report_id: str) -> tuple[dict[str, Any], ...]:
        """Fetch projected decisions for one report over the remote transport."""
        return self._get_report_rows(report_id, "decisions")

    def get_report_overview(
        self,
        report_id: str,
        *,
        changes_since_position: int = 0,
        max_events: int = 25,
        max_bytes: int = 65536,
    ) -> dict[str, Any]:
        """Fetch the bounded report overview over the remote transport."""
        resp = self._client.get(
            f"/v1/reports/{report_id}/overview",
            params={
                "changes_since_position": changes_since_position,
                "max_events": max_events,
                "max_bytes": max_bytes,
            },
        )
        self._raise_if_unauthorized(resp)
        if resp.status_code == 404:
            raise DomainError("NOT_FOUND", f"Report {report_id!r} not found")
        if resp.status_code == 403:
            raise DomainError("UNAUTHORIZED", "Report overview denied for actor")
        resp.raise_for_status()
        data = resp.json()
        return dict(data) if isinstance(data, dict) else {}

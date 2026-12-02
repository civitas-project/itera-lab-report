"""Fail-closed bearer token authentication and TLS bind policy for Authority."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import secrets
from dataclasses import dataclass
from typing import TYPE_CHECKING

from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.ids import validate_opaque_id

if TYPE_CHECKING:
    from pathlib import Path

    from itera_lab_report.domain.values import ActorRole

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def is_loopback_host(host: str) -> bool:
    """Return True only when ``host`` unambiguously refers to the local loopback interface."""
    normalized = host.strip().lower().strip("[]")
    if normalized in _LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def validate_bind_security(
    host: str,
    *,
    tls_certfile: Path | None = None,
    tls_keyfile: Path | None = None,
) -> None:
    """Reject non-loopback network binds unless explicit TLS certificate and key are provided."""
    if not is_loopback_host(host) and (tls_certfile is None or tls_keyfile is None):
        raise DomainError(
            "SECURITY_ERROR",
            f"Non-loopback bind {host!r} without TLS certfile and keyfile is forbidden",
        )
    if (tls_certfile is None) != (tls_keyfile is None):
        raise DomainError(
            "SECURITY_ERROR",
            "Both tls_certfile and tls_keyfile must be provided together",
        )
    if tls_certfile is not None and not tls_certfile.is_file():
        raise DomainError("VALIDATION_ERROR", f"TLS certificate not found: {tls_certfile}")
    if tls_keyfile is not None and not tls_keyfile.is_file():
        raise DomainError("VALIDATION_ERROR", f"TLS keyfile not found: {tls_keyfile}")


@dataclass(frozen=True, slots=True)
class CredentialEntry:
    """Server-side actor binding resolved from an authenticated credential."""

    actor_ref: str
    role: ActorRole
    token_id: str
    token_sha256_bytes: bytes


class CredentialRegistry:
    """Stores hashed bearer tokens and resolves server-derived actor identities."""

    def __init__(self) -> None:
        self._entries: list[CredentialEntry] = []

    def register_token(
        self,
        *,
        token: str,
        actor_ref: str,
        role: ActorRole,
        token_id: str | None = None,
    ) -> CredentialEntry:
        """Bind a bearer secret via SHA-256 digest without retaining plaintext token."""
        if len(token) < 16:
            raise DomainError(
                "SECURITY_ERROR",
                "Bearer credential must be at least 16 characters",
            )
        clean_actor = validate_opaque_id(actor_ref, field_name="actor_ref")
        tid = token_id or f"tok_{secrets.token_hex(6)}"
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        entry = CredentialEntry(
            actor_ref=clean_actor,
            role=role,
            token_id=tid,
            token_sha256_bytes=digest,
        )
        self._entries = [e for e in self._entries if e.token_id != tid]
        self._entries.append(entry)
        return entry

    def issue_ephemeral_token(
        self,
        *,
        actor_ref: str,
        role: ActorRole,
    ) -> str:
        """Generate and register a cryptographically random runtime bearer token."""
        token = f"itera_lab_report_tok_{secrets.token_urlsafe(32)}"
        self.register_token(token=token, actor_ref=actor_ref, role=role)
        return token

    def revoke_actor(self, actor_ref: str) -> int:
        """Revoke all credentials bound to ``actor_ref``."""
        before = len(self._entries)
        self._entries = [e for e in self._entries if e.actor_ref != actor_ref]
        return before - len(self._entries)

    def authenticate_bearer(self, authorization_header: str | None) -> CredentialEntry:
        """Verify Authorization: Bearer header with constant-time digest comparison."""
        if not authorization_header:
            raise DomainError("UNAUTHORIZED", "Missing Authorization header")
        parts = authorization_header.split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
            raise DomainError("UNAUTHORIZED", "Malformed Bearer authorization header")
        incoming_digest = hashlib.sha256(parts[1].strip().encode("utf-8")).digest()

        matched: CredentialEntry | None = None
        for entry in self._entries:
            if hmac.compare_digest(incoming_digest, entry.token_sha256_bytes):
                matched = entry
        if matched is None:
            raise DomainError("UNAUTHORIZED", "Invalid or revoked bearer credential")
        return matched

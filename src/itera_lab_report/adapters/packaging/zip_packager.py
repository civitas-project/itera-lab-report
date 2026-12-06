"""Deterministic submission ZIP packager with integrity and privacy exclusion verification."""

from __future__ import annotations

import hashlib
import uuid
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING

from itera_lab_report.domain.errors import DomainError
from itera_lab_report.ports.pipeline import PackagedSubmissionResult

if TYPE_CHECKING:
    from collections.abc import Mapping

_REPRODUCIBLE_ZIP_DT = (2026, 1, 1, 0, 0, 0)
_DEFAULT_FORBIDDEN_PATTERNS: tuple[str, ...] = (
    "materials/",
    "gap_register",
    ".itera-lab-report",
    "profile.toml",
    "assurance/",
    ".sqlite",
    ".db",
    "private_evidence",
)


def _validate_archive_member_name(name: str) -> str:
    if not name or name.startswith("/") or "\\" in name:
        raise DomainError("SECURITY_ERROR", f"Unsafe ZIP entry path: {name!r}")
    parts = Path(name).parts
    if ".." in parts:
        raise DomainError("SECURITY_ERROR", f"ZIP path traversal forbidden: {name!r}")
    return "/".join(parts)


class DeterministicZipPackager:
    """Creates reproducible deflated ZIP archives and independently verifies contents."""

    def package(
        self,
        *,
        pdf_path: Path,
        output_zip: Path,
        pdf_archive_name: str,
        extra_root_files: Mapping[str, bytes] | None = None,
        forbidden_patterns: tuple[str, ...] = (),
    ) -> PackagedSubmissionResult:
        """Assemble normalized ZIP, verify PDF SHA-256 parity and zero forbidden leaks."""
        if not pdf_path.is_file() or pdf_path.is_symlink():
            raise DomainError("NOT_FOUND", f"Accepted PDF missing or unsafe symlink: {pdf_path}")

        pdf_bytes = pdf_path.read_bytes()
        expected_pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()

        safe_pdf_name = _validate_archive_member_name(pdf_archive_name)
        entries: dict[str, bytes] = {safe_pdf_name: pdf_bytes}
        for raw_name, raw_bytes in (extra_root_files or {}).items():
            safe_name = _validate_archive_member_name(raw_name)
            if safe_name in entries:
                raise DomainError("VALIDATION_ERROR", f"Duplicate ZIP entry name: {safe_name!r}")
            entries[safe_name] = raw_bytes

        banned = tuple(p.lower() for p in (*_DEFAULT_FORBIDDEN_PATTERNS, *forbidden_patterns))
        for member in entries:
            lower = member.lower()
            for pat in banned:
                if pat in lower:
                    raise DomainError(
                        "SECURITY_ERROR",
                        f"Forbidden internal/private artifact blocked from ZIP: {member!r}",
                    )

        output_zip.parent.mkdir(parents=True, exist_ok=True)
        # Failure-atomic publication: build and verify beside the destination,
        # then atomically replace. A failed packaging run never truncates a
        # previously accepted archive.
        staging_zip = output_zip.parent / f".{output_zip.name}.tmp-{uuid.uuid4().hex}"
        try:
            with zipfile.ZipFile(staging_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for member in sorted(entries):
                    zinfo = zipfile.ZipInfo(filename=member, date_time=_REPRODUCIBLE_ZIP_DT)
                    zinfo.compress_type = zipfile.ZIP_DEFLATED
                    zinfo.external_attr = 0o644 << 16
                    zf.writestr(zinfo, entries[member])

            # Re-open archive to independently verify PDF byte parity & zero leakage
            pdf_ok = False
            privacy_ok = True
            actual_entries: list[str] = []
            with zipfile.ZipFile(staging_zip, "r") as zf:
                actual_entries = sorted(zf.namelist())
                if safe_pdf_name in actual_entries:
                    zipped_pdf_sha = hashlib.sha256(zf.read(safe_pdf_name)).hexdigest()
                    pdf_ok = zipped_pdf_sha == expected_pdf_sha
                for member in actual_entries:
                    if ".." in Path(member).parts or member.startswith("/"):
                        privacy_ok = False
                    for pat in banned:
                        if pat in member.lower():
                            privacy_ok = False
            if pdf_ok and privacy_ok:
                staging_zip.replace(output_zip)
                zip_sha = hashlib.sha256(output_zip.read_bytes()).hexdigest()
            else:
                # Verification failed: previous accepted archive (if any) is
                # preserved untouched; report the built staging digest+flags.
                zip_sha = hashlib.sha256(staging_zip.read_bytes()).hexdigest()
                staging_zip.unlink(missing_ok=True)
        except BaseException:
            staging_zip.unlink(missing_ok=True)
            raise

        return PackagedSubmissionResult(
            zip_path=output_zip,
            zip_sha256=zip_sha,
            included_entries=tuple(actual_entries),
            pdf_digest_verified=pdf_ok,
            privacy_exclusion_verified=privacy_ok,
        )

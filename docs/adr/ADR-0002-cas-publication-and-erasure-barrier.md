# ADR-0002: Content-Addressed Storage Publication and Erasure Barrier

- **Status:** Accepted
- **Date:** 2026-12-02
- **Links:** IDDE 5.7, 7.9, 8.11; AUD-04, AUD-12; I-27, I-37, I-62, I-76; AC-04, AC-09

## Context

Immutable event logs cannot store raw sensitive student data (NIM, personal screenshots, restricted module inputs) because privacy erasure must remove sensitive payloads without rewriting historical events or resurrecting erased data from old backups. Furthermore, crash between CAS blob write and SQLite commit must never leave dangling committed references.

## Decision

1. Canonical artifact bytes live in domain-separated CAS (`public`, `workspace`, `sensitive`, `restricted`) addressed by opaque protected references (`ProtectedRef`) rather than exposing raw low-entropy personal hashes.
2. **Blob-before-Reference protocol:** stream bytes to staging temporary file -> verify size, type, and SHA-256 -> `fsync` file -> atomic rename into CAS partition -> `fsync` parent directory (where supported) -> hold staged GC pin -> commit SQLite event referencing `ProtectedRef` -> release staged pin.
3. Erasure deletes protected blob bytes, derivatives, caches, and records non-identifying erasure markers plus a monotonic **restore barrier** watermark so older backups cannot resurrect deleted sensitive content.

## Consequences

- Crash before SQLite commit yields only harmless unreferenced staging/orphan blobs reclaimable by pin-aware GC.
- Replay after erasure accurately marks affected artifacts as `erased` and records the resulting reproducibility boundary.

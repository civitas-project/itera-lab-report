# ADR-0002: Content-Addressed Storage Publication and Erasure Barrier

Status: Accepted  
Date: 2026-12-02

## Context

Immutable event logs cannot store raw sensitive student data (NIM, personal screenshots, restricted module inputs) because privacy erasure must remove sensitive payloads without rewriting historical events or resurrecting erased data from old backups. Furthermore, crashes between a CAS blob write and a SQLite commit must never leave dangling committed references.

## Decision

1. Canonical artifact bytes live in domain-separated CAS (`public`, `workspace`, `sensitive`, `restricted`) addressed by opaque protected references (`ProtectedRef`) rather than exposing raw low-entropy personal hashes.
2. Blob-before-reference publication streams bytes to a staging temporary file, verifies size, type, and SHA-256, calls `fsync` on the file, renames atomically into the CAS partition, calls `fsync` on the parent directory where supported, holds a staged GC pin, commits the SQLite event referencing `ProtectedRef`, and releases the pin.
3. Erasure deletes protected blob bytes, derivatives, and caches while recording non-identifying erasure markers plus a monotonic restore barrier watermark so older backups cannot resurrect deleted sensitive content.

## Consequences

- Crash before SQLite commit leaves only unreferenced staging or orphan blobs reclaimable by pin-aware garbage collection.
- Replay after erasure accurately marks affected artifacts as `erased` and records the resulting reproducibility boundary.

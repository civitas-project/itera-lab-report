# ADR-0004: Contract Versioning, Upcasting, and Durable Execution Fencing

Status: Accepted  
Date: 2026-12-02

## Context

Long-lived workspaces evolve across package releases, and workers may crash, stall, duplicate deliveries, or experience network partitions during external side effects (Typst builds, `javac`/`java`, DBMS queries).

## Decision

1. Separate contract `schema_version` (`major.minor.patch`) from aggregate `revision` counters. External Pydantic contracts use `extra="forbid"` and `strict=True`, rejecting unrecognized major versions and mapping prior minor schemas via explicit tested upcasters during event replay.
2. Workers execute against durable `OperationIntent` records issued by Authority, claiming a unique `attempt_id` with a monotonically increasing `fence_token` and bounded lease TTL.
3. Authority rejects candidate results with stale fence tokens or invalidated input fingerprints. External non-idempotent side effects whose completion is interrupted transition through `outcome_unknown` and `reconciling` rather than retrying blindly.

## Consequences

- Eliminates stale worker completion races and unsafe blind retries on mutating SQL or external commands.

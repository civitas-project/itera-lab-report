# ADR-0001: Single Transaction Authority and SQLite Event Store

Status: Accepted  
Date: 2026-12-02

## Context

`itera-lab-report` coordinates human operator actions, local CLI and TUI commands, MCP agent calls, and worker jobs over shared reports, dependency graphs, evidence, and finalization state. Allowing CLI, TUI, MCP, or remote workers to open SQLite directly would permit last-writer-wins races, unguarded state transitions, and split-brain corruption.

## Decision

1. One writable Authority service per deployment owns the SQLite event store and canonical projections.
2. All state mutations enter through authenticated, schema-validated `CommandEnvelope` submissions and execute inside explicit `BEGIN IMMEDIATE` SQLite transactions (`FOREIGN KEYS = ON`).
3. Multi-stream transitions, command deduplication records (`(scope_ref, command_id)` uniqueness), expected revision checks, correctness-critical projection updates, and durable worker operation intents commit atomically in one transaction.
4. Workers (`itera_lab_report.services.worker`) and interactive interfaces (`cli`, `tui`, `mcp`, `sdk`) never open canonical SQLite files or raw CAS paths directly.

## Consequences

- Prevents split-brain writes and silent revision overwrites without requiring an external message broker or clustered database.
- Authority unavailability temporarily pauses writes; recovery replays committed events and reconciles in-flight worker intents cleanly.

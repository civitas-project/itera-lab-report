# ADR-0003: Tiered Plugin Isolation and Fail-Closed Linux Bubblewrap

- **Status:** Accepted
- **Date:** 2026-12-02
- **Links:** IDDE 5.8, 7.7; AUD-05; I-39, I-60, I-74; AC-08, AC-09

## Context

Plugins may provide declarative formatting/variable rules, trusted built-in course workflows, or untrusted third-party executable tools. Launching a plain Python `subprocess.run` does not block filesystem reads, secret environment leakage, network egress, or resource exhaustion.

## Decision

1. Enforce three trust tiers in plugin manifests and authority admission:
   - **Tier 0 (Declarative):** pure data/rules evaluated without code execution.
   - **Tier 1 (Trusted Built-in):** reviewed, pinned in-package code governed by explicit capability grants.
   - **Tier 2 (Untrusted Executable):** must run inside verified OS-enforced isolation; installing a plugin never grants activation or execution.
2. On Linux (`linux-x86_64`), Tier 2 uses `bubblewrap` (`bwrap 0.13.1` verified on host) with `--unshare-all --cap-drop ALL --new-session --die-with-parent --clearenv`, minimal read-only system binds, isolated writable task directory, no host secrets, no host network access, and explicit `RLIMIT` resource caps.
3. On platforms or hosts where OS-level enforcement cannot be verified (`bwrap` missing/rejected on Linux, or unverified macOS Seatbelt / Windows Job Object+AppContainer), Tier-2 execution **fails closed** (`SandboxUnavailable` / `BLOCKED`) with zero fallback to bare subprocess execution.

## Consequences

- Linux x86_64 supports real negatively-tested Tier-2 isolation (`bwrap`), while unverified platforms remain explicitly blocked until tested on native runners.

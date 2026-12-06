# Security Policy

This document describes supported releases, private vulnerability reporting, and the security boundaries enforced by `itera-lab-report`.

## Supported Versions

| Version | Status | Notes |
| :--- | :--- | :--- |
| `0.1.0a1` (`0.1.x` alpha) | Supported (best-effort alpha) | Active pre-release verified on `linux-x86_64` |
| Earlier pre-release snapshots | Unsupported | Upgrade to the current `0.1.x` release |

## Reporting a Vulnerability

> [!CAUTION]
> Do not open public GitHub issues, Codeberg issues, or pull requests for suspected security vulnerabilities. Public disclosure before a fix puts local student workspaces and host environments at risk.

Report vulnerabilities privately through GitHub Private Security Advisories at `https://github.com/civitas-project/itera-lab-report/security/advisories/new` or by email to `dzulkiflianwar2@gmail.com`.

Reports are reviewed on a best-effort basis by the maintainer. To speed up triage, please include:

1. Commit hash or package version, Python version, OS/architecture, and enabled plugins.
2. Minimal reproduction steps or isolated proof-of-concept input.
3. Affected trust boundary (Authority authentication, CAS isolation, erasure barrier, `bubblewrap` confinement, Typst `--root` sandbox, ZIP privacy checks, or log redaction) and observed impact.

## Security Boundaries

- Remote and HTTP/ASGI endpoints validate bearer tokens via `CredentialRegistry`, overriding client-supplied actor claims inside `AuthorityService`.
- Binding the Authority HTTP server (`itera-lab-report service start`) or MCP HTTP server (`itera-lab-report mcp http`) to any non-loopback address without valid `--tls-cert` and `--tls-key` files raises `SECURITY_ERROR`.
- `CasProtectedStore` isolates `sensitive` and `restricted` payloads under pin-aware garbage collection and persistent `erasure_barriers`, preventing backup restores from resurrecting previously erased PII.
- Executable plugins run inside `bwrap --unshare-all --cap-drop ALL --new-session --die-with-parent --clearenv` with ephemeral `/tmp`, bounded writable work directories, and `RLIMIT` caps; missing `bwrap` or unsupported OS isolators fail closed.
- `TypstRendererAdapter` compiles strictly within `--root` staging directories, escapes untrusted input strings, and rejects path traversal (`..` and absolute paths).
- `DeterministicZipPackager` blocks path traversal entries and local sensitive files (`.itera-lab-report`, `profile.toml`, `.sqlite`, `.db`, `private_evidence`, `materials/`, `assurance/`).

## Out of Scope

Upstream operating system kernels, `typst` binaries, OpenJDK runtimes, SQLite libraries, external course PDFs, and third-party MCP host clients remain outside this repository's patching scope.


## Remediation closure hardening (see MANUAL Part 6 for operator detail)

- Report reads and blob staging require purpose-specific scoped grants;
  staged refs are actor/scope-bound and dedup replays reauthorize the exact
  original action against current policy.
- Finalization requires durable, revision- and package-bound G3+G4 verdicts
  from deterministic or independent-review verifiers.
- Restore publication is journaled and recovered on CAS open; snapshot pins
  carry owner identity and are reconciled after owner death. Fresh-target
  restores fail closed without a trusted erasure horizon or explicit
  acknowledgement.
- MCP HTTP off loopback is TLS-only with single-principal bearer binding;
  multi-principal token sets are refused at startup.
- Tier-0 (in-process) plugin handlers are trusted-native only: cooperative
  cancellation, poisoned attempt roots, and a hard abandoned-thread cap.
  Untrusted payloads must run in the bubblewrap tier.

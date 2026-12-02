# Security Policy & Vulnerability Disclosure

This policy defines supported versions, private Coordinated Vulnerability Disclosure (CVD) channels, response timelines, and enforced trust boundaries for `itera-lab-report`.

---

<!-- @gov:SEC-VERSIONS -->
## 1. Supported Versions

| Version Line | Status | Notes |
| :--- | :--- | :--- |
| `0.1.0a1` (`0.1.x` alpha) | Supported (best-effort alpha) | Active pre-release verified on `linux-x86_64` |
| Unreleased legacy Rust archives | Unsupported | Superseded by clean-slate Python 3.14 implementation |

---

<!-- @gov:SEC-REPORTING -->
## 2. Reporting a Vulnerability

> [!CAUTION]
> **DO NOT report suspected security vulnerabilities through public GitHub issues, Codeberg issues, or public pull requests.** Public disclosure before remediation exposes operators and local workspaces to exploit vectors.

Report security findings privately through either a confidential GitHub Private Security Advisory at `https://github.com/civitas-project/itera-lab-report/security/advisories/new` or direct maintainer email to `dzulkiflianwar2@gmail.com`.

Include:
1. Affected commit hash, Python runtime, OS/architecture profile, and active plugins.
2. Minimal reproduction steps or isolated proof-of-concept input.
3. Security boundary affected (Authority auth, CAS isolation, erasure barrier, `bwrap` sandbox, Typst `--root` confinement, ZIP path/privacy checks, or log redaction) and impact assessment.

---

<!-- @gov:SEC-SLA -->
## 3. Response SLAs (CVSS v3.1)

Maintainers follow this deterministic handling timeline for substantiated reports:

| Phase | Target Window | Deliverable |
| :--- | :--- | :--- |
| **Initial Triage** | `<= 24 Hours` | Written receipt confirmation and preliminary severity triage |
| **Reproduction** | `<= 72 Hours` | Reproducible failure case verified inside isolated environment |
| **Private Patch** | `<= 14 Days` | Fix verified against negative threat/security test suites |
| **Public Disclosure** | `<= 30 Days` | Coordinated advisory release after patch publication |

---

## 4. Security Architecture & Boundaries

- Remote and HTTP/ASGI endpoints validate bearer tokens via `CredentialRegistry`, letting server-derived actor identities override unauthenticated client claims inside `AuthorityService`.
- Binding Authority HTTP (`itera-lab-report service start`) or MCP HTTP (`itera-lab-report mcp http`) to any non-loopback address without valid `--tls-cert` and `--tls-key` raises `SECURITY_ERROR`.
- `CasProtectedStore` isolates sensitive payloads under `sensitive` and `restricted` domains with pin-aware GC and persistent `erasure_barriers` so backup restores never resurrect deleted PII.
- Executable plugins run inside `bwrap --unshare-all --cap-drop ALL --new-session --die-with-parent --clearenv` with ephemeral `/tmp`, bounded writable work directories, and `prlimit` caps; missing `bwrap` or unverified OS isolators fail closed.
- `TypstRendererAdapter` restricts compilation with `--root`, escapes untrusted text/strings, and rejects path traversal (`..`, absolute paths), while `DeterministicZipPackager` blocks traversal entries and private files (`.itera-lab-report`, `profile.toml`, `.sqlite`, `.db`, `private_evidence`, `materials/`, `assurance/`).
- Upstream OS kernels, Typst compiler binaries, OpenJDK, SQLite builds, third-party course PDFs, and external agent hosts remain outside this package's patching scope.

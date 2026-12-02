# Security Policy & Vulnerability Disclosure

This policy defines supported versions, private Coordinated Vulnerability Disclosure (CVD) channels, response timelines, and enforced trust boundaries for `laprak` (`itera-lab-report`).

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

Report security findings privately using one of these channels:

- **GitHub Private Security Advisory**<br>
  Open a confidential draft advisory at `https://github.com/civitas-project/itera-lab-report/security/advisories/new`.
- **Direct Maintainer Email**<br>
  Send details to `dzulkiflianwar2@gmail.com`.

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

- **Single-Authority State & Bearer Authentication**<br>
  Remote and HTTP/ASGI endpoints require bearer token validation (`CredentialRegistry`); server-side actor identity overrides unauthenticated client claims (`AuthorityService`).
- **Non-Loopback TLS Fail-Closed**<br>
  Binding Authority HTTP (`laprak service start`) or MCP HTTP (`laprak mcp http`) to any non-loopback address without valid `--tls-cert` and `--tls-key` raises `SECURITY_ERROR`.
- **CAS `ProtectedRef` & Erasure Barriers**<br>
  Sensitive payloads reside under restricted CAS partitions (`sensitive`, `restricted`) with pin-aware GC and persistent `erasure_barriers` ensuring backup restores never resurrect deleted PII.
- **Tier-2 Linux Bubblewrap Confinement**<br>
  Executable plugins run under `bwrap --unshare-all --cap-drop ALL --new-session --die-with-parent --clearenv` with ephemeral `/tmp`, bounded writable work directory, and `prlimit` caps. Missing `bwrap` or unverified OS isolators fail closed.
- **Typst & Path Traversal Hardening**<br>
  `TypstRendererAdapter` restricts compilation with `--root`, escapes untrusted text/strings, and blocks path traversal (`..`, absolute paths). `DeterministicZipPackager` blocks traversal entries and private files (`.laprak`, `profile.toml`, `.sqlite`, `.db`, `private_evidence`, `materials/`, `assurance/`).
- **Out-of-Scope Components**<br>
  Upstream OS kernels, Typst compiler binaries, OpenJDK, SQLite library builds, third-party course PDFs, and external agent host applications fall outside this package's patching authority.

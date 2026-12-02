# Contributing Guide & Local Verification Gates

This guide documents development environment setup, boundary rules, Typst template invariants, and required verification gates for `itera-lab-report` (`laprak`).

---

## 1. Development Environment Setup

- **Runtime**<br>
  CPython `>=3.14,<3.15` (tested on `3.14.8`) and `uv` (`>=0.13.9`).
- **System Binaries**<br>
  `typst` (`>=0.15.0`), Linux `bubblewrap` (`bwrap`) and `prlimit` for isolated plugin execution, optional `javac`/`java` (OpenJDK `>=17`), `pdftotext`, and `tesseract`.

Install locked dependencies and verify host diagnostics:

```bash
uv sync --locked --all-groups
uv run --locked laprak version --json
uv run --locked laprak doctor --json
```

---

## 2. Branch & Commit Conventions

- **Primary Branches**<br>
  `main` holds verified releasable commits (`Initial release`). Create short-lived work branches off `main` using `feat/<topic>`, `fix/<topic>`, `perf/<topic>`, or `docs/<topic>`.
- **Commit Messages**<br>
  Use concise imperative Conventional Commits naming affected components and linked ADR/acceptance identifiers where applicable (no emojis or em-dashes):
  ```text
  fix(templates): enforce proportional inline monospace scaling in b5.typ
  ```

---

<!-- @gov:CONTRIB-VERIFY -->
## 3. Local Quality Gates

Every change must exit `0` across all configured checks before pushing:

```bash
# 1. Dependency lock & environment sync
uv lock --check
uv sync --locked --all-groups

# 2. Linting, formatting, and strict static typing
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked basedpyright

# 3. Hexagonal dependency boundary verification
uv run --locked lint-imports

# 4. Full stratified test suite (unit, property, contract, integration, fault, conformance, e2e, benchmark)
uv run --locked pytest

# 5. Documentation & vulnerability / governance checks
uv run --locked sphinx-build -W -n -b html docs docs/_build
uv run --locked pip-audit
asep check

# 6. Wheel and sdist packaging check
uv build
```

---

## 4. Architecture & Typography Invariants

- **Strict Layer Boundaries**<br>
  Keep `src/laprak/domain/` pure (`test_domain_has_no_forbidden_imports`). Never import concrete adapters or `sqlite3` inside `interfaces/`, `application/`, `governance/`, `ports/`, or `contracts/`.
- **Strict External Contracts**<br>
  All external Pydantic models inherit from strict models (`extra="forbid", strict=True`) with explicit `schema_version` fields; incompatible major versions must fail closed and minor schema migrations must add tested upcasters in `src/laprak/domain/upcasters.py`.
- **Typst Template Conformance (`b5.typ` & `a4.typ`)**<br>
  - Keep B5 page size (`176mm x 250mm`), `25.4mm` (`72pt`) margins, `leading: 0.75em`, `spacing: 0.75em`, banner `top-edge: "bounds", bottom-edge: "bounds"` vertical ink symmetry, proportional inline monospace (`0.90em`), level-1 heading centering (`18pt` Garamond bold), and `show table: set par(justify: false, leading: 0.55em)`.
  - Preserve `PdfSvgDocumentVerifier` constraints (`<= 0.5pt` cover anchor alignment on reference fixtures, zero placeholder strings, zero horizontal text overflow outside margins).
  - Never commit proprietary third-party font files, personal `profile.toml`, student NIMs, screenshots, or `.sqlite`/`.db` state into git or ZIP test fixtures.

---

## 5. Submitting Changes

1. Verify every changed Python module has type annotations passing `basedpyright` with 0 errors and docstring contracts passing `asep check`.
2. Update or add unit/integration/conformance tests covering both happy paths and failure/blocker paths.
3. Re-render modified `.puml` diagrams into `docs/diagrams/rendered/*.svg` via `asep render`.
4. Confirm clean `git status` before pushing (no staged `.hypothesis`, `.pytest_cache`, `docs/_build`, `dist`, or scratch SVGs).

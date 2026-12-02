# Contributing Guide and Verification Checks

Guide for local development setup, boundary constraints, Typst template invariants, and required verification commands for `itera-lab-report`.

## 1. Development Environment Setup

Development requires CPython `>=3.14,<3.15`, `uv >=0.13.9`, `typst >=0.15.0`, and Linux `bubblewrap` (`bwrap`) with `prlimit` for isolated plugin execution. Optional host tools include OpenJDK `>=17` (`javac`/`java`), `pdftotext`, and `tesseract`.

Install locked dependencies and verify local host probes:

```bash
uv sync --locked --all-groups
uv run --locked itera-lab-report version --json
uv run --locked itera-lab-report doctor --json
```

## 2. Branch and Commit Style

- `main` tracks verified repository commits. Create short-lived work branches off `main` such as `feat/<topic>`, `fix/<topic>`, `perf/<topic>`, or `docs/<topic>`.
- Write imperative Conventional Commits naming the affected scope:
  ```text
  fix(templates): enforce proportional inline monospace scaling in b5.typ
  ```

## 3. Local Quality Checks

Run all configured checks and ensure exit status `0` before pushing:

```bash
uv lock --check
uv sync --locked --all-groups
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked basedpyright
uv run --locked lint-imports
uv run --locked pytest
uv run --locked sphinx-build -W -n -b html docs docs/_build
uv run --locked pip-audit
uv build
```

## 4. Architecture and Typography Invariants

- Keep `src/itera_lab_report/domain/` pure without external or outer-layer imports (`test_domain_has_no_forbidden_imports` and `lint-imports`). Never import concrete adapters or `sqlite3` inside `interfaces/`, `application/`, `governance/`, `ports/`, or `contracts/`.
- External Pydantic models inherit from `StrictModel` (`extra="forbid"`, `strict=True`) with explicit `schema_version` fields; incompatible major versions must fail closed and minor schema updates must provide tested upcasters in `src/itera_lab_report/domain/upcasters.py`.
- Preserve ISO B5 (`src/itera_lab_report/resources/templates/b5.typ`) geometry (`176mm x 250mm`, `25.4mm` margins, `12pt` body size, `leading: 0.75em`, `spacing: 0.75em`, banner `top-edge: "bounds"`, `bottom-edge: "bounds"`, `0.90em` inline monospace, centered `18pt` bold level-1 headings, and `show table: set par(justify: false, leading: 0.55em)`) and matching `PdfSvgDocumentVerifier` checks.
- Never commit proprietary third-party font files, personal `profile.toml`, student NIMs, personal screenshots, or `.sqlite`/`.db` runtime state into git or ZIP fixtures.

## 5. Submitting Changes

1. Confirm modified Python modules pass `ruff`, `basedpyright`, and `lint-imports`.
2. Add or update unit, integration, contract, or conformance tests covering both success and failure paths.
3. Re-render modified `.puml` diagrams into `docs/diagrams/rendered/*.svg` cleanly before committing (see [docs/diagrams/README.md](docs/diagrams/README.md)).
4. Verify a clean `git status` before pushing (do not commit `.pytest_cache`, `.ruff_cache`, `.hypothesis`, `docs/_build`, `dist/`, `.itera-lab-report/`, or scratch files).

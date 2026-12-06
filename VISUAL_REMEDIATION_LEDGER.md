# VISUAL_REMEDIATION_LEDGER — Preservation-First Document Rendering Remediation

Namespace: `VIS-xxx` (independent from B01-B42 `REMEDIATION_LEDGER.md`).
Authority: DOCX `Template Laporan Praktikum Jarkom IF25-21008 (2026) (1).docx` (design),
historical baseline `4f1ea9d` and audited HEAD `ce9ad2f` (engineering decisions),
`rep_mod11.pdf` (defective output fixture, not golden), `Modul Praktikum Jarkom 11.pdf` (task material only).
Repository: `civitas-project/itera-lab-report`.

## Phase I — Protected baseline (evidence)

- HEAD `ce9ad2f6a6fbf989e82add29eba254f16397aab8`; `main...origin/main`.
- Working tree at start: 3 pre-existing uncommitted files preserved and evaluated below
  (`typst_adapter.py` space-escape, `document_verifier.py` 3pt tolerance, `test_m2_vertical_slice.py` escape test).
- Template hashes (current == baseline `4f1ea9d`, i.e. templates untouched by B-remediation):

  | File | SHA-256 |
  |---|---|
  | `src/itera_lab_report/resources/templates/b5.typ` | `2e7ce2c545f1aef9250949111e3af919a42197e7a02e89b28e7fca2967de1578` |
  | `src/itera_lab_report/resources/templates/a4.typ` | `c886cddc94745e0ee23d93aa1b129f595c342ea29a636c69c3e7de9c69684ed8` |

  `git diff 4f1ea9d HEAD -- resources/templates/` is empty. Template defects are therefore
  `PRE_EXISTING_DEFECT` unless a post-baseline wiring change introduced them; no template regression exists.
- Rendering-relevant post-baseline changes: `typst_adapter.py` (validation/build-root guards only),
  verifier (B27/B28 hardening), course plugins (evidence rules), `ir.py` (unknown claim/evidence now rejected).
  None of these changed template parameters, logo staging, or font propagation.

## Phase II — DOCX design contract (preservation manifest)

Extracted structurally (`word/document.xml`, `styles.xml`, `fontTable.xml`, `theme1.xml`, headers/footers/anchors):

- Page: ISO B5 `9979 x 14175` twips = **176 x 250 mm** (both sections).
- Body-section margins: **1440 twips (25.4 mm)** on all sides; header/footer distance 720 twips.
  Cover-section margins: 958 twips — cover geometry in `b5.typ` is anchored relative to the
  25.4 mm origin via negative placement; preserved as-is (Tier 0, no repositioning).
- `Normal` style: **Garamond** (size overridden per-run). Direct body runs: **12 pt**.
  Cover banner title (`TitleCover`): **Bernard MT Condensed 24 pt**; session number run: 52 pt;
  cover info runs: 14 pt; inner title run (`Title` style = Arial Black in style table, size overridden
  to Garamond 36 pt by direct run properties — inherited formatting resolves to the direct Garamond run);
  section-label runs (`Alat dan Bahan`, `Tugas`): 20 pt; summary bullets: 10 pt.
- Theme accent1 = `4F81BD` — matches `tabhead` in both templates. Table style `GridTable4-Accent1`
  (first-row accent) matches the historical blue-header/banded adaptation in `b5.typ`/`a4.typ`.
- Header/footer: `Header`/`Footer` styles (Arial Black family, small caps, tight tracking), thin-thick
  header rule, top-ruled footer with PAGE field. `b5.typ` reproduces this with heading-font bold
  7 pt/8.05 pt + double rule and footer rule + right page number (offset by one for covers).
  **Preserved** (intentional adaptation).
- Logos (DOCX anchors): `Picture 438` 58.3x70.5 pt = `image3.png` ITERA crest;
  `Picture 4` 114.5x37.0 pt = `image5.png` FTI; `Picture 3` 162.9x45.9 pt = `image4.png` Teknik Informatika.
  (`image6.png` is a documentation illustration, not a logo.) `b5.typ` anchor widths 57.6/114.3/156.9 pt
  match these within adaptation tolerance.
- Required body sections in DOCX: Rangkuman, Dokumentasi Praktikum, Alat dan Bahan, Tugas, Referensi
  — matches `required_sections` keys (summary/documentation/tools/tasks/references) in plugin configs.

### Reference conflicts recorded (not resolved by redesign)

- DOCX `Heading 1` style = Arial Black 16 pt grey, while actual DOCX section paragraphs use custom
  styles/direct runs (Garamond-family, 20 pt). `b5.typ` H1 = 18 pt bold centred body-font is the
  historical adaptation. **Ruling:** preserve `b5.typ`; changing heading font family would be Tier 2
  structural with conflicting references — recorded as `REFERENCE_CONFLICT`, no template change.
- Inner-cover header/footer: DOCX section 2 (inner cover + body share one section, header applies to
  all its pages) → header/page-number on inner cover is consistent with `b5.typ` (`page-num > 1`).
  Classified `INTENTIONAL_DESIGN`, preserved.
- Cover-section 16.9 mm margins vs body 25.4 mm: cover is placed from `-margin` offsets in `b5.typ`;
  preserved, no repositioning.

## Findings

### VIS-001 — `ComposedTemplate.body_font_family` never reaches Typst
- Classification: `PRE_EXISTING_DEFECT` (present at `4f1ea9d`), amplified by `ENVIRONMENTAL_MISMATCH`.
- Evidence: `typst_adapter._generate_main_typ` never emits `body-font:` for B5 or A4; Typst therefore
  uses the template-file fallback chains (`b5.typ:30`, `a4.typ:19`). Plugin bases declare
  `"Liberation Serif"` (`computer_networks.py:91`, `database.py:75`, OOP `:77`) — a value with no effect.
  In `rep_mod11.pdf` (built without Garamond/Bernard/Arial on the build host) every role fell back:
  embedded fonts are LiberationSerif/LiberationSans-Bold/DejaVuSansMono only — no Garamond, no Bernard.
- Root cause: independent typography declarations in Python and Typst; the Python field is decorative.
- Tier: **Tier 0** (renderer parameter propagation + plugin config correction; zero template edits).
- Fix: emit configured `body_font_family` as the primary `body-font` entry (template fallback chain
  retained after it for preview hosts), and set plugin primaries to the template-file design primaries
  they were supposed to mirror: B5 courses `Garamond` (DOCX `Normal`), A4 `Times New Roman` (`a4.typ:19`).
- Ruling: Basis Data has no supplied DOCX reference; the shared `b5.typ` fallback head (`Garamond`) is
  its established design, so DB base also becomes `Garamond` — this preserves actual rendering on
  Garamond hosts and changes nothing on Liberation-only hosts (fallback retained) — cost if wrong:
  DB institutional primary would be Liberation Serif; only affects hosts that have Garamond installed.
- Status: **RESOLVED** — RED
  (`test_b5_body_font_family_reaches_typst_and_pdf`,
  `test_a4_body_font_family_reaches_typst`,
  `test_plugin_body_font_primaries_match_template_design` failed pre-fix) → GREEN after wiring
  `body-font:` (configured primary first, template fallback chain retained) in both B5 and A4 branches
  of `typst_adapter._generate_main_typ` and correcting the three plugin base primaries.

### VIS-002 — SDK strict-font verification hardcodes `Liberation Serif`
- Classification: `PRE_EXISTING_DEFECT`.
- Evidence: `interfaces/sdk/client.py:598` passes `required_font_families=("Liberation Serif",)`
  regardless of `template.body_font_family` whenever `strict_fonts=True`.
- Tier 0 fix: derive required families from `template.body_font_family`.
- Status: **RESOLVED** — `required_font_families_for_template()` in `interfaces/sdk/client.py` derives
  strict requirements from the composed template; covered by
  `test_sdk_required_font_families_derived_from_template` (RED pre-fix) and the fail-closed
  `test_missing_font_reported_when_system_fonts_ignored`.

### VIS-003 — CLI produce path cannot stage logos/fonts and never requires fonts
- Classification: `PRE_EXISTING_DEFECT` (production-path inconsistency).
- Evidence: `_produce_canonical_report` (`cli/app.py:738-747`) calls `render(..., staged_assets={})`
  with no `font_dirs` and verifies with no `required_font_families`. Cover logos are therefore always
  absent in CLI output even when the host has cleared logo assets; font fallback is silent.
  `rep_mod11.pdf` p1 confirms missing logos (empty anchor region at ~585 pt) — that build also staged none.
- Tier 0 fix (additive, preview-preserving): optional `--font-dir` (repeatable) and `--logo-dir`
  CLI options threaded to renderer `font_dirs`/`staged_assets` (`assets/logos/logo-{itera,fti,if}.png`),
  plus `--strict-fonts` deriving required families from the composed template (same policy as SDK).
  Defaults unchanged: no font requirement, fallback allowed, candidate-only semantics retained.
- Status: **RESOLVED (additive)** — `stage_logo_assets()` + `--font-dir`/`--logo-dir`/`--strict-fonts`
  threaded through `produce`; covered by `test_cli_produce_exposes_font_and_logo_options`,
  `test_stage_logo_assets_maps_cleared_files`, and
  `test_cover_logo_staging_places_image_on_page1` (real render: logo image on PDF page 1).
  Deferred minor: SDK `produce_verified_report` still exposes no `font_dirs` parameter
  (renderer-level support exists; SDK hosts resolve system fonts and strict verification now
  fails closed) — recorded, not silently skipped.

### VIS-004 — Typst markup escape treats space as a markup special (unbreakable runs)
- Classification: `CONFIRMED_REGRESSION`-class defect in current HEAD code path (present at baseline;
  pre-existing patch in working tree removes it).
- Evidence: baseline `_TYPST_MARKUP_SPECIAL` includes `" "`, so `escape_typst_markup("satu dua")`
  yields `satu\ dua`; in Typst markup `\ ` is an escaped (non-breaking) space, so justified paragraphs
  lose break opportunities. Working-tree fix removes the space from the set; unit test added in
  `test_m2_vertical_slice.py`. This ledger adopts that fix after RED→GREEN verification.
- Note: `rep_mod11.pdf` itself does not exhibit this (its `main.typ` has literal spaces — built by a
  different/older code path), so VIS-004 is **not** claimed as a cause of that fixture's defects.
- Status: **RESOLVED** — RED (old escape set reproduced by the new unit test failing against the
  baseline set) → GREEN with the space removed from `_TYPST_MARKUP_SPECIAL`; fix adopted from the
  preserved working tree and covered by `test_typst_markup_escape_keeps_spaces_as_word_separators`
  plus the long-paragraph renders in the VIS test file.

### VIS-005 — Verifier margin tolerance (2 pt) rejects valid justified Typst output
- Classification: `ENVIRONMENTAL_MISMATCH` (measurement), fix already in working tree (2 pt → 3 pt).
- Evidence: on the valid (but font-defective) `rep_mod11.pdf`, the worst body word overshoot
  beyond the nominal margin in pdfplumber glyph boxes is **2.4 pt** (`tindih,` p4,
  x1=429.3 vs bound 426.9) — a justified-line measurement artefact, not real overflow.
  A 2 pt bound therefore rejects valid documents; 3 pt still rejects any genuine overflow
  (figures/tables past margin exceed it by tens of pt in the overflow fixtures).
- Status: **RESOLVED (kept)** — 3 pt tolerance adopted with this measurement; the short-fixture
  render shows 0.0 pt overshoot, so the tolerance does not mask the synthetic overflow tests.

### VIS-006 — Screenshot whitespace (`rep_mod11.pdf` pp. 5, 7)
- Classification: `PRE_EXISTING_DEFECT` in IR composition (caller side), not in `b5.typ`.
- Evidence: p5 bottom ~45% and p7 bottom ~40% blank because unbreakable 95%-width figures
  (189.6 pt tall + caption) do not fit the remaining column and move to the next page.
  `FigureNode.width_pct` is caller-supplied IR (`typst_adapter.py:378`); the defect originates in
  the external `build_report.py` composition (width 95%), outside this repository.
- Tier: no repo template/renderer change (Tier 2 would be required to auto-shrink figures —
  rejected per preservation policy: legitimate whitespace is acceptable, do not optimise page count).
- Status: `BLOCKED` for in-repo fix (external IR generator owns `width_pct`). The corrected
  fixture (Phase X) deliberately keeps width 95% unchanged: whitespace is legitimate figure
  flow, and shrinking evidence screenshots would trade readability for page count, which the
  preservation policy forbids. A caller-side width change remains available to the IR author.

### VIS-007 — Heading movement leaving trailing whitespace (`rep_mod11.pdf` p4)
- Classification: `INTENTIONAL_DESIGN`. H1 block moves to next page rather than orphaning at the
  foot of p4. No change.

### VIS-008 — Accidental blank body pages are not detected by the verifier
- Classification: `PRE_EXISTING_DEFECT` (verifier coverage gap).
- Tier 0/1 (verifier only, no template change): body pages (A4 ≥2, B5 ≥3) with zero extracted
  words and zero images are reported as blank-page errors. G4 gate already fails on verifier errors.
- Status: **RESOLVED** — verifier now reports `Page N is a blank body page` when no word/image
  lies inside the body zone (running header/footer alone does not count); RED→GREEN via
  `test_verifier_detects_blank_body_page` (synthetic appended blank B5 page built with pypdfium2).

### VIS-009 — CLI canonical sections are operational status summaries, not academic content
- Classification: `REFERENCE_CONFLICT` / structural limitation.
- Evidence: `_canonical_produce_sections` synthesises "berstatus …" paragraphs per required section;
  no academic content store exists in canonical state to compose from, and CLI produce is documented
  candidate generation (no G3, `verified: False`). Substituting invented academic text would violate
  "do not reconstruct missing evidence". The SDK path (`produce_verified_report`) already accepts the
  real caller-composed `SemanticDocument` — that is the production content path (as used by Modul 11).
- Status: `BLOCKED` (requires a new canonical-state content model — outside preservation scope).
  No change; recorded explicitly so CLI candidates are never mistaken for academic reports.

### VIS-010 — A4 (`a4.typ`) untouched
- Classification: n/a (protection check). No A4 design evidence in the B5 DOCX; `a4.typ` hash must
  remain `c886cddc…` after remediation. Shared renderer/verifier changes are verified against A4
  rendering (VIS-001 secondary path) before acceptance.
- Status: **VERIFIED** — hashes unchanged (see Phase I table; guarded by
  `test_template_hashes_preserved`).

### VIS-011 — Renderer subprocess environment hid per-user institutional fonts
- Classification: `ENVIRONMENTAL_MISMATCH` made production-inconsistent (discovered in review fix pass).
- Evidence: `TypstRendererAdapter` ran Typst with `clean_env = {"PATH": ...}` only. Institutional
  fonts on this host live in `~/.local/share/fonts/` (`GARA.TTF`, `BERNHC.TTF`, `Arial*.ttf`);
  `env -i PATH=… typst fonts` lists none of Garamond/Bernard/Arial, while the operator shell does.
  Renderer-produced PDFs therefore embedded only Liberation fallbacks even with VIS-001 wiring,
  whereas a direct `typst compile` (the /tmp corrected fixture) embedded the correct faces.
  `profiles/linux-x86_64-local.toml` declares `allow_local_user_font_dirs = true`, which the
  cleaned environment defeated.
- Tier 0 fix: propagate `HOME` and `XDG_DATA_HOME` (when set) into the Typst subprocess env;
  no other parent variables are leaked. RED→GREEN:
  `test_renderer_sees_user_fonts_via_home_env` (isolated fake HOME with a copied Garamond face;
  skips on hosts without that fixture file).
- Status: **RESOLVED**.

### Ruling — template digest rotation from VIS-001 config correction
- Changing plugin primaries changes `composition_digest` (digest covers all merged fields,
  `domain/ir.py`) while `template_id`/default version stay `1.0.0`. Ruling: **record, do not bump** —
  the digest rotation is itself the audit record, documents pinned to the old digest fail closed
  via the template-pin check (`domain/ir.py`), and in-repo tests reference `tpl.composition_digest`
  dynamically (no literal old digest pinned). Cost if wrong: a stored document with the old pin
  must be re-pinned explicitly rather than silently re-rendered under new typography — the
  fail-closed behaviour is the intended one.

## Phase IV–VI actions taken

- **Typography (VIS-001/002):** single authoritative policy = `ComposedTemplate.body_font_family`
  is the primary passed to Typst (`body-font` in generated `main.typ` for both templates); the
  template-file fallback chains remain only as preview substitutes after the primary.
  Plugin primaries corrected to the design heads (`Garamond` B5 courses incl. Basis Data per
  ruling above, `Times New Roman` A4). Strict verification (SDK `strict_fonts`, CLI
  `--strict-fonts`) derives required families from the template — never hardcoded.
  Fonts are not redistributed; hosts without the primary fall back for preview and fail
  closed under strict verification (`test_missing_font_reported_when_system_fonts_ignored`).
  Note: `b5.typ` names the banner family `Bernard MT`; on this host it resolves to the
  `BernardMT-Condensed` face (DOCX name) — template left untouched (`REFERENCE_CONFLICT`
  recorded above; verifier strict list therefore requires only the body family).
- **Assets (VIS-003):** renderer already staged `assets/logos/logo-*.png` when supplied;
  CLI now exposes `--logo-dir`/`--font-dir` so institutional assets are not silently omitted
  (an empty logo dir is now an explicit error, not a silent no-op).
  Production-path audit: only SDK and CLI render reports (MCP exposes no produce tool; the
  worker runs course plugins only and never Typst). Both paths share the same strict-font
  policy helper; the one remaining asymmetry (SDK exposes no `font_dirs` parameter) is
  recorded as a deferred minor under VIS-003.
- **Environment (VIS-011):** Typst subprocess env now propagates `HOME`/`XDG_DATA_HOME` so
  per-user font directories resolve identically in production renders and direct compiles.
- **Layout/pagination:** no template parameter changed (hashes above, guarded by
  `test_template_hashes_preserved`). Cover mechanisms stress-tested (long title, 8 members,
  3 assistants — `test_long_title_names_and_group_render_without_trim_overflow`);
  consecutive screenshots (`test_consecutive_screenshots_render_and_verify`).
- **Verifier (VIS-005/008):** 3 pt measurement tolerance kept on measurement evidence;
  blank-body-page detection added inside the existing G4 verifier (no parallel subsystem).
  Objective violations only — a page with legitimate figure-flow whitespace is not rejected.

## Tests (RED → GREEN → PRESERVATION)

New file `tests/conformance/test_visual_remediation.py` (17 tests):

- RED before fix: VIS-001 (B5+A4 propagation, plugin primaries), VIS-002 (SDK derivation),
  VIS-003 (CLI options, logo staging helper), VIS-008 (blank page) — 9 failed / 3 passed;
  the 2 screenshot/logo render tests initially failed on a corrupt test PNG constant
  (test bug, fixed with a CRC-valid generated PNG — not a production defect).
- Review fix pass (independent reviewer: 0 Critical, 2 Important, 5 Minor): RED for
  `test_cli_verification_failure_reasons_include_missing_fonts` (helper missing) and
  `test_renderer_sees_user_fonts_via_home_env` (VIS-011, Liberation-only embedding),
  then GREEN; threading proven end-to-end by
  `test_cli_produce_logo_dir_and_strict_fonts_threading` (real CLI produce, logos + strict;
  skips on hosts without Garamond — probe-render guarded) and
  `test_sdk_produce_strict_fonts_threading` (spy-through wrapper around the real verifier
  inside `produce_verified_report`), plus `test_verifier_blank_cover_page_is_not_flagged`.
- GREEN after fix pass: 17 passed in this file.
- PRESERVATION: template hashes unchanged; existing suites green (full run below).
  Two pre-existing phase45 font tests were made host-independent (their Liberation Serif
  expectation encoded the pre-VIS-011 fallback); the B27 property they assert
  (installed ≠ embedded/used) is unchanged and still exercised via the DejaVu Sans
  negative case — see `test_verifier_font_check_uses_fonts_actually_in_pdf`.
  corrected Modul 11 fixture cover anchors (`Pertemuan Box`, `Title Banner`) delta **0.0 pt**
  vs the defective fixture's SVG geometry; page count unchanged (10).

## Corrected Module 11 representative fixture (Phase X)

Generated locally (not committed — institutional logos are supplied assets, never bundled):
the original `build11/main.typ` (exact rep_mod11 IR source) recompiled with the new
`body-font` emission and DOCX logos staged (`image3/5/4.png` → ITERA/FTI/TI anchors).
Result inspected page-by-page (pp. 1, 2, 5, 6 visually; all pages font/image-inventoried):
embedded fonts `Garamond`, `Garamond-Bold`, `Arial-BoldMT`, `BernardMT-Condensed`,
`DejaVuSansMono` (defective fixture had Liberation fallbacks only); 3 logos on p1;
verifier passes with `required_font_families=(Garamond,)` and anchor tolerances.
Candidate fixture only — **not** an approved golden; raw output stays in
`/tmp/opencode/mod11fixed/` (outside the repo). The fixture, its font/anchor measurements,
and the quality-gate/benchmark numbers below are session evidence recorded in this ledger;
no log or artifact is committed (logos must not be bundled, and gate logs are reproducible
by re-running the Phase X commands).

## Phase X — Quality gates (all run 2026-12-06)

```
uv sync --locked --all-groups        OK (161 packages resolved)
uv run --locked ruff check .         OK (all checks passed)
uv run --locked ruff format --check . OK (130 files formatted)
uv run --locked basedpyright         OK (0 errors; 162 warnings, pre-existing + test additions)
uv run --locked lint-imports         OK (4 contracts kept, 0 broken)
uv run --locked pytest -q            OK (146 passed, incl. 6 benchmarks)
uv run --locked sphinx-build -W -n -b html docs docs/_build
                                     OK (build succeeded)
uv run --locked pip-audit            OK (no known vulnerabilities)
uv build                             OK (sdist + wheel built)
```

## Phase IX — Performance

No new rendering passes (same PDF+SVG compiles); the only verifier addition is one
`extract_words()` call per body page (already called repeatedly). Clean isolated benchmark
run after the fix pass: `test_bench_produce_and_verify` mean **1614.8 ms**, median 1608.1 ms
vs closure record mean 1328.56 ms (`docs/assurance/performance_closure.md`) — +21%, within
the documented ≤3500 ms budget. Cause identified by A/B measurement: VIS-011 activates
per-user font discovery (253 MB under `~/.local/share/fonts` on this host; direct compile
1.13 s with HOME vs 0.98 s without). That cost is the price of institutional primaries
actually resolving and does not occur on hosts without a user font directory. No unrelated
optimisation was introduced; output sizes unchanged in kind (same templates/pages).
(An earlier pre-VIS-011 full-suite run measured 1267.5 ms mean; superseded by this number.)

## Deferred minors (reviewer fix pass; not blocking)

- SDK `produce_verified_report` exposes no `font_dirs` parameter (VIS-003): renderer-level
  and CLI support exist; SDK institutional hosts resolve system/user fonts and strict
  verification fails closed.
- Blank-page detection counts extractable words/images only: a body page containing solely
  un-extractable vector drawing could false-positive. Current in-repo IR emits text, tables
  and raster figures, so practical risk is low; cover exclusion is regression-tested.
- `stage_logo_assets` follows operator-local symlinks without a size cap (paths come from
  the local operator, output staging is cleaned). Empty-directory case now errors explicitly.
- Vector-only/orphan-heading/caption-association geometric checks beyond the existing
  verifier scope were assessed and not added: role labelling in extracted PDF content is
  not reliable enough to avoid false rejections, which the preservation policy forbids.

## Terminal state

RESOLVED (in-repo, Tier 0/1): VIS-001, VIS-002, VIS-003, VIS-004, VIS-005, VIS-008,
VIS-010 (protection verified), VIS-011. BLOCKED with recorded rationale: VIS-006 (external IR
generator owns figure sizing), VIS-009 (CLI canonical content model does not exist;
SDK caller-composed IR is the academic production path). REFERENCE_CONFLICTS recorded
without redesign: heading-font family, banner family name, cover-section margins.

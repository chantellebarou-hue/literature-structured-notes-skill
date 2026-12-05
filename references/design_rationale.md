# Design Rationale, Capability Boundaries & Evaluation Methodology (v5.0)

## 1. Failure-Mode Diagnosis of Unassisted Reading Pipelines

When an unassisted Agent summarizes real scientific PDFs under strict request/time/token budgets (64 requests / 900 s / 16,384 tokens per response), six concrete failure modes recur:

| Failure Mode | Typical Unassisted Behavior | How This Skill Addresses It |
|---|---|---|
| **1. Structure Collapse & Fake Sections (对不上)** | Flattens custom sections into a generic summary, or misclassifies figure-panel labels / Table-of-Contents lines as top-level sections. | `parse_and_index.py` extracts each paper's native section tree with layout-geometry figure-panel suppression & TOC filtering (logging filtered items); `verify_notes.py` audits per-document coverage & order across all indexed docs. |
| **2. Semantic Inversion & Premise Amnesia (留得住)** | Flips effect direction, swaps treatment/control groups, drops SI prefixes (`mW`→`W`), or omits experimental regimes (`dry N2`, `298 K`, `pH = 0`) while still quoting verbatim text from the right page. | Mandatory per-finding blind reread checklist `(subject, comparator, metric, unit, direction, conditions)` + `verify_notes.py` rule-based semantic audit (token-boundary units, directional polarity, control swaps, mandatory regime preconditions) + `query_index.py --check-unreported`. |
| **3. Broken Tables & Anchor Drift (找得回)** | Borderless 3-line academic tables get column-clipped or word-sliced by generic PDF table extractors; quotes drift across pages/paragraphs or confuse `printed_page` with `pdf_page`. | Quality-gated table extraction with span-intact X/Y visual table reconstruction & multi-level header preservation (`reconstructed_multilevel_verify_raw` / `degraded_verify_raw_page` notices); strict declared `para_idx` check with auto-relocation hints. |
| **4. Stale Verification / Rendered Drift** | Re-uses an old `verification_report.json` or stale Markdown after editing `result.json`, publishing outdated metrics. | Cryptographic SHA-256 binding: `verify_notes.py` stamps `case_id` + `result_sha256`; `render_notes.py` rejects mismatched reports (and never reads a default report on draft renders); `--verify-rendered` checks rendered Markdown frontmatter, CSV, JSONL, and real binary PDF/PNG previews. |
| **5. Partial Contract Validation & False Coverage** | Truncates array checks, skips `null` type errors, counts empty dimension keys as covered, or marks contract-omitted fields as paper `"not_reported"`. | Full recursive contract validation (no silent 50-item truncation, strict `null` check, explicit unvalidated-boundary reporting), non-empty 6-dimension audit, and contract-aware renderer labels (`— (not requested by output_contract)`). |
| **6. Ultra-Long Single Sections & OCR Timeouts** | Overflows context on a 60k-char single section or loses all work when a subprocess times out mid-OCR. | `prepare_case.py` splits long sections by anchor-tagged paragraphs (and giant paragraphs by `[offset a..b]` preserving `para_idx`); `parse_and_index.py` enforces `--time-budget-s` / `--ocr-reserve-s 60` to stop new OCR cleanly and save readable partial `doc_index.json` + `unread_pages`. |

---

## 2. Explicit Capability Boundaries (Machine-Audited vs. Human-Reviewed)

- **Programmatically Audited (`verify_notes.py`):**
  - Full recursive `output_contract` compliance (`case_id`, required/nested fields, strict `null`, enums, `additionalProperties: false`, explicit reporting of unsupported JSON Schema keywords or depth limits).
  - Per-document native section coverage and order monotonicity across all indexed documents.
  - Strict anchor coordinate existence (`doc_id`, `pdf_page`, exact declared `para_idx` with auto-relocation hints) and 4-tier literal quote text-hit matching (reporting `None`/`N/A` on zero denominators).
  - Rule-based per-finding semantic audit (token-boundary units, explicit bilingual UP/DOWN polarity conflicts, comparative control/treatment swaps, dropped experimental conditions).
  - Numeric token grounding, non-empty 6-dimension coverage, canonical term/alias deduplication, SHA-256 report-to-Markdown binding, and binary PDF/PNG Office preview validation.
- **Requires Agent Reread / Human Domain Review (`needs_human_review`):**
  - Subtle domain semantics, implicit negations, and complex causal nuances beyond rule-based checks.
  - **ALL OCR-derived items:** mandatory page-image inspection when `ocr_confidence < 80`, AND visual confirmation of critical numbers/units even when `ocr_confidence >= 80`.
  - Multi-level/spanned or degraded PDF tables (`verify_raw_page`), garbled math/chemical structures, figure-only plotted values, and genuine internal paper contradictions.

---

## 3. Reproducible Self-Test & Isolated Benchmark Methodology (v3.0)

1. **Standalone 20-Scenario Regression Suite (`tests/run_self_tests.py`):** Explicitly separates `PASS`, `FAIL`, and `SKIP` (never counting skipped tests as passed), prints active PDF/OCR backends, flags single-page Markdown fallback explicitly, executes all 3 public synthetic cases in `benchmarks/public_selfcheck_cases.json`, and tests every R2–R8 safeguard.
2. **Isolated-Directory Local Diagnostic Scorer (`benchmarks/eval_notes_benchmark.py`):** Evaluates candidate outputs on identical `doc_index.json` and `case_plan.json` while **enforcing isolated per-candidate output directories** (rejecting shared output directories so no candidate can borrow another candidate's companion files) and handling `None`/`N/A` rates honestly. Local diagnostic indices are strictly for local engineering diagnostics and must never be equated to official platform scores.

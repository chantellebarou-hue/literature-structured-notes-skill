# Design Rationale, Innovation Evidence & Verification Boundaries

## 1. Failure-Mode Diagnosis of Base Agents on Real Scientific Papers

When an unassisted base Agent reads real scientific PDFs under strict turn/time budgets (64 requests / 900s / 16k tokens), five recurring failure modes degrade reliability and reuse:

| Failure Mode | Typical Base-Agent Behavior | How This Skill Eliminates It |
|---|---|---|
| **1. Structure Collapse (对不上)** | Applies a generic 4-part summary template, dropping custom sections (*Ablation*, *Error Analysis*, *Theoretical Analysis*, *Appendix*) and erasing section-to-section logic. | `parse_and_index.py` extracts the paper's native section tree (combining PDF font/boldness geometry, numbered/Chinese/unnumbered heading detectors, and embedded PDF TOC) and outputs section-ordered chunks; `verify_notes.py` scores coverage & order monotonicity. |
| **2. Premise Amnesia (留得住)** | Records headline metrics ("+4.8% F1") without dataset split, sample size $N$, experimental conditions, assumptions, or limitations; silently ignores unreported details. | Condition-bound finding triplets require explicit `preconditions` and `validity_boundary`; `query_index.py --check-unreported` verifies absence across the full corpus with logged search probes. |
| **3. Anchor & Page Drift (找得回)** | Cites rough section names or hallucinated page numbers (frequently confusing printed journal page `415` with PDF page `4`), paraphrases quotes, or misreads double-column text. | Zonal XY-cut multi-column parsing + dual page tracking (`pdf_page` vs `printed_page`) + pre-tagged chunk headers `[doc] p.X §S ¶P` + deterministic 4-tier quote/ellipsis & numeric verifier with automatic relocation hints. |
| **4. Non-Reusable Prose Walls (用得上)** | Outputs one-off prose with duplicated terms/abbreviations (`LLM` vs `Large Language Model`), incompatible with cross-paper comparison or strict `case.json` contracts. | Strict-schema-aware contract inspector (`inspect_case.py`), canonicalized Knowledge Points deduplication check, and zero-drift deterministic export to Obsidian Markdown, CSV Paper Card, and searchable JSONL (`render_notes.py`). |
| **5. Fragility on Hard PDFs & Budgets** | Crashes or hallucinates on scanned PDFs, encrypted files, garbled math fonts, misleading metadata labels, or 60+ page papers. | Auto-OCR fallback with confidence tagging, explicit encryption/garbled refusal & takeover rules, automatic label-vs-content mismatch checks, early checkpointing, and compact BM25/regex querying. |

---

## 2. Explicit Capability Boundaries (Machine-Verified vs. Human-Reviewed)

A trustworthy scientific reading Skill must state clearly what automation proves versus what requires expert judgment:

- **Programmatically Verified by `verify_notes.py` (`machine_verified`):**
  - JSON syntax, `case_id` match, `output_contract` required keys/types/enums, `additionalProperties: false` safety, and companion file presence.
  - Native section coverage ratio and section-order monotonicity against the extracted section tree.
  - Anchor coordinate existence (`doc_id`, `pdf_page` bounds, `para_idx` existence and page consistency).
  - 4-tier verbatim quote matching (exact, ligature/hyphen/whitespace-normalized, ordered `...` ellipsis-bridged, compact alphanumeric) plus automatic whole-document relocation on miss.
  - Numeric token grounding against cited paragraph/page source text (including `4,500` <-> `4500` and `94.2%` <-> `0.942`).
  - Canonical term / alias deduplication across `knowledge_points`.
  - Consistency between document extraction status (encrypted/OCR/label mismatch) and reported `status`/`uncertainty`.

- **Requires Human Domain Review (`needs_human_review`):**
  - Correctness of low-confidence OCR spans (`ocr_confidence < 75`) and garbled math/chemical structures where glyph encoding is damaged.
  - Reading exact numerical values embedded purely in raster charts/plots without table or prose equivalents.
  - Evaluating methodological rigor, hidden statistical flaws, or adjudicating genuine contradictions reported inside the paper itself.

---

## 3. Reproducible Self-Test & Fair-Comparison Benchmark Methodology (v2.0)

This Skill ships with BOTH:
1. A standalone **15-scenario regression & edge-case suite (`tests/run_self_tests.py`)** covering two-column XY-cut PDF reading order, dual printed-vs-PDF page numbering, running header stripping, scanned PDF detection & Tesseract OCR, encrypted PDF safe refusal, garbled CID/math warning, label-vs-content mismatch alerts, strict `additionalProperties: false` & deep nested `output_contract` enforcement, ligature/hyphen/ellipsis/page-range/table-pipe quote matching, drifted-quote auto-relocation, numeric mismatch detection, section order & duplicate KP collision detection, vector-figure tick-label noise folding, one-shot `prepare_case.py` unified reading packets, and multi-format rendering.
2. A **fair side-by-side local evaluation harness (`benchmarks/eval_notes_benchmark.py` + `benchmarks/public_selfcheck_cases.json`)** (strictly a public synthetic self-evaluation set — never official hidden cases or invented platform scores).

### Key Efficiency & Reliability Improvements in v2.0
- **One-Shot Preparation (`prepare_case.py`):** Compresses case inspection, deep recursive contract scaffolding, dual-backend parsing, three-line table Markdown reconstruction, vector-figure noise folding, and budget-adaptive reading packet compilation into **1 tool call**, cutting typical agent turns from 25–35 down to **8–14 turns**.
- **Page-Level Dual-Backend Arbitration:** On garbled or low-density PDF pages, cross-checks Poppler `pdftotext` before triggering `tesseract` OCR, maximizing clean text fidelity on tricky scientific PDF fonts.
- **Academic Three-Line Table Reconstruction:** Automatically applies `vertical_strategy="text", horizontal_strategy="lines"` on pages containing table captions when bordered detection misses borderless academic tables, preserving full Markdown rows rather than truncating after 12 rows.
- **Zero-False-Positive Scientific Verifier (`verify_notes.py` v2):** Supports page ranges (`p.2-3`), cross-paragraph windows, and table-pipe normalization while adding deep recursive contract validation, 6-dimension scientific coverage auditing, and finding-to-precondition binding checks.

To evaluate gains fairly against a base Agent on any paper set:
1. Supply identical raw input files, identical `case.json` / `task.md`, identical model, and identical request/time/token budgets to both the base Agent and the Skill-equipped Agent.
2. Run `benchmarks/eval_notes_benchmark.py --index doc_index.json --plan case_plan.json --candidate skill=... --candidate baseline=...` to compare 7 objective metrics under identical ground truth.

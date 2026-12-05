# Literature Structured Notes Skill (`literature-structured-notes`)

An Agent-callable Skill for transforming real scientific papers (single papers, multi-paper packs, 2-column IEEE PDFs, dense math/physics papers, scanned PDFs, Markdown, LaTeX, HTML/XML, DOCX, PPTX, XLSX) into **section-aligned (对得上), condition-preserving (留得住), source-verifiable (找得回), and reusable (用得上)** structured reading notes — engineered for **阅读10｜文献总结与结构化笔记** (`product-arena-06-6d8cf72b`).

---

## 1. Core Problems Solved

1. **对得上 (Native Section Alignment):** Reconstructs each paper's native section tree (`parse_and_index.py`), suppresses figure-panel titles and Table-of-Contents noise via layout geometry, preserves post-References appendices and 2-column XY-cut reading order, and audits per-document section coverage & order fidelity across all indexed documents (`verify_notes.py`).
2. **留得住 (Condition, Direction & Boundary Preservation):** Captures all six core scientific dimensions (checking both `paper_card` and multi-paper `paper_cards[]`; empty keys score `0/6`), binds every core finding to `quantitative_evidence`, `preconditions[]`, and `validity_boundary`, enforces rule-based per-finding semantic checks (token-boundary units, explicit polarity flips, comparative control swaps, dropped experimental regimes — without false alarms on `S_min`, `100K` steps, `(6,4288)` tuples, or covariate scaling clauses), and strictly separates `not_reported` from `cannot_determine`.
3. **找得回 (Verifiable Source Back-Linking & Independent Auditability):** Assigns canonical anchors (`[doc_id] p.{pdf_page} §{sec_id} ¶{para_idx}`, distinguishing physical `pdf_page` from journal `printed_page`), enforces strict declared `para_idx` quote matching with exact auto-relocation hints, reports `None`/`N/A` on zero denominators, cryptographically binds `verification_report.json` and rendered Markdown to exact `result.json` SHA-256 bytes, and embeds an independent re-verification CLI command inside rendered notes.
4. **用得上 (Zero-Truncation, Bilingual, Contract-Aware Reusable Outputs):** Enforces full recursive `output_contract` validation (no silent 50-item array truncation, strict `null` typing), renders zero-truncation bilingual Markdown (full finding cards with verbatim quotes & `validity_boundary`, dynamic custom/cross-paper comparison sections, retrievable source abbreviation/table/figure/equation index, clean strict-contract handling), horizontal 16-column comparable `paper_card.csv`, and searchable `knowledge_points.jsonl`.

---

## 2. Repository / Skill Directory Layout

```text
.
├── SKILL.md                                     # Agent-executable Skill specification (v5.0)
├── README.md                                    # Full user guide, dependencies, scope, lessons & changelog
├── GITHUB_URL.txt                               # Public GitHub repository URL
├── scripts/
│   ├── common.py                                # Stdlib text normalization, ref-safe numeric/unit checks, SHA-256 & binary preview validator
│   ├── prepare_case.py                          # One-shot Stage 1+2+3 CLI (--config supported) -> contract_checklist (with JSON skeleton) & reading_packet*
│   ├── inspect_case.py                          # Stage 1: Parse case.json & task.md, extract recursive output_contract, inventory inputs
│   ├── parse_and_index.py                       # Stage 2: Dual-backend PDF/XY-cut/superscript-table/figure-formula-gap/permission/time-budget-OCR indexer
│   ├── query_index.py                           # Stage 3: BM25, regex, section, page, element & synonym unreported-probe CLI
│   ├── merge_chunks.py                          # Stage 3b: Deterministic JSON chunk merger (prevents 16k truncation on long/multi-paper packs)
│   ├── finalize_notes.py                        # Stage 4: One-command R4 closure (preserves contracted subpaths & custom_sections.md)
│   ├── verify_notes.py                          # Stage 5: Full-contract, deadlock-safe strict semantics, same-page table units, multi-doc & binding verifier
│   ├── render_notes.py                          # Stage 6: Zero-truncation bilingual Markdown (with verbatim reconstructed tables), 16-col CSV & JSONL exporter
│   └── export_office.py                         # Optional Office exporter: .docx / .xlsx + real LibreOffice/PyMuPDF PDF/PNG previews when requested
├── templates/
│   ├── parser_config.default.json               # Reusable parser/layout/OCR/budget config with domain presets (arXiv, IEEE 2-col, scanned, thesis)
│   ├── result_default_schema.json               # Canonical JSON Schema for default structured reading notes
│   ├── structured_notes_template.md             # Reusable human-editable Markdown note template
│   └── paper_card_columns.json                  # Standardized 16-column cross-paper comparison schema
├── references/
│   ├── field_dictionary.md                      # Complete field dictionary, epistemic status taxonomy & verification modes
│   ├── anchor_spec.md                           # Canonical anchor syntax, strict para_idx rules & literal hit vs. semantic audit
│   ├── output_contract_guide.md                 # Handling strict (additionalProperties=false) vs. extensible output_contract schemas
│   ├── edge_case_playbook.md                    # Playbook for encrypted, permission-restricted, scanned/OCR, garbled, 2-col, ultra-long & conflict cases
│   └── design_rationale.md                      # Architecture, capability boundaries & isolated-directory evaluation methodology
├── examples/
│   ├── minimal_case_input.json                  # Illustrative synthetic case.json (NOT official contest test data)
│   ├── minimal_paper_excerpt.md                 # Illustrative synthetic mini-paper with sections, table, preconditions & internal conflict
│   ├── minimal_result_example.json              # Verified result.json generated on the synthetic mini-paper
│   ├── minimal_notes_example.md                 # SHA-256-bound v5.0 zero-truncation Markdown rendered via finalize_notes.py
│   ├── minimal_paper_card_example.csv           # Horizontal 16-column comparable paper card CSV
│   └── minimal_knowledge_points_example.txt     # Searchable JSONL-formatted knowledge points & findings example (.txt for Skill resource allowlist)
├── benchmarks/
│   ├── controlled_ab_report.md                  # Single-source equal-denominator Base vs. Skill v5.0 evaluation report & boundaries
│   ├── ab_benchmark_summary_v50.json            # Machine-readable canonical 4-case A/B summary (single v5.0.0 codebase)
│   ├── parser_gold_eval_v50.json                # Machine-readable A8 row-level parser gold-standard audit (3 public arXiv PDFs)
│   ├── claim_set.json                           # Pre-frozen 31-claim equal-denominator A/B gold standard
│   ├── public_selfcheck_cases.json              # Public synthetic 3-case self-check set (NOT official contest cases)
│   └── eval_notes_benchmark.py                  # Isolated-directory local diagnostic scorer (rejects shared candidate output dirs)
└── tests/
    └── run_self_tests.py                        # Standalone 25-scenario UTF-8 PASS/FAIL/SKIP automated regression suite
```

---

## 3. Dependencies & Backend Fallback Matrix

- **Mandatory:** Python **3.8+** (100% standard library — zero required pip packages).
- **Optional Runtime Backends (auto-detected via `common.probe_runtime_tools()`, never crash if absent):**

| Capability | Priority 1 (Recommended) | Priority 2 (Fallback) | Priority 3 (Minimal) | Degradation Behavior |
|---|---|---|---|---|
| **PDF Layout & Text** | `pymupdf` (`fitz`) — XY-cut 2-col, font geometry, superscript tables, figure-panel filter, PNG render | Poppler (`pdftotext -bbox-layout`, `pdfinfo`, `pdftoppm`) | `pypdf` / `PyPDF2` | Graceful text fallback; warns explicitly when layout/table geometry unavailable |
| **Scanned / Garbled OCR** | `pymupdf` + `tesseract` (`eng` + `chi_sim`) | `pdftoppm` + `tesseract` | Preview PNG only | Time-budget guard (`--ocr-reserve-s 60`); warns if `chi_sim` missing or `conf < 60` (`OCR_UNRELIABLE_VERIFY_PNG`) |
| **Non-PDF Formats** | Built-in stdlib parsers (`.md`, `.txt`, `.tex`, `.html`, `.xml`, `.docx`, `.pptx`, `.xlsx`, `.csv`, `.tsv`, `.json`) | — | Plain text | Zero external dependencies |
| **Office Previews** | LibreOffice (`soffice`) + `pdftoppm` | — | — | Only needed when `task.md` requests `.docx`/`.pptx`/`.xlsx`; binary PNG/PDF integrity verified |

```bash
# Optional local installation for full PDF + CJK OCR support:
pip install pymupdf
sudo apt-get install -y poppler-utils tesseract-ocr tesseract-ocr-chi-sim
```

---

## 4. Quickstart Walkthrough (Clean Empty Directory -> Full R4 Closure)

Try the complete pipeline end-to-end from an empty directory using the bundled synthetic example:

```bash
SKILL_DIR=/path/to/literature-structured-notes
DEMO_DIR=$(mktemp -d)
mkdir -p "$DEMO_DIR/input" "$DEMO_DIR/work" "$DEMO_DIR/output"

cp "$SKILL_DIR/examples/minimal_case_input.json" "$DEMO_DIR/input/case.json"
cp "$SKILL_DIR/examples/minimal_paper_excerpt.md" "$DEMO_DIR/input/minimal_paper_excerpt.md"

# Step 1. One-shot inspect + parse + contract checklist + anchor-tagged reading packet (using reusable parser config)
python3 "$SKILL_DIR/scripts/prepare_case.py" \
  --input-dir "$DEMO_DIR/input" \
  --work-dir "$DEMO_DIR/work" \
  --config "$SKILL_DIR/templates/parser_config.default.json"

# Step 2. Inspect contract_checklist.md & reading_packet.md, write grounded result.json
#         (for this demo, copy the verified synthetic example):
cp "$SKILL_DIR/examples/minimal_result_example.json" "$DEMO_DIR/output/result.json"

# Step 3. One-command R4 closure (draft render -> strict verify -> SHA-256 bound render -> verify-rendered):
python3 "$SKILL_DIR/scripts/finalize_notes.py" \
  --work-dir "$DEMO_DIR/work" \
  --output-dir "$DEMO_DIR/output"
```

### Run Automated Self-Tests & Controlled Benchmark Scorer
```bash
python3 tests/run_self_tests.py
python3 benchmarks/eval_notes_benchmark.py --index <doc_index.json> --plan <case_plan.json> \
  --candidate base=/path/dir_base/result.json \
  --candidate skill=/path/dir_skill/result.json --json
```

---

## 5. Controlled Benchmark Summary & Operational Lessons

See [`benchmarks/controlled_ab_report.md`](benchmarks/controlled_ab_report.md) (backed directly by in-package machine-readable files [`benchmarks/ab_benchmark_summary_v50.json`](benchmarks/ab_benchmark_summary_v50.json), [`benchmarks/parser_gold_eval_v50.json`](benchmarks/parser_gold_eval_v50.json), and [`benchmarks/claim_set.json`](benchmarks/claim_set.json)) for the complete single-version **v5.0.0**, same-model (`deepseek-flash`), same-corpus (public arXiv PDFs: *Attention* 15p, *ResNet* 12p 2-col IEEE, *Scaling Laws* 30p, plus a 3-PDF Chinese dual-page + OCR + AES-256 encrypted stress pack), same-budget (`64 req / 900 s / 16k tokens`), equal-denominator Base vs. Skill evaluation:
- **Equal-Denominator Fairness:** Non-standard Base schemas are canonicalized onto identical fields before scoring 31 frozen claims; genuinely omitted containers are reported as `unknown` rather than fake `0.0`.
- **Verifiability, Efficiency & Parser Precision:** Skill v5.0 delivers `100.0%` exact-page verbatim quote hits on the identical parsed index (eliminating Base's missed/drifted quotes), cuts total requests/wall-time/tokens by >50%, eliminates 16k output truncations via auto chunk planning (`merge_chunks.py`), passes `finalize_notes.py` strict gating (`0` errors, `0` high-severity warnings, `companion_sha256` bound) across all 4 cases, and achieves `100.0%` section recall (`0` FN / `0` checked FP) and `100.0%` table-cell recall on the 3-paper row-level parser gold standard.
- **Key Operational Lessons Built Into v5.0:**
  1. Auto-emit a deterministic chunk plan (`<= 10` sections per chunk + `merge_chunks.py`) in `contract_checklist.md` whenever total sections exceed 12 to eliminate 16,384-token response truncations and quote-escaping `JSONDecodeError` retries.
  2. Keep `key_findings` and `sections` strictly locally anchored while distinguishing corpus-verified cross-section numbers in macro overview summaries (`paper_card`/`comparison`, tagged `low`) from genuinely ungrounded numbers.
  3. Permit same-domain complementary/trade-off metric pairs (`error_loss <-> accuracy_score <-> latency_cost`), same-page cross-block quote spans, ablation labels `(A)/(B)`, and model option suffixes (`ResNet-34 A`) while keeping strict rejection of cross-domain metric swaps, magnitude swaps, polarity flips, control swaps, wrong-row cell swaps, and off-by-one paragraph shifts.
  4. Preserve contracted output subdirectories (`/app/output/reports/notes.md`), support full pure-stdlib `.pptx`/`.xlsx` supplementary inputs, and verify 100% pure-English rendering when `output_language="en"`.

---

## 6. Applicable Scope, Non-Goals & Maintenance

- **Best Fit:** Academic journal/conference papers, arXiv preprints, technical reports, supplementary `.xlsx`/`.pptx` decks/tables, multi-paper comparison packs, and structured literature extraction workflows requiring section alignment, condition preservation, and auditable source back-links.
- **Explicit Non-Goals / Human-Review Boundaries:** Does NOT fabricate answers for password-encrypted or copy-restricted unreadable PDFs (`encrypted_pdf` / `permission_restricted`), does NOT visually digitize curve-only plot values without disclosure (`FIGURE/FORMULA EXTRACTION GAPS`), and flags all OCR-derived content (`ocr_confidence < 80` or `OCR_UNRELIABLE_VERIFY_PNG`) and subtle domain negations for human verification (`needs_human_review`).
- **Version:** `5.0.0`
- **Verification Scope Notice (A10):** Automated test passes apply strictly to the tested environment, Python version, installed backend matrix (explicitly reporting `PASS / FAIL / SKIP` separately when optional `pymupdf` / `tesseract` / `chi_sim` / `soffice` are absent), and local benchmark corpus; rule-based semantic audits catch explicit unit, cross-domain metric-family, negation, polarity, control-swap, table-row, and unanchored-finding defects, while nuanced scientific reasoning still requires Agent reread / human review.
- **Changelog Summary:**
  - `v5.0.0`: Fixed same-page cross-block quote verification self-contradiction (`¶N -> ¶N`); eliminated remaining semantic false positives on ML complementary/trade-off metrics (`error<->accuracy<->compute`), ablation labels `(A)/(B)`, and option suffixes (`ResNet-34 A`); preserved contracted output subdirectories & fixed `Optional` import in `finalize_notes.py`; added pure-stdlib `.pptx` & `.xlsx` parsers in `parse_and_index.py`; added deterministic `merge_chunks.py` + auto chunk plans in `prepare_case.py`; tiered macro-synthesis cross-section numbers honestly as `low` while keeping finding/section audits 100% locally strict; verified 100% pure-English rendering + 25 automated regression tests.
  - `v4.4.0`: Eliminated table-row mismatch false positives on citation-bracketed comparative rows (`ConvS2S Ensemble [9]`) and same-page multi-table subjects (`ResNet-152` Table 3 vs Table 4) while keeping strict single-row wrong-cell rejection; added strict same-dimension time-unit aliases (`h`/`hours`, `min`/`minutes`, `s`/`seconds`); fixed 4 numeric extraction/grounding edge cases (`newstest2014`, `4.5M`, `2023-2024` ranges, PDF-flattened `3.1×10^8` & power-law `-0.095`); tightened chunked/JSON-safe write guidance in `SKILL.md`; bundled self-contained machine-readable benchmark JSONs in `benchmarks/` + Test 23 regression coverage.
  - `v4.3.0`: Windows UTF-8 stdio reconfiguration across all CLIs & test subprocesses (A1); semantic identity audits (`unanchored_finding` explicit rejection, metric-family swap, negation/significance flip, table-row/wrong-cell attribution + 6 mutation tests, A4); severity-classified warning policy with high-warning blocking gate (A5); full CSV column/row-count & JSONL orphan-record companion verification + `companion_sha256` binding (A6); scoped verification phrasing (A10).
  - `v4.2.0`: Deadlock-safe strict-schema precondition check & same-page table/equation unit pool in `verify_notes.py`; auto-detected custom companion filenames + `custom_sections.md` preservation + verbatim reconstructed source table snapshots in `render_notes.py`/`finalize_notes.py`; optional `export_office.py` (`.docx`/`.xlsx` + real PDF/PNG preview); deepened scientific argumentative-spine & anti-probing/anti-truncation workflow in `SKILL.md`.
  - `v4.1.0`: Zero-truncation bilingual Markdown renderer (full finding cards, custom/cross-paper sections, source index, independent re-verification block); reusable `templates/parser_config.default.json` (`--config`); `permission_restricted` & `figure_formula_gaps` detection; `100K`/covariate/`paper_cards[]`/`S_min`/`(6,4288)` fixes from live `deepseek-flash` runs; full 4-artifact examples & `benchmarks/controlled_ab_report.md`.
  - `v4.0.0`: One-command `finalize_notes.py` R4 closure, PyMuPDF superscript visual table restoration, anti-waste guardrails & quick-card checklist.
  - `v3.0.0`: R1–R9 architecture overhaul (semantic R3 audit, cryptographic SHA-256 report binding, full recursive contract validation, time-budget OCR guard, figure-panel filtering).
- **Target Standard:** Agent Skills (`SKILL.md`) / Harbor Runtime Contract (`reading-10`)
- **License:** MIT

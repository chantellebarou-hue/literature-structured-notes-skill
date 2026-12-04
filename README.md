# Literature Structured Notes Skill (`literature-structured-notes`)

An Agent-callable Skill for transforming real scientific papers into **section-aligned, condition-preserving, evidence-anchored, and reusable structured reading notes** — built for **阅读10｜文献总结与结构化笔记** (`product-arena-06-6d8cf72b`).

---

## 1. Core Problems Solved

1. **对得上 (Section Alignment):** Reconstructs each paper's native section tree (`parse_and_index.py`), suppresses figure-panel titles and Table-of-Contents noise via layout geometry (with audit logs), preserves original section order and inter-section argumentation flow, and measures per-document section coverage & order fidelity across all indexed documents (`verify_notes.py`).
2. **留得住 (Condition, Direction & Boundary Preservation):** Captures all six core scientific elements (non-empty check — empty keys score `0/6`), binds findings to qualifying preconditions and validity boundaries, enforces per-finding blind reread checks `(subject, comparator, metric, unit, direction, conditions)` + automated semantic consistency audits (`verify_notes.py`), and separates `not_reported` (verified via synonym probes on fully readable text) from `cannot_determine` (unread/encrypted/illegible).
3. **找得回 (Verifiable Source Back-Linking):** Assigns canonical anchors (`[doc_id] p.{pdf_page} §{sec_id} ¶{para_idx}`, distinguishing `pdf_page` from `printed_page`), enforces strict declared `para_idx` matching with exact relocation hints on drift, reports `None`/`N/A` on zero denominators (never inflating `0/0` to `1.0`), and cryptographically binds `verification_report.json` and rendered Markdown to exact `result.json` SHA-256 bytes.
4. **用得上 (Reusable, Contract-Aware Outputs):** Enforces full recursive `output_contract` validation (no silent 50-item array truncation, strict `null` checking, explicit unvalidated-boundary reporting), distinguishes contract-omitted fields (`— (not requested by output_contract)`) from paper-unreported fields (`not_reported`), and deterministically exports Markdown (YAML frontmatter), 16-column Paper Card CSV, and searchable Knowledge Points JSONL (`render_notes.py`).

---

## 2. Repository / Skill Directory Layout

```text
.
├── SKILL.md                              # Agent-executable Skill specification v3.0
├── README.md                             # Documentation, empty-dir walkthrough, dependencies & boundaries
├── GITHUB_URL.txt                        # Public GitHub repository link
├── scripts/
│   ├── common.py                         # Stdlib text normalization, numeric/unit matching, SHA-256 & real PDF/PNG preview check
│   ├── prepare_case.py                   # One-shot Stage 1+2+3 runner -> contract_checklist, quality-gated & budget-split reading_packet*
│   ├── inspect_case.py                   # Stage 1: Parse /input/case.json & task.md, extract output_contract, scan inputs
│   ├── parse_and_index.py                # Stage 2: Dual-backend PDF/visual-table/figure-filter/time-budget-OCR & multi-format indexer
│   ├── query_index.py                    # Stage 3: BM25, regex, section, page, element, and unreported-probe query CLI
│   ├── verify_notes.py                   # Stage 5: Full-contract, strict-anchor, semantic R3, multi-doc, preview & rendered-binding verifier
│   └── render_notes.py                   # Stage 6: Cryptographically-bound, contract-aware Markdown / CSV / JSONL exporter
├── references/
│   ├── field_dictionary.md               # Full field dictionary, epistemic status taxonomy, and verification modes
│   ├── anchor_spec.md                    # Canonical anchor syntax, strict para_idx rules, and literal quote-hit vs. semantic audit
│   ├── output_contract_guide.md          # Handling strict (additionalProperties=false) vs. extensible output_contract schemas
│   ├── edge_case_playbook.md             # Handling encrypted, scanned/OCR, garbled, multi-column, budget-capped & conflicting inputs
│   └── design_rationale.md               # Architecture, capability boundaries, and isolated-directory evaluation methodology
├── templates/
│   ├── result_default_schema.json        # Canonical JSON Schema for default structured reading notes
│   ├── structured_notes_template.md      # Reusable Markdown reading-note template
│   └── paper_card_columns.json           # Standardized cross-paper comparison schema
├── examples/
│   ├── minimal_case_input.json           # Illustrative synthetic case.json (NOT formal contest test data)
│   ├── minimal_paper_excerpt.md          # Illustrative synthetic mini-paper with sections, table, preconditions & conflict
│   ├── minimal_result_example.json       # Illustrative verified result.json generated on the synthetic mini-paper
│   └── minimal_notes_example.md          # Illustrative SHA-256-bound rendered Markdown notes from render_notes.py
├── benchmarks/
│   ├── public_selfcheck_cases.json       # Public synthetic 3-case self-evaluation set (NOT official contest cases)
│   └── eval_notes_benchmark.py           # Isolated-directory local diagnostic scorer (rejects shared candidate output dirs)
└── tests/
    └── run_self_tests.py                 # Standalone 20-scenario PASS/FAIL/SKIP automated regression suite
```

---

## 3. Dependencies & Runtime Compatibility

- **Required:** Python **3.8+** (standard library only — all scripts run with zero mandatory pip packages).
- **Automatically detected & leveraged when available:**
  - **PDF layout extraction (priority cascade):**
    1. `pymupdf` (`fitz` — zonal XY-cut multi-column reading order, font geometry, figure-panel filtering, span-intact visual table reconstruction, PNG rendering)
    2. Poppler CLI (`pdftotext -bbox-layout`, `pdfinfo`, `pdftoppm`)
    3. `pypdf` / `PyPDF2` (pure-Python fallback)
  - **OCR fallback for scanned / garbled-font PDFs:** `tesseract` (inspects `tesseract --list-langs` at runtime; warns honestly if a needed language pack such as `chi_sim` is absent; guards time budget with `--ocr-reserve-s 60`) + `pymupdf` or `pdftoppm`.
  - **Office / preview rendering (optional, only if editable outputs are requested):** LibreOffice (`soffice`) + `pdftoppm`.
- **Optional local installation:**
  ```bash
  pip install pymupdf
  # System packages (Debian/Ubuntu):
  sudo apt-get install -y poppler-utils tesseract-ocr tesseract-ocr-chi-sim
  ```

---

## 4. Empty-Directory Walkthrough (Exact 5-Step Closure)

Try the complete pipeline from a **clean empty directory** copying ONLY the synthetic input (`examples/minimal_case_input.json` and `examples/minimal_paper_excerpt.md`):

```bash
SKILL_DIR=/path/to/literature-structured-notes
DEMO_DIR=$(mktemp -d)
mkdir -p "$DEMO_DIR/input" "$DEMO_DIR/work" "$DEMO_DIR/output"

cp "$SKILL_DIR/examples/minimal_case_input.json" "$DEMO_DIR/input/case.json"
cp "$SKILL_DIR/examples/minimal_paper_excerpt.md" "$DEMO_DIR/input/minimal_paper_excerpt.md"

# Step 1. One-shot inspect + parse + contract checklist + anchor-tagged reading packet
python3 "$SKILL_DIR/scripts/prepare_case.py" \
  --input-dir "$DEMO_DIR/input" --work-dir "$DEMO_DIR/work" --ocr auto --time-budget-s 240 --ocr-reserve-s 60

# Step 2. Inspect contract_checklist.md & reading_packet.md, perform per-finding reread audit,
#         and save result.json (for this demo, copy the illustrative verified result):
cp "$SKILL_DIR/examples/minimal_result_example.json" "$DEMO_DIR/output/result.json"

# Step 3. Draft render companion outputs (NO --report flag -> never reads stale reports!)
python3 "$SKILL_DIR/scripts/render_notes.py" \
  --result "$DEMO_DIR/output/result.json" \
  --index "$DEMO_DIR/work/doc_index.json" \
  --plan "$DEMO_DIR/work/case_plan.json" \
  --md-out "$DEMO_DIR/output/structured_notes.md" \
  --csv-out "$DEMO_DIR/output/paper_card.csv" \
  --jsonl-out "$DEMO_DIR/output/knowledge_points.jsonl"

# Step 4. Strict verification (binds case_id + exact result.json SHA-256 into verification_report.json)
python3 "$SKILL_DIR/scripts/verify_notes.py" \
  --result "$DEMO_DIR/output/result.json" \
  --index "$DEMO_DIR/work/doc_index.json" \
  --plan "$DEMO_DIR/work/case_plan.json" \
  --output-dir "$DEMO_DIR/output" \
  --report "$DEMO_DIR/work/verification_report.json" \
  --strict

# Step 5. Final render bound to THIS report + verify rendered consistency (--verify-rendered)
python3 "$SKILL_DIR/scripts/render_notes.py" \
  --result "$DEMO_DIR/output/result.json" \
  --index "$DEMO_DIR/work/doc_index.json" \
  --plan "$DEMO_DIR/work/case_plan.json" \
  --report "$DEMO_DIR/work/verification_report.json" \
  --md-out "$DEMO_DIR/output/structured_notes.md" \
  --csv-out "$DEMO_DIR/output/paper_card.csv" \
  --jsonl-out "$DEMO_DIR/output/knowledge_points.jsonl"

python3 "$SKILL_DIR/scripts/verify_notes.py" \
  --result "$DEMO_DIR/output/result.json" \
  --index "$DEMO_DIR/work/doc_index.json" \
  --plan "$DEMO_DIR/work/case_plan.json" \
  --output-dir "$DEMO_DIR/output" \
  --report "$DEMO_DIR/work/verification_report.json" \
  --strict --verify-rendered
```

### Run Automated Self-Tests & Isolated Benchmark Scorer
```bash
python3 tests/run_self_tests.py
python3 benchmarks/eval_notes_benchmark.py --index <doc_index.json> --plan <case_plan.json> \
  --candidate cand_a=/path/dir_a/result.json \
  --candidate cand_b=/path/dir_b/result.json
```

---

## 5. Scope, Limitations & Verification Boundaries

- **Programmatically Audited (`verify_notes.py`):** Full recursive `output_contract` compliance (no silent 50-item truncation; strict `null` typing; explicit reporting of depth/unsupported JSON Schema boundaries), per-document native section coverage & ordering across all docs, strict declared `para_idx` anchor checking with relocation hints, literal quote text-hit matching, rule-based per-finding semantic checks (token-boundary units, explicit polarity flips, comparative control swaps, dropped experimental conditions), numeric grounding (reporting `N/A` on zero denominators), non-empty 6-dimension coverage, SHA-256 report-to-Markdown binding, and real binary PDF/PNG Office preview validation.
- **Requires Agent Reread / Human Expert Review (`needs_human_review`):** Complex negations or subtle domain claims beyond rule-based polarity checks; **ALL OCR-derived items** (mandatory page-image review when `ocr_confidence < 80`, plus visual verification of numbers/units even when `ocr_confidence >= 80`); multi-level/degraded tables marked `verify_raw_page`; complex garbled math/chemical structures; figure-only plotted numbers; and adjudicating genuine contradictions within the source paper.
- **Hard Refusal / Partial Boundaries:** Password-protected/encrypted PDFs without credentials, empty/corrupted files, missing OCR language packs on scanned pages, and budget-skipped pages (`partial_time_budget`) are NEVER fabricated — the pipeline explicitly reports `status: "cannot_determine"` or `"partial"` with exact unread pages and takeover coordinates.

---

## 6. Version & Maintenance

- **Version:** `3.0.0`
- **Target Standard:** Agent Skills (`SKILL.md`) / Harbor Runtime Contract (`reading-10` — 文献总结与结构化笔记)
- **License:** MIT

# Literature Structured Notes Skill (`literature-structured-notes`)

An Agent-callable Skill for transforming real scientific papers into **section-aligned, condition-preserving, evidence-anchored, and reusable structured reading notes** — built for **阅读10｜文献总结与结构化笔记** (`product-arena-06-6d8cf72b`).

---

## 1. Core Problems Solved

Standard LLM paper summaries frequently fail on four critical axes of scientific reading. This Skill addresses all four systematically with deterministic tooling + structured verification:

1. **对得上 (Section Alignment):** Reconstructs the paper's actual native section tree (`parse_and_index.py`) instead of flattening everything into a generic summary template, preserving original section order and inter-section argumentation flow, and scoring section coverage & order fidelity quantitatively (`verify_notes.py`).
2. **留得住 (Condition & Boundary Preservation):** Captures all six core scientific elements (Research Question, Data/Materials, Method & Preconditions, Condition-Bound Key Findings, Conclusions, Limitations & Validity Boundaries) while explicitly binding quantitative findings to their qualifying preconditions and auditing unreported items via batch corpus probes (`query_index.py --check-unreported`).
3. **找得回 (Verifiable Source Back-Linking):** Assigns every paragraph a deterministic canonical anchor (`[doc_id] p.{pdf_page} §{sec_id} ¶{para_idx}`, distinguishing `pdf_page` from `printed_page`) and programmatically verifies EVERY anchor, verbatim quote (exact, ligature/hyphen-normalized, and `...` ellipsis-bridged), and extracted numerical quantity back to source text — with automatic relocation hints whenever a quote drifts across pages.
4. **用得上 (Reusable & Comparable Outputs):** Produces canonicalized, deduplicated Knowledge Points (handling terms, symbols, and abbreviations), strictly honors custom `/input/case.json` `output_contract` schemas, and deterministically renders reusable Markdown notes (Obsidian/Logseq/Notion YAML frontmatter), comparison-ready Paper Card CSV, and searchable Knowledge Points JSONL (`render_notes.py`).

---

## 2. Repository / Skill Directory Layout

```text
.
├── SKILL.md                              # Agent-executable Skill specification v2.0 (YAML frontmatter + lean 5-step loop)
├── README.md                             # Complete documentation, architecture, installation, usage, and maintenance guide
├── GITHUB_URL.txt                        # Public GitHub repository link
├── scripts/
│   ├── common.py                         # Zero-dependency shared text normalization, numeric extraction, and tool probing
│   ├── prepare_case.py                   # One-shot Stage 1+2+3 accelerator -> contract_checklist, draft_skeleton, reading_packet
│   ├── inspect_case.py                   # Stage 1: Parse /input/case.json & task.md, extract output_contract, scan inputs
│   ├── parse_and_index.py                # Stage 2: Dual-backend PDF/three-line-table/OCR/MD/LaTeX/HTML/XML/DOCX parser & indexer
│   ├── query_index.py                    # Stage 3: BM25, regex, section, page, element, and unreported-probe query CLI
│   ├── verify_notes.py                   # Stage 5: Deep-contract, page-range/4-tier quote, numeric, precondition & dedup verifier
│   └── render_notes.py                   # Stage 6: Deterministic Markdown / CSV / JSONL exporter
├── references/
│   ├── field_dictionary.md               # Full field dictionary, epistemic status taxonomy, and verification modes
│   ├── anchor_spec.md                    # Canonical anchor syntax, dual-page rules, and 4-tier quote matching spec
│   ├── output_contract_guide.md          # Adapting cleanly to custom/strict case.json output_contract schemas
│   ├── edge_case_playbook.md             # Handling scanned, encrypted, multi-column, garbled, ultra-long & conflicting inputs
│   └── design_rationale.md               # Base-agent failure analysis, v2.0 architectural gains, and capability boundaries
├── templates/
│   ├── result_default_schema.json        # Canonical JSON Schema for default structured reading notes
│   ├── structured_notes_template.md      # Reusable Markdown reading-note template
│   └── paper_card_columns.json           # Standardized cross-paper comparison schema
├── examples/
│   ├── minimal_case_input.json           # Illustrative synthetic case.json (NOT formal test data)
│   ├── minimal_paper_excerpt.md          # Illustrative synthetic mini-paper with sections, table, preconditions & conflict
│   ├── minimal_result_example.json       # Illustrative verified result.json generated on the synthetic mini-paper
│   └── minimal_notes_example.md          # Illustrative rendered Markdown notes from render_notes.py
├── benchmarks/
│   ├── public_selfcheck_cases.json       # Public synthetic 3-case self-evaluation set (NOT official contest cases)
│   └── eval_notes_benchmark.py           # Fair side-by-side 7-metric comparison scorer for Base vs. Skill outputs
└── tests/
    └── run_self_tests.py                 # Standalone 15-scenario automated regression & edge-case test suite
```

---

## 3. Dependencies & Runtime Compatibility

- **Required:** Python **3.8+** (standard library only — every script runs with zero mandatory pip packages!).
- **Automatically detected & leveraged when available in the environment:**
  - **PDF layout extraction (priority cascade):**
    1. `pymupdf` (`fitz`, recommended for exact multi-column XY-cut geometry, font-size heading detection, embedded TOC, table extraction, and PNG rendering)
    2. Poppler CLI (`pdftotext -bbox-layout`, `pdfinfo`, `pdftoppm`)
    3. `pypdf` / `PyPDF2` (pure-Python fallback)
  - **OCR fallback for scanned / garbled-font PDFs:** `tesseract` (automatically detects installed language packs via `tesseract --list-langs`, e.g., `chi_sim+eng` or `eng`) + `pymupdf` or `pdftoppm`.
  - **Office / preview rendering (optional, only if editable outputs are requested):** LibreOffice (`soffice`) + `pdftoppm`.
- **Optional local installation (if running outside the preconfigured container):**
  ```bash
  pip install pymupdf
  # System packages (Debian/Ubuntu):
  sudo apt-get install -y poppler-utils tesseract-ocr tesseract-ocr-chi-sim
  ```

---

## 4. Quick Start (Standalone CLI or Agent Invocation)

### Agent Invocation
Install this folder as a Skill (e.g., `/skills/weekly-skill`, `~/.claude/skills/literature-structured-notes`, or your framework's skill directory). The Agent triggers via `SKILL.md` whenever asked to summarize a paper into structured notes, extract a paper card or knowledge points, or back-link claims to source evidence.

### Standalone Pipeline Invocation (v2.0 One-Shot Flow)
```bash
SKILL_DIR=/path/to/literature-structured-notes

# 1. One-shot inspect + dual-backend/three-line-table/OCR parse + contract scaffold + unified reading_packet.md
python3 "$SKILL_DIR/scripts/prepare_case.py" --input-dir /input --work-dir /app/work --ocr auto

# 2. Optional targeted unreported-item probe or appendix search
python3 "$SKILL_DIR/scripts/query_index.py" --index /app/work/doc_index.json \
  --check-unreported "limitation|threat,random seed,code availability"

# 3. (Agent reads /app/work/reading_packet.md & contract_checklist.md, writes /app/output/result.json)

# 4. Deterministically render reusable Markdown, CSV Paper Card, and JSONL Knowledge Points
python3 "$SKILL_DIR/scripts/render_notes.py" \
  --result /app/output/result.json \
  --index /app/work/doc_index.json \
  --md-out /app/output/structured_notes.md \
  --csv-out /app/output/paper_card.csv \
  --jsonl-out /app/output/knowledge_points.jsonl

# 5. Programmatically verify deep contract, sections, anchors, page-range/4-tier quotes, numbers & preconditions
python3 "$SKILL_DIR/scripts/verify_notes.py" \
  --result /app/output/result.json \
  --index /app/work/doc_index.json \
  --plan /app/work/case_plan.json \
  --output-dir /app/output \
  --report /app/work/verification_report.json \
  --strict
```

### Run Automated Self-Tests & Fair-Comparison Benchmark Harness
```bash
python3 tests/run_self_tests.py
python3 benchmarks/eval_notes_benchmark.py --index <doc_index.json> --plan <case_plan.json> \
  --candidate skill=<skill_result.json> --candidate baseline=<base_result.json>
```

---

## 5. Scope, Limitations & Verification Boundaries

- **Machine-Verifiable (`machine_verified`):** Contract schema compliance, native section coverage & ordering, anchor existence (`doc_id`, `pdf_page`, `sec_id`, `para_idx`), 4-tier verbatim/ellipsis quote matching, numeric token presence in cited blocks, abbreviation/knowledge-point deduplication, and OCR/garbled/encryption status consistency.
- **Requires Human Expert Review (`needs_human_review`):** Low-confidence OCR passages (`ocr_confidence < 75`), complex multi-line mathematical derivations with lost font glyphs, figure-only plotted numbers not repeated in text/tables, nuanced scientific validity/methodology critiques, and resolving genuine contradictions between tables and prose.
- **Hard Refusal Boundaries:** Password-protected/encrypted PDFs without credentials, empty/corrupted files, and illegible scanned pages without OCR cannot be fabricated — the pipeline explicitly reports `status: "cannot_determine"` or `"partial"` with exact takeover coordinates.

---

## 6. Version & Maintenance

- **Version:** `2.0.0`
- **Target Standard:** Agent Skills (`SKILL.md`) / Harbor Runtime Contract (`reading-10` — 文献总结与结构化笔记)
- **License:** MIT (open for reuse, adaptation, and community extension)

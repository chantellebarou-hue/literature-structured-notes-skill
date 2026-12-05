---
name: literature-structured-notes
description: Transform real scientific papers (PDF, scanned PDF, multi-column PDF, Markdown, LaTeX, HTML/XML, DOCX, PPTX, XLSX, multi-paper packs) into section-aligned (对得上), condition-preserving (留得住), source-verifiable (找得回), and reusable (用得上) structured reading notes. Uses one-shot layout/figure-panel/superscript-table/time-budget-OCR preparation, reusable parser config, auto chunked JSON assembly, full-contract validation, per-finding semantic direction/group/unit/condition verification, optional Office (.docx/.xlsx) + preview export, and one-command cryptographically bound zero-truncation bilingual Markdown/CSV/JSONL closure. Trigger for 文献总结与结构化笔记, 论文卡片, 章节摘要, 知识点提取, 原文回链, or structured academic literature reading.
---

# Literature Structured Notes v5.0 (Deep Scientific Rigor, Fast & Verified)

Deliver **publication-grade, source-grounded, semantically verified structured reading notes** cleanly inside **15–24 requests** (well within the 64 requests / 900 s / 16,384 tokens budget), strictly bound to real input files, native section structure, and exact page/section/paragraph anchors.

---

## 0. Hard Rules & Anti-Waste Guardrails

1. **NEVER read `scripts/*.py`, `templates/*`, `examples/*`, or `references/*` during a standard run — AND NEVER build dummy `/tmp/calib.json` files to probe `verify_notes.py`!** Every required field, JSON skeleton, core section ID, anchor format, and warning is already printed in `/app/work/contract_checklist.md` and `/app/work/reading_packet*.md`. Write your REAL `/app/output/result.json` once and run `finalize_notes.py`.
2. **NEVER re-extract born-digital PDFs with ad-hoc `pymupdf`/`pdftotext` scripts** unless a specific table is explicitly flagged `degraded_verify_raw_page`. Reconstructed tables already restore superscripts (`10^18`, `n^2`), multi-level headers, and merged-cell notes (`[spans cols ...]`), and are auto-embedded into rendered Markdown.
3. **Honor `/input/task.md` & `/app/work/contract_checklist.md` First.** Preserve exact `case_id`, required file paths (custom `.md`/`.csv`/`.jsonl` names are auto-detected by `finalize_notes.py`), nested field names, types, nullability, and enums. If `additionalProperties: false` is set, emit ONLY contracted keys in `/app/output/result.json`. If `task.md` asks for custom Markdown analysis sections (e.g. lab Q&A, reproduction checklist), write them to `/app/work/custom_sections.md` and `finalize_notes.py` will preserve them inside the rendered note automatically!
4. **Actual Files Are Ground Truth.** If `case.json` domain/title labels disagree with actual file content (`LABEL MISMATCH ALERTS`), ground 100% in actual files and disclose the discrepancy in `conflicts`/`uncertainty` (and `label_mismatch_detected: true` if contracted).
5. **Deep Scientific Reading — Not Mechanical Summarization (对得上 + 留得住).**
   - Reconstruct the paper's **real argumentative spine**: *Research Gap → Core Mechanism & Equations (with variable symbol definitions/units) → Quantitative Experimental Evidence (baselines, controls, ablations, error bars `±`, `p`-values/CIs, sample sizes `n`) → Failure Modes & Validity Boundaries → Actionable Takeaways*.
   - Match EVERY indexed document's Core Sections list in native order. Every core finding must bind **Claim + Quantitative Evidence (or explicit `"not_reported"`/`"qualitative_only"`) + Qualifying Preconditions + Validity Boundary**. Rule-based verification automatically audits unit boundaries, metric-family identity, explicit negation/polarity inversions, comparative control swaps, table-row/cell attribution, unanchored findings, and experimental conditions; subtle domain nuances and multi-step derivations still require Agent reread / human review (`needs_human_review`). (If a strict schema forbids a `preconditions` key, keep all conditions inline in `claim`/`quantitative_evidence`.)
   - Distinguish **author-acknowledged limitations** from **methodologically observable gaps** (`unreported_items` + `uncertainty`).
6. **Strict Epistemic, Figure/Formula & OCR Honesty.**
   - `epistemic_status`: `reported` | `inferred_from_source` | `not_reported` (only after `query_index.py --check-unreported` synonym probe AND full readable text!) | `cannot_determine` (encrypted/permission-restricted/illegible/garbled/unread budget-skipped pages/curve-only plot values) | `conflicting` (quote BOTH sides & anchors).
   - `verification_mode`: `machine_verified` | `source_grounded_interpretive` | `needs_human_review` (**ALL OCR items retain OCR provenance; `ocr_confidence < 80` mandates page-image review, `OCR_UNRELIABLE_VERIFY_PNG` mandates marking illegible spans `cannot_determine`, and high-confidence OCR numbers/units still require visual check**).
   - **Always keep `verbatim_quote` in the source paper's original unmodified language** (10–30 words / 15–60 CJK chars) matching the declared `para_idx` (or omit `para_idx` when citing a whole reconstructed table row on `pdf_page`).

---

## 1. Resolve `SKILL_DIR`

```bash
if [ -d "/skills/weekly-skill/scripts" ]; then
  SKILL_DIR="/skills/weekly-skill"
else
  SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-.}")" && pwd)"
fi
```

---

## 2. Lean 4-Step Execution Workflow (Target: 15–24 Requests Total)

### Step 1 — One-Shot Preparation (1 Call)

```bash
python3 "$SKILL_DIR/scripts/prepare_case.py" --input-dir /input --work-dir /app/work --config "$SKILL_DIR/templates/parser_config.default.json"
```

Outputs `/app/work/contract_checklist.md` (recursive contract + Anchor Quick-Card + minimal valid JSON shape) and `/app/work/reading_packet*.md` (Core Sections list, quality-gated tables with superscripts, figures, equations, abbreviations, sample-size signals, `FIGURE/FORMULA EXTRACTION GAPS`, and any `unread_pages`).

### Step 2 — Read Contract, Reading Packet(s) & Run 1 Unreported Probe

1. Read `/input/task.md` and `/app/work/contract_checklist.md`.
2. Read `/app/work/reading_packet.md` (or `reading_packet_index.md` + `reading_packet_part*.md`; if `> 6` parts on an ultra-long paper, read core sections first and query dense appendices on-demand via `query_index.py` so you start Step 3 well before Turn 18).
3. Run ONE batch unreported probe before claiming any item is `not_reported`:
   ```bash
   python3 "$SKILL_DIR/scripts/query_index.py" --index /app/work/doc_index.json \
     --check-unreported "limitation|threat|weakness,code|github|repository,random seed|hyperparameter,ethics|IRB,funding|conflict of interest"
   ```

### Step 3 — Compact Per-Finding Audit & High-Density `result.json` (Zero 16k Truncation & Zero Escape Errors!)

1. Write a **compact** Markdown audit table (≤ 20 lines, ~1 KB) to `/app/work/finding_audit.md` verifying every core finding's `(ID | Subject | Comparator | Metric & Exact Unit | Direction | Conditions | Anchor | Verdict)` against the cited source paragraph/table.
2. **Strict Anti-Truncation & JSON-Safe Write Rule (CRITICAL — saves 60–120 s & prevents `JSONDecodeError`!):**
   - Keep `/app/output/result.json` **dense, concrete, and non-redundant: 25–45 KB for single papers (≤ 65 KB for multi-paper)** — use 1–2 concise verbatim quotes (10–30 words) per item instead of repeating the same 40-word quote across every field!
   - Cover EVERY Core Section concisely (2–3 mechanism/result-specific bullets + 1 exact anchor/quote), 8–12 highest-impact condition-bound `key_findings` (preserving key table baselines/deltas/significance/equation symbols), and 10–15 deduplicated `knowledge_points`.
   - **Anchor every synthesized number**: whenever a `paper_card` summary or multi-page `key_finding` synthesizes numbers from multiple tables/sections (e.g., Table 2 on p.8 + Table 3 on p.9), include ALL corresponding page/paragraph anchors in that item's `anchors[]` (keep `paper_card` summaries focused on high-level overview rather than dumping 20 unanchored hyperparameters already covered in `sections[]`).
   - For multi-paper packs, populate `paper_cards[]` (1 entry per paper) AND a `comparison` object capturing cross-paper synthesis (rendered automatically in Markdown!).
   - **MANDATORY Auto Chunk Plan & `merge_chunks.py` (NEVER exceed ~15 KB / ≤ 10 sections per `write_file` call!)**:
     - Whenever `/app/work/contract_checklist.md` prints an **`AUTO CHUNK WRITE PLAN`** (`> 12` core sections or multi-paper packs), FOLLOW IT EXACTLY: write `/app/work/chunk_meta.json`, `/app/work/chunk_sec_1.json` (≤10 sections), `/app/work/chunk_sec_2.json` (≤10 sections)..., `/app/work/chunk_findings.json`, and merge in 1 call via `python3 "$SKILL_DIR/scripts/merge_chunks.py" --inputs ... --out /app/output/result.json`! (Alternatively write via a short Python script using `json.dump(..., ensure_ascii=False, indent=2)` so embedded quotation marks inside Chinese/English quotes NEVER cause `JSONDecodeError`.) This guarantees **0** 16,384-token truncations and **0** quote-escaping failures.
   - On encrypted, permission-restricted, empty, illegible, or `partial_time_budget` inputs (`unread_pages` non-empty), NEVER fabricate — set `status` honestly (`cannot_determine` or `partial`) and disclose exact errors/unread pages/takeover steps in `status_reason` + `uncertainty`.

### Step 4 — One-Command Cryptographic Closure (1 Call -> Finish Immediately!)

```bash
python3 "$SKILL_DIR/scripts/finalize_notes.py" --work-dir /app/work --output-dir /app/output
```

*(ONLY if `task.md` explicitly requests editable `.docx` or `.xlsx` deliverables, run `python3 "$SKILL_DIR/scripts/export_office.py" --result /app/output/result.json --docx-out /app/output/<name>.docx --render-preview` BEFORE `finalize_notes.py` so real PDF/PNG previews are generated and verified automatically!)*

In **1 command (~0.4 s)**, `finalize_notes.py` auto-detects contracted filenames, preserves `/app/work/custom_sections.md` if present, runs draft render → `verify_notes.py --strict` → SHA-256 bound zero-truncation bilingual render (including verbatim reconstructed source tables & independent re-verification CLI) → `verify_notes.py --strict --verify-rendered`.
- If `finalize_notes.py` exits nonzero (due to `[ERR]` or blocking `[HIGH/...]` warnings such as undisclosed OCR, status honesty conflicts, or major section omission), fix ONLY the printed blocking lines (using exact `Fix -> pdf_page=..., para_idx=...` relocation hints; never delete valid findings), log the edit in `change_records`, and re-run `finalize_notes.py`.
- **Once `finalize_notes.py` exits `0` (`ALL CHECKS PASSED & CRYPTOGRAPHICALLY BOUND`), STOP AND RETURN YOUR FINAL SUMMARY IMMEDIATELY!** Do NOT waste extra turns `sed`/`grep`-ing rendered files or chasing informational medium/low `[WARN]` lines.

---

## 3. Edge-Case Quick Matrix (Full Playbook: `references/edge_case_playbook.md`)

| Anomaly Signal | Required Handling |
|---|---|
| `encrypted_pdf` / `permission_restricted` / `missing_file` / `empty_file` | Never guess from labels. Set `status: "cannot_determine"` (or `"partial"` if sibling files are readable), log exact error & takeover steps in `status_reason` + `uncertainty`. |
| `UNREAD / BUDGET-SKIPPED PAGES` (`partial_time_budget`) | Set `status: "partial"`, list exact `unread_pages` in `uncertainty`, mark claims depending on unread pages `cannot_determine` (never `not_reported`). |
| `OCR USED ON PAGES` / `OCR_UNRELIABLE_VERIFY_PNG` | Retain OCR provenance (`needs_human_review`); inspect rendered PNG whenever `ocr_confidence < 80`, mark unreadable spans `cannot_determine`, and visually check critical numbers/units even when `>= 80`. |
| `FIGURE/FORMULA EXTRACTION GAPS` / `degraded_verify_raw_page` | Verify flagged degraded tables on raw page/PNG; disclose curve-only plots & broken formulas in `uncertainty` and mark unreadable values `cannot_determine`. |
| `DUAL PAGE NUMBERING` | Always store physical 1-indexed `pdf_page` and record journal `printed_page` alongside (`p.3(printed p.414)`). |
| `LABEL MISMATCH ALERTS` | Ignore misleading labels; base 100% of notes on actual file text and log the label conflict in `conflicts` + `uncertainty`. |
| Non-Chinese / Bilingual Paper | Write prose in `task.md`'s target language, keep key original terms in parentheses, and keep `verbatim_quote` in original language. |

---

## 4. Reference & Ecosystem Assets (For Human Reuse — Do Not Read During Standard Runs)

- `templates/parser_config.default.json` | `templates/result_default_schema.json` | `templates/paper_card_columns.json` | `templates/structured_notes_template.md`
- `scripts/export_office.py` (optional `.docx`/`.xlsx` + real PDF/PNG preview)
- `references/field_dictionary.md` | `references/anchor_spec.md` | `references/output_contract_guide.md` | `references/edge_case_playbook.md` | `references/design_rationale.md`
- `examples/` | `benchmarks/controlled_ab_report.md` | `benchmarks/eval_notes_benchmark.py` | `tests/run_self_tests.py`

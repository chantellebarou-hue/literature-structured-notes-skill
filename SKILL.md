---
name: literature-structured-notes
description: Transform real scientific papers (PDF, scanned PDF, multi-column PDF, Markdown, LaTeX, HTML/XML, DOCX, multi-paper packs) into section-aligned (对得上), condition-preserving (留得住), source-verifiable (找得回), and reusable (用得上) structured reading notes. Uses layout/figure-panel/table quality-gated parsing, time-budget OCR guards, strict full-contract validation, per-finding semantic direction/group/unit/condition verification, and cryptographically bound Markdown/CSV/JSONL rendering. Trigger for 文献总结与结构化笔记, 论文卡片, 章节摘要, 知识点提取, 原文回链, or structured academic literature reading.
---

# Literature Structured Notes v3.0 (Verified, Section-Aligned & Condition-Bound)

Deliver **source-grounded, semantically verified structured reading notes** within the execution budget (64 requests / 900 s / 16,384 tokens per response), strictly bound to real input files, original section structure, and exact page/section/paragraph anchors.

---

## 0. Six Non-Negotiable Grounding Rules

1. **Task & `output_contract` First.** Read `/input/task.md` and `/app/work/contract_checklist.md` before designing your output. Preserve exact `case_id`, required file paths, nested field names, types, nullability, and enums. If `additionalProperties: false` is set, emit ONLY contracted keys in `/app/output/result.json` (and note any limitations only in contract-permitted fields).
2. **Actual Files Are Ground Truth — Never Trust Labels Blindly.** Inspect actual extracted content first. If `case.json` domain/title labels disagree with actual file content (`LABEL MISMATCH ALERTS`), ground 100% in actual files and disclose the discrepancy in `conflicts`/`uncertainty`.
3. **Native Section Alignment (对得上).** Follow each paper's real native section tree & argumentation order (from `section_map.json` / `reading_packet*.md`) — NEVER flatten custom sections (*Ablation*, *Error Analysis*, *Case Study*, *Theoretical Analysis*, *Limitations*, *Appendix*) into a generic 4-part summary. Record each section's logical role and transition to the next section.
4. **Condition-Bound Findings + Per-Finding Blind Reread (留得住).** Every major finding MUST bind **Claim + Quantitative Evidence (exact numbers/units/p-values/CI, or explicit `"not_reported"` / `"qualitative_only"` for qualitative studies) + Qualifying Preconditions (dataset/split, $N$, experimental regime/atmosphere/temperature, hyperparameters, baseline, assumptions) + Validity Boundary/Limitations**.
   - **Mandatory Per-Finding Reread Check (Steps 3 & 5):** For EVERY core finding, reread the cited source paragraph or raw table page and check all 6 items side-by-side: **(a) subject, (b) comparator/control group, (c) metric, (d) unit (including SI prefix, e.g. `mW` vs `W`), (e) change direction/polarity, (f) experimental conditions/regime**. Log evidence coordinates and per-item conclusions in `/app/work/finding_audit.md`. For qualitative studies lacking quantitative evidence, preserve original conditions and stated limits explicitly. Any finding with unresolved direction, group, unit, or condition conflicts MUST be marked `needs_human_review` and corrected or downgraded before release.
5. **Verifiable Anchors & Original-Language Quotes (找得回).** Copy canonical anchors directly from `reading_packet*.md` or `chunks/`: `[doc_id] p.{pdf_page} §{sec_id} ¶{para_idx}` (adding `(printed p.{printed_page})` whenever journal page differs from PDF page, and `(Tab.N)`/`(Fig.N)`/`(Eq.N)` for elements). **Always keep `verbatim_quote` in the source paper's original unmodified language** (10–40 words / 15–80 CJK chars). Quote verification checks literal text hit inside the declared `para_idx` (not semantic correctness — semantic accuracy is checked separately!).
6. **Strict Epistemic & Verification Honesty.** Never fabricate missing or unreadable data:
   - Epistemic status: `reported` | `inferred_from_source` | `not_reported` (only after probing synonyms with `query_index.py --check-unreported` AND checking Methods/Appendices; if pages were unread/encrypted/illegible, use `cannot_determine` instead!) | `cannot_determine` (encrypted/illegible OCR/garbled math/figure-only/budget-skipped pages) | `conflicting` (quote BOTH conflicting positions & anchors side-by-side).
   - Verification mode: `machine_verified` (literal anchor/quote/number + rule-based semantic checks passed on born-digital text) | `source_grounded_interpretive` (anchored prose synthesis) | `needs_human_review` (**ALL OCR-derived items retain OCR provenance; OCR confidence `< 80` mandates page-image review, and even high-confidence OCR numbers/units MUST be visually checked**; also used for garbled formulas, multi-level/degraded tables requiring raw-page verification, figure-only values, and unresolved conflicts).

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

## 2. Execution Loop (Contract-First, Verified & Bound)

### Step 1 — One-Shot Case Preparation, Quality-Gated Parsing & Time-Budgeted Indexing

```bash
python3 "$SKILL_DIR/scripts/prepare_case.py" --input-dir /input --work-dir /app/work --ocr auto --time-budget-s 240 --ocr-reserve-s 60
```

This single command produces:
- `/app/work/case_plan.json` & `/app/work/contract_checklist.md` (full recursive `output_contract` checklist; omits prefilled empty JSON skeletons by default to prevent placeholder leakage).
- `/app/work/doc_index.json`, `/app/work/section_map.json`, and `/app/work/chunks/` (zonal XY-cut multi-column reading order, PyMuPDF↔Poppler dual-backend arbitration, figure-panel label filtering with audit logs, span-intact visual table quality gate & multi-level header reconstruction, dual page tracking, wall-clock-guarded OCR fallback that stops launching new OCR with 60 s remaining and saves readable partial output + `unread_pages`).
- `/app/work/reading_packet.md` (for ≤ 36k body chars) or `/app/work/reading_packet_index.md` + `reading_packet_part1..N.md` (26k target per part, splitting even ultra-long single sections along anchor-tagged paragraphs and giant paragraphs by `[offset a..b]` with identical `para_idx`).

### Step 2 — Read Contract, Index & Task-Relevant Sections First

1. Read `/input/task.md` and `/app/work/contract_checklist.md` completely.
2. Read `/app/work/reading_packet.md` (or read `/app/work/reading_packet_index.md` first on multi-part/long cases, prioritizing task-relevant sections — Abstract, Methods/Setup, Main Results, Limitations, Conclusions — rather than waiting until every part is read before checkpointing).
3. For any table marked `[MULTI-LEVEL / SPANNED CELLS — VERIFY RAW PAGE]` or `[DEGRADED TABLE — VERIFY RAW PAGE]`, verify cited cells directly against the raw page paragraphs/PNG before quoting.
4. Before marking any item `not_reported`, probe synonyms across the full index (and confirm no `unread_pages`):
   ```bash
   python3 "$SKILL_DIR/scripts/query_index.py" --index /app/work/doc_index.json \
     --check-unreported "limitation|threat|weakness,code|github|repository,random seed|hyperparameter,ethics|IRB,funding|conflict of interest"
   ```

### Step 3 — Per-Finding Blind Reread & Grounded Synthesis (`result.json`)

1. Write `/app/work/finding_audit.md` recording each core finding's blind reread against the raw cited paragraph/table: `(subject, comparator, metric, unit, direction, experimental_conditions, anchor_coords, verdict)`.
2. Write an early valid checkpoint to `/app/output/result.json` (then deepen any thin sections before closing — never trade analytical specificity for speed!). Strictly adhere to `contract_checklist.md` and answer EVERY question/deliverable requested in `/input/task.md` verbatim. On open contracts (`templates/result_default_schema.json`), populate all 4 pillars substantively (no 1-line generic summaries!):
   - `paper_card` (or `paper_cards[]` for multi-paper packs): bibliographic metadata + all 6 core dimensions (`research_question`, `data_and_materials`, `method_and_conditions`, `key_findings_summary`, `conclusions`, `limitations_and_boundaries`), each anchored with explicit `epistemic_status` & `verification_mode`.
   - `sections[]`: 1-to-1 aligned to EVERY indexed document's native non-reference sections in exact original order (`doc_id`, `sec_id`, `heading`, `page_start`..`page_end`, `purpose`, concrete mechanism/result `summary`, `method_conditions`, `key_points`, `transition_to_next`, `anchors`).
   - `key_findings[]`: condition-bound tuples (`id`, `finding`, `quantitative_evidence`, `preconditions`, `validity_boundary`, `epistemic_status`, `verification_mode`, `anchors` with original-language `verbatim_quote`).
   - `knowledge_points[]` + boundary audit: deduplicated canonical concepts/variables/methods/equations (`canonical_name`, `aliases`, `category`, `definition`, `units_or_domain`, `anchors`) plus honest `unreported_items`, `conflicts`, `sources`, `uncertainty`, `change_records`.
3. If any input is encrypted, empty, illegible, or has `unread_pages` (`status=partial_time_budget`), NEVER fabricate missing content — set `status` honestly (`cannot_determine` or `partial`) and disclose exact unread pages / takeover steps in `status_reason` + `uncertainty`.

### Step 4 — Fixed 5-Step Render & Verification Closure (Zero Stale-State Drift)

Follow this exact sequence every time `result.json` is written or revised:

1. **Save `/app/output/result.json`** (from Step 3 or after any fix).
2. **Generate draft companion files (NO `--report` flag!)** so contracted files exist without reading any stale report:
   ```bash
   python3 "$SKILL_DIR/scripts/render_notes.py" \
     --result /app/output/result.json \
     --index /app/work/doc_index.json \
     --plan /app/work/case_plan.json \
     --md-out /app/output/structured_notes.md \
     --csv-out /app/output/paper_card.csv \
     --jsonl-out /app/output/knowledge_points.jsonl
   ```
   *(If `task.md` requests editable `.docx`/`.pptx`/`.xlsx` outputs, render real PDF/PNG previews via `soffice --headless --convert-to pdf` + `pdftoppm -png -r 150` — `verify_notes.py` checks actual PNG/PDF headers and non-zero pages/dimensions!)*
3. **Run strict verification** (writes `case_id` + exact `result_sha256` into `/app/work/verification_report.json`):
   ```bash
   python3 "$SKILL_DIR/scripts/verify_notes.py" \
     --result /app/output/result.json \
     --index /app/work/doc_index.json \
     --plan /app/work/case_plan.json \
     --output-dir /app/output \
     --report /app/work/verification_report.json \
     --strict
   ```
   - Fix EVERY `[ERR]` (full recursive contract, strict `para_idx` relocation, unit/direction/group/precondition semantic conflicts, missing/corrupted Office previews) and review `[WARN]` items (numeric grounding, per-document section coverage, empty dimensions, alias collisions).
   - **Never delete valid findings to silence errors** — correct the anchor/claim after rereading the source, update `change_records`, and restart from Step 4.1!
4. **Render final companion deliverables bound to THIS exact report (`--report`):**
   ```bash
   python3 "$SKILL_DIR/scripts/render_notes.py" \
     --result /app/output/result.json \
     --index /app/work/doc_index.json \
     --plan /app/work/case_plan.json \
     --report /app/work/verification_report.json \
     --md-out /app/output/structured_notes.md \
     --csv-out /app/output/paper_card.csv \
     --jsonl-out /app/output/knowledge_points.jsonl
   ```
5. **Confirm final rendered consistency (`--verify-rendered`):**
   ```bash
   python3 "$SKILL_DIR/scripts/verify_notes.py" \
     --result /app/output/result.json \
     --index /app/work/doc_index.json \
     --plan /app/work/case_plan.json \
     --output-dir /app/output \
     --report /app/work/verification_report.json \
     --strict --verify-rendered
   ```
   Exit code `0` guarantees `result.json`, `verification_report.json`, and rendered Markdown/CSV/JSONL share the exact same `result_sha256` and verified metrics.

---

## 3. Edge-Case Quick Matrix (Full Playbook: `references/edge_case_playbook.md`)

| Anomaly Signal in `reading_packet*.md` | Required Handling |
|---|---|
| `status=encrypted_pdf` / `missing_file` / `empty_file` | Never guess from labels. Set `status: "cannot_determine"` (or `"failed"`), log exact error & takeover steps in `status_reason` + `uncertainty`. |
| `UNREAD / BUDGET-SKIPPED PAGES` (`status=partial_time_budget`) | Set `status: "partial"`, list exact `unread_pages` in `uncertainty`, mark claims depending on unread pages `cannot_determine` (never `not_reported`). |
| `OCR USED ON PAGES` | Retain OCR provenance on every OCR-derived item (`needs_human_review`); inspect rendered page PNG whenever `ocr_confidence < 80`, AND visually verify critical numbers/units even when `ocr_confidence >= 80`. |
| `garbled_ratio >= 0.05` / CID / degraded tables | Dual-backend arbitration & visual table reconstruction run automatically; verify flagged multi-level/degraded tables on raw pages; mark illegible formulas/plots `cannot_determine` + `needs_human_review`. |
| `DUAL PAGE NUMBERING` | Always store physical 1-indexed `pdf_page` and record journal `printed_page` alongside (`p.3(printed p.414)`). |
| `LABEL MISMATCH ALERTS` | Ignore misleading labels; base 100% of notes on actual file text and log the label conflict in `conflicts` + `uncertainty`. |
| Non-Chinese / Bilingual Paper | Write explanations in `task.md`'s target language, retain original technical terms in parentheses, and keep `verbatim_quote` in original language. |

---

## 4. On-Demand Reference Files

- `references/field_dictionary.md` — Field dictionary, epistemic statuses, and verification modes.
- `references/anchor_spec.md` — Canonical anchor grammar, strict `para_idx` rules, and literal quote-hit vs. semantic audit distinction.
- `references/output_contract_guide.md` — Handling strict (`additionalProperties: false`) vs. extensible `case.json` contracts.
- `references/edge_case_playbook.md` — Recovery procedures for encrypted, scanned, garbled, multi-column, budget-capped, and conflicting inputs.
- `references/design_rationale.md` — Architecture, capability boundaries, and isolated-directory evaluation methodology.
- `templates/`, `examples/`, `benchmarks/`, `tests/run_self_tests.py` — Schemas, clearly labeled synthetic minimal examples, isolated benchmark scorer, and 20-scenario PASS/FAIL/SKIP regression suite.

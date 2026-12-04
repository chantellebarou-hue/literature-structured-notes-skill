---
name: literature-structured-notes
description: Transform real scientific papers (PDF, scanned PDF, multi-column PDF, Markdown, LaTeX, HTML/XML, DOCX, multi-paper packs) into section-aligned (对得上), condition-preserving (留得住), source-verifiable (找得回), and reusable (用得上) structured reading notes. Uses one-shot layout/three-line-table/OCR preparation, strict output_contract scaffolding, closed-loop anchor/quote/number verification, and deterministic Markdown/CSV/JSONL export. Trigger for 文献总结与结构化笔记, 论文卡片, 章节摘要, 知识点提取, 原文回链, or structured academic literature reading.
---

# Literature Structured Notes v2.0 (Fast, Verified & Section-Aligned)

Deliver **publication-grade, zero-hallucination structured reading notes** in **8–14 turns** (well inside 64 requests / 900s / 16k tokens), strictly grounded in real input files and verified programmatically back to exact page/section/paragraph anchors.

---

## 0. Six Non-Negotiable Grounding Rules

1. **Task & `output_contract` First.** Read `/input/task.md` and `/app/work/contract_checklist.md` before designing your output. Preserve exact `case_id`, required file paths, nested field names, types, and enums. If `additionalProperties: false` is set, put ONLY contracted keys in `/app/output/result.json` (and place supplemental notes in companion files only if allowed).
2. **Actual Files Are Ground Truth — Never Trust Labels Blindly.** Inspect actual extracted content first. If `case.json` domain/title labels disagree with the paper's actual content (`LABEL MISMATCH ALERTS`), ground strictly in actual files and disclose the discrepancy in `conflicts`/`uncertainty`.
3. **Native Section Alignment (对得上).** Follow the paper's real section tree & argumentation order (from `reading_packet.md`) — NEVER flatten custom sections (*Ablation*, *Error Analysis*, *Case Study*, *Theoretical Analysis*, *Limitations*, *Appendix*) into a generic 4-part summary. Record each section's logical role and transition to the next section.
4. **Condition-Bound Findings (留得住).** Every major finding MUST be a 4-tuple: **Claim + Quantitative Evidence (exact numbers/units/p-values/CI) + Qualifying Preconditions (dataset/split, $N$, experimental regime, hyperparameters, baseline, assumptions) + Validity Boundary/Limitations**.
5. **Verifiable Anchors & Original-Language Quotes (找得回).** Copy canonical anchors directly from `reading_packet.md`: `[doc_id] p.{pdf_page} §{sec_id} ¶{para_idx}` (adding `(printed p.{printed_page})` whenever journal page differs from PDF page, and `(Tab.N)`/`(Fig.N)`/`(Eq.N)` for elements). **Always keep `verbatim_quote` in the source paper's original unmodified language** (10–40 words / 15–80 CJK chars; `...` ellipsis bridging within the same paragraph/page is supported).
6. **Strict Epistemic & Verification Honesty.** Never fabricate missing/unreadable data. Classify explicitly:
   - Epistemic status: `reported` | `inferred_from_source` | `not_reported` (only after `query_index.py --check-unreported` probe!) | `cannot_determine` (encrypted/illegible OCR/garbled math/figure-only) | `conflicting` (quote BOTH conflicting positions & anchors side-by-side).
   - Verification mode: `machine_verified` (confirmed by `verify_notes.py` on born-digital text) | `source_grounded_interpretive` (anchored prose synthesis) | `needs_human_review` (OCR `< 80` conf, garbled formulas, figure-only values, unresolved conflicts).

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

## 2. Lean 5-Step Execution Loop (Target: 8–14 Requests Total)

### Step 1 — One-Shot Case Preparation, Dual-Backend Parsing & Reading Packet (Turn 1)

```bash
python3 "$SKILL_DIR/scripts/prepare_case.py" --input-dir /input --work-dir /app/work --ocr auto
```

In one command (~1–3s), this automatically produces:
- `/app/work/contract_checklist.md` & `/app/work/draft_skeleton.json` (recursive `output_contract` structure — purely structural scaffold, never prefilled answers!)
- `/app/work/doc_index.json` & `/app/work/section_map.json` (zonal XY-cut multi-column reading order, page-level PyMuPDF↔Poppler dual-backend quality arbitration, academic three-line table Markdown reconstruction, vector-figure tick-label noise folding, dual page tracking, OCR fallback, encrypted-PDF detection, abbreviation & sample-size conflict signals)
- `/app/work/reading_packet.md` (single compact anchor-tagged packet for papers ≤ 36k body chars, or `reading_packet_index.md` + `part1..N.md` for ultra-long/multi-paper packs; excludes giant `References` walls to save tokens!)

### Step 2 — Read Instructions, Contract & Unified Reading Packet (Turns 2–4)

1. Read `/input/task.md` and `/app/work/contract_checklist.md` completely. Adapt emphasis directly to what THIS task prioritizes (e.g., section-aligned notes, comparable paper card, knowledge-point glossary, Q&A with evidence, or multi-document comparison).
2. Read `/app/work/reading_packet.md` (or `reading_packet_part1..N.md`) in full — every paragraph already carries its verified `[doc_id] p.X §S ¶P` header, reconstructed tables, figures, equations, abbreviations, and cross-section sample-size signals!
3. If the task requires specific details from References, Appendices, or checking whether candidate fields are genuinely absent, run ONE targeted probe:
   ```bash
   python3 "$SKILL_DIR/scripts/query_index.py" --index /app/work/doc_index.json \
     --check-unreported "limitation|threat|weakness,code|github|repository,random seed|hyperparameter,ethics|IRB,funding|conflict of interest"
   ```

### Step 3 — Early Grounded Synthesis & Checkpoint (Turns 5–7)

Write `/app/output/result.json` **by Turn 8** (early checkpointing guarantees zero timeout risk on long papers!), strictly adhering to `contract_checklist.md` AND covering all **4 Quality Pillars**:
1. **Complete 6-Dimension Paper Card** (`research_question`, `data_and_materials`, `method_and_conditions`, `key_findings_summary`, `conclusions`, `limitations_and_boundaries`) — each anchored and marked `not_reported` only after Step 2 probing.
2. **Native Section-Aligned Notes (`sections`)** — 1-to-1 matching the paper's actual non-reference sections in exact original order (`sec_id`, `heading`, `page_start`..`page_end`, `purpose`, `summary`, `method_conditions`, `key_points`, `transition_to_next`, `anchors`).
3. **Condition-Bound Key Findings (`key_findings`)** — exact numbers/units + qualifying `preconditions` + `validity_boundary` + verified original-language `verbatim_quote` anchors.
4. **Canonicalized Knowledge Points (`knowledge_points`) + Honest Boundary Audit (`unreported_items`, `conflicts`, `sources`, `uncertainty`, `change_records`)** — deduplicate terms/abbreviations/symbols cleanly (e.g., merge `LLM` and `Large Language Model` under one `canonical_name` with `aliases`), record all OCR/garbled/label-mismatch/conflict items transparently.

*(If a document is encrypted, empty, or illegible without OCR, NEVER fabricate — immediately emit a valid contract-compliant `result.json` with `status: "cannot_determine"` or `"partial"` and clear manual takeover steps per `references/edge_case_playbook.md`.)*

### Step 4 — Deterministic Companion Rendering & Office Previews (Turn 8)

Generate reusable Markdown, Paper Card CSV, and searchable Knowledge Points JSONL directly from verified `result.json` (zero extra LLM tokens wasted formatting tables; match exact filenames required by `task.md`/`output_contract`):

```bash
python3 "$SKILL_DIR/scripts/render_notes.py" \
  --result /app/output/result.json \
  --index /app/work/doc_index.json \
  --md-out /app/output/structured_notes.md \
  --csv-out /app/output/paper_card.csv \
  --jsonl-out /app/output/knowledge_points.jsonl
```

- If `task.md` requests editable Office/slide/diagram outputs (`.docx`, `.pptx`, `.xlsx`), ALWAYS render real inspection previews via `soffice --headless --convert-to pdf` + `pdftoppm -png -r 150`.

### Step 5 — Closed-Loop Programmatic Verification & Surgical Repair (Turns 9–11)

```bash
python3 "$SKILL_DIR/scripts/verify_notes.py" \
  --result /app/output/result.json \
  --index /app/work/doc_index.json \
  --plan /app/work/case_plan.json \
  --output-dir /app/output \
  --report /app/work/verification_report.json \
  --strict
```

- **Hard Errors (`[ERR]`):** Fix EVERY contract error, missing file, or quote/page mismatch using the exact `Fix -> pdf_page=..., sec_id=..., para_idx=...` relocation hints printed by `verify_notes.py` — **never delete valid findings to silence errors; fix the anchor coordinates or quote span!**
- **Quality Warnings (`[WARN]`):** Address missing core sections, unbound preconditions, ungrounded numbers, or duplicate knowledge-point aliases in ONE surgical pass.
- Update `change_records` honestly, re-run `render_notes.py` (with `--report /app/work/verification_report.json`) so Markdown stays 100% synced, and confirm `verify_notes.py --strict` exits `0` (`passed=True`).

---

## 3. Edge-Case Quick Matrix (Full Playbook: `references/edge_case_playbook.md`)

| Anomaly Signal in `reading_packet.md` | Required Handling |
|---|---|
| `status=encrypted_pdf` / `missing_file` / `empty_file` | Never guess from labels. Set `status: "cannot_determine"` (or `"failed"`), log exact error & takeover steps in `status_reason` + `uncertainty`. |
| `OCR USED ON PAGES` | Keep OCR-extracted content, tag affected items `needs_human_review`, disclose `ocr_pages` & `ocr_confidence` in `sources` + `uncertainty`. |
| `garbled_ratio >= 0.05` / CID / figure-only values | Dual-backend arbitration runs automatically; for remaining unreadable formulas/plots, cite `/app/work/pages/` PNGs, mark those specific items `cannot_determine` + `needs_human_review`. |
| `DUAL PAGE NUMBERING` | Always store physical 1-indexed `pdf_page`, and record journal `printed_page` alongside it (`p.3(printed p.414)`). |
| `LABEL MISMATCH ALERTS` | Ignore misleading labels; base 100% of notes on actual file text and log the label conflict in `conflicts` + `uncertainty`. |
| Non-Chinese / Bilingual Paper | Write explanations in `task.md`'s target language, retain original technical terms in parentheses, and keep `verbatim_quote` in original language. |

---

## 4. On-Demand Reference Files

Consult only when needed (keeps context lean):
- `references/field_dictionary.md` — Complete field dictionary, epistemic statuses, and verification tiers.
- `references/anchor_spec.md` — Canonical anchor grammar and 4-tier quote matching rules.
- `references/output_contract_guide.md` — Handling strict (`additionalProperties: false`) vs. extensible `case.json` contracts.
- `references/edge_case_playbook.md` — Detailed recovery steps for hard/malformed scientific documents.
- `references/design_rationale.md` — Base-agent failure analysis, capability boundaries, and fair-comparison benchmark methodology.
- `templates/` & `examples/` & `benchmarks/` & `tests/run_self_tests.py` — Reusable schemas, clearly labeled synthetic minimal examples, fair-comparison benchmark harness, and 15-scenario automated test suite.

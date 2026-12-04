# Edge-Case Playbook (Reliability & Exception Handling)

Real scientific literature inputs routinely break naive LLM/PDF pipelines. Follow these deterministic procedures whenever `inspect_case.py` or `parse_and_index.py` flags an anomaly.

---

## 1. Encrypted / Password-Protected / Permission-Restricted PDF
- **Signal:** `doc.status == "encrypted_pdf"` in `section_map.json`.
- **Procedure:**
  1. Do NOT guess content from filename or `case.json` labels.
  2. Set `status: "cannot_determine"` (or `"failed"` if the contract restricts enum values).
  3. Record exact filename, SHA-256 hash, encryption error, and human takeover instruction ("Supply decrypted PDF or password to rerun `parse_and_index.py`") in `status_reason` and `uncertainty`.
  4. Still satisfy every required `output_contract` key with explicit `"cannot_determine"` markers so `result.json` stays valid JSON.

## 2. Scanned / Image-Only PDF (No Text Layer)
- **Signal:** `ocr_pages` non-empty, or `page_warnings` reports `Low text density ... likely scanned/image page`.
- **Procedure:**
  1. `parse_and_index.py --ocr auto --time-budget-s 240 --ocr-reserve-s 60` automatically renders scanned pages at 220 DPI and invokes `tesseract` (selecting installed language packs from `tesseract --list-langs`), saving word-level `ocr_confidence`. If an expected language pack (e.g., `chi_sim` on Chinese scans) is missing, disclose the missing pack explicitly and never extrapolate English OCR quality to Chinese pages.
  2. **Unified OCR Review Rule (`< 80` threshold):** ALL OCR-derived findings MUST retain OCR provenance (`verification_mode: "needs_human_review"`). Whenever `ocr_confidence < 80`, inspect the rendered page PNG in `/app/work/pages/<doc_id>/` before citing; even when `ocr_confidence >= 80`, visually verify critical numerical values, exponents, and SI units against the page image.
  3. If OCR fails, `tesseract` is missing, or `--ocr-reserve-s 60` stops new OCR pages to protect time budget (`status == "partial_time_budget"`): record exact `unread_pages` and PNG paths in `uncertainty`, mark claims depending on unread/illegible pages `cannot_determine` (NEVER `not_reported`), and set overall `status: "partial"` (or `"cannot_determine"` if the entire document is unreadable).

## 3. Double-Column / Multi-Column Misordering
- **Signal:** `layout_summary` reports `two_column` or `three_column` (or `backend == "pdftotext"` without geometry).
- **Procedure:**
  1. `parse_and_index.py` applies zonal XY-cut (via PyMuPDF or `pdftotext -bbox-layout`) to separate full-width banners/tables from left/right columns.
  2. Watch for sentences split across column bottoms or page breaks; verify continuity with `query_index.py --para <N>` before quoting.
  3. If fallback backend was plain `pdftotext` (no bbox geometry), inspect paragraphs carefully for inter-column line interleaving and note the layout caveat in `uncertainty`.

## 4. Garbled Math Formulas, CID Fonts, Degraded Tables, or Figure-Only Data
- **Signal:** `page_warnings` reports `garbled_ratio >= 0.05` or `cid_tokens >= 2`, a table is tagged `reconstructed_multilevel_verify_raw` / `degraded_verify_raw_page`, or key experimental values appear only inside plotted curves/bitmaps without accompanying tables or text.
- **Procedure:**
  1. Never invent missing mathematical symbols (`α`, `β`, exponents, subscripts) or guess cells from a degraded/spanned table — verify raw page text/PNG first!
  2. Note the exact affected `pdf_page`, `sec_id`, equation/table/figure ID, and rendered preview path in `uncertainty`, mark unreadable items `epistemic_status: "cannot_determine"` and `verification_mode: "needs_human_review"`.
  3. Extract everything else in the paper completely and accurately (`status: "partial"` when core required outputs depend on unreadable elements; otherwise `status: "completed"` with explicit `uncertainty` disclosures).

## 5. Ultra-Long Documents (30–200+ Pages / Multi-Paper Packs / 60k+ Single Sections)
- **Signal:** `total_chars > 36,000`, `reading_packet_index.md` generated, or `status == "partial_time_budget"`.
- **Budget Guardrail (64 requests / 900 s / 16k tokens):**
  1. Never read `doc_index.json` raw! Start with `/app/work/contract_checklist.md` and `/app/work/reading_packet_index.md` (which lists exact char counts of every `reading_packet_part*.md`, including long single sections split by anchor-tagged paragraphs/offsets, plus any `unread_pages`).
  2. **Pass 1 (Contract & Core Sections First):** Read task-relevant parts first (Abstract, Methods/Setup, Main Results, Limitations, Conclusions) — do NOT block early checkpointing on reading every part.
  3. **Early Checkpoint:** Save a valid, contract-compliant `/app/output/result.json` well before exhausting request/time budgets.
  4. **Pass 2 (Targeted Deepening):** Use `query_index.py --search`, `--regex`, and `--check-unreported` (checking synonyms + Methods/Appendices) to verify remaining parts and unreported items without reading bulky Reference walls.
  5. **Pass 3 (5-Step Verification Closure):** Execute draft `render_notes.py` (no `--report`) -> `verify_notes.py --strict` -> final `render_notes.py --report` -> `verify_notes.py --strict --verify-rendered`.

## 6. Non-Chinese, Bilingual, or Multi-Script Papers
- **Signal:** `primary_language` is `en-or-latin`, `zh-en-mixed`, or another non-Chinese language while `task.md` requests Chinese notes (or vice versa).
- **Procedure:**
  1. Write structured summaries, explanations, and field values in `task.md`'s target output language (`target_output_language` in `case_plan.json`).
  2. Retain exact original technical terms, dataset names, model names, and abbreviations in parentheses on first mention — e.g., `检索增强生成（Retrieval-Augmented Generation, RAG）`.
  3. **ALWAYS keep `verbatim_quote` in the source paper's original unmodified language** so `verify_notes.py` verifies it verbatim against `doc_index.json`.

## 7. Wrong Domain/Metadata Labels, Missing Files, or Internal Conflicts
- **Signal:** `label_mismatch_alerts` non-empty in `section_map.json`, `missing_referenced_paths` non-empty in `case_plan.json`, or contradictory numbers between Abstract, main text, and Tables.
- **Procedure:**
  1. Ground EVERY fact strictly in actual readable files — NEVER fill gaps from misleading labels!
  2. Distinguish three cases explicitly:
     - **Missing material:** list missing path in `uncertainty` / `status_reason` (never pretend it was read).
     - **Label vs. content mismatch:** record declared label vs. actual document title/domain with anchor `[doc] p.1 §S0 ¶1` in `conflicts` and `uncertainty`.
     - **Internal scientific conflict:** e.g., Abstract states `n = 120` while Table 1 sums to `n = 118` — record BOTH values and BOTH anchors in `conflicts` (`epistemic_status: "conflicting"`, `verification_mode: "needs_human_review"`).

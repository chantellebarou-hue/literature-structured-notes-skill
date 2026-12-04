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
  1. `parse_and_index.py --ocr auto` automatically renders scanned pages at 220 DPI and invokes `tesseract` (selecting `chi_sim+eng` or `eng` based on installed language packs), saving word-level `ocr_confidence`.
  2. If OCR succeeded with `ocr_confidence >= 75`: extract structured notes normally, tag OCR-derived findings with `verification_mode: "needs_human_review"`, and log OCR pages + confidence in `sources` and `uncertainty`.
  3. If OCR confidence is `< 75`, or `tesseract` is missing/failed: render PNGs to `/app/work/pages/<doc_id>/`, extract only what is clearly legible, mark illegible numbers/equations `cannot_determine`, set overall `status: "partial"` (or `"cannot_determine"` if entire paper is illegible), and list exact page numbers & PNG paths for human takeover.

## 3. Double-Column / Multi-Column Misordering
- **Signal:** `layout_summary` reports `two_column` or `three_column` (or `backend == "pdftotext"` without geometry).
- **Procedure:**
  1. `parse_and_index.py` applies zonal XY-cut (via PyMuPDF or `pdftotext -bbox-layout`) to separate full-width banners/tables from left/right columns.
  2. Watch for sentences split across column bottoms or page breaks; verify continuity with `query_index.py --para <N>` before quoting.
  3. If fallback backend was plain `pdftotext` (no bbox geometry), inspect paragraphs carefully for inter-column line interleaving and note the layout caveat in `uncertainty`.

## 4. Garbled Math Formulas, CID Fonts, or Figure-Only Data
- **Signal:** `page_warnings` reports `garbled_ratio >= 0.08` or `cid_tokens >= 3`, or key experimental values appear only inside plotted curves/bitmaps without accompanying tables or text.
- **Procedure:**
  1. Never invent missing mathematical symbols (`α`, `β`, exponents, subscripts) or visually hallucinate exact decimal readings from low-resolution plots!
  2. Note the exact affected `pdf_page`, `sec_id`, equation/figure ID, and rendered preview path in `uncertainty`, mark those specific items `epistemic_status: "cannot_determine"` and `verification_mode: "needs_human_review"`.
  3. Extract everything else in the paper completely and accurately (`status: "partial"` only if core required outputs depend on the unreadable elements; otherwise `status: "completed"` with explicit `uncertainty` disclosures).

## 5. Ultra-Long Documents (30–200+ Pages / Multi-Paper Packs)
- **Signal:** `total_chars > 45,000` or `total_pages > 25`.
- **Budget Guardrail (64 requests / 900s / 16k tokens):**
  1. Never read the entire `doc_index.json` raw! Always navigate via `/app/work/section_map.json` (compact) and `/app/work/chunks/`.
  2. **Pass 1 (Core Skeleton, ~6–10 turns):** Read Front Matter, Abstract, Introduction, Methods/Experimental Setup, Main Results, Discussion, Limitations, Conclusions chunks + run `query_index.py --elements all`.
  3. **Checkpoint immediately:** Write a valid, complete draft `/app/output/result.json` before Turn 25.
  4. **Pass 2 (Targeted Deepening):** Use `query_index.py --search`, `--regex`, and `--check-unreported` to inspect large Appendices, Supplementary Tables, and edge details without reading hundreds of Reference lines.
  5. **Pass 3 (Verification & Rendering):** Run `verify_notes.py --strict`, fix issues, and render companion outputs.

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

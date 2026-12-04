# Output Contract Adaptation Guide

Each evaluation case provides its own `/input/case.json` and `/input/task.md`. **Never force a rigid default schema over an explicit case `output_contract`!**

---

## 1. Decision Tree After Running `inspect_case.py`

Inspect `/app/work/case_plan.json` -> `output_contract`:

### Case A: Strict Schema (`strict_additional_properties == true`)
- `/input/case.json` declares `additionalProperties: false` on `result.json`.
- **Rule:** `/app/output/result.json` MUST contain ONLY the keys declared in `output_contract` (matching exact names, nesting, types, and enums).
- **How to preserve full richness without breaking strict validation:**
  1. Populate every contracted field richly (embed canonical `[doc_id] p.X §S ¶P` anchors and preconditions inside the contracted text/object fields!).
  2. Put supplemental reusable artifacts (`structured_notes.md`, `paper_card.csv`, `knowledge_points.jsonl`) as companion files under `/app/output/` (unless `task.md` forbids extra files).
  3. Run `verify_notes.py --strict`: its recursive anchor/quote/number verifier works on ANY JSON schema and respects `strict_additional_properties` without demanding forbidden keys!

### Case B: Partial Contract (Required Keys Listed, `additionalProperties` Open)
- `/input/case.json` specifies required keys (e.g., `case_id`, `status`, `section_notes`, `sources`, `uncertainty`, `change_records`) without forbidding extra keys.
- **Rule:**
  1. Populate EVERY required key using its EXACT contracted name and type first.
  2. Include all runtime-contract baseline keys (`case_id`, `status`, `sources`, `uncertainty`, `change_records`).
  3. Add non-conflicting canonical fields (`paper_card`, `key_findings`, `knowledge_points`, `unreported_items`, `conflicts`) ONLY where they do not duplicate or contradict an existing contracted key!

### Case C: Open Contract (No Fixed Sub-Schema Specified)
- Use `templates/result_default_schema.json` directly as the schema for `/app/output/result.json`, and render companion `/app/output/structured_notes.md`, `/app/output/paper_card.csv`, and `/app/output/knowledge_points.jsonl` via `render_notes.py`.

---

## 2. Companion & Editable Deliverables

- Check `output_contract.required_files` in `case_plan.json` and scan `/input/task.md` carefully for requested file paths (e.g., `/app/output/notes.md`, `/app/output/summary.json`, `/app/output/cards.csv`, `/app/output/report.docx`).
- **Editable Office/Slide/Diagram Rule:** Whenever `task.md` requests `.docx`, `.pptx`, `.xlsx`, or vector diagrams, ALWAYS also generate real rendered previews for inspection:
  ```bash
  soffice --headless --convert-to pdf /app/output/report.docx --outdir /app/output/
  pdftoppm -png -r 150 /app/output/report.pdf /app/output/report_preview
  ```
- Keep temporary working files (`case_plan.json`, `doc_index.json`, `section_map.json`, `chunks/`, `pages/`, `verification_report.json`) inside `/app/work/`, NEVER polluting `/app/output/` with scratch clutter.

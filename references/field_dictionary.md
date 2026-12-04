# Field Dictionary & Epistemic Taxonomy

This dictionary defines the canonical structured-note schema used when `/input/case.json` does not mandate a custom schema (and guides semantic mapping when it does).

---

## 1. Top-Level Fields (`result.json`)

| Field | Type | Required | Verification Mode | Description |
|---|---|---|---|---|
| `case_id` | `string` | Yes | `machine_verified` | Exact `case_id` copied verbatim from `/input/case.json`. |
| `status` | `enum` | Yes | `machine_verified` | One of `completed`, `partial`, `cannot_determine`, `failed`. |
| `status_reason` | `string` | Yes | `source_grounded_interpretive` | Concrete explanation of completion level, missing inputs, OCR/garbled limits, or takeover point. |
| `executive_summary` | `string` | Recommended | `source_grounded_interpretive` | Concise 3–5 sentence synthesis strictly grounded in the paper (never replaces section-aligned notes). |
| `paper_card` | `object` | Recommended | Mixed | Standardized comparable fields across all 6 core research dimensions (Section 2 below). |
| `sections` | `array<object>` | Recommended | Mixed | 1-to-1 section-aligned notes following the paper's native section hierarchy & order (Section 3 below). |
| `key_findings` | `array<object>` | Recommended | Mixed | Condition-bound scientific claims/findings with quantitative metrics, preconditions, scope, and verified anchors (Section 4 below). |
| `knowledge_points` | `array<object>` | Recommended | Mixed | Canonicalized, deduplicated concepts, variables/symbols, methods, datasets, and equations (Section 5 below). |
| `unreported_items` | `array<object>` | Recommended | `machine_verified` | Explicitly absent items verified via `query_index.py --check-unreported`, recording searched probes. |
| `conflicts` | `array<object>` | Recommended | `needs_human_review` | Internal contradictions (e.g., Abstract vs Table 2) or metadata/label vs content mismatches, quoting BOTH sides with anchors. |
| `sources` | `array<object>` | Yes | `machine_verified` | Source file inventory (`doc_id`, `source_name`, `backend`, `total_pages`, `language`, `ocr_pages`, `dual_page_numbering`). |
| `uncertainty` | `array<object>` | Yes | Mixed | Explicit list of unreadable formulas/figures, OCR confidence caveats, ambiguities, and items requiring human review. |
| `change_records` | `array<object>` | Yes | `machine_verified` | Chronological audit log of revisions made across draft -> verification -> final passes (real actions only). |

---

## 2. `paper_card` (Side-by-Side Comparable Fields)

Every dimension inside `paper_card` is an object `{summary, details, epistemic_status, verification_mode, anchors}` (plus bibliographic strings `title`, `authors`, `year`, `venue`, `doi_or_id`, `language`):

1. **`research_question`**: Core problem statement, research gap, and explicit hypotheses/objectives.
2. **`data_and_materials`**: Datasets, sample sizes ($N$), cohorts, chemical/physical materials, inclusion/exclusion criteria, train/val/test splits, time spans, and licensing/availability.
3. **`method_and_conditions`**: Core methodology, experimental/computational setup, key hyperparameters/physical conditions (temperature, pressure, learning rate, solver, baseline setup), and **assumptions/preconditions required for validity**.
4. **`key_findings_summary`**: High-level synthesis of primary empirical or theoretical results WITH their qualifying conditions.
5. **`conclusions`**: Authors' main conclusions and how they follow from the evidence chain (distinguishing demonstrated conclusions from speculative future claims).
6. **`limitations_and_boundaries`**: Author-acknowledged limitations, threats to validity, failure regimes, negative results, and scope boundaries where conclusions do NOT generalize.

---

## 3. `sections[]` (Native Section-Aligned Notes — 对得上)

Each item corresponds directly to one section in `/app/work/section_map.json`, preserving native order:

| Field | Type | Description |
|---|---|---|
| `sec_id` | `string` | Exact `sec_id` from `section_map.json` (e.g., `S1`, `S2.1`, `S3`). |
| `heading` | `string` | Original section heading verbatim from the paper. |
| `level` | `integer` | Heading depth (`1` = top-level section, `2` = subsection, etc.). |
| `page_start` / `page_end` | `integer` | 1-indexed PDF page span. |
| `purpose` | `string` | Role of this section in the paper's overall argumentation chain. |
| `summary` | `string` | Structured synthesis of this section's core content. |
| `method_conditions` | `array<string>` | Conditions, parameters, or assumptions introduced in this section (empty list if none). |
| `key_points` | `array<string>` | Atomic, factual takeaways from this section. |
| `transition_to_next` | `string` | How this section motivates or hands off to the next section (`"terminal_section"` for the last section). |
| `anchors` | `array<Anchor>` | Verified anchors + verbatim quotes supporting this section's claims. |

---

## 4. `key_findings[]` (Condition-Bound Triplets — 留得住)

Never emit bare findings! Every finding binds **Result + Quantitative Evidence + Preconditions + Boundary**:

| Field | Type | Description |
|---|---|---|
| `id` | `string` | Stable ID (`F1`, `F2`, ...). |
| `finding` | `string` | Clear statement of the empirical or theoretical finding. |
| `quantitative_evidence` | `string` | Exact numbers, units, error bars, confidence intervals, p-values, sample sizes, or `"qualitative_only"`. |
| `preconditions` | `array<string>` | **Mandatory:** conditions under which this finding holds (dataset, split, experimental regime, assumptions, baseline). Use `["not_reported"]` only after probing. |
| `validity_boundary` | `string` | Scope limits, exceptions, or regimes where the finding weakens/fails. |
| `epistemic_status` | `enum` | `reported` \| `inferred_from_source` \| `not_reported` \| `cannot_determine` \| `conflicting`. |
| `verification_mode` | `enum` | `machine_verified` \| `source_grounded_interpretive` \| `needs_human_review`. |
| `anchors` | `array<Anchor>` | At least one verified anchor containing `pdf_page`, `sec_id`, `para_idx`, and `verbatim_quote`. |

---

## 5. `knowledge_points[]` (Canonicalized, Deduplicated Entries — 用得上)

| Field | Type | Description |
|---|---|---|
| `id` | `string` | Stable ID (`KP1`, `KP2`, ...). |
| `canonical_name` | `string` | Single canonical term/concept/variable name (MUST be unique across `knowledge_points`). |
| `aliases` | `array<string>` | Abbreviations, acronyms, symbols, or synonymous phrasings merged into this entry (e.g., `["RAG", "retrieval-augmented generation"]`). |
| `category` | `enum` | `concept` \| `variable` \| `method` \| `dataset` \| `metric` \| `equation` \| `material` \| `finding`. |
| `definition` | `string` | Source-grounded definition, formula meaning, or operational role in this paper. |
| `units_or_domain` | `string` | Physical units, value range, or mathematical domain (`"N/A"` if conceptual). |
| `verification_mode` | `enum` | `machine_verified` \| `source_grounded_interpretive` \| `needs_human_review`. |
| `anchors` | `array<Anchor>` | First-definition and key-usage anchors with `verbatim_quote`. |

---

## 6. Epistemic Status & Verification Mode Taxonomy

### Epistemic Status (`epistemic_status`)
- **`reported`**: Explicitly stated in the source material and linked to verified anchor(s).
- **`inferred_from_source`**: Logical synthesis combining multiple explicitly reported anchors (must cite every contributing anchor and mark reasoning transparent).
- **`not_reported`**: Absent from the provided material after systematic corpus search (`query_index.py --check-unreported`).
- **`cannot_determine`**: Cannot be verified due to encryption, illegible scan/OCR failure, cropped/missing figure data, garbled formula fonts, or missing input files.
- **`conflicting`**: Two or more locations in the paper (or across provided documents/labels) disagree; both positions and anchors are recorded side-by-side.

### Machine vs. Human Verification Boundary (`verification_mode`)
- **`machine_verified`**: Anchor coordinates, verbatim/ellipsis quote, and numeric tokens are programmatically confirmed by `verify_notes.py` on born-digital text.
- **`source_grounded_interpretive`**: Grounded in verified anchors, but involves prose synthesis (e.g., summarizing a section's logical role or transition); quotes/anchors are machine-verified while synthesis quality benefits from spot-checking.
- **`needs_human_review`**: Derived from OCR (`ocr_confidence < 80`), partially garbled math/tables, figure-only visual interpretation, or unresolved conflicts — flagged explicitly for human takeover.

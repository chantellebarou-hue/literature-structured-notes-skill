# Controlled A/B Benchmark & Evaluation Report — `literature-structured-notes` v5.0

> **Single-Source In-Package Provenance & Honesty Notice**: Every canonical v5.0 figure in this report is programmatically derived from the bundled machine-readable artifacts [`benchmarks/ab_benchmark_summary_v50.json`](ab_benchmark_summary_v50.json), [`benchmarks/parser_gold_eval_v50.json`](parser_gold_eval_v50.json), and [`benchmarks/claim_set.json`](claim_set.json) (full per-run output SHA-256 manifest maintained in local harness `benchmark_manifest_v50.json`). All 4 Skill runs share the **exact same v5.0.0 executable bundle** (`executable_skill_sha256`: `d9100908f499f153...`, `parser_config_sha256`: `b6588b60e13a863e...`), identical model (`deepseek-flash`), and identical budgets (`max_requests=64`, `max_tokens=16384`, `max_wall_s=900s`). Local evaluation results measure performance on these 4 representative cases and **do not** constitute official platform hidden-case scores.

## 1. Test Environment & Deterministic Verification Scope

- **Self-Test Runtime**: `Environment: Python 3.10.11 | PDF backends=['pymupdf'] | tesseract=True (langs=['eng', 'osd'])`
- **Self-Test Result** (default Windows PowerShell console, no `-X utf8` / `PYTHONIOENCODING` override): `Summary: 25 passed, 0 failed, 0 skipped (total 25).`
- **Backend & OCR Matrix**: `pymupdf` (PDF parsing, XY-cut two-column reading order, dual page numbers, AES encryption detection, PNG rasterization), pure-stdlib non-PDF parsers (`.md`, `.tex`, `.html`, `.xml`, `.docx`, `.pptx`, `.xlsx`, `.csv`, `.json`), and `tesseract` (`eng`, `osd`) were actively executed (**PASS**). Chinese OCR (`chi_sim`) is not installed in this local Windows environment; English scanned PDFs are OCR-tested live, while non-installed OCR languages emit explicit `OCR_UNRELIABLE_VERIFY_PNG` / `partial` honesty disclosures rather than silent extrapolation.
- **What Automated Verification Proves vs. Does Not Prove**: `verify_notes.py` deterministically audits anchor existence, verbatim quote text match (including same-page cross-block spans while rejecting off-by-one paragraph shifts), decimal/alnum-boundary numeric grounding (keeping `key_findings` & `sections` strictly locally anchored while tiering corpus-verified macro-synthesis numbers cleanly as `low`), strict same-dimension unit boundaries, directional polarity, negation flips, cross-domain metric-family identity, table-row cell attribution, missing `src_blob` unanchored rejection, warning severity gating (`high / medium / low`), contracted subdirectory companion paths, and CSV/JSONL companion schema + cross-reference integrity. Automated checks **cannot** replace domain-expert review of nuanced scientific interpretation; accordingly, we report exact machine-verified metrics and never claim "0 hallucinations".

## 2. Canonical Single-Version Equal-Denominator A/B Comparison (`deepseek-flash`, v5.0.0)

Both Base (no skill) and Skill v5.0 outputs were evaluated on the **exact same pre-frozen [`benchmarks/claim_set.json`](claim_set.json)** (31 ground-truth scientific claims across Cases 1–4) and the **exact same parsed `doc_index.json`**. A **Base Canonicalizer** maps Base's non-standard JSON keys (`statement_zh`, `claim_zh`, `quantitative_findings`, `title_en`, `quote_en`, `documents[].structure`) onto identical canonical fields; any schema container genuinely omitted by Base or a strict contract is reported explicitly as `unknown` (never as fake `0.0`).

### 2.1 Equal-Denominator Scientific Claim & Grounding Quality

| Case | Run ID | Condition | Claims Denom | Claim Coverage | Value & Unit Acc | Condition Preserv | Exact-Page Grounding | Gold Section Recall | Verbatim Quote Hits (Same Index) | Exact-Page Quote Rate | Schema Unknowns |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Case 1 (Attention 15p) | `c1_base_final` | Base | 8 | 8/8 (100.0%) | 8/8 (100.0%) | 8/8 (100.0%) | 8/8 (100.0%) | 24/24 (100.0%) | 41/42 (97.6%) | 95.2% | `none` |
| Case 1 (Attention 15p) | `c1_skill_v50_r01` | Skill v5.0 | 8 | 8/8 (100.0%) | 8/8 (100.0%) | 8/8 (100.0%) | 8/8 (100.0%) | 24/24 (100.0%) | 71/71 (100.0%) | 100.0% | `none` |
| Case 2 (Attention+ResNet 27p) | `c2_base_final` | Base | 9 | 9/9 (100.0%) | 9/9 (100.0%) | 8/9 (88.9%) | 9/9 (100.0%) | 13/14 (92.9%) | 31/37 (83.8%) | 83.8% | `none` |
| Case 2 (Attention+ResNet 27p) | `c2_skill_v50_r01` | Skill v5.0 | 9 | 9/9 (100.0%) | 9/9 (100.0%) | 8/9 (88.9%) | 9/9 (100.0%) | 14/14 (100.0%) | 144/144 (100.0%) | 99.3% | `none` |
| Case 3 (Scaling 30p + Trap) | `c3_base_final` | Base | 7 | 7/7 (100.0%) | 7/7 (100.0%) | 6/7 (85.7%) | 6/6 (100.0%) | unknown | 32/53 (60.4%) | 60.4% | `paper_card, sections` |
| Case 3 (Scaling 30p + Trap) | `c3_skill_v50_r01` | Skill v5.0 | 7 | 7/7 (100.0%) | 7/7 (100.0%) | 7/7 (100.0%) | 6/6 (100.0%) | unknown | 45/45 (100.0%) | 100.0% | `paper_card, sections` |
| Case 4 (ZH Dual + OCR + Enc) | `c4_base_v41` | Base | 7 | 7/7 (100.0%) | 7/7 (100.0%) | 7/7 (100.0%) | 6/6 (100.0%) | 8/8 (100.0%) | 18/18 (100.0%) | 100.0% | `paper_card` |
| Case 4 (ZH Dual + OCR + Enc) | `c4_skill_v50_r01` | Skill v5.0 | 7 | 7/7 (100.0%) | 7/7 (100.0%) | 7/7 (100.0%) | 6/6 (100.0%) | 8/8 (100.0%) | 24/24 (100.0%) | 100.0% | `none` |

**4-Case Equal-Denominator Aggregate (31 frozen claims)**:
- **Claim Coverage**: Base `100.0%` vs. Skill v5.0 **`100.0%`**
- **Value & Unit Accuracy**: Base `100.0%` vs. Skill v5.0 **`100.0%`**
- **Condition Preservation**: Base `93.5%` vs. Skill v5.0 **`96.8%`**
- **Exact-Page Grounding**: Base `100.0%` vs. Skill v5.0 **`100.0%`**
- **Verbatim Quote Hit Rate (identical `doc_index.json`)**: Base `122/150` (`81.3%`, `28` missed quotes) vs. Skill v5.0 **`284/284` (`100.0%`, `0` missed quotes)**
- **Exact-Page Quote Match Rate**: Base `80.7%` vs. Skill v5.0 **`99.7%`**

### 2.2 Efficiency, Stability & Warning-Severity Release Gate

| Case | Run ID | Condition | Stop Reason | Requests | Wall Time (s) | Total Tokens | 16k Truncs | Verify Runs | Gate Passed | Errors | Warnings (H/M/L) | Numeric Grounding (Report) |
|---|---|---|---|---:|---:|---:|---:|---:|---|---:|---|---:|
| Case 1 (Attention 15p) | `c1_base_final` | Base | `finished(stop)` | 55 | 554.53 | 3,237,764 | 0 | 0 | N/A | N/A | `N/A (no verifier)` | N/A |
| Case 1 (Attention 15p) | `c1_skill_v50_r01` | Skill v5.0 | `finished(stop)` | 26 | 291.53 | 1,338,665 | 0 | 2 | True | 0 | `0/8/17` | 97.5% |
| Case 2 (Attention+ResNet 27p) | `c2_base_final` | Base | `finished(stop)` | 53 | 533.25 | 4,221,319 | 1 | 0 | N/A | N/A | `N/A (no verifier)` | N/A |
| Case 2 (Attention+ResNet 27p) | `c2_skill_v50_r01` | Skill v5.0 | `finished(stop)` | 27 | 301.33 | 1,850,575 | 0 | 2 | True | 0 | `0/32/36` | 94.6% |
| Case 3 (Scaling 30p + Trap) | `c3_base_final` | Base | `finished(stop)` | 56 | 389.77 | 3,009,465 | 0 | 0 | N/A | N/A | `N/A (no verifier)` | N/A |
| Case 3 (Scaling 30p + Trap) | `c3_skill_v50_r01` | Skill v5.0 | `finished(stop)` | 26 | 157.95 | 1,325,389 | 0 | 1 | True | 0 | `0/73/1` | 43.3% |
| Case 4 (ZH Dual + OCR + Enc) | `c4_base_v41` | Base | `finished(stop)` | 45 | 493.33 | 2,247,074 | 1 | 0 | N/A | N/A | `N/A (no verifier)` | N/A |
| Case 4 (ZH Dual + OCR + Enc) | `c4_skill_v50_r01` | Skill v5.0 | `finished(stop)` | 21 | 197.55 | 653,058 | 0 | 1 | True | 0 | `0/19/19` | 91.2% |

**4-Case Total Efficiency Delta (identical `deepseek-flash` & 64-req budget)**:
- **Total Requests**: Base `209` -> Skill v5.0 **`100`** (`+52.2%` reduction)
- **Total Wall Time**: Base `1970.88s` -> Skill v5.0 **`948.36s`** (`+51.9%` faster)
- **Total Tokens**: Base `12,715,622` -> Skill v5.0 **`5,167,687`** (`+59.4%` fewer tokens)

## 3. Row-Level Parser Gold-Standard Evaluation (Audit Item A8)

Evaluated `scripts/parse_and_index.py` (v5.0.0, `pymupdf` backend) against 3 independent public arXiv papers (machine-readable details in [`benchmarks/parser_gold_eval_v50.json`](parser_gold_eval_v50.json)), measuring both false negatives (missed real sections / table rows) and false positives (TOC/header noise headings):

| Paper | Backend | Gold Core Sections | Section Recall | Section FN | Checked Heading FP / Dup TOC | Gold Table Rows/Cells | Table-Cell Recall |
|---|---|---:|---:|---:|---:|---:|---:|
| Attention Is All You Need (arXiv:1706.03762, 15p) | `pymupdf` | 24 | 100.0% | 0 | 0 | 11/11 | 100.0% |
| Deep Residual Learning for Image Recognition (arXiv:1512.03385, 12p 2-col IEEE) | `pymupdf` | 12 | 100.0% | 0 | 0 | 9/9 | 100.0% |
| Scaling Laws for Neural Language Models (arXiv:2001.08361, 30p) | `pymupdf` | 8 | 100.0% | 0 | 0 | 9/9 | 100.0% |
| **Aggregate (3 Papers)** | `pymupdf` | 44 | **100.0%** | **0** | **0** | **29/29** | **100.0%** |

## 4. Historical Official Submissions (Non-Canonical Reference Only)

The following historical platform submissions pre-date v4.x/v5.0 local DeepSeek engineering and are retained solely for version-lineage clarity (they do **not** grade v5.0):
- Attempt `#141628` (v1.0): `harbor_score = 69.3333`
- Attempt `#142189` (v2.0): `harbor_score = 66.3333`
- Attempt `#143107` (v3.0, `playground-arm-v3.zip`): `harbor_score = 71.0` (`trace_factor = 1.0`, `harbor_errors = 0`).

## 5. Self-Contained Reproducibility Commands (Inside Skill Package)

```bash
python3 tests/run_self_tests.py
python3 benchmarks/eval_notes_benchmark.py --index <doc_index.json> --plan <case_plan.json> --candidate base=<base_dir>/result.json --candidate skill=<skill_dir>/result.json --json
```

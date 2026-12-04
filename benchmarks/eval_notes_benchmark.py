#!/usr/bin/env python3
"""Reusable fair-comparison benchmark scorer for literature structured notes.

Evaluates one or two candidate result.json files (e.g. Base Agent vs. Skill Agent)
on the SAME document index and case plan across 7 objective, reproducible metrics:
  1. Contract compliance
  2. Native section coverage & order fidelity
  3. Source anchor validity rate
  4. 4-tier verbatim quote verification rate
  5. Numeric grounding rate
  6. Precondition-binding rate on findings
  7. Core 6-dimension scientific coverage

Usage:
    python3 benchmarks/eval_notes_benchmark.py \
      --index /path/to/doc_index.json \
      --plan /path/to/case_plan.json \
      --candidate skill=/path/to/skill_result.json \
      --candidate baseline=/path/to/base_result.json
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

sys.dont_write_bytecode = True
SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import common  # noqa: E402


def score_candidate(label: str, result_path: Path, index_path: Path, plan_path: Path, output_dir: Path) -> Dict[str, Any]:
    """Run verify_notes.py on one candidate output and compute a transparent 7-metric scorecard."""
    with tempfile.TemporaryDirectory(prefix="bench_eval_") as td:
        rep_path = Path(td) / "report.json"
        cmd = [
            sys.executable,
            str(SCRIPTS_DIR / "verify_notes.py"),
            "--result", str(result_path),
            "--index", str(index_path),
            "--output-dir", str(output_dir),
            "--report", str(rep_path),
        ]
        if plan_path.exists():
            cmd += ["--plan", str(plan_path)]
        subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
        if not rep_path.exists():
            return {"label": label, "error": "verify_notes failed to produce report", "composite_proxy": 0.0}
        rep = common.load_json(rep_path)

    m = rep["summary_metrics"]
    dims_str = str(m.get("core_dimensions_covered", "0/6"))
    try:
        d_cov, d_tot = [int(x) for x in dims_str.split("/")]
        dim_rate = d_cov / max(1, d_tot)
    except Exception:
        dim_rate = 0.0

    sec_cov = m["section_coverage_rate"] if m.get("section_coverage_rate") is not None else 0.0
    sec_ord = m["section_order_fidelity"] if m.get("section_order_fidelity") is not None else 0.0
    precond = m["precondition_binding_rate"] if m.get("precondition_binding_rate") is not None else 0.0

    # Transparent unweighted diagnostic rubric (purely for local self-evaluation; NOT an official platform score)
    proxy = round(
        100.0 * (
            0.20 * (1.0 if m["contract_ok"] else 0.0)
            + 0.15 * (0.5 * sec_cov + 0.5 * sec_ord)
            + 0.20 * float(m["anchor_valid_rate"])
            + 0.20 * float(m["quote_verified_rate"])
            + 0.10 * float(m["numeric_grounding_rate"])
            + 0.08 * float(precond)
            + 0.07 * float(dim_rate)
        ),
        2,
    )
    return {
        "label": label,
        "passed_hard_gates": rep["passed"],
        "contract_ok": m["contract_ok"],
        "section_coverage": sec_cov,
        "section_order_fidelity": sec_ord,
        "anchor_valid_rate": m["anchor_valid_rate"],
        "quote_verified_rate": m["quote_verified_rate"],
        "numeric_grounding_rate": m["numeric_grounding_rate"],
        "precondition_binding_rate": precond,
        "core_dimensions_covered": dims_str,
        "errors": m["error_count"],
        "warnings": m["warning_count"],
        "local_diagnostic_index": proxy,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Fair side-by-side local benchmark evaluator for structured reading notes.")
    parser.add_argument("--index", required=True, help="Path to doc_index.json")
    parser.add_argument("--plan", default="", help="Optional path to case_plan.json")
    parser.add_argument("--output-dir", default="", help="Output directory for required-file checks (defaults to candidate parent)")
    parser.add_argument("--candidate", action="append", required=True, help="Candidate as label=/path/to/result.json (repeatable)")
    parser.add_argument("--json", action="store_true", help="Emit JSON table")
    args = parser.parse_args()

    index_path = Path(args.index)
    plan_path = Path(args.plan) if args.plan else Path("__none__")
    rows: List[Dict[str, Any]] = []

    for spec in args.candidate:
        if "=" not in spec:
            print(f"Invalid --candidate '{spec}'; expected label=/path/to/result.json", file=sys.stderr)
            return 2
        lbl, pstr = spec.split("=", 1)
        rp = Path(pstr)
        out_dir = Path(args.output_dir) if args.output_dir else rp.parent
        rows.append(score_candidate(lbl.strip(), rp, index_path, plan_path, out_dir))

    if args.json:
        print(json.dumps({"local_benchmark_comparison": rows}, ensure_ascii=False, indent=2))
    else:
        print("=== LOCAL FAIR-COMPARISON DIAGNOSTIC SCORECARD (NOT OFFICIAL PLATFORM SCORE) ===")
        hdr = f"{'Candidate':16s} | {'Pass':5s} | {'Contract':8s} | {'SecCov':6s} | {'Order':5s} | {'Anchor':6s} | {'Quote':6s} | {'Num':6s} | {'Precond':7s} | {'Dims':4s} | {'DiagIdx':7s}"
        print(hdr)
        print("-" * len(hdr))
        for r in rows:
            print(
                f"{r['label']:16s} | {str(r.get('passed_hard_gates')):5s} | {str(r.get('contract_ok')):8s} | "
                f"{r.get('section_coverage', 0)*100:5.1f}% | {r.get('section_order_fidelity', 0)*100:4.1f}% | "
                f"{r.get('anchor_valid_rate', 0)*100:5.1f}% | {r.get('quote_verified_rate', 0)*100:5.1f}% | "
                f"{r.get('numeric_grounding_rate', 0)*100:5.1f}% | {r.get('precondition_binding_rate', 0)*100:6.1f}% | "
                f"{str(r.get('core_dimensions_covered', '?')):4s} | {r.get('local_diagnostic_index', 0):7.2f}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

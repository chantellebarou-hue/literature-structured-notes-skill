#!/usr/bin/env python3
"""Reusable fair-comparison local benchmark scorer for literature structured notes (v5.0).

Evaluates candidate result.json files on the SAME document index and case plan across
8 transparent local diagnostic metrics while enforcing ISOLATED per-candidate output directories
(so one candidate can NEVER borrow another candidate's required companion files):
  1. Contract compliance (isolated per-candidate output_dir)
  2. Semantic audit (unit/direction/group/precondition check)
  3. Native section coverage & order fidelity (per-document across all docs)
  4. Source anchor validity rate
  5. Literal verbatim quote text-hit rate (None/N/A when denominator=0)
  6. Numeric grounding rate (None/N/A when denominator=0)
  7. Precondition-binding rate on findings
  8. Core 6-dimension non-empty coverage

Usage:
    python3 benchmarks/eval_notes_benchmark.py \
      --index /path/to/doc_index.json \
      --plan /path/to/case_plan.json \
      --candidate example=/path/to/dir_a/result.json \
      --candidate deliberately_invalid=/path/to/dir_b/result.json
    # Or specify explicit isolated output dir per candidate via '::':
      --candidate candA=/path/to/a/result.json::/path/to/a_out
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True
SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import common  # noqa: E402


def _fmt_pct(val: Optional[float], width: int = 6) -> str:
    if val is None:
        return f"{'N/A':>{width}s}"
    return f"{val * 100:{width - 1}.1f}%"


def score_candidate(label: str, result_path: Path, index_path: Path, plan_path: Path, output_dir: Path) -> Dict[str, Any]:
    """Run verify_notes.py on one candidate output inside its own isolated output_dir."""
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
        subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=common.subprocess_utf8_env(), timeout=60, check=False)
        if not rep_path.exists():
            return {"label": label, "output_dir": str(output_dir), "error": "verify_notes failed to produce report", "local_diagnostic_index": 0.0}
        rep = common.load_json(rep_path)

    m = rep["summary_metrics"]
    dims_str = str(m.get("core_dimensions_covered", "0/6"))
    try:
        d_cov, d_tot = [int(x) for x in dims_str.split("/")]
        dim_rate = d_cov / max(1, d_tot)
    except Exception:
        dim_rate = 0.0

    sec_cov = m.get("section_coverage_rate")
    sec_ord = m.get("section_order_fidelity")
    anc_rate = m.get("anchor_valid_rate")
    q_rate = m.get("quote_verified_rate")
    num_rate = m.get("numeric_grounding_rate")
    precond = m.get("precondition_binding_rate")
    sem_ok = bool(m.get("semantic_audit_passed", True))

    # Honest zero-denominator handling: None contributes 0.0 (never inflated to 1.0!)
    proxy = round(
        100.0 * (
            0.18 * (1.0 if m["contract_ok"] else 0.0)
            + 0.12 * (1.0 if sem_ok else 0.0)
            + 0.15 * (0.5 * (sec_cov or 0.0) + 0.5 * (sec_ord or 0.0))
            + 0.18 * float(anc_rate or 0.0)
            + 0.17 * float(q_rate or 0.0)
            + 0.08 * float(num_rate or 0.0)
            + 0.06 * float(precond or 0.0)
            + 0.06 * float(dim_rate)
        ),
        2,
    )
    return {
        "label": label,
        "output_dir": str(output_dir.resolve()),
        "passed_hard_gates": rep["passed"],
        "contract_ok": m["contract_ok"],
        "semantic_audit_passed": sem_ok,
        "section_coverage": sec_cov,
        "section_order_fidelity": sec_ord,
        "anchor_valid_rate": anc_rate,
        "quote_verified_rate": q_rate,
        "numeric_grounding_rate": num_rate,
        "precondition_binding_rate": precond,
        "core_dimensions_covered": dims_str,
        "errors": m["error_count"],
        "warnings": m["warning_count"],
        "local_diagnostic_index": proxy,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Isolated-directory local benchmark evaluator for structured reading notes.")
    parser.add_argument("--index", required=True, help="Path to doc_index.json")
    parser.add_argument("--plan", default="", help="Optional path to case_plan.json")
    parser.add_argument(
        "--candidate",
        action="append",
        required=True,
        help="Candidate as label=/path/to/result.json or label=/path/to/result.json::/path/to/isolated_out_dir",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON table")
    args = parser.parse_args()

    index_path = Path(args.index)
    plan_path = Path(args.plan) if args.plan else Path("__none__")
    rows: List[Dict[str, Any]] = []
    seen_dirs: Dict[str, str] = {}

    for spec in args.candidate:
        if "=" not in spec:
            print(f"Invalid --candidate '{spec}'; expected label=/path/to/result.json[::/path/to/out_dir]", file=sys.stderr)
            return 2
        lbl, rhs = spec.split("=", 1)
        if "::" in rhs:
            pstr, odir_str = rhs.split("::", 1)
            rp = Path(pstr)
            out_dir = Path(odir_str)
        else:
            rp = Path(rhs)
            out_dir = rp.parent
        od_key = str(out_dir.resolve())
        if od_key in seen_dirs:
            print(
                f"ERROR: Candidate '{lbl.strip()}' shares output_dir '{od_key}' with '{seen_dirs[od_key]}'. "
                f"Each candidate MUST use its own isolated output directory so companion files cannot leak across candidates.",
                file=sys.stderr,
            )
            return 2
        seen_dirs[od_key] = lbl.strip()
        rows.append(score_candidate(lbl.strip(), rp, index_path, plan_path, out_dir))

    if args.json:
        print(json.dumps({"local_benchmark_comparison": rows}, ensure_ascii=False, indent=2))
    else:
        print("=== LOCAL DIAGNOSTIC SCORECARD (ISOLATED DIRS; NOT AN OFFICIAL PLATFORM SCORE) ===")
        hdr = f"{'Candidate':20s} | {'Pass':5s} | {'Contract':8s} | {'SemOK':5s} | {'SecCov':6s} | {'Order':5s} | {'Anchor':6s} | {'Quote':6s} | {'Num':6s} | {'Precond':7s} | {'Dims':4s} | {'DiagIdx':7s}"
        print(hdr)
        print("-" * len(hdr))
        for r in rows:
            print(
                f"{r['label']:20s} | {str(r.get('passed_hard_gates')):5s} | {str(r.get('contract_ok')):8s} | {str(r.get('semantic_audit_passed')):5s} | "
                f"{_fmt_pct(r.get('section_coverage'), 6)} | {_fmt_pct(r.get('section_order_fidelity'), 5)} | "
                f"{_fmt_pct(r.get('anchor_valid_rate'), 6)} | {_fmt_pct(r.get('quote_verified_rate'), 6)} | "
                f"{_fmt_pct(r.get('numeric_grounding_rate'), 6)} | {_fmt_pct(r.get('precondition_binding_rate'), 7)} | "
                f"{str(r.get('core_dimensions_covered', '?')):4s} | {r.get('local_diagnostic_index', 0):7.2f}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

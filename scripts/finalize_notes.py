#!/usr/bin/env python3
"""One-command R4 cryptographic render-verify-bind closure CLI (v5.0).

Executes the exact 5-step zero-drift closure in ONE shell call (~0.4s):
  1. Verifies /app/output/result.json exists and is valid JSON
  2. Draft renders contracted companion files (NO --report flag -> never reads stale reports!)
  3. Runs verify_notes.py --strict -> writes case_id + result_sha256 into verification_report.json
  4. Renders final companion files bound to THIS exact verification_report.json (--report)
  5. Runs verify_notes.py --strict --verify-rendered to confirm Markdown frontmatter, CSV, JSONL,
     and Office previews match THIS exact result.json SHA-256 and verified metrics!
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

sys.dont_write_bytecode = True
SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

import common  # noqa: E402


def _normalize_output_relpath(raw_rf: str) -> str:
    """Preserve contracted subdirectories under /app/output/ (e.g., /app/output/reports/notes.md -> reports/notes.md)."""
    s = str(raw_rf).replace("\\", "/").strip()
    if s.startswith("/app/output/"):
        return s[len("/app/output/"):].lstrip("/")
    if s.startswith("output/"):
        return s[len("output/"):].lstrip("/")
    if "/" in s and not s.startswith("/"):
        return s.lstrip("/")
    return Path(s).name


def _resolve_companion_name(explicit_arg: Optional[str], ext: str, default_name: str, req_files: List[str], strict_contract: bool) -> Optional[str]:
    """Resolve contracted companion relative path (preserving subdirectories like reports/notes.md)."""
    if explicit_arg is not None:
        return None if explicit_arg.lower() == "none" else explicit_arg
    for rf in req_files:
        rel = _normalize_output_relpath(rf)
        if rel.lower().endswith(ext):
            return rel
    if not strict_contract:
        return default_name
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="One-command R4 draft-render -> strict-verify -> bound-render -> verify-rendered closure.")
    parser.add_argument("--result", default=None, help="Path to result.json (defaults to <output-dir>/result.json)")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory containing doc_index.json & case_plan.json")
    parser.add_argument("--output-dir", default="/app/output", help="Output directory for deliverables")
    parser.add_argument("--md-name", default=None, help="Markdown filename override (auto-detects contracted .md or defaults to structured_notes.md; 'none' to skip)")
    parser.add_argument("--csv-name", default=None, help="CSV filename override (auto-detects contracted .csv or defaults to paper_card.csv; 'none' to skip)")
    parser.add_argument("--jsonl-name", default=None, help="JSONL filename override (auto-detects contracted .jsonl or defaults to knowledge_points.jsonl; 'none' to skip)")
    parser.add_argument("--custom-md", default=None, help="Optional custom Markdown sections file (auto-detected at <work-dir>/custom_sections.md if present)")
    parser.add_argument("--allow-warnings", action="store_true", help="Debug only: allow high-severity warnings to pass release gate")
    args = parser.parse_args()

    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    result_path = Path(args.result) if args.result else (output_dir / "result.json")
    index_path = work_dir / "doc_index.json"
    plan_path = work_dir / "case_plan.json"
    report_path = work_dir / "verification_report.json"

    if not result_path.exists():
        print(f"ERROR: result.json not found: {result_path}", file=sys.stderr)
        return 2

    plan = common.load_json(plan_path) if plan_path.exists() else {}
    oc = plan.get("output_contract", {}) if isinstance(plan, dict) else {}
    req_files = list(oc.get("required_files") or [])
    strict_c = bool(oc.get("strict_additional_properties"))

    md_target = _resolve_companion_name(args.md_name, ".md", "structured_notes.md", req_files, strict_c)
    csv_target = _resolve_companion_name(args.csv_name, ".csv", "paper_card.csv", req_files, strict_c)
    jsonl_target = _resolve_companion_name(args.jsonl_name, ".jsonl", "knowledge_points.jsonl", req_files, strict_c)
    custom_md_path = Path(args.custom_md) if args.custom_md else (work_dir / "custom_sections.md")

    def _render_args(include_report: bool) -> List[str]:
        cmd = [
            sys.executable, str(SCRIPTS_DIR / "render_notes.py"),
            "--result", str(result_path),
            "--index", str(index_path),
            "--plan", str(plan_path),
        ]
        if include_report:
            cmd += ["--report", str(report_path)]
        if custom_md_path.exists() and custom_md_path.stat().st_size > 0:
            cmd += ["--custom-md", str(custom_md_path)]
        for target_rel in (md_target, csv_target, jsonl_target):
            if target_rel:
                (output_dir / target_rel).parent.mkdir(parents=True, exist_ok=True)
        cmd += ["--md-out", str(output_dir / md_target) if md_target else "none"]
        if csv_target:
            cmd += ["--csv-out", str(output_dir / csv_target)]
        if jsonl_target:
            cmd += ["--jsonl-out", str(output_dir / jsonl_target)]
        return cmd

    def _verify_args(verify_rendered: bool) -> List[str]:
        cmd = [
            sys.executable, str(SCRIPTS_DIR / "verify_notes.py"),
            "--result", str(result_path),
            "--index", str(index_path),
            "--plan", str(plan_path),
            "--output-dir", str(output_dir),
            "--report", str(report_path),
            "--strict",
        ]
        if verify_rendered:
            cmd.append("--verify-rendered")
        if args.allow_warnings:
            cmd.append("--allow-high-warnings")
        return cmd

    # Step 1: Draft render (NO --report -> guarantees fresh companion files without stale metrics)
    sub_env = common.subprocess_utf8_env()
    r_draft = subprocess.run(_render_args(include_report=False), capture_output=True, text=True, encoding="utf-8", errors="replace", env=sub_env, timeout=60, check=False)
    if r_draft.returncode != 0:
        print("[finalize_notes] Draft render failed:", file=sys.stderr)
        print(r_draft.stderr, file=sys.stderr)
        return r_draft.returncode

    # Step 2: Strict verification (writes case_id + result_sha256 into verification_report.json)
    v1 = subprocess.run(_verify_args(verify_rendered=False), capture_output=True, text=True, encoding="utf-8", errors="replace", env=sub_env, timeout=90, check=False)
    if v1.returncode != 0:
        print("[finalize_notes] STRICT VERIFICATION FAILED — FIX THESE ERRORS AND RE-RUN finalize_notes.py:")
        print(v1.stdout)
        if v1.stderr:
            print(v1.stderr, file=sys.stderr)
        return v1.returncode

    # Step 3: Bound final render (--report verification_report.json)
    r_final = subprocess.run(_render_args(include_report=True), capture_output=True, text=True, encoding="utf-8", errors="replace", env=sub_env, timeout=60, check=False)
    if r_final.returncode != 0:
        print("[finalize_notes] Final bound render failed:", file=sys.stderr)
        print(r_final.stderr, file=sys.stderr)
        return r_final.returncode

    # Step 4: Final rendered binding check (--strict --verify-rendered)
    v2 = subprocess.run(_verify_args(verify_rendered=True), capture_output=True, text=True, encoding="utf-8", errors="replace", env=sub_env, timeout=90, check=False)
    print(r_final.stdout.strip())
    print(v2.stdout.strip())
    if v2.returncode != 0:
        if v2.stderr:
            print(v2.stderr, file=sys.stderr)
        return v2.returncode

    print("[finalize_notes] ALL CHECKS PASSED & CRYPTOGRAPHICALLY BOUND (rc=0). Ready to finish!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Optional Office Deliverable & Real Preview Exporter (v5.0).

Invoke ONLY when task.md / output_contract explicitly requests editable .docx or .xlsx deliverables.
Exports clean, structured .docx (via python-docx) and/or multi-sheet .xlsx (via openpyxl) from
verified result.json, then renders REAL verified PDF + PNG visual previews via LibreOffice (soffice)
+ pdftoppm/PyMuPDF (never creates empty or fake previews).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402


def _flat(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, list):
        return "; ".join(_flat(x) for x in val if _flat(x))
    if isinstance(val, dict):
        for k in ("summary", "statement", "description", "text", "anchor", "value"):
            if isinstance(val.get(k), str) and val[k].strip():
                return val[k].strip()
        return json.dumps(val, ensure_ascii=False)
    return str(val)


def export_docx(result: Dict[str, Any], out_path: Path, result_sha256: str) -> None:
    import docx  # type: ignore

    doc = docx.Document()
    card = result.get("paper_card") if isinstance(result.get("paper_card"), dict) else {}
    title = card.get("title") or result.get("actual_paper_title") or result.get("title") or f"Structured Notes ({result.get('case_id', '')})"
    doc.add_heading(str(title), level=0)
    doc.add_paragraph(f"Case ID: {result.get('case_id', '')} | Status: {result.get('status', '')} | Result SHA-256: {result_sha256[:16]}")

    exec_sum = result.get("executive_summary") or result.get("summary")
    if isinstance(exec_sum, str) and exec_sum.strip():
        doc.add_heading("1. Executive Summary", level=1)
        doc.add_paragraph(exec_sum.strip())

    # Paper Card(s)
    cards = result.get("paper_cards") if isinstance(result.get("paper_cards"), list) else ([card] if card else [])
    if cards:
        doc.add_heading("2. Structured Paper Card", level=1)
        for c in cards:
            if not isinstance(c, dict):
                continue
            if c.get("title"):
                doc.add_heading(str(c["title"]), level=2)
            tbl = doc.add_table(rows=1, cols=2)
            tbl.rows[0].cells[0].text = "Dimension"
            tbl.rows[0].cells[1].text = "Structured Content"
            for dim in ("authors", "year", "venue", "research_question", "data_and_materials", "method_and_conditions", "key_findings_summary", "conclusions", "limitations_and_boundaries"):
                if c.get(dim) not in (None, "", [], {}):
                    row = tbl.add_row().cells
                    row[0].text = dim
                    row[1].text = _flat(c[dim])

    findings = result.get("key_findings") or result.get("findings") or []
    if isinstance(findings, list) and findings:
        doc.add_heading("3. Condition-Bound Key Findings", level=1)
        for idx, f in enumerate(findings, start=1):
            if not isinstance(f, dict):
                continue
            fid = f.get("id") or f"F{idx}"
            doc.add_heading(f"{fid} ({f.get('epistemic_status', 'reported')} / {f.get('verification_mode', 'source_grounded')})", level=2)
            doc.add_paragraph(f"Claim: {_flat(f.get('finding') or f.get('claim') or f.get('statement'))}")
            if f.get("quantitative_evidence"):
                doc.add_paragraph(f"Quantitative Evidence: {_flat(f.get('quantitative_evidence'))}")
            if f.get("preconditions") or f.get("conditions"):
                doc.add_paragraph(f"Preconditions: {_flat(f.get('preconditions') or f.get('conditions'))}")
            if f.get("validity_boundary"):
                doc.add_paragraph(f"Validity Boundary: {_flat(f.get('validity_boundary'))}")
            if f.get("anchors"):
                doc.add_paragraph(f"Anchors: {_flat(f.get('anchors'))}")

    sections = result.get("sections") or []
    if isinstance(sections, list) and sections:
        doc.add_heading("4. Section-Aligned Notes", level=1)
        for sec in sections:
            if not isinstance(sec, dict):
                continue
            doc.add_heading(f"{sec.get('sec_id', '')} {sec.get('heading', '')}".strip(), level=2)
            if sec.get("summary"):
                doc.add_paragraph(_flat(sec["summary"]))
            for kp in sec.get("key_points") or []:
                doc.add_paragraph(_flat(kp), style="List Bullet")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))


def export_xlsx(result: Dict[str, Any], out_path: Path, result_sha256: str) -> None:
    import openpyxl  # type: ignore

    wb = openpyxl.Workbook()
    ws_card = wb.active
    ws_card.title = "Paper_Card"
    ws_card.append(["case_id", "status", "title", "authors", "year", "venue", "research_question", "data_and_materials", "method_and_conditions", "key_findings_summary", "conclusions", "limitations_and_boundaries", "result_sha256"])
    cards = result.get("paper_cards") if isinstance(result.get("paper_cards"), list) and result["paper_cards"] else [result.get("paper_card") if isinstance(result.get("paper_card"), dict) else result]
    for c in cards:
        if not isinstance(c, dict):
            continue
        ws_card.append([
            result.get("case_id", ""), result.get("status", ""),
            _flat(c.get("title") or result.get("actual_paper_title")), _flat(c.get("authors")),
            _flat(c.get("year")), _flat(c.get("venue")),
            _flat(c.get("research_question") or c.get("research_problem")),
            _flat(c.get("data_and_materials") or c.get("datasets")),
            _flat(c.get("method_and_conditions") or c.get("methodology")),
            _flat(c.get("key_findings_summary") or c.get("key_findings")),
            _flat(c.get("conclusions")),
            _flat(c.get("limitations_and_boundaries") or c.get("limitations")),
            result_sha256,
        ])

    ws_f = wb.create_sheet("Key_Findings")
    ws_f.append(["id", "finding", "quantitative_evidence", "preconditions", "validity_boundary", "epistemic_status", "verification_mode", "anchors"])
    for idx, f in enumerate(result.get("key_findings") or result.get("findings") or [], start=1):
        if isinstance(f, dict):
            ws_f.append([
                f.get("id") or f"F{idx}", _flat(f.get("finding") or f.get("claim")),
                _flat(f.get("quantitative_evidence")), _flat(f.get("preconditions") or f.get("conditions")),
                _flat(f.get("validity_boundary")), f.get("epistemic_status", ""),
                f.get("verification_mode", ""), _flat(f.get("anchors")),
            ])

    ws_s = wb.create_sheet("Sections")
    ws_s.append(["doc_id", "sec_id", "heading", "pages", "purpose", "summary", "key_points", "anchors"])
    for sec in result.get("sections") or []:
        if isinstance(sec, dict):
            pgs = f"{sec.get('page_start', '')}-{sec.get('page_end', '')}" if sec.get("page_start") else ""
            ws_s.append([
                sec.get("doc_id", ""), sec.get("sec_id", ""), sec.get("heading", ""), pgs,
                _flat(sec.get("purpose")), _flat(sec.get("summary")),
                _flat(sec.get("key_points")), _flat(sec.get("anchors")),
            ])

    ws_k = wb.create_sheet("Knowledge_Points")
    ws_k.append(["id", "canonical_name", "aliases", "category", "definition", "verification_mode", "anchors"])
    for idx, kp in enumerate(result.get("knowledge_points") or [], start=1):
        if isinstance(kp, dict):
            ws_k.append([
                kp.get("id") or f"KP{idx}", _flat(kp.get("canonical_name") or kp.get("term")),
                _flat(kp.get("aliases")), _flat(kp.get("category")),
                _flat(kp.get("definition")), kp.get("verification_mode", ""), _flat(kp.get("anchors")),
            ])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(out_path))


def render_office_preview(office_path: Path, tools: Dict[str, Any]) -> List[str]:
    """Render real PDF + PNG previews using soffice + pdftoppm/pymupdf. Returns list of created valid preview paths."""
    created: List[str] = []
    soffice_bin = tools["cli_paths"].get("soffice") or tools["cli_paths"].get("libreoffice")
    if not soffice_bin:
        return created
    proc = subprocess.run(
        [soffice_bin, "--headless", "--convert-to", "pdf", "--outdir", str(office_path.parent), str(office_path)],
        capture_output=True, text=True, timeout=90, check=False,
    )
    pdf_path = office_path.with_suffix(".pdf")
    if proc.returncode == 0 and pdf_path.exists():
        ok, _ = common.validate_preview_file(pdf_path)
        if ok:
            created.append(str(pdf_path))
            pdftoppm_bin = tools["cli_paths"].get("pdftoppm")
            if pdftoppm_bin:
                prefix = office_path.parent / f"{office_path.stem}_page"
                subprocess.run([pdftoppm_bin, "-png", "-r", "150", str(pdf_path), str(prefix)], capture_output=True, timeout=60, check=False)
                for png in sorted(office_path.parent.glob(f"{office_path.stem}_page*.png")):
                    if common.validate_preview_file(png)[0]:
                        created.append(str(png))
            elif tools["python_modules"].get("pymupdf") or tools["python_modules"].get("fitz"):
                try:
                    import pymupdf as fitz  # type: ignore
                except ImportError:
                    import fitz  # type: ignore
                d = fitz.open(str(pdf_path))
                for i in range(min(len(d), 6)):
                    png = office_path.parent / f"{office_path.stem}_page-{i + 1}.png"
                    d[i].get_pixmap(dpi=150).save(str(png))
                    if common.validate_preview_file(png)[0]:
                        created.append(str(png))
                d.close()
    return created


def main() -> int:
    parser = argparse.ArgumentParser(description="Export verified result.json to optional .docx/.xlsx + real PDF/PNG preview.")
    parser.add_argument("--result", default="/app/output/result.json", help="Path to result.json")
    parser.add_argument("--docx-out", default=None, help="Optional .docx output path")
    parser.add_argument("--xlsx-out", default=None, help="Optional .xlsx output path")
    parser.add_argument("--render-preview", action="store_true", help="Render real PDF/PNG previews via LibreOffice")
    args = parser.parse_args()

    res_path = Path(args.result)
    if not res_path.exists():
        print(f"ERROR: result.json not found: {res_path}", file=sys.stderr)
        return 2
    raw = res_path.read_bytes()
    sha = common.sha256_bytes(raw)
    result = json.loads(raw.decode("utf-8-sig"))
    tools = common.probe_runtime_tools()
    outputs: List[str] = []

    if args.docx_out:
        if not tools["python_modules"].get("docx"):
            print("ERROR: python-docx not installed; cannot generate .docx.", file=sys.stderr)
            return 1
        dp = Path(args.docx_out)
        export_docx(result, dp, sha)
        outputs.append(f"docx={dp}")
        if args.render_preview:
            pvs = render_office_preview(dp, tools)
            outputs.append(f"docx_previews={len(pvs)}")
            if not pvs:
                print("WARNING: LibreOffice (soffice) unavailable; real PDF/PNG preview for .docx could not be rendered.", file=sys.stderr)

    if args.xlsx_out:
        if not tools["python_modules"].get("openpyxl"):
            print("ERROR: openpyxl not installed; cannot generate .xlsx.", file=sys.stderr)
            return 1
        xp = Path(args.xlsx_out)
        export_xlsx(result, xp, sha)
        outputs.append(f"xlsx={xp}")
        if args.render_preview:
            pvs = render_office_preview(xp, tools)
            outputs.append(f"xlsx_previews={len(pvs)}")
            if not pvs:
                print("WARNING: LibreOffice (soffice) unavailable; real PDF/PNG preview for .xlsx could not be rendered.", file=sys.stderr)

    print("[export_office] " + (", ".join(outputs) if outputs else "No outputs requested."))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

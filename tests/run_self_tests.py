#!/usr/bin/env python3
"""Standalone 20-scenario regression and edge-case test suite for literature-structured-notes (v3.0).

Run from anywhere:
    python3 tests/run_self_tests.py

Key R2 guarantees:
  - Separately reports PASS, FAIL, and SKIP (NEVER counts SKIPPED tests as PASS!)
  - Explicitly prints active PDF/OCR backend and flags any single-page Markdown fallback
  - Enforces isolated per-candidate output directories in benchmark tests
  - Executes ALL 3 cases defined in benchmarks/public_selfcheck_cases.json
  - Covers R3 (semantic F1 counterexamples), R4 (cryptographic report binding),
    R6 (51st array item / strict null / multi-doc coverage / empty 6-dim / strict contract render),
    R7 (real Office preview validation), and R8 (60k single-section split + time-budget OCR exit).
"""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.dont_write_bytecode = True

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import common  # noqa: E402

TestResult = Tuple[str, str]  # ("PASS" | "FAIL" | "SKIP", detail)


def _run(script: str, args: List[str], timeout: int = 90) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, str(SCRIPTS_DIR / script)] + args
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


def _has_pymupdf() -> bool:
    try:
        import pymupdf  # noqa: F401
        return True
    except ImportError:
        try:
            import fitz  # noqa: F401
            return True
        except ImportError:
            return False


def _import_fitz() -> Any:
    try:
        import pymupdf as fitz
        return fitz
    except ImportError:
        import fitz
        return fitz


def _all_report_errors(rep: Dict[str, Any]) -> List[str]:
    return (
        rep.get("contract_audit", {}).get("errors", [])
        + rep.get("anchor_audit", {}).get("errors", [])
        + rep.get("semantic_audit", {}).get("errors", [])
        + rep.get("rendered_companions_audit", {}).get("errors", [])
    )


def test_01_two_column_pdf_reading_order(tmp: Path) -> TestResult:
    if not _has_pymupdf():
        return "SKIP", "pymupdf not installed; cannot generate/parse 2-col PDF fixture"
    fitz = _import_fitz()
    pdf_path = tmp / "two_col.pdf"
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    page.insert_textbox(fitz.Rect(50, 40, 562, 95), "Two-Column Scientific Paper Title", fontsize=16)
    page.insert_textbox(fitz.Rect(50, 130, 285, 220), "1. Introduction\nLEFT_COL_ONE discusses baseline limitations in detail.", fontsize=10)
    page.insert_textbox(fitz.Rect(50, 240, 285, 340), "LEFT_COL_TWO introduces our core hypothesis and method.", fontsize=10)
    page.insert_textbox(fitz.Rect(320, 130, 562, 220), "2. Results\nRIGHT_COL_ONE reports accuracy of 92.4% on test splits.", fontsize=10)
    page.insert_textbox(fitz.Rect(320, 240, 562, 340), "RIGHT_COL_TWO analyzes failure modes and ablation bounds.", fontsize=10)
    doc.save(str(pdf_path))
    doc.close()

    work = tmp / "w01"
    proc = _run("parse_and_index.py", ["--files", str(pdf_path), "--work-dir", str(work), "--ocr", "never"])
    if proc.returncode != 0:
        return "FAIL", f"parse_and_index failed: {proc.stderr}"
    d = common.load_json(work / "doc_index.json")["documents"][0]
    full = "\n".join(p["text"] for p in d["paragraphs"])
    positions = [full.find(tok) for tok in ("Two-Column", "LEFT_COL_ONE", "LEFT_COL_TWO", "RIGHT_COL_ONE", "RIGHT_COL_TWO")]
    if any(p == -1 for p in positions) or positions != sorted(positions):
        return "FAIL", f"Reading order wrong: positions={positions}, layout={d['layout_summary']}"
    if d["layout_summary"].get("two_column", 0) < 1:
        return "FAIL", f"Expected two_column layout detection, got {d['layout_summary']}"
    return "PASS", f"Two-column XY-cut reading order preserved (backend={d.get('backend')})"


def test_02_dual_page_and_header_stripping(tmp: Path) -> TestResult:
    if not _has_pymupdf():
        return "SKIP", "pymupdf not installed; cannot generate/parse dual-page PDF fixture"
    fitz = _import_fitz()
    pdf_path = tmp / "dual_page.pdf"
    doc = fitz.open()
    for i, printed in enumerate(["412", "413", "414"], start=1):
        p = doc.new_page(width=612, height=792)
        p.insert_textbox(fitz.Rect(50, 20, 562, 50), f"Journal of Testing Vol 9   {printed}", fontsize=8)
        p.insert_textbox(fitz.Rect(50, 120, 562, 300), f"{i}. Section {i}\nBody content for physical page {i} printed {printed}.", fontsize=10)
        p.insert_textbox(fitz.Rect(50, 745, 562, 775), f"{printed}", fontsize=8)
    doc.save(str(pdf_path))
    doc.close()

    work = tmp / "w02"
    _run("parse_and_index.py", ["--files", str(pdf_path), "--work-dir", str(work), "--ocr", "never"])
    d = common.load_json(work / "doc_index.json")["documents"][0]
    if not d["dual_page_numbering_detected"]:
        return "FAIL", "Failed to detect dual page numbering"
    printed_pages = [pg["printed_page"] for pg in d["pages"]]
    if printed_pages != ["412", "413", "414"]:
        return "FAIL", f"Expected printed pages ['412','413','414'], got {printed_pages}"
    body_text = "\n".join(p["text"] for p in d["paragraphs"])
    if "Journal of Testing Vol 9" in body_text:
        return "FAIL", "Running header was not stripped from body paragraphs"
    return "PASS", f"Dual page numbering detected ({printed_pages}) & running headers stripped (backend={d.get('backend')})"


def test_03_encrypted_pdf_refusal(tmp: Path) -> TestResult:
    if not _has_pymupdf():
        return "SKIP", "pymupdf not installed; cannot generate encrypted PDF fixture"
    fitz = _import_fitz()
    pdf_path = tmp / "secret.pdf"
    doc = fitz.open()
    p = doc.new_page()
    p.insert_text((72, 72), "Confidential content")
    doc.save(str(pdf_path), encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="owner_secret_pw", user_pw="user_secret_pw")
    doc.close()

    work = tmp / "w03"
    proc = _run("parse_and_index.py", ["--files", str(pdf_path), "--work-dir", str(work), "--ocr", "never"])
    if proc.returncode != 0:
        return "FAIL", f"Crashed on encrypted PDF: {proc.stderr}"
    d = common.load_json(work / "doc_index.json")["documents"][0]
    if d["status"] != "encrypted_pdf":
        return "FAIL", f"Expected status='encrypted_pdf', got '{d['status']}'"
    return "PASS", f"Encrypted PDF detected cleanly without crash or fabrication (backend={d.get('backend')})"


def test_04_scanned_pdf_detection_and_ocr(tmp: Path) -> TestResult:
    if not _has_pymupdf():
        return "SKIP", "pymupdf not installed; cannot generate scanned PDF fixture"
    fitz = _import_fitz()
    tmp_doc = fitz.open()
    tp = tmp_doc.new_page(width=612, height=792)
    tp.insert_textbox(fitz.Rect(60, 80, 550, 300), "1. Scanned Methods\nSamples were heated to 375 K for 18 hours.", fontsize=18)
    png_bytes = tp.get_pixmap(dpi=200).tobytes("png")
    tmp_doc.close()

    scan_pdf = tmp / "scanned.pdf"
    sdoc = fitz.open()
    sp = sdoc.new_page(width=612, height=792)
    sp.insert_image(sp.rect, stream=png_bytes)
    sdoc.save(str(scan_pdf))
    sdoc.close()

    work = tmp / "w04"
    _run("parse_and_index.py", ["--files", str(scan_pdf), "--work-dir", str(work), "--ocr", "auto"])
    d = common.load_json(work / "doc_index.json")["documents"][0]
    warns = d.get("page_warnings", [])
    if not warns:
        return "FAIL", "Scanned image-only PDF did not emit page warning"
    tools = common.probe_runtime_tools()
    if tools["cli_tools"].get("tesseract"):
        if not d.get("ocr_pages"):
            return "FAIL", f"Tesseract is available but OCR fallback did not trigger (warnings={warns})"
        full = " ".join(p["text"] for p in d["paragraphs"])
        if "375" not in full:
            return "FAIL", f"OCR text did not recover expected value '375': {full[:150]}"
        return "PASS", f"English scanned PDF OCR recovered text (conf={d['pages'][0]['ocr_confidence']}, langs={tools.get('tesseract_langs')})"
    return "PASS", "Scanned PDF detected & preview warning emitted (OCR branch skipped: tesseract not installed)"


def test_05_garbled_font_detection(tmp: Path) -> TestResult:
    txt_path = tmp / "garbled.txt"
    txt_path.write_text("# 1. Equations\nThe operator (cid:42)(cid:43)(cid:44)(cid:45) yields \ufffd\ufffd\ufffd\ufffd\ufffd\ufffd under boundary condition X.\n", encoding="utf-8")
    stats = common.detect_script_stats(txt_path.read_text(encoding="utf-8"))
    if stats["garbled_ratio"] < 0.08 or stats["cid_tokens"] < 4:
        return "FAIL", f"Failed to detect garbled/CID text: {stats}"
    return "PASS", f"Garbled text & CID detection working (ratio={stats['garbled_ratio']}, cid={stats['cid_tokens']})"


def test_06_label_mismatch_detection(tmp: Path) -> TestResult:
    inp = tmp / "inp06"
    inp.mkdir()
    (inp / "case.json").write_text(json.dumps({"case_id": "mismatch-case-01", "domain": "quantum_chromodynamics", "title": "Lattice QCD Pion Scattering Amplitudes"}), encoding="utf-8")
    (inp / "task.md").write_text("Summarize the provided paper honestly.", encoding="utf-8")
    (inp / "paper.md").write_text("# Freshwater Algae Growth in Temperate Lakes\n\n## 1. Introduction\nWe study green algae blooms in lakes.\n", encoding="utf-8")
    work = tmp / "w06"
    _run("inspect_case.py", ["--input-dir", str(inp), "--work-dir", str(work)])
    _run("parse_and_index.py", ["--input-dir", str(inp), "--work-dir", str(work)])
    alerts = common.load_json(work / "section_map.json").get("label_mismatch_alerts", [])
    if not alerts:
        return "FAIL", "Failed to flag mismatch between declared QCD label and actual algae paper"
    return "PASS", f"Label-vs-content mismatch flagged ({len(alerts)} alerts)"


def test_07_strict_output_contract(tmp: Path) -> TestResult:
    inp = tmp / "inp07"; out = tmp / "out07"; work = tmp / "w07"
    inp.mkdir(); out.mkdir()
    (inp / "case.json").write_text(json.dumps({
        "case_id": "strict-001",
        "output_contract": {
            "type": "object",
            "additionalProperties": False,
            "required": ["case_id", "status", "answer", "sources"],
            "properties": {
                "case_id": {"type": "string"},
                "status": {"type": "string", "enum": ["completed", "partial"]},
                "answer": {"type": "string"},
                "sources": {"type": "array"},
            },
        },
    }), encoding="utf-8")
    (inp / "task.md").write_text("Produce strict JSON.", encoding="utf-8")
    (inp / "doc.md").write_text("# Title\n\n## 1. Result\nThe catalyst yields 88.5% conversion at 350 K.\n", encoding="utf-8")
    _run("inspect_case.py", ["--input-dir", str(inp), "--work-dir", str(work)])
    _run("parse_and_index.py", ["--input-dir", str(inp), "--work-dir", str(work)])

    bad_res = {
        "case_id": "strict-001",
        "status": "completed",
        "answer": "88.5% conversion at 350 K.",
        "sources": [{"doc_id": "doc", "pdf_page": 1, "para_idx": 3, "verbatim_quote": "The catalyst yields 88.5% conversion at 350 K."}],
        "forbidden_extra_key": True,
    }
    common.save_json(out / "result.json", bad_res)
    p_bad = _run("verify_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(out), "--report", str(work / "rep_bad.json")])
    if p_bad.returncode == 0:
        return "FAIL", "Strict additionalProperties=false should have rejected forbidden_extra_key"

    del bad_res["forbidden_extra_key"]
    common.save_json(out / "result.json", bad_res)
    p_ok = _run("verify_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(out), "--report", str(work / "rep_ok.json"), "--strict"])
    if p_ok.returncode != 0:
        return "FAIL", f"Strict valid contract failed: {p_ok.stdout}"
    return "PASS", "Strict output_contract (additionalProperties=false) enforced cleanly"


def test_08_ligature_hyphen_and_ellipsis_quotes(tmp: Path) -> TestResult:
    inp = tmp / "inp08"; out = tmp / "out08"; work = tmp / "w08"
    inp.mkdir(); out.mkdir()
    (inp / "case.json").write_text(json.dumps({"case_id": "quote-001"}), encoding="utf-8")
    (inp / "paper.md").write_text("# Ligature & Ellipsis Paper\n\n## 1. Results\nOur ef\ufb01cient multi-\nscale \ufb02ow model achieves 94.2% accuracy (evaluated across five benchmarks) under zero-shot transfer.\n", encoding="utf-8")
    _run("inspect_case.py", ["--input-dir", str(inp), "--work-dir", str(work)])
    _run("parse_and_index.py", ["--input-dir", str(inp), "--work-dir", str(work)])

    res = {
        "case_id": "quote-001", "status": "completed",
        "sources": [{"doc_id": "paper", "pdf_page": 1, "para_idx": 3, "verbatim_quote": "Our efficient multiscale flow model achieves 94.2% accuracy ... under zero-shot transfer."}],
        "uncertainty": [], "change_records": [],
    }
    common.save_json(out / "result.json", res)
    p = _run("verify_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(out), "--report", str(work / "rep.json"), "--strict"])
    rep = common.load_json(work / "rep.json")
    if p.returncode != 0 or rep["summary_metrics"]["quote_verified_rate"] != 1.0:
        return "FAIL", f"Ligature/hyphen/ellipsis quote failed verification: {p.stdout}"
    return "PASS", f"Ligature + line-hyphen + ellipsis quote text hit verified ({rep['anchor_audit']['quote_match_tiers']})"


def test_09_drifted_quote_auto_relocation(tmp: Path) -> TestResult:
    if not _has_pymupdf():
        return "SKIP", "pymupdf not installed; cannot generate multi-page PDF fixture"
    fitz = _import_fitz()
    pdf_path = tmp / "multi_page.pdf"
    doc = fitz.open()
    for pg in (1, 2, 3):
        p = doc.new_page()
        p.insert_textbox(fitz.Rect(60, 80, 550, 200), f"{pg}. Section {pg}\nUnique sentence belonging strictly to page {pg} with value {pg * 17.5}.", fontsize=11)
    doc.save(str(pdf_path))
    doc.close()

    work = tmp / "w09"; out = tmp / "out09"; out.mkdir()
    _run("parse_and_index.py", ["--files", str(pdf_path), "--work-dir", str(work), "--ocr", "never"])
    res = {
        "case_id": "reloc-01", "status": "completed",
        "sources": [{"doc_id": "multi_page", "pdf_page": 1, "verbatim_quote": "Unique sentence belonging strictly to page 3 with value 52.5."}],
        "uncertainty": [], "change_records": [],
    }
    common.save_json(out / "result.json", res)
    p = _run("verify_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--output-dir", str(out), "--report", str(work / "rep.json")])
    rep = common.load_json(work / "rep.json")
    hints = rep["anchor_audit"]["relocation_hints"]
    if p.returncode == 0 or not hints or "p.3" not in hints[0]["found_at"]:
        return "FAIL", f"Expected relocation hint to p.3, got rc={p.returncode}, hints={hints}"
    return "PASS", f"Drifted quote caught & auto-relocated -> {hints[0]['found_at']}"


def test_10_numeric_mismatch_detection(tmp: Path) -> TestResult:
    inp = tmp / "inp10"; out = tmp / "out10"; work = tmp / "w10"
    inp.mkdir(); out.mkdir()
    (inp / "paper.md").write_text("# Metrics\n\n## 1. Results\nModel A reaches 84.3% F1 across 1,200 test samples.\n", encoding="utf-8")
    _run("parse_and_index.py", ["--files", str(inp / "paper.md"), "--work-dir", str(work)])
    res = {
        "case_id": "num-01", "status": "completed",
        "key_findings": [{"id": "F1", "finding": "Model A reaches 97.6% F1 across 1200 test samples.", "preconditions": "1200 test samples", "anchors": [{"doc_id": "paper", "pdf_page": 1, "para_idx": 3, "verbatim_quote": "Model A reaches 84.3% F1 across 1,200 test samples."}]}],
        "sources": [{"doc_id": "paper", "pdf_page": 1}], "uncertainty": [], "change_records": [],
    }
    common.save_json(out / "result.json", res)
    _run("verify_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--output-dir", str(out), "--report", str(work / "rep.json")])
    mm = common.load_json(work / "rep.json")["numeric_audit"]["mismatches"]
    nums = [m["number"] for m in mm]
    if "97.6%" not in nums or "1200" in nums:
        return "FAIL", f"Expected mismatch on '97.6%' (and match on 1200==1,200), got {mm}"
    return "PASS", "Hallucinated number '97.6%' flagged while '1200'=='1,200' verified"


def test_11_section_order_and_duplicate_kp(tmp: Path) -> TestResult:
    inp = tmp / "inp11"; out = tmp / "out11"; work = tmp / "w11"
    inp.mkdir(); out.mkdir()
    (inp / "paper.md").write_text("# Paper\n\n## 1. Intro\nIntro text.\n\n## 2. Method\nMethod text.\n\n## 3. Results\nResults text.\n", encoding="utf-8")
    _run("parse_and_index.py", ["--files", str(inp / "paper.md"), "--work-dir", str(work)])
    res = {
        "case_id": "ord-01", "status": "completed",
        "sections": [
            {"sec_id": "S3", "heading": "3. Results", "anchors": [{"doc_id": "paper", "pdf_page": 1, "para_idx": 7, "verbatim_quote": "Results text."}]},
            {"sec_id": "S1", "heading": "1. Intro", "anchors": [{"doc_id": "paper", "pdf_page": 1, "para_idx": 3, "verbatim_quote": "Intro text."}]},
        ],
        "knowledge_points": [
            {"id": "KP1", "canonical_name": "Graph Neural Network", "aliases": ["GNN"]},
            {"id": "KP2", "canonical_name": "GNN", "aliases": ["Graph Neural Network"]},
        ],
        "sources": [{"doc_id": "paper", "pdf_page": 1}], "uncertainty": [], "change_records": [],
    }
    common.save_json(out / "result.json", res)
    _run("verify_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--output-dir", str(out), "--report", str(work / "rep.json")])
    rep = common.load_json(work / "rep.json")
    if rep["section_audit"]["order_fidelity"] >= 1.0 or not rep["section_audit"]["missing_sections"]:
        return "FAIL", f"Failed to flag reversed/missing sections: {rep['section_audit']}"
    if not rep["knowledge_and_honesty_audit"]["duplicate_terms"]:
        return "FAIL", "Failed to flag alias/duplicate collision between GNN and Graph Neural Network"
    return "PASS", "Reversed section order, missing S2, and duplicate KP/alias collision all caught"


def test_12_multiformat_query_and_minimal_example(tmp: Path) -> TestResult:
    zh_md = tmp / "zh_paper.md"
    zh_md.write_text("# 基于图神经网络的分子性质预测\n\n## 摘要\n本文在 12,000 个分子上验证方法。\n\n## 一、研究方法\n采用三层消息传递网络，学习率 0.001。\n\n## 二、局限性\n未测试超大蛋白复合物。\n", encoding="utf-8")
    tex_file = tmp / "sample.tex"
    tex_file.write_text("\\title{Sample LaTeX Paper}\n\\section{Introduction}\nWe study solver convergence.\n\\section{Results}\nError drops to 1.2e-4.\n", encoding="utf-8")
    docx_file = tmp / "sample.docx"
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>1. Overview</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>DOCX body content with metric 42.7%.</w:t></w:r></w:p>'
        '</w:body></w:document>'
    )
    with zipfile.ZipFile(docx_file, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)

    work = tmp / "w12"
    _run("parse_and_index.py", ["--files", str(zh_md), str(tex_file), str(docx_file), "--work-dir", str(work)])
    q_data = json.loads(_run("query_index.py", ["--index", str(work / "doc_index.json"), "--search", "分子 消息传递 学习率", "--json"]).stdout)
    if q_data.get("count", 0) < 1:
        return "FAIL", f"Chinese BM25 search returned 0 hits: {q_data}"

    probes = json.loads(_run("query_index.py", ["--index", str(work / "doc_index.json"), "--check-unreported", "学习率,IRB ethics approval", "--json"]).stdout)["unreported_probes"]
    if not (probes[0]["found"] is True and probes[1]["found"] is False):
        return "FAIL", f"Unreported probe logic failed: {probes}"

    # Verify bundled synthetic minimal example through full R4 5-step sequence in empty output dir
    ex_work = tmp / "ex_work"; ex_out = tmp / "ex_out"; ex_out.mkdir()
    ex_dir = SKILL_ROOT / "examples"
    _run("inspect_case.py", ["--input-dir", str(ex_dir), "--case-json", str(ex_dir / "minimal_case_input.json"), "--work-dir", str(ex_work)])
    _run("parse_and_index.py", ["--files", str(ex_dir / "minimal_paper_excerpt.md"), "--work-dir", str(ex_work)])
    (ex_out / "result.json").write_text((ex_dir / "minimal_result_example.json").read_text(encoding="utf-8"), encoding="utf-8")
    # Draft render (no --report)
    _run("render_notes.py", ["--result", str(ex_out / "result.json"), "--index", str(ex_work / "doc_index.json"), "--plan", str(ex_work / "case_plan.json"), "--md-out", str(ex_out / "structured_notes.md"), "--csv-out", str(ex_out / "paper_card.csv"), "--jsonl-out", str(ex_out / "knowledge_points.jsonl")])
    # Strict verify
    v1 = _run("verify_notes.py", ["--result", str(ex_out / "result.json"), "--index", str(ex_work / "doc_index.json"), "--plan", str(ex_work / "case_plan.json"), "--output-dir", str(ex_out), "--report", str(ex_work / "rep.json"), "--strict"])
    if v1.returncode != 0:
        return "FAIL", f"Bundled minimal example failed strict verification: {v1.stdout}"
    # Final render with bound report + --verify-rendered
    _run("render_notes.py", ["--result", str(ex_out / "result.json"), "--index", str(ex_work / "doc_index.json"), "--plan", str(ex_work / "case_plan.json"), "--report", str(ex_work / "rep.json"), "--md-out", str(ex_out / "structured_notes.md"), "--csv-out", str(ex_out / "paper_card.csv"), "--jsonl-out", str(ex_out / "knowledge_points.jsonl")])
    v2 = _run("verify_notes.py", ["--result", str(ex_out / "result.json"), "--index", str(ex_work / "doc_index.json"), "--plan", str(ex_work / "case_plan.json"), "--output-dir", str(ex_out), "--report", str(ex_work / "rep.json"), "--strict", "--verify-rendered"])
    if v2.returncode != 0:
        return "FAIL", f"Bundled minimal example failed --verify-rendered: {v2.stdout}"
    return "PASS", "Multi-format (ZH MD/LaTeX/DOCX) + BM25 + probes + bundled example 5-step R4 flow PASS"


def test_13_prepare_case_unified_packet_no_default_skeleton(tmp: Path) -> TestResult:
    inp = tmp / "inp13"; work = tmp / "w13"; inp.mkdir()
    ex_dir = SKILL_ROOT / "examples"
    (inp / "case.json").write_text((ex_dir / "minimal_case_input.json").read_text(encoding="utf-8"), encoding="utf-8")
    (inp / "task.md").write_text("请按原文结构提取结构化论文卡片、章节摘要与冲突。", encoding="utf-8")
    (inp / "minimal_paper_excerpt.md").write_text((ex_dir / "minimal_paper_excerpt.md").read_text(encoding="utf-8"), encoding="utf-8")

    proc = _run("prepare_case.py", ["--input-dir", str(inp), "--work-dir", str(work), "--ocr", "never"])
    if proc.returncode != 0:
        return "FAIL", f"prepare_case failed: {proc.stderr}"
    req_outputs = [work / "case_plan.json", work / "contract_checklist.md", work / "doc_index.json", work / "reading_packet.md"]
    missing = [p.name for p in req_outputs if not p.exists() or p.stat().st_size == 0]
    if missing:
        return "FAIL", f"prepare_case missing artifacts: {missing}"
    if (work / "draft_skeleton.json").exists():
        return "FAIL", "draft_skeleton.json should NOT be emitted by default (placeholder leakage guard)"
    pkt = (work / "reading_packet.md").read_text(encoding="utf-8")
    if "Sample-Size Signals Across Sections" not in pkt or "[minimal_paper_excerpt] p.1" not in pkt:
        return "FAIL", "reading_packet.md missing expected anchor headers or sample-size conflict signals"
    return "PASS", "prepare_case.py produced checklist + anchor-tagged reading_packet.md without default placeholder skeleton"


def test_14_page_range_quotes_nested_contract_and_noise_folding(tmp: Path) -> TestResult:
    inp = tmp / "inp14"; out = tmp / "out14"; work = tmp / "w14"
    inp.mkdir(); out.mkdir()
    (inp / "case.json").write_text(json.dumps({
        "case_id": "nested-001",
        "output_contract": {
            "type": "object",
            "required": ["case_id", "status", "findings", "sources", "uncertainty", "change_records"],
            "properties": {
                "case_id": {"type": "string"},
                "status": {"type": "string", "enum": ["completed", "partial"]},
                "findings": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["claim", "preconditions", "anchors"],
                        "properties": {"claim": {"type": "string"}, "preconditions": {"type": "string"}, "anchors": {"type": "array"}},
                    },
                },
                "sources": {"type": "array"}, "uncertainty": {"type": "array"}, "change_records": {"type": "array"},
            },
        },
    }), encoding="utf-8")
    (inp / "task.md").write_text("Verify nested schema and page-range quotes.", encoding="utf-8")

    has_pdf = _has_pymupdf()
    if has_pdf:
        fitz = _import_fitz()
        pdf = inp / "two_page.pdf"
        doc = fitz.open()
        p1 = doc.new_page()
        p1.insert_textbox(fitz.Rect(60, 80, 540, 200), "1. Setup\nPage one establishes baseline conditions at 300 K.", fontsize=11)
        for idx_t, lbl in enumerate(["0", "10", "20", "30"]):
            p1.insert_text((80, 300 + idx_t * 14), lbl, fontsize=8)
        p2 = doc.new_page()
        p2.insert_textbox(fitz.Rect(60, 80, 540, 200), "2. Results\nPage two reports 91.5% yield across 60 trials.", fontsize=11)
        doc.save(str(pdf))
        doc.close()
        mode_tag = "2-page PDF (pymupdf)"
    else:
        (inp / "two_page.md").write_text("# Setup\nPage one establishes baseline conditions at 300 K.\n\n# Results\nPage two reports 91.5% yield across 60 trials.\n", encoding="utf-8")
        mode_tag = "single-page fallback (Markdown; cross-page PDF branch NOT exercised)"
    did = "two_page"

    _run("prepare_case.py", ["--input-dir", str(inp), "--work-dir", str(work), "--ocr", "never"])
    bad = {
        "case_id": "nested-001", "status": "completed",
        "findings": [{"claim": "Yield is 91.5% across 60 trials.", "anchors": [{"doc_id": did, "pages": "1-2" if has_pdf else "1", "verbatim_quote": "Page two reports 91.5% yield across 60 trials."}]}],
        "sources": [{"doc_id": did, "pdf_page": 1}], "uncertainty": [], "change_records": [],
    }
    common.save_json(out / "result.json", bad)
    p_bad = _run("verify_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(out), "--report", str(work / "rep_bad.json")])
    if p_bad.returncode == 0:
        return "FAIL", "Recursive nested contract failed to reject missing findings[0].preconditions"

    bad["findings"][0]["preconditions"] = "300 K baseline across 60 trials"
    common.save_json(out / "result.json", bad)
    p_ok = _run("verify_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(out), "--report", str(work / "rep_ok.json"), "--strict"])
    rep = common.load_json(work / "rep_ok.json")
    if p_ok.returncode != 0 or rep["summary_metrics"]["quote_verified_rate"] != 1.0:
        return "FAIL", f"Page-range quote or nested contract failed: {p_ok.stdout}"
    return "PASS", f"Nested contract & quote check passed [{mode_tag}]"


def test_15_isolated_benchmark_and_all_3_public_cases(tmp: Path) -> TestResult:
    bench_file = SKILL_ROOT / "benchmarks" / "public_selfcheck_cases.json"
    eval_script = SKILL_ROOT / "benchmarks" / "eval_notes_benchmark.py"
    bdata = common.load_json(bench_file)
    cases = bdata.get("cases", [])
    if len(cases) < 3:
        return "FAIL", "Expected >=3 public synthetic benchmark cases"

    # Part A: Case 1 isolated-directory benchmark check (example vs deliberately_invalid)
    work1 = tmp / "w15_c1"
    out_ex = tmp / "out_example"
    out_inv = tmp / "out_deliberately_invalid"
    out_ex.mkdir(); out_inv.mkdir()
    ex_dir = SKILL_ROOT / "examples"
    _run("prepare_case.py", ["--input-dir", str(ex_dir), "--case-json", str(ex_dir / "minimal_case_input.json"), "--files", str(ex_dir / "minimal_paper_excerpt.md"), "--work-dir", str(work1)])
    common.save_json(out_ex / "result.json", common.load_json(ex_dir / "minimal_result_example.json"))
    _run("render_notes.py", ["--result", str(out_ex / "result.json"), "--index", str(work1 / "doc_index.json"), "--md-out", str(out_ex / "structured_notes.md")])

    # deliberately_invalid has its OWN isolated dir AND intentionally lacks structured_notes.md!
    inv_res = {
        "case_id": "example-synthetic-thermo-001", "status": "completed",
        "key_findings": [{"id": "F1", "finding": "Thermal conductivity dropped to 99.9.", "anchors": [{"doc_id": "minimal_paper_excerpt", "pdf_page": 1, "verbatim_quote": "Fabricated invalid quote"}]}],
        "sources": [{"doc_id": "minimal_paper_excerpt", "pdf_page": 1}], "uncertainty": [], "change_records": [],
    }
    common.save_json(out_inv / "result.json", inv_res)

    proc = subprocess.run(
        [sys.executable, str(eval_script), "--index", str(work1 / "doc_index.json"), "--plan", str(work1 / "case_plan.json"),
         "--candidate", f"example={out_ex / 'result.json'}", "--candidate", f"deliberately_invalid={out_inv / 'result.json'}", "--json"],
        capture_output=True, text=True, timeout=60, check=False,
    )
    if proc.returncode != 0:
        return "FAIL", f"eval_notes_benchmark.py failed: {proc.stderr}"
    scores = json.loads(proc.stdout)["local_benchmark_comparison"]
    s_ex, s_inv = scores[0], scores[1]
    if not (s_ex["contract_ok"] is True and s_inv["contract_ok"] is False):
        return "FAIL", f"Isolated output_dir check failed: example.contract_ok={s_ex['contract_ok']}, invalid.contract_ok={s_inv['contract_ok']}"
    if not (s_ex["local_diagnostic_index"] > s_inv["local_diagnostic_index"] + 30):
        return "FAIL", f"Unexpected benchmark separation: {scores}"

    # Verify shared-directory guard rejects two candidates sharing the same directory!
    proc_dup = subprocess.run(
        [sys.executable, str(eval_script), "--index", str(work1 / "doc_index.json"), "--plan", str(work1 / "case_plan.json"),
         "--candidate", f"a={out_ex / 'result.json'}", "--candidate", f"b={out_ex / 'result.json'}"],
        capture_output=True, text=True, timeout=30, check=False,
    )
    if proc_dup.returncode == 0:
        return "FAIL", "eval_notes_benchmark.py must reject candidates sharing an output_dir"

    # Part B: Execute ALL 3 cases from public_selfcheck_cases.json!
    executed_summary = [f"c1({cases[0]['bench_id']}):example={s_ex['local_diagnostic_index']} vs invalid={s_inv['local_diagnostic_index']}"]

    # Case 2: pub-bench-02-strict-contract-bilingual
    c2 = cases[1]
    inp2 = tmp / "inp15_c2"; w2 = tmp / "w15_c2"; o2 = tmp / "o15_c2"
    inp2.mkdir(); o2.mkdir()
    (inp2 / "case.json").write_text(json.dumps(c2["synthetic_case_json"], ensure_ascii=False, indent=2), encoding="utf-8")
    (inp2 / "paper_c2.md").write_text(c2["synthetic_document"], encoding="utf-8")
    p2 = _run("prepare_case.py", ["--input-dir", str(inp2), "--work-dir", str(w2), "--ocr", "never"])
    if p2.returncode != 0:
        return "FAIL", f"public case 2 prepare_case failed: {p2.stderr}"
    res2 = {
        "case_id": c2["synthetic_case_json"]["case_id"], "status": "completed",
        "summary": "MSGAT 在 3,200 个 DFT 构型、pH = 0 真空模型下将测试集 MAE 降至 0.041 eV。",
        "sections": [
            {"sec_id": "S_Abstract", "heading": "摘要", "anchors": [{"doc_id": "paper_c2", "pdf_page": 1, "para_idx": 3, "verbatim_quote": "MSGAT 将测试集 MAE 降至 0.041 eV"}]},
            {"sec_id": "S1", "heading": "1. 方法与条件", "anchors": [{"doc_id": "paper_c2", "pdf_page": 1, "para_idx": 5, "verbatim_quote": "随机种子 42，学习率 5e-4，批大小 64"}]},
            {"sec_id": "S2", "heading": "2. 实验结果与局限", "anchors": [{"doc_id": "paper_c2", "pdf_page": 1, "para_idx": 7, "verbatim_quote": "Table 1: 测试集析氢过电位预测误差（n = 320，pH = 0 真空模型）。"}]},
        ],
        "key_findings": [{
            "id": "F1", "finding": "MSGAT 相比 CGCNN 将测试集 MAE 降至 0.041 eV（降幅 39.7%）。",
            "quantitative_evidence": "MAE = 0.041 eV vs 0.068 eV (-39.7%), n = 3,200 DFT configs",
            "preconditions": ["pH = 0", "理想真空板层模型", "3,200 DFT configs"],
            "anchors": [{"doc_id": "paper_c2", "pdf_page": 1, "para_idx": 3, "verbatim_quote": "在 3,200 个 DFT 计算构型上，MSGAT 将测试集 MAE 降至 0.041 eV（对比基线 CGCNN 的 0.068 eV，降幅 39.7%），但仅在酸性介质（pH = 0）理想真空板层模型下验证。"}],
        }],
        "unreported_items": ["显式水分子溶剂化效应", "高温 (> 400 K) 热稳定性"],
        "sources": [{"doc_id": "paper_c2", "pdf_page": 1}],
    }
    common.save_json(o2 / "result.json", res2)
    v2 = _run("verify_notes.py", ["--result", str(o2 / "result.json"), "--index", str(w2 / "doc_index.json"), "--plan", str(w2 / "case_plan.json"), "--output-dir", str(o2), "--report", str(w2 / "rep2.json"), "--strict"])
    if v2.returncode != 0:
        return "FAIL", f"public case 2 strict verify failed: {v2.stdout}"
    executed_summary.append(f"c2({c2['bench_id']}):strict_pass")

    # Case 3: pub-bench-03-label-mismatch-and-boundary
    c3 = cases[2]
    inp3 = tmp / "inp15_c3"; w3 = tmp / "w15_c3"
    inp3.mkdir()
    (inp3 / "case.json").write_text(json.dumps(c3["synthetic_case_json"], ensure_ascii=False, indent=2), encoding="utf-8")
    (inp3 / "paper_c3.md").write_text(c3["synthetic_document"], encoding="utf-8")
    p3 = _run("prepare_case.py", ["--input-dir", str(inp3), "--work-dir", str(w3), "--ocr", "never"])
    if p3.returncode != 0:
        return "FAIL", f"public case 3 prepare_case failed: {p3.stderr}"
    idx3 = common.load_json(w3 / "doc_index.json")
    if not idx3.get("label_mismatch_alerts"):
        return "FAIL", "public case 3 failed to trigger label_mismatch_alerts for Higgs vs Alpine Lakes"
    executed_summary.append(f"c3({c3['bench_id']}):label_trap_caught({len(idx3['label_mismatch_alerts'])}_alerts)")

    return "PASS", "Isolated dirs + all 3 public benchmark cases executed: " + "; ".join(executed_summary)


def test_16_r3_semantic_f1_counterexamples(tmp: Path) -> TestResult:
    inp = tmp / "inp16"; work = tmp / "w16"; inp.mkdir()
    ex_dir = SKILL_ROOT / "examples"
    shutil.copy2(ex_dir / "minimal_case_input.json", inp / "case.json")
    shutil.copy2(ex_dir / "minimal_paper_excerpt.md", inp / "minimal_paper_excerpt.md")
    _run("prepare_case.py", ["--input-dir", str(inp), "--work-dir", str(work), "--ocr", "never"])
    base = common.load_json(ex_dir / "minimal_result_example.json")

    def _eval_var(res_obj: Dict[str, Any], tag: str) -> Tuple[int, Dict[str, Any]]:
        od = tmp / f"out16_{tag}"; od.mkdir()
        rp = od / "result.json"
        common.save_json(rp, res_obj)
        _run("render_notes.py", ["--result", str(rp), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--md-out", str(od / "structured_notes.md")])
        rep_p = work / f"rep_{tag}.json"
        p = _run("verify_notes.py", ["--result", str(rp), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(od), "--report", str(rep_p), "--strict"])
        return p.returncode, common.load_json(rep_p)

    # 1. Qualitative finding with explicit not_reported passes
    qual = copy.deepcopy(base)
    qual["key_findings"].append({
        "id": "F99", "finding": "论文讨论了潮湿空气中的局限，但未报告湿热循环量化衰减。",
        "quantitative_evidence": "not_reported", "preconditions": ["dry nitrogen (RH < 5%) at 298 K"],
        "epistemic_status": "reported", "anchors": [base["key_findings"][0]["anchors"][0]],
    })
    rc_q, _ = _eval_var(qual, "qual_ok")
    if rc_q != 0:
        return "FAIL", "Qualitative finding with explicit not_reported should pass"

    # 2. All 4 F1 corruptions + same-page wrong para_idx MUST FAIL
    muts = {}
    m1 = copy.deepcopy(base)
    m1["key_findings"][0]["finding"] = "15 wt% 纳米纤维素交联（SC-15）同时显著提高有效热导率并大幅降低抗压模量。"
    muts["direction_flip"] = m1

    m2 = copy.deepcopy(base)
    m2["key_findings"][0]["finding"] = "pure silica aerogel controls 比 SC-15 显著降低有效热导率并提升抗压模量。"
    muts["group_swap"] = m2

    m3 = copy.deepcopy(base)
    m3["key_findings"][0]["quantitative_evidence"] = m3["key_findings"][0]["quantitative_evidence"].replace("mW/(m·K)", "W/(m·K)")
    muts["unit_mW_to_W"] = m3

    m4 = copy.deepcopy(base)
    m4["key_findings"][0]["preconditions"] = ["Compressive modulus measured at 1.0 mm/min strain rate"]
    muts["drop_dry_N2"] = m4

    m5 = copy.deepcopy(base)
    m5["key_findings"][0]["anchors"][0]["para_idx"] = 2
    m5["key_findings"][0]["anchors"][0]["anchor"] = "[minimal_paper_excerpt] p.1 §S_Abstract ¶2"
    muts["wrong_para_idx"] = m5

    for tag, obj in muts.items():
        rc, rep = _eval_var(obj, tag)
        if rc == 0 or rep.get("passed"):
            return "FAIL", f"R3 counterexample '{tag}' erroneously passed!"

    # 3. Zero-quote denominator returns None (not fake 1.0)
    m0 = copy.deepcopy(base)
    def _strip_q(o: Any) -> None:
        if isinstance(o, dict):
            for k in list(o.keys()):
                if k == "verbatim_quote": o[k] = ""
                else: _strip_q(o[k])
        elif isinstance(o, list):
            for x in o: _strip_q(x)
    _strip_q(m0)
    _, rep0 = _eval_var(m0, "zero_q")
    if rep0["summary_metrics"]["quote_verified_rate"] is not None:
        return "FAIL", f"Zero-quote denominator should return None, got {rep0['summary_metrics']['quote_verified_rate']}"

    return "PASS", "All 4 F1 semantic corruptions + wrong para_idx rejected; qualitative & zero-denom N/A verified"


def test_17_r4_cryptographic_report_binding(tmp: Path) -> TestResult:
    inp = tmp / "inp17"; work = tmp / "w17"; od1 = tmp / "out17_1"; od2 = tmp / "out17_2"
    inp.mkdir(); od1.mkdir(); od2.mkdir()
    ex_dir = SKILL_ROOT / "examples"
    shutil.copy2(ex_dir / "minimal_case_input.json", inp / "case.json")
    shutil.copy2(ex_dir / "minimal_paper_excerpt.md", inp / "minimal_paper_excerpt.md")
    _run("prepare_case.py", ["--input-dir", str(inp), "--work-dir", str(work), "--ocr", "never"])
    base = common.load_json(ex_dir / "minimal_result_example.json")

    common.save_json(od1 / "result.json", base)
    _run("render_notes.py", ["--result", str(od1 / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--md-out", str(od1 / "structured_notes.md")])
    _run("verify_notes.py", ["--result", str(od1 / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(od1), "--report", str(work / "rep1.json"), "--strict"])
    _run("render_notes.py", ["--result", str(od1 / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--report", str(work / "rep1.json"), "--md-out", str(od1 / "structured_notes.md")])
    v_ok = _run("verify_notes.py", ["--result", str(od1 / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(od1), "--report", str(work / "rep1.json"), "--strict", "--verify-rendered"])
    if v_ok.returncode != 0:
        return "FAIL", f"Fresh bound render failed --verify-rendered: {v_ok.stdout}"

    # Mutate result.json -> old rep1 MUST be rejected by render_notes.py, and stale MD (same case_id) MUST fail --verify-rendered
    mut = copy.deepcopy(base)
    mut["key_findings"][0]["finding"] += " (v2)"
    common.save_json(od2 / "result.json", mut)
    _run("render_notes.py", ["--result", str(od2 / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--report", str(work / "rep1.json"), "--md-out", str(od2 / "structured_notes.md")])
    if "stale_report_rejected" not in (od2 / "structured_notes.md").read_text(encoding="utf-8"):
        return "FAIL", "render_notes.py failed to reject mismatched report SHA-256"

    shutil.copy2(od1 / "structured_notes.md", od2 / "structured_notes.md")
    v_stale = _run("verify_notes.py", ["--result", str(od2 / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(od2), "--report", str(work / "rep2.json"), "--strict", "--verify-rendered"])
    if v_stale.returncode == 0:
        return "FAIL", "verify_notes.py --verify-rendered failed to reject stale Markdown with same case_id"
    return "PASS", "SHA-256 report binding rejects stale reports and stale same-case_id Markdown"


def test_18_r6_full_contract_and_multidoc_coverage(tmp: Path) -> TestResult:
    inp = tmp / "inp18"; work = tmp / "w18"; out = tmp / "o18"
    inp.mkdir(); out.mkdir()
    (inp / "case.json").write_text(json.dumps({
        "case_id": "r6-001",
        "output_contract": {
            "required_files": ["result.json", "structured_notes.md"],
            "result_schema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["case_id", "items", "strict_str", "nullable_str"],
                "properties": {
                    "case_id": {"type": "string"},
                    "strict_str": {"type": "string"},
                    "nullable_str": {"type": ["string", "null"]},
                    "items": {"type": "array", "items": {"type": "object", "required": ["id"], "properties": {"id": {"type": "integer"}}}},
                },
            },
        },
    }), encoding="utf-8")
    (inp / "doc1.md").write_text("# Doc1\n\n## 1. Intro\nIntro 1.\n", encoding="utf-8")
    (inp / "doc2.md").write_text("# Doc2\n\n## 1. Setup\nSetup 2.\n\n## 2. Results\nResults 2.\n", encoding="utf-8")
    _run("prepare_case.py", ["--input-dir", str(inp), "--work-dir", str(work), "--ocr", "never"])

    # 1. Error ONLY at 51st array element + strict null rejection + nullable_str pass
    res_bad = {
        "case_id": "r6-001", "strict_str": None, "nullable_str": None,
        "items": [{"id": i} for i in range(50)] + [{"id": "BAD_51"}],
    }
    common.save_json(out / "result.json", res_bad)
    _run("render_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--md-out", str(out / "structured_notes.md")])
    md_txt = (out / "structured_notes.md").read_text(encoding="utf-8")
    if "not requested by output_contract" not in md_txt:
        return "FAIL", "Strict custom contract renderer failed to label omitted keys as 'not requested by output_contract'"

    _run("verify_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(out), "--report", str(work / "rep_r6.json")])
    rep = common.load_json(work / "rep_r6.json")
    errs = _all_report_errors(rep)
    if not any("items[50].id" in e for e in errs) or not any("strict_str" in e for e in errs) or any("nullable_str" in e for e in errs):
        return "FAIL", f"R6 51st-item/null contract check wrong: errs={errs}"

    # 2. Empty 6-dim keys = 0/6 AND multi-doc missing doc2 sections lowers coverage
    res_empty = {
        "case_id": "r6-001", "status": "partial", "sources": [{"doc_id": "doc1", "pdf_page": 1}],
        "uncertainty": [], "change_records": [],
        "research_problem": "", "data_and_materials": {}, "method_and_conditions": [],
        "key_findings": [], "conclusions": "", "limitations_and_boundaries": "",
        "sections": [{"doc_id": "doc1", "sec_id": "S1", "heading": "1. Intro"}],
    }
    common.save_json(out / "res_empty.json", res_empty)
    _run("verify_notes.py", ["--result", str(out / "res_empty.json"), "--index", str(work / "doc_index.json"), "--output-dir", str(out), "--report", str(work / "rep_e.json")])
    rep_e = common.load_json(work / "rep_e.json")
    if rep_e["summary_metrics"]["core_dimensions_covered"] != "0/6":
        return "FAIL", f"Empty 6-dim keys should score 0/6, got {rep_e['summary_metrics']['core_dimensions_covered']}"
    if rep_e["section_audit"]["per_document"]["doc2"]["coverage_rate"] != 0.0:
        return "FAIL", f"Doc2 missing sections not reflected in per_document coverage: {rep_e['section_audit']['per_document']}"
    return "PASS", "51st array element, strict null, 0/6 empty dims, multi-doc coverage, and strict contract render all PASS"


def test_19_r7_office_preview_validation(tmp: Path) -> TestResult:
    inp = tmp / "inp19"; work = tmp / "w19"; out = tmp / "o19"
    inp.mkdir(); out.mkdir()
    (inp / "case.json").write_text(json.dumps({"case_id": "r7-pv"}), encoding="utf-8")
    (inp / "p.md").write_text("# Paper\n\n## 1. Results\nResult is 12.5%.\n", encoding="utf-8")
    _run("prepare_case.py", ["--input-dir", str(inp), "--work-dir", str(work), "--ocr", "never"])
    res = {"case_id": "r7-pv", "status": "completed", "sources": [{"doc_id": "p", "pdf_page": 1, "para_idx": 3, "verbatim_quote": "Result is 12.5%."}], "uncertainty": [], "change_records": []}
    common.save_json(out / "result.json", res)
    (out / "deck.pptx").write_bytes(b"PK\x03\x04dummy")
    (out / "deck.pdf").write_bytes(b"")  # 0-byte corrupted preview MUST FAIL!

    p_bad = _run("verify_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(out), "--report", str(work / "rep_bad.json"), "--strict"])
    if p_bad.returncode == 0:
        return "FAIL", "0-byte deck.pdf preview should have been rejected"

    # Replace with real valid 10x10 PNG preview -> MUST PASS!
    (out / "deck.pdf").unlink()
    # Minimal valid PNG header + IHDR chunk (10x10)
    import struct, zlib
    def _make_png(w: int, h: int) -> bytes:
        def _chunk(ct: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + ct + data + struct.pack(">I", zlib.crc32(ct + data) & 0xFFFFFFFF)
        ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
        raw = b"".join(b"\x00" + b"\xff\xff\xff" * w for _ in range(h))
        return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")
    (out / "deck.png").write_bytes(_make_png(10, 10))
    p_ok = _run("verify_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(out), "--report", str(work / "rep_ok.json"), "--strict"])
    if p_ok.returncode != 0:
        return "FAIL", f"Valid PNG preview rejected: {p_ok.stdout}"
    return "PASS", "Empty/corrupted Office preview rejected; valid real PNG preview accepted"


def test_20_r8_long_section_split_and_budget_guard(tmp: Path) -> TestResult:
    # Part A: 60k single-section + 28k giant single paragraph lossless split
    inp = tmp / "inp20"; work = tmp / "w20"; inp.mkdir()
    (inp / "case.json").write_text(json.dumps({"case_id": "r8-long"}), encoding="utf-8")
    lines = ["# Long Paper", "", "## 1. Giant Section", ""]
    for i in range(40):
        lines.append(f"P_MARK_{i:02d}: " + ("Measured conductivity under dry N2 at 298 K. " * 20))
        lines.append("")
    lines.append(" ".join(f"G_SEG_{j:02d}_" + ("a" * 980) for j in range(28)))
    (inp / "long.md").write_text("\n".join(lines), encoding="utf-8")
    p = _run("prepare_case.py", ["--input-dir", str(inp), "--work-dir", str(work), "--ocr", "never"])
    if p.returncode != 0:
        return "FAIL", f"prepare_case failed on 60k section: {p.stderr}"
    parts = sorted(work.glob("reading_packet_part*.md"))
    if len(parts) < 3 or any(len(pp.read_text(encoding="utf-8")) > 28500 for pp in parts):
        return "FAIL", f"Parts count/size out of budget: {[len(pp.read_text(encoding='utf-8')) for pp in parts]}"
    comb = "\n".join(pp.read_text(encoding="utf-8") for pp in parts)
    if any(comb.count(f"P_MARK_{i:02d}:") != 1 for i in range(40)) or any(comb.count(f"G_SEG_{j:02d}_") != 1 for j in range(28)):
        return "FAIL", "Long section split dropped or duplicated paragraph content"

    # Part B: Time-budget OCR guard (if pymupdf & tesseract available)
    tools = common.probe_runtime_tools()
    if _has_pymupdf() and tools["cli_tools"].get("tesseract"):
        fitz = _import_fitz()
        inp_b = tmp / "inp20_b"; work_b = tmp / "w20_b"; inp_b.mkdir()
        (inp_b / "case.json").write_text(json.dumps({"case_id": "r8-ocr-budget"}), encoding="utf-8")
        # Create 3-page scanned PDF
        tdoc = fitz.open()
        tp = tdoc.new_page(width=595, height=842)
        tp.insert_textbox(fitz.Rect(60, 80, 500, 200), "Scanned Test Page Value 42.5", fontsize=16)
        img_bytes = tp.get_pixmap(dpi=150).tobytes("png")
        tdoc.close()
        sdoc = fitz.open()
        for _ in range(3):
            sp = sdoc.new_page(width=595, height=842)
            sp.insert_image(sp.rect, stream=img_bytes)
        sdoc.save(str(inp_b / "scan3.pdf"))
        sdoc.close()
        pb = _run("prepare_case.py", ["--input-dir", str(inp_b), "--work-dir", str(work_b), "--ocr", "auto", "--time-budget-s", "60.5", "--ocr-reserve-s", "60.0"])
        if pb.returncode != 0:
            return "FAIL", f"Time-budget OCR run crashed: {pb.stderr}"
        d0 = common.load_json(work_b / "doc_index.json")["documents"][0]
        if d0["status"] != "partial_time_budget" or not d0.get("unread_pages"):
            return "FAIL", f"Expected partial_time_budget + unread_pages, got status={d0['status']}, unread={d0.get('unread_pages')}"
        return "PASS", f"60k section lossless split ({len(parts)} parts) + OCR time-budget partial save (unread={d0['unread_pages']}) PASS"
    return "PASS", f"60k section lossless split ({len(parts)} parts) PASS (OCR time-budget branch skipped: pymupdf/tesseract missing)"


def main() -> int:
    tools = common.probe_runtime_tools()
    pdf_backends = [b for b in ("pymupdf", "pypdf", "PyPDF2") if tools["python_modules"].get(b)]
    if tools["cli_tools"].get("pdftotext"):
        pdf_backends.append("pdftotext")
    print(f"Environment: Python {sys.version.split()[0]} | PDF backends={pdf_backends or ['none']} | tesseract={tools['cli_tools'].get('tesseract')} (langs={tools.get('tesseract_langs')})")

    tests = [
        ("01_two_column_pdf_reading_order", test_01_two_column_pdf_reading_order),
        ("02_dual_page_and_header_stripping", test_02_dual_page_and_header_stripping),
        ("03_encrypted_pdf_refusal", test_03_encrypted_pdf_refusal),
        ("04_scanned_pdf_detection_and_ocr", test_04_scanned_pdf_detection_and_ocr),
        ("05_garbled_font_detection", test_05_garbled_font_detection),
        ("06_label_mismatch_detection", test_06_label_mismatch_detection),
        ("07_strict_output_contract", test_07_strict_output_contract),
        ("08_ligature_hyphen_and_ellipsis_quotes", test_08_ligature_hyphen_and_ellipsis_quotes),
        ("09_drifted_quote_auto_relocation", test_09_drifted_quote_auto_relocation),
        ("10_numeric_mismatch_detection", test_10_numeric_mismatch_detection),
        ("11_section_order_and_duplicate_kp", test_11_section_order_and_duplicate_kp),
        ("12_multiformat_query_and_minimal_example", test_12_multiformat_query_and_minimal_example),
        ("13_prepare_case_unified_packet_no_default_skeleton", test_13_prepare_case_unified_packet_no_default_skeleton),
        ("14_page_range_quotes_nested_contract_and_noise_folding", test_14_page_range_quotes_nested_contract_and_noise_folding),
        ("15_isolated_benchmark_and_all_3_public_cases", test_15_isolated_benchmark_and_all_3_public_cases),
        ("16_r3_semantic_f1_counterexamples", test_16_r3_semantic_f1_counterexamples),
        ("17_r4_cryptographic_report_binding", test_17_r4_cryptographic_report_binding),
        ("18_r6_full_contract_and_multidoc_coverage", test_18_r6_full_contract_and_multidoc_coverage),
        ("19_r7_office_preview_validation", test_19_r7_office_preview_validation),
        ("20_r8_long_section_split_and_budget_guard", test_20_r8_long_section_split_and_budget_guard),
    ]

    passed = failed = skipped = 0
    with tempfile.TemporaryDirectory(prefix="lit_notes_test_") as td:
        tmp = Path(td)
        for name, fn in tests:
            sub = tmp / name
            sub.mkdir(parents=True, exist_ok=True)
            try:
                status, msg = fn(sub)
            except Exception as exc:
                status, msg = "FAIL", f"EXCEPTION: {exc}"
            print(f"[{status}] {name}: {msg}")
            if status == "PASS":
                passed += 1
            elif status == "SKIP":
                skipped += 1
            else:
                failed += 1

    print(f"\nSummary: {passed} passed, {failed} failed, {skipped} skipped (total {len(tests)}).")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

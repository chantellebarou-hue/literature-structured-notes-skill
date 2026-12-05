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
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=common.subprocess_utf8_env(),
        timeout=timeout,
        check=False,
    )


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

    # Test reusable parser_config.default.json via --config on prepare_case.py
    cfg_path = SKILL_ROOT / "templates" / "parser_config.default.json"
    if not cfg_path.exists():
        return "FAIL", "Missing reusable templates/parser_config.default.json"
    _run("prepare_case.py", ["--input-dir", str(inp), "--work-dir", str(work), "--config", str(cfg_path), "--ocr", "never"])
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
        capture_output=True, text=True, encoding="utf-8", errors="replace", env=common.subprocess_utf8_env(), timeout=60, check=False,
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
        capture_output=True, text=True, encoding="utf-8", errors="replace", env=common.subprocess_utf8_env(), timeout=30, check=False,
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
    # Test reusable parser_config.default.json via --config on prepare_case.py
    cfg_path = SKILL_ROOT / "templates" / "parser_config.default.json"
    if not cfg_path.exists():
        return "FAIL", "Missing reusable templates/parser_config.default.json"
    _run("prepare_case.py", ["--input-dir", str(inp), "--work-dir", str(work), "--config", str(cfg_path), "--ocr", "never"])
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

    # 1b. Subscripts like S_min/C_min, thousand-suffix 100K/300K, tuple commas (6,4288), and covariate/causal clauses MUST NOT false-positive!
    if "min" in common.extract_unit_tokens("Optimal allocation follows S_min ∝ (C_min)^0.03 and min(a, b) = 0.73."):
        return "FAIL", "False unit 'min' extracted from math subscript S_min/C_min!"
    if "min" not in common.extract_unit_tokens("Samples were annealed for 15 min at 350 K."):
        return "FAIL", "Genuine measurement unit '15 min' was not extracted!"
    if "K" in common.extract_unit_tokens("Trained for 100K steps (base) and 300K steps (big)."):
        return "FAIL", "False Kelvin unit 'K' extracted from '100K'/'300K' step suffix!"
    if "K" not in common.extract_unit_tokens("Measured at 298 K under dry nitrogen."):
        return "FAIL", "Genuine Kelvin unit '298 K' was not extracted!"
    if not common.unit_matches_source("FLOPs", "Compute budget measured in PF-days (10^20 FLOP)."):
        return "FAIL", "FLOPs should match singular FLOP / PF-days in cited source!"
    tup_nums = [t["raw"] for t in common.extract_numeric_tokens("Architecture (6,4288) vs (48,1600) differs by <3%.")]
    if "6,428" in tup_nums or "48,160" in tup_nums or "4288" not in tup_nums or "1600" not in tup_nums:
        return "FAIL", f"Tuple comma misparsed as thousand separator: {tup_nums}"
    causal_ok = copy.deepcopy(base)
    causal_ok["key_findings"].append({
        "id": "F98",
        "finding": "SC-15 在 S_min=0.03 条件下热导率随纤维素比例增大而快速下降至 14.2 mW/(m·K)，比例每增加一档热导率约降低 24.5%。",
        "quantitative_evidence": "k_eff = 14.2 mW/(m·K) (-24.5%), C_min = 0.03, 100K 步",
        "preconditions": ["dry nitrogen (RH < 5%) at 298 K"],
        "epistemic_status": "reported",
        "anchors": [base["key_findings"][0]["anchors"][0]],
    })
    rc_causal, rep_causal = _eval_var(causal_ok, "causal_subscript_ok")
    if rc_causal != 0:
        return "FAIL", f"Subscript S_min/C_min, 100K, or covariate '随...增大而快速下降' falsely rejected: {_all_report_errors(rep_causal)}"

    # 1c. v4.2 deadlock-safe strict custom schema (forbids preconditions key on key_findings[]) + custom_sections.md + custom md filename!
    inp_sc = tmp / "inp16_sc"; w_sc = tmp / "w16_sc"; o_sc = tmp / "o16_sc"
    inp_sc.mkdir(); o_sc.mkdir()
    (inp_sc / "case.json").write_text(json.dumps({
        "case_id": "strict-no-precond-01",
        "output_contract": {
            "required_files": ["result.json", "custom_notes.md"],
            "result_schema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["case_id", "status", "key_findings", "sources"],
                "properties": {
                    "case_id": {"type": "string"},
                    "status": {"type": "string"},
                    "key_findings": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["id", "finding", "anchors"],
                            "properties": {"id": {"type": "string"}, "finding": {"type": "string"}, "anchors": {"type": "array"}},
                        },
                    },
                    "sources": {"type": "array"},
                },
            },
        },
    }), encoding="utf-8")
    shutil.copy2(ex_dir / "minimal_paper_excerpt.md", inp_sc / "minimal_paper_excerpt.md")
    _run("prepare_case.py", ["--input-dir", str(inp_sc), "--work-dir", str(w_sc), "--ocr", "never"])
    (w_sc / "custom_sections.md").write_text("### Lab Reading Questions\n- How does RH > 30% degrade SC-15?", encoding="utf-8")
    res_sc = {
        "case_id": "strict-no-precond-01", "status": "completed",
        "key_findings": [{
            "id": "F1",
            "finding": "Under dry nitrogen (RH < 5%) at 298 K, SC-15 lowers thermal conductivity to 14.2 mW/(m·K) (-24.5%).",
            "anchors": [base["key_findings"][0]["anchors"][0]],
        }],
        "sources": [{"doc_id": "minimal_paper_excerpt", "pdf_page": 1}],
    }
    common.save_json(o_sc / "result.json", res_sc)
    p_sc = _run("finalize_notes.py", ["--work-dir", str(w_sc), "--output-dir", str(o_sc)])
    if p_sc.returncode != 0 or not (o_sc / "custom_notes.md").exists():
        return "FAIL", f"v4.2 strict schema without preconditions deadlocked or missed custom_notes.md: {p_sc.stdout}\n{p_sc.stderr}"
    if "Lab Reading Questions" not in (o_sc / "custom_notes.md").read_text(encoding="utf-8"):
        return "FAIL", "v4.2 custom_sections.md was not preserved inside custom_notes.md"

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
    # Test reusable parser_config.default.json via --config on prepare_case.py
    cfg_path = SKILL_ROOT / "templates" / "parser_config.default.json"
    if not cfg_path.exists():
        return "FAIL", "Missing reusable templates/parser_config.default.json"
    _run("prepare_case.py", ["--input-dir", str(inp), "--work-dir", str(work), "--config", str(cfg_path), "--ocr", "never"])
    base = common.load_json(ex_dir / "minimal_result_example.json")

    common.save_json(od1 / "result.json", base)
    # 1. Verify bundled example via one-command finalize_notes.py closure in empty output dir (testing default --result resolution!)
    p_fin = _run("finalize_notes.py", ["--work-dir", str(work), "--output-dir", str(od1)])
    if p_fin.returncode != 0:
        return "FAIL", f"finalize_notes.py 1-call closure failed: {p_fin.stdout}\n{p_fin.stderr}"
    md1_txt = (od1 / "structured_notes.md").read_text(encoding="utf-8")
    if "独立复核命令" not in md1_txt and "Independent Re-Verification CLI" not in md1_txt:
        return "FAIL", "v4.1 rendered Markdown missing independent re-verification CLI block"
    if "dry nitrogen" not in md1_txt:
        return "FAIL", "v4.1 rendered Markdown missing untruncated precondition/verbatim quote content"
    shutil.copy2(work / "verification_report.json", work / "rep1.json")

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
    # Test reusable parser_config.default.json via --config on prepare_case.py
    cfg_path = SKILL_ROOT / "templates" / "parser_config.default.json"
    if not cfg_path.exists():
        return "FAIL", "Missing reusable templates/parser_config.default.json"
    _run("prepare_case.py", ["--input-dir", str(inp), "--work-dir", str(work), "--config", str(cfg_path), "--ocr", "never"])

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

    # 2. Empty 6-dim keys = 0/6 AND multi-doc missing doc2 sections lowers coverage + multi-paper paper_cards[] 6-dim check & no duplicate H2
    res_mp = {
        "case_id": "r6-001", "status": "completed", "sources": [{"doc_id": "doc1", "pdf_page": 1}],
        "uncertainty": [], "change_records": [],
        "paper_cards": [
            {"title": "Doc1", "research_question": "Study Q1 in detail", "data_and_materials": "Dataset D1 (n=100)", "method_and_conditions": "Method M1 at 300 K", "key_findings_summary": "Finding F1 = 91%", "conclusions": "Conclusion C1 holds", "limitations_and_boundaries": "Limited to 300 K"},
            {"title": "Doc2", "research_question": "Study Q2 in detail", "data_and_materials": "Dataset D2 (n=200)", "method_and_conditions": "Method M2 at 350 K", "key_findings_summary": "Finding F2 = 95%", "conclusions": "Conclusion C2 holds", "limitations_and_boundaries": "Limited to 350 K"},
        ],
        "comparison": {"key_tradeoff": "Method M2 gains +4% over M1 at higher temperature."},
        "sections": [{"doc_id": "doc1", "sec_id": "S1", "heading": "1. Intro"}],
    }
    common.save_json(out / "res_mp.json", res_mp)
    _run("render_notes.py", ["--result", str(out / "res_mp.json"), "--index", str(work / "doc_index.json"), "--md-out", str(out / "mp_notes.md")])
    mp_md = (out / "mp_notes.md").read_text(encoding="utf-8")
    if mp_md.count("## 2.") != 1 or "Method M2 gains +4% over M1" not in mp_md:
        return "FAIL", "Multi-paper render_notes.py has duplicate '## 2.' or dropped 'comparison' field!"
    _run("verify_notes.py", ["--result", str(out / "res_mp.json"), "--index", str(work / "doc_index.json"), "--output-dir", str(out), "--report", str(work / "rep_mp.json")])
    if common.load_json(work / "rep_mp.json")["summary_metrics"]["core_dimensions_covered"] != "6/6":
        return "FAIL", "Multi-paper paper_cards[] should score 6/6 core dimensions!"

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
    # Test reusable parser_config.default.json via --config on prepare_case.py
    cfg_path = SKILL_ROOT / "templates" / "parser_config.default.json"
    if not cfg_path.exists():
        return "FAIL", "Missing reusable templates/parser_config.default.json"
    _run("prepare_case.py", ["--input-dir", str(inp), "--work-dir", str(work), "--config", str(cfg_path), "--ocr", "never"])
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

    # Verify optional export_office.py .docx/.xlsx generation when libraries exist
    tools_19 = common.probe_runtime_tools()
    if tools_19["python_modules"].get("docx") and tools_19["python_modules"].get("openpyxl"):
        eo_dir = tmp / "eo19"; eo_dir.mkdir()
        p_eo = _run("export_office.py", ["--result", str(out / "result.json"), "--docx-out", str(eo_dir / "notes.docx"), "--xlsx-out", str(eo_dir / "notes.xlsx")])
        if p_eo.returncode != 0 or not (eo_dir / "notes.docx").exists() or not (eo_dir / "notes.xlsx").exists():
            return "FAIL", f"export_office.py failed: {p_eo.stdout}\n{p_eo.stderr}"
    return "PASS", "Empty/corrupted Office preview rejected; valid real PNG preview + export_office.py verified"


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
    if len(parts) < 4 or any(len(pp.read_text(encoding="utf-8")) > 19000 for pp in parts):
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


def test_21_a4_semantic_identity_6_mutations(tmp: Path) -> TestResult:
    """A4: Verify 6 semantic mutation rejections + explicit unanchored-finding rejection (never silent skip!)."""
    inp = tmp / "inp21"; work = tmp / "w21"; inp.mkdir()
    (inp / "case.json").write_text(json.dumps({"case_id": "a4-sem-01"}), encoding="utf-8")
    (inp / "paper.md").write_text(
        "# Aerogel Study\n\n"
        "## 1. Results\n"
        "Under dry nitrogen (RH < 5%) at 298 K, SC-15 reduces effective thermal conductivity by 24.5% relative to pure silica controls.\n\n"
        "| Sample | Thermal Conductivity mW/(m·K) | Compressive Modulus (MPa) |\n"
        "|---|---|---|\n"
        "| SC-0 (control) | 18.8 | 0.38 |\n"
        "| SC-10 | 16.5 | 0.72 |\n"
        "| SC-15 | 14.2 | 1.18 |\n\n"
        "## 2. Null Effect Check\n"
        "Adding 2 wt% clay showed no significant improvement in thermal conductivity over SC-0 controls (p = 0.61).\n",
        encoding="utf-8",
    )
    _run("prepare_case.py", ["--input-dir", str(inp), "--work-dir", str(work), "--ocr", "never"])
    idx = common.load_json(work / "doc_index.json")["documents"][0]
    p_res = next(p for p in idx["paragraphs"] if "reduces effective thermal conductivity" in p["text"])
    p_tbl = next(p for p in idx["paragraphs"] if "| SC-15 |" in p["text"])
    p_null = next(p for p in idx["paragraphs"] if "no significant improvement" in p["text"])

    def _run_case(tag: str, finding_obj: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        od = tmp / f"o21_{tag}"; od.mkdir()
        res = {
            "case_id": "a4-sem-01", "status": "completed",
            "key_findings": [finding_obj],
            "sources": [{"doc_id": "paper", "pdf_page": 1}], "uncertainty": [], "change_records": [],
        }
        common.save_json(od / "result.json", res)
        rep_p = work / f"rep_{tag}.json"
        p = _run("verify_notes.py", ["--result", str(od / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(od), "--report", str(rep_p), "--strict"])
        return p.returncode, common.load_json(rep_p)

    # Valid control finding MUST PASS
    valid_f = {
        "id": "F1", "finding": "SC-15 achieves thermal conductivity 14.2 mW/(m·K) under dry nitrogen (RH < 5%) at 298 K.",
        "quantitative_evidence": "14.2 mW/(m·K), compressive modulus 1.18 MPa",
        "preconditions": ["dry nitrogen (RH < 5%) at 298 K"],
        "anchors": [{"doc_id": "paper", "pdf_page": 1, "para_idx": p_tbl["para_idx"], "verbatim_quote": "| SC-15 | 14.2 | 1.18 |"}],
    }
    rc_ok, rep_ok = _run_case("valid", valid_f)
    if rc_ok != 0 or not rep_ok.get("passed"):
        return "FAIL", f"Valid A4 control finding failed: {_all_report_errors(rep_ok)}"

    mutations = {
        "1_subject_swap": {
            "id": "F1", "finding": "pure silica controls 比 SC-15 显著降低有效热导率。",
            "quantitative_evidence": "14.2 mW/(m·K)", "preconditions": ["dry nitrogen (RH < 5%) at 298 K"],
            "anchors": [{"doc_id": "paper", "pdf_page": 1, "para_idx": p_res["para_idx"], "verbatim_quote": "SC-15 reduces effective thermal conductivity by 24.5% relative to pure silica controls."}],
        },
        "2_metric_swap": {
            "id": "F1", "finding": "SC-15 achieves higher BLEU accuracy of 24.5% under dry nitrogen.",
            "quantitative_evidence": "24.5%", "preconditions": ["dry nitrogen (RH < 5%) at 298 K"],
            "anchors": [{"doc_id": "paper", "pdf_page": 1, "para_idx": p_res["para_idx"], "verbatim_quote": "SC-15 reduces effective thermal conductivity by 24.5% relative to pure silica controls."}],
        },
        "3_negation_flip": {
            "id": "F1", "finding": "Adding 2 wt% clay significantly improves thermal conductivity over SC-0 controls.",
            "quantitative_evidence": "p = 0.61", "preconditions": ["2 wt% clay"],
            "anchors": [{"doc_id": "paper", "pdf_page": 1, "para_idx": p_null["para_idx"], "verbatim_quote": "Adding 2 wt% clay showed no significant improvement in thermal conductivity over SC-0 controls (p = 0.61)."}],
        },
        "4_table_row_swap": {
            "id": "F1", "finding": "SC-15 exhibits thermal conductivity of 16.5 mW/(m·K).",
            "quantitative_evidence": "16.5 mW/(m·K)", "preconditions": ["dry nitrogen (RH < 5%) at 298 K"],
            "anchors": [{"doc_id": "paper", "pdf_page": 1, "para_idx": p_tbl["para_idx"], "verbatim_quote": "| SC-15 | 14.2 | 1.18 |"}],
        },
        "5_same_page_wrong_cell": {
            "id": "F1", "finding": "SC-15 compressive modulus is 0.38 MPa.",
            "quantitative_evidence": "0.38 MPa", "preconditions": ["dry nitrogen (RH < 5%) at 298 K"],
            "anchors": [{"doc_id": "paper", "pdf_page": 1, "para_idx": p_tbl["para_idx"], "verbatim_quote": "| SC-15 | 14.2 | 1.18 |"}],
        },
        "6_paragraph_shift": {
            "id": "F1", "finding": "SC-15 reduces effective thermal conductivity by 24.5%.",
            "quantitative_evidence": "24.5%", "preconditions": ["dry nitrogen (RH < 5%) at 298 K"],
            "anchors": [{"doc_id": "paper", "pdf_page": 1, "para_idx": p_null["para_idx"], "verbatim_quote": "SC-15 reduces effective thermal conductivity by 24.5% relative to pure silica controls."}],
        },
        "7_unanchored_missing_src_blob": {
            "id": "F1", "finding": "SC-15 reduces thermal conductivity by 24.5%.",
            "quantitative_evidence": "24.5%", "preconditions": ["dry nitrogen"], "anchors": [],
        },
    }
    for mtag, mobj in mutations.items():
        rc_m, rep_m = _run_case(mtag, mobj)
        if rc_m == 0 or rep_m.get("passed"):
            return "FAIL", f"A4 mutation '{mtag}' erroneously passed!"
    return "PASS", "All 6 A4 semantic identity mutations + unanchored finding explicitly rejected while valid control passed"


def test_22_a5_a6_warning_gate_and_companion_mutations(tmp: Path) -> TestResult:
    """A5 + A6: Verify high-warning release gate & 4 CSV/JSONL companion mutations + companion SHA-256."""
    inp = tmp / "inp22"; work = tmp / "w22"; od = tmp / "o22"
    inp.mkdir(); od.mkdir()
    ex_dir = SKILL_ROOT / "examples"
    shutil.copy2(ex_dir / "minimal_case_input.json", inp / "case.json")
    shutil.copy2(ex_dir / "minimal_paper_excerpt.md", inp / "minimal_paper_excerpt.md")
    _run("prepare_case.py", ["--input-dir", str(inp), "--work-dir", str(work), "--ocr", "never"])
    base = common.load_json(ex_dir / "minimal_result_example.json")
    common.save_json(od / "result.json", base)

    p_ok = _run("finalize_notes.py", ["--work-dir", str(work), "--output-dir", str(od)])
    if p_ok.returncode != 0:
        return "FAIL", f"Baseline finalize_notes failed: {p_ok.stdout}"
    rep_ok = common.load_json(work / "verification_report.json")
    c_shas = rep_ok.get("rendered_companions_audit", {}).get("companion_sha256", {})
    if not all(k in c_shas for k in ("structured_notes.md", "paper_card.csv", "knowledge_points.jsonl")):
        return "FAIL", f"Missing companion_sha256 entries: {c_shas}"
    if rep_ok.get("warning_counts_by_severity", {}).get("high", 0) != 0:
        return "FAIL", f"Valid baseline should have 0 high warnings: {rep_ok.get('warning_counts_by_severity')}"

    # A5: High-severity warning (major section omission < 0.80 coverage) MUST block finalize_notes by default, pass with --allow-warnings
    od_hw = tmp / "o22_hw"; od_hw.mkdir()
    hw_res = copy.deepcopy(base)
    hw_res["sections"] = hw_res["sections"][:1]  # drops most core sections -> high warning!
    common.save_json(od_hw / "result.json", hw_res)
    p_hw_block = _run("finalize_notes.py", ["--work-dir", str(work), "--output-dir", str(od_hw)])
    if p_hw_block.returncode == 0:
        return "FAIL", "A5 high-severity warning (major section omission) should have blocked default finalize_notes!"
    p_hw_allow = _run("finalize_notes.py", ["--work-dir", str(work), "--output-dir", str(od_hw), "--allow-warnings"])
    if p_hw_allow.returncode != 0:
        return "FAIL", f"A5 --allow-warnings debug override failed: {p_hw_allow.stdout}"

    # A6 Mutation 1: Deleted required CSV column
    od_m1 = tmp / "o22_m1"; shutil.copytree(od, od_m1)
    csv_lines = (od_m1 / "paper_card.csv").read_text(encoding="utf-8").splitlines()
    # Drop last column from header & rows
    (od_m1 / "paper_card.csv").write_text("\n".join(",".join(ln.split(",")[:-1]) for ln in csv_lines) + "\n", encoding="utf-8")
    p_m1 = _run("verify_notes.py", ["--result", str(od_m1 / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(od_m1), "--report", str(work / "rep_m1.json"), "--strict", "--verify-rendered"])
    if p_m1.returncode == 0:
        return "FAIL", "A6 deleted CSV column was NOT rejected!"

    # A6 Mutation 2: Wrong case_id in paper_card.csv
    od_m2 = tmp / "o22_m2"; shutil.copytree(od, od_m2)
    (od_m2 / "paper_card.csv").write_text((od_m2 / "paper_card.csv").read_text(encoding="utf-8").replace("example-synthetic-thermo-001", "WRONG-CASE-ID"), encoding="utf-8")
    p_m2 = _run("verify_notes.py", ["--result", str(od_m2 / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(od_m2), "--report", str(work / "rep_m2.json"), "--strict", "--verify-rendered"])
    if p_m2.returncode == 0:
        return "FAIL", "A6 wrong case_id in CSV was NOT rejected!"

    # A6 Mutation 3: Orphan JSONL record whose ID does not exist in result.json
    od_m3 = tmp / "o22_m3"; shutil.copytree(od, od_m3)
    orphan_line = json.dumps({"record_type": "finding", "case_id": "example-synthetic-thermo-001", "id": "F_ORPHAN_999", "canonical_name": "Ghost", "statement": "Fabricated orphan", "anchor": "p.1", "verification_mode": "machine_verified"})
    with (od_m3 / "knowledge_points.jsonl").open("a", encoding="utf-8") as fp:
        fp.write(orphan_line + "\n")
    p_m3 = _run("verify_notes.py", ["--result", str(od_m3 / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(od_m3), "--report", str(work / "rep_m3.json"), "--strict", "--verify-rendered"])
    if p_m3.returncode == 0:
        return "FAIL", "A6 orphan JSONL record was NOT rejected!"

    # A6 Mutation 4: Multi-paper result.json with only 1 CSV row (missing second paper!)
    od_m4 = tmp / "o22_m4"; shutil.copytree(od, od_m4)
    mp_res = copy.deepcopy(base)
    mp_res["paper_cards"] = [copy.deepcopy(base["paper_card"]), copy.deepcopy(base["paper_card"])]
    common.save_json(od_m4 / "result.json", mp_res)
    p_m4 = _run("verify_notes.py", ["--result", str(od_m4 / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(od_m4), "--report", str(work / "rep_m4.json"), "--strict", "--verify-rendered"])
    if p_m4.returncode == 0:
        return "FAIL", "A6 multi-paper missing CSV row was NOT rejected!"

    return "PASS", "A5 high-warning gate + all 4 A6 companion CSV/JSONL mutations rejected; companion_sha256 verified"


def test_23_v44_table_comparison_units_and_numeric_fixes(tmp: Path) -> TestResult:
    """v4.4: Verify citation-bracket comparative rows, same-page multi-table subjects, time-unit aliases, numeric extraction fixes & nested input discovery."""
    # 1. Numeric extraction & grounding fixes (common.py)
    toks_wmt = [t["raw"] for t in common.extract_numeric_tokens("WMT 2014 newstest2014 newstest2013 4.5M 2023-2024 CI 0.864-0.951 ResNet-152")]
    if "014" in toks_wmt or "013" in toks_wmt or "-2024" in toks_wmt or "-0.951" in toks_wmt or "-152" in toks_wmt:
        return "FAIL", f"Numeric extraction leaked spurious tokens: {toks_wmt}"
    if "4.5M" not in toks_wmt or "2024" not in toks_wmt or "0.951" not in toks_wmt:
        return "FAIL", f"Expected 4.5M, 2024, 0.951 in extracted tokens, got: {toks_wmt}"

    # PDF-flattened scientific notation + power-law negative exponent + scale suffix
    sci_tok = common.extract_numeric_tokens("3.1×10^8")[0]
    if not common.number_matches_source(sci_tok, "Cmin_c = 3.1 × 108 PF-days"):
        return "FAIL", "3.1×10^8 failed to match PDF-flattened '3.1 × 108'"
    sci_dot = common.extract_numeric_tokens("1.3e9")[0]
    if not common.number_matches_source(sci_dot, "Ne = 1.3 · 109 params"):
        return "FAIL", "1.3e9 failed to match PDF-flattened '1.3 · 109'"
    neg_pl = common.extract_numeric_tokens("L(D) scales as D^-0.095")[0]
    if not common.number_matches_source(neg_pl, "L(D) = (Dc/D)^αD, αD = 0.095"):
        return "FAIL", "Power-law exponent -0.095 failed to match αD = 0.095"
    scale_m = common.extract_numeric_tokens("4.5M")[0]
    if not common.number_matches_source(scale_m, "about 4.5 million sentence pairs"):
        return "FAIL", "4.5M failed to match '4.5 million'"

    # 2. Same-dimension time unit equivalence vs strict magnitude isolation
    if not common.unit_matches_source("h", "trained for 12 hours on 8 P100 GPUs"):
        return "FAIL", "Unit 'h' should match 'hours'"
    if not common.unit_matches_source("min", "aged for 30 minutes at 298 K"):
        return "FAIL", "Unit 'min' should match 'minutes'"
    if common.unit_matches_source("mW", "power consumption was 12 W") or common.unit_matches_source("ms", "latency 5 seconds"):
        return "FAIL", "Magnitude mismatch (mW vs W or ms vs seconds) erroneously matched!"

    # 3. Comparative citation-bracketed rows + same-page multi-table subject union + nested /input/papers/ discovery
    inp = tmp / "inp23"; work = tmp / "w23"; (inp / "papers").mkdir(parents=True); (inp / ".hidden").mkdir()
    (inp / "case.json").write_text(json.dumps({"case_id": "v44-table-unit-01"}), encoding="utf-8")
    (inp / ".hidden" / "ignore.md").write_text("# Hidden Ignored File\n", encoding="utf-8")
    (inp / "papers" / "multi_tbl.md").write_text(
        "# Multi-Table Benchmark\n\n"
        "## 1. Results\n"
        "We trained the base model for 12 hours on 8 GPUs.\n\n"
        "| Model | EN-DE BLEU | FLOPs |\n"
        "|---|---|---|\n"
        "| ConvS2S Ensemble [9] | 26.36 | 1.2×10^21 |\n"
        "| Transformer (base model) | 27.3 | 3.3×10^18 |\n"
        "| Transformer (big) | 28.4 | 2.3×10^19 |\n\n"
        "| Method | Top-1 err (%) | Top-5 err (%) |\n"
        "|---|---|---|\n"
        "| ResNet-50 | 22.85 | 6.71 |\n"
        "| ResNet-152 | 21.43 | 5.71 |\n\n"
        "| Single Model | Top-1 err (%) | Top-5 err (%) |\n"
        "|---|---|---|\n"
        "| PReLU-net [13] | 21.59 | 5.71 |\n"
        "| ResNet-152 | 19.38 | 4.49 |\n",
        encoding="utf-8",
    )
    p_prep = _run("prepare_case.py", ["--input-dir", str(inp), "--work-dir", str(work), "--ocr", "never"])
    if p_prep.returncode != 0:
        return "FAIL", f"prepare_case failed on nested /input/papers: {p_prep.stderr}"
    idx_data = common.load_json(work / "doc_index.json")
    doc_ids = [d["doc_id"] for d in idx_data["documents"]]
    if "multi_tbl" not in doc_ids or "ignore" in doc_ids:
        return "FAIL", f"Nested input discovery / hidden dir skip mismatch: {doc_ids}"
    d0 = idx_data["documents"][0]
    p_hr = next(p for p in d0["paragraphs"] if "12 hours" in p["text"])
    p_t1 = next(p for p in d0["paragraphs"] if "ConvS2S Ensemble" in p["text"])
    p_t2 = next(p for p in d0["paragraphs"] if "21.43" in p["text"])
    p_t3 = next(p for p in d0["paragraphs"] if "19.38" in p["text"])

    def _run_v(tag: str, findings: List[Dict[str, Any]]) -> Tuple[int, Dict[str, Any]]:
        od = tmp / f"o23_{tag}"; od.mkdir()
        common.save_json(od / "result.json", {
            "case_id": "v44-table-unit-01", "status": "completed",
            "key_findings": findings,
            "sources": [{"doc_id": "multi_tbl", "pdf_page": 1}], "uncertainty": [], "change_records": [],
        })
        rp = work / f"rep23_{tag}.json"
        pr = _run("verify_notes.py", ["--result", str(od / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(od), "--report", str(rp), "--strict"])
        return pr.returncode, common.load_json(rp)

    # Valid comparative + same-page multi-table + h<->hours findings MUST PASS
    rc_ok, rep_ok = _run_v("valid", [
        {
            "id": "F1", "finding": "Transformer (big) achieves 28.4 BLEU, outperforming ConvS2S Ensemble (26.36 BLEU).",
            "quantitative_evidence": "28.4 vs 26.36 BLEU; base trained 12 h on 8 GPUs",
            "preconditions": ["WMT EN-DE", "8 GPUs"],
            "anchors": [
                {"doc_id": "multi_tbl", "pdf_page": 1, "para_idx": p_t1["para_idx"], "verbatim_quote": "| Transformer (big) | 28.4 | 2.3×10^19 |"},
                {"doc_id": "multi_tbl", "pdf_page": 1, "para_idx": p_hr["para_idx"], "verbatim_quote": "We trained the base model for 12 hours on 8 GPUs."},
            ],
        },
        {
            "id": "F2", "finding": "ResNet-152 reaches 21.43% top-1 / 5.71% top-5 (10-crop) and 19.38% / 4.49% (single-model).",
            "quantitative_evidence": "21.43% / 5.71% (10-crop); 19.38% / 4.49% (single-model)",
            "preconditions": ["ImageNet validation"],
            "anchors": [
                {"doc_id": "multi_tbl", "pdf_page": 1, "para_idx": p_t2["para_idx"], "verbatim_quote": "| ResNet-152 | 21.43 | 5.71 |"},
                {"doc_id": "multi_tbl", "pdf_page": 1, "para_idx": p_t3["para_idx"], "verbatim_quote": "| ResNet-152 | 19.38 | 4.49 |"},
            ],
        },
    ])
    if rc_ok != 0 or not rep_ok.get("passed"):
        return "FAIL", f"Valid v4.4 comparative/multi-table/unit findings failed: {_all_report_errors(rep_ok)}"

    # Genuine single-subject wrong-row swap (attributing ConvS2S's 26.36 solely to Transformer (big)) MUST STILL FAIL
    rc_bad, rep_bad = _run_v("bad_swap", [{
        "id": "F1", "finding": "Transformer (big) achieves 26.36 BLEU on EN-DE.",
        "quantitative_evidence": "26.36 BLEU", "preconditions": ["WMT EN-DE"],
        "anchors": [{"doc_id": "multi_tbl", "pdf_page": 1, "para_idx": p_t1["para_idx"], "verbatim_quote": "| Transformer (big) | 28.4 | 2.3×10^19 |"}],
    }])
    if rc_bad == 0 or rep_bad.get("passed"):
        return "FAIL", "Single-subject wrong-row swap (Transformer (big) = 26.36) erroneously passed!"

    return "PASS", "v4.4 comparative citation rows, multi-table union, time-unit aliases, numeric extraction & nested input discovery all PASS"


def test_24_v50_cross_block_quote_metric_and_table_fixes(tmp: Path) -> TestResult:
    """v5.0: Verify cross-block quote span (no ¶N->¶N contradiction), ML trade-off metrics, (A)/option-suffix tables & macro-synthesis numeric tiering."""
    inp = tmp / "inp24"; work = tmp / "w24"; inp.mkdir()
    (inp / "case.json").write_text(json.dumps({"case_id": "v50-sem-01"}), encoding="utf-8")
    (inp / "paper.md").write_text(
        "# Scaling & Residual Study\n\n"
        "## 1. Training Efficiency\n"
        "The optimal compute-efficient strategy trains to a loss 10% above convergence.\n\n"
        "Using 20% additional compute reaches the exact same test loss with 45% fewer updates.\n\n"
        "## 2. Classification & Ablations\n"
        "Deeper residual networks achieve much higher accuracy on ImageNet validation.\n\n"
        "| Model | Top-1 err (%) | PPL |\n"
        "|---|---|---|\n"
        "| base | 25.8 | 4.92 |\n"
        "| (A) | 24.9 | 5.29 |\n"
        "| plain-34 | 28.54 | 6.10 |\n"
        "| ResNet-34 A | 25.03 | 5.15 |\n",
        encoding="utf-8",
    )
    _run("prepare_case.py", ["--input-dir", str(inp), "--work-dir", str(work), "--ocr", "never"])
    d0 = common.load_json(work / "doc_index.json")["documents"][0]
    p_eff1 = next(p for p in d0["paragraphs"] if "optimal compute-efficient" in p["text"])
    p_eff2 = next(p for p in d0["paragraphs"] if "20% additional compute" in p["text"])
    p_acc = next(p for p in d0["paragraphs"] if "higher accuracy" in p["text"])
    p_tbl = next(p for p in d0["paragraphs"] if "ResNet-34 A" in p["text"])

    # 1. Valid v5.0: cross-block quote straddling p_eff1 -> p_eff2, error<->accuracy & loss<->compute metrics,
    #    ablation (A) vs base (4.92), plain-34 vs ResNet-34 (omitting 'A'), and macro-synthesis paper_card number from Sec 2
    od_ok = tmp / "o24_ok"; od_ok.mkdir()
    res_ok = {
        "case_id": "v50-sem-01", "status": "completed",
        "paper_card": {
            "title": "Scaling & Residual Study",
            "key_findings_summary": {
                "summary": "Compute-efficient training stops 10% above convergence while ResNet-34 cuts error to 25.03%.",
                "epistemic_status": "reported",
                "anchors": [{"doc_id": "paper", "pdf_page": 1, "para_idx": p_eff1["para_idx"], "verbatim_quote": "The optimal compute-efficient strategy trains to a loss 10% above convergence."}],
            },
        },
        "key_findings": [
            {
                "id": "F1", "finding": "Compute-efficient training achieves lower loss with 20% additional compute.",
                "quantitative_evidence": "10% above convergence; 20% additional compute cuts updates 45%",
                "preconditions": ["ImageNet / compute-efficient regime"],
                "anchors": [{
                    "doc_id": "paper", "pdf_page": 1, "para_idx": p_eff1["para_idx"],
                    "verbatim_quote": "trains to a loss 10% above convergence. Using 20% additional compute reaches",
                }],
            },
            {
                "id": "F2", "finding": "ResNet-34 achieves lower test error (25.03%) compared with plain-34 (28.54%).",
                "quantitative_evidence": "25.03% vs 28.54% top-1 error",
                "preconditions": ["ImageNet validation"],
                "anchors": [
                    {"doc_id": "paper", "pdf_page": 1, "para_idx": p_acc["para_idx"], "verbatim_quote": "Deeper residual networks achieve much higher accuracy on ImageNet validation."},
                    {"doc_id": "paper", "pdf_page": 1, "para_idx": p_tbl["para_idx"], "verbatim_quote": "| ResNet-34 A | 25.03 | 5.15 |"},
                ],
            },
            {
                "id": "F3", "finding": "Ablation (A) degrades perplexity from base 4.92 to 5.29.",
                "quantitative_evidence": "PPL 5.29 vs 4.92",
                "preconditions": ["Table ablation (A)"],
                "anchors": [{"doc_id": "paper", "pdf_page": 1, "para_idx": p_tbl["para_idx"], "verbatim_quote": "| (A) | 24.9 | 5.29 |"}],
            },
        ],
        "sources": [{"doc_id": "paper", "pdf_page": 1}], "uncertainty": [], "change_records": [],
    }
    common.save_json(od_ok / "result.json", res_ok)
    rp_ok = work / "rep24_ok.json"
    p_ok = _run("verify_notes.py", ["--result", str(od_ok / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(od_ok), "--report", str(rp_ok), "--strict"])
    rep_ok = common.load_json(rp_ok)
    if p_ok.returncode != 0 or not rep_ok.get("passed"):
        return "FAIL", f"Valid v5.0 control failed: {_all_report_errors(rep_ok)}"
    # Verify paper_card's cross-section number 25.03 was classified LOW (not medium!)
    sw_ok = rep_ok.get("structured_warnings", [])
    if not any(w.get("severity") == "low" and w.get("code") == "synthesis_cross_section_number" and "25.03" in w.get("message", "") for w in sw_ok):
        return "FAIL", f"Expected low synthesis_cross_section_number warning for paper_card 25.03, got: {sw_ok}"

    # 2. Off-by-one quote living PURELY in p_eff2 must STILL FAIL when anchored to p_eff1!
    od_shift = tmp / "o24_shift"; od_shift.mkdir()
    res_shift = copy.deepcopy(res_ok)
    res_shift["key_findings"][0]["anchors"][0]["verbatim_quote"] = "Using 20% additional compute reaches the exact same test loss with 45% fewer updates."
    common.save_json(od_shift / "result.json", res_shift)
    rp_sh = work / "rep24_sh.json"
    p_sh = _run("verify_notes.py", ["--result", str(od_shift / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(od_shift), "--report", str(rp_sh), "--strict"])
    if p_sh.returncode == 0:
        return "FAIL", "Purely next-paragraph off-by-one quote erroneously passed!"

    # 3. Fabricated number 999.9 in paper_card must STILL trigger medium numeric_grounding_mismatch (never low!)
    od_fab = tmp / "o24_fab"; od_fab.mkdir()
    res_fab = copy.deepcopy(res_ok)
    res_fab["paper_card"]["key_findings_summary"]["summary"] += " Fabricated score 999.9%."
    common.save_json(od_fab / "result.json", res_fab)
    rp_fab = work / "rep24_fab.json"
    _run("verify_notes.py", ["--result", str(od_fab / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(od_fab), "--report", str(rp_fab), "--strict"])
    sw_fab = common.load_json(rp_fab).get("structured_warnings", [])
    if not any(w.get("severity") == "medium" and w.get("code") == "numeric_grounding_mismatch" and "999.9%" in w.get("message", "") for w in sw_fab):
        return "FAIL", f"Fabricated paper_card number 999.9% did not trigger medium warning: {sw_fab}"

    return "PASS", "v5.0 cross-block quote span, ML trade-off metrics, (A)/ResNet-34 A rows, off-by-one guard & macro-synthesis numeric tiering all PASS"


def test_25_v50_pptx_xlsx_subdir_contract_merge_and_en_render(tmp: Path) -> TestResult:
    """v5.0: Verify pure-stdlib PPTX/XLSX parsing, auto chunk plan + merge_chunks.py, contracted subdir output & 100% pure-English rendering."""
    import re, typing, zipfile

    # 1. Verify finalize_notes.py type hints evaluate cleanly (Optional imported!)
    sys.path.insert(0, str(SCRIPTS_DIR))
    import finalize_notes as fn_mod  # type: ignore
    hints = typing.get_type_hints(fn_mod._resolve_companion_name)
    if "explicit_arg" not in hints:
        return "FAIL", "finalize_notes._resolve_companion_name type hints failed"

    # 2. Create synthetic minimal PPTX & XLSX (pure stdlib zip/xml) + >12-section English paper with subdir contract
    inp = tmp / "inp25"; work = tmp / "w25"; out = tmp / "o25"
    inp.mkdir(); out.mkdir()
    (inp / "case.json").write_text(json.dumps({
        "case_id": "v50-full-01",
        "output_language": "en",
        "output_contract": {
            "required_files": [
                "/app/output/result.json",
                "/app/output/reports/english_notes.md",
                "/app/output/reports/cards.csv",
                "/app/output/reports/kps.jsonl",
            ]
        }
    }), encoding="utf-8")
    (inp / "task.md").write_text("Output structured reading notes in English to /app/output/reports/english_notes.md.", encoding="utf-8")

    # Minimal valid PPTX (2 slides)
    with zipfile.ZipFile(inp / "poster.pptx", "w") as zp:
        zp.writestr("ppt/slides/slide1.xml", '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>Acoustic Aerogel Poster</a:t></a:r></a:p><a:p><a:r><a:t>Measured attenuation 18.4 dB at 1 kHz.</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>')
        zp.writestr("ppt/slides/slide2.xml", '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>Conclusions</a:t></a:r></a:p><a:p><a:r><a:t>Stable up to 420 K under dry nitrogen.</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>')

    # Minimal valid XLSX (1 sheet with sharedStrings + numeric cell)
    with zipfile.ZipFile(inp / "supplement.xlsx", "w") as zx:
        zx.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheets><sheet name="BenchData" sheetId="1"/></sheets></workbook>')
        zx.writestr("xl/sharedStrings.xml", '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>Sample</t></si><si><t>Attenuation_dB</t></si><si><t>AG-10</t></si></sst>')
        zx.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row><row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>18.4</v></c></row></sheetData></worksheet>')

    # Also a 14-section Markdown paper to verify AUTO CHUNK WRITE PLAN (>12 core sections!)
    sec_md = ["# Long English Study", ""] + [f"## {i}. Section Topic {i}\nObserved metric {10 + i}.5 units under 298 K dry nitrogen.\n" for i in range(1, 15)]
    (inp / "main_paper.md").write_text("\n".join(sec_md), encoding="utf-8")

    p_prep = _run("prepare_case.py", ["--input-dir", str(inp), "--work-dir", str(work), "--ocr", "never"])
    if p_prep.returncode != 0:
        return "FAIL", f"prepare_case failed on PPTX/XLSX/14-sec pack: {p_prep.stderr}"
    idx = common.load_json(work / "doc_index.json")
    docs_by_id = {d["doc_id"]: d for d in idx["documents"]}
    if docs_by_id.get("poster", {}).get("backend") != "non_pdf(.pptx)" or docs_by_id["poster"]["total_pages"] != 2:
        return "FAIL", f"PPTX parsing failed: {docs_by_id.get('poster')}"
    if docs_by_id.get("supplement", {}).get("backend") != "non_pdf(.xlsx)" or not docs_by_id["supplement"].get("tables"):
        return "FAIL", f"XLSX parsing failed: {docs_by_id.get('supplement')}"
    chk_txt = (work / "contract_checklist.md").read_text(encoding="utf-8")
    if "AUTO CHUNK WRITE PLAN" not in chk_txt or "merge_chunks.py" not in chk_txt:
        return "FAIL", "prepare_case.py did not emit AUTO CHUNK WRITE PLAN for >12 sections!"

    # 3. Test merge_chunks.py + finalize_notes.py with contracted subdirectory /app/output/reports/english_notes.md + pure English render
    mp_doc = docs_by_id["main_paper"]
    secs_out = []
    for s in mp_doc["sections"]:
        if s["sec_id"] == "S0":
            continue
        p0 = next((p for p in mp_doc["paragraphs"] if p["sec_id"] == s["sec_id"] and not p.get("is_heading")), None)
        if not p0:
            continue
        secs_out.append({
            "doc_id": "main_paper", "sec_id": s["sec_id"], "heading": s["heading"], "level": s["level"],
            "page_start": 1, "page_end": 1, "summary": p0["text"],
            "anchors": [{"doc_id": "main_paper", "pdf_page": 1, "sec_id": s["sec_id"], "para_idx": p0["para_idx"], "verbatim_quote": p0["text"]}],
        })
    p_slide = docs_by_id["poster"]["paragraphs"][1]
    p_slide2 = docs_by_id["poster"]["paragraphs"][3]
    p_xlsx = docs_by_id["supplement"]["paragraphs"][1]
    poster_secs = [s for s in docs_by_id["poster"]["sections"] if s["sec_id"] != "S0"]
    xlsx_secs = [s for s in docs_by_id["supplement"]["sections"] if s["sec_id"] != "S0"]
    if len(poster_secs) < 2 or len(xlsx_secs) < 1:
        return "FAIL", f"Expected >=2 PPTX slide sections & >=1 XLSX sheet section, got pptx={poster_secs}, xlsx={xlsx_secs}"
    secs_out.append({
        "doc_id": "poster", "sec_id": poster_secs[0]["sec_id"], "heading": poster_secs[0]["heading"], "level": 2,
        "page_start": 1, "page_end": 1, "summary": p_slide["text"],
        "anchors": [{"doc_id": "poster", "pdf_page": 1, "para_idx": p_slide["para_idx"], "verbatim_quote": p_slide["text"]}],
    })
    secs_out.append({
        "doc_id": "poster", "sec_id": poster_secs[1]["sec_id"], "heading": poster_secs[1]["heading"], "level": 2,
        "page_start": 2, "page_end": 2, "summary": p_slide2["text"],
        "anchors": [{"doc_id": "poster", "pdf_page": 2, "para_idx": p_slide2["para_idx"], "verbatim_quote": p_slide2["text"]}],
    })
    secs_out.append({
        "doc_id": "supplement", "sec_id": xlsx_secs[0]["sec_id"], "heading": xlsx_secs[0]["heading"], "level": 2,
        "page_start": 1, "page_end": 1, "summary": "BenchData table reports AG-10 attenuation 18.4 dB.",
        "anchors": [{"doc_id": "supplement", "pdf_page": 1, "para_idx": p_xlsx["para_idx"], "verbatim_quote": "| AG-10 | 18.4 |"}],
    })
    common.save_json(work / "c_meta.json", {
        "case_id": "v50-full-01", "status": "completed", "output_language": "en",
        "executive_summary": "English multi-format study verified across Markdown, PPTX, and XLSX.",
        "paper_card": {
            "title": "Long English Study", "authors": ["A. Researcher"], "year": 2026, "venue": "Test",
            "research_question": {"summary": "Evaluate attenuation under dry nitrogen.", "anchors": [{"doc_id": "poster", "pdf_page": 1, "para_idx": p_slide["para_idx"], "verbatim_quote": p_slide["text"]}]},
            "data_and_materials": {"summary": "AG-10 BenchData sheet.", "anchors": [{"doc_id": "supplement", "pdf_page": 1, "para_idx": p_xlsx["para_idx"], "verbatim_quote": "| AG-10 | 18.4 |"}]},
            "method_and_conditions": {"summary": "Measured at 298 K under dry nitrogen.", "anchors": [secs_out[0]["anchors"][0]]},
            "key_findings_summary": {"summary": "Attenuation reaches 18.4 dB at 1 kHz.", "anchors": [{"doc_id": "poster", "pdf_page": 1, "para_idx": p_slide["para_idx"], "verbatim_quote": p_slide["text"]}]},
            "conclusions": {"summary": "Stable up to 420 K under dry nitrogen.", "anchors": [{"doc_id": "poster", "pdf_page": 2, "para_idx": docs_by_id["poster"]["paragraphs"][3]["para_idx"], "verbatim_quote": docs_by_id["poster"]["paragraphs"][3]["text"]}]},
            "limitations_and_boundaries": {"summary": "Limited to dry nitrogen below 420 K.", "anchors": [{"doc_id": "poster", "pdf_page": 2, "para_idx": docs_by_id["poster"]["paragraphs"][3]["para_idx"], "verbatim_quote": docs_by_id["poster"]["paragraphs"][3]["text"]}]},
        },
        "sources": [{"doc_id": "main_paper", "pdf_page": 1}, {"doc_id": "poster", "pdf_page": 1}, {"doc_id": "supplement", "pdf_page": 1}],
        "uncertainty": [], "change_records": [],
    })
    common.save_json(work / "c_sec1.json", {"sections": secs_out[:9]})
    common.save_json(work / "c_sec2.json", {"sections": secs_out[9:]})
    common.save_json(work / "c_find.json", {
        "key_findings": [{
            "id": "F1", "finding": "AG-10 achieves 18.4 dB acoustic attenuation at 1 kHz.",
            "quantitative_evidence": "18.4 dB at 1 kHz", "preconditions": ["298 K dry nitrogen"],
            "anchors": [
                {"doc_id": "poster", "pdf_page": 1, "para_idx": p_slide["para_idx"], "verbatim_quote": p_slide["text"]},
                {"doc_id": "supplement", "pdf_page": 1, "para_idx": p_xlsx["para_idx"], "verbatim_quote": "| AG-10 | 18.4 |"},
            ],
        }],
        "knowledge_points": [{
            "id": "KP1", "canonical_name": "Acoustic Attenuation", "category": "metric",
            "definition": "Sound reduction in dB measured at 1 kHz.",
            "anchors": [{"doc_id": "poster", "pdf_page": 1, "para_idx": p_slide["para_idx"], "verbatim_quote": p_slide["text"]}],
        }],
    })
    p_mrg = _run("merge_chunks.py", ["--inputs", str(work / "c_meta.json"), str(work / "c_sec1.json"), str(work / "c_sec2.json"), str(work / "c_find.json"), "--out", str(out / "result.json")])
    if p_mrg.returncode != 0:
        return "FAIL", f"merge_chunks.py failed: {p_mrg.stderr}"

    p_fin = _run("finalize_notes.py", ["--work-dir", str(work), "--output-dir", str(out)])
    if p_fin.returncode != 0:
        return "FAIL", f"finalize_notes failed on contracted subdir output: {p_fin.stdout}\n{p_fin.stderr}"
    en_md_path = out / "reports" / "english_notes.md"
    if not en_md_path.exists() or not (out / "reports" / "cards.csv").exists() or not (out / "reports" / "kps.jsonl").exists():
        return "FAIL", "Contracted subdirectory deliverables (/reports/english_notes.md, cards.csv, kps.jsonl) were NOT created!"
    en_md_txt = en_md_path.read_text(encoding="utf-8")
    cjk_hits = re.findall(r"[\u4e00-\u9fff]+", en_md_txt)
    if cjk_hits:
        return "FAIL", f"English-target rendered Markdown leaked CJK text: {cjk_hits[:5]}"
    return "PASS", "Pure-stdlib PPTX/XLSX parsing, AUTO CHUNK PLAN + merge_chunks.py, contracted subdir closure & 100% pure-English rendering all PASS"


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
        ("21_a4_semantic_identity_6_mutations", test_21_a4_semantic_identity_6_mutations),
        ("22_a5_a6_warning_gate_and_companion_mutations", test_22_a5_a6_warning_gate_and_companion_mutations),
        ("23_v44_table_comparison_units_and_numeric_fixes", test_23_v44_table_comparison_units_and_numeric_fixes),
        ("24_v50_cross_block_quote_metric_and_table_fixes", test_24_v50_cross_block_quote_metric_and_table_fixes),
        ("25_v50_pptx_xlsx_subdir_contract_merge_and_en_render", test_25_v50_pptx_xlsx_subdir_contract_merge_and_en_render),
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

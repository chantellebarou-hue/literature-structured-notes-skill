#!/usr/bin/env python3
"""Standalone 12-scenario regression and edge-case test suite for literature-structured-notes.

Run from anywhere:
    python3 tests/run_self_tests.py

Uses temporary directories only; never modifies bundled examples or creates files inside submission/.
"""

from __future__ import annotations

import json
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


def _run(script: str, args: List[str]) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, str(SCRIPTS_DIR / script)] + args
    return subprocess.run(cmd, capture_output=True, text=True, timeout=90, check=False)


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


def test_01_two_column_pdf_reading_order(tmp: Path) -> Tuple[bool, str]:
    if not _has_pymupdf():
        return True, "SKIPPED (pymupdf not installed)"
    fitz = _import_fitz()
    pdf_path = tmp / "two_col.pdf"
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    # Full-width title banner
    page.insert_textbox(fitz.Rect(50, 40, 562, 95), "Two-Column Scientific Paper Title", fontsize=16)
    # Left column blocks (must be read BEFORE right column)
    page.insert_textbox(fitz.Rect(50, 130, 285, 220), "1. Introduction\nLEFT_COL_ONE discusses baseline limitations in detail.", fontsize=10)
    page.insert_textbox(fitz.Rect(50, 240, 285, 340), "LEFT_COL_TWO introduces our core hypothesis and method.", fontsize=10)
    # Right column blocks
    page.insert_textbox(fitz.Rect(320, 130, 562, 220), "2. Results\nRIGHT_COL_ONE reports accuracy of 92.4% on test splits.", fontsize=10)
    page.insert_textbox(fitz.Rect(320, 240, 562, 340), "RIGHT_COL_TWO analyzes failure modes and ablation bounds.", fontsize=10)
    doc.save(str(pdf_path))
    doc.close()

    work = tmp / "w01"
    proc = _run("parse_and_index.py", ["--files", str(pdf_path), "--work-dir", str(work), "--ocr", "never"])
    if proc.returncode != 0:
        return False, f"parse_and_index failed: {proc.stderr}"
    idx = common.load_json(work / "doc_index.json")
    d = idx["documents"][0]
    full = "\n".join(p["text"] for p in d["paragraphs"])
    positions = [full.find(tok) for tok in ("Two-Column", "LEFT_COL_ONE", "LEFT_COL_TWO", "RIGHT_COL_ONE", "RIGHT_COL_TWO")]
    if any(p == -1 for p in positions) or positions != sorted(positions):
        return False, f"Reading order wrong: positions={positions}, layout={d['layout_summary']}"
    if d["layout_summary"].get("two_column", 0) < 1:
        return False, f"Expected two_column layout detection, got {d['layout_summary']}"
    return True, "Two-column XY-cut reading order preserved"


def test_02_dual_page_and_header_stripping(tmp: Path) -> Tuple[bool, str]:
    if not _has_pymupdf():
        return True, "SKIPPED (pymupdf not installed)"
    fitz = _import_fitz()
    pdf_path = tmp / "dual_page.pdf"
    doc = fitz.open()
    for i, printed in enumerate(["412", "413", "414"], start=1):
        p = doc.new_page(width=612, height=792)
        # Running header in top 8%
        p.insert_textbox(fitz.Rect(50, 20, 562, 50), f"Journal of Testing Vol 9   {printed}", fontsize=8)
        # Body text
        p.insert_textbox(fitz.Rect(50, 120, 562, 300), f"{i}. Section {i}\nBody content for physical page {i} printed {printed}.", fontsize=10)
        # Running footer in bottom 8%
        p.insert_textbox(fitz.Rect(50, 745, 562, 775), f"{printed}", fontsize=8)
    doc.save(str(pdf_path))
    doc.close()

    work = tmp / "w02"
    _run("parse_and_index.py", ["--files", str(pdf_path), "--work-dir", str(work), "--ocr", "never"])
    d = common.load_json(work / "doc_index.json")["documents"][0]
    if not d["dual_page_numbering_detected"]:
        return False, "Failed to detect dual page numbering"
    printed_pages = [pg["printed_page"] for pg in d["pages"]]
    if printed_pages != ["412", "413", "414"]:
        return False, f"Expected printed pages ['412','413','414'], got {printed_pages}"
    body_text = "\n".join(p["text"] for p in d["paragraphs"])
    if "Journal of Testing Vol 9" in body_text:
        return False, "Running header was not stripped from body paragraphs"
    return True, f"Dual page numbering detected ({printed_pages}) & running headers stripped"


def test_03_encrypted_pdf_refusal(tmp: Path) -> Tuple[bool, str]:
    if not _has_pymupdf():
        return True, "SKIPPED (pymupdf not installed)"
    fitz = _import_fitz()
    pdf_path = tmp / "secret.pdf"
    doc = fitz.open()
    p = doc.new_page()
    p.insert_text((72, 72), "Confidential content")
    doc.save(
        str(pdf_path),
        encryption=fitz.PDF_ENCRYPT_AES_256,
        owner_pw="owner_secret_pw",
        user_pw="user_secret_pw",
    )
    doc.close()

    work = tmp / "w03"
    proc = _run("parse_and_index.py", ["--files", str(pdf_path), "--work-dir", str(work), "--ocr", "never"])
    if proc.returncode != 0:
        return False, f"Crashed on encrypted PDF: {proc.stderr}"
    d = common.load_json(work / "doc_index.json")["documents"][0]
    if d["status"] != "encrypted_pdf":
        return False, f"Expected status='encrypted_pdf', got '{d['status']}'"
    return True, "Encrypted PDF detected cleanly without crash or fabrication"


def test_04_scanned_pdf_detection_and_ocr(tmp: Path) -> Tuple[bool, str]:
    if not _has_pymupdf():
        return True, "SKIPPED (pymupdf not installed)"
    fitz = _import_fitz()
    # Render a text page to PNG and embed it as an image-only PDF (true scanned PDF)
    tmp_doc = fitz.open()
    tp = tmp_doc.new_page(width=612, height=792)
    tp.insert_textbox(fitz.Rect(60, 80, 550, 300), "1. Scanned Methods\nSamples were heated to 375 K for 18 hours.", fontsize=18)
    pix = tp.get_pixmap(dpi=200)
    png_bytes = pix.tobytes("png")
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
        return False, "Scanned image-only PDF did not emit page warning"
    tools = common.probe_runtime_tools()
    if tools["cli_tools"].get("tesseract"):
        if not d.get("ocr_pages"):
            return False, f"Tesseract is available but OCR fallback did not trigger (warnings={warns})"
        full = " ".join(p["text"] for p in d["paragraphs"])
        if "375" not in full:
            return False, f"OCR text did not recover expected value '375': {full[:150]}"
        return True, f"Scanned PDF detected & OCR recovered text (conf={d['pages'][0]['ocr_confidence']})"
    return True, "Scanned PDF detected & preview warning emitted (tesseract not installed)"


def test_05_garbled_font_detection(tmp: Path) -> Tuple[bool, str]:
    txt_path = tmp / "garbled.txt"
    txt_path.write_text(
        "# 1. Equations\nThe operator (cid:42)(cid:43)(cid:44)(cid:45) yields \ufffd\ufffd\ufffd\ufffd\ufffd\ufffd under boundary condition X.\n",
        encoding="utf-8",
    )
    stats = common.detect_script_stats(txt_path.read_text(encoding="utf-8"))
    if stats["garbled_ratio"] < 0.08 or stats["cid_tokens"] < 4:
        return False, f"Failed to detect garbled/CID text: {stats}"
    return True, f"Garbled text & CID detection working (ratio={stats['garbled_ratio']}, cid={stats['cid_tokens']})"


def test_06_label_mismatch_detection(tmp: Path) -> Tuple[bool, str]:
    inp = tmp / "inp06"
    inp.mkdir()
    (inp / "case.json").write_text(json.dumps({
        "case_id": "mismatch-case-01",
        "domain": "quantum_chromodynamics",
        "title": "Lattice QCD Pion Scattering Amplitudes",
    }), encoding="utf-8")
    (inp / "task.md").write_text("Summarize the provided paper honestly.", encoding="utf-8")
    (inp / "paper.md").write_text("# Freshwater Algae Growth in Temperate Lakes\n\n## 1. Introduction\nWe study green algae blooms in lakes.\n", encoding="utf-8")

    work = tmp / "w06"
    _run("inspect_case.py", ["--input-dir", str(inp), "--work-dir", str(work)])
    _run("parse_and_index.py", ["--input-dir", str(inp), "--work-dir", str(work)])
    smap = common.load_json(work / "section_map.json")
    alerts = smap.get("label_mismatch_alerts", [])
    if not alerts:
        return False, "Failed to flag mismatch between declared QCD label and actual algae paper"
    return True, f"Label-vs-content mismatch flagged ({len(alerts)} alerts)"


def test_07_strict_output_contract(tmp: Path) -> Tuple[bool, str]:
    inp = tmp / "inp07"
    out = tmp / "out07"
    work = tmp / "w07"
    inp.mkdir()
    out.mkdir()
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

    # 7a. Inject forbidden extra key -> must FAIL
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
        return False, "Strict additionalProperties=false should have rejected forbidden_extra_key"

    # 7b. Exact contracted keys only -> must PASS (even without uncontracted runtime keys!)
    del bad_res["forbidden_extra_key"]
    common.save_json(out / "result.json", bad_res)
    p_ok = _run("verify_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(out), "--report", str(work / "rep_ok.json"), "--strict"])
    if p_ok.returncode != 0:
        return False, f"Strict valid contract failed: {p_ok.stdout}"
    return True, "Strict output_contract (additionalProperties=false) enforced cleanly without contradictions"


def test_08_ligature_hyphen_and_ellipsis_quotes(tmp: Path) -> Tuple[bool, str]:
    inp = tmp / "inp08"
    out = tmp / "out08"
    work = tmp / "w08"
    inp.mkdir()
    out.mkdir()
    (inp / "case.json").write_text(json.dumps({"case_id": "quote-001"}), encoding="utf-8")
    (inp / "paper.md").write_text(
        "# Ligature & Ellipsis Paper\n\n## 1. Results\nOur ef\ufb01cient multi-\nscale \ufb02ow model achieves 94.2% accuracy (evaluated across five benchmarks) under zero-shot transfer.\n",
        encoding="utf-8",
    )
    _run("inspect_case.py", ["--input-dir", str(inp), "--work-dir", str(work)])
    _run("parse_and_index.py", ["--input-dir", str(inp), "--work-dir", str(work)])

    res = {
        "case_id": "quote-001",
        "status": "completed",
        "sources": [
            {
                "doc_id": "paper",
                "pdf_page": 1,
                "para_idx": 3,
                "verbatim_quote": "Our efficient multiscale flow model achieves 94.2% accuracy ... under zero-shot transfer.",
            }
        ],
        "uncertainty": [],
        "change_records": [],
    }
    common.save_json(out / "result.json", res)
    p = _run("verify_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(out), "--report", str(work / "rep.json"), "--strict"])
    rep = common.load_json(work / "rep.json")
    if p.returncode != 0 or rep["summary_metrics"]["quote_verified_rate"] != 1.0:
        return False, f"Ligature/hyphen/ellipsis quote failed verification: {p.stdout}"
    return True, f"Ligature + line-hyphen + ellipsis quote verified ({rep['anchor_audit']['quote_match_tiers']})"


def test_09_drifted_quote_auto_relocation(tmp: Path) -> Tuple[bool, str]:
    if not _has_pymupdf():
        return True, "SKIPPED (pymupdf not installed)"
    fitz = _import_fitz()
    pdf_path = tmp / "multi_page.pdf"
    doc = fitz.open()
    for pg in (1, 2, 3):
        p = doc.new_page()
        p.insert_textbox(fitz.Rect(60, 80, 550, 200), f"{pg}. Section {pg}\nUnique sentence belonging strictly to page {pg} with value {pg * 17.5}.", fontsize=11)
    doc.save(str(pdf_path))
    doc.close()

    work = tmp / "w09"
    out = tmp / "out09"
    out.mkdir()
    _run("parse_and_index.py", ["--files", str(pdf_path), "--work-dir", str(work), "--ocr", "never"])

    # Deliberately cite WRONG page p.1 for a quote that lives on p.3!
    res = {
        "case_id": "reloc-01",
        "status": "completed",
        "sources": [{"doc_id": "multi_page", "pdf_page": 1, "verbatim_quote": "Unique sentence belonging strictly to page 3 with value 52.5."}],
        "uncertainty": [],
        "change_records": [],
    }
    common.save_json(out / "result.json", res)
    p = _run("verify_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--output-dir", str(out), "--report", str(work / "rep.json")])
    rep = common.load_json(work / "rep.json")
    hints = rep["anchor_audit"]["relocation_hints"]
    if p.returncode == 0 or not hints or "p.3" not in hints[0]["found_at"]:
        return False, f"Expected relocation hint to p.3, got rc={p.returncode}, hints={hints}"
    return True, f"Drifted quote caught & auto-relocated -> {hints[0]['found_at']}"


def test_10_numeric_mismatch_detection(tmp: Path) -> Tuple[bool, str]:
    inp = tmp / "inp10"
    out = tmp / "out10"
    work = tmp / "w10"
    inp.mkdir()
    out.mkdir()
    (inp / "paper.md").write_text("# Metrics\n\n## 1. Results\nModel A reaches 84.3% F1 across 1,200 test samples.\n", encoding="utf-8")
    _run("parse_and_index.py", ["--files", str(inp / "paper.md"), "--work-dir", str(work)])

    res = {
        "case_id": "num-01",
        "status": "completed",
        "key_findings": [
            {
                "id": "F1",
                "finding": "Model A reaches 97.6% F1 across 1200 test samples.",
                "anchors": [{"doc_id": "paper", "pdf_page": 1, "para_idx": 3, "verbatim_quote": "Model A reaches 84.3% F1 across 1,200 test samples."}],
            }
        ],
        "sources": [{"doc_id": "paper", "pdf_page": 1}],
        "uncertainty": [],
        "change_records": [],
    }
    common.save_json(out / "result.json", res)
    _run("verify_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--output-dir", str(out), "--report", str(work / "rep.json")])
    rep = common.load_json(work / "rep.json")
    mm = rep["numeric_audit"]["mismatches"]
    nums = [m["number"] for m in mm]
    if "97.6%" not in nums or "1200" in nums:
        return False, f"Expected mismatch on '97.6%' (and match on 1200==1,200), got {mm}"
    return True, "Hallucinated number '97.6%' flagged while '1200'=='1,200' verified"


def test_11_section_order_and_duplicate_kp(tmp: Path) -> Tuple[bool, str]:
    inp = tmp / "inp11"
    out = tmp / "out11"
    work = tmp / "w11"
    inp.mkdir()
    out.mkdir()
    (inp / "paper.md").write_text("# Paper\n\n## 1. Intro\nIntro text.\n\n## 2. Method\nMethod text.\n\n## 3. Results\nResults text.\n", encoding="utf-8")
    _run("parse_and_index.py", ["--files", str(inp / "paper.md"), "--work-dir", str(work)])

    res = {
        "case_id": "ord-01",
        "status": "completed",
        "sections": [
            {"sec_id": "S3", "heading": "3. Results", "anchors": [{"doc_id": "paper", "pdf_page": 1, "para_idx": 7, "verbatim_quote": "Results text."}]},
            {"sec_id": "S1", "heading": "1. Intro", "anchors": [{"doc_id": "paper", "pdf_page": 1, "para_idx": 3, "verbatim_quote": "Intro text."}]},
        ],
        "knowledge_points": [
            {"id": "KP1", "canonical_name": "Graph Neural Network", "aliases": ["GNN"]},
            {"id": "KP2", "canonical_name": "GNN", "aliases": ["Graph Neural Network"]},
        ],
        "sources": [{"doc_id": "paper", "pdf_page": 1}],
        "uncertainty": [],
        "change_records": [],
    }
    common.save_json(out / "result.json", res)
    _run("verify_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--output-dir", str(out), "--report", str(work / "rep.json")])
    rep = common.load_json(work / "rep.json")
    if rep["section_audit"]["order_fidelity"] >= 1.0 or not rep["section_audit"]["missing_sections"]:
        return False, f"Failed to flag reversed/missing sections: {rep['section_audit']}"
    if not rep["knowledge_and_honesty_audit"]["duplicate_terms"]:
        return False, "Failed to flag alias/duplicate collision between GNN and Graph Neural Network"
    return True, "Reversed section order, missing S2, and duplicate KP/alias collision all caught"


def test_12_multiformat_query_and_minimal_example(tmp: Path) -> Tuple[bool, str]:
    # Test LaTeX + DOCX + Chinese Markdown + minimal example end-to-end
    zh_md = tmp / "zh_paper.md"
    zh_md.write_text("# 基于图神经网络的分子性质预测\n\n## 摘要\n本文在 12,000 个分子上验证方法。\n\n## 一、研究方法\n采用三层消息传递网络，学习率 0.001。\n\n## 二、局限性\n未测试超大蛋白复合物。\n", encoding="utf-8")
    tex_file = tmp / "sample.tex"
    tex_file.write_text("\\title{Sample LaTeX Paper}\n\\section{Introduction}\nWe study solver convergence.\n\\section{Results}\nError drops to 1.2e-4.\n", encoding="utf-8")
    # Build minimal valid DOCX (stdlib zipfile)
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
    q_proc = _run("query_index.py", ["--index", str(work / "doc_index.json"), "--search", "分子 消息传递 学习率", "--json"])
    q_data = json.loads(q_proc.stdout)
    if q_data.get("count", 0) < 1:
        return False, f"Chinese BM25 search returned 0 hits: {q_proc.stdout}"

    probe_proc = _run("query_index.py", ["--index", str(work / "doc_index.json"), "--check-unreported", "学习率,IRB ethics approval", "--json"])
    probes = json.loads(probe_proc.stdout)["unreported_probes"]
    if not (probes[0]["found"] is True and probes[1]["found"] is False):
        return False, f"Unreported probe logic failed: {probes}"

    # Verify bundled synthetic minimal example end-to-end
    ex_work = tmp / "ex_work"
    ex_out = tmp / "ex_out"
    ex_out.mkdir()
    ex_dir = SKILL_ROOT / "examples"
    _run("inspect_case.py", ["--input-dir", str(ex_dir), "--case-json", str(ex_dir / "minimal_case_input.json"), "--work-dir", str(ex_work)])
    _run("parse_and_index.py", ["--files", str(ex_dir / "minimal_paper_excerpt.md"), "--work-dir", str(ex_work)])
    (ex_out / "result.json").write_text((ex_dir / "minimal_result_example.json").read_text(encoding="utf-8"), encoding="utf-8")
    _run("render_notes.py", ["--result", str(ex_out / "result.json"), "--index", str(ex_work / "doc_index.json"), "--md-out", str(ex_out / "structured_notes.md"), "--csv-out", str(ex_out / "paper_card.csv"), "--jsonl-out", str(ex_out / "knowledge_points.jsonl")])
    v_proc = _run("verify_notes.py", ["--result", str(ex_out / "result.json"), "--index", str(ex_work / "doc_index.json"), "--plan", str(ex_work / "case_plan.json"), "--output-dir", str(ex_out), "--report", str(ex_work / "rep.json"), "--strict"])
    if v_proc.returncode != 0:
        return False, f"Bundled minimal example failed strict verification: {v_proc.stdout}"
    return True, "Multi-format (ZH MD/LaTeX/DOCX) + BM25 + unreported probes + bundled example all PASS"


def test_13_prepare_case_unified_packet_and_skeleton(tmp: Path) -> Tuple[bool, str]:
    inp = tmp / "inp13"
    work = tmp / "w13"
    inp.mkdir()
    ex_dir = SKILL_ROOT / "examples"
    (inp / "case.json").write_text((ex_dir / "minimal_case_input.json").read_text(encoding="utf-8"), encoding="utf-8")
    (inp / "task.md").write_text("请按原文结构提取结构化论文卡片、章节摘要与冲突。", encoding="utf-8")
    (inp / "minimal_paper_excerpt.md").write_text((ex_dir / "minimal_paper_excerpt.md").read_text(encoding="utf-8"), encoding="utf-8")

    proc = _run("prepare_case.py", ["--input-dir", str(inp), "--work-dir", str(work), "--ocr", "never"])
    if proc.returncode != 0:
        return False, f"prepare_case failed: {proc.stderr}"
    req_outputs = [work / "case_plan.json", work / "contract_checklist.md", work / "draft_skeleton.json", work / "doc_index.json", work / "reading_packet.md"]
    missing = [p.name for p in req_outputs if not p.exists() or p.stat().st_size == 0]
    if missing:
        return False, f"prepare_case missing artifacts: {missing}"
    pkt = (work / "reading_packet.md").read_text(encoding="utf-8")
    if "Sample-Size Signals Across Sections" not in pkt or "[minimal_paper_excerpt] p.1" not in pkt:
        return False, "reading_packet.md missing expected anchor headers or sample-size conflict signals"
    skel = common.load_json(work / "draft_skeleton.json")
    if skel.get("case_id") != "example-synthetic-thermo-001":
        return False, f"draft_skeleton case_id wrong: {skel.get('case_id')}"
    return True, "One-shot prepare_case.py produced checklist, structural skeleton, and anchor-tagged reading_packet.md"


def test_14_page_range_quotes_nested_contract_and_noise_folding(tmp: Path) -> Tuple[bool, str]:
    inp = tmp / "inp14"
    out = tmp / "out14"
    work = tmp / "w14"
    inp.mkdir()
    out.mkdir()
    # Nested output_contract with array item required fields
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
                        "properties": {
                            "claim": {"type": "string"},
                            "preconditions": {"type": "string"},
                            "anchors": {"type": "array"},
                        },
                    },
                },
                "sources": {"type": "array"},
                "uncertainty": {"type": "array"},
                "change_records": {"type": "array"},
            },
        },
    }), encoding="utf-8")
    (inp / "task.md").write_text("Verify nested schema and page-range quotes.", encoding="utf-8")

    # Build 2-page PDF if PyMuPDF available (else MD)
    if _has_pymupdf():
        fitz = _import_fitz()
        pdf = inp / "two_page.pdf"
        doc = fitz.open()
        p1 = doc.new_page()
        p1.insert_textbox(fitz.Rect(60, 80, 540, 200), "1. Setup\nPage one establishes baseline conditions at 300 K.", fontsize=11)
        # Add 4 tiny vector-plot ticks to test noise folding
        for idx_t, lbl in enumerate(["0", "10", "20", "30"]):
            p1.insert_text((80, 300 + idx_t * 14), lbl, fontsize=8)
        p2 = doc.new_page()
        p2.insert_textbox(fitz.Rect(60, 80, 540, 200), "2. Results\nPage two reports 91.5% yield across 60 trials.", fontsize=11)
        doc.save(str(pdf))
        doc.close()
        did = "two_page"
    else:
        (inp / "two_page.md").write_text("# Setup\nPage one establishes baseline conditions at 300 K.\n\n# Results\nPage two reports 91.5% yield across 60 trials.\n", encoding="utf-8")
        did = "two_page"

    _run("prepare_case.py", ["--input-dir", str(inp), "--work-dir", str(work), "--ocr", "never"])

    # 14a: Missing nested field 'preconditions' inside findings[0] MUST fail recursive contract check
    bad = {
        "case_id": "nested-001",
        "status": "completed",
        "findings": [{"claim": "Yield is 91.5% across 60 trials.", "anchors": [{"doc_id": did, "pages": "1-2" if _has_pymupdf() else "1", "verbatim_quote": "Page two reports 91.5% yield across 60 trials."}]}],
        "sources": [{"doc_id": did, "pdf_page": 1}],
        "uncertainty": [],
        "change_records": [],
    }
    common.save_json(out / "result.json", bad)
    p_bad = _run("verify_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(out), "--report", str(work / "rep_bad.json")])
    if p_bad.returncode == 0:
        return False, "Recursive nested contract failed to reject missing findings[0].preconditions"

    # 14b: Add preconditions -> page-range quote ("1-2") targeting p.2 quote MUST PASS with 100% quote verification!
    bad["findings"][0]["preconditions"] = "300 K baseline across 60 trials"
    common.save_json(out / "result.json", bad)
    p_ok = _run("verify_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--plan", str(work / "case_plan.json"), "--output-dir", str(out), "--report", str(work / "rep_ok.json"), "--strict"])
    rep = common.load_json(work / "rep_ok.json")
    if p_ok.returncode != 0 or rep["summary_metrics"]["quote_verified_rate"] != 1.0:
        return False, f"Page-range quote or nested contract failed: {p_ok.stdout}"
    return True, "Deep recursive nested contract + page-range quote matching + noise folding verified"


def test_15_benchmark_harness_and_public_suite(tmp: Path) -> Tuple[bool, str]:
    bench_file = SKILL_ROOT / "benchmarks" / "public_selfcheck_cases.json"
    eval_script = SKILL_ROOT / "benchmarks" / "eval_notes_benchmark.py"
    if not bench_file.exists() or not eval_script.exists():
        return False, "Missing benchmarks/ files"
    bdata = common.load_json(bench_file)
    if len(bdata.get("cases", [])) < 3:
        return False, "Expected >=3 public synthetic benchmark cases"

    # Run fair comparison between verified example vs a degraded baseline (missing preconditions + wrong page)
    work = tmp / "w15"
    out = tmp / "out15"
    out.mkdir()
    ex_dir = SKILL_ROOT / "examples"
    _run("prepare_case.py", ["--input-dir", str(ex_dir), "--case-json", str(ex_dir / "minimal_case_input.json"), "--files", str(ex_dir / "minimal_paper_excerpt.md"), "--work-dir", str(work)])
    good_res = common.load_json(ex_dir / "minimal_result_example.json")
    common.save_json(out / "result.json", good_res)
    _run("render_notes.py", ["--result", str(out / "result.json"), "--index", str(work / "doc_index.json"), "--md-out", str(out / "structured_notes.md")])

    base_res = {
        "case_id": "example-synthetic-thermo-001",
        "status": "completed",
        "key_findings": [{"id": "F1", "finding": "Thermal conductivity dropped to 99.9.", "anchors": [{"doc_id": "minimal_paper_excerpt", "pdf_page": 1, "verbatim_quote": "Fabricated baseline quote"}]}],
        "sources": [{"doc_id": "minimal_paper_excerpt", "pdf_page": 1}],
        "uncertainty": [],
        "change_records": [],
    }
    base_path = out / "base_result.json"
    common.save_json(base_path, base_res)

    proc = subprocess.run(
        [
            sys.executable, str(eval_script),
            "--index", str(work / "doc_index.json"),
            "--plan", str(work / "case_plan.json"),
            "--output-dir", str(out),
            "--candidate", f"skill={out / 'result.json'}",
            "--candidate", f"baseline={base_path}",
            "--json",
        ],
        capture_output=True, text=True, timeout=60, check=False,
    )
    if proc.returncode != 0:
        return False, f"eval_notes_benchmark.py failed: {proc.stderr}"
    scores = json.loads(proc.stdout)["local_benchmark_comparison"]
    if not (scores[0]["local_diagnostic_index"] > scores[1]["local_diagnostic_index"] + 30):
        return False, f"Unexpected benchmark separation: {scores}"
    return True, f"Fair benchmark harness passed (skill={scores[0]['local_diagnostic_index']} vs degraded_baseline={scores[1]['local_diagnostic_index']})"


def main() -> int:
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
        ("13_prepare_case_unified_packet_and_skeleton", test_13_prepare_case_unified_packet_and_skeleton),
        ("14_page_range_quotes_nested_contract_and_noise_folding", test_14_page_range_quotes_nested_contract_and_noise_folding),
        ("15_benchmark_harness_and_public_suite", test_15_benchmark_harness_and_public_suite),
    ]

    passed = 0
    failed = 0
    with tempfile.TemporaryDirectory(prefix="lit_notes_test_") as td:
        tmp = Path(td)
        for name, fn in tests:
            sub = tmp / name
            sub.mkdir(parents=True, exist_ok=True)
            try:
                ok, msg = fn(sub)
            except Exception as exc:
                ok, msg = False, f"EXCEPTION: {exc}"
            tag = "PASS" if ok else "FAIL"
            print(f"[{tag}] {name}: {msg}")
            if ok:
                passed += 1
            else:
                failed += 1

    print(f"\nSummary: {passed}/{len(tests)} passed, {failed} failed.")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

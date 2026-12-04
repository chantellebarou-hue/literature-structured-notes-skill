#!/usr/bin/env python3
"""Stage 2: Layout-aware document parser, OCR fallback, section-tree builder, and anchor indexer.

Supports PDF (PyMuPDF geometry XY-cut -> pdftotext -bbox-layout -> pdfplumber -> pdftotext -> pypdf),
scanned PDF OCR fallback (pdftoppm/PyMuPDF + tesseract), Markdown, TXT, LaTeX, HTML/XML, DOCX, JSON, CSV.

Produces:
  - /app/work/doc_index.json     (complete canonical block/section/element index)
  - /app/work/section_map.json   (compact budget-aware section roadmap)
  - /app/work/chunks/<doc_id>/   (anchor-tagged section reading chunks)
"""

from __future__ import annotations

import argparse
import csv
import html.parser
import json
import os
import re
import statistics
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402


CANONICAL_UNNUMBERED_HEADINGS = {
    "abstract", "summary", "graphical abstract", "highlights",
    "introduction", "background", "motivation", "overview",
    "related work", "literature review", "prior work", "preliminaries",
    "problem formulation", "problem statement", "setup",
    "materials and methods", "methods", "methodology", "approach", "model",
    "proposed method", "experimental setup", "experimental design", "experiments",
    "implementation details", "evaluation", "results", "results and discussion",
    "findings", "analysis", "ablation study", "ablation", "error analysis",
    "case study", "case studies", "discussion", "limitations", "threats to validity",
    "broader impact", "ethics statement", "ethical considerations",
    "conclusion", "conclusions", "conclusions and future work", "future work",
    "acknowledgements", "acknowledgments", "funding", "author contributions",
    "competing interests", "conflict of interest", "data availability",
    "code availability", "references", "bibliography", "appendix", "appendices",
    "supplementary material", "supplementary information", "supporting information",
    "摘要", "引言", "绪论", "前言", "研究背景", "文献综述", "相关工作",
    "问题定义", "理论框架", "研究方法", "材料与方法", "实验方法", "实验设计",
    "实验设置", "实验结果", "结果与分析", "结果与讨论", "讨论", "局限性",
    "不足与展望", "结论", "结语", "总结", "致谢", "参考文献", "附录", "补充材料",
}

NUMBERED_HEADING_PATTERNS = [
    # Arabic hierarchical: 1. Introduction / 2.1 Experimental Setup / 2.1.3 Ablation
    (re.compile(r"^(\d+(?:\.\d+){0,3})\.?\s+([A-Za-z\u4e00-\u9fff][^\n]{1,120})$"), "arabic"),
    # Roman numeral: I. INTRODUCTION / IV. RESULTS
    (re.compile(r"^([IVX]{1,5})\.\s+([A-Za-z][^\n]{1,120})$"), "roman"),
    # Appendix lettered: A.1 Proof / Appendix A: Additional Results
    (re.compile(r"^(Appendix\s+[A-Z](?:\.\d+)?|[A-Z](?:\.\d+)+)\.?[:\s]+([A-Za-z\u4e00-\u9fff][^\n]{1,120})$"), "appendix"),
    # Chinese hierarchical: 第一章 绪论 / 一、引言 / （一）研究设计
    (re.compile(r"^(第[一二三四五六七八九十百\d]+[章节部分]|[一二三四五六七八九十]+[、.．]|[（(][一二三四五六七八九十\d]+[）)])\s*([^\n]{1,100})$"), "zh"),
]

FIGURE_CAPTION_RE = re.compile(
    r"^(?:(?:Extended\s+Data\s+|Supplementary\s+)?(?:Fig(?:ure)?\.?|图)\s*([S]?\d+[A-Za-z]?(?:\.\d+)?))\s*[:.．\-—]?\s*(.+)$",
    re.IGNORECASE,
)
TABLE_CAPTION_RE = re.compile(
    r"^(?:(?:Extended\s+Data\s+|Supplementary\s+)?(?:Tab(?:le)?\.?|表)\s*([S]?\d+[A-Za-z]?(?:\.\d+)?))\s*[:.．\-—]?\s*(.+)$",
    re.IGNORECASE,
)
EQUATION_NUM_RE = re.compile(r"(?:\(([A-Z]?\d+(?:\.\d+)?)\)\s*$|^(?:Eq(?:uation)?\.?|式)\s*\(?([A-Z]?\d+(?:\.\d+)?)\)?)")
ABBREV_DEF_RE = re.compile(
    r"\b([A-Za-z][A-Za-z0-9\-]+(?:\s+[A-Za-z0-9\-]+){1,5})\s*\(([A-Z][A-Z0-9\-]{1,10})(?:[,;][^)]{0,40})?\)"
)
ABBREV_STOPWORDS = {"the", "a", "an", "of", "for", "in", "on", "at", "to", "by", "with", "during", "using", "under", "from", "into", "and", "or", "as", "that", "which", "reduces", "achieves", "before", "after"}


def _trim_abbrev_expansion(phrase: str, abbr: str) -> Optional[str]:
    """Extract the clean term expansion preceding an acronym (ABBR)."""
    words = phrase.split()
    while words and words[0].lower() in ABBREV_STOPWORDS:
        words.pop(0)
    if not words:
        return None
    # Prefer suffix matching first letter of acronym when possible
    first_ch = abbr[0].lower()
    for i in range(len(words)):
        if words[i][0].lower() == first_ch and (len(words) - i) >= 1:
            cand = words[i:]
            # Avoid absurdly long expansions compared to acronym length
            if len(cand) <= max(6, len(abbr) + 2):
                return " ".join(cand)
    return " ".join(words[-min(len(words), max(2, len(abbr))):])


def _normalize_header_sig(text: str) -> str:
    """Signature for detecting repeating running headers/footers across pages."""
    t = re.sub(r"\d+", "#", common.collapse_whitespace(text)).lower()
    return t[:100]


def _extract_printed_page_from_band(texts: List[str]) -> Optional[str]:
    """Detect a printed page number from header/footer band strings."""
    for raw in texts:
        s = common.collapse_whitespace(raw)
        if not s:
            continue
        # Lone Arabic or Roman page number
        m = re.match(r"^(?:page\s+|p\.?\s*|第\s*)?(\d{1,5}|[ivxlcdm]{1,6})(?:\s*(?:/|of)\s*\d+|\s*页)?$", s, re.IGNORECASE)
        if m:
            val = m.group(1)
            # Avoid picking up 4-digit publication years like 2024 as page numbers unless small
            if val.isdigit() and 1900 <= int(val) <= 2100:
                continue
            return val
        # Running header ending or starting with page number: "Author et al.   412" or "412   Journal Name"
        m2 = re.match(r"^(\d{1,5})\s{1,}[A-Za-z\u4e00-\u9fff]", s)
        if m2 and not (1900 <= int(m2.group(1)) <= 2100):
            return m2.group(1)
        m3 = re.search(r"[A-Za-z\u4e00-\u9fff]\s{1,}(\d{1,5})$", s)
        if m3 and not (1900 <= int(m3.group(1)) <= 2100):
            return m3.group(1)
    return None


def _sort_blocks_reading_order(blocks: List[Dict[str, Any]], page_w: float) -> Tuple[List[Dict[str, Any]], str]:
    """Reconstruct single-column or multi-column (2-col / 3-col) reading order via zonal XY-cut."""
    if not blocks or page_w <= 0:
        return blocks, "single_column"

    mid = page_w * 0.5
    spanning: List[Dict[str, Any]] = []
    narrow: List[Dict[str, Any]] = []

    for b in blocks:
        x0, y0, x1, y1 = b["bbox"]
        bw = max(0.0, x1 - x0)
        # A block spans columns if it is wide OR clearly straddles the center gutter
        if bw > page_w * 0.56 or (x0 < page_w * 0.43 and x1 > page_w * 0.57):
            spanning.append(b)
        else:
            narrow.append(b)

    left_blocks = [b for b in narrow if ((b["bbox"][0] + b["bbox"][2]) * 0.5) < mid and b["bbox"][2] <= page_w * 0.54]
    right_blocks = [b for b in narrow if ((b["bbox"][0] + b["bbox"][2]) * 0.5) >= mid and b["bbox"][0] >= page_w * 0.46]

    is_two_col = len(left_blocks) >= 2 and len(right_blocks) >= 2
    if not is_two_col:
        # Check whether 3-column exists
        col1 = [b for b in narrow if b["bbox"][2] <= page_w * 0.36]
        col2 = [b for b in narrow if b["bbox"][0] >= page_w * 0.30 and b["bbox"][2] <= page_w * 0.70]
        col3 = [b for b in narrow if b["bbox"][0] >= page_w * 0.64]
        if len(col1) >= 2 and len(col2) >= 2 and len(col3) >= 2:
            layout_type = "three_column"
        else:
            ordered = sorted(blocks, key=lambda b: (round(b["bbox"][1], 1), round(b["bbox"][0], 1)))
            return ordered, "single_column"
    else:
        layout_type = "two_column"

    # Zonal XY-cut: partition vertically around spanning blocks (titles, abstracts, wide tables/figures)
    spanning_sorted = sorted(spanning, key=lambda b: (b["bbox"][1], b["bbox"][0]))
    cuts: List[Tuple[float, float, Optional[Dict[str, Any]]]] = []
    prev_y = -1e9
    for sb in spanning_sorted:
        sy0, sy1 = sb["bbox"][1], sb["bbox"][3]
        if sy0 > prev_y:
            cuts.append((prev_y, sy0, None))
        cuts.append((sy0, sy1, sb))
        prev_y = max(prev_y, sy1)
    cuts.append((prev_y, 1e9, None))

    ordered: List[Dict[str, Any]] = []
    used_narrow = set()

    for y_start, y_end, span_blk in cuts:
        if span_blk is not None:
            ordered.append(span_blk)
            continue
        band = []
        for idx, nb in enumerate(narrow):
            if idx in used_narrow:
                continue
            cy = (nb["bbox"][1] + nb["bbox"][3]) * 0.5
            if y_start <= cy < y_end:
                band.append((idx, nb))
        if not band:
            continue
        if layout_type == "two_column":
            left_b = [(i, b) for i, b in band if (b["bbox"][0] + b["bbox"][2]) * 0.5 < mid]
            right_b = [(i, b) for i, b in band if (b["bbox"][0] + b["bbox"][2]) * 0.5 >= mid]
            left_b.sort(key=lambda pair: (round(pair[1]["bbox"][1], 1), round(pair[1]["bbox"][0], 1)))
            right_b.sort(key=lambda pair: (round(pair[1]["bbox"][1], 1), round(pair[1]["bbox"][0], 1)))
            for i, b in left_b + right_b:
                used_narrow.add(i)
                ordered.append(b)
        else:
            c1 = [(i, b) for i, b in band if (b["bbox"][0] + b["bbox"][2]) * 0.5 < page_w / 3.0]
            c2 = [(i, b) for i, b in band if page_w / 3.0 <= (b["bbox"][0] + b["bbox"][2]) * 0.5 < 2.0 * page_w / 3.0]
            c3 = [(i, b) for i, b in band if (b["bbox"][0] + b["bbox"][2]) * 0.5 >= 2.0 * page_w / 3.0]
            for col in (c1, c2, c3):
                col.sort(key=lambda pair: (round(pair[1]["bbox"][1], 1), round(pair[1]["bbox"][0], 1)))
                for i, b in col:
                    used_narrow.add(i)
                    ordered.append(b)

    # Append any remaining narrow blocks safely
    for idx, nb in enumerate(narrow):
        if idx not in used_narrow:
            ordered.append(nb)

    return ordered, layout_type


def _is_tiny_figure_fragment(blk: Dict[str, Any]) -> bool:
    """Detect isolated vector-plot tick/axis/node fragments (e.g. '0 1 2 3', '20', 'relu', 'iter. (1e4)')."""
    if blk.get("inside_table_bbox") or blk.get("explicit_heading_level"):
        return False
    txt = common.collapse_whitespace(blk.get("text", ""))
    if not txt or len(txt) > 26:
        return False
    low = re.sub(r"[:.\s]+$", "", txt.lower())
    if low in CANONICAL_UNNUMBERED_HEADINGS:
        return False
    if FIGURE_CAPTION_RE.match(txt) or TABLE_CAPTION_RE.match(txt):
        return False
    if any(pat.match(txt) for pat, _ in NUMBERED_HEADING_PATTERNS):
        return False
    if txt.endswith((".", "。", "?", "!")) and len(txt.split()) >= 4:
        return False
    # Tiny standalone numbers, short axis/diagram labels (<= 3 tokens)
    return len(txt.split()) <= 3 or bool(re.match(r"^[\d\s.,eE+\-%()/:]+$", txt))


def _fold_figure_label_noise(blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Collapse runs of >=3 consecutive isolated vector-figure tick/axis blocks into one clean block."""
    if len(blocks) < 3:
        return blocks
    out: List[Dict[str, Any]] = []
    i = 0
    n = len(blocks)
    while i < n:
        if _is_tiny_figure_fragment(blocks[i]):
            j = i
            while j < n and _is_tiny_figure_fragment(blocks[j]):
                j += 1
            if (j - i) >= 3:
                run = blocks[i:j]
                tokens = [common.collapse_whitespace(b["text"]) for b in run if b.get("text", "").strip()]
                bx0 = min(b["bbox"][0] for b in run)
                by0 = min(b["bbox"][1] for b in run)
                bx1 = max(b["bbox"][2] for b in run)
                by1 = max(b["bbox"][3] for b in run)
                out.append({
                    "text": "[Figure/Diagram Embedded Labels] " + " | ".join(tokens),
                    "bbox": [bx0, by0, bx1, by1],
                    "max_font_size": 8.0,
                    "median_font_size": 8.0,
                    "is_bold": False,
                    "is_figure_labels": True,
                    "extraction_method": run[0].get("extraction_method", "pymupdf"),
                })
                i = j
                continue
        out.append(blocks[i])
        i += 1
    return out


def _run_tesseract_ocr(image_path: Path, tesseract_bin: str, langs: List[str]) -> Tuple[str, Optional[float], str]:
    """Run tesseract TSV OCR on a rendered image and return (text, mean_conf, lang_used)."""
    if "chi_sim" in langs and "eng" in langs:
        lang_arg = "chi_sim+eng"
    elif "eng" in langs:
        lang_arg = "eng"
    elif langs:
        lang_arg = langs[0]
    else:
        lang_arg = "eng"

    try:
        proc = subprocess.run(
            [tesseract_bin, str(image_path), "stdout", "-l", lang_arg, "--oem", "3", "--psm", "3", "tsv"],
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout:
            return "", None, lang_arg
        lines_map: Dict[Tuple[int, int, int], List[str]] = {}
        confs: List[float] = []
        for row_idx, line in enumerate(proc.stdout.splitlines()):
            if row_idx == 0:
                continue
            cols = line.split("\t")
            if len(cols) < 12:
                continue
            txt = cols[11].strip()
            if not txt:
                continue
            try:
                conf = float(cols[10])
                if conf >= 0:
                    confs.append(conf)
                key = (int(cols[2]), int(cols[3]), int(cols[4]))
            except ValueError:
                continue
            lines_map.setdefault(key, []).append(txt)

        paragraphs: List[str] = []
        cur_block_par: Optional[Tuple[int, int]] = None
        cur_lines: List[str] = []
        for (blk, par, _ln) in sorted(lines_map.keys()):
            bp = (blk, par)
            line_str = " ".join(lines_map[(blk, par, _ln)])
            if cur_block_par is not None and bp != cur_block_par:
                paragraphs.append("\n".join(cur_lines))
                cur_lines = []
            cur_block_par = bp
            cur_lines.append(line_str)
        if cur_lines:
            paragraphs.append("\n".join(cur_lines))

        mean_conf = round(sum(confs) / len(confs), 1) if confs else None
        return common.clean_pdf_text("\n\n".join(paragraphs)), mean_conf, lang_arg
    except Exception:
        return "", None, lang_arg


def _extract_pdf_pymupdf(
    pdf_path: Path,
    work_dir: Path,
    doc_id: str,
    tools: Dict[str, Any],
    ocr_mode: str,
    max_ocr_pages: int,
    max_render_pages: int,
) -> Dict[str, Any]:
    """Extract PDF pages with PyMuPDF layout geometry, running header/footer stripping, and OCR fallback."""
    try:
        import pymupdf as fitz  # type: ignore
    except ImportError:
        import fitz  # type: ignore

    doc = fitz.open(str(pdf_path))
    if doc.is_encrypted and not doc.authenticate(""):
        doc.close()
        return {
            "status": "encrypted_pdf",
            "backend": "pymupdf",
            "error": "PDF is password-protected / encrypted and cannot be decrypted without credentials.",
            "pages": [],
            "pdf_outline": [],
            "metadata": {},
        }

    metadata = {k: str(v) for k, v in (doc.metadata or {}).items() if v}
    pdf_outline = []
    try:
        for lvl, title, page_num in doc.get_toc(simple=True):
            pdf_outline.append({"level": int(lvl), "title": common.collapse_whitespace(str(title)), "pdf_page": int(page_num)})
    except Exception:
        pass

    raw_pages: List[Dict[str, Any]] = []
    all_font_sizes: List[float] = []
    edge_sig_counts: Counter[str] = Counter()

    for page_idx in range(len(doc)):
        page = doc[page_idx]
        pdf_page = page_idx + 1
        rect = page.rect
        pw, ph = float(rect.width), float(rect.height)
        page_dict = page.get_text("dict")
        raw_blocks: List[Dict[str, Any]] = []
        img_area = 0.0
        img_count = 0

        for blk in page_dict.get("blocks", []):
            btype = blk.get("type", 0)
            bbox = [round(float(x), 1) for x in blk.get("bbox", [0, 0, 0, 0])]
            if btype == 1:
                img_count += 1
                img_area += max(0.0, (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]))
                continue
            if btype != 0:
                continue
            line_items: List[Dict[str, Any]] = []
            for ln in blk.get("lines", []):
                ln_parts: List[str] = []
                ln_sizes: List[float] = []
                ln_bold_chars = 0
                ln_total_chars = 0
                for sp in ln.get("spans", []):
                    stxt = sp.get("text", "")
                    if not stxt:
                        continue
                    ln_parts.append(stxt)
                    sz = float(sp.get("size", 0.0) or 0.0)
                    nch = len(stxt.strip())
                    if sz > 0 and nch > 0:
                        ln_sizes.append(sz)
                        all_font_sizes.append(sz)
                    ln_total_chars += nch
                    flags = int(sp.get("flags", 0) or 0)
                    font_name = str(sp.get("font", "")).lower()
                    if (flags & 16) or ("bold" in font_name) or ("heavy" in font_name) or ("demi" in font_name):
                        ln_bold_chars += nch
                joined = "".join(ln_parts).strip()
                if joined:
                    line_items.append({
                        "text": joined,
                        "bbox": [round(float(x), 1) for x in ln.get("bbox", bbox)],
                        "max_sz": round(max(ln_sizes), 2) if ln_sizes else 0.0,
                        "med_sz": round(statistics.median(ln_sizes), 2) if ln_sizes else 0.0,
                        "is_bold": (ln_bold_chars / max(1, ln_total_chars)) >= 0.65,
                    })
            if not line_items:
                continue

            # Split embedded first-line headings from tightly-spaced following body lines (common in LaTeX/IEEE PDFs)
            sub_groups: List[List[Dict[str, Any]]] = []
            if len(line_items) >= 2:
                first_txt = common.collapse_whitespace(line_items[0]["text"])
                first_looks_heading = (
                    len(first_txt) <= 120
                    and (
                        re.sub(r"[:.\s]+$", "", first_txt.lower()) in CANONICAL_UNNUMBERED_HEADINGS
                        or any(pat.match(first_txt) for pat, _ in NUMBERED_HEADING_PATTERNS)
                        or (line_items[0]["max_sz"] >= line_items[1]["max_sz"] * 1.12)
                        or (line_items[0]["is_bold"] and not line_items[1]["is_bold"] and len(first_txt.split()) <= 12)
                    )
                )
                if first_looks_heading:
                    sub_groups.append([line_items[0]])
                    sub_groups.append(line_items[1:])
                else:
                    sub_groups.append(line_items)
            else:
                sub_groups.append(line_items)

            for grp in sub_groups:
                txt = common.clean_pdf_text("\n".join(x["text"] for x in grp))
                if not txt:
                    continue
                g_sizes = [x["med_sz"] for x in grp if x["med_sz"] > 0]
                g_bbox = [
                    min(x["bbox"][0] for x in grp),
                    min(x["bbox"][1] for x in grp),
                    max(x["bbox"][2] for x in grp),
                    max(x["bbox"][3] for x in grp),
                ]
                raw_blocks.append({
                    "text": txt,
                    "bbox": g_bbox,
                    "max_font_size": round(max((x["max_sz"] for x in grp), default=0.0), 2),
                    "median_font_size": round(statistics.median(g_sizes), 2) if g_sizes else 0.0,
                    "is_bold": all(x["is_bold"] for x in grp),
                    "extraction_method": "pymupdf",
                })
                # Track potential running headers/footers in top/bottom 9%
                if ph > 0 and (g_bbox[3] <= ph * 0.095 or g_bbox[1] >= ph * 0.905):
                    sig = _normalize_header_sig(txt)
                    if sig:
                        edge_sig_counts[sig] += 1

        # Optional PyMuPDF table extraction (standard + academic three-line table fallback)
        detected_tables: List[Dict[str, Any]] = []
        has_table_caption_on_page = any(TABLE_CAPTION_RE.match(common.collapse_whitespace(b["text"])) for b in raw_blocks)
        if hasattr(page, "find_tables"):
            table_objs = []
            try:
                tabs = page.find_tables()
                table_objs = list(getattr(tabs, "tables", []) or [])
            except Exception:
                table_objs = []
            if not table_objs and has_table_caption_on_page:
                # Academic three-line tables have horizontal rules and text-aligned columns (no vertical borders)
                try:
                    tabs_3line = page.find_tables(vertical_strategy="text", horizontal_strategy="lines")
                    table_objs = list(getattr(tabs_3line, "tables", []) or [])
                except Exception:
                    table_objs = []
            for t_idx, tab in enumerate(table_objs):
                try:
                    rows = tab.extract()
                except Exception:
                    continue
                if rows and len(rows) >= 2 and max(len(r) for r in rows) >= 2:
                    clean_rows = [
                        [common.collapse_whitespace(str(c or "")) for c in r]
                        for r in rows[:80]
                    ]
                    # Filter out empty rows and reject false-positive vector-diagram grids (>18 cols or >60% empty cells)
                    clean_rows = [r for r in clean_rows if any(cell for cell in r)]
                    if len(clean_rows) < 2:
                        continue
                    col_n = max(len(r) for r in clean_rows)
                    total_cells = len(clean_rows) * col_n
                    non_empty_cells = sum(1 for r in clean_rows for c in r if c)
                    if col_n > 18 or (total_cells > 0 and (non_empty_cells / total_cells) < 0.40):
                        continue
                    md_lines = []
                    header = (clean_rows[0] + [""] * col_n)[:col_n]
                    md_lines.append("| " + " | ".join(c.replace("|", "\\|") for c in header) + " |")
                    md_lines.append("|" + "|".join(["---"] * col_n) + "|")
                    for r in clean_rows[1:]:
                        padded = (r + [""] * col_n)[:col_n]
                        md_lines.append("| " + " | ".join(c.replace("|", "\\|") for c in padded) + " |")
                    detected_tables.append({
                        "table_index_on_page": t_idx + 1,
                        "bbox": [round(float(x), 1) for x in tab.bbox],
                        "row_count": len(rows),
                        "col_count": col_n,
                        "rows_preview": clean_rows[:40],
                        "markdown": "\n".join(md_lines),
                    })

        page_label = None
        try:
            lbl = page.get_label()
            if lbl and str(lbl).strip():
                page_label = str(lbl).strip()
        except Exception:
            pass

        page_area = max(1.0, pw * ph)
        raw_pages.append({
            "pdf_page": pdf_page,
            "width": round(pw, 1),
            "height": round(ph, 1),
            "pdf_page_label": page_label,
            "blocks": raw_blocks,
            "image_count": img_count,
            "image_coverage": round(min(1.0, img_area / page_area), 3),
            "detected_tables": detected_tables,
        })

    body_font_size = round(statistics.median(all_font_sizes), 2) if all_font_sizes else 10.0
    total_pages = len(raw_pages)
    repeat_threshold = max(2, int(total_pages * 0.3)) if total_pages >= 4 else 2

    ocr_pages_used = 0
    rendered_preview_pages = 0
    tesseract_bin = tools["cli_paths"].get("tesseract")
    ocr_langs = tools.get("tesseract_langs", [])
    ocr_dir = work_dir / "pages" / doc_id

    final_pages: List[Dict[str, Any]] = []
    for rp in raw_pages:
        pdf_page = rp["pdf_page"]
        ph = rp["height"]
        pw = rp["width"]
        edge_texts: List[str] = []
        body_blocks: List[Dict[str, Any]] = []

        for b in rp["blocks"]:
            bbox = b["bbox"]
            in_edge = ph > 0 and (bbox[3] <= ph * 0.095 or bbox[1] >= ph * 0.905)
            sig = _normalize_header_sig(b["text"])
            is_lone_pg = bool(
                re.match(r"^(?:page\s+|p\.?\s*|第\s*)?(\d{1,5}|[ivxlcdm]{1,6})(?:\s*(?:/|of)\s*\d+|\s*页)?$", b["text"].strip(), re.IGNORECASE)
            )
            if in_edge and (is_lone_pg or (total_pages >= 3 and edge_sig_counts[sig] >= repeat_threshold and len(b["text"]) < 140)):
                edge_texts.append(b["text"])
            else:
                body_blocks.append(b)

        ordered_blocks, layout_type = _sort_blocks_reading_order(body_blocks, pw)
        # Tag blocks lying inside detected table bounding boxes so table column headers never become section headings
        tab_bboxes = [dt["bbox"] for dt in rp["detected_tables"] if dt.get("bbox")]
        if tab_bboxes:
            for b in ordered_blocks:
                bx0, by0, bx1, by1 = b["bbox"]
                cx, cy = (bx0 + bx1) * 0.5, (by0 + by1) * 0.5
                for tx0, ty0, tx1, ty1 in tab_bboxes:
                    if (tx0 - 4 <= cx <= tx1 + 4) and (ty0 - 4 <= cy <= ty1 + 4):
                        b["inside_table_bbox"] = True
                        break

        # Fold clusters of >=3 consecutive isolated vector-figure tick/axis label fragments
        ordered_blocks = _fold_figure_label_noise(ordered_blocks)

        printed_page = _extract_printed_page_from_band(edge_texts)
        if not printed_page and rp["pdf_page_label"] and rp["pdf_page_label"] != str(pdf_page):
            printed_page = rp["pdf_page_label"]

        joined_text = "\n\n".join(b["text"] for b in ordered_blocks)
        qstats = common.detect_script_stats(joined_text)
        non_ws_len = len(re.sub(r"\s+", "", joined_text))
        is_scanned_candidate = (non_ws_len < 60) and (rp["image_coverage"] >= 0.2 or rp["image_count"] >= 1)
        is_garbled_candidate = qstats["garbled_ratio"] >= 0.05 or qstats["cid_tokens"] >= 2

        page_warnings: List[str] = []
        ocr_used = False
        ocr_conf: Optional[float] = None
        preview_image: Optional[str] = None

        # Page-level dual-backend quality arbitration: try Poppler pdftotext on garbled/low-text pages BEFORE OCR
        pdftotext_bin = tools["cli_paths"].get("pdftotext")
        if (is_garbled_candidate or non_ws_len < 80) and pdftotext_bin:
            try:
                p_pop = subprocess.run(
                    [pdftotext_bin, "-f", str(pdf_page), "-l", str(pdf_page), "-enc", "UTF-8", str(pdf_path), "-"],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
                if p_pop.returncode == 0 and p_pop.stdout:
                    pop_clean = common.clean_pdf_text(p_pop.stdout)
                    pop_stats = common.detect_script_stats(pop_clean)
                    pop_nws = len(re.sub(r"\s+", "", pop_clean))
                    better_garble = is_garbled_candidate and (pop_stats["garbled_ratio"] + 0.02 < qstats["garbled_ratio"]) and pop_nws >= max(40, int(non_ws_len * 0.7))
                    better_len = (non_ws_len < 80) and (pop_nws >= non_ws_len + 60) and (pop_stats["garbled_ratio"] < 0.05)
                    if better_garble or better_len:
                        ordered_blocks = [
                            {
                                "text": para.strip(),
                                "bbox": [0.0, 0.0, pw, ph],
                                "max_font_size": body_font_size,
                                "median_font_size": body_font_size,
                                "is_bold": False,
                                "extraction_method": "pdftotext-page-fallback",
                            }
                            for para in re.split(r"\n\s*\n+", pop_clean)
                            if para.strip()
                        ]
                        joined_text = "\n\n".join(b["text"] for b in ordered_blocks)
                        qstats = pop_stats
                        non_ws_len = pop_nws
                        is_scanned_candidate = (non_ws_len < 60) and (rp["image_coverage"] >= 0.2 or rp["image_count"] >= 1)
                        is_garbled_candidate = qstats["garbled_ratio"] >= 0.05 or qstats["cid_tokens"] >= 2
                        page_warnings.append("Dual-backend arbitration switched page to Poppler pdftotext for cleaner glyph decoding.")
            except Exception:
                pass

        if is_scanned_candidate:
            page_warnings.append(f"Low text density ({non_ws_len} chars) with image_coverage={rp['image_coverage']}; likely scanned/image page.")
        if is_garbled_candidate:
            page_warnings.append(
                f"Garbled font/encoding detected (garbled_ratio={qstats['garbled_ratio']}, cid_tokens={qstats['cid_tokens']})."
            )

        if (is_scanned_candidate or is_garbled_candidate) and (ocr_mode == "auto" or ocr_mode == "always"):
            if tesseract_bin and ocr_pages_used < max_ocr_pages:
                ocr_dir.mkdir(parents=True, exist_ok=True)
                img_path = ocr_dir / f"p{pdf_page:03d}.png"
                try:
                    pix = doc[pdf_page - 1].get_pixmap(dpi=220)
                    pix.save(str(img_path))
                    preview_image = str(img_path)
                    rendered_preview_pages += 1
                    ocr_txt, ocr_conf, lang_used = _run_tesseract_ocr(img_path, tesseract_bin, ocr_langs)
                    ocr_pages_used += 1
                    ocr_non_ws = len(re.sub(r"\s+", "", ocr_txt))
                    if ocr_non_ws > max(non_ws_len + 30, 40):
                        ocr_used = True
                        ordered_blocks = [
                            {
                                "text": para.strip(),
                                "bbox": [0.0, 0.0, pw, ph],
                                "max_font_size": body_font_size,
                                "median_font_size": body_font_size,
                                "is_bold": False,
                                "extraction_method": f"ocr({lang_used})",
                                "ocr_confidence": ocr_conf,
                            }
                            for para in re.split(r"\n\s*\n+", ocr_txt)
                            if para.strip()
                        ]
                        joined_text = "\n\n".join(b["text"] for b in ordered_blocks)
                        qstats = common.detect_script_stats(joined_text)
                        page_warnings.append(
                            f"OCR fallback applied (lang={lang_used}, mean_conf={ocr_conf}); verify critical numbers/formulas manually."
                        )
                    else:
                        page_warnings.append("OCR attempted but did not yield substantially more usable text.")
                except Exception as exc:
                    page_warnings.append(f"OCR fallback failed: {exc}")
            elif rendered_preview_pages < max_render_pages:
                # Render preview image for manual/visual inspection even if tesseract is unavailable
                ocr_dir.mkdir(parents=True, exist_ok=True)
                img_path = ocr_dir / f"p{pdf_page:03d}.png"
                try:
                    pix = doc[pdf_page - 1].get_pixmap(dpi=160)
                    pix.save(str(img_path))
                    preview_image = str(img_path)
                    rendered_preview_pages += 1
                except Exception:
                    pass

        final_pages.append({
            "pdf_page": pdf_page,
            "printed_page": printed_page,
            "layout_type": layout_type,
            "width": pw,
            "height": ph,
            "blocks": ordered_blocks,
            "running_headers_footers": edge_texts,
            "detected_tables": rp["detected_tables"],
            "image_count": rp["image_count"],
            "image_coverage": rp["image_coverage"],
            "quality": qstats,
            "ocr_used": ocr_used,
            "ocr_confidence": ocr_conf,
            "preview_image": preview_image,
            "warnings": page_warnings,
        })

    doc.close()
    return {
        "status": "ok",
        "backend": "pymupdf",
        "body_font_size": body_font_size,
        "metadata": metadata,
        "pdf_outline": pdf_outline,
        "pages": final_pages,
    }


def _extract_pdf_poppler(
    pdf_path: Path,
    work_dir: Path,
    doc_id: str,
    tools: Dict[str, Any],
    ocr_mode: str,
    max_ocr_pages: int,
) -> Dict[str, Any]:
    """Fallback PDF extraction using Poppler (pdfinfo + pdftotext -bbox-layout / pdftotext + pdftoppm + tesseract)."""
    pdfinfo_bin = tools["cli_paths"].get("pdfinfo")
    pdftotext_bin = tools["cli_paths"].get("pdftotext")
    pdftoppm_bin = tools["cli_paths"].get("pdftoppm")
    tesseract_bin = tools["cli_paths"].get("tesseract")

    metadata: Dict[str, str] = {}
    if pdfinfo_bin:
        proc = subprocess.run([pdfinfo_bin, str(pdf_path)], capture_output=True, text=True, timeout=20, check=False)
        combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
        if "Incorrect password" in combined or re.search(r"Encrypted:\s*yes", combined, re.IGNORECASE):
            if "Incorrect password" in combined:
                return {
                    "status": "encrypted_pdf",
                    "backend": "poppler",
                    "error": "PDF requires a password (detected by pdfinfo).",
                    "pages": [],
                    "pdf_outline": [],
                    "metadata": {},
                }
        for ln in (proc.stdout or "").splitlines():
            if ":" in ln:
                k, v = ln.split(":", 1)
                if v.strip():
                    metadata[k.strip()] = v.strip()

    if not pdftotext_bin:
        return {"status": "no_backend", "backend": "poppler", "error": "pdftotext not available.", "pages": [], "pdf_outline": [], "metadata": metadata}

    # Try -bbox-layout first for geometric multi-column reading order!
    raw_pages: List[Dict[str, Any]] = []
    proc_bbox = subprocess.run(
        [pdftotext_bin, "-bbox-layout", "-enc", "UTF-8", str(pdf_path), "-"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if proc_bbox.returncode == 0 and "<page" in (proc_bbox.stdout or ""):
        try:
            # Strip XHTML namespace for simple parsing
            xml_text = re.sub(r'\sxmlns="[^"]+"', "", proc_bbox.stdout, count=1)
            root = ET.fromstring(xml_text)
            for p_idx, p_el in enumerate(root.findall(".//page"), start=1):
                pw = float(p_el.attrib.get("width", "612"))
                ph = float(p_el.attrib.get("height", "792"))
                blks: List[Dict[str, Any]] = []
                for blk_el in p_el.findall(".//block"):
                    x0 = float(blk_el.attrib.get("xMin", "0"))
                    y0 = float(blk_el.attrib.get("yMin", "0"))
                    x1 = float(blk_el.attrib.get("xMax", "0"))
                    y1 = float(blk_el.attrib.get("yMax", "0"))
                    line_strs = []
                    for ln_el in blk_el.findall(".//line"):
                        words = [w.text.strip() for w in ln_el.findall(".//word") if w.text and w.text.strip()]
                        if words:
                            line_strs.append(" ".join(words))
                    txt = common.clean_pdf_text("\n".join(line_strs))
                    if txt:
                        blks.append({
                            "text": txt,
                            "bbox": [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)],
                            "max_font_size": 10.0,
                            "median_font_size": 10.0,
                            "is_bold": False,
                            "extraction_method": "pdftotext-bbox",
                        })
                ordered, layout_type = _sort_blocks_reading_order(blks, pw)
                joined = "\n\n".join(b["text"] for b in ordered)
                raw_pages.append({
                    "pdf_page": p_idx,
                    "printed_page": None,
                    "layout_type": layout_type,
                    "width": round(pw, 1),
                    "height": round(ph, 1),
                    "blocks": ordered,
                    "running_headers_footers": [],
                    "detected_tables": [],
                    "image_count": 0,
                    "image_coverage": 0.0,
                    "quality": common.detect_script_stats(joined),
                    "ocr_used": False,
                    "ocr_confidence": None,
                    "preview_image": None,
                    "warnings": [],
                })
        except Exception:
            raw_pages = []

    # Plain pdftotext fallback split by form-feed \f
    if not raw_pages:
        proc_txt = subprocess.run(
            [pdftotext_bin, "-enc", "UTF-8", str(pdf_path), "-"],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if proc_txt.returncode != 0:
            return {
                "status": "parse_failed",
                "backend": "poppler",
                "error": f"pdftotext failed: {(proc_txt.stderr or '').strip()[:300]}",
                "pages": [],
                "pdf_outline": [],
                "metadata": metadata,
            }
        page_chunks = proc_txt.stdout.split("\f")
        if page_chunks and not page_chunks[-1].strip():
            page_chunks = page_chunks[:-1]
        for p_idx, chunk in enumerate(page_chunks, start=1):
            cleaned = common.clean_pdf_text(chunk)
            paras = [p.strip() for p in re.split(r"\n\s*\n+", cleaned) if p.strip()]
            blks = [
                {
                    "text": p,
                    "bbox": [0.0, 0.0, 0.0, 0.0],
                    "max_font_size": 10.0,
                    "median_font_size": 10.0,
                    "is_bold": False,
                    "extraction_method": "pdftotext",
                }
                for p in paras
            ]
            raw_pages.append({
                "pdf_page": p_idx,
                "printed_page": None,
                "layout_type": "unknown",
                "width": 0.0,
                "height": 0.0,
                "blocks": blks,
                "running_headers_footers": [],
                "detected_tables": [],
                "image_count": 0,
                "image_coverage": 0.0,
                "quality": common.detect_script_stats(cleaned),
                "ocr_used": False,
                "ocr_confidence": None,
                "preview_image": None,
                "warnings": [],
            })

    # OCR fallback for empty/low-text pages via pdftoppm + tesseract
    ocr_used_count = 0
    if (ocr_mode in ("auto", "always")) and pdftoppm_bin and tesseract_bin:
        ocr_dir = work_dir / "pages" / doc_id
        for rp in raw_pages:
            joined = "\n\n".join(b["text"] for b in rp["blocks"])
            non_ws = len(re.sub(r"\s+", "", joined))
            if non_ws < 50 and ocr_used_count < max_ocr_pages:
                ocr_dir.mkdir(parents=True, exist_ok=True)
                prefix = ocr_dir / f"p{rp['pdf_page']:03d}"
                subprocess.run(
                    [pdftoppm_bin, "-png", "-r", "220", "-f", str(rp["pdf_page"]), "-l", str(rp["pdf_page"]), str(pdf_path), str(prefix)],
                    capture_output=True,
                    timeout=30,
                    check=False,
                )
                imgs = sorted(ocr_dir.glob(f"p{rp['pdf_page']:03d}*.png"))
                if imgs:
                    ocr_txt, ocr_conf, lang_used = _run_tesseract_ocr(imgs[0], tesseract_bin, tools.get("tesseract_langs", []))
                    ocr_used_count += 1
                    if len(re.sub(r"\s+", "", ocr_txt)) > non_ws + 30:
                        rp["blocks"] = [
                            {
                                "text": para.strip(),
                                "bbox": [0.0, 0.0, 0.0, 0.0],
                                "max_font_size": 10.0,
                                "median_font_size": 10.0,
                                "is_bold": False,
                                "extraction_method": f"ocr({lang_used})",
                                "ocr_confidence": ocr_conf,
                            }
                            for para in re.split(r"\n\s*\n+", ocr_txt)
                            if para.strip()
                        ]
                        rp["ocr_used"] = True
                        rp["ocr_confidence"] = ocr_conf
                        rp["preview_image"] = str(imgs[0])
                        rp["quality"] = common.detect_script_stats(ocr_txt)
                        rp["warnings"].append(f"OCR fallback applied via pdftoppm+tesseract (conf={ocr_conf}).")

    return {
        "status": "ok",
        "backend": "poppler",
        "body_font_size": 10.0,
        "metadata": metadata,
        "pdf_outline": [],
        "pages": raw_pages,
    }


def _extract_pdf_pypdf(pdf_path: Path) -> Dict[str, Any]:
    """Final pure-Python PDF fallback using pypdf/PyPDF2."""
    try:
        from pypdf import PdfReader  # type: ignore
    except ImportError:
        from PyPDF2 import PdfReader  # type: ignore

    reader = PdfReader(str(pdf_path))
    if reader.is_encrypted:
        try:
            res = reader.decrypt("")
            if not res:
                return {"status": "encrypted_pdf", "backend": "pypdf", "error": "Encrypted PDF.", "pages": [], "pdf_outline": [], "metadata": {}}
        except Exception:
            return {"status": "encrypted_pdf", "backend": "pypdf", "error": "Encrypted PDF.", "pages": [], "pdf_outline": [], "metadata": {}}

    pages = []
    for idx, page in enumerate(reader.pages, start=1):
        txt = common.clean_pdf_text(page.extract_text() or "")
        paras = [p.strip() for p in re.split(r"\n\s*\n+", txt) if p.strip()]
        pages.append({
            "pdf_page": idx,
            "printed_page": None,
            "layout_type": "unknown",
            "width": 0.0,
            "height": 0.0,
            "blocks": [
                {"text": p, "bbox": [0, 0, 0, 0], "max_font_size": 10.0, "median_font_size": 10.0, "is_bold": False, "extraction_method": "pypdf"}
                for p in paras
            ],
            "running_headers_footers": [],
            "detected_tables": [],
            "image_count": 0,
            "image_coverage": 0.0,
            "quality": common.detect_script_stats(txt),
            "ocr_used": False,
            "ocr_confidence": None,
            "preview_image": None,
            "warnings": [],
        })
    return {"status": "ok", "backend": "pypdf", "body_font_size": 10.0, "metadata": {}, "pdf_outline": [], "pages": pages}


class _SimpleHTMLTextExtractor(html.parser.HTMLParser):
    """Minimal stdlib HTML parser that preserves headings and paragraphs."""

    def __init__(self) -> None:
        super().__init__()
        self.blocks: List[Dict[str, Any]] = []
        self._skip_depth = 0
        self._cur_tag: Optional[str] = None
        self._buf: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript"):
            self._skip_depth += 1
            return
        if t in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "tr", "caption", "figcaption", "pre", "blockquote"):
            self._flush()
            self._cur_tag = t

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript"):
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if t == self._cur_tag:
            self._flush()
            self._cur_tag = None

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._buf.append(data)

    def _flush(self) -> None:
        txt = common.collapse_whitespace("".join(self._buf))
        self._buf = []
        if not txt:
            return
        tag = self._cur_tag or "p"
        is_heading = tag in ("h1", "h2", "h3", "h4", "h5", "h6")
        lvl = int(tag[1]) if is_heading else 0
        self.blocks.append({
            "text": txt,
            "bbox": [0, 0, 0, 0],
            "max_font_size": (16.0 - lvl) if is_heading else 10.0,
            "median_font_size": (16.0 - lvl) if is_heading else 10.0,
            "is_bold": is_heading,
            "explicit_heading_level": lvl if is_heading else None,
            "extraction_method": "html_parser",
        })


def _extract_non_pdf(path: Path, tools: Dict[str, Any]) -> Dict[str, Any]:
    """Parse Markdown, TXT, LaTeX, HTML, XML, DOCX, JSON, CSV, or Image into unified page/block format."""
    ext = path.suffix.lower()
    blocks: List[Dict[str, Any]] = []
    metadata: Dict[str, Any] = {}
    warnings: List[str] = []

    if ext in (".md", ".markdown", ".txt"):
        raw = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
        cur_para: List[str] = []

        def _flush_para() -> None:
            if cur_para:
                txt = "\n".join(cur_para).strip()
                if txt:
                    blocks.append({
                        "text": txt,
                        "bbox": [0, 0, 0, 0],
                        "max_font_size": 10.0,
                        "median_font_size": 10.0,
                        "is_bold": False,
                        "extraction_method": f"text({ext})",
                    })
                cur_para.clear()

        for ln in raw.split("\n"):
            m_hd = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", ln.strip())
            if m_hd:
                _flush_para()
                lvl = len(m_hd.group(1))
                blocks.append({
                    "text": m_hd.group(2).strip(),
                    "bbox": [0, 0, 0, 0],
                    "max_font_size": 17.0 - lvl,
                    "median_font_size": 17.0 - lvl,
                    "is_bold": True,
                    "explicit_heading_level": lvl,
                    "extraction_method": f"text({ext})",
                })
            elif not ln.strip():
                _flush_para()
            else:
                cur_para.append(ln.rstrip())
        _flush_para()

    elif ext in (".tex", ".latex"):
        raw = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
        # Remove % comments (not escaped \%)
        raw = re.sub(r"(?<!\\)%.*", "", raw)
        m_title = re.search(r"\\title\{([^}]+)\}", raw)
        if m_title:
            metadata["title"] = common.collapse_whitespace(m_title.group(1))
            blocks.append({"text": metadata["title"], "bbox": [0, 0, 0, 0], "max_font_size": 16.0, "median_font_size": 16.0, "is_bold": True, "extraction_method": "latex"})
        sec_re = re.compile(r"\\(section|subsection|subsubsection|paragraph)\*?\{([^}]+)\}")
        pos = 0
        for m in sec_re.finditer(raw):
            chunk = raw[pos:m.start()].strip()
            for para in re.split(r"\n\s*\n+", chunk):
                clean = common.collapse_whitespace(re.sub(r"\\(?:textbf|textit|emph|cite|ref|label)\{([^}]*)\}", r"\1", para))
                if clean and not clean.startswith("\\documentclass") and not clean.startswith("\\usepackage"):
                    blocks.append({"text": clean, "bbox": [0, 0, 0, 0], "max_font_size": 10.0, "median_font_size": 10.0, "is_bold": False, "extraction_method": "latex"})
            lvl_map = {"section": 1, "subsection": 2, "subsubsection": 3, "paragraph": 4}
            lvl = lvl_map[m.group(1)]
            blocks.append({
                "text": common.collapse_whitespace(m.group(2)),
                "bbox": [0, 0, 0, 0],
                "max_font_size": 16.0 - lvl,
                "median_font_size": 16.0 - lvl,
                "is_bold": True,
                "explicit_heading_level": lvl,
                "extraction_method": "latex",
            })
            pos = m.end()
        tail = raw[pos:].strip()
        for para in re.split(r"\n\s*\n+", tail):
            clean = common.collapse_whitespace(para)
            if clean:
                blocks.append({"text": clean, "bbox": [0, 0, 0, 0], "max_font_size": 10.0, "median_font_size": 10.0, "is_bold": False, "extraction_method": "latex"})

    elif ext in (".html", ".htm"):
        raw = path.read_text(encoding="utf-8", errors="replace")
        p = _SimpleHTMLTextExtractor()
        p.feed(raw)
        p._flush()
        blocks = p.blocks

    elif ext in (".xml", ".nxml"):
        raw = path.read_text(encoding="utf-8", errors="replace")
        try:
            root = ET.fromstring(raw)
            for el in root.iter():
                tag = el.tag.split("}")[-1].lower()
                if tag in ("article-title", "title", "p", "caption"):
                    txt = common.collapse_whitespace("".join(el.itertext()))
                    if not txt:
                        continue
                    is_hd = tag in ("article-title", "title")
                    blocks.append({
                        "text": txt,
                        "bbox": [0, 0, 0, 0],
                        "max_font_size": 14.0 if is_hd else 10.0,
                        "median_font_size": 14.0 if is_hd else 10.0,
                        "is_bold": is_hd,
                        "explicit_heading_level": 1 if tag == "article-title" else (2 if tag == "title" else None),
                        "extraction_method": "xml_parser",
                    })
        except Exception as exc:
            warnings.append(f"XML parse error ({exc}); fell back to plain text.")
            blocks.append({"text": common.collapse_whitespace(re.sub(r"<[^>]+>", " ", raw)), "bbox": [0, 0, 0, 0], "max_font_size": 10.0, "median_font_size": 10.0, "is_bold": False, "extraction_method": "xml_fallback"})

    elif ext == ".docx":
        try:
            with zipfile.ZipFile(path, "r") as zf:
                xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            for p_el in root.findall(".//w:p", ns):
                txt = common.collapse_whitespace("".join(t.text or "" for t in p_el.findall(".//w:t", ns)))
                if not txt:
                    continue
                style_el = p_el.find("./w:pPr/w:pStyle", ns)
                style_val = style_el.attrib.get(f"{{{ns['w']}}}val", "") if style_el is not None else ""
                m_h = re.match(r"Heading(\d)", style_val, re.IGNORECASE)
                lvl = int(m_h.group(1)) if m_h else None
                blocks.append({
                    "text": txt,
                    "bbox": [0, 0, 0, 0],
                    "max_font_size": (16.0 - lvl) if lvl else 10.0,
                    "median_font_size": (16.0 - lvl) if lvl else 10.0,
                    "is_bold": bool(lvl),
                    "explicit_heading_level": lvl,
                    "extraction_method": "docx_xml",
                })
        except Exception as exc:
            return {"status": "parse_failed", "backend": "docx_xml", "error": str(exc), "pages": [], "pdf_outline": [], "metadata": {}}

    elif ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        with path.open("r", encoding="utf-8", errors="replace", newline="") as f:
            reader = csv.reader(f, delimiter=delim)
            rows = [r for _, r in zip(range(500), reader)]
        header = " | ".join(rows[0]) if rows else ""
        for idx, row in enumerate(rows):
            blocks.append({
                "text": f"Row {idx}: " + " | ".join(row),
                "bbox": [0, 0, 0, 0],
                "max_font_size": 12.0 if idx == 0 else 10.0,
                "median_font_size": 10.0,
                "is_bold": idx == 0,
                "extraction_method": f"table({ext})",
            })
        metadata["columns"] = header

    elif ext == ".json":
        raw = path.read_text(encoding="utf-8", errors="replace")
        blocks.append({"text": raw[:50000], "bbox": [0, 0, 0, 0], "max_font_size": 10.0, "median_font_size": 10.0, "is_bold": False, "extraction_method": "json_raw"})

    elif ext in (".png", ".jpg", ".jpeg", ".tif", ".tiff"):
        tesseract_bin = tools["cli_paths"].get("tesseract")
        if tesseract_bin:
            ocr_txt, ocr_conf, lang_used = _run_tesseract_ocr(path, tesseract_bin, tools.get("tesseract_langs", []))
            for para in re.split(r"\n\s*\n+", ocr_txt):
                if para.strip():
                    blocks.append({
                        "text": para.strip(),
                        "bbox": [0, 0, 0, 0],
                        "max_font_size": 10.0,
                        "median_font_size": 10.0,
                        "is_bold": False,
                        "extraction_method": f"ocr({lang_used})",
                        "ocr_confidence": ocr_conf,
                    })
            warnings.append(f"Image parsed via OCR (lang={lang_used}, conf={ocr_conf}).")
        else:
            warnings.append("Image input provided but tesseract OCR is unavailable; requires visual/human review.")

    else:
        raw = path.read_text(encoding="utf-8", errors="replace")
        for para in re.split(r"\n\s*\n+", raw):
            if para.strip():
                blocks.append({"text": para.strip(), "bbox": [0, 0, 0, 0], "max_font_size": 10.0, "median_font_size": 10.0, "is_bold": False, "extraction_method": "plain_text"})

    joined = "\n\n".join(b["text"] for b in blocks)
    return {
        "status": "ok",
        "backend": f"non_pdf({ext})",
        "body_font_size": 10.0,
        "metadata": metadata,
        "pdf_outline": [],
        "pages": [{
            "pdf_page": 1,
            "printed_page": None,
            "layout_type": "single_column",
            "width": 0.0,
            "height": 0.0,
            "blocks": blocks,
            "running_headers_footers": [],
            "detected_tables": [],
            "image_count": 0,
            "image_coverage": 0.0,
            "quality": common.detect_script_stats(joined),
            "ocr_used": ext in (".png", ".jpg", ".jpeg", ".tif", ".tiff") and bool(blocks),
            "ocr_confidence": blocks[0].get("ocr_confidence") if blocks else None,
            "preview_image": str(path) if ext in (".png", ".jpg", ".jpeg", ".tif", ".tiff") else None,
            "warnings": warnings,
        }],
    }


def _classify_heading(
    block: Dict[str, Any],
    body_font_size: float,
    in_references: bool,
    outline_titles: set[str],
) -> Optional[Tuple[int, str, str]]:
    """Return (level, sec_num_or_tag, clean_heading) if block is a true section heading, else None."""
    txt = common.collapse_whitespace(block["text"])
    if not txt or len(txt) > 160:
        return None
    # Reject figure/table captions, URLs/emails, and arXiv/journal boilerplate stamps
    if FIGURE_CAPTION_RE.match(txt) or TABLE_CAPTION_RE.match(txt):
        return None
    if re.search(r"https?://|@.*\.", txt):
        return None
    if re.match(r"^(?:arXiv:\s*\d|doi:\s*10\.|preprint|published\s+as|under\s+review|proceedings\s+of|copyright|©)", txt, re.IGNORECASE):
        return None
    if block.get("inside_table_bbox"):
        return None

    # Explicit heading from Markdown/HTML/LaTeX/DOCX
    explicit_lvl = block.get("explicit_heading_level")
    if explicit_lvl is not None:
        m_ar = re.match(r"^(\d+(?:\.\d+){0,3})\.?\s+(.+)$", txt)
        if m_ar:
            return int(explicit_lvl), m_ar.group(1), txt
        return int(explicit_lvl), "", txt

    # After References starts, only allow Appendix/Supplementary headings (prevent citations like "1. Smith..." becoming sections!)
    low_clean = re.sub(r"[:.\s]+$", "", txt.lower())
    if in_references:
        if re.match(r"^(?:appendix|supplementary|supporting|附录|补充材料)", low_clean):
            return 1, "", txt
        return None

    # Reject normal prose sentences ending with period (except short numbered headings like "1. Introduction.")
    if (txt.endswith(".") or txt.endswith("。")) and len(txt) > 75:
        return None

    # Signal 1: Exact PDF outline match
    if common.normalize_for_match(txt) in outline_titles:
        m_ar = re.match(r"^(\d+(?:\.\d+){0,3})\.?\s+", txt)
        lvl = (m_ar.group(1).count(".") + 1) if m_ar else 1
        return lvl, (m_ar.group(1) if m_ar else ""), txt

    # Signal 2: Canonical unnumbered scientific section heading
    font_boost = (
        block.get("max_font_size", 0.0) >= body_font_size * 1.07
        or block.get("is_bold", False)
    )
    if low_clean in CANONICAL_UNNUMBERED_HEADINGS:
        # Guard against lowercase table headers like "model" or "setup" in English papers
        is_ascii_lower_first = txt[0].isascii() and txt[0].islower()
        generic_table_words = {"model", "setup", "approach", "analysis", "evaluation", "findings", "overview", "summary", "results", "methods"}
        if not is_ascii_lower_first and (low_clean not in generic_table_words or font_boost or block.get("extraction_method", "").startswith("text(")):
            return 1, "", txt

    # Signal 3: Numbered section heading patterns (checked against false positives like years/tables/equations)
    for pat, kind in NUMBERED_HEADING_PATTERNS:
        m = pat.match(txt)
        if not m:
            continue
        num_str, rest = m.group(1), m.group(2).strip()
        # Filter numeric table rows / figure values / citation years (e.g., "2024 Nature..." or "12.5 mg/L")
        if kind == "arabic":
            top_num = int(num_str.split(".")[0])
            if top_num == 0 or top_num > 30:
                continue
            # Reject if rest looks like a sentence (> 14 words or ends with sentence period and not bold/large)
            words = rest.split()
            if len(words) > 14 or (len(rest) > 90 and not font_boost):
                continue
            if rest.endswith(".") and len(words) > 5 and not font_boost:
                continue
            # Reject measurement units like "10 mg of..."
            if re.match(r"^(?:mg|kg|ml|mL|nm|um|mm|cm|km|ms|Hz|kHz|MHz|GHz|eV|keV|MeV|GeV|K|°C|%|mol|mM)\b", rest):
                continue
            lvl = min(4, num_str.count(".") + 1)
            return lvl, num_str, txt
        elif kind == "roman":
            if len(rest.split()) > 12:
                continue
            return 1, num_str, txt
        elif kind == "appendix":
            lvl = 1 if num_str.lower().startswith("appendix") else min(4, num_str.count(".") + 1)
            return lvl, num_str, txt
        elif kind == "zh":
            if len(rest) > 45:
                continue
            lvl = 1 if num_str.startswith("第") or "、" in num_str else 2
            return lvl, num_str, txt

    # Signal 4: Prominent bold/larger standalone title-case heading (non-numbered custom section)
    if (
        block.get("max_font_size", 0.0) >= body_font_size * 1.15
        and len(txt) <= 95
        and not txt.endswith((".", "。", ",", ";", "?", "!"))
        and len(txt.split()) <= 12
    ):
        return 1, "", txt

    return None


def build_document_structure(
    doc_id: str,
    source_path: Path,
    extracted: Dict[str, Any],
) -> Dict[str, Any]:
    """Assemble sections, anchor-indexed paragraphs, figures, tables, equations, and abbreviations."""
    pages = extracted.get("pages", [])
    body_font = extracted.get("body_font_size", 10.0)
    outline_titles = {common.normalize_for_match(o["title"]) for o in extracted.get("pdf_outline", [])}

    sections: List[Dict[str, Any]] = []
    paragraphs: List[Dict[str, Any]] = []
    figures: List[Dict[str, Any]] = []
    tables: List[Dict[str, Any]] = []
    equations: List[Dict[str, Any]] = []
    abbreviations: Dict[str, Dict[str, Any]] = {}

    # Start with Front Matter section S0
    current_sec: Dict[str, Any] = {
        "sec_id": "S0",
        "original_number": "",
        "heading": "Front Matter (Title / Authors / Metadata)",
        "level": 1,
        "page_start": 1 if pages else None,
        "page_end": 1 if pages else None,
        "para_start": None,
        "para_end": None,
        "para_count": 0,
        "char_count": 0,
    }
    sections.append(current_sec)

    para_idx = 0
    sec_counter = 0
    in_references = False
    detected_title = extracted.get("metadata", {}).get("title", "")

    for page in pages:
        pdf_page = page["pdf_page"]
        printed_page = page.get("printed_page")

        # Also record geometric PyMuPDF tables if present
        for dt in page.get("detected_tables", []):
            tables.append({
                "table_id": f"AutoTab_p{pdf_page}_{dt['table_index_on_page']}",
                "label": f"Detected Table (p.{pdf_page} #{dt['table_index_on_page']})",
                "pdf_page": pdf_page,
                "printed_page": printed_page,
                "sec_id": current_sec["sec_id"],
                "para_idx": None,
                "caption": "",
                "row_count": dt["row_count"],
                "col_count": dt["col_count"],
                "rows_preview": dt["rows_preview"],
                "markdown": dt.get("markdown", ""),
                "anchor": common.format_anchor(doc_id, pdf_page, current_sec["sec_id"], None, printed_page, f"AutoTab#{dt['table_index_on_page']}"),
            })

        for blk in page.get("blocks", []):
            text = blk["text"].strip()
            if not text:
                continue

            # Detect title candidate on page 1 if metadata title is empty
            if pdf_page == 1 and not detected_title and len(text) >= 12 and len(text) <= 220:
                if blk.get("max_font_size", 0.0) >= body_font * 1.25 or blk.get("explicit_heading_level") == 1:
                    detected_title = common.collapse_whitespace(text)

            # Check if block is a section heading (skip the paper's own title block on page 1)
            is_first_title_block = (
                pdf_page == 1
                and para_idx <= 4
                and detected_title
                and common.normalize_for_match(text) == common.normalize_for_match(detected_title)
                and blk.get("explicit_heading_level") != 2
            )
            heading_hit = None if is_first_title_block else _classify_heading(blk, body_font, in_references, outline_titles)

            if heading_hit is not None:
                lvl, num_tag, clean_hd = heading_hit
                sec_counter += 1
                low_hd = re.sub(r"[^a-z\u4e00-\u9fff]+", "", clean_hd.lower())
                if num_tag:
                    sec_id = f"S{num_tag}"
                elif low_hd in ("abstract", "summary", "摘要"):
                    sec_id = "S_Abstract"
                elif low_hd in ("references", "bibliography", "参考文献"):
                    sec_id = "S_References"
                else:
                    sec_id = f"S{sec_counter}"
                # Ensure unique sec_id
                existing_ids = {s["sec_id"] for s in sections}
                if sec_id in existing_ids:
                    sec_id = f"S{sec_counter}_{len(sections)}"
                current_sec = {
                    "sec_id": sec_id,
                    "original_number": num_tag,
                    "heading": clean_hd,
                    "level": lvl,
                    "page_start": pdf_page,
                    "page_end": pdf_page,
                    "para_start": None,
                    "para_end": None,
                    "para_count": 0,
                    "char_count": 0,
                }
                sections.append(current_sec)
                if re.match(r"^(?:\d+\.?\s*)?(?:references|bibliography|参考文献)\b", clean_hd.lower()):
                    in_references = True
                elif re.match(r"^(?:appendix|supplementary|附录|补充材料)", clean_hd.lower()):
                    in_references = False

            para_idx += 1
            anchor = common.format_anchor(doc_id, pdf_page, current_sec["sec_id"], para_idx, printed_page)
            para_rec = {
                "para_idx": para_idx,
                "doc_id": doc_id,
                "pdf_page": pdf_page,
                "printed_page": printed_page,
                "sec_id": current_sec["sec_id"],
                "sec_heading": current_sec["heading"],
                "is_heading": heading_hit is not None,
                "extraction_method": blk.get("extraction_method", "unknown"),
                "ocr_confidence": blk.get("ocr_confidence"),
                "bbox": blk.get("bbox"),
                "anchor": anchor,
                "text": text,
            }
            paragraphs.append(para_rec)

            # Update section bounds
            if current_sec["para_start"] is None:
                current_sec["para_start"] = para_idx
            current_sec["para_end"] = para_idx
            current_sec["page_end"] = pdf_page
            current_sec["para_count"] += 1
            current_sec["char_count"] += len(text)

            # Index Figure / Table / Equation / Abbreviation anchors
            flat = common.collapse_whitespace(text)
            m_fig = FIGURE_CAPTION_RE.match(flat)
            if m_fig:
                fid = f"Fig.{m_fig.group(1)}"
                figures.append({
                    "figure_id": fid,
                    "pdf_page": pdf_page,
                    "printed_page": printed_page,
                    "sec_id": current_sec["sec_id"],
                    "para_idx": para_idx,
                    "caption": flat[:600],
                    "anchor": common.format_anchor(doc_id, pdf_page, current_sec["sec_id"], para_idx, printed_page, fid),
                })

            m_tab = TABLE_CAPTION_RE.match(flat)
            if m_tab:
                tid = f"Tab.{m_tab.group(1)}"
                tables.append({
                    "table_id": tid,
                    "label": tid,
                    "pdf_page": pdf_page,
                    "printed_page": printed_page,
                    "sec_id": current_sec["sec_id"],
                    "para_idx": para_idx,
                    "caption": flat[:600],
                    "anchor": common.format_anchor(doc_id, pdf_page, current_sec["sec_id"], para_idx, printed_page, tid),
                })

            if len(flat) <= 320 and ("=" in flat or "∑" in flat or "∫" in flat or "\\frac" in flat or "≤" in flat or "≥" in flat):
                m_eq = EQUATION_NUM_RE.search(flat)
                if m_eq:
                    eq_num = m_eq.group(1) or m_eq.group(2)
                    eq_id = f"Eq.{eq_num}"
                    equations.append({
                        "equation_id": eq_id,
                        "pdf_page": pdf_page,
                        "printed_page": printed_page,
                        "sec_id": current_sec["sec_id"],
                        "para_idx": para_idx,
                        "text": flat[:320],
                        "anchor": common.format_anchor(doc_id, pdf_page, current_sec["sec_id"], para_idx, printed_page, eq_id),
                    })

            if not in_references:
                for m_ab in ABBREV_DEF_RE.finditer(flat):
                    raw_phrase, abbr = m_ab.group(1).strip(), m_ab.group(2).strip()
                    if len(abbr) >= 2 and abbr not in abbreviations and not abbr.isdigit() and abbr not in ("FIG", "TAB", "EQ", "PDF", "RH"):
                        full_term = _trim_abbrev_expansion(raw_phrase, abbr)
                        if full_term and len(full_term) > len(abbr):
                            abbreviations[abbr] = {
                                "abbreviation": abbr,
                                "expansion": full_term,
                                "anchor": anchor,
                                "pdf_page": pdf_page,
                                "para_idx": para_idx,
                            }

    # Drop empty S0 if S1 started at paragraph 1
    sections = [s for s in sections if s["para_count"] > 0]

    # Tag mid-sentence continuations across page/column boundaries + harvest sample-size signals for conflict screening
    sample_size_re = re.compile(
        r"(?:\b[nN]\s*=\s*(\d{1,3}(?:,\d{3})*|\d+)|\b(\d{1,3}(?:,\d{3})*|\d+)\s+(?:samples|specimens|monoliths|patients|subjects|participants|trials|instances|examples|papers|studies|documents)\b|(\d+)\s*(?:例|个样本|名患者|篇论文))",
        re.IGNORECASE,
    )
    sample_size_signals: List[Dict[str, Any]] = []
    for idx_p, p in enumerate(paragraphs):
        txt_strip = p["text"].rstrip()
        if idx_p + 1 < len(paragraphs):
            nxt = paragraphs[idx_p + 1]
            if (
                not p["is_heading"]
                and not nxt["is_heading"]
                and not p["text"].startswith("[Figure/Diagram")
                and len(txt_strip) >= 40
                and txt_strip[-1] not in ".。?!:;)）\"”"
                and (nxt["pdf_page"] != p["pdf_page"] or (p.get("bbox") and nxt.get("bbox") and nxt["bbox"][0] > p["bbox"][2] + 15))
            ):
                p["continues_next"] = True
        if p["sec_id"] != "S_References":
            for m_ss in sample_size_re.finditer(p["text"]):
                val = (m_ss.group(1) or m_ss.group(2) or m_ss.group(3) or "").replace(",", "")
                if val:
                    sample_size_signals.append({
                        "match": m_ss.group(0),
                        "value": val,
                        "sec_id": p["sec_id"],
                        "anchor": p["anchor"],
                    })

    # Compute document-level quality diagnostics
    all_text = "\n".join(p["text"] for p in paragraphs)
    doc_stats = common.detect_script_stats(all_text)
    layout_counts = Counter(p["layout_type"] for p in pages)
    ocr_pages = [p["pdf_page"] for p in pages if p.get("ocr_used")]
    warn_pages = [{"pdf_page": p["pdf_page"], "warnings": p["warnings"]} for p in pages if p.get("warnings")]
    printed_diff_pages = [
        {"pdf_page": p["pdf_page"], "printed_page": p["printed_page"]}
        for p in pages
        if p.get("printed_page") and str(p["printed_page"]) != str(p["pdf_page"])
    ]

    return {
        "doc_id": doc_id,
        "source_path": str(source_path.resolve()),
        "source_name": source_path.name,
        "status": extracted.get("status", "ok"),
        "error": extracted.get("error"),
        "backend": extracted.get("backend"),
        "detected_title": detected_title or (paragraphs[0]["text"][:160] if paragraphs else ""),
        "metadata": extracted.get("metadata", {}),
        "total_pages": len(pages),
        "total_paragraphs": len(paragraphs),
        "total_chars": len(all_text),
        "language_stats": doc_stats,
        "layout_summary": dict(layout_counts),
        "dual_page_numbering_detected": len(printed_diff_pages) > 0,
        "dual_page_samples": printed_diff_pages[:5],
        "ocr_pages": ocr_pages,
        "page_warnings": warn_pages,
        "pdf_outline": extracted.get("pdf_outline", []),
        "sections": sections,
        "figures": figures,
        "tables": tables,
        "equations": equations,
        "detected_abbreviations": list(abbreviations.values()),
        "sample_size_signals": sample_size_signals[:60],
        "pages": [
            {
                "pdf_page": p["pdf_page"],
                "printed_page": p["printed_page"],
                "layout_type": p["layout_type"],
                "ocr_used": p["ocr_used"],
                "ocr_confidence": p["ocr_confidence"],
                "preview_image": p["preview_image"],
                "quality": p["quality"],
                "running_headers_footers": p["running_headers_footers"],
                "warnings": p["warnings"],
            }
            for p in pages
        ],
        "paragraphs": paragraphs,
    }


def write_section_chunks(doc_entry: Dict[str, Any], chunks_root: Path) -> List[Dict[str, Any]]:
    """Write anchor-tagged section chunk text files so the Agent reads clean text with exact anchors."""
    doc_dir = chunks_root / doc_entry["doc_id"]
    doc_dir.mkdir(parents=True, exist_ok=True)
    paras_by_sec: Dict[str, List[Dict[str, Any]]] = {}
    for p in doc_entry["paragraphs"]:
        paras_by_sec.setdefault(p["sec_id"], []).append(p)

    section_files: List[Dict[str, Any]] = []
    for idx, sec in enumerate(doc_entry["sections"]):
        safe_slug = re.sub(r"[^A-Za-z0-9_\-\u4e00-\u9fff]+", "_", sec["heading"]).strip("_")[:36] or sec["sec_id"]
        fname = f"{idx:02d}_{sec['sec_id']}_{safe_slug}.txt"
        fpath = doc_dir / fname
        lines = [
            f"# {sec['sec_id']} | {sec['heading']}",
            f"# doc={doc_entry['doc_id']} | pages={sec['page_start']}-{sec['page_end']} | paras={sec['para_start']}-{sec['para_end']}",
            "",
        ]
        for p in paras_by_sec.get(sec["sec_id"], []):
            ocr_tag = f" [OCR conf={p['ocr_confidence']}]" if p.get("ocr_confidence") is not None else ""
            lines.append(f"{p['anchor']}{ocr_tag}")
            lines.append(p["text"])
            lines.append("")
        fpath.write_text("\n".join(lines), encoding="utf-8")
        section_files.append({
            "sec_id": sec["sec_id"],
            "heading": sec["heading"],
            "level": sec["level"],
            "page_start": sec["page_start"],
            "page_end": sec["page_end"],
            "para_start": sec["para_start"],
            "para_end": sec["para_end"],
            "char_count": sec["char_count"],
            "chunk_file": str(fpath.resolve()),
        })
    return section_files


def check_label_vs_content(declared_labels: Dict[str, Any], docs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Flag potential mismatches between case.json metadata labels and actual document content."""
    alerts: List[Dict[str, Any]] = []
    if not declared_labels or not docs:
        return alerts
    combined_front = " ".join(
        (d.get("detected_title", "") + " " + " ".join(p["text"] for p in d.get("paragraphs", [])[:15]))
        for d in docs
    ).lower()

    for key, val in declared_labels.items():
        if not isinstance(val, str) or len(val.strip()) < 4:
            continue
        if any(k in key.lower() for k in ("title", "topic", "domain", "discipline", "field")):
            tokens = [t for t in re.findall(r"[a-z]{4,}|[\u4e00-\u9fff]{2,}", val.lower()) if t not in {"paper", "study", "analysis", "research", "science", "reading", "notes"}]
            if tokens:
                hits = sum(1 for t in tokens if t in combined_front)
                if hits == 0:
                    alerts.append({
                        "label_key": key,
                        "declared_value": val,
                        "severity": "warning",
                        "message": f"Declared label '{key}={val}' has 0 token matches in actual paper front matter. Verify actual file content and NEVER fabricate content from labels.",
                    })
    return alerts


def parse_single_file(
    path: Path,
    doc_id: str,
    work_dir: Path,
    tools: Dict[str, Any],
    ocr_mode: str,
    max_ocr_pages: int,
    max_render_pages: int,
) -> Dict[str, Any]:
    """Dispatch single file to the best available extraction backend."""
    if not path.exists():
        return {
            "doc_id": doc_id,
            "source_path": str(path),
            "source_name": path.name,
            "status": "missing_file",
            "error": f"File does not exist: {path}",
            "total_pages": 0,
            "total_paragraphs": 0,
            "total_chars": 0,
            "sections": [],
            "figures": [],
            "tables": [],
            "equations": [],
            "detected_abbreviations": [],
            "pages": [],
            "paragraphs": [],
        }

    if path.stat().st_size == 0:
        return {
            "doc_id": doc_id,
            "source_path": str(path.resolve()),
            "source_name": path.name,
            "status": "empty_file",
            "error": "File is 0 bytes.",
            "total_pages": 0,
            "total_paragraphs": 0,
            "total_chars": 0,
            "sections": [],
            "figures": [],
            "tables": [],
            "equations": [],
            "detected_abbreviations": [],
            "pages": [],
            "paragraphs": [],
        }

    ext = path.suffix.lower()
    if ext == ".pdf":
        extracted: Optional[Dict[str, Any]] = None
        if tools["python_modules"].get("pymupdf") or tools["python_modules"].get("fitz"):
            try:
                extracted = _extract_pdf_pymupdf(path, work_dir, doc_id, tools, ocr_mode, max_ocr_pages, max_render_pages)
            except Exception as exc:
                extracted = {"status": "parse_failed", "backend": "pymupdf", "error": str(exc), "pages": [], "pdf_outline": [], "metadata": {}}
        if (extracted is None or (extracted["status"] == "parse_failed" and extracted["status"] != "encrypted_pdf")) and tools["cli_tools"].get("pdftotext"):
            extracted = _extract_pdf_poppler(path, work_dir, doc_id, tools, ocr_mode, max_ocr_pages)
        if (extracted is None or extracted["status"] in ("parse_failed", "no_backend")) and (tools["python_modules"].get("pypdf") or tools["python_modules"].get("PyPDF2")):
            try:
                extracted = _extract_pdf_pypdf(path)
            except Exception as exc:
                extracted = {"status": "parse_failed", "backend": "pypdf", "error": str(exc), "pages": [], "pdf_outline": [], "metadata": {}}
        if extracted is None:
            extracted = {"status": "no_backend", "backend": "none", "error": "No PDF extraction backend (pymupdf/pdftotext/pypdf) available.", "pages": [], "pdf_outline": [], "metadata": {}}
    else:
        extracted = _extract_non_pdf(path, tools)

    return build_document_structure(doc_id, path, extracted)


def main() -> int:
    parser = argparse.ArgumentParser(description="Parse and index scientific materials into anchor-tagged sections.")
    parser.add_argument("--input-dir", default="/input", help="Input directory (default: /input)")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory (default: /app/work)")
    parser.add_argument("--files", nargs="*", default=None, help="Explicit list of source files (overrides case_plan.json)")
    parser.add_argument("--ocr", choices=["auto", "always", "never"], default="auto", help="OCR policy for scanned/garbled PDF pages")
    parser.add_argument("--max-ocr-pages", type=int, default=25, help="Max PDF pages to OCR per document (budget guard)")
    parser.add_argument("--max-render-pages", type=int, default=8, help="Max preview PNG pages to render when OCR unavailable")
    args = parser.parse_args()

    work_dir = Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    chunks_root = work_dir / "chunks"
    tools = common.probe_runtime_tools()

    # Load case_plan.json if available
    plan_path = work_dir / "case_plan.json"
    plan = common.load_json(plan_path) if plan_path.exists() else {}
    declared_labels = plan.get("declared_labels", {})

    source_paths: List[Path] = []
    if args.files:
        source_paths = [Path(f) for f in args.files]
    elif plan.get("inventory", {}).get("source_materials"):
        source_paths = [Path(m["path"]) for m in plan["inventory"]["source_materials"]]
    else:
        input_dir = Path(args.input_dir)
        if input_dir.exists():
            for p in sorted(input_dir.rglob("*")):
                if p.is_file() and p.name not in ("case.json", "task.md", "instruction.md"):
                    source_paths.append(p)

    docs: List[Dict[str, Any]] = []
    section_map_docs: List[Dict[str, Any]] = []
    used_ids: set[str] = set()

    for idx, sp in enumerate(source_paths, start=1):
        base_id = common.make_doc_id(sp, idx)
        doc_id = base_id
        suffix = 2
        while doc_id in used_ids:
            doc_id = f"{base_id}_{suffix}"
            suffix += 1
        used_ids.add(doc_id)

        entry = parse_single_file(sp, doc_id, work_dir, tools, args.ocr, args.max_ocr_pages, args.max_render_pages)
        sec_files = write_section_chunks(entry, chunks_root)
        docs.append(entry)
        section_map_docs.append({
            "doc_id": doc_id,
            "source_name": entry["source_name"],
            "status": entry["status"],
            "error": entry.get("error"),
            "backend": entry.get("backend"),
            "detected_title": entry.get("detected_title", ""),
            "total_pages": entry["total_pages"],
            "total_paragraphs": entry["total_paragraphs"],
            "total_chars": entry["total_chars"],
            "primary_language": entry.get("language_stats", {}).get("primary_language", "unknown"),
            "layout_summary": entry.get("layout_summary", {}),
            "dual_page_numbering_detected": entry.get("dual_page_numbering_detected", False),
            "ocr_pages": entry.get("ocr_pages", []),
            "figures_count": len(entry["figures"]),
            "tables_count": len(entry["tables"]),
            "equations_count": len(entry["equations"]),
            "abbreviations_count": len(entry["detected_abbreviations"]),
            "page_warnings_count": len(entry.get("page_warnings", [])),
            "sections": sec_files,
        })

    label_alerts = check_label_vs_content(declared_labels, docs)

    doc_index = {
        "schema_version": "doc-index/v1",
        "case_id": plan.get("case_id", "unknown_case"),
        "documents": docs,
        "label_mismatch_alerts": label_alerts,
    }
    section_map = {
        "schema_version": "section-map/v1",
        "case_id": plan.get("case_id", "unknown_case"),
        "documents": section_map_docs,
        "label_mismatch_alerts": label_alerts,
    }

    index_path = work_dir / "doc_index.json"
    map_path = work_dir / "section_map.json"
    common.save_json(index_path, doc_index)
    common.save_json(map_path, section_map)

    print(f"[parse_and_index] Indexed {len(docs)} document(s) -> {index_path}")
    print(f"  section_map -> {map_path}")
    for sm in section_map_docs:
        print(
            f"  * [{sm['doc_id']}] {sm['source_name']} | status={sm['status']} | backend={sm['backend']} "
            f"| pages={sm['total_pages']} | paras={sm['total_paragraphs']} | chars={sm['total_chars']} "
            f"| lang={sm['primary_language']} | layout={sm['layout_summary']}"
        )
        if sm["error"]:
            print(f"      ERROR: {sm['error']}")
        if sm["dual_page_numbering_detected"]:
            print("      NOTE: Dual page numbering detected (pdf_page != printed_page). Always cite pdf_page and note printed_page!")
        if sm["ocr_pages"]:
            print(f"      NOTE: OCR fallback used on pages {sm['ocr_pages']}. Verify numbers/formulas carefully.")
        if sm["page_warnings_count"]:
            print(f"      WARNINGS: {sm['page_warnings_count']} page(s) have quality warnings (inspect doc_index.json).")
        print(f"      Elements: {sm['figures_count']} figures, {sm['tables_count']} tables, {sm['equations_count']} equations, {sm['abbreviations_count']} abbreviations")
        for sec in sm["sections"]:
            print(f"        - {sec['sec_id']} (p.{sec['page_start']}-{sec['page_end']}, {sec['char_count']} chars): {sec['heading']} -> {sec['chunk_file']}")
    if label_alerts:
        print("  LABEL MISMATCH ALERTS:")
        for al in label_alerts:
            print(f"    ! {al['message']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

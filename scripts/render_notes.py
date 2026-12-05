#!/usr/bin/env python3
"""Stage 6 (v5.0): Cryptographically-bound, zero-truncation, bilingual & contract-aware renderer.

Converts result.json (+ optional doc_index.json, case_plan.json, and verification_report.json)
into publication-grade reusable Markdown, horizontal Paper Card CSV, and searchable JSONL.

Key guarantees:
  - Cryptographic report binding (R4): verifies exact case_id + result_sha256 before writing
    verified metrics into YAML frontmatter; rejects stale/mismatched reports cleanly.
  - Zero-truncation high-density Markdown (v4.1): renders full untruncated findings (including
    quantitative evidence, preconditions, validity_boundary, and verbatim quotes), bilingual
    headings matching target_output_language, dynamic custom/cross-paper sections, and a
    retrievable source anchor/abbreviation index + independent re-verification block.
  - Contract-aware honesty (R6): omits uncontracted boilerplate tables on strict custom schemas
    with a concise single-line disclosure ('not requested by output_contract') instead of
    cluttering the document with empty placeholder rows.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402


def _first_present(d: Dict[str, Any], keys: List[str], default: Any = None) -> Any:
    for k in keys:
        if k in d and d[k] not in (None, "", [], {}):
            return d[k]
    return default


def _escape_md_cell(val: Any, max_len: Optional[int] = 400) -> str:
    if val is None:
        return "—"
    if isinstance(val, list):
        if all(isinstance(x, (str, int, float, bool)) for x in val):
            txt = "; ".join(str(x) for x in val)
        else:
            txt = json.dumps(val, ensure_ascii=False)
    elif isinstance(val, dict):
        if "summary" in val and isinstance(val["summary"], str):
            txt = val["summary"]
        else:
            txt = json.dumps(val, ensure_ascii=False)
    else:
        txt = str(val)
    txt = common.collapse_whitespace(txt).replace("|", "\\|")
    if max_len is not None and len(txt) > max_len:
        txt = txt[: max_len - 1] + "…"
    return txt or "—"


def _flatten_prose(val: Any) -> str:
    """Format arbitrary JSON value cleanly as untruncated prose."""
    if val is None:
        return "—"
    if isinstance(val, str):
        return val.strip() or "—"
    if isinstance(val, (int, float, bool)):
        return str(val)
    if isinstance(val, list):
        if not val:
            return "—"
        if all(isinstance(x, (str, int, float, bool)) for x in val):
            return "; ".join(str(x).strip() for x in val if str(x).strip()) or "—"
        return "; ".join(_flatten_prose(x) for x in val)
    if isinstance(val, dict):
        for k in ("summary", "description", "statement", "text", "value"):
            if isinstance(val.get(k), str) and val[k].strip():
                return val[k].strip()
        return json.dumps(val, ensure_ascii=False)
    return str(val)


def _format_evidence_ref(ev: Any, max_items: Optional[int] = 6) -> str:
    if not ev:
        return "—"
    if isinstance(ev, str):
        return ev
    if isinstance(ev, list):
        subset = ev if max_items is None else ev[:max_items]
        parts = [_format_evidence_ref(x, max_items=None) for x in subset]
        joined = "; ".join(p for p in parts if p and p != "—")
        if max_items is not None and len(ev) > max_items:
            joined += f" (+{len(ev) - max_items} more)"
        return joined or "—"
    if isinstance(ev, dict):
        if isinstance(ev.get("anchor"), str) and ev["anchor"].strip():
            return ev["anchor"].strip()
        did = ev.get("doc_id") or ev.get("source_doc") or "doc"
        pg = ev.get("pdf_page") or ev.get("page")
        pp = ev.get("printed_page")
        sec = ev.get("sec_id") or ev.get("section")
        pi = ev.get("para_idx") or ev.get("paragraph")
        el = ev.get("element_ref")
        return common.format_anchor(
            str(did),
            pg if isinstance(pg, int) else None,
            str(sec) if sec else None,
            pi if isinstance(pi, int) else None,
            str(pp) if pp else None,
            str(el) if el else None,
        )
    return str(ev)


def _extract_anchor_quote_pairs(item: Dict[str, Any]) -> List[Tuple[str, str]]:
    """Extract all (anchor_str, verbatim_quote) pairs from an item without dropping quotes."""
    pairs: List[Tuple[str, str]] = []
    seen: Set[Tuple[str, str]] = set()

    def _add(anc_s: str, q_s: str) -> None:
        a = anc_s.strip() if anc_s else ""
        q = q_s.strip() if q_s else ""
        if not a and not q:
            return
        key = (a, q)
        if key not in seen:
            seen.add(key)
            pairs.append(key)

    direct_q = _first_present(item, ["verbatim_quote", "quote", "evidence_quote", "source_quote"], "")
    if isinstance(direct_q, str) and direct_q.strip():
        _add(_format_evidence_ref(item), direct_q)

    for holder in ("anchors", "evidence", "sources", "source", "anchor"):
        val = item.get(holder)
        if isinstance(val, dict):
            q = _first_present(val, ["verbatim_quote", "quote", "evidence_quote", "source_quote"], "")
            _add(_format_evidence_ref(val), q if isinstance(q, str) else "")
        elif isinstance(val, list):
            for el in val:
                if isinstance(el, dict):
                    q = _first_present(el, ["verbatim_quote", "quote", "evidence_quote", "source_quote"], "")
                    _add(_format_evidence_ref(el), q if isinstance(q, str) else "")
                elif isinstance(el, str) and el.strip():
                    _add(el, "")
        elif isinstance(val, str) and val.strip():
            _add(val, "")
    return pairs


def _extract_quote(item: Dict[str, Any]) -> str:
    pairs = _extract_anchor_quote_pairs(item)
    for _, q in pairs:
        if q:
            return q
    return ""


def _validate_report_binding(
    ver_report: Optional[Dict[str, Any]],
    case_id: str,
    result_sha256: str,
) -> Tuple[Optional[Dict[str, Any]], str]:
    """Return (valid_report_or_None, status_label) enforcing exact case_id + result_sha256 binding."""
    if not ver_report:
        return None, "unverified_draft"
    rep_cid = str(ver_report.get("case_id", ""))
    rep_sha = str(ver_report.get("result_sha256", ""))
    if not rep_sha or rep_sha != result_sha256 or (rep_cid and rep_cid != case_id):
        return None, f"stale_report_rejected(report_sha={rep_sha[:12] or 'missing'}, result_sha={result_sha256[:12]})"
    return ver_report, ("verified" if ver_report.get("passed") else "verification_failed")


def _missing_field_label(field_keys: List[str], contract_keys: Optional[Set[str]]) -> str:
    """R6: Never label a field 'not_reported' (in paper) if a custom contract simply didn't request that key."""
    if contract_keys is not None and not any(k in contract_keys for k in field_keys):
        return "— (not requested by output_contract)"
    return "not_reported"


def _fmt_metric_fm(val: Any) -> str:
    if val is None:
        return "N/A"
    return str(val)


def _extract_contract_keys(case_plan: Optional[Dict[str, Any]]) -> Optional[Set[str]]:
    """Return allowed key set ONLY when output_contract explicitly defines a custom/strict schema."""
    if not case_plan or not isinstance(case_plan.get("output_contract"), dict):
        return None
    oc = case_plan["output_contract"]
    raw_c = oc.get("raw_contract") if isinstance(oc.get("raw_contract"), dict) else oc
    rs = None
    for nk in ("result_json", "result_schema", "schema", "json_schema", "result"):
        if isinstance(raw_c.get(nk), dict) and ("properties" in raw_c[nk] or "required" in raw_c[nk]):
            rs = raw_c[nk]
            break
    if rs is None and ("properties" in raw_c or "required" in raw_c):
        rs = raw_c
    strict_ap = bool(oc.get("strict_additional_properties")) or bool(isinstance(rs, dict) and rs.get("additionalProperties") is False)
    req_list = list(oc.get("required_fields") or [])
    if isinstance(rs, dict) and isinstance(rs.get("required"), list):
        req_list.extend(rs["required"])
    keys = set(req_list) | set(oc.get("optional_fields") or []) | set((oc.get("field_types") or {}).keys())
    if isinstance(rs, dict) and isinstance(rs.get("properties"), dict):
        keys |= set(rs["properties"].keys())
    if strict_ap or (keys and "paper_card" not in keys):
        return keys
    return None


def _render_generic_value_md(val: Any, indent: int = 0) -> List[str]:
    """Render arbitrary custom JSON subtrees cleanly as readable Markdown without truncating content."""
    pad = "  " * indent
    out: List[str] = []
    if val is None or val == "" or val == [] or val == {}:
        return out
    if isinstance(val, (str, int, float, bool)):
        out.append(f"{pad}- {val}" if indent > 0 else str(val))
        return out
    if isinstance(val, list):
        for item in val:
            if isinstance(item, dict):
                title_k = _first_present(item, ["dimension", "aspect", "topic", "name", "title", "id", "metric", "equation", "label"])
                if title_k:
                    out.append(f"{pad}- **{title_k}**")
                    for k, v in item.items():
                        if v in (None, "", [], {}) or v == title_k:
                            continue
                        if k in ("anchors", "evidence", "anchor"):
                            out.append(f"{pad}  - `{k}`: `{_format_evidence_ref(v)}`")
                        elif isinstance(v, (dict, list)):
                            out.append(f"{pad}  - **{k}:**")
                            out.extend(_render_generic_value_md(v, indent + 2))
                        else:
                            out.append(f"{pad}  - **{k}:** {v}")
                else:
                    parts = [f"**{k}**: {_flatten_prose(v)}" for k, v in item.items() if v not in (None, "", [], {})]
                    if parts:
                        out.append(f"{pad}- " + " | ".join(parts))
            else:
                out.append(f"{pad}- {item}")
        return out
    if isinstance(val, dict):
        for k, v in val.items():
            if v in (None, "", [], {}):
                continue
            if k in ("anchors", "evidence", "anchor"):
                out.append(f"{pad}- **{k}:** `{_format_evidence_ref(v)}`")
            elif isinstance(v, (dict, list)):
                out.append(f"{pad}- **{k}:**")
                out.extend(_render_generic_value_md(v, indent + 1))
            else:
                out.append(f"{pad}- **{k}:** {v}")
        return out
    return [f"{pad}{val}"]


def render_markdown(
    result: Dict[str, Any],
    result_sha256: str,
    doc_index: Optional[Dict[str, Any]] = None,
    ver_report: Optional[Dict[str, Any]] = None,
    case_plan: Optional[Dict[str, Any]] = None,
    custom_md: Optional[str] = None,
) -> str:
    """Render publication-grade, zero-truncation, cryptographically-bound Markdown notes."""
    case_id = str(result.get("case_id", "unknown_case"))
    status = str(result.get("status", "unknown"))
    status_reason = str(result.get("status_reason") or "").strip()
    card = result.get("paper_card") if isinstance(result.get("paper_card"), dict) else {}
    meta = result.get("metadata") if isinstance(result.get("metadata"), dict) else {}
    docs_list = (doc_index or {}).get("documents", []) if doc_index else []
    doc0 = docs_list[0] if docs_list else {}

    contract_keys = _extract_contract_keys(case_plan)
    bound_report, ver_status = _validate_report_binding(ver_report, case_id, result_sha256)
    vm = (bound_report or {}).get("summary_metrics", {})

    lang = str(
        result.get("output_language")
        or (case_plan or {}).get("target_output_language")
        or "zh"
    ).lower()
    is_zh = lang.startswith("zh")

    def _lbl(zh_s: str, en_s: str) -> str:
        return zh_s if is_zh else en_s

    title = (
        _first_present(card, ["title", "paper_title"])
        or _first_present(meta, ["title", "paper_title"])
        or _first_present(result, ["actual_paper_title", "title", "paper_title"])
        or doc0.get("detected_title")
        or f"Structured Reading Notes ({case_id})"
    )
    authors = (
        _first_present(card, ["authors"])
        or _first_present(meta, ["authors"])
        or _first_present(result, ["authors"])
        or _missing_field_label(["authors", "paper_card"], contract_keys)
    )
    year = (
        _first_present(card, ["year", "publication_year"])
        or _first_present(meta, ["year"])
        or _first_present(result, ["year"])
        or _missing_field_label(["year", "paper_card"], contract_keys)
    )
    venue = (
        _first_present(card, ["venue", "journal"])
        or _first_present(meta, ["venue"])
        or _first_present(result, ["venue"])
        or _missing_field_label(["venue", "paper_card"], contract_keys)
    )

    anc_fm = _fmt_metric_fm(vm.get("anchor_valid_rate")) if bound_report else "unverified"
    q_fm = _fmt_metric_fm(vm.get("quote_verified_rate")) if bound_report else "unverified"

    # Build clean header metadata line (omit ugly not-requested placeholders from the visible quote bar)
    meta_chips = [
        f"**Case ID:** `{case_id}`",
        f"**Status:** `{status}`",
        f"**Verification:** `{ver_status}`",
    ]
    if "not requested" not in str(authors):
        meta_chips.append(f"**{_lbl('作者', 'Authors')}:** {_escape_md_cell(authors, 200)}")
    if "not requested" not in str(year) or "not requested" not in str(venue):
        y_show = year if "not requested" not in str(year) else "—"
        v_show = venue if "not requested" not in str(venue) else "—"
        meta_chips.append(f"**{_lbl('年份 / 出处', 'Year / Venue')}:** {y_show} / {v_show}")

    lines: List[str] = [
        "---",
        f"case_id: {json.dumps(case_id, ensure_ascii=False)}",
        f"result_sha256: {json.dumps(result_sha256, ensure_ascii=False)}",
        f"title: {json.dumps(str(title), ensure_ascii=False)}",
        f"status: {json.dumps(status, ensure_ascii=False)}",
        f"verification_status: {json.dumps(ver_status, ensure_ascii=False)}",
        f"year: {json.dumps(str(year), ensure_ascii=False)}",
        f"venue: {json.dumps(str(venue), ensure_ascii=False)}",
        f"anchor_valid_rate: {anc_fm}",
        f"quote_verified_rate: {q_fm}",
        "---",
        "",
        f"# {title}",
        "",
        "> " + " | ".join(meta_chips),
        "",
    ]

    if status_reason:
        lines.append(f"> **{_lbl('状态说明', 'Status Note')}:** {status_reason}")
        lines.append("")

    # Prominent Label-Mismatch Alert Banner if detected in result or doc_index
    idx_alerts = (doc_index or {}).get("label_mismatch_alerts", []) if doc_index else []
    if result.get("label_mismatch_detected") is True or idx_alerts:
        lines.append(
            f"> **⚠️ {_lbl('标签与实文件不一致警示（LABEL MISMATCH ALERT）', 'LABEL MISMATCH ALERT')}:** "
            + _lbl(
                "输入元数据标签与实际源文件内容不符，本笔记 100% 严格依据实际输入文本编写，拒绝按错误标签脑补。",
                "Declared metadata labels disagree with actual source document content; these notes are grounded 100% in actual file text.",
            )
        )
        for al in idx_alerts:
            lines.append(f"> - `{al.get('label_key')}={al.get('declared_value')}`: {al.get('message')}")
        lines.append("")

    sec_no = 0

    def _next_h2(zh_title: str, en_title: str) -> str:
        nonlocal sec_no
        sec_no += 1
        return f"## {sec_no}. {_lbl(zh_title, en_title)}"

    # Section: Executive Summary
    exec_sum = _first_present(result, ["executive_summary", "summary", "abstract_summary", "answer"])
    if isinstance(exec_sum, str) and exec_sum.strip():
        lines.extend([_next_h2("核心摘要（Executive Summary）", "Executive Summary"), "", exec_sum.strip(), ""])

    # Section: Multi-Paper Comparison Matrix + Individual Untruncated Cards (NO duplicate H2 numbering!)
    multi_cards = _first_present(result, ["paper_cards", "papers", "documents_summary"], [])
    has_multi_cards = isinstance(multi_cards, list) and len(multi_cards) >= 2 and all(isinstance(x, dict) for x in multi_cards)
    if has_multi_cards:
        lines.extend([
            _next_h2("多篇论文横向对比矩阵（Multi-Paper Comparison Matrix）", "Multi-Paper Comparison Matrix (Comparable Fields)"),
            "",
            _lbl(
                "| 论文 | 研究问题 | 数据与材料 | 方法与前置条件 | 核心发现 | 局限与边界 |",
                "| Paper / Doc | Research Question | Data & Materials | Method & Preconditions | Key Findings | Limitations |",
            ),
            "|---|---|---|---|---|---|",
        ])
        for mc in multi_cards:
            p_title = _first_present(mc, ["title", "doc_id", "paper_id", "name"], "Paper")
            rq = _first_present(mc, ["research_question", "research_problem"], _missing_field_label(["research_question"], contract_keys))
            dm = _first_present(mc, ["data_and_materials", "datasets", "data"], _missing_field_label(["data_and_materials"], contract_keys))
            mt = _first_present(mc, ["method_and_conditions", "methodology", "methods"], _missing_field_label(["method_and_conditions"], contract_keys))
            kf = _first_present(mc, ["key_findings_summary", "key_findings", "main_findings"], _missing_field_label(["key_findings_summary"], contract_keys))
            lm = _first_present(mc, ["limitations_and_boundaries", "limitations"], _missing_field_label(["limitations_and_boundaries"], contract_keys))
            lines.append(
                f"| **{_escape_md_cell(p_title, 110)}** | {_escape_md_cell(rq, 260)} | {_escape_md_cell(dm, 240)} | "
                f"{_escape_md_cell(mt, 260)} | {_escape_md_cell(kf, 300)} | {_escape_md_cell(lm, 240)} |"
            )
        lines.append("")
        # Full untruncated per-paper cards right underneath so zero details are clipped!
        for idx_p, mc in enumerate(multi_cards, start=1):
            p_title = _first_present(mc, ["title", "doc_id", "paper_id", "name"], f"Paper {idx_p}")
            p_auth = _first_present(mc, ["authors"], "")
            p_yr = _first_present(mc, ["year", "publication_year"], "")
            p_vn = _first_present(mc, ["venue", "journal"], "")
            lines.append(f"### {sec_no}.{idx_p} {p_title}")
            meta_p = [x for x in [f"**{_lbl('作者', 'Authors')}:** {_flatten_prose(p_auth)}" if p_auth else "", f"**{_lbl('年份', 'Year')}:** {p_yr}" if p_yr else "", f"**{_lbl('出处', 'Venue')}:** {p_vn}" if p_vn else ""] if x]
            if meta_p:
                lines.append(" | ".join(meta_p))
            lines.append("")
            for lbl_zh, lbl_en, keys in [
                ("研究问题", "Research Question", ["research_question", "research_problem", "problem_statement"]),
                ("数据与材料", "Data & Materials", ["data_and_materials", "datasets", "data", "materials"]),
                ("方法与实验条件", "Method & Preconditions", ["method_and_conditions", "methodology", "methods", "method"]),
                ("核心发现摘要", "Key Findings Summary", ["key_findings_summary", "main_findings", "findings_summary"]),
                ("核心结论", "Conclusions", ["conclusions", "conclusion"]),
                ("局限性与适用边界", "Limitations & Validity Boundaries", ["limitations_and_boundaries", "limitations"]),
            ]:
                val = _first_present(mc, keys)
                if val is None:
                    continue
                if isinstance(val, dict):
                    txt = _flatten_prose(val)
                    anc = _format_evidence_ref(_first_present(val, ["anchors", "evidence", "anchor", "source"]))
                    vm_s = val.get("verification_mode") or val.get("epistemic_status") or ""
                    tail = f" (`{anc}`{f', {vm_s}' if vm_s else ''})" if anc != "—" else (f" (`{vm_s}`)" if vm_s else "")
                    lines.append(f"- **{_lbl(lbl_zh, lbl_en)}:** {txt}{tail}")
                else:
                    lines.append(f"- **{_lbl(lbl_zh, lbl_en)}:** {_flatten_prose(val)}")
            lines.append("")

    # Section: Single-Paper Card (skip if multi_cards already rendered AND no distinct top-level paper_card;
    # on strict custom contracts where none of the 6 card keys exist, emit concise 1-line honesty note instead of empty rows!)
    card_src = card if card else result
    card_rows = [
        ("研究问题与核心假设", "Research Question & Hypotheses", ["research_question", "research_problem", "problem_statement", "core_problem"]),
        ("数据与实验材料", "Data & Materials", ["data_and_materials", "datasets", "data", "materials", "datasets_and_materials"]),
        ("方法设计与前置条件", "Method & Preconditions", ["method_and_conditions", "methodology", "methods", "method"]),
        ("核心发现（条件绑定）", "Key Findings (Condition-Bound)", ["key_findings_summary", "main_findings", "findings_summary"]),
        ("核心结论", "Core Conclusions", ["conclusions", "conclusion"]),
        ("局限性与适用边界", "Limitations & Validity Boundaries", ["limitations_and_boundaries", "limitations", "limitations_and_caveats"]),
    ]
    present_card_dims = [row for row in card_rows if _first_present(card_src, row[2]) is not None]
    if not has_multi_cards:
        if present_card_dims or contract_keys is None:
            lines.extend([_next_h2("结构化论文卡片（Structured Paper Card）", "Structured Paper Card (Comparable Fields)"), ""])
            for lbl_zh, lbl_en, keys in card_rows:
                val = _first_present(card_src, keys)
                if val is None and contract_keys is not None and not any(k in contract_keys for k in keys + ["paper_card"]):
                    continue
                if isinstance(val, dict):
                    content = _flatten_prose(val)
                    anc = _format_evidence_ref(_first_present(val, ["anchors", "evidence", "anchor", "source"]))
                    vmode = val.get("verification_mode") or val.get("epistemic_status") or "source_grounded"
                    qs = _extract_anchor_quote_pairs(val)
                elif val is not None:
                    content = _flatten_prose(val)
                    anc = "—"
                    vmode = "source_grounded"
                    qs = []
                else:
                    content = _missing_field_label(keys + ["paper_card"], contract_keys)
                    anc = "—"
                    vmode = "not_in_contract" if "not requested" in str(content) else "not_reported"
                    qs = []
                lines.append(f"- **{_lbl(lbl_zh, lbl_en)}** (`{vmode}`): {content}")
                if anc != "—":
                    lines.append(f"  - *{_lbl('锚点', 'Anchors')}:* `{anc}`")
                for qa, qq in qs[:2]:
                    if qq:
                        lines.append(f'  - *{_lbl("原文引文", "Verbatim Quote")}:* "{qq}"' + (f" (`{qa}`)" if qa else ""))
            if contract_keys is not None and len(present_card_dims) < len(card_rows):
                lines.append("")
                lines.append(
                    f"> *{_lbl('契约说明：未列出的标准论文卡片字段属于', 'Contract Note: omitted standard paper-card fields were')} `not requested by output_contract`{_lbl('，并非原文未报告。', ' (not missing from source).')}*"
                )
            lines.append("")
        elif contract_keys is not None:
            # Strict custom schema with no paper_card keys: crisp 1-line disclosure (satisfies R6 honesty without ugly empty tables!)
            lines.append(
                f"> *{_lbl('契约说明：本案例为严格自定义 Schema，标准论文卡片字段属于', 'Contract Note: strict custom schema — standard paper-card fields are')} `not requested by output_contract`{_lbl('，下文按实际契约字段完整呈现。', '; all contracted fields are rendered in full below.')}*"
            )
            lines.append("")

    # Section: Cross-Paper Comparison / Synthesis (if present in result.json — NEVER drop this!)
    comp_val = _first_present(result, ["comparison", "cross_paper_comparison", "cross_paper_synthesis", "synthesis"])
    if comp_val is not None:
        lines.extend([_next_h2("跨篇综合与机制对照（Cross-Paper Comparison）", "Cross-Paper Comparison & Synthesis"), ""])
        lines.extend(_render_generic_value_md(comp_val, indent=0))
        lines.append("")

    # Section: Native Section-Aligned Notes
    sections = _first_present(result, ["sections", "section_summaries", "section_notes", "chapter_summaries"], [])
    if isinstance(sections, list) and sections:
        lines.extend([_next_h2("原生章节逐节笔记（Section-Aligned Notes）", "Section-Aligned Notes (Original Paper Skeleton)"), ""])
        for sec in sections:
            if not isinstance(sec, dict):
                continue
            doc_tag = f"[{sec['doc_id']}] " if (has_multi_cards and sec.get("doc_id")) else ""
            sid = sec.get("sec_id") or sec.get("section_id") or ""
            hd = sec.get("heading") or sec.get("title") or sec.get("section") or sid or "Section"
            pages = sec.get("pages") or (f"p.{sec['page_start']}-{sec['page_end']}" if sec.get("page_start") else "")
            lines.append(f"### {doc_tag}{sid} {hd} {f'({pages})' if pages else ''}".strip())
            lines.append("")
            for lbl_zh, lbl_en, fkeys in [
                ("逻辑定位 / 目的", "Logical Role / Purpose", ["purpose", "logical_role", "objective"]),
                ("核心内容摘要", "Core Summary", ["summary", "key_content", "content"]),
                ("方法与实验条件", "Methods / Conditions", ["method_conditions", "conditions", "methods"]),
                ("核心要点", "Key Points", ["key_points", "takeaways", "results"]),
                ("承上启下关系", "Transition to Next Section", ["transition_to_next", "leads_to", "connection"]),
            ]:
                fv = _first_present(sec, fkeys)
                if fv is None:
                    continue
                if isinstance(fv, list):
                    lines.append(f"- **{_lbl(lbl_zh, lbl_en)}:**")
                    for sub in fv:
                        lines.append(f"  - {_flatten_prose(sub)}")
                else:
                    lines.append(f"- **{_lbl(lbl_zh, lbl_en)}:** {_flatten_prose(fv)}")
            aq_pairs = _extract_anchor_quote_pairs(sec)
            if aq_pairs:
                ancs_only = "; ".join(a for a, _ in aq_pairs if a)
                if ancs_only:
                    lines.append(f"- **{_lbl('原文锚点', 'Anchors')}:** `{ancs_only}`")
                for qa, qq in aq_pairs:
                    if qq:
                        lines.append(f'- **{_lbl("原文引文", "Verbatim Quote")}**' + (f" (`{qa}`)" if qa else "") + f': "{qq}"')
            lines.append("")

    # Section: Condition-Bound Key Findings (Quick-Scan Table + FULL UNTRUNCATED Finding Cards!)
    findings = _first_present(result, ["key_findings", "findings", "claims"], [])
    if isinstance(findings, list) and findings:
        lines.extend([
            _next_h2("条件绑定关键发现与证据台账（Condition-Bound Key Findings）", "Condition-Bound Key Findings & Evidence Ledger"),
            "",
            _lbl(
                "| ID | 关键发现速览 | 主锚点 | 验证等级 |",
                "| ID | Finding Summary | Primary Anchor | Verification |",
            ),
            "|---|---|---|---|",
        ])
        for idx, f in enumerate(findings, start=1):
            if not isinstance(f, dict):
                lines.append(f"| `F{idx}` | {_escape_md_cell(f, 200)} | — | — |")
                continue
            fid = f.get("id") or f.get("finding_id") or f"F{idx}"
            claim = _first_present(f, ["finding", "claim", "statement", "summary"], "—")
            anc = _format_evidence_ref(_first_present(f, ["anchors", "evidence", "anchor", "sources"]), max_items=2)
            vtier = f.get("verification_mode") or f.get("epistemic_status") or "source_grounded"
            lines.append(f"| `{fid}` | {_escape_md_cell(claim, 160)} | `{_escape_md_cell(anc, 110)}` | `{vtier}` |")
        lines.append("")

        # Untruncated detailed finding cards (ZERO ellipsis clipping of numbers, formulas, boundaries, or quotes!)
        for idx, f in enumerate(findings, start=1):
            if not isinstance(f, dict):
                continue
            fid = f.get("id") or f.get("finding_id") or f"F{idx}"
            doc_pfx = f"[{f['doc_id']}] " if (has_multi_cards and f.get("doc_id")) else ""
            claim = _flatten_prose(_first_present(f, ["finding", "claim", "statement", "summary"], "—"))
            quant = _flatten_prose(_first_present(f, ["quantitative_evidence", "metrics", "value", "numbers"], "—"))
            precond = _first_present(f, ["preconditions", "conditions", "assumptions", "scope"], None)
            vbound = _first_present(f, ["validity_boundary", "boundary", "limitations"], None)
            ep_st = f.get("epistemic_status") or "reported"
            v_mode = f.get("verification_mode") or "source_grounded"
            lines.append(f"### {doc_pfx}{fid} (`{ep_st}` / `{v_mode}`)")
            lines.append(f"- **{_lbl('核心论断', 'Claim')}:** {claim}")
            if quant and quant != "—":
                lines.append(f"- **{_lbl('定量证据', 'Quantitative Evidence')}:** {quant}")
            if precond is not None:
                if isinstance(precond, list) and precond:
                    lines.append(f"- **{_lbl('前置条件与实验范围', 'Preconditions & Scope')}:** " + "; ".join(_flatten_prose(x) for x in precond))
                else:
                    lines.append(f"- **{_lbl('前置条件与实验范围', 'Preconditions & Scope')}:** {_flatten_prose(precond)}")
            if vbound is not None:
                lines.append(f"- **{_lbl('适用边界', 'Validity Boundary')}:** {_flatten_prose(vbound)}")
            aq_pairs = _extract_anchor_quote_pairs(f)
            if aq_pairs:
                lines.append(f"- **{_lbl('原文回链证据', 'Source Evidence')}:**")
                for qa, qq in aq_pairs:
                    if qq:
                        lines.append(f'  - `{qa or "anchor"}`: "{qq}"')
                    elif qa:
                        lines.append(f"  - `{qa}`")
            lines.append("")

    # Section: Canonical Knowledge Points
    kps = _first_present(result, ["knowledge_points", "glossary", "concepts", "terms"], [])
    if isinstance(kps, list) and kps:
        lines.extend([
            _next_h2("规范化知识点与术语表（Canonical Knowledge Points）", "Canonicalized Knowledge Points & Terminology"),
            "",
            _lbl(
                "| ID | 规范术语 | 别名/缩写 | 类别 | 定义与作用（完整） | 原文锚点 |",
                "| ID | Canonical Term | Aliases / Symbols | Category | Definition / Role | Anchor |",
            ),
            "|---|---|---|---|---|---|",
        ])
        for idx, kp in enumerate(kps, start=1):
            if not isinstance(kp, dict):
                continue
            kid = kp.get("id") or kp.get("kp_id") or f"KP{idx}"
            name = _first_present(kp, ["canonical_name", "term", "name", "concept"], "—")
            aliases = _first_present(kp, ["aliases", "abbreviations", "symbol"], "—")
            cat = _first_present(kp, ["category", "type", "kind"], "concept")
            defn = _first_present(kp, ["definition", "statement", "description", "summary"], "—")
            unit_dom = _first_present(kp, ["units_or_domain"], "")
            defn_full = f"{_flatten_prose(defn)} ({unit_dom})" if unit_dom else _flatten_prose(defn)
            anc = _format_evidence_ref(_first_present(kp, ["anchors", "evidence", "anchor", "sources"]), max_items=3)
            lines.append(
                f"| `{kid}` | **{_escape_md_cell(name, None)}** | {_escape_md_cell(aliases, None)} | "
                f"`{cat}` | {_escape_md_cell(defn_full, None)} | `{_escape_md_cell(anc, None)}` |"
            )
        lines.append("")

    # Section: Any Additional Custom Top-Level Fields (e.g. equations, scaling_equations, notation, tables, custom schemas)
    handled_keys = {
        "case_id", "status", "status_reason", "output_language", "title", "paper_title", "actual_paper_title",
        "authors", "year", "publication_year", "venue", "journal", "language", "metadata",
        "label_mismatch_detected", "documents_order",
        "executive_summary", "summary", "abstract_summary", "answer",
        "paper_card", "paper_cards", "papers", "documents_summary",
        "research_question", "research_problem", "problem_statement", "core_problem",
        "data_and_materials", "datasets", "data", "materials", "datasets_and_materials",
        "method_and_conditions", "methodology", "methods", "method",
        "key_findings_summary", "main_findings", "findings_summary",
        "conclusions", "conclusion", "limitations_and_boundaries", "limitations", "limitations_and_caveats",
        "comparison", "cross_paper_comparison", "cross_paper_synthesis", "synthesis",
        "sections", "section_summaries", "section_notes", "chapter_summaries",
        "key_findings", "findings", "claims",
        "knowledge_points", "glossary", "concepts", "terms",
        "unreported_items", "not_reported", "conflicts", "discrepancies",
        "uncertainty", "uncertainties", "sources", "change_records",
    }
    extra_keys = [k for k, v in result.items() if k not in handled_keys and v not in (None, "", [], {})]
    if extra_keys:
        lines.extend([_next_h2("补充契约字段（Additional Contracted Fields）", "Additional Contracted Fields"), ""])
        for ek in extra_keys:
            lines.append(f"### `{ek}`")
            lines.extend(_render_generic_value_md(result[ek], indent=0))
            lines.append("")

    # Section: Boundaries, Unreported Items, Conflicts & Uncertainty
    unreported = _first_present(result, ["unreported_items", "not_reported"], [])
    conflicts = _first_present(result, ["conflicts", "discrepancies"], [])
    uncertainty = _first_present(result, ["uncertainty", "uncertainties"], [])
    lines.extend([_next_h2("研究边界、未报告项、冲突与不确定性", "Boundaries, Unreported Items, Conflicts & Uncertainty"), ""])

    lines.append(f"### {_lbl('原文未报告项', 'Unreported Items')} (`not_reported`)")
    if unreported:
        for u in unreported if isinstance(unreported, list) else [unreported]:
            if isinstance(u, dict):
                item_txt = u.get("item") or u.get("field") or u.get("description") or str(u)
                est = u.get("epistemic_status", "not_reported")
                probes = ", ".join(str(x) for x in (u.get("searched_probes") or []))
                impact = u.get("impact_note") or u.get("reason") or ""
                line = f"- **{item_txt}** (`{est}`)"
                if probes:
                    line += f" — *{_lbl('已检索词', 'Searched')}:* `{probes}`"
                if impact:
                    line += f" — *{_lbl('影响说明', 'Impact')}:* {impact}"
                lines.append(line)
            else:
                lines.append(f"- {_flatten_prose(u)}")
    else:
        lines.append(f"- {_lbl('未发现额外显式缺失项。', 'None explicitly flagged.')}")
    lines.append("")

    if conflicts or contract_keys is None:
        lines.append(f"### {_lbl('材料内部 / 跨材料冲突', 'Material / Internal Conflicts')} (`conflicting`)")
        if conflicts:
            for c in conflicts if isinstance(conflicts, list) else [conflicts]:
                if isinstance(c, dict):
                    cid_c = c.get("conflict_id") or c.get("id") or "Conflict"
                    desc = c.get("description") or c.get("summary") or str(c)
                    res_st = c.get("resolution_status") or "unresolved"
                    lines.append(f"- **{cid_c}** (`{res_st}`): {desc}")
                    for pos in c.get("positions") or []:
                        if isinstance(pos, dict):
                            anc_s = _format_evidence_ref(pos.get("anchor"))
                            pq = _extract_quote(pos)
                            q_tail = f' — "{pq}"' if pq else ""
                            lines.append(f"  - {pos.get('statement', '')} (`{anc_s}`){q_tail}")
                else:
                    lines.append(f"- {_flatten_prose(c)}")
        else:
            lines.append(f"- {_lbl('未检出内部或跨材料数值/结论冲突。', 'No internal or cross-material conflicts detected.')}")
        lines.append("")

    lines.append(f"### {_lbl('不确定性与人工复核提示', 'Uncertainty & Human-Review Flags')} (`cannot_determine` / `needs_human_review`)")
    if uncertainty:
        for unc in uncertainty if isinstance(uncertainty, list) else [uncertainty]:
            if isinstance(unc, dict):
                topic = unc.get("topic") or unc.get("field") or "Uncertainty"
                sev = unc.get("severity") or "medium"
                reason = unc.get("reason") or unc.get("description") or ""
                action = unc.get("human_action_needed") or ""
                aff = ", ".join(str(x) for x in (unc.get("affected_anchors") or []))
                line = f"- **{topic}** (`severity={sev}`): {reason}"
                if aff:
                    line += f" — *{_lbl('涉及锚点', 'Anchors')}:* `{aff}`"
                if action:
                    line += f" — *{_lbl('建议人工复核', 'Human Action')}:* {action}"
                lines.append(line)
            else:
                lines.append(f"- {_flatten_prose(unc)}")
    else:
        lines.append(f"- {_lbl('无额外不确定性告警。', 'None reported.')}")
    lines.append("")

    # Optional Task-Specific Custom Sections (from /app/work/custom_sections.md — never overwritten by template!)
    if custom_md and custom_md.strip():
        lines.extend([_next_h2("任务定制补充分析（Task-Specific Analysis）", "Task-Specific Supplementary Analysis"), "", custom_md.strip(), ""])

    # Section: Retrievable Source Elements, Key Reconstructed Tables & Abbreviation Index (auto-derived from doc_index.json)
    if docs_list:
        has_any_elem = any(
            d.get("detected_abbreviations") or d.get("tables") or d.get("figures") or d.get("equations")
            for d in docs_list
        )
        if has_any_elem:
            lines.extend([_next_h2("原文可检索要素、核心原表与缩写索引（Source Index）", "Retrievable Source Elements, Key Tables & Abbreviations Index"), ""])
            for d in docs_list:
                did = d.get("doc_id", "doc")
                lines.append(
                    f"### `[{did}]` {d.get('source_name', '')} "
                    f"(`backend={d.get('backend')}`, `pages={d.get('total_pages')}`, `sections={len(d.get('sections', []))}`, `paras={d.get('total_paragraphs')}`)"
                )
                abbrs = d.get("detected_abbreviations") or []
                if abbrs:
                    abbr_str = "; ".join(f"`{a['abbreviation']}` = {a['expansion']} ({a['anchor']})" for a in abbrs[:25])
                    lines.append(f"- **{_lbl('原文缩写速查', 'Abbreviations')}:** {abbr_str}")
                tabs = [t for t in (d.get("tables") or []) if t.get("sec_id") != "S_References"]
                if tabs:
                    t_items = [
                        f"`{t['anchor']}` ({t.get('row_count', '?')}x{t.get('col_count', '?')}, `{t.get('table_quality', 'ok')}`)"
                        + (f": {t['caption'][:120]}" if t.get("caption") else "")
                        for t in tabs[:12]
                    ]
                    lines.append(f"- **{_lbl('表格目录', 'Tables')}:** " + "; ".join(t_items))
                figs = d.get("figures") or []
                if figs:
                    f_items = [f"`{fg['anchor']}`: {fg['caption'][:120]}" for fg in figs[:12]]
                    lines.append(f"- **{_lbl('图注目录', 'Figures')}:** " + "; ".join(f_items))
                eqs = d.get("equations") or []
                if eqs:
                    e_items = [f"`{eq['anchor']}`: {eq['text'][:90]}" for eq in eqs[:12]]
                    lines.append(f"- **{_lbl('关键公式索引', 'Key Equations')}:** " + "; ".join(e_items))
                if d.get("figure_formula_gaps"):
                    lines.append(f"- **{_lbl('图表/公式抽取缺口提示', 'Figure/Formula Extraction Gaps')}:** " + "; ".join(d["figure_formula_gaps"][:6]))
                # Embed up to 4 clean, compact quality-gated reconstructed source tables verbatim (0 extra LLM tokens, 0 hallucination!)
                clean_tabs = [
                    t for t in tabs
                    if t.get("markdown")
                    and t.get("table_quality", "ok") in ("ok", "reconstructed_visual_ok", "reconstructed_multilevel_verify_raw")
                    and 2 <= int(t.get("row_count") or 0) <= 22
                    and 2 <= int(t.get("col_count") or 0) <= 10
                ]
                if clean_tabs:
                    lines.append("")
                    for ct in clean_tabs[:4]:
                        cap_s = f" — {ct['caption'][:140]}" if ct.get("caption") else ""
                        lines.append(f"#### {_lbl('原表保真快照', 'Reconstructed Source Table')}: `{ct['anchor']}` (`{ct.get('table_quality', 'ok')}`){cap_s}")
                        lines.append("")
                        lines.append(ct["markdown"].strip())
                        lines.append("")
                lines.append("")

    # Section: Independent Verification & Auditability Summary
    lines.extend([_next_h2("自动化核验与独立复核清单（Verification & Auditability）", "Automated Verification & Independent Audit Summary"), ""])
    if bound_report:
        wsev = vm.get("warning_counts_by_severity") or bound_report.get("warning_counts_by_severity") or {}
        wsev_str = f"high={wsev.get('high', 0)}, medium={wsev.get('medium', 0)}, low={wsev.get('low', 0)}" if wsev else str(vm.get("warning_count", 0))
        lines.extend([
            f"- **Bound Result SHA-256:** `{result_sha256}`",
            f"- **Verifier Passed:** `{bound_report.get('passed')}`",
            f"- **Contract OK / Semantic Audit OK:** `{vm.get('contract_ok')}` / `{vm.get('semantic_audit_passed')}`",
            f"- **Valid Anchors:** `{_fmt_metric_fm(vm.get('anchor_valid_rate'))}` ({vm.get('total_anchors')} total)",
            f"- **Quote Text Hits (literal text match only):** `{_fmt_metric_fm(vm.get('quote_verified_rate'))}` ({vm.get('total_quotes')} total)",
            f"- **Numeric Grounding Rate:** `{_fmt_metric_fm(vm.get('numeric_grounding_rate'))}` ({vm.get('numbers_checked')} checked)",
            f"- **Section Coverage / Order Fidelity:** `{_fmt_metric_fm(vm.get('section_coverage_rate'))}` / `{_fmt_metric_fm(vm.get('section_order_fidelity'))}`",
            f"- **Precondition Binding Rate:** `{_fmt_metric_fm(vm.get('precondition_binding_rate'))}`",
            f"- **Warnings by Severity:** `{wsev_str}`",
            f"- **{_lbl('独立复核命令', 'Independent Re-Verification CLI')}:** `python3 scripts/verify_notes.py --result result.json --index doc_index.json --plan case_plan.json --output-dir . --strict --verify-rendered`",
            "",
        ])
    else:
        lines.extend([
            f"- **Verification Status:** `{ver_status}` (run `finalize_notes.py` or `verify_notes.py --strict` and re-render with `--report` to bind verified metrics).",
            "",
        ])

    return "\n".join(lines).strip() + "\n"


def export_paper_card_csv(
    result: Dict[str, Any],
    csv_path: Path,
    doc_index: Optional[Dict[str, Any]] = None,
    case_plan: Optional[Dict[str, Any]] = None,
) -> None:
    card = result.get("paper_card") if isinstance(result.get("paper_card"), dict) else result
    meta = result.get("metadata") if isinstance(result.get("metadata"), dict) else {}
    doc0 = (doc_index or {}).get("documents", [{}])[0] if (doc_index and doc_index.get("documents")) else {}

    contract_keys = _extract_contract_keys(case_plan)

    def _flat(val: Any, keys: List[str]) -> str:
        if val is None:
            return _missing_field_label(keys + ["paper_card"], contract_keys)
        if isinstance(val, dict):
            return common.collapse_whitespace(str(_first_present(val, ["summary", "description", "statement", "text"], json.dumps(val, ensure_ascii=False))))
        if isinstance(val, list):
            return "; ".join(_flat(x, keys) for x in val[:8])
        return common.collapse_whitespace(str(val))

    columns = [
        "case_id", "status", "title", "authors", "year", "venue", "language",
        "research_question", "data_and_materials", "method_and_conditions",
        "key_findings", "conclusions", "limitations_and_boundaries",
        "unreported_items", "conflicts", "uncertainty",
    ]

    def _make_row(src_card: Dict[str, Any], fallback_doc: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "case_id": result.get("case_id", ""),
            "status": src_card.get("status") or result.get("status", ""),
            "title": _flat(_first_present(src_card, ["title", "paper_title", "actual_paper_title"]) or _first_present(meta, ["title"]) or fallback_doc.get("detected_title"), ["title"]),
            "authors": _flat(_first_present(src_card, ["authors"]) or _first_present(meta, ["authors"]), ["authors"]),
            "year": _flat(_first_present(src_card, ["year", "publication_year"]) or _first_present(meta, ["year"]), ["year"]),
            "venue": _flat(_first_present(src_card, ["venue", "journal"]) or _first_present(meta, ["venue"]), ["venue"]),
            "language": _flat(_first_present(src_card, ["language"]) or fallback_doc.get("language_stats", {}).get("primary_language"), ["language"]),
            "research_question": _flat(_first_present(src_card, ["research_question", "research_problem"]), ["research_question"]),
            "data_and_materials": _flat(_first_present(src_card, ["data_and_materials", "datasets", "data"]), ["data_and_materials"]),
            "method_and_conditions": _flat(_first_present(src_card, ["method_and_conditions", "methodology", "methods"]), ["method_and_conditions"]),
            "key_findings": _flat(_first_present(src_card, ["key_findings_summary", "key_findings", "findings"]) or _first_present(result, ["key_findings", "findings"]), ["key_findings"]),
            "conclusions": _flat(_first_present(src_card, ["conclusions", "conclusion"]), ["conclusions"]),
            "limitations_and_boundaries": _flat(_first_present(src_card, ["limitations_and_boundaries", "limitations"]), ["limitations_and_boundaries"]),
            "unreported_items": _flat(_first_present(src_card, ["unreported_items"]) or _first_present(result, ["unreported_items", "not_reported"]), ["unreported_items"]),
            "conflicts": _flat(_first_present(src_card, ["conflicts"]) or _first_present(result, ["conflicts", "discrepancies"]), ["conflicts"]),
            "uncertainty": _flat(_first_present(src_card, ["uncertainty"]) or _first_present(result, ["uncertainty", "uncertainties"]), ["uncertainty"]),
        }

    multi_cards = _first_present(result, ["paper_cards", "papers"], [])
    docs_list = (doc_index or {}).get("documents", [])
    rows_to_write: List[Dict[str, Any]] = []
    if isinstance(multi_cards, list) and len(multi_cards) >= 2 and all(isinstance(x, dict) for x in multi_cards):
        for i, mc in enumerate(multi_cards):
            d_fb = docs_list[i] if i < len(docs_list) else doc0
            rows_to_write.append(_make_row(mc, d_fb))
    else:
        rows_to_write.append(_make_row(card, doc0))

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for r in rows_to_write:
            writer.writerow(r)


def export_knowledge_jsonl(result: Dict[str, Any], jsonl_path: Path) -> int:
    case_id = result.get("case_id", "unknown_case")
    records: List[Dict[str, Any]] = []

    for kp in _first_present(result, ["knowledge_points", "glossary", "concepts"], []) or []:
        if isinstance(kp, dict):
            records.append({
                "record_type": "knowledge_point",
                "case_id": case_id,
                "id": kp.get("id") or kp.get("kp_id"),
                "canonical_name": _first_present(kp, ["canonical_name", "term", "name"]),
                "aliases": _first_present(kp, ["aliases", "abbreviations"], []),
                "category": _first_present(kp, ["category", "type"], "concept"),
                "statement": _first_present(kp, ["definition", "statement", "description"]),
                "preconditions": _first_present(kp, ["preconditions", "conditions", "scope"]),
                "anchor": _format_evidence_ref(_first_present(kp, ["anchors", "evidence", "anchor", "sources"])),
                "verbatim_quote": _extract_quote(kp),
                "verification_mode": kp.get("verification_mode") or "source_grounded",
            })

    for idx, f in enumerate(_first_present(result, ["key_findings", "findings", "claims"], []) or [], start=1):
        if isinstance(f, dict):
            records.append({
                "record_type": "finding",
                "case_id": case_id,
                "id": f.get("id") or f.get("finding_id") or f"F{idx}",
                "canonical_name": _first_present(f, ["title", "topic", "id"]) or f"Finding {idx}",
                "aliases": [],
                "category": "finding",
                "statement": _first_present(f, ["finding", "claim", "statement", "summary"]),
                "quantitative_evidence": _first_present(f, ["quantitative_evidence", "metrics", "value"]),
                "preconditions": _first_present(f, ["preconditions", "conditions", "scope"]),
                "validity_boundary": _first_present(f, ["validity_boundary", "boundary"]),
                "anchor": _format_evidence_ref(_first_present(f, ["anchors", "evidence", "anchor", "sources"])),
                "verbatim_quote": _extract_quote(f),
                "verification_mode": f.get("verification_mode") or f.get("epistemic_status") or "source_grounded",
            })

    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    with jsonl_path.open("w", encoding="utf-8") as fp:
        for rec in records:
            fp.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return len(records)


def main() -> int:
    parser = argparse.ArgumentParser(description="Render cryptographically-bound Markdown, CSV, and JSONL notes from result.json.")
    parser.add_argument("--result", default="/app/output/result.json", help="Path to result.json")
    parser.add_argument("--index", default="/app/work/doc_index.json", help="Optional path to doc_index.json")
    parser.add_argument("--plan", default="/app/work/case_plan.json", help="Optional path to case_plan.json (contract-aware labels)")
    parser.add_argument("--report", default=None, help="Explicit path to verification_report.json (omitted during draft render to prevent reading stale reports)")
    parser.add_argument("--md-out", default="/app/output/structured_notes.md", help="Output Markdown notes path (pass 'none' to skip)")
    parser.add_argument("--custom-md", default=None, help="Optional path to custom Markdown sections to preserve inside rendered notes")
    parser.add_argument("--csv-out", default=None, help="Optional Paper Card CSV output path")
    parser.add_argument("--jsonl-out", default=None, help="Optional searchable Knowledge Points JSONL output path")
    args = parser.parse_args()

    result_path = Path(args.result)
    if not result_path.exists():
        print(f"ERROR: result.json not found: {result_path}", file=sys.stderr)
        return 2

    raw_bytes = result_path.read_bytes()
    result_sha256 = common.sha256_bytes(raw_bytes)
    result = json.loads(raw_bytes.decode("utf-8-sig"))
    doc_index = common.load_json(Path(args.index)) if args.index and Path(args.index).exists() else None
    case_plan = common.load_json(Path(args.plan)) if args.plan and Path(args.plan).exists() else None
    ver_report = common.load_json(Path(args.report)) if args.report and Path(args.report).exists() else None
    custom_md_txt = Path(args.custom_md).read_text(encoding="utf-8", errors="replace") if (args.custom_md and Path(args.custom_md).exists()) else None

    _, ver_status = _validate_report_binding(ver_report, str(result.get("case_id", "")), result_sha256)
    if args.report and ver_status.startswith("stale_report_rejected"):
        print(f"[render_notes] WARNING: {ver_status}", file=sys.stderr)

    written: List[str] = []
    if args.md_out and args.md_out.lower() != "none":
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown(result, result_sha256, doc_index, ver_report, case_plan, custom_md=custom_md_txt), encoding="utf-8")
        written.append(f"md={md_path} ({ver_status})")

    if args.csv_out and args.csv_out.lower() != "none":
        csv_path = Path(args.csv_out)
        export_paper_card_csv(result, csv_path, doc_index, case_plan)
        written.append(f"csv={csv_path}")

    if args.jsonl_out and args.jsonl_out.lower() != "none":
        jsonl_path = Path(args.jsonl_out)
        cnt = export_knowledge_jsonl(result, jsonl_path)
        written.append(f"jsonl={jsonl_path} ({cnt} records)")

    print("[render_notes] Rendered: " + ", ".join(written))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

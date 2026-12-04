#!/usr/bin/env python3
"""Stage 6 (v3.0): Cryptographically-bound, contract-aware multi-format renderer.

Converts result.json (+ optional doc_index.json, case_plan.json, and verification_report.json)
into reusable Markdown, Paper Card CSV, and Knowledge Points JSONL.

Key R4 & R6 guarantees:
  - Never trusts a stale/mismatched verification_report.json: checks both case_id and
    exact SHA-256 of result.json bytes before emitting verified rates (writes 'stale_or_unverified'
    otherwise, and never loads an unrequested default report during draft renders).
  - Contract-aware missing-field label: distinguishes fields omitted by a custom output_contract
    ('— (not in contract)') from scientific details genuinely absent from the paper ('not_reported').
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


def _escape_md_cell(val: Any, max_len: int = 400) -> str:
    if val is None:
        return "—"
    if isinstance(val, list):
        if all(isinstance(x, (str, int, float, bool)) for x in val):
            txt = "; ".join(str(x) for x in val)
        else:
            txt = json.dumps(val, ensure_ascii=False)
    elif isinstance(val, dict):
        txt = json.dumps(val, ensure_ascii=False)
    else:
        txt = str(val)
    txt = common.collapse_whitespace(txt).replace("|", "\\|")
    if len(txt) > max_len:
        txt = txt[:max_len - 1] + "…"
    return txt or "—"


def _format_evidence_ref(ev: Any) -> str:
    if not ev:
        return "—"
    if isinstance(ev, str):
        return ev
    if isinstance(ev, list):
        parts = [_format_evidence_ref(x) for x in ev[:4]]
        return "; ".join(p for p in parts if p and p != "—") or "—"
    if isinstance(ev, dict):
        if isinstance(ev.get("anchor"), str) and ev["anchor"].strip():
            return ev["anchor"].strip()
        did = ev.get("doc_id") or ev.get("source_doc") or "doc"
        pg = ev.get("pdf_page") or ev.get("page")
        pp = ev.get("printed_page")
        sec = ev.get("sec_id") or ev.get("section")
        pi = ev.get("para_idx") or ev.get("paragraph")
        el = ev.get("element_ref")
        return common.format_anchor(str(did), pg if isinstance(pg, int) else None, str(sec) if sec else None, pi if isinstance(pi, int) else None, str(pp) if pp else None, str(el) if el else None)
    return str(ev)


def _extract_quote(item: Dict[str, Any]) -> str:
    for k in ("verbatim_quote", "quote", "evidence_quote", "source_quote"):
        if isinstance(item.get(k), str) and item[k].strip():
            return item[k].strip()
    for holder in ("evidence", "anchors", "sources", "source"):
        val = item.get(holder)
        if isinstance(val, dict):
            q = _extract_quote(val)
            if q:
                return q
        elif isinstance(val, list):
            for el in val:
                if isinstance(el, dict):
                    q = _extract_quote(el)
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


def render_markdown(
    result: Dict[str, Any],
    result_sha256: str,
    doc_index: Optional[Dict[str, Any]] = None,
    ver_report: Optional[Dict[str, Any]] = None,
    case_plan: Optional[Dict[str, Any]] = None,
) -> str:
    """Render structured, cryptographically-bound Markdown notes from result.json."""
    case_id = str(result.get("case_id", "unknown_case"))
    status = str(result.get("status", "unknown"))
    card = result.get("paper_card") if isinstance(result.get("paper_card"), dict) else {}
    meta = result.get("metadata") if isinstance(result.get("metadata"), dict) else {}
    doc0 = (doc_index or {}).get("documents", [{}])[0] if (doc_index and doc_index.get("documents")) else {}

    contract_keys = _extract_contract_keys(case_plan)

    bound_report, ver_status = _validate_report_binding(ver_report, case_id, result_sha256)
    vm = (bound_report or {}).get("summary_metrics", {})

    title = (
        _first_present(card, ["title", "paper_title"])
        or _first_present(meta, ["title", "paper_title"])
        or _first_present(result, ["title", "paper_title"])
        or doc0.get("detected_title")
        or f"Structured Reading Notes ({case_id})"
    )
    authors = _first_present(card, ["authors"]) or _first_present(meta, ["authors"]) or _first_present(result, ["authors"]) or _missing_field_label(["authors", "paper_card"], contract_keys)
    year = _first_present(card, ["year", "publication_year"]) or _first_present(meta, ["year"]) or _first_present(result, ["year"]) or _missing_field_label(["year", "paper_card"], contract_keys)
    venue = _first_present(card, ["venue", "journal"]) or _first_present(meta, ["venue"]) or _first_present(result, ["venue"]) or _missing_field_label(["venue", "paper_card"], contract_keys)

    anc_fm = _fmt_metric_fm(vm.get("anchor_valid_rate")) if bound_report else "unverified"
    q_fm = _fmt_metric_fm(vm.get("quote_verified_rate")) if bound_report else "unverified"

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
        f"> **Case ID:** `{case_id}` | **Status:** `{status}` | **Verification:** `{ver_status}` | **Authors:** {_escape_md_cell(authors, 160)} | **Year / Venue:** {year} / {venue}",
        "",
    ]

    exec_sum = _first_present(result, ["executive_summary", "summary", "abstract_summary", "answer"])
    if isinstance(exec_sum, str) and exec_sum.strip():
        lines.extend(["## 1. Executive Summary", "", exec_sum.strip(), ""])

    multi_cards = _first_present(result, ["paper_cards", "papers", "documents_summary"], [])
    if isinstance(multi_cards, list) and len(multi_cards) >= 2 and all(isinstance(x, dict) for x in multi_cards):
        lines.extend([
            "## 2. Multi-Paper Comparison Matrix (Comparable Fields)",
            "",
            "| Paper / Doc | Research Question | Data & Materials | Method & Preconditions | Key Findings | Limitations |",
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
                f"| **{_escape_md_cell(p_title, 90)}** | {_escape_md_cell(rq, 200)} | {_escape_md_cell(dm, 180)} | "
                f"{_escape_md_cell(mt, 200)} | {_escape_md_cell(kf, 220)} | {_escape_md_cell(lm, 180)} |"
            )
        lines.append("")

    card_src = card if card else result
    lines.extend([
        "## 2. Structured Paper Card (Comparable Fields)",
        "",
        "| Dimension | Structured Content | Primary Anchor | Verification Mode |",
        "|---|---|---|---|",
    ])
    card_rows = [
        ("Research Question & Hypotheses", ["research_question", "research_problem", "problem_statement"]),
        ("Data & Materials", ["data_and_materials", "datasets", "data", "materials"]),
        ("Method & Preconditions", ["method_and_conditions", "methodology", "methods", "method"]),
        ("Key Findings (Condition-Bound)", ["key_findings_summary", "main_findings", "findings_summary"]),
        ("Core Conclusions", ["conclusions", "conclusion"]),
        ("Limitations & Validity Boundaries", ["limitations_and_boundaries", "limitations"]),
    ]
    for label, keys in card_rows:
        val = _first_present(card_src, keys)
        if isinstance(val, dict):
            content = _first_present(val, ["summary", "description", "statement", "text", "value"], val)
            anc = _format_evidence_ref(_first_present(val, ["anchors", "evidence", "anchor", "source"]))
            vmode = val.get("verification_mode") or val.get("epistemic_status") or "source_grounded"
        elif val is not None:
            content = val
            anc = "—"
            vmode = "source_grounded"
        else:
            content = _missing_field_label(keys + ["paper_card"], contract_keys)
            anc = "—"
            vmode = "not_in_contract" if "not requested" in str(content) else "not_reported"
        lines.append(f"| **{label}** | {_escape_md_cell(content, 450)} | `{_escape_md_cell(anc, 120)}` | `{vmode}` |")
    lines.append("")

    sections = _first_present(result, ["sections", "section_summaries", "section_notes", "chapter_summaries"], [])
    if isinstance(sections, list) and sections:
        lines.extend(["## 3. Section-Aligned Notes (Original Paper Skeleton)", ""])
        for sec in sections:
            if not isinstance(sec, dict):
                continue
            sid = sec.get("sec_id") or sec.get("section_id") or ""
            hd = sec.get("heading") or sec.get("title") or sec.get("section") or sid or "Section"
            pages = sec.get("pages") or (f"p.{sec['page_start']}-{sec['page_end']}" if sec.get("page_start") else "")
            lines.append(f"### {sid} {hd} {f'({pages})' if pages else ''}".strip())
            lines.append("")
            for field_label, fkeys in [
                ("Logical Role / Purpose", ["purpose", "logical_role", "objective"]),
                ("Core Summary", ["summary", "key_content", "content"]),
                ("Methods / Conditions", ["method_conditions", "conditions", "methods"]),
                ("Key Points", ["key_points", "takeaways", "results"]),
                ("Transition / Link to Next Section", ["transition_to_next", "leads_to", "connection"]),
            ]:
                fv = _first_present(sec, fkeys)
                if fv is None:
                    continue
                if isinstance(fv, list):
                    lines.append(f"- **{field_label}:**")
                    for sub in fv:
                        lines.append(f"  - {_escape_md_cell(sub, 500)}")
                else:
                    lines.append(f"- **{field_label}:** {fv}")
            anc = _format_evidence_ref(_first_present(sec, ["anchors", "evidence", "anchor", "sources"]))
            if anc != "—":
                lines.append(f"- **Anchors:** `{anc}`")
            q = _extract_quote(sec)
            if q:
                lines.append(f'- **Verbatim Quote:** "{q}"')
            lines.append("")

    findings = _first_present(result, ["key_findings", "findings", "claims"], [])
    if isinstance(findings, list) and findings:
        lines.extend([
            "## 4. Condition-Bound Key Findings & Evidence Ledger",
            "",
            "| ID | Finding / Claim | Quantitative Evidence | Preconditions & Scope | Source Anchor | Verification |",
            "|---|---|---|---|---|---|",
        ])
        for idx, f in enumerate(findings, start=1):
            if not isinstance(f, dict):
                lines.append(f"| F{idx} | {_escape_md_cell(f)} | — | — | — | — |")
                continue
            fid = f.get("id") or f.get("finding_id") or f"F{idx}"
            claim = _first_present(f, ["finding", "claim", "statement", "summary"], "—")
            quant = _first_present(f, ["quantitative_evidence", "metrics", "value", "numbers"], "—")
            precond = _first_present(f, ["preconditions", "conditions", "assumptions", "validity_boundary", "scope"], "not_reported")
            anc = _format_evidence_ref(_first_present(f, ["anchors", "evidence", "anchor", "sources"]))
            vtier = f.get("verification_mode") or f.get("epistemic_status") or "source_grounded"
            lines.append(
                f"| `{fid}` | {_escape_md_cell(claim, 280)} | {_escape_md_cell(quant, 180)} | "
                f"{_escape_md_cell(precond, 240)} | `{_escape_md_cell(anc, 120)}` | `{vtier}` |"
            )
        lines.append("")

    kps = _first_present(result, ["knowledge_points", "glossary", "concepts", "terms"], [])
    if isinstance(kps, list) and kps:
        lines.extend([
            "## 5. Canonicalized Knowledge Points & Terminology",
            "",
            "| ID | Canonical Term / Concept | Aliases / Symbols | Category | Definition / Role | Anchor |",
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
            anc = _format_evidence_ref(_first_present(kp, ["anchors", "evidence", "anchor", "sources"]))
            lines.append(
                f"| `{kid}` | **{_escape_md_cell(name, 100)}** | {_escape_md_cell(aliases, 100)} | "
                f"`{cat}` | {_escape_md_cell(defn, 300)} | `{_escape_md_cell(anc, 120)}` |"
            )
        lines.append("")

    unreported = _first_present(result, ["unreported_items", "not_reported"], [])
    conflicts = _first_present(result, ["conflicts", "discrepancies"], [])
    uncertainty = _first_present(result, ["uncertainty", "uncertainties"], [])
    lines.extend(["## 6. Boundaries, Unreported Items, Conflicts & Uncertainty", ""])
    lines.append("### Unreported Items (`not_reported`)")
    if unreported:
        for u in unreported if isinstance(unreported, list) else [unreported]:
            if isinstance(u, dict):
                item_txt = u.get("item") or u.get("field") or u.get("description") or str(u)
                est = u.get("epistemic_status", "not_reported")
                probes = ", ".join(str(x) for x in (u.get("searched_probes") or []))
                impact = u.get("impact_note") or u.get("reason") or ""
                line = f"- **{item_txt}** (`{est}`)"
                if probes:
                    line += f" — *Searched:* `{probes}`"
                if impact:
                    line += f" — *Impact:* {impact}"
                lines.append(line)
            else:
                lines.append(f"- {_escape_md_cell(u, 450)}")
    else:
        lines.append("- None explicitly flagged.")
    lines.append("")

    lines.append("### Material / Internal Conflicts (`conflicting`)")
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
                        lines.append(f"  - {pos.get('statement', '')} (`{anc_s}`)")
            else:
                lines.append(f"- {_escape_md_cell(c, 500)}")
    else:
        lines.append("- No internal or cross-material conflicts detected.")
    lines.append("")

    lines.append("### Uncertainty & Human-Review Flags (`cannot_determine` / `needs_human_review`)")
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
                    line += f" — *Anchors:* `{aff}`"
                if action:
                    line += f" — *Human Action:* {action}"
                lines.append(line)
            else:
                lines.append(f"- {_escape_md_cell(unc, 500)}")
    else:
        lines.append("- None reported.")
    lines.append("")

    lines.extend(["## 7. Automated Verification Summary", ""])
    if bound_report:
        lines.extend([
            f"- **Bound Result SHA-256:** `{result_sha256}`",
            f"- **Verifier Passed:** `{bound_report.get('passed')}`",
            f"- **Contract OK / Semantic Audit OK:** `{vm.get('contract_ok')}` / `{vm.get('semantic_audit_passed')}`",
            f"- **Valid Anchors:** `{_fmt_metric_fm(vm.get('anchor_valid_rate'))}` ({vm.get('total_anchors')} total)",
            f"- **Quote Text Hits (literal text match only):** `{_fmt_metric_fm(vm.get('quote_verified_rate'))}` ({vm.get('total_quotes')} total)",
            f"- **Numeric Grounding Rate:** `{_fmt_metric_fm(vm.get('numeric_grounding_rate'))}` ({vm.get('numbers_checked')} checked)",
            f"- **Section Coverage / Order Fidelity:** `{_fmt_metric_fm(vm.get('section_coverage_rate'))}` / `{_fmt_metric_fm(vm.get('section_order_fidelity'))}`",
            "",
        ])
    else:
        lines.extend([
            f"- **Verification Status:** `{ver_status}` (run `verify_notes.py --strict` and re-render with `--report` to bind verified metrics).",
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
            "title": _flat(_first_present(src_card, ["title", "paper_title"]) or _first_present(meta, ["title"]) or fallback_doc.get("detected_title"), ["title"]),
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
                "preconditions": _first_present(f, ["preconditions", "conditions", "validity_boundary"]),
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

    _, ver_status = _validate_report_binding(ver_report, str(result.get("case_id", "")), result_sha256)
    if args.report and ver_status.startswith("stale_report_rejected"):
        print(f"[render_notes] WARNING: {ver_status}", file=sys.stderr)

    written: List[str] = []
    if args.md_out and args.md_out.lower() != "none":
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown(result, result_sha256, doc_index, ver_report, case_plan), encoding="utf-8")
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

#!/usr/bin/env python3
"""One-shot Stage 1+2+3 case preparation CLI (efficiency & reliability accelerator).

In a single command, this script:
  1. Runs inspect_case.py -> /app/work/case_plan.json
  2. Extracts a deep recursive contract checklist -> /app/work/contract_checklist.md
     (omits prefilled empty draft_skeleton.json by default to avoid placeholder leakage)
  3. Runs parse_and_index.py with a wall-clock time-budget guard -> /app/work/doc_index.json,
     section_map.json, chunks/
  4. Builds budget-adaptive reading packet(s) -> /app/work/reading_packet.md
     (or reading_packet_index.md + part1..partN), splitting even ultra-long single sections
     (>26k chars) along anchor-tagged paragraph boundaries (and huge paragraphs by char offset
     with identical para_idx) while embedding quality-gated tables and unread-page alerts.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True
SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

import common  # noqa: E402


def _build_skeleton_from_schema(schema: Any, case_id: str, depth: int = 0) -> Any:
    """Create a purely structural empty JSON scaffold from a JSON Schema or contract dict."""
    if depth > 6 or not isinstance(schema, dict):
        return None
    stype = schema.get("type")
    if isinstance(stype, list):
        stype = next((t for t in stype if t != "null"), stype[0] if stype else "string")

    if stype == "object" or "properties" in schema or "fields" in schema:
        out: Dict[str, Any] = {}
        props = schema.get("properties") or schema.get("fields")
        if isinstance(props, dict):
            for k, v in props.items():
                if k == "case_id":
                    out[k] = case_id
                elif isinstance(v, dict):
                    out[k] = _build_skeleton_from_schema(v, case_id, depth + 1)
                elif isinstance(v, str):
                    out[k] = [] if "array" in v or "list" in v else ({} if "object" in v or "dict" in v else "")
                else:
                    out[k] = ""
        req = schema.get("required") or schema.get("required_fields") or []
        if isinstance(req, list):
            for k in req:
                if isinstance(k, str) and k not in out:
                    out[k] = case_id if k == "case_id" else ""
        return out
    if stype == "array":
        items = schema.get("items")
        if isinstance(items, dict):
            sample = _build_skeleton_from_schema(items, case_id, depth + 1)
            return [sample] if sample is not None else []
        return []
    if stype in ("integer", "number"):
        return 0
    if stype == "boolean":
        return False
    if isinstance(schema.get("enum"), list) and schema["enum"]:
        return schema["enum"][0]
    return ""


def _describe_schema_tree(schema: Any, indent: int = 0) -> List[str]:
    """Render a compact recursive Markdown tree of output_contract fields/types/enums."""
    lines: List[str] = []
    if indent > 10 or not isinstance(schema, dict):
        return lines
    pad = "  " * indent
    req_set = set(schema.get("required") or schema.get("required_fields") or [])
    props = schema.get("properties") or schema.get("fields")
    if isinstance(props, dict):
        for k, v in props.items():
            req_tag = "**REQUIRED**" if k in req_set else "optional"
            if isinstance(v, dict):
                t = v.get("type", "any")
                enum_s = f" enum={v['enum']}" if isinstance(v.get("enum"), list) else ""
                desc = f" — {str(v.get('description', ''))[:100]}" if v.get("description") else ""
                lines.append(f"{pad}- `{k}` ({t}, {req_tag}){enum_s}{desc}")
                if isinstance(v.get("properties"), dict):
                    lines.extend(_describe_schema_tree(v, indent + 1))
                elif isinstance(v.get("items"), dict):
                    it = v["items"]
                    lines.append(f"{pad}  - item ({it.get('type', 'any')}):")
                    lines.extend(_describe_schema_tree(it, indent + 2))
            else:
                lines.append(f"{pad}- `{k}` ({v}, {req_tag})")
    else:
        for k in sorted(req_set):
            lines.append(f"{pad}- `{k}` (**REQUIRED**)")
    return lines


def _extract_primary_schema_obj(raw_contract: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(raw_contract, dict):
        return None
    for nested_key in ("result_json", "result_schema", "schema", "json_schema", "result"):
        sub = raw_contract.get(nested_key)
        if isinstance(sub, dict) and ("properties" in sub or "required" in sub or "fields" in sub or "required_fields" in sub):
            return sub
    if any(k in raw_contract for k in ("properties", "required", "fields", "required_fields")):
        return raw_contract
    return None


def write_contract_artifacts(plan: Dict[str, Any], work_dir: Path, emit_skeleton: bool = False) -> Tuple[Path, Optional[Path]]:
    """Generate contract_checklist.md (and optional draft_skeleton.json only when explicitly requested)."""
    case_id = plan.get("case_id", "unknown_case")
    contract = plan.get("output_contract", {})
    raw_contract = contract.get("raw_contract")
    strict = bool(contract.get("strict_additional_properties"))
    schema_obj = _extract_primary_schema_obj(raw_contract)

    md: List[str] = [
        f"# Output Contract Checklist — `{case_id}`",
        "",
        f"- **case_id (exact verbatim):** `{case_id}`",
        f"- **Target Output Language (for prose; keep verbatim quotes in source language):** `{plan.get('target_output_language', 'zh')}`",
        f"- **Schema Strictness:** `{'STRICT (additionalProperties=false — ONLY emit contracted top-level keys in result.json!)' if strict else 'OPEN / EXTENSIBLE'}`",
        f"- **Required Output Files:** {', '.join(f'`{f}`' for f in contract.get('required_files', []))}",
        "",
        "## Required & Optional JSON Fields (`result.json`)",
    ]
    if schema_obj:
        md.extend(_describe_schema_tree(schema_obj))
    elif contract.get("required_fields"):
        for f in contract["required_fields"]:
            ft = contract.get("field_types", {}).get(f, "any")
            md.append(f"- `{f}` ({ft}, **REQUIRED**)")
    else:
        md.append("- No custom sub-schema declared in `case.json` -> follow `templates/result_default_schema.json` (include `case_id`, `status`, `status_reason`, `paper_card`, `sections`, `key_findings`, `knowledge_points`, `unreported_items`, `conflicts`, `sources`, `uncertainty`, `change_records`).")

    if plan.get("declared_labels"):
        md.extend([
            "",
            "## Declared Metadata Labels (VERIFY AGAINST ACTUAL PAPER TEXT — NEVER TRUST BLINDLY)",
            f"```json\n{json.dumps(plan['declared_labels'], ensure_ascii=False, indent=2)}\n```",
        ])

    if plan.get("warnings"):
        md.extend(["", "## Input Warnings"])
        for w in plan["warnings"]:
            md.append(f"- {w}")

    checklist_path = work_dir / "contract_checklist.md"
    checklist_path.write_text("\n".join(md) + "\n", encoding="utf-8")

    skeleton_path: Optional[Path] = None
    if emit_skeleton:
        if schema_obj:
            skeleton = _build_skeleton_from_schema(schema_obj, case_id)
            if not isinstance(skeleton, dict):
                skeleton = {"case_id": case_id}
            if not strict:
                for base_k, default_v in [("case_id", case_id), ("status", ""), ("sources", []), ("uncertainty", []), ("change_records", [])]:
                    skeleton.setdefault(base_k, default_v)
        else:
            skeleton = {
                "case_id": case_id, "status": "", "status_reason": "", "executive_summary": "",
                "paper_card": {}, "sections": [], "key_findings": [], "knowledge_points": [],
                "unreported_items": [], "conflicts": [], "sources": [], "uncertainty": [], "change_records": [],
            }
        skeleton_path = work_dir / "draft_skeleton.json"
        common.save_json(skeleton_path, skeleton)
    return checklist_path, skeleton_path


def _is_reference_section(sec: Dict[str, Any]) -> bool:
    sid = sec.get("sec_id", "").lower()
    hd = sec.get("heading", "").lower()
    return sid == "s_references" or bool(re.match(r"^(?:\d+\.?\s*)?(?:references|bibliography|参考文献)\b", hd))


def build_reading_packets(
    plan: Dict[str, Any],
    doc_index: Dict[str, Any],
    work_dir: Path,
    single_packet_limit: int = 36000,
    part_char_budget: int = 26000,
) -> List[Path]:
    """Assemble compact, anchor-tagged reading packet(s) covering body sections + tables + signals."""
    docs = doc_index.get("documents", [])
    alerts = doc_index.get("label_mismatch_alerts", [])

    # Build header digest shared at top of reading packet
    header_lines: List[str] = [
        f"# Unified Reading Packet — `{plan.get('case_id', 'unknown_case')}`",
        "",
        "## 0. Document Diagnostics & Integrity Alerts",
    ]
    if alerts:
        header_lines.append("### LABEL MISMATCH ALERTS (TRUST ACTUAL FILE CONTENT, NOT LABELS!)")
        for al in alerts:
            header_lines.append(f"- **{al['label_key']}** (`{al['declared_value']}`): {al['message']}")
    for d in docs:
        header_lines.append(
            f"- **[{d['doc_id']}]** `{d['source_name']}` | status=`{d['status']}` | backend=`{d.get('backend')}` "
            f"| pages=`{d['total_pages']}` | paras=`{d['total_paragraphs']}` | lang=`{d.get('language_stats', {}).get('primary_language')}` "
            f"| layout=`{d.get('layout_summary')}`"
        )
        if d.get("error"):
            header_lines.append(f"  - **EXTRACTION ERROR:** {d['error']}")
        if d.get("dual_page_numbering_detected"):
            header_lines.append(f"  - **DUAL PAGE NUMBERING:** {d.get('dual_page_samples', [])} -> ALWAYS put 1-indexed `pdf_page` in `pdf_page` and note `printed_page`!")
        if d.get("ocr_pages"):
            header_lines.append(f"  - **OCR USED ON PAGES:** {d['ocr_pages']} -> tag OCR-derived items `needs_human_review` (review all OCR <80 conf and verify high-conf numbers/units visually) and record in `uncertainty`.")
        if d.get("unread_pages") or d.get("ocr_skipped_due_to_budget"):
            header_lines.append(
                f"  - **UNREAD / BUDGET-SKIPPED PAGES:** unread={d.get('unread_pages', [])}, ocr_skipped={d.get('ocr_skipped_due_to_budget', [])} "
                f"-> MUST set status=`partial` and disclose exact unread pages in `uncertainty`!"
            )
        if d.get("page_warnings"):
            for pw in d["page_warnings"][:8]:
                header_lines.append(f"  - Page {pw['pdf_page']} warning: {'; '.join(pw['warnings'])}")

    # Native section outline + elements catalog
    header_lines.extend(["", "## 1. Native Section Skeleton & Elements Catalog"])
    for d in docs:
        header_lines.append(f"### Document `[{d['doc_id']}]`: {d.get('detected_title', d['source_name'])}")
        header_lines.append("**Sections (preserve this exact native order):**")
        for s in d.get("sections", []):
            ref_tag = " *(reference list — excluded from main packet; query via query_index.py if needed)*" if _is_reference_section(s) else ""
            header_lines.append(f"- `{s['sec_id']}` (L{s['level']}, p.{s['page_start']}-{s['page_end']}, {s['char_count']} chars): **{s['heading']}**{ref_tag}")

        if d.get("detected_abbreviations"):
            abbr_str = "; ".join(f"`{a['abbreviation']}`={a['expansion']} ({a['anchor']})" for a in d["detected_abbreviations"][:35])
            header_lines.append(f"- **Detected Abbreviations:** {abbr_str}")
        if d.get("figures"):
            header_lines.append("- **Figures:**")
            for f in d["figures"][:25]:
                header_lines.append(f"  - {f['anchor']}: {f['caption'][:220]}")
        if d.get("equations"):
            header_lines.append("- **Equations:**")
            for eq in d["equations"][:20]:
                header_lines.append(f"  - {eq['anchor']}: {eq['text'][:180]}")
        if d.get("sample_size_signals"):
            # Highlight distinct sample-size counts across sections for instant conflict detection
            vals_by_sec: Dict[str, List[str]] = {}
            for sig in d["sample_size_signals"][:25]:
                vals_by_sec.setdefault(sig["sec_id"], []).append(f"{sig['match']} ({sig['anchor']})")
            if len(vals_by_sec) >= 2:
                header_lines.append("- **Sample-Size Signals Across Sections (check for Abstract vs. Methods/Table discrepancies):**")
                for sid, items in list(vals_by_sec.items())[:8]:
                    header_lines.append(f"  - `{sid}`: " + "; ".join(items[:4]))
        # R5 Quality-gated tables (never inject mangled word-sliced grids blindly!)
        md_tables = [
            t for t in d.get("tables", [])
            if (t.get("markdown") or t.get("visual_lines")) and t.get("sec_id") != "S_References"
        ]
        if md_tables:
            header_lines.append("- **Reconstructed Tables (quality-gated):**")
            for t in md_tables[:15]:
                tq = t.get("table_quality", "ok")
                q_badge = ""
                if tq == "reconstructed_multilevel_verify_raw":
                    q_badge = " **[MULTI-LEVEL / SPANNED CELLS — VERIFY RAW PAGE BEFORE CITING]**"
                elif tq == "degraded_verify_raw_page":
                    q_badge = " **[DEGRADED TABLE — VERIFY RAW PAGE; RAW VISUAL ROWS BELOW]**"
                header_lines.append(f"  - **{t['anchor']}** ({t.get('row_count', '?')}x{t.get('col_count', '?')}, quality=`{tq}`){q_badge}:")
                if tq == "degraded_verify_raw_page" or not t.get("markdown"):
                    for vl in (t.get("visual_lines") or [])[:30]:
                        header_lines.append(f"    - `{vl}`")
                else:
                    header_lines.append(t["markdown"])
                header_lines.append("")

    header_block = "\n".join(header_lines).strip() + "\n\n---\n\n"

    # R8: Collect section text units — split ultra-long single sections (> part_char_budget) along paragraph boundaries
    # and split giant individual paragraphs (> max_para_slice) preserving identical para_idx + exact char offset [offset a..b]!
    max_para_slice = max(4000, min(20000, part_char_budget - 2000))
    sec_units: List[Tuple[str, str]] = []
    total_body_chars = 0

    def _format_para_entries(p: Dict[str, Any]) -> List[Tuple[int, str]]:
        tags = []
        if p.get("ocr_confidence") is not None:
            tags.append(f"OCR conf={p['ocr_confidence']}")
        if p.get("continues_next"):
            tags.append("continues->next")
        txt = p["text"]
        if len(txt) <= max_para_slice:
            tag_str = f" [{' | '.join(tags)}]" if tags else ""
            return [(p["para_idx"], f"{p['anchor']}{tag_str}\n{txt}\n\n")]
        # Slice giant single paragraph without loss or overlap, keeping exact para_idx & [offset a..b]
        slices: List[Tuple[int, str]] = []
        total_len = len(txt)
        start = 0
        slice_num = 0
        while start < total_len:
            end = min(total_len, start + max_para_slice)
            if end < total_len:
                # Prefer breaking at newline or sentence/space boundary near end
                cut = max(txt.rfind("\n", start + max_para_slice // 2, end), txt.rfind(" ", start + max_para_slice // 2, end))
                if cut > start:
                    end = cut
            slice_num += 1
            stags = list(tags) + [f"offset {start}..{end}/{total_len}"]
            if end < total_len:
                stags.append("continues->next_slice")
            piece = f"{p['anchor']} [{' | '.join(stags)}]\n{txt[start:end]}\n\n"
            slices.append((p["para_idx"], piece))
            start = end
        return slices

    for d in docs:
        paras_by_sec: Dict[str, List[Dict[str, Any]]] = {}
        for p in d.get("paragraphs", []):
            paras_by_sec.setdefault(p["sec_id"], []).append(p)
        for s in d.get("sections", []):
            if _is_reference_section(s):
                continue
            sec_hdr = f"## [{d['doc_id']}] {s['sec_id']} — {s['heading']} (p.{s['page_start']}-{s['page_end']})\n\n"
            entries: List[Tuple[int, str]] = []
            for p in paras_by_sec.get(s["sec_id"], []):
                entries.extend(_format_para_entries(p))

            full_len = len(sec_hdr) + sum(len(e[1]) for e in entries)
            if full_len <= part_char_budget:
                block_txt = sec_hdr + "".join(e[1] for e in entries)
                sec_units.append((f"[{d['doc_id']}] {s['sec_id']} {s['heading']}", block_txt))
                total_body_chars += len(block_txt)
            else:
                # Split this single ultra-long section into sub-chunks along anchor-tagged paragraph slices
                sub_chunks: List[Tuple[int, int, str]] = []
                cur_pieces: List[str] = []
                cur_len = len(sec_hdr)
                p_lo: Optional[int] = None
                p_hi: Optional[int] = None
                for pidx, piece in entries:
                    if cur_pieces and (cur_len + len(piece) > part_char_budget):
                        sub_chunks.append((p_lo or pidx, p_hi or pidx, "".join(cur_pieces)))
                        cur_pieces = []
                        cur_len = len(sec_hdr)
                        p_lo = None
                    if p_lo is None:
                        p_lo = pidx
                    p_hi = pidx
                    cur_pieces.append(piece)
                    cur_len += len(piece)
                if cur_pieces:
                    sub_chunks.append((p_lo or 0, p_hi or 0, "".join(cur_pieces)))

                n_sub = len(sub_chunks)
                for si, (plo, phi, body) in enumerate(sub_chunks, start=1):
                    cont_note = f" *(continued from part {si - 1}/{n_sub})*" if si > 1 else ""
                    next_note = f"\n> *(section continues in next sub-part {si + 1}/{n_sub})*\n\n" if si < n_sub else ""
                    shdr = f"## [{d['doc_id']}] {s['sec_id']} — {s['heading']} (p.{s['page_start']}-{s['page_end']}, slice {si}/{n_sub}, ¶{plo}-¶{phi}){cont_note}\n\n"
                    block_txt = shdr + body + next_note
                    sec_units.append((f"[{d['doc_id']}] {s['sec_id']} slice {si}/{n_sub} (¶{plo}-¶{phi})", block_txt))
                    total_body_chars += len(block_txt)

    # Remove stale reading packets from earlier runs
    for old in work_dir.glob("reading_packet*.md"):
        old.unlink(missing_ok=True)

    written: List[Path] = []
    if total_body_chars <= single_packet_limit:
        p = work_dir / "reading_packet.md"
        p.write_text(header_block + "\n".join(txt for _, txt in sec_units), encoding="utf-8")
        written.append(p)
    else:
        # Multi-part split cleanly within part_char_budget (no oversized single-section overflows!)
        parts: List[Tuple[List[str], List[str]]] = []
        cur_labels: List[str] = []
        cur_txts: List[str] = []
        cur_len = 0
        for lbl, txt in sec_units:
            if cur_txts and (cur_len + len(txt) > part_char_budget):
                parts.append((cur_labels, cur_txts))
                cur_labels, cur_txts, cur_len = [], [], 0
            cur_labels.append(lbl)
            cur_txts.append(txt)
            cur_len += len(txt)
        if cur_txts:
            parts.append((cur_labels, cur_txts))

        idx_lines = [header_block.rstrip(), "", "## 2. Reading Packet Parts (Budget-Controlled Multi-Part Mode)", ""]
        unread_summary = []
        for d in docs:
            if d.get("unread_pages") or d.get("ocr_skipped_due_to_budget"):
                unread_summary.append(f"`[{d['doc_id']}]` unread_pages={d.get('unread_pages', [])}, ocr_skipped={d.get('ocr_skipped_due_to_budget', [])}")
        if unread_summary:
            idx_lines.append("- **UNREAD PAGES NOTICE:** " + "; ".join(unread_summary))
        for i, (lbls, txts) in enumerate(parts, start=1):
            pp = work_dir / f"reading_packet_part{i}.md"
            part_hdr = f"# Reading Packet Part {i}/{len(parts)} — `{plan.get('case_id', 'unknown_case')}`\n\n"
            content = part_hdr + "\n".join(txts)
            pp.write_text(content, encoding="utf-8")
            written.append(pp)
            idx_lines.append(f"- **Part {i}/{len(parts)} (`{pp.name}`, {len(content):,} chars actual):** {', '.join(lbls[:8])}")
        idx_path = work_dir / "reading_packet_index.md"
        idx_path.write_text("\n".join(idx_lines) + "\n", encoding="utf-8")
        written.insert(0, idx_path)

    return written


def main() -> int:
    parser = argparse.ArgumentParser(description="One-shot case inspection, dual-backend parsing, contract scaffold, and reading-packet builder.")
    parser.add_argument("--input-dir", default="/input", help="Input directory (default: /input)")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory (default: /app/work)")
    parser.add_argument("--case-json", default=None, help="Optional explicit case.json path")
    parser.add_argument("--task-md", default=None, help="Optional explicit task.md path")
    parser.add_argument("--files", nargs="*", default=None, help="Optional explicit source file paths")
    parser.add_argument("--ocr", choices=["auto", "always", "never"], default="auto", help="OCR policy")
    parser.add_argument("--single-packet-limit", type=int, default=36000, help="Max body chars for single reading_packet.md")
    parser.add_argument("--part-char-budget", type=int, default=26000, help="Target char budget per reading packet part")
    parser.add_argument("--time-budget-s", type=float, default=240.0, help="Wall-clock preprocessing budget passed to parse_and_index.py")
    parser.add_argument("--ocr-reserve-s", type=float, default=60.0, help="Stop new OCR pages when remaining preprocessing time <= reserve")
    parser.add_argument("--emit-skeleton", action="store_true", help="Optionally emit empty draft_skeleton.json (disabled by default to avoid empty placeholder leakage)")
    args = parser.parse_args()

    work_dir = Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    # Step 1: inspect_case.py
    ic_cmd = [sys.executable, str(SCRIPTS_DIR / "inspect_case.py"), "--input-dir", args.input_dir, "--work-dir", str(work_dir)]
    if args.case_json:
        ic_cmd += ["--case-json", args.case_json]
    if args.task_md:
        ic_cmd += ["--task-md", args.task_md]
    p1 = subprocess.run(ic_cmd, capture_output=True, text=True, timeout=60, check=False)
    if p1.returncode != 0:
        print(p1.stdout, file=sys.stderr)
        print(p1.stderr, file=sys.stderr)
        return p1.returncode

    # Step 2: parse_and_index.py (with R8 wall-clock budget guard so partial doc_index.json is always saved cleanly!)
    pi_cmd = [
        sys.executable, str(SCRIPTS_DIR / "parse_and_index.py"),
        "--input-dir", args.input_dir, "--work-dir", str(work_dir),
        "--ocr", args.ocr,
        "--time-budget-s", str(args.time_budget_s),
        "--ocr-reserve-s", str(args.ocr_reserve_s),
    ]
    if args.files:
        pi_cmd += ["--files"] + list(args.files)
    sub_timeout = int(max(90.0, args.time_budget_s + 45.0)) if args.time_budget_s > 0 else 600
    p2 = subprocess.run(pi_cmd, capture_output=True, text=True, timeout=sub_timeout, check=False)
    if p2.returncode != 0:
        print(p2.stdout, file=sys.stderr)
        print(p2.stderr, file=sys.stderr)
        return p2.returncode

    plan = common.load_json(work_dir / "case_plan.json")
    doc_index = common.load_json(work_dir / "doc_index.json")

    checklist_path, skeleton_path = write_contract_artifacts(plan, work_dir, emit_skeleton=args.emit_skeleton)
    packet_paths = build_reading_packets(
        plan, doc_index, work_dir,
        single_packet_limit=args.single_packet_limit,
        part_char_budget=args.part_char_budget,
    )

    # Compact, high-signal terminal summary (minimizes model turns & context waste)
    print(f"[prepare_case] READY | case_id={plan.get('case_id')} | lang={plan.get('target_output_language')}")
    print(f"  contract_checklist -> {checklist_path}")
    if skeleton_path:
        print(f"  draft_skeleton     -> {skeleton_path} (structural reference ONLY; fill from real text)")
    print(f"  reading_packets ({len(packet_paths)}):")
    for pp in packet_paths:
        print(f"    - {pp} ({pp.stat().st_size:,} bytes)")
    print("  documents:")
    for d in doc_index.get("documents", []):
        print(
            f"    * [{d['doc_id']}] {d['source_name']} | status={d['status']} | backend={d.get('backend')} "
            f"| pages={d['total_pages']} | sections={len(d.get('sections', []))} | tables={len(d.get('tables', []))} "
            f"| figs={len(d.get('figures', []))} | eqs={len(d.get('equations', []))} | abbrs={len(d.get('detected_abbreviations', []))}"
        )
        if d.get("error"):
            print(f"        ERROR: {d['error']}")
        if d.get("dual_page_numbering_detected"):
            print("        ALERT: Dual page numbering detected (pdf_page != printed_page).")
        if d.get("ocr_pages"):
            print(f"        ALERT: OCR applied on pages {d['ocr_pages']}.")
    if doc_index.get("label_mismatch_alerts"):
        print("  LABEL MISMATCH ALERTS:")
        for al in doc_index["label_mismatch_alerts"]:
            print(f"    ! {al['message']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

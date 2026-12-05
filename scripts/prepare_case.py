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


def write_contract_artifacts(
    plan: Dict[str, Any],
    work_dir: Path,
    emit_skeleton: bool = False,
    doc_index: Optional[Dict[str, Any]] = None,
) -> Tuple[Path, Optional[Path]]:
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

    # Compact Schema & Anchor Quick-Card (eliminates any need to read templates/*, examples/*, or scripts/*.py!)
    md.extend([
        "",
        "## Exact Anchor & Default Field Quick-Card (DO NOT inspect `templates/*`, `examples/*`, `references/*`, or `scripts/*.py`!)",
        "- **Anchor object:** `{\"anchor\": \"[doc_id] p.X §S ¶P\", \"doc_id\": \"...\", \"pdf_page\": X, \"sec_id\": \"S...\", \"para_idx\": P, \"verbatim_quote\": \"exact source-language span\"}` (omit `para_idx` only when quoting a whole reconstructed table row on `pdf_page`).",
        "- **`paper_card` (or `paper_cards[]` for multi-paper):** `title, authors, year, venue, research_question, data_and_materials, method_and_conditions, key_findings_summary, conclusions, limitations_and_boundaries` (each dimension: `{\"summary\": \"...\", \"epistemic_status\": \"reported|inferred_from_source|not_reported|cannot_determine|conflicting\", \"verification_mode\": \"machine_verified|source_grounded_interpretive|needs_human_review\", \"anchors\": [...]}`).",
        "- **`sections[]`:** `doc_id, sec_id, heading, level, page_start, page_end, purpose, summary, method_conditions, key_points, transition_to_next, anchors` — match the Core Sections list in `reading_packet*.md` in exact native order.",
        "- **`key_findings[]`:** `id, finding, quantitative_evidence, preconditions (non-empty list!), validity_boundary, epistemic_status, verification_mode, anchors`.",
        "- **`knowledge_points[]`:** `id, canonical_name (unique!), aliases, category, definition, units_or_domain, verification_mode, anchors`.",
        "- **No extra index probing needed:** Every anchor & verbatim span is already inline in `reading_packet*.md` as `[doc_id] p.X §S ¶P`. (If querying `doc_index.json` via Python, schema is `d['documents'][i]['paragraphs'][j]` with keys `pdf_page, sec_id, para_idx, anchor, text`.)",
        "- **Size & Turn Guardrail:** Keep `result.json` concise & high-density (**20–45 KB** for 1 paper, ≤ 65 KB for multi-paper) — NEVER write > 10 sections in one `write_file` call (prevents 16,384-token truncation); NEVER spend extra turns re-reading rendered Markdown after `finalize_notes.py` returns `rc=0`!",
    ])
    # v5.0 Auto Chunk Plan when total core sections > 12 (eliminates 16k output truncations by construction!)
    if doc_index and not strict:
        all_core_secs: List[Tuple[str, str]] = []
        for d in doc_index.get("documents", []):
            did = d.get("doc_id", "doc")
            for s in d.get("sections", []):
                sid = s.get("sec_id", "")
                hd = s.get("heading", "").lower()
                if sid != "S0" and not re.match(r"^(?:\d+\.?\s*)?(?:references|bibliography|acknowledg|参考文献|致谢)", hd):
                    all_core_secs.append((did, sid))
        if len(all_core_secs) > 12:
            chunk_size = 10
            sec_chunks: List[str] = []
            md.extend([
                "",
                f"### AUTO CHUNK WRITE PLAN ({len(all_core_secs)} core sections detected — MANDATORY to prevent 16k truncation!)",
                "- Write compact chunk files (≤ 10 sections / ≤ 15 KB per `write_file`) and merge cleanly in 1 command via `merge_chunks.py`:",
                "  1. `/app/work/chunk_meta.json`: `case_id, status, status_reason, executive_summary, paper_card(s), comparison, unreported_items, conflicts, sources, uncertainty, change_records`",
            ])
            c_idx = 1
            for start in range(0, len(all_core_secs), chunk_size):
                batch = all_core_secs[start:start + chunk_size]
                cname = f"/app/work/chunk_sec_{c_idx}.json"
                sec_chunks.append(cname)
                first_s = f"{batch[0][0]}:{batch[0][1]}"
                last_s = f"{batch[-1][0]}:{batch[-1][1]}"
                md.append(f"  {c_idx + 1}. `{cname}`: `{{\"sections\": [...]}}` covering `{len(batch)}` sections (`{first_s}` → `{last_s}`)")
                c_idx += 1
            md.append(f"  {c_idx + 1}. `/app/work/chunk_findings.json`: `{{\"key_findings\": [...], \"knowledge_points\": [...]}}`")
            all_c = " ".join(["/app/work/chunk_meta.json"] + sec_chunks + ["/app/work/chunk_findings.json"])
            md.append(f"- **Merge in 1 call:** `python3 \"$SKILL_DIR/scripts/merge_chunks.py\" --inputs {all_c} --out /app/output/result.json`")
    if not strict:
        md.extend([
            "",
            "### Minimal Valid Top-Level Shape (`result.json` — Open Contract)",
            "```json",
            f'{{"case_id": "{case_id}", "status": "completed", "status_reason": "...", "executive_summary": "...",',
            ' "paper_card": {"title": "...", "authors": [...], "year": "...", "venue": "...",',
            '   "research_question": {"summary": "...", "epistemic_status": "reported", "verification_mode": "machine_verified", "anchors": [...]},',
            '   "data_and_materials": {...}, "method_and_conditions": {...}, "key_findings_summary": {...}, "conclusions": {...}, "limitations_and_boundaries": {...}},',
            ' "sections": [{"doc_id": "...", "sec_id": "S1", "heading": "...", "level": 1, "page_start": 1, "page_end": 2, "purpose": "...", "summary": "...", "key_points": [...], "anchors": [...]}],',
            ' "key_findings": [{"id": "F1", "finding": "...", "quantitative_evidence": "...", "preconditions": ["..."], "validity_boundary": "...", "epistemic_status": "reported", "verification_mode": "machine_verified", "anchors": [...]}],',
            ' "knowledge_points": [{"id": "KP1", "canonical_name": "...", "aliases": [...], "category": "method", "definition": "...", "verification_mode": "machine_verified", "anchors": [...]}],',
            ' "unreported_items": [{"item": "...", "epistemic_status": "not_reported", "searched_probes": [...], "impact_note": "..."}],',
            ' "conflicts": [], "sources": [{"doc_id": "...", "pdf_page": 1}], "uncertainty": [], "change_records": []}',
            "```",
            "*(For multi-paper packs, replace `paper_card` with `paper_cards: [...]` — 1 entry per paper — and optionally include `comparison`.)*",
        ])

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
    part_char_budget: int = 14500,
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
        if d.get("figure_formula_gaps"):
            header_lines.append("  - **FIGURE/FORMULA EXTRACTION GAPS (disclose in `uncertainty`; never estimate curve-only numbers as exact!):**")
            for gap in d["figure_formula_gaps"][:6]:
                header_lines.append(f"    - {gap}")
        preview_imgs = [p["preview_image"] for p in d.get("pages", []) if p.get("preview_image")]
        if preview_imgs:
            header_lines.append(f"  - **RENDERED PAGE PREVIEWS (for visual/OCR inspection):** {', '.join(preview_imgs[:6])}")
        if d.get("page_warnings"):
            for pw in d["page_warnings"][:8]:
                header_lines.append(f"  - Page {pw['pdf_page']} warning: {'; '.join(pw['warnings'])}")

    # Native section outline + elements catalog
    header_lines.extend(["", "## 1. Native Section Skeleton & Elements Catalog"])
    for d in docs:
        header_lines.append(f"### Document `[{d['doc_id']}]`: {d.get('detected_title', d['source_name'])}")
        core_sec_ids = [
            s["sec_id"] for s in d.get("sections", [])
            if s["sec_id"] != "S0"
            and not re.match(r"^(?:\d+\.?\s*)?(?:references|bibliography|acknowledg|参考文献|致谢)", s["heading"].lower())
        ]
        header_lines.append(f"**Core Sections Checked for Coverage ({len(core_sec_ids)} — excludes S0, Acknowledgements, References):** `{', '.join(core_sec_ids)}`")
        header_lines.append("**All Detected Sections (preserve native order):**")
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
                    q_badge = " *(note: contains merged/spanned body cell marked `[spans cols ...]`; otherwise intact)*"
                elif tq == "degraded_verify_raw_page":
                    q_badge = " **[DEGRADED TABLE — VERIFY RAW PAGE; RAW VISUAL ROWS BELOW]**"
                cap_txt = f" — {t['caption'][:140]}" if t.get("caption") else ""
                header_lines.append(f"  - **{t['anchor']}** ({t.get('row_count', '?')}x{t.get('col_count', '?')}, quality=`{tq}`){q_badge}{cap_txt}:")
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
        if len(parts) > 6:
            idx_lines.append(
                f"- **ULTRA-LONG PAPER BUDGET TIP ({len(parts)} parts):** Read Abstract / Intro / Methods / Results / Conclusion parts first; "
                "use `query_index.py --search` or `--section` for dense appendices instead of reading every appendix part sequentially; "
                "write `/app/output/result.json` and run `finalize_notes.py` well before Turn 38!"
            )
        for i, (lbls, txts) in enumerate(parts, start=1):
            pp = work_dir / f"reading_packet_part{i}.md"
            part_hdr = f"# Reading Packet Part {i}/{len(parts)} — `{plan.get('case_id', 'unknown_case')}`\n\n"
            content = part_hdr + "\n".join(txts)
            pp.write_text(content, encoding="utf-8")
            written.append(pp)
            # Never truncate section listing per part! Show full range and all section IDs so no section looks missing.
            idx_lines.append(f"- **Part {i}/{len(parts)} (`{pp.name}`, {len(content):,} chars, {len(lbls)} sections):** {', '.join(lbls)}")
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
    parser.add_argument("--config", default=None, help="Optional reusable parser config JSON (e.g. templates/parser_config.default.json)")
    parser.add_argument("--ocr", choices=["auto", "always", "never"], default=None, help="OCR policy")
    parser.add_argument("--single-packet-limit", type=int, default=None, help="Max body chars for single reading_packet.md")
    parser.add_argument("--part-char-budget", type=int, default=None, help="Target char budget per reading packet part (fits 1 read_file call with line prefixes)")
    parser.add_argument("--time-budget-s", type=float, default=None, help="Wall-clock preprocessing budget passed to parse_and_index.py")
    parser.add_argument("--ocr-reserve-s", type=float, default=None, help="Stop new OCR pages when remaining preprocessing time <= reserve")
    parser.add_argument("--emit-skeleton", action="store_true", help="Optionally emit empty draft_skeleton.json (disabled by default to avoid empty placeholder leakage)")
    args = parser.parse_args()

    cfg: Dict[str, Any] = {}
    if args.config and Path(args.config).exists():
        cfg = common.load_json(Path(args.config))
    ocr_mode = args.ocr if args.ocr is not None else str(cfg.get("ocr_mode", "auto"))
    single_packet_limit = args.single_packet_limit if args.single_packet_limit is not None else int(cfg.get("single_packet_limit", 36000))
    part_char_budget = args.part_char_budget if args.part_char_budget is not None else int(cfg.get("part_char_budget", 14500))
    time_budget_s = args.time_budget_s if args.time_budget_s is not None else float(cfg.get("time_budget_s", 240.0))
    ocr_reserve_s = args.ocr_reserve_s if args.ocr_reserve_s is not None else float(cfg.get("ocr_reserve_s", 60.0))

    work_dir = Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    # Step 1: inspect_case.py
    ic_cmd = [sys.executable, str(SCRIPTS_DIR / "inspect_case.py"), "--input-dir", args.input_dir, "--work-dir", str(work_dir)]
    if args.case_json:
        ic_cmd += ["--case-json", args.case_json]
    if args.task_md:
        ic_cmd += ["--task-md", args.task_md]
    p1 = subprocess.run(ic_cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=common.subprocess_utf8_env(), timeout=60, check=False)
    if p1.returncode != 0:
        print(p1.stdout, file=sys.stderr)
        print(p1.stderr, file=sys.stderr)
        return p1.returncode

    # Step 2: parse_and_index.py (with R8 wall-clock budget guard so partial doc_index.json is always saved cleanly!)
    pi_cmd = [
        sys.executable, str(SCRIPTS_DIR / "parse_and_index.py"),
        "--input-dir", args.input_dir, "--work-dir", str(work_dir),
        "--ocr", ocr_mode,
        "--time-budget-s", str(time_budget_s),
        "--ocr-reserve-s", str(ocr_reserve_s),
    ]
    if args.config:
        pi_cmd += ["--config", args.config]
    if args.files:
        pi_cmd += ["--files"] + list(args.files)
    sub_timeout = int(max(90.0, time_budget_s + 45.0)) if time_budget_s > 0 else 600
    p2 = subprocess.run(pi_cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=common.subprocess_utf8_env(), timeout=sub_timeout, check=False)
    if p2.returncode != 0:
        print(p2.stdout, file=sys.stderr)
        print(p2.stderr, file=sys.stderr)
        return p2.returncode

    plan = common.load_json(work_dir / "case_plan.json")
    doc_index = common.load_json(work_dir / "doc_index.json")

    checklist_path, skeleton_path = write_contract_artifacts(plan, work_dir, emit_skeleton=args.emit_skeleton, doc_index=doc_index)
    packet_paths = build_reading_packets(
        plan, doc_index, work_dir,
        single_packet_limit=single_packet_limit,
        part_char_budget=part_char_budget,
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

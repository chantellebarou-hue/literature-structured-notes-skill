#!/usr/bin/env python3
"""Stage 5 (v2.0): Zero-false-positive, deep-contract & scientific-quality verifier.

Audits /app/output/result.json (and companion output files) WITHOUT mutating result.json:
  1. Deep recursive output_contract compliance (nested properties, items, enums, additionalProperties)
  2. Native section alignment & order fidelity vs /app/work/doc_index.json
  3. Recursive evidence anchor existence (supports single pages & page ranges p.X-Y)
  4. 4-tier quote verification (exact, normalized, ellipsis-bridged, compact/table-tolerant)
     across sliding paragraph windows + page ranges + automatic whole-doc relocation hints
  5. Numeric/metric grounding against cited source blocks
  6. Scientific quality gates: 6-dimension coverage, precondition-binding rate, KP deduplication,
     epistemic honesty (OCR/encrypted/label mismatch), and companion Markdown cross-file check
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402


ANCHOR_STR_RE = re.compile(
    r"\[([^\]]+)\]\s*p\.(\d+)(?:-(\d+))?(?:\([^)]*\))?(?:\s*§([^\s¶(]+))?(?:\s*¶(\d+))?"
)

JSON_TYPE_MAP = {
    "string": str,
    "array": list,
    "object": dict,
    "boolean": bool,
    "integer": int,
    "number": (int, float),
    "null": type(None),
}


def _check_json_type(val: Any, type_spec: Any) -> bool:
    if isinstance(type_spec, list):
        allowed = [str(t).strip() for t in type_spec if str(t).strip()]
    elif isinstance(type_spec, str):
        allowed = [t.strip() for t in type_spec.split("|") if t.strip()]
    else:
        return True
    for t in allowed:
        if t == "integer":
            if isinstance(val, int) and not isinstance(val, bool):
                return True
        elif t == "number":
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return True
        elif t in JSON_TYPE_MAP:
            if isinstance(val, JSON_TYPE_MAP[t]):
                return True
        else:
            return True
    return False


def _strip_table_pipes(text: str) -> str:
    """Flatten Markdown pipe-table delimiters so table-row quotes match extracted PDF table text."""
    return re.sub(r"\s*\|\s*", " ", text or "").strip()


def _match_quote_in_text(quote: str, target_text: str) -> Optional[str]:
    """Match quote against target_text using 4 progressive verification tiers (table-pipe tolerant)."""
    if not quote or not target_text:
        return None
    q_raw = quote.strip().strip('"“”\'‘’')
    if not q_raw:
        return None

    # Tier 1: Exact substring
    if q_raw in target_text:
        return "exact"

    # Tier 2: Normalized match (ligatures, hyphenation, quotes, whitespace, CJK spacing)
    q_norm = common.normalize_for_match(q_raw)
    t_norm = common.normalize_for_match(target_text)
    if q_norm and q_norm in t_norm:
        return "normalized_exact"

    # Tier 2b: Table-pipe flattened normalized match (e.g. "| SC-15 | 15 | 14.2 |" vs "SC-15 15 14.2")
    if "|" in q_raw or "|" in target_text:
        q_flat = common.normalize_for_match(_strip_table_pipes(q_raw))
        t_flat = common.normalize_for_match(_strip_table_pipes(target_text))
        if q_flat and q_flat in t_flat:
            return "normalized_exact"

    # Tier 3: Ellipsis-bridged multi-segment ordered match
    segments = common.split_ellipsis_segments(q_raw)
    if len(segments) >= 2:
        cursor = 0
        all_found = True
        for seg in segments:
            s_norm = common.normalize_for_match(_strip_table_pipes(seg))
            if not s_norm:
                continue
            pos = t_norm.find(s_norm, cursor)
            if pos == -1:
                all_found = False
                break
            cursor = pos + len(s_norm)
        if all_found:
            return "ellipsis_verified"

    # Tier 4: Punctuation-tolerant compact alphanumeric match (handles PDF math/spacing/hyphen variants)
    q_comp = common.normalize_alnum_compact(_strip_table_pipes(q_raw))
    t_comp = common.normalize_alnum_compact(_strip_table_pipes(target_text))
    if len(q_comp) >= 12 and q_comp in t_comp:
        return "compact_verified"

    if len(segments) >= 2:
        cursor = 0
        all_found = True
        for seg in segments:
            s_comp = common.normalize_alnum_compact(_strip_table_pipes(seg))
            if len(s_comp) < 4:
                continue
            pos = t_comp.find(s_comp, cursor)
            if pos == -1:
                all_found = False
                break
            cursor = pos + len(s_comp)
        if all_found:
            return "ellipsis_compact_verified"

    return None


class IndexLookup:
    """Fast lookup helper built from doc_index.json."""

    def __init__(self, doc_index: Dict[str, Any]) -> None:
        self.docs: Dict[str, Dict[str, Any]] = {}
        self.doc_order: List[str] = []
        self.page_text: Dict[Tuple[str, int], str] = {}
        self.para_map: Dict[Tuple[str, int], Dict[str, Any]] = {}
        self.sec_ids: Dict[str, set[str]] = {}
        self.sec_headings_norm: Dict[str, Dict[str, str]] = {}
        self.printed_to_pdf: Dict[Tuple[str, str], List[int]] = defaultdict(list)

        for d in doc_index.get("documents", []):
            did = d["doc_id"]
            self.docs[did] = d
            self.doc_order.append(did)
            self.sec_ids[did] = set()
            self.sec_headings_norm[did] = {}
            for s in d.get("sections", []):
                self.sec_ids[did].add(s["sec_id"].lower())
                if s.get("original_number"):
                    self.sec_ids[did].add(str(s["original_number"]).lower())
                    self.sec_ids[did].add(f"s{s['original_number']}".lower())
                self.sec_headings_norm[did][common.normalize_for_match(s["heading"])] = s["sec_id"]
            page_buf: Dict[int, List[str]] = defaultdict(list)
            for p in d.get("paragraphs", []):
                self.para_map[(did, p["para_idx"])] = p
                page_buf[p["pdf_page"]].append(p["text"])
            # Also include reconstructed Markdown tables on their page for quote matching
            for t in d.get("tables", []):
                if t.get("markdown") and t.get("pdf_page"):
                    page_buf[int(t["pdf_page"])].append(t["markdown"])
            for pg_meta in d.get("pages", []):
                pg = pg_meta["pdf_page"]
                pp = pg_meta.get("printed_page")
                if pp:
                    self.printed_to_pdf[(did, str(pp))].append(pg)
                hf = pg_meta.get("running_headers_footers", [])
                self.page_text[(did, pg)] = "\n\n".join(page_buf.get(pg, []) + hf)

    def resolve_doc_id(self, raw_doc: Optional[str]) -> Optional[str]:
        if raw_doc:
            if raw_doc in self.docs:
                return raw_doc
            low = raw_doc.lower().strip()
            for did, d in self.docs.items():
                if did.lower() == low or d.get("source_name", "").lower() == low or Path(raw_doc).stem.lower() == did.lower():
                    return did
        if len(self.doc_order) == 1:
            return self.doc_order[0]
        return None

    def find_quote_anywhere(self, quote: str, preferred_doc: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Search all paragraphs, sliding windows, and pages to relocate a drifted quote."""
        search_docs = [preferred_doc] if (preferred_doc and preferred_doc in self.docs) else self.doc_order
        for did in search_docs:
            d = self.docs[did]
            paras = d.get("paragraphs", [])
            for p in paras:
                tier = _match_quote_in_text(quote, p["text"])
                if tier:
                    return {
                        "doc_id": did,
                        "pdf_page": p["pdf_page"],
                        "printed_page": p.get("printed_page"),
                        "sec_id": p["sec_id"],
                        "para_idx": p["para_idx"],
                        "anchor": p["anchor"],
                        "match_tier": tier,
                    }
            # Adjacent 2-paragraph window (cross-paragraph / cross-column quote)
            for idx in range(len(paras) - 1):
                joined = paras[idx]["text"] + "\n" + paras[idx + 1]["text"]
                tier = _match_quote_in_text(quote, joined)
                if tier:
                    p = paras[idx]
                    return {
                        "doc_id": did,
                        "pdf_page": p["pdf_page"],
                        "printed_page": p.get("printed_page"),
                        "sec_id": p["sec_id"],
                        "para_idx": p["para_idx"],
                        "anchor": p["anchor"],
                        "match_tier": tier,
                    }
            for pg_num in range(1, d.get("total_pages", 0) + 1):
                tier = _match_quote_in_text(quote, self.page_text.get((did, pg_num), ""))
                if tier:
                    return {
                        "doc_id": did,
                        "pdf_page": pg_num,
                        "printed_page": None,
                        "sec_id": None,
                        "para_idx": None,
                        "anchor": f"[{did}] p.{pg_num}",
                        "match_tier": tier,
                    }
        return None


def _validate_recursive_schema(val: Any, schema: Any, path: str, errors: List[str], warnings: List[str], depth: int = 0) -> None:
    """Deep recursive JSON Schema / contract validator (object properties, required, items, enums, additionalProperties)."""
    if depth > 8 or not isinstance(schema, dict):
        return
    if "type" in schema and val is not None:
        if not _check_json_type(val, schema["type"]):
            errors.append(f"Contract type mismatch at {path}: expected {schema['type']}, got {type(val).__name__}.")
            return
    if isinstance(schema.get("enum"), list) and val is not None:
        if val not in schema["enum"]:
            errors.append(f"Contract enum mismatch at {path}: '{val}' not in {schema['enum']}.")

    if isinstance(val, dict):
        req = schema.get("required") or schema.get("required_fields") or []
        if isinstance(req, list):
            for k in req:
                if isinstance(k, str) and k not in val:
                    errors.append(f"Missing required nested field '{path}.{k}'.")
        props = schema.get("properties") or schema.get("fields")
        if isinstance(props, dict):
            if schema.get("additionalProperties") is False:
                extras = sorted(set(val.keys()) - set(props.keys()))
                if extras:
                    errors.append(f"Strict additionalProperties=false at {path} forbids keys: {extras}.")
            for k, sub_schema in props.items():
                if k in val and isinstance(sub_schema, dict):
                    _validate_recursive_schema(val[k], sub_schema, f"{path}.{k}", errors, warnings, depth + 1)
    elif isinstance(val, list):
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for idx, item in enumerate(val[:50]):
                _validate_recursive_schema(item, item_schema, f"{path}[{idx}]", errors, warnings, depth + 1)


def audit_contract(
    result_data: Dict[str, Any],
    case_plan: Dict[str, Any],
    output_dir: Path,
) -> Dict[str, Any]:
    """Validate result.json (including deep nested schemas) and companion files against case.json output_contract."""
    errors: List[str] = []
    warnings: List[str] = []
    contract = case_plan.get("output_contract", {})
    expected_case_id = case_plan.get("case_id")

    if expected_case_id and expected_case_id != "unknown_case":
        actual_cid = result_data.get("case_id")
        if actual_cid != expected_case_id:
            errors.append(f"case_id mismatch: expected '{expected_case_id}', got '{actual_cid}'.")

    strict_extra = bool(contract.get("strict_additional_properties"))
    req_fields = contract.get("required_fields", [])
    opt_fields = contract.get("optional_fields", [])
    field_types = contract.get("field_types", {})
    field_enums = contract.get("field_enums", {})

    for fname in req_fields:
        if fname not in result_data:
            errors.append(f"Missing required output_contract field: '{fname}'.")
        elif result_data[fname] is None:
            warnings.append(f"Required output_contract field '{fname}' is null.")

    for fname, ftype in field_types.items():
        if fname in result_data and result_data[fname] is not None:
            if not _check_json_type(result_data[fname], ftype):
                errors.append(f"Field '{fname}' type mismatch: expected '{ftype}', got '{type(result_data[fname]).__name__}'.")

    for fname, enum_vals in field_enums.items():
        if fname in result_data and result_data[fname] not in enum_vals:
            errors.append(f"Field '{fname}' value '{result_data[fname]}' not in allowed enum {enum_vals}.")

    allowed_keys = set(req_fields) | set(opt_fields) | set(field_types.keys())
    if strict_extra and allowed_keys:
        extras = sorted(set(result_data.keys()) - allowed_keys)
        if extras:
            errors.append(f"Strict output_contract (additionalProperties=false) forbids extra top-level keys: {extras}.")

    # Deep recursive validation if raw_contract contains nested schema objects
    raw_contract = contract.get("raw_contract")
    if isinstance(raw_contract, dict):
        primary_schema = None
        for nk in ("result_json", "result_schema", "schema", "json_schema", "result"):
            if isinstance(raw_contract.get(nk), dict) and ("properties" in raw_contract[nk] or "required" in raw_contract[nk]):
                primary_schema = raw_contract[nk]
                break
        if primary_schema is None and ("properties" in raw_contract or "required" in raw_contract):
            primary_schema = raw_contract
        if primary_schema:
            rec_errs: List[str] = []
            _validate_recursive_schema(result_data, primary_schema, "$", rec_errs, warnings)
            for re_msg in rec_errs:
                if re_msg not in errors:
                    errors.append(re_msg)

    # Runtime contract baseline fields (respect strict schema if contract explicitly omitted them)
    for bfield in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if bfield not in result_data:
            if strict_extra and allowed_keys and bfield not in allowed_keys:
                warnings.append(f"Runtime field '{bfield}' omitted to comply with strict additionalProperties=false contract.")
            else:
                errors.append(f"Missing runtime-contract required field: '{bfield}'.")

    # Verify required output files exist and are non-empty (cross-platform /app/output/ mapping)
    missing_files: List[str] = []
    for fref in contract.get("required_files", []):
        fref_posix = str(fref).replace("\\", "/")
        if fref_posix.startswith("/app/output/"):
            cand = output_dir / fref_posix[len("/app/output/"):]
        else:
            p = Path(fref)
            if p.is_absolute():
                cand = p if p.exists() else (output_dir / p.name)
            else:
                cand = output_dir / fref
        if not cand.exists() or cand.stat().st_size == 0:
            missing_files.append(fref)
            errors.append(f"Required output file missing or empty: '{fref}' (checked {cand}).")

    # Check editable office/diagram previews
    if output_dir.exists():
        for p in output_dir.rglob("*"):
            if p.is_file() and p.suffix.lower() in (".docx", ".pptx", ".xlsx"):
                has_preview = any((p.parent / f"{p.stem}{ext}").exists() for ext in (".pdf", ".png")) or bool(list(p.parent.glob(f"{p.stem}*.png")))
                if not has_preview:
                    warnings.append(f"Editable Office artifact '{p.name}' has no rendered PDF/PNG preview alongside it.")

    return {
        "contract_ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "missing_files": missing_files,
    }


def _parse_page_bounds(obj: Dict[str, Any], anc_match: Optional[re.Match[str]]) -> Tuple[Optional[int], Optional[int]]:
    """Extract (page_start, page_end) supporting int, 'p.2-4', [2,3], page_start/page_end."""
    p_start = obj.get("pdf_page")
    if p_start is None:
        p_start = obj.get("page")
    if p_start is None:
        p_start = obj.get("page_number")
    if p_start is None:
        p_start = obj.get("page_start")
    p_end = obj.get("page_end")

    pages_field = obj.get("pages") or obj.get("page_range")
    if p_start is None and pages_field is not None:
        if isinstance(pages_field, list) and pages_field:
            nums = [int(x) for x in pages_field if isinstance(x, int) or (isinstance(x, str) and x.isdigit())]
            if nums:
                p_start, p_end = min(nums), max(nums)
        elif isinstance(pages_field, str):
            m_rng = re.search(r"(\d+)\s*[-–~]\s*(\d+)", pages_field)
            if m_rng:
                p_start, p_end = int(m_rng.group(1)), int(m_rng.group(2))
            else:
                m_one = re.search(r"\d+", pages_field)
                if m_one:
                    p_start = int(m_one.group(0))

    if isinstance(p_start, str):
        m_rng = re.search(r"(\d+)\s*[-–~]\s*(\d+)", p_start)
        if m_rng:
            p_start, p_end = int(m_rng.group(1)), int(m_rng.group(2))
        else:
            m_one = re.search(r"\d+", p_start)
            p_start = int(m_one.group(0)) if m_one else None

    if isinstance(p_end, str):
        m_e = re.search(r"\d+", p_end)
        p_end = int(m_e.group(0)) if m_e else None

    if p_start is None and anc_match:
        p_start = int(anc_match.group(2))
        if anc_match.group(3):
            p_end = int(anc_match.group(3))

    if isinstance(p_start, int) and (not isinstance(p_end, int) or p_end < p_start):
        p_end = p_start
    return (p_start if isinstance(p_start, int) else None), (p_end if isinstance(p_end, int) else None)


def _extract_anchors_recursive(obj: Any, path: str = "$") -> List[Dict[str, Any]]:
    """Recursively discover anchor objects and inline canonical anchor strings in any JSON structure."""
    found: List[Dict[str, Any]] = []

    if isinstance(obj, dict):
        has_page = any(k in obj for k in ("pdf_page", "page", "page_number", "page_start", "pages", "page_range"))
        has_quote = any(k in obj for k in ("quote", "verbatim_quote", "excerpt", "evidence_quote", "source_quote"))
        has_anchor_str = isinstance(obj.get("anchor") or obj.get("source_anchor") or obj.get("location"), str)
        if has_page or has_quote or has_anchor_str:
            anc_str = obj.get("anchor") or obj.get("source_anchor") or obj.get("location") or ""
            m_str = ANCHOR_STR_RE.search(anc_str) if isinstance(anc_str, str) else None
            doc_id = obj.get("doc_id") or obj.get("source_doc") or (m_str.group(1) if m_str else None)
            pdf_page, pdf_page_end = _parse_page_bounds(obj, m_str)
            sec_id = obj.get("sec_id") or obj.get("section_id") or obj.get("section") or (m_str.group(4) if m_str else None)
            para_idx = obj.get("para_idx") or obj.get("paragraph_id") or obj.get("paragraph")
            if para_idx is None and m_str and m_str.group(5):
                para_idx = int(m_str.group(5))
            quote = obj.get("verbatim_quote") or obj.get("quote") or obj.get("evidence_quote") or obj.get("source_quote") or obj.get("excerpt")
            if isinstance(para_idx, str):
                m_pi = re.search(r"\d+", para_idx)
                para_idx = int(m_pi.group(0)) if m_pi else None

            if pdf_page is not None or quote or m_str:
                found.append({
                    "json_path": path,
                    "doc_id": doc_id,
                    "pdf_page": pdf_page,
                    "pdf_page_end": pdf_page_end,
                    "printed_page": obj.get("printed_page"),
                    "sec_id": str(sec_id) if sec_id is not None else None,
                    "para_idx": para_idx if isinstance(para_idx, int) else None,
                    "quote": quote if isinstance(quote, str) else None,
                    "raw_anchor": anc_str if isinstance(anc_str, str) else None,
                })

        for k, v in obj.items():
            if k in ("anchor", "source_anchor", "location") and (has_page or has_quote):
                continue
            found.extend(_extract_anchors_recursive(v, f"{path}.{k}"))

    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            found.extend(_extract_anchors_recursive(item, f"{path}[{i}]"))

    elif isinstance(obj, str):
        for m in ANCHOR_STR_RE.finditer(obj):
            p1 = int(m.group(2))
            p2 = int(m.group(3)) if m.group(3) else p1
            found.append({
                "json_path": path,
                "doc_id": m.group(1),
                "pdf_page": p1,
                "pdf_page_end": p2,
                "printed_page": None,
                "sec_id": m.group(4),
                "para_idx": int(m.group(5)) if m.group(5) else None,
                "quote": None,
                "raw_anchor": m.group(0),
            })

    return found


def audit_anchors_and_quotes(result_data: Dict[str, Any], lookup: IndexLookup) -> Dict[str, Any]:
    """Verify every discovered anchor and verbatim quote against doc_index.json (page-range & cross-para aware)."""
    anchors = _extract_anchors_recursive(result_data)
    errors: List[str] = []
    warnings: List[str] = []
    relocation_hints: List[Dict[str, Any]] = []

    total_anchors = len(anchors)
    valid_anchors = 0
    total_quotes = 0
    verified_quotes = 0
    tier_counts: Dict[str, int] = defaultdict(int)

    for item in anchors:
        jpath = item["json_path"]
        did = lookup.resolve_doc_id(item["doc_id"])
        anchor_ok = True

        if did is None:
            anchor_ok = False
            errors.append(f"Anchor at {jpath}: unknown doc_id '{item['doc_id']}' (available: {lookup.doc_order}).")
            continue

        doc = lookup.docs[did]
        total_pages = doc.get("total_pages", 0)
        pg = item["pdf_page"]
        pg_end = item.get("pdf_page_end") or pg
        para_idx = item["para_idx"]
        sec_id = item["sec_id"]

        if pg is not None and (pg < 1 or pg > total_pages):
            anchor_ok = False
            mapped_pdfs = lookup.printed_to_pdf.get((did, str(pg)), [])
            hint = f" (Hint: printed page {pg} maps to pdf_page {mapped_pdfs}!)" if mapped_pdfs else ""
            errors.append(f"Anchor at {jpath}: pdf_page={pg} out of range [1..{total_pages}] for doc '{did}'.{hint}")
        if pg_end is not None and (pg_end < 1 or pg_end > total_pages):
            warnings.append(f"Anchor at {jpath}: page_end={pg_end} exceeds total_pages={total_pages}; clamped to {total_pages}.")
            pg_end = min(total_pages, max(1, pg_end))

        if para_idx is not None:
            prec = lookup.para_map.get((did, para_idx))
            if prec is None:
                anchor_ok = False
                errors.append(f"Anchor at {jpath}: para_idx={para_idx} does not exist in doc '{did}'.")
            elif pg is not None and not (pg <= prec["pdf_page"] <= (pg_end or pg)):
                anchor_ok = False
                errors.append(
                    f"Anchor at {jpath}: para_idx={para_idx} is on pdf_page={prec['pdf_page']}, outside cited p.{pg}-{pg_end} (true anchor: {prec['anchor']})."
                )

        if sec_id:
            sec_clean = sec_id.strip().lstrip("§").lower()
            sec_norm = common.normalize_for_match(sec_id)
            if sec_clean not in lookup.sec_ids[did] and sec_norm not in lookup.sec_headings_norm[did]:
                if not any(sec_norm in h for h in lookup.sec_headings_norm[did]):
                    warnings.append(f"Anchor at {jpath}: section '{sec_id}' not matched in extracted section tree of '{did}'.")

        quote = item.get("quote")
        if quote and quote.strip():
            total_quotes += 1
            compact_len = len(common.normalize_alnum_compact(quote))
            if compact_len < 6:
                warnings.append(f"Quote at {jpath} is very short ('{quote[:40]}'); consider a slightly longer verbatim span.")

            tier: Optional[str] = None
            # 1) Cited paragraph + sliding window [-1, +2] for cross-paragraph/column splits
            if para_idx is not None and (did, para_idx) in lookup.para_map:
                tier = _match_quote_in_text(quote, lookup.para_map[(did, para_idx)]["text"])
                if not tier:
                    window_txt = "\n".join(
                        lookup.para_map[(did, k)]["text"]
                        for k in (para_idx - 1, para_idx, para_idx + 1, para_idx + 2)
                        if (did, k) in lookup.para_map
                    )
                    tier = _match_quote_in_text(quote, window_txt)
            # 2) Full cited page range [pg..pg_end] (handles cross-page quotes without false positives!)
            if not tier and pg is not None:
                hi = min(total_pages, max(pg, pg_end or pg))
                range_txt = "\n\n".join(lookup.page_text.get((did, pnum), "") for pnum in range(pg, hi + 1))
                tier = _match_quote_in_text(quote, range_txt)

            if tier:
                verified_quotes += 1
                tier_counts[tier] += 1
            else:
                anchor_ok = False
                reloc = lookup.find_quote_anywhere(quote, preferred_doc=did)
                if reloc:
                    relocation_hints.append({
                        "json_path": jpath,
                        "cited": f"[{did}] p.{pg}{f'-{pg_end}' if pg_end != pg else ''} ¶{para_idx}",
                        "found_at": reloc["anchor"],
                        "fix_pdf_page": reloc["pdf_page"],
                        "fix_sec_id": reloc["sec_id"],
                        "fix_para_idx": reloc["para_idx"],
                        "match_tier": reloc["match_tier"],
                        "quote_preview": quote[:100],
                    })
                    errors.append(
                        f"Quote page/block mismatch at {jpath}: not on cited p.{pg} ¶{para_idx}, "
                        f"FOUND at {reloc['anchor']} ({reloc['match_tier']}). Fix -> pdf_page={reloc['pdf_page']}, sec_id={reloc['sec_id']}, para_idx={reloc['para_idx']}."
                    )
                else:
                    errors.append(
                        f"Unverified quote at {jpath} (cited [{did}] p.{pg} ¶{para_idx}): not found anywhere in indexed document. "
                        f"Quote: '{quote[:90]}...'"
                    )

        if anchor_ok:
            valid_anchors += 1

    if total_anchors == 0:
        # Only error if at least one document actually had readable text
        has_readable = any(d.get("status") == "ok" and d.get("total_chars", 0) > 0 for d in lookup.docs.values())
        if has_readable:
            errors.append("Zero verifiable source anchors found in result.json! Every key conclusion must cite page/section/paragraph/quote.")

    return {
        "total_anchors": total_anchors,
        "valid_anchors": valid_anchors,
        "anchor_valid_rate": round(valid_anchors / max(1, total_anchors), 4) if total_anchors else 0.0,
        "total_quotes": total_quotes,
        "verified_quotes": verified_quotes,
        "quote_verified_rate": round(verified_quotes / max(1, total_quotes), 4) if total_quotes else 1.0,
        "quote_match_tiers": dict(tier_counts),
        "relocation_hints": relocation_hints,
        "errors": errors,
        "warnings": warnings,
    }


def audit_numeric_grounding(result_data: Dict[str, Any], lookup: IndexLookup) -> Dict[str, Any]:
    """Verify that numerical values reported in findings/claims appear in their cited source anchor text."""
    checked = 0
    grounded = 0
    mismatches: List[Dict[str, Any]] = []
    warnings: List[str] = []

    claim_keys = ("claim", "finding", "statement", "result", "summary", "metric", "metrics", "value", "quantitative_evidence")
    anchor_holder_keys = ("anchors", "evidence", "sources", "citations", "anchor", "source_anchor", "pdf_page", "page")

    def _walk(obj: Any, path: str) -> None:
        nonlocal checked, grounded
        if isinstance(obj, dict):
            has_claim = any(isinstance(obj.get(k), str) and obj.get(k).strip() for k in claim_keys)
            has_anc = any(k in obj for k in anchor_holder_keys)
            if has_claim and has_anc:
                ep_status = str(obj.get("epistemic_status") or obj.get("status") or "").lower()
                if ep_status not in ("not_reported", "cannot_determine"):
                    claim_text = " ".join(str(obj.get(k, "")) for k in claim_keys if isinstance(obj.get(k), str))
                    local_anchors = _extract_anchors_recursive(obj, path)
                    src_chunks: List[str] = []
                    for a in local_anchors:
                        did = lookup.resolve_doc_id(a["doc_id"])
                        if not did:
                            continue
                        if a["para_idx"] is not None:
                            for k in (a["para_idx"] - 1, a["para_idx"], a["para_idx"] + 1, a["para_idx"] + 2):
                                if (did, k) in lookup.para_map:
                                    src_chunks.append(lookup.para_map[(did, k)]["text"])
                        if a["pdf_page"] is not None:
                            hi = a.get("pdf_page_end") or a["pdf_page"]
                            for pnum in range(a["pdf_page"], hi + 1):
                                if (did, pnum) in lookup.page_text:
                                    src_chunks.append(lookup.page_text[(did, pnum)])
                    if src_chunks:
                        src_blob = "\n".join(src_chunks)
                        for tok in common.extract_numeric_tokens(claim_text):
                            if tok["mantissa"] in ("0", "1", "2", "3") and not tok["is_percent"] and not tok["has_exponent"]:
                                continue
                            checked += 1
                            if common.number_matches_source(tok, src_blob):
                                grounded += 1
                            else:
                                mismatches.append({
                                    "json_path": path,
                                    "number": tok["raw"],
                                    "claim_preview": claim_text[:140],
                                })
                                warnings.append(
                                    f"Numeric grounding warning at {path}: value '{tok['raw']}' not found in cited anchor page/paragraph text."
                                )
            for k, v in obj.items():
                _walk(v, f"{path}.{k}")
        elif isinstance(obj, list):
            for i, it in enumerate(obj):
                _walk(it, f"{path}[{i}]")

    _walk(result_data, "$")
    return {
        "numbers_checked": checked,
        "numbers_grounded": grounded,
        "numeric_grounding_rate": round(grounded / max(1, checked), 4) if checked else 1.0,
        "mismatches": mismatches,
        "warnings": warnings,
    }


def audit_section_alignment(result_data: Dict[str, Any], lookup: IndexLookup) -> Dict[str, Any]:
    """Check whether section summaries cover and preserve the paper's native section order."""
    warnings: List[str] = []
    section_lists: List[List[Dict[str, Any]]] = []

    def _find_sec_lists(obj: Any) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k.lower() in ("sections", "section_summaries", "section_notes", "chapter_summaries", "structure_outline") and isinstance(v, list):
                    dicts = [x for x in v if isinstance(x, dict)]
                    if dicts:
                        section_lists.append(dicts)
                else:
                    _find_sec_lists(v)
        elif isinstance(obj, list):
            for it in obj:
                _find_sec_lists(it)

    _find_sec_lists(result_data)
    if not section_lists or not lookup.doc_order:
        return {
            "section_list_found": False,
            "source_core_sections": 0,
            "covered_sections": 0,
            "coverage_rate": None,
            "order_fidelity": None,
            "missing_sections": [],
            "warnings": ["No explicit section_summaries/sections array detected in result.json (ok only if output_contract does not include sections)."],
        }

    primary_doc = lookup.docs[lookup.doc_order[0]]
    core_secs = [
        s for s in primary_doc.get("sections", [])
        if s["sec_id"] != "S0"
        and not re.match(r"^(?:\d+\.?\s*)?(?:references|bibliography|acknowledg|参考文献|致谢)", s["heading"].lower())
    ]
    if not core_secs:
        return {"section_list_found": True, "source_core_sections": 0, "covered_sections": 0, "coverage_rate": 1.0, "order_fidelity": 1.0, "missing_sections": [], "warnings": []}

    reported = section_lists[0]
    matched_indices: List[int] = []
    covered_set = set()

    for ritem in reported:
        r_id = str(ritem.get("sec_id") or ritem.get("section_id") or "").strip().lower()
        r_hd = common.normalize_for_match(str(ritem.get("heading") or ritem.get("title") or ritem.get("section") or ""))
        best_idx: Optional[int] = None
        for idx, cs in enumerate(core_secs):
            if r_id and r_id in (cs["sec_id"].lower(), cs.get("original_number", "").lower()):
                best_idx = idx
                break
            cs_hd = common.normalize_for_match(cs["heading"])
            if r_hd and (r_hd == cs_hd or r_hd in cs_hd or cs_hd in r_hd):
                best_idx = idx
                break
        if best_idx is not None:
            covered_set.add(best_idx)
            matched_indices.append(best_idx)

    missing = [f"{core_secs[i]['sec_id']} ({core_secs[i]['heading']})" for i in range(len(core_secs)) if i not in covered_set]
    coverage = round(len(covered_set) / max(1, len(core_secs)), 4)
    if len(matched_indices) >= 2:
        in_order = sum(1 for a, b in zip(matched_indices, matched_indices[1:]) if a <= b)
        order_fidelity = round(in_order / (len(matched_indices) - 1), 4)
    else:
        order_fidelity = 1.0

    if missing:
        warnings.append(f"Section alignment: {len(missing)}/{len(core_secs)} source section(s) not explicitly matched: {missing[:6]}")
    if order_fidelity < 1.0:
        warnings.append(f"Section order drift detected (order_fidelity={order_fidelity}); align section notes to the paper's original order.")

    return {
        "section_list_found": True,
        "source_core_sections": len(core_secs),
        "covered_sections": len(covered_set),
        "coverage_rate": coverage,
        "order_fidelity": order_fidelity,
        "missing_sections": missing,
        "warnings": warnings,
    }


def audit_scientific_quality(result_data: Dict[str, Any], doc_index: Dict[str, Any], output_dir: Path) -> Dict[str, Any]:
    """Audit 6-dimension coverage, precondition binding, KP deduplication, epistemic honesty, and companion files."""
    warnings: List[str] = []
    duplicates: List[str] = []
    serialized = json.dumps(result_data, ensure_ascii=False).lower()

    # 1. Six core scientific elements coverage
    dim_specs = {
        "research_question": ("research_question", "research_problem", "problem_statement", "研究问题", "研究目标"),
        "data_and_materials": ("data_and_materials", "datasets", "materials", "sample", "数据集", "样本"),
        "method_and_conditions": ("method_and_conditions", "methodology", "preconditions", "hyperparameter", "方法", "前提条件"),
        "key_findings": ("key_findings", "findings", "results", "主要发现", "实验结果"),
        "conclusions": ("conclusions", "conclusion", "结论"),
        "limitations_and_boundaries": ("limitations_and_boundaries", "limitations", "validity_boundary", "局限", "边界"),
    }
    covered_dims = [dim for dim, kws in dim_specs.items() if any(kw in serialized for kw in kws)]
    missing_dims = [dim for dim in dim_specs if dim not in covered_dims]
    if missing_dims and str(result_data.get("status", "")).lower() == "completed":
        warnings.append(f"Core scientific dimensions missing or unmentioned: {missing_dims}.")

    # 2. Precondition-binding rate on key_findings / findings / claims
    findings_list: List[Dict[str, Any]] = []
    for k in ("key_findings", "findings", "claims"):
        if isinstance(result_data.get(k), list):
            findings_list.extend(x for x in result_data[k] if isinstance(x, dict))
    bound_count = 0
    for f in findings_list:
        cond = f.get("preconditions") or f.get("conditions") or f.get("assumptions") or f.get("scope") or f.get("validity_boundary")
        if cond and str(cond).strip() not in ("", "[]", "{}"):
            bound_count += 1
    precond_rate = round(bound_count / max(1, len(findings_list)), 4) if findings_list else None
    if findings_list and precond_rate is not None and precond_rate < 1.0:
        warnings.append(f"Precondition binding: {bound_count}/{len(findings_list)} findings include explicit preconditions/scope; bind remaining findings to their qualifying conditions.")

    # 3. Knowledge-point / glossary deduplication
    kp_lists: List[List[Dict[str, Any]]] = []

    def _find_kps(obj: Any) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k.lower() in ("knowledge_points", "glossary", "terms", "concepts", "entities") and isinstance(v, list):
                    kp_lists.append([x for x in v if isinstance(x, dict)])
                else:
                    _find_kps(v)
        elif isinstance(obj, list):
            for it in obj:
                _find_kps(it)

    _find_kps(result_data)
    seen_terms: Dict[str, str] = {}
    for kpl in kp_lists:
        for kp in kpl:
            term = str(kp.get("canonical_name") or kp.get("term") or kp.get("name") or "").strip()
            if not term:
                continue
            norm = common.normalize_for_match(term)
            if norm in seen_terms:
                duplicates.append(f"Duplicate knowledge point term: '{term}' (already listed as '{seen_terms[norm]}').")
            else:
                seen_terms[norm] = term
            for alias in (kp.get("aliases") or kp.get("abbreviations") or []):
                if isinstance(alias, str) and alias.strip():
                    anorm = common.normalize_for_match(alias)
                    if anorm in seen_terms and seen_terms[anorm] != term:
                        duplicates.append(f"Alias collision: '{alias}' under '{term}' collides with '{seen_terms[anorm]}'.")
    warnings.extend(duplicates)

    # 4. OCR / encrypted / label-mismatch honesty check
    for d in doc_index.get("documents", []):
        if d.get("ocr_pages") and "ocr" not in serialized:
            warnings.append(f"Document '{d['doc_id']}' used OCR on pages {d['ocr_pages']}, but 'ocr' is not disclosed in uncertainty/sources.")
        if d.get("status") in ("encrypted_pdf", "missing_file", "empty_file", "parse_failed"):
            st = str(result_data.get("status", "")).lower()
            if st in ("ok", "success", "completed"):
                warnings.append(f"Document '{d['doc_id']}' had extraction status '{d['status']}', yet result.json claims status='{st}'!")
    for alert in doc_index.get("label_mismatch_alerts", []):
        if not result_data.get("uncertainty") and not result_data.get("conflicts"):
            warnings.append(f"Label mismatch alert existed ({alert['label_key']}); disclose the real file content in uncertainty/conflicts.")

    # 5. Companion Markdown cross-file sanity check
    md_consistent: Optional[bool] = None
    md_cand = output_dir / "structured_notes.md"
    if md_cand.exists():
        md_txt = md_cand.read_text(encoding="utf-8", errors="replace")
        cid = str(result_data.get("case_id", ""))
        has_cid = (not cid) or (cid in md_txt)
        has_anc = bool(ANCHOR_STR_RE.search(md_txt)) or len(md_txt) > 100
        md_consistent = bool(has_cid and has_anc)
        if not md_consistent:
            warnings.append("Companion structured_notes.md appears out of sync with result.json (missing case_id or anchors).")

    return {
        "core_dimensions_covered": len(covered_dims),
        "core_dimensions_total": len(dim_specs),
        "missing_dimensions": missing_dims,
        "findings_count": len(findings_list),
        "precondition_binding_rate": precond_rate,
        "duplicate_terms": duplicates,
        "companion_md_consistent": md_consistent,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify structured reading notes against contract, doc_index.json, and scientific quality gates.")
    parser.add_argument("--result", default="/app/output/result.json", help="Path to result.json")
    parser.add_argument("--index", default="/app/work/doc_index.json", help="Path to doc_index.json")
    parser.add_argument("--plan", default="/app/work/case_plan.json", help="Path to case_plan.json")
    parser.add_argument("--output-dir", default="/app/output", help="Output directory")
    parser.add_argument("--report", default="/app/work/verification_report.json", help="Where to save verification_report.json")
    parser.add_argument("--strict", action="store_true", help="Exit nonzero if errors exist or anchor/quote rates < 0.95")
    args = parser.parse_args()

    result_path = Path(args.result)
    index_path = Path(args.index)
    plan_path = Path(args.plan)
    output_dir = Path(args.output_dir)
    report_path = Path(args.report)

    if not result_path.exists():
        print(f"ERROR: Result file not found: {result_path}", file=sys.stderr)
        return 2
    try:
        result_data = common.load_json(result_path)
    except Exception as exc:
        print(f"ERROR: result.json is not valid JSON: {exc}", file=sys.stderr)
        return 2
    if not isinstance(result_data, dict):
        print(f"ERROR: result.json root must be a JSON object, got {type(result_data).__name__}.", file=sys.stderr)
        return 2

    case_plan = common.load_json(plan_path) if plan_path.exists() else {}
    doc_index = common.load_json(index_path) if index_path.exists() else {"documents": []}
    lookup = IndexLookup(doc_index)

    contract_res = audit_contract(result_data, case_plan, output_dir)
    anchor_res = audit_anchors_and_quotes(result_data, lookup)
    numeric_res = audit_numeric_grounding(result_data, lookup)
    section_res = audit_section_alignment(result_data, lookup)
    qual_res = audit_scientific_quality(result_data, doc_index, output_dir)

    all_errors = contract_res["errors"] + anchor_res["errors"]
    all_warnings = (
        contract_res["warnings"]
        + anchor_res["warnings"]
        + numeric_res["warnings"]
        + section_res["warnings"]
        + qual_res["warnings"]
    )

    passed = len(all_errors) == 0
    if args.strict and anchor_res["total_anchors"] > 0:
        if anchor_res["anchor_valid_rate"] < 0.95 or anchor_res["quote_verified_rate"] < 0.95:
            passed = False

    report = {
        "schema_version": "verification-report/v2",
        "passed": passed,
        "result_path": str(result_path.resolve()),
        "summary_metrics": {
            "contract_ok": contract_res["contract_ok"],
            "total_anchors": anchor_res["total_anchors"],
            "anchor_valid_rate": anchor_res["anchor_valid_rate"],
            "total_quotes": anchor_res["total_quotes"],
            "quote_verified_rate": anchor_res["quote_verified_rate"],
            "numbers_checked": numeric_res["numbers_checked"],
            "numeric_grounding_rate": numeric_res["numeric_grounding_rate"],
            "section_coverage_rate": section_res["coverage_rate"],
            "section_order_fidelity": section_res["order_fidelity"],
            "core_dimensions_covered": f"{qual_res['core_dimensions_covered']}/{qual_res['core_dimensions_total']}",
            "precondition_binding_rate": qual_res["precondition_binding_rate"],
            "error_count": len(all_errors),
            "warning_count": len(all_warnings),
        },
        "contract_audit": contract_res,
        "anchor_audit": anchor_res,
        "numeric_audit": numeric_res,
        "section_audit": section_res,
        "knowledge_and_honesty_audit": qual_res,
    }
    common.save_json(report_path, report)

    print(f"[verify_notes v2] passed={passed} | report -> {report_path}")
    m = report["summary_metrics"]
    print(
        f"  contract_ok={m['contract_ok']} | anchors={anchor_res['valid_anchors']}/{m['total_anchors']} ({m['anchor_valid_rate']*100:.1f}%) "
        f"| quotes={anchor_res['verified_quotes']}/{m['total_quotes']} ({m['quote_verified_rate']*100:.1f}%) "
        f"| numbers={numeric_res['numbers_grounded']}/{m['numbers_checked']} ({m['numeric_grounding_rate']*100:.1f}%) "
        f"| dims={m['core_dimensions_covered']} | precond_bound={m['precondition_binding_rate']}"
    )
    if m["section_coverage_rate"] is not None:
        print(f"  sections: coverage={m['section_coverage_rate']*100:.1f}% | order_fidelity={m['section_order_fidelity']*100:.1f}%")
    if all_errors:
        print(f"  HARD ERRORS ({len(all_errors)}) — FIX THESE:")
        for e in all_errors[:25]:
            print(f"    [ERR] {e}")
    if all_warnings:
        print(f"  QUALITY WARNINGS ({len(all_warnings)}) — IMPROVE IF APPLICABLE:")
        for w in all_warnings[:20]:
            print(f"    [WARN] {w}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

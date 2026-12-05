#!/usr/bin/env python3
"""Stage 5 (v5.0): Cryptographically-bound, semantic-aware, full-contract verifier.

Audits /app/output/result.json (and rendered companion files) WITHOUT mutating result.json:
  1. Full recursive output_contract compliance (NO [:50] truncation, strict null-type check,
     explicit reporting of any unvalidated depth/keyword boundaries)
  2. Per-document native section alignment & order fidelity across ALL indexed documents
  3. Recursive anchor & 4-tier quote text verification (exact para_idx enforcement vs page-only
     relocation; zero-denominator reports None/N/A instead of 1.0)
  4. Per-finding semantic consistency audit (R3): strict unit boundary grounding, polarity/direction
     consistency vs cited text & quantitative deltas, comparative subject/control swap detection,
     and mandatory experimental-condition presence when cited source carries conditions
  5. Numeric grounding (zero-denominator -> None/N/A) & non-empty 6-dimension coverage
  6. Cryptographic report binding (case_id + result_sha256) & rendered Markdown/CSV/JSONL/Office
     preview validation (magic bytes + dimensions/pages)
"""

from __future__ import annotations

import argparse
import csv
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

UNSUPPORTED_SCHEMA_KEYWORDS = ("oneOf", "anyOf", "allOf", "not", "patternProperties", "dependencies", "if", "then", "else")

# Bilingual direction lexicons for R3 polarity/direction cross-checking
_DOWN_RE = re.compile(
    r"(?:reduc(?:e|es|ed|ing|tion)|decreas(?:e|es|ed|ing)|drop(?:s|ped|ping)?|lower(?:s|ed|ing)?|"
    r"declin(?:e|es|ed|ing)|suppress(?:es|ed|ing)?|minimiz(?:e|es|ed)|shrink(?:s|ing)?|fell|cut(?:s)?|"
    r"降低|下降|减少|降幅|降至|更低|低于|抑制|缩小|减小|减弱|变低|变小)",
    re.IGNORECASE,
)
_UP_RE = re.compile(
    r"(?:increas(?:e|es|ed|ing)|rais(?:e|es|ed|ing)|higher|improv(?:e|es|ed|ing|ement)|"
    r"enhanc(?:e|es|ed|ing)|boost(?:s|ed|ing)?|grow(?:s|th)?|elevat(?:e|es|ed)|jump(?:s|ed)?|"
    r"提高|提升|增加|上升|升高|更高|高于|增强|增大|增至|增长|反弹)",
    re.IGNORECASE,
)

# Canonical bilingual metric/property concept families (general scientific terms; no paper-specific hardcoding)
_METRIC_CONCEPTS: Dict[str, re.Pattern[str]] = {
    "thermal_conductivity": re.compile(r"(?:thermal\s+conductivity|k_eff|etc\b|热导率|导热系数|导热)", re.IGNORECASE),
    "modulus_strength": re.compile(r"(?:compressive\s+modulus|modulus|strength|stiffness|抗压模量|弹性模量|模量|抗压强度|强度)", re.IGNORECASE),
    "error_loss": re.compile(r"(?:error\s+rate|test\s+error|training\s+error|\bmae\b|\brmse\b|\bmse\b|perplexity|\bppl\b|loss\b|误差|损失|困惑度)", re.IGNORECASE),
    "accuracy_score": re.compile(r"(?:accuracy|\bbleu\b|\bf1\b|\bauc\b|precision|recall|yield|conversion|throughput|准确率|精度|召回率|收率|转化率)", re.IGNORECASE),
    "dissolved_oxygen": re.compile(r"(?:dissolved\s+oxygen|\bdo\b|溶解氧|溶氧)", re.IGNORECASE),
    "latency_cost": re.compile(r"(?:latency|runtime|cost|flops|memory|能耗|耗时|延迟|成本|开销)", re.IGNORECASE),
}

_CONDITION_SIGNAL_RE = re.compile(
    r"(?:\b\d+(?:\.\d+)?\s*(?:K|°C|atm|Pa|kPa|MPa|mm/min|wt%|vol%|mM|mol|h|hr|hours|min|epochs|steps|layers)\b|"
    r"\bpH\s*[=<>]\s*\d|\bRH\s*[<>≤=]\s*\d|\bn\s*=\s*\d|\bN\s*=\s*\d|"
    r"dry\s+nitrogen|vacuum|ambient|dataset|train/val|split|random\s+seed|learning\s+rate|batch\s+size|"
    r"干燥氮气|真空|常压|酸性介质|测试集|训练集|随机种子|学习率|批大小)",
    re.IGNORECASE,
)

_CONTROL_WORD_RE = re.compile(r"(?:control(?:s)?|baseline(?:s)?|pure\s+[a-z]+|对照(?:组)?|基线|纯[一-龥]{1,6})", re.IGNORECASE)
_CODE_GROUP_RE = re.compile(r"\b([A-Z]{1,5}-\d{1,3}|[A-Z]{2,6}\d{1,3})\b")
_NEG_EFFECT_RE = re.compile(
    r"(?:no\s+significant\s+(?:improvement|gain|difference|effect|reduction|increase|change)|"
    r"does\s+not\s+(?:significantly\s+)?(?:improve|reduce|increase|outperform|beat|lower|enhance)|"
    r"did\s+not\s+(?:significantly\s+)?(?:improve|reduce|increase|outperform|beat|lower|enhance)|"
    r"failed\s+to\s+(?:significantly\s+)?(?:improve|reduce|outperform|beat)|"
    r"not\s+statistically\s+significant|"
    r"无显著(?:改善|提升|差异|降低|提高|效果)|未显著(?:提升|提高|降低|改善|优于)|没有显著(?:差异|提升|降低|改善))",
    re.IGNORECASE,
)
_POS_SIG_EFFECT_RE = re.compile(
    r"(?:significantly\s+(?:improv(?:e|es|ed|ing)|reduc(?:e|es|ed|ing)|increas(?:e|es|ed|ing)|outperform(?:s|ed)?|beat(?:s)?|enhanc(?:e|es|ed)|lower(?:s|ed)?)|"
    r"statistically\s+significant\s+(?:improvement|gain|reduction|increase)|"
    r"显著(?:提升|提高|降低|改善|优于|高于|低于|增强|下降))",
    re.IGNORECASE,
)


def _check_json_type(val: Any, type_spec: Any) -> bool:
    if isinstance(type_spec, list):
        allowed = [str(t).strip() for t in type_spec if str(t).strip()]
    elif isinstance(type_spec, str):
        allowed = [t.strip() for t in type_spec.split("|") if t.strip()]
    else:
        return True
    if val is None:
        return "null" in allowed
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
    return re.sub(r"\s*\|\s*", " ", text or "").strip()


def _match_quote_in_text(quote: str, target_text: str) -> Optional[str]:
    """Match quote text literally against target_text using 4 progressive text-hit tiers."""
    if not quote or not target_text:
        return None
    q_raw = quote.strip().strip('"“”\'‘’')
    if not q_raw:
        return None

    if q_raw in target_text:
        return "exact"

    q_norm = common.normalize_for_match(q_raw)
    t_norm = common.normalize_for_match(target_text)
    if q_norm and q_norm in t_norm:
        return "normalized_exact"

    if "|" in q_raw or "|" in target_text:
        q_flat = common.normalize_for_match(_strip_table_pipes(q_raw))
        t_flat = common.normalize_for_match(_strip_table_pipes(target_text))
        if q_flat and q_flat in t_flat:
            return "normalized_exact"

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
        self.page_tables_eqs: Dict[Tuple[str, int], str] = {}
        self.page_table_mds: Dict[Tuple[str, int], List[str]] = defaultdict(list)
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
            page_te_buf: Dict[int, List[str]] = defaultdict(list)
            for p in d.get("paragraphs", []):
                self.para_map[(did, p["para_idx"])] = p
                page_buf[p["pdf_page"]].append(p["text"])
            for t in d.get("tables", []):
                if t.get("markdown") and t.get("pdf_page") and t.get("table_quality", "ok") in ("ok", "reconstructed_visual_ok", "reconstructed_multilevel_verify_raw"):
                    page_buf[int(t["pdf_page"])].append(t["markdown"])
                    page_te_buf[int(t["pdf_page"])].append(t["markdown"])
                    self.page_table_mds[(did, int(t["pdf_page"]))].append(t["markdown"])
                elif t.get("visual_lines") and t.get("pdf_page"):
                    page_te_buf[int(t["pdf_page"])].append("\n".join(t["visual_lines"]))
            for eq in d.get("equations", []):
                if eq.get("text") and eq.get("pdf_page"):
                    page_te_buf[int(eq["pdf_page"])].append(eq["text"])
            for pg_meta in d.get("pages", []):
                pg = pg_meta["pdf_page"]
                pp = pg_meta.get("printed_page")
                if pp:
                    self.printed_to_pdf[(did, str(pp))].append(pg)
                hf = pg_meta.get("running_headers_footers", [])
                self.page_text[(did, pg)] = "\n\n".join(page_buf.get(pg, []) + hf)
                if page_te_buf.get(pg):
                    self.page_tables_eqs[(did, pg)] = "\n".join(page_te_buf[pg])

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

    def find_quote_in_pages(self, quote: str, did: str, p_lo: int, p_hi: int) -> Optional[Dict[str, Any]]:
        """Locate the exact paragraph inside [p_lo..p_hi] where quote appears."""
        d = self.docs.get(did)
        if not d:
            return None
        paras = [p for p in d.get("paragraphs", []) if p_lo <= p["pdf_page"] <= p_hi]
        for p in paras:
            tier = _match_quote_in_text(quote, p["text"])
            if tier:
                return {"doc_id": did, "pdf_page": p["pdf_page"], "sec_id": p["sec_id"], "para_idx": p["para_idx"], "anchor": p["anchor"], "match_tier": tier}
        for idx in range(len(paras) - 1):
            tier = _match_quote_in_text(quote, paras[idx]["text"] + "\n" + paras[idx + 1]["text"])
            if tier:
                p = paras[idx]
                return {"doc_id": did, "pdf_page": p["pdf_page"], "sec_id": p["sec_id"], "para_idx": p["para_idx"], "anchor": p["anchor"], "match_tier": tier}
        return None

    def find_quote_anywhere(self, quote: str, preferred_doc: Optional[str] = None) -> Optional[Dict[str, Any]]:
        search_docs = [preferred_doc] if (preferred_doc and preferred_doc in self.docs) else self.doc_order
        for did in search_docs:
            d = self.docs[did]
            paras = d.get("paragraphs", [])
            for p in paras:
                tier = _match_quote_in_text(quote, p["text"])
                if tier:
                    return {"doc_id": did, "pdf_page": p["pdf_page"], "printed_page": p.get("printed_page"), "sec_id": p["sec_id"], "para_idx": p["para_idx"], "anchor": p["anchor"], "match_tier": tier}
            for idx in range(len(paras) - 1):
                tier = _match_quote_in_text(quote, paras[idx]["text"] + "\n" + paras[idx + 1]["text"])
                if tier:
                    p = paras[idx]
                    return {"doc_id": did, "pdf_page": p["pdf_page"], "printed_page": p.get("printed_page"), "sec_id": p["sec_id"], "para_idx": p["para_idx"], "anchor": p["anchor"], "match_tier": tier}
            for pg_num in range(1, d.get("total_pages", 0) + 1):
                tier = _match_quote_in_text(quote, self.page_text.get((did, pg_num), ""))
                if tier:
                    return {"doc_id": did, "pdf_page": pg_num, "printed_page": None, "sec_id": None, "para_idx": None, "anchor": f"[{did}] p.{pg_num}", "match_tier": tier}
        return None


def _validate_recursive_schema(
    val: Any,
    schema: Any,
    path: str,
    errors: List[str],
    warnings: List[str],
    unvalidated: List[str],
    state: Dict[str, int],
    depth: int = 0,
    max_depth: int = 12,
    max_nodes: int = 50000,
) -> None:
    """Full recursive contract validator (NO silent [:50] truncation, strict null check, explicit boundary reporting)."""
    if not isinstance(schema, dict):
        return
    if depth > max_depth:
        unvalidated.append(f"{path}: exceeded max recursion depth ({max_depth})")
        return
    state["nodes"] += 1
    if state["nodes"] > max_nodes:
        if not state.get("capped"):
            state["capped"] = 1
            unvalidated.append(f"{path}: exceeded node budget ({max_nodes}); remaining nodes unvalidated")
        return

    for kw in UNSUPPORTED_SCHEMA_KEYWORDS:
        if kw in schema:
            unvalidated.append(f"{path}: unsupported JSON Schema keyword '{kw}' not mechanically enforced")

    # Strict null check: None fails unless schema omits 'type' or explicitly allows 'null'
    if "type" in schema:
        if not _check_json_type(val, schema["type"]):
            errors.append(f"Contract type mismatch at {path}: expected {schema['type']}, got {type(val).__name__} ({repr(val)[:40]}).")
            return

    if isinstance(schema.get("enum"), list):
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
                    _validate_recursive_schema(val[k], sub_schema, f"{path}.{k}", errors, warnings, unvalidated, state, depth + 1, max_depth, max_nodes)
    elif isinstance(val, list):
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            # Validate ALL elements (no silent [:50] truncation!)
            for idx, item in enumerate(val):
                _validate_recursive_schema(item, item_schema, f"{path}[{idx}]", errors, warnings, unvalidated, state, depth + 1, max_depth, max_nodes)


def audit_contract(
    result_data: Dict[str, Any],
    case_plan: Dict[str, Any],
    output_dir: Path,
) -> Dict[str, Any]:
    """Validate result.json (full recursion, strict null) and companion/preview files against output_contract."""
    errors: List[str] = []
    warnings: List[str] = []
    unvalidated: List[str] = []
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
        elif result_data[fname] is None and fname not in field_types:
            warnings.append(f"Required output_contract field '{fname}' is null.")

    for fname, ftype in field_types.items():
        if fname in result_data:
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

    raw_contract = contract.get("raw_contract")
    if not isinstance(raw_contract, dict):
        raw_contract = contract if isinstance(contract, dict) else None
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
            _validate_recursive_schema(result_data, primary_schema, "$", rec_errs, warnings, unvalidated, {"nodes": 0})
            for re_msg in rec_errs:
                if re_msg not in errors:
                    errors.append(re_msg)

    for bfield in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if bfield not in result_data:
            if strict_extra and allowed_keys and bfield not in allowed_keys:
                warnings.append(f"Runtime field '{bfield}' omitted to comply with strict additionalProperties=false contract.")
            else:
                errors.append(f"Missing runtime-contract required field: '{bfield}'.")

    # Verify required output files exist and are non-empty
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

    # R7: Real binary/structural validation of Office previews (.pdf/.png magic bytes + pages/dimensions)
    preview_checks: List[Dict[str, Any]] = []
    if output_dir.exists():
        for p in sorted(output_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".docx", ".pptx", ".xlsx"):
                cands = []
                for ext in (".pdf", ".png"):
                    cp = p.parent / f"{p.stem}{ext}"
                    if cp.exists():
                        cands.append(cp)
                for cp in sorted(p.parent.glob(f"{p.stem}*.png")):
                    if cp not in cands:
                        cands.append(cp)
                if not cands:
                    errors.append(f"Editable Office artifact '{p.name}' has no rendered PDF/PNG preview alongside it.")
                    preview_checks.append({"artifact": p.name, "preview_ok": False, "detail": "missing preview"})
                else:
                    valid_any = False
                    details = []
                    for cp in cands:
                        ok_p, msg_p = common.validate_preview_file(cp)
                        details.append(f"{cp.name}: {msg_p}")
                        if ok_p:
                            valid_any = True
                    if not valid_any:
                        errors.append(f"Editable Office artifact '{p.name}' preview(s) are empty or corrupted: {'; '.join(details)}")
                    preview_checks.append({"artifact": p.name, "preview_ok": valid_any, "detail": "; ".join(details)})

    if unvalidated:
        warnings.extend(f"Contract boundary unvalidated: {u}" for u in unvalidated[:10])

    return {
        "contract_ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "missing_files": missing_files,
        "unvalidated_boundaries": unvalidated,
        "preview_checks": preview_checks,
    }


def _parse_page_bounds(obj: Dict[str, Any], anc_match: Optional[re.Match[str]]) -> Tuple[Optional[int], Optional[int]]:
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
    """Verify literal anchor coordinates and verbatim quote text hits (strict declared para_idx vs page fallback)."""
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
            else:
                if pg is not None and not (pg <= prec["pdf_page"] <= (pg_end or pg)):
                    anchor_ok = False
                    errors.append(
                        f"Anchor at {jpath}: para_idx={para_idx} is on pdf_page={prec['pdf_page']}, outside cited p.{pg}-{pg_end} (true anchor: {prec['anchor']})."
                    )
                if sec_id:
                    sec_clean = sec_id.strip().lstrip("§").lower()
                    actual_sec = prec["sec_id"].lower()
                    if sec_clean != actual_sec and common.normalize_for_match(sec_id) not in common.normalize_for_match(prec["sec_heading"]):
                        warnings.append(
                            f"Anchor at {jpath}: declared section '{sec_id}' differs from paragraph ¶{para_idx}'s actual section '{prec['sec_id']}' ({prec['sec_heading']})."
                        )
        elif sec_id:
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
                warnings.append(f"Quote at {jpath} is very short ('{quote[:40]}'); consider a longer verbatim span.")

            tier: Optional[str] = None
            # Strict declared paragraph check (R3 + v5.0): allow same-page cross-block span ONLY when quote genuinely straddles para_idx -> para_idx+1 (not purely in para_idx+1)
            if para_idx is not None and (did, para_idx) in lookup.para_map:
                prec = lookup.para_map[(did, para_idx)]
                tier = _match_quote_in_text(quote, prec["text"])
                if not tier and (did, para_idx + 1) in lookup.para_map:
                    next_prec = lookup.para_map[(did, para_idx + 1)]
                    same_page_or_cont = bool(prec.get("continues_next")) or (next_prec.get("pdf_page") == prec.get("pdf_page"))
                    if same_page_or_cont and _match_quote_in_text(quote, next_prec["text"]) is None:
                        tier = _match_quote_in_text(quote, prec["text"] + "\n" + next_prec["text"])
                if not tier:
                    # Check if quote actually lives in a DIFFERENT paragraph on the same page -> report relocation instead of silently passing!
                    same_pg = lookup.find_quote_in_pages(quote, did, pg or prec["pdf_page"], pg_end or prec["pdf_page"])
                    if same_pg and same_pg["para_idx"] != para_idx:
                        anchor_ok = False
                        relocation_hints.append({
                            "json_path": jpath,
                            "cited": f"[{did}] p.{pg} ¶{para_idx}",
                            "found_at": same_pg["anchor"],
                            "fix_pdf_page": same_pg["pdf_page"],
                            "fix_sec_id": same_pg["sec_id"],
                            "fix_para_idx": same_pg["para_idx"],
                            "match_tier": same_pg["match_tier"],
                            "quote_preview": quote[:100],
                        })
                        errors.append(
                            f"Declared paragraph mismatch at {jpath}: quote not in ¶{para_idx}, actually FOUND in {same_pg['anchor']} ({same_pg['match_tier']}). Update para_idx={same_pg['para_idx']}."
                        )
                        continue
            elif pg is not None:
                # No para_idx declared -> match across declared page range [pg..pg_end]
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
        has_readable = any(d.get("status") == "ok" and d.get("total_chars", 0) > 0 for d in lookup.docs.values())
        if has_readable:
            errors.append("Zero verifiable source anchors found in result.json! Every key conclusion must cite page/section/paragraph/quote.")

    # R3: Zero-denominator honesty -> None (N/A), NEVER fake 1.0!
    anchor_rate = round(valid_anchors / total_anchors, 4) if total_anchors > 0 else 0.0
    quote_rate = round(verified_quotes / total_quotes, 4) if total_quotes > 0 else None

    return {
        "note": "quote_text_hit_rate verifies literal text appearance only; semantic claim accuracy is audited separately in semantic_audit.",
        "total_anchors": total_anchors,
        "valid_anchors": valid_anchors,
        "anchor_valid_rate": anchor_rate,
        "total_quotes": total_quotes,
        "verified_quotes": verified_quotes,
        "quote_verified_rate": quote_rate,
        "quote_match_tiers": dict(tier_counts),
        "relocation_hints": relocation_hints,
        "errors": errors,
        "warnings": warnings,
    }


_ATMOSPHERE_REGIME_RE = re.compile(
    r"(?:dry\s+(?:nitrogen|n2|air|argon)|inert\s+(?:atmosphere|gas)|vacuum|argon|helium|rh\s*[<>≤=]\s*\d+(?:\.\d+)?%?|relative\s+humidity\s*[<>≤=]\s*\d+(?:\.\d+)?%?|干燥氮气|干氮|真空|惰性气氛|相对湿度)",
    re.IGNORECASE,
)


def _split_sentences_safe(text: str) -> List[str]:
    """Split text into sentences without breaking decimals (14.2), p.1, Tab.1, Fig.2, vs., or et al."""
    if not text:
        return []
    # Protect common scientific abbreviations and decimals
    s = re.sub(r"\b(Fig|Tab|Eq|Ref|Sec|vs|al|Dr|Mr|Ms|No|St|approx|ca)\.", r"\1<DOT>", text)
    parts = re.split(r"(?:[;。；!\n]|(?<!\d)\.(?!\d))", s)
    return [p.replace("<DOT>", ".").strip() for p in parts if p.strip()]


_COVARIATE_PHRASE_RE = re.compile(
    r"(?:随(?:着)?[^，。；;,]{1,24}?(?:增大|增加|提高|升高|增长|扩大|减小|降低|减少|下降|缩小)(?:而)?|"
    r"\bas\s+[A-Za-z0-9_\-\s]{1,30}?\s+(?:increases?|grows?|scales?\s+up|decreases?|shrinks?)\b)",
    re.IGNORECASE,
)


def _extract_clause_directions(text: str) -> Dict[str, set[str]]:
    """Map metric concept families to unambiguous directional polarities (UP/DOWN) within decimal-safe clauses.

    Masks covariate phrases ('随模型增大而...', 'as N increases'), splits on non-numeric commas and
    contrast/conjunction markers, and skips mixed-polarity single sub-clauses so inverse/causal
    scaling statements never trigger false polarity-conflict errors.
    """
    found: Dict[str, set[str]] = defaultdict(set)
    for sent in _split_sentences_safe(text):
        sent_clean = _COVARIATE_PHRASE_RE.sub(" ", sent)
        sub_clauses = re.split(
            r"(?:(?<!\d),(?!\d)|，|\b(?:while|whereas|although|however|yet|but)\b|(?:并|同时|而|且|但))",
            sent_clean,
            flags=re.IGNORECASE,
        )
        for cl in sub_clauses:
            cl = cl.strip()
            if not cl:
                continue
            has_up = bool(_UP_RE.search(cl))
            has_dn = bool(_DOWN_RE.search(cl))
            if not (has_up or has_dn) or (has_up and has_dn):
                continue
            pol = "UP" if has_up else "DOWN"
            for cname, rx in _METRIC_CONCEPTS.items():
                if rx.search(cl):
                    found[cname].add(pol)
    return found


def _extract_group_value_pairs(text: str) -> List[Tuple[str, str]]:
    """Extract (group_label_norm, primary_number_str) pairs like 'SC-15 = 14.2' or 'controls (18.8)'."""
    pairs: List[Tuple[str, str]] = []
    # Code group near a number within 45 chars
    for m in re.finditer(r"\b([A-Z]{1,5}-\d{1,3}|[A-Z]{2,6}\d{1,3})\b(?:\s*[^\d\n]{0,35}?)(\d+(?:\.\d+)?)", text):
        pairs.append((m.group(1).upper(), m.group(2)))
    # Control/baseline phrase near a number within 35 chars
    for m in re.finditer(r"(?:pure\s+[a-z][a-z\s]{2,25}?|control(?:s)?|baseline(?:s)?|纯[一-龥]{2,8}|对照(?:组|样)?)(?:\s*[=:(\（]?\s*(?:[^\d\n]{0,20}?))(\d+(?:\.\d+)?)", text, re.IGNORECASE):
        pairs.append(("__CONTROL__", m.group(1)))
    return pairs


def _check_group_swap(claim_text: str, quant_text: str, source_text: str) -> Optional[str]:
    """Detect comparative subject/control group swaps and control-vs-treatment value swaps."""
    if not (claim_text or quant_text) or not source_text:
        return None
    src_sents = _split_sentences_safe(source_text)
    src_has_treat_vs_ctrl = any(
        re.search(r"(?:optimal|proposed|our\s+method|hybrid|model|\b[A-Z]{1,5}-\d{1,3}\b).*?(?:reduc|lower|drop|improv|outperform|better|higher|gain).*?(?:control|baseline|pure\s+[a-z]+)", s, re.IGNORECASE)
        for s in src_sents
    )

    # Pattern A: Comparative sentence structure in claim_text (Chinese & English)
    patterns_zh = [
        r"([^，。；,;\n]{2,50}?)(?:相比(?:于)?|较|相较于|相对于|比)\s*([^，。；,;\n]{1,40}?)\s*(?:具有|有|实现|达到|表现|能|显著|大幅|更)?\s*(更低|更高|更优|更好|更大|更小|降低|提高|提升|优于|低于|高于)",
    ]
    patterns_en = [
        r"([A-Za-z0-9_\-\s()]{2,55}?)\s+(?:outperforms|beats|reduces|lowers|improves|achieves\s+(?:lower|higher|better)|has\s+(?:lower|higher))\s+(?:[^.;,\n]{0,60}?)\s+(?:than|compared\s+(?:with|to)|relative\s+to|vs\.?|versus)\s+([A-Za-z0-9_\-\s()]{2,55})",
    ]
    subject_chunk = None
    other_chunk = None
    for pat in patterns_zh:
        m = re.search(pat, claim_text)
        if m:
            subject_chunk, other_chunk = m.group(1), m.group(2)
            break
    if subject_chunk is None:
        for pat in patterns_en:
            m = re.search(pat, claim_text, re.IGNORECASE)
            if m:
                subject_chunk, other_chunk = m.group(1), m.group(2)
                break

    if subject_chunk and other_chunk:
        subj_is_control = bool(_CONTROL_WORD_RE.search(subject_chunk))
        other_is_control = bool(_CONTROL_WORD_RE.search(other_chunk))
        other_codes = set(_CODE_GROUP_RE.findall(other_chunk))
        subj_codes = set(_CODE_GROUP_RE.findall(subject_chunk))
        if subj_is_control and not other_is_control and src_has_treat_vs_ctrl:
            return (
                f"Comparative subject/group swap detected: claim positions control/baseline ('{subject_chunk.strip()}') "
                f"as the improving subject vs '{other_chunk.strip()}', whereas cited source attributes the improvement to the treatment over controls."
            )
        if subj_codes and other_codes:
            for oc in other_codes:
                if any(re.search(rf"\b{re.escape(oc)}\b.*?(?:achieves|drops|reduces|outperforms|lowest|best)", s, re.IGNORECASE) for s in src_sents):
                    for sc in subj_codes:
                        if sc != oc and any(re.search(rf"\b{re.escape(sc)}\b.*?(?:control|baseline)", s, re.IGNORECASE) for s in src_sents):
                            return f"Comparative group swap detected: claim ranks control '{sc}' ahead of '{oc}', contradicting cited source."

    # Pattern B: Explicit group=value assignment swap between claim/quant and source (e.g. "control = 14.2 vs SC-15 = 18.8")
    combined_claim = f"{claim_text} {quant_text}"
    if quant_text and ("=" in quant_text or "vs" in quant_text.lower()):
        claim_pairs = _extract_group_value_pairs(combined_claim)
        src_pairs = _extract_group_value_pairs(source_text)
        src_ctrl_vals = {v for g, v in src_pairs if g == "__CONTROL__"}
        src_code_vals: Dict[str, set[str]] = defaultdict(set)
        for g, v in src_pairs:
            if g != "__CONTROL__":
                src_code_vals[g].add(v)
        # Check if claim assigns a treatment's value to __CONTROL__ AND control's value to that treatment code!
        clm_ctrl_vals = {v for g, v in claim_pairs if g == "__CONTROL__"}
        clm_code_vals: Dict[str, set[str]] = defaultdict(set)
        for g, v in claim_pairs:
            if g != "__CONTROL__":
                clm_code_vals[g].add(v)
        for code, svals in src_code_vals.items():
            cvals = clm_code_vals.get(code, set())
            if cvals and clm_ctrl_vals and (cvals & src_ctrl_vals) and (clm_ctrl_vals & svals):
                if not (cvals & svals):
                    return (
                        f"Group-value swap detected: claim assigns control value {sorted(cvals & src_ctrl_vals)} to '{code}' "
                        f"and '{code}' value {sorted(clm_ctrl_vals & svals)} to control/baseline, opposite to cited source."
                    )
    return None


def _parse_md_table_rows(md_text: str) -> List[List[str]]:
    """Parse pipe-delimited Markdown table into data rows (skipping separator row)."""
    rows: List[List[str]] = []
    for raw_ln in (md_text or "").splitlines():
        ln = raw_ln.strip()
        if not ln or "|" not in ln:
            continue
        cells = [c.strip() for c in ln.strip("|").split("|")]
        if not cells or all(re.fullmatch(r"[:\-\s]+", c or "-") for c in cells):
            continue
        rows.append(cells)
    return rows


def _extract_md_tables_from_text(text: str) -> List[List[List[str]]]:
    """Extract contiguous Markdown table blocks embedded in text/paragraphs."""
    tables: List[List[List[str]]] = []
    cur: List[str] = []
    for ln in (text or "").splitlines():
        if "|" in ln and ln.strip().startswith("|"):
            cur.append(ln)
        else:
            if len(cur) >= 3:
                rows = _parse_md_table_rows("\n".join(cur))
                if len(rows) >= 3:
                    tables.append(rows)
            cur = []
    if len(cur) >= 3:
        rows = _parse_md_table_rows("\n".join(cur))
        if len(rows) >= 3:
            tables.append(rows)
    return tables


def _check_negation_flip(claim_text: str, source_text: str) -> Optional[str]:
    """Detect explicit negation/significance inversions between claim and cited source."""
    if not claim_text or not source_text:
        return None
    src_neg = bool(_NEG_EFFECT_RE.search(source_text))
    src_pos = bool(_POS_SIG_EFFECT_RE.search(source_text))
    clm_neg = bool(_NEG_EFFECT_RE.search(claim_text))
    clm_pos = bool(_POS_SIG_EFFECT_RE.search(claim_text))
    if src_neg and not src_pos and clm_pos and not clm_neg:
        return "Negation/significance flip detected: cited source explicitly states no significant effect/improvement, whereas claim asserts a significant effect."
    if src_pos and not src_neg and clm_neg and not clm_pos:
        return "Negation/significance flip detected: cited source states a significant effect/improvement, whereas claim denies any significant effect."
    return None


_COMPATIBLE_METRIC_PAIRS = {
    frozenset({"error_loss", "accuracy_score"}),
    frozenset({"error_loss", "latency_cost"}),
    frozenset({"accuracy_score", "latency_cost"}),
}


def _check_metric_swap(claim_text: str, unit_src_blob: str) -> Optional[str]:
    """Detect cross-domain metric-identity swap while permitting same-domain complementary/trade-off pairs (error<->accuracy, loss<->compute)."""
    if not claim_text or not unit_src_blob:
        return None
    clm_metrics = {cname for cname, rx in _METRIC_CONCEPTS.items() if rx.search(claim_text)}
    src_metrics = {cname for cname, rx in _METRIC_CONCEPTS.items() if rx.search(unit_src_blob)}
    if clm_metrics and src_metrics and not (clm_metrics & src_metrics):
        if any(frozenset({cm, sm}) in _COMPATIBLE_METRIC_PAIRS for cm in clm_metrics for sm in src_metrics):
            return None
        return (
            f"Metric-identity mismatch: claim attributes result to {sorted(clm_metrics)}, "
            f"whereas cited source only reports {sorted(src_metrics)}."
        )
    return None


def _row_label_variants(lbl: str) -> List[str]:
    """Generate clean token-safe normalized variants for a table row label (stripping citations [9], footnotes, 'model', and option suffixes A/B/C)."""
    variants: List[str] = []
    cleaned = re.sub(r"\[\s*\d+(?:\s*[,–\-]\s*\d+)*\s*\]", "", lbl)
    cleaned = re.sub(r"[†‡*]+", "", cleaned).strip()
    no_model = re.sub(r"\s*\(\s*([^)]+?)\s+model\s*\)", r" (\1)", cleaned, flags=re.IGNORECASE)
    no_opt = re.sub(r"\s+[A-C]$", "", no_model).strip()
    for raw_v in (lbl, cleaned, no_model, no_opt):
        vn = common.normalize_for_match(raw_v)
        alnum_len = len(re.sub(r"[^a-z0-9]", "", vn))
        if alnum_len >= 3 and not vn.isdigit() and vn not in variants:
            variants.append(vn)
    return variants


def _label_matches_text(lbl: str, text_norm: str) -> bool:
    """Return True if any cleaned variant of a table row label appears with token boundaries in text_norm."""
    for vn in _row_label_variants(lbl):
        if re.search(r"(?<![a-z0-9])" + re.escape(vn) + r"(?![a-z0-9])", text_norm):
            return True
    return False


def _check_table_row_mismatch(
    claim_text: str,
    full_claim: str,
    prose_blob: str,
    table_mds: List[str],
) -> Optional[str]:
    """Catch table-row / wrong-cell numeric misattribution when a claim uniquely names ONE table row subject but uses a number from a DIFFERENT row."""
    if not claim_text or not table_mds:
        return None
    parsed_tables: List[List[List[str]]] = []
    for tmd in table_mds:
        rows = _parse_md_table_rows(tmd)
        if len(rows) >= 3:
            parsed_tables.append(rows)
    if not parsed_tables:
        return None

    full_norm = common.normalize_for_match(full_claim or claim_text)
    claim_nums = [
        t for t in common.extract_numeric_tokens(full_claim)
        if not (t["mantissa"] in ("0", "1", "2", "3", "4", "5") and not t["is_percent"] and not t["has_exponent"] and "." not in t["mantissa"])
    ]
    if not claim_nums:
        return None
    non_table_prose = "\n".join(ln for ln in prose_blob.splitlines() if not ln.strip().startswith("|"))

    for rows in parsed_tables:
        data_rows = rows[1:]
        matched_rows: List[Tuple[int, str, List[str]]] = []
        for r_idx, r in enumerate(data_rows):
            lbl = r[0].strip()
            if _label_matches_text(lbl, full_norm):
                matched_rows.append((r_idx, lbl, r))
        # Only audit when claim uniquely targets ONE row (not a multi-row comparison like "SC-15 vs SC-10" or "Transformer (big) vs ConvS2S Ensemble")
        if len(matched_rows) != 1:
            continue
        target_idx, target_lbl, target_row = matched_rows[0]
        header_text = " ".join(rows[0])

        # Build union of ALL rows across ALL same-page tables that belong to target_lbl
        # (prevents false positives when e.g. ResNet-152 appears in both Table 3 and Table 4 on the same page!)
        target_variants = set(_row_label_variants(target_lbl))
        same_subject_row_texts = [" ".join(target_row[1:])]
        for other_tbl in parsed_tables:
            for orow in other_tbl[1:]:
                if set(_row_label_variants(orow[0].strip())) & target_variants:
                    same_subject_row_texts.append(" ".join(orow[1:]))
        all_target_rows_text = " ".join(same_subject_row_texts)

        other_rows = [(i, r[0].strip(), " ".join(r[1:])) for i, r in enumerate(data_rows) if i != target_idx]
        for tok in claim_nums:
            if common.number_matches_source(tok, all_target_rows_text):
                continue
            # If number appears in non-table prose, do not falsely flag
            if non_table_prose and common.number_matches_source(tok, non_table_prose):
                continue
            for _, other_lbl, other_txt in other_rows:
                if tok["is_percent"] and "%" not in other_txt and not re.search(
                    r"%|percent|pct|rate|acc|err|top-|ratio|drop|gain|improv", header_text, re.IGNORECASE
                ):
                    continue
                if common.number_matches_source(tok, other_txt):
                    # Also check if the other row's label (including short ablation markers like '(A)') or primary model stem appears in full_claim
                    other_norm_raw = common.normalize_for_match(other_lbl)
                    if other_norm_raw and re.search(r"(?<![a-z0-9])" + re.escape(other_norm_raw) + r"(?![a-z0-9])", full_norm):
                        continue
                    other_stem = common.normalize_for_match(re.sub(r"\[\s*\d+.*?\]|\(.*?\)|[†‡*]", "", other_lbl).strip())
                    if len(other_stem) >= 4 and other_stem not in target_variants and re.search(r"(?<![a-z0-9])" + re.escape(other_stem) + r"(?![a-z0-9])", full_norm):
                        continue
                    return (
                        f"Table-row / wrong-cell mismatch: subject '{target_lbl}' is paired with value '{tok['raw']}', "
                        f"which belongs to a DIFFERENT table row ('{other_lbl}') rather than '{target_lbl}'."
                    )
    return None


def _schema_forbids_precond_field(case_plan: Optional[Dict[str, Any]], list_name: str) -> bool:
    """Return True if a strict output_contract schema explicitly forbids adding preconditions/conditions keys on finding items."""
    if not case_plan or not isinstance(case_plan.get("output_contract"), dict):
        return False
    oc = case_plan["output_contract"]
    raw_c = oc.get("raw_contract") if isinstance(oc.get("raw_contract"), dict) else oc
    rs = None
    for nk in ("result_json", "result_schema", "schema", "json_schema", "result"):
        if isinstance(raw_c.get(nk), dict) and ("properties" in raw_c[nk] or "required" in raw_c[nk]):
            rs = raw_c[nk]
            break
    if rs is None and isinstance(raw_c, dict) and ("properties" in raw_c or "required" in raw_c):
        rs = raw_c
    if not isinstance(rs, dict):
        return False
    props = rs.get("properties")
    if not isinstance(props, dict) or list_name not in props:
        return False
    arr_spec = props.get(list_name)
    if not isinstance(arr_spec, dict) or not isinstance(arr_spec.get("items"), dict):
        return False
    item_spec = arr_spec["items"]
    if item_spec.get("additionalProperties") is not False:
        return False
    item_props = item_spec.get("properties") if isinstance(item_spec.get("properties"), dict) else {}
    cond_keys = {"preconditions", "conditions", "assumptions", "scope", "validity_boundary"}
    return not any(ck in item_props for ck in cond_keys)


def audit_finding_semantics(
    result_data: Dict[str, Any],
    lookup: IndexLookup,
    strict: bool = False,
    case_plan: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """R3: Per-finding audit of scientific units, directional polarity, comparative group alignment, and conditions."""
    errors: List[str] = []
    warnings: List[str] = []
    findings_checked = 0
    findings_flagged = 0
    flagged_details: List[Dict[str, Any]] = []

    finding_lists: List[Tuple[str, List[Dict[str, Any]]]] = []
    for k in ("key_findings", "findings", "claims"):
        if isinstance(result_data.get(k), list):
            finding_lists.append((k, [x for x in result_data[k] if isinstance(x, dict)]))

    for list_name, items in finding_lists:
        precond_forbidden_by_schema = _schema_forbids_precond_field(case_plan, list_name)
        for idx, f in enumerate(items):
            jpath = f"$.{list_name}[{idx}]"
            ep_status = str(f.get("epistemic_status") or f.get("status") or "").lower()
            if ep_status in ("not_reported", "cannot_determine"):
                continue
            findings_checked += 1
            local_issues: List[str] = []

            claim_text = " ".join(
                str(f.get(k, "")) for k in ("finding", "claim", "statement", "summary", "result") if isinstance(f.get(k), str)
            ).strip()
            quant_text = " ".join(
                str(f.get(k, "")) for k in ("quantitative_evidence", "metrics", "value", "numbers") if isinstance(f.get(k), str)
            ).strip()
            full_claim = (claim_text + " " + quant_text).strip()

            # Collect exact cited source text: keep quotes separate from surrounding paragraphs so polarity checks prioritize exact cited quotes
            local_anchors = _extract_anchors_recursive(f, jpath)
            quote_parts: List[str] = []
            para_parts: List[str] = []
            same_page_te_parts: List[str] = []
            same_page_table_mds: List[str] = []
            for a in local_anchors:
                if a.get("quote"):
                    quote_parts.append(a["quote"])
                did = lookup.resolve_doc_id(a["doc_id"])
                if not did:
                    continue
                if a["para_idx"] is not None and (did, a["para_idx"]) in lookup.para_map:
                    prec = lookup.para_map[(did, a["para_idx"])]
                    para_parts.append(prec["text"])
                    te_txt = lookup.page_tables_eqs.get((did, prec["pdf_page"]))
                    if te_txt:
                        same_page_te_parts.append(te_txt)
                    same_page_table_mds.extend(lookup.page_table_mds.get((did, prec["pdf_page"]), []))
                elif a["pdf_page"] is not None:
                    hi = a.get("pdf_page_end") or a["pdf_page"]
                    for pnum in range(a["pdf_page"], hi + 1):
                        if (did, pnum) in lookup.page_text:
                            para_parts.append(lookup.page_text[(did, pnum)])
                        same_page_table_mds.extend(lookup.page_table_mds.get((did, pnum), []))
            quote_blob = "\n".join(quote_parts)
            src_blob = "\n".join(quote_parts + para_parts)
            unit_src_blob = "\n".join(quote_parts + para_parts + same_page_te_parts)
            if not src_blob:
                # A4: NEVER silently skip an unanchored finding! Explicitly mark unknown/needs_human_review & fail strict gate.
                msg = f"Unanchored finding at {jpath}: no resolvable source paragraph/page bound (semantic_status=unknown -> needs_human_review)."
                (errors if strict else warnings).append(msg)
                local_issues.append(msg)
                findings_flagged += 1
                flagged_details.append({"json_path": jpath, "semantic_status": "unknown_unanchored", "issues": local_issues, "recommended_status": "needs_human_review"})
                continue

            # 1. Strict Scientific Unit Grounding (includes same-page tables/equations so e.g. Table 2 'BLEU' never false-alarms while mW vs W still fails!)
            for u in common.extract_unit_tokens(full_claim):
                if not common.unit_matches_source(u, unit_src_blob):
                    msg = f"Unit mismatch at {jpath}: claimed unit '{u}' does not appear (with token boundary) in cited source text."
                    errors.append(msg)
                    local_issues.append(msg)

            # 1b. Metric-Identity Swap Check (A4)
            metric_msg = _check_metric_swap(claim_text, unit_src_blob)
            if metric_msg:
                msg = f"At {jpath}: {metric_msg}"
                errors.append(msg)
                local_issues.append(msg)

            # 1c. Negation / Significance Flip Check (A4)
            neg_msg = _check_negation_flip(claim_text, quote_blob or src_blob)
            if neg_msg:
                msg = f"At {jpath}: {neg_msg}"
                errors.append(msg)
                local_issues.append(msg)

            # 1d. Table-Row / Wrong-Cell Numeric Attribution Check (A4)
            embedded_tbls = []
            for blob_part in (quote_parts + para_parts):
                for rows_b in _extract_md_tables_from_text(blob_part):
                    embedded_tbls.append("\n".join("| " + " | ".join(r) + " |" for r in rows_b))
            tbl_msg = _check_table_row_mismatch(claim_text, full_claim, "\n".join(para_parts), same_page_table_mds + embedded_tbls)
            if tbl_msg:
                msg = f"At {jpath}: {tbl_msg}"
                errors.append(msg)
                local_issues.append(msg)

            # 2. Directional / Polarity Consistency Check (prioritize finding's exact verbatim quotes; fall back to cited paragraphs)
            claim_dirs = _extract_clause_directions(claim_text)
            quote_dirs = _extract_clause_directions(quote_blob) if quote_blob else {}
            para_dirs = _extract_clause_directions("\n".join(para_parts)) if para_parts else {}
            for cname, c_pols in claim_dirs.items():
                s_pols = quote_dirs.get(cname) or para_dirs.get(cname) or set()
                if len(c_pols) == 1 and len(s_pols) == 1 and c_pols != s_pols:
                    c_dir = next(iter(c_pols))
                    s_dir = next(iter(s_pols))
                    msg = (
                        f"Direction/polarity conflict at {jpath} on '{cname}': claim states {c_dir}, "
                        f"but cited source states {s_dir}. Verify raw text & mark needs_human_review until corrected."
                    )
                    errors.append(msg)
                    local_issues.append(msg)

            # 2b. Internal quantitative-delta vs verbal direction consistency
            if quant_text:
                m_from_to = re.search(r"from\s+(\d+(?:\.\d+)?)\s*(?:±\s*\d+(?:\.\d+)?)?\s*[A-Za-z/%·()]*\s+to\s+(\d+(?:\.\d+)?)", quant_text, re.IGNORECASE)
                if m_from_to:
                    v1, v2 = float(m_from_to.group(1)), float(m_from_to.group(2))
                    for cname, c_pols in claim_dirs.items():
                        if v2 > v1 and c_pols == {"DOWN"} and len(claim_dirs) == 1:
                            msg = f"Quantitative-vs-direction contradiction at {jpath}: quantitative evidence rises ({v1} -> {v2}) while claim states DOWN on '{cname}'."
                            if msg not in errors:
                                errors.append(msg)
                                local_issues.append(msg)

            # 3. Comparative Subject / Control Group Swap Check
            swap_msg = _check_group_swap(claim_text, quant_text, quote_blob or src_blob)
            if swap_msg:
                msg = f"At {jpath}: {swap_msg}"
                errors.append(msg)
                local_issues.append(msg)

            # 4. Mandatory Preconditions & Atmosphere/Regime Preservation Check (deadlock-safe under strict custom schemas!)
            precond = f.get("preconditions") or f.get("conditions") or f.get("assumptions") or f.get("scope")
            boundary = f.get("validity_boundary") or ""
            precond_text = " ".join(str(x) for x in precond) if isinstance(precond, list) else str(precond or "")
            has_precond = bool(precond_text.strip() and precond_text.strip() not in ("[]", "{}"))
            is_qual_only = (
                "qualitative_only" in quant_text.lower()
                or "not_reported" in quant_text.lower()
                or "not_reported" in precond_text.lower()
            )
            src_has_conditions = bool(_CONDITION_SIGNAL_RE.search(src_blob))
            if not has_precond and src_has_conditions and not is_qual_only:
                if precond_forbidden_by_schema:
                    # Strict custom schema forbids adding a preconditions key -> verify conditions appear inline in claim/quant text instead!
                    if not _CONDITION_SIGNAL_RE.search(full_claim):
                        msg = (
                            f"Missing inline experimental conditions at {jpath}: strict schema omits preconditions field, "
                            f"so claim/evidence text must explicitly preserve the cited source's experimental conditions."
                        )
                        warnings.append(msg)
                    src_atmo = _ATMOSPHERE_REGIME_RE.findall(src_blob)
                    if src_atmo and not _ATMOSPHERE_REGIME_RE.search(full_claim):
                        msg = (
                            f"Dropped critical atmosphere/humidity condition at {jpath}: cited source specifies {sorted(set(src_atmo))[:3]}, "
                            f"which must be preserved inline in claim text under strict schemas."
                        )
                        (errors if strict else warnings).append(msg)
                        local_issues.append(msg)
                else:
                    msg = (
                        f"Missing experimental preconditions at {jpath}: cited source states explicit regime/condition parameters, "
                        f"yet finding's preconditions/conditions field is empty."
                    )
                    (errors if strict else warnings).append(msg)
                    local_issues.append(msg)
            elif has_precond and not is_qual_only:
                # Check if cited source explicitly specifies a critical atmosphere/humidity regime (e.g. dry nitrogen, RH < 5%, vacuum) dropped from preconditions+claim
                src_atmo = _ATMOSPHERE_REGIME_RE.findall(src_blob)
                if src_atmo and not _ATMOSPHERE_REGIME_RE.search(precond_text + " " + claim_text):
                    msg = (
                        f"Dropped critical atmosphere/humidity condition at {jpath}: cited source specifies {sorted(set(src_atmo))[:3]}, "
                        f"but finding preconditions omit this regime condition."
                    )
                    (errors if strict else warnings).append(msg)
                    local_issues.append(msg)

            if local_issues:
                findings_flagged += 1
                flagged_details.append({"json_path": jpath, "issues": local_issues, "recommended_status": "needs_human_review"})

    return {
        "semantic_audit_passed": len(errors) == 0,
        "findings_checked": findings_checked,
        "findings_flagged": findings_flagged,
        "flagged_details": flagged_details,
        "errors": errors,
        "warnings": warnings,
        "limitation_note": "Rule-based checks audit unit boundaries, metric-family identity, negation flips, polarity conflicts, comparative control swaps, table-row/cell attribution, unanchored findings, and experimental conditions; subtle domain nuances still require Agent/human reread of cited source paragraphs.",
    }


def audit_numeric_grounding(result_data: Dict[str, Any], lookup: IndexLookup) -> Dict[str, Any]:
    """Verify numerical values in claims appear in cited source text (zero denominator -> None/N/A).

    Key findings and section notes are audited strictly against their local cited anchors.
    Macro overview synthesis containers (paper_card/paper_cards/comparison) distinguish numbers
    verified elsewhere in the cited document corpus (low-severity informational note) from
    truly ungrounded numbers (medium warning).
    """
    checked = 0
    grounded = 0
    synthesis_corpus_verified = 0
    mismatches: List[Dict[str, Any]] = []
    warnings: List[str] = []

    claim_keys = ("claim", "finding", "statement", "result", "summary", "metric", "metrics", "value", "quantitative_evidence")
    anchor_holder_keys = ("anchors", "evidence", "sources", "citations", "anchor", "source_anchor", "pdf_page", "page")
    doc_corpus_cache: Dict[str, str] = {}

    def _get_doc_corpus(did: str) -> str:
        if did not in doc_corpus_cache:
            d = lookup.docs.get(did) or {}
            parts = [lookup.page_text.get((did, pg), "") for pg in range(1, int(d.get("total_pages", 0)) + 1)]
            parts.extend(lookup.page_tables_eqs.get((did, pg), "") for pg in range(1, int(d.get("total_pages", 0)) + 1))
            doc_corpus_cache[did] = "\n".join(p for p in parts if p)
        return doc_corpus_cache[did]

    def _walk(obj: Any, path: str) -> None:
        nonlocal checked, grounded, synthesis_corpus_verified
        if isinstance(obj, dict):
            has_claim = any(isinstance(obj.get(k), str) and obj.get(k).strip() for k in claim_keys)
            has_anc = any(k in obj for k in anchor_holder_keys)
            if has_claim and has_anc:
                ep_status = str(obj.get("epistemic_status") or obj.get("status") or "").lower()
                if ep_status not in ("not_reported", "cannot_determine"):
                    claim_text = " ".join(str(obj.get(k, "")) for k in claim_keys if isinstance(obj.get(k), str))
                    local_anchors = _extract_anchors_recursive(obj, path)
                    src_chunks: List[str] = []
                    cited_dids: set[str] = set()
                    for a in local_anchors:
                        did = lookup.resolve_doc_id(a["doc_id"])
                        if not did:
                            continue
                        cited_dids.add(did)
                        if a["para_idx"] is not None and (did, a["para_idx"]) in lookup.para_map:
                            prec = lookup.para_map[(did, a["para_idx"])]
                            src_chunks.append(prec["text"])
                            if prec.get("continues_next") and (did, a["para_idx"] + 1) in lookup.para_map:
                                src_chunks.append(lookup.para_map[(did, a["para_idx"] + 1)]["text"])
                            te_txt = lookup.page_tables_eqs.get((did, prec["pdf_page"]))
                            if te_txt:
                                src_chunks.append(te_txt)
                        elif a["pdf_page"] is not None:
                            hi = a.get("pdf_page_end") or a["pdf_page"]
                            for pnum in range(a["pdf_page"], hi + 1):
                                if (did, pnum) in lookup.page_text:
                                    src_chunks.append(lookup.page_text[(did, pnum)])
                    if src_chunks:
                        src_blob = "\n".join(src_chunks)
                        is_macro_synthesis = path.startswith(("$.paper_card", "$.paper_cards", "$.comparison", "$.cross_paper_comparison"))
                        for tok in common.extract_numeric_tokens(claim_text):
                            if tok["mantissa"] in ("0", "1", "2", "3") and not tok["is_percent"] and not tok["has_exponent"]:
                                continue
                            checked += 1
                            if common.number_matches_source(tok, src_blob):
                                grounded += 1
                            elif is_macro_synthesis and any(common.number_matches_source(tok, _get_doc_corpus(cd)) for cd in cited_dids):
                                grounded += 1
                                synthesis_corpus_verified += 1
                                warnings.append(f"Synthesis cross-section number at {path}: value '{tok['raw']}' verified in cited document corpus (not in local overview anchor).")
                            else:
                                mismatches.append({"json_path": path, "number": tok["raw"], "claim_preview": claim_text[:140]})
                                warnings.append(f"Numeric grounding warning at {path}: value '{tok['raw']}' not found in cited anchor text.")
            for k, v in obj.items():
                _walk(v, f"{path}.{k}")
        elif isinstance(obj, list):
            for i, it in enumerate(obj):
                _walk(it, f"{path}[{i}]")

    _walk(result_data, "$")
    return {
        "numbers_checked": checked,
        "numbers_grounded": grounded,
        "synthesis_corpus_verified": synthesis_corpus_verified,
        "numeric_grounding_rate": round(grounded / checked, 4) if checked > 0 else None,
        "mismatches": mismatches,
        "warnings": warnings,
    }


def audit_section_alignment(result_data: Dict[str, Any], lookup: IndexLookup) -> Dict[str, Any]:
    """R6: Per-document section coverage & order fidelity across ALL indexed documents (not just doc[0])."""
    warnings: List[str] = []
    reported_all: List[Dict[str, Any]] = []

    def _find_sec_lists(obj: Any) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k.lower() in ("sections", "section_summaries", "section_notes", "chapter_summaries", "structure_outline") and isinstance(v, list):
                    reported_all.extend(x for x in v if isinstance(x, dict))
                else:
                    _find_sec_lists(v)
        elif isinstance(obj, list):
            for it in obj:
                _find_sec_lists(it)

    _find_sec_lists(result_data)
    if not reported_all or not lookup.doc_order:
        return {
            "section_list_found": False,
            "per_document": {},
            "source_core_sections": 0,
            "covered_sections": 0,
            "coverage_rate": None,
            "order_fidelity": None,
            "missing_sections": [],
            "warnings": ["No explicit section_summaries/sections array detected in result.json (ok only if output_contract does not include sections)."],
        }

    per_doc: Dict[str, Any] = {}
    total_core = 0
    total_cov = 0
    all_missing: List[str] = []
    order_scores: List[float] = []

    for did in lookup.doc_order:
        d = lookup.docs[did]
        core_secs = [
            s for s in d.get("sections", [])
            if s["sec_id"] != "S0"
            and not re.match(r"^(?:\d+\.?\s*)?(?:references|bibliography|acknowledg|参考文献|致谢)", s["heading"].lower())
        ]
        if not core_secs:
            continue

        # Filter reported entries belonging to this doc (or all entries if single-doc / unspecified doc_id)
        doc_reported = []
        for ritem in reported_all:
            rdoc = ritem.get("doc_id") or ritem.get("source_doc")
            if not rdoc:
                # Pick first anchor carrying an explicit doc_id (skip outer section dict that only has page_start)
                r_ancs = _extract_anchors_recursive(ritem, "$")
                rdoc = next((a["doc_id"] for a in r_ancs if a.get("doc_id")), None)
            resolved = lookup.resolve_doc_id(rdoc) if rdoc else (did if len(lookup.doc_order) == 1 else None)
            if resolved == did or (resolved is None and len(lookup.doc_order) == 1):
                doc_reported.append(ritem)

        matched_indices: List[int] = []
        covered_set = set()
        for ritem in doc_reported:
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

        missing = [f"[{did}] {core_secs[i]['sec_id']} ({core_secs[i]['heading']})" for i in range(len(core_secs)) if i not in covered_set]
        cov = round(len(covered_set) / len(core_secs), 4)
        if len(matched_indices) >= 2:
            in_order = sum(1 for a, b in zip(matched_indices, matched_indices[1:]) if a <= b)
            ord_fid = round(in_order / (len(matched_indices) - 1), 4)
        elif len(matched_indices) == 1:
            ord_fid = 1.0
        else:
            ord_fid = 0.0

        per_doc[did] = {"source_core_sections": len(core_secs), "covered_sections": len(covered_set), "coverage_rate": cov, "order_fidelity": ord_fid, "missing_sections": missing}
        total_core += len(core_secs)
        total_cov += len(covered_set)
        all_missing.extend(missing)
        order_scores.append(ord_fid)

    agg_cov = round(total_cov / total_core, 4) if total_core > 0 else None
    agg_ord = round(sum(order_scores) / len(order_scores), 4) if order_scores else None
    if all_missing:
        warnings.append(f"Section alignment: {len(all_missing)}/{total_core} source section(s) not matched across {len(per_doc)} doc(s): {all_missing[:8]}")
    if agg_ord is not None and agg_ord < 1.0:
        warnings.append(f"Section order drift detected (order_fidelity={agg_ord}); align section notes to each paper's original order.")

    return {
        "section_list_found": True,
        "per_document": per_doc,
        "source_core_sections": total_core,
        "covered_sections": total_cov,
        "coverage_rate": agg_cov,
        "order_fidelity": agg_ord,
        "missing_sections": all_missing,
        "warnings": warnings,
    }


def _value_is_substantive(val: Any) -> bool:
    """R6: True ONLY if a dimension value has real non-empty content or an evidenced not_reported record."""
    if val is None:
        return False
    if isinstance(val, str):
        return len(val.strip()) >= 6
    if isinstance(val, list):
        return any(_value_is_substantive(x) for x in val)
    if isinstance(val, dict):
        if str(val.get("epistemic_status", "")).lower() in ("not_reported", "cannot_determine"):
            return bool(val.get("searched_probes") or val.get("summary") or val.get("reason"))
        for k in ("summary", "description", "statement", "text", "value", "finding", "claim", "details"):
            if k in val and _value_is_substantive(val[k]):
                return True
        return any(_value_is_substantive(v) for k, v in val.items() if k not in ("epistemic_status", "verification_mode", "anchors"))
    return False


def audit_scientific_quality(result_data: Dict[str, Any], doc_index: Dict[str, Any]) -> Dict[str, Any]:
    """R6: Non-empty 6-dimension check (never counts empty keys!), precondition binding, KP dedup, honesty checks."""
    warnings: List[str] = []
    duplicates: List[str] = []

    card = result_data.get("paper_card") if isinstance(result_data.get("paper_card"), dict) else {}
    cards_list = [c for c in (result_data.get("paper_cards") or []) if isinstance(c, dict)] if isinstance(result_data.get("paper_cards"), list) else []
    dim_sources = ([card] if card else []) + cards_list + [result_data]
    dim_key_map = {
        "research_question": ("research_question", "research_problem", "problem_statement", "core_problem"),
        "data_and_materials": ("data_and_materials", "datasets", "data", "materials", "datasets_and_materials"),
        "method_and_conditions": ("method_and_conditions", "methodology", "methods", "method"),
        "key_findings": ("key_findings_summary", "key_findings", "findings", "main_findings", "results"),
        "conclusions": ("conclusions", "conclusion", "takeaways"),
        "limitations_and_boundaries": ("limitations_and_boundaries", "limitations", "limitations_and_caveats", "validity_boundary"),
    }
    covered_dims: List[str] = []
    for dim, keys in dim_key_map.items():
        hit = False
        for src in dim_sources:
            for k in keys:
                if k in src and _value_is_substantive(src[k]):
                    hit = True
                    break
            if hit:
                break
        if hit:
            covered_dims.append(dim)
    missing_dims = [dim for dim in dim_key_map if dim not in covered_dims]
    if missing_dims and str(result_data.get("status", "")).lower() == "completed":
        warnings.append(f"Core scientific dimensions missing or empty: {missing_dims}.")

    # Precondition-binding rate on findings
    findings_list: List[Dict[str, Any]] = []
    for k in ("key_findings", "findings", "claims"):
        if isinstance(result_data.get(k), list):
            findings_list.extend(x for x in result_data[k] if isinstance(x, dict))
    bound_count = 0
    for f in findings_list:
        cond = f.get("preconditions") or f.get("conditions") or f.get("assumptions") or f.get("scope") or f.get("validity_boundary")
        if _value_is_substantive(cond):
            bound_count += 1
    precond_rate = round(bound_count / len(findings_list), 4) if findings_list else None
    if findings_list and precond_rate is not None and precond_rate < 1.0:
        warnings.append(f"Precondition binding: {bound_count}/{len(findings_list)} findings include substantive preconditions/scope.")

    # Knowledge-point deduplication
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

    # OCR / encrypted / label-mismatch honesty check
    serialized = json.dumps(result_data, ensure_ascii=False).lower()
    for d in doc_index.get("documents", []):
        if d.get("ocr_pages") and "ocr" not in serialized:
            warnings.append(f"Document '{d['doc_id']}' used OCR on pages {d['ocr_pages']}, but 'ocr' is not disclosed in uncertainty/sources.")
        if d.get("status") in ("encrypted_pdf", "permission_restricted", "missing_file", "empty_file", "parse_failed"):
            st = str(result_data.get("status", "")).lower()
            if st in ("ok", "success", "completed"):
                warnings.append(f"Document '{d['doc_id']}' had extraction status '{d['status']}', yet result.json claims status='{st}'!")
    for alert in doc_index.get("label_mismatch_alerts", []):
        if not result_data.get("uncertainty") and not result_data.get("conflicts"):
            warnings.append(f"Label mismatch alert existed ({alert['label_key']}); disclose actual file content in uncertainty/conflicts.")

    return {
        "core_dimensions_covered": len(covered_dims),
        "core_dimensions_total": len(dim_key_map),
        "missing_dimensions": missing_dims,
        "findings_count": len(findings_list),
        "precondition_binding_rate": precond_rate,
        "duplicate_terms": duplicates,
        "warnings": warnings,
    }


def _parse_md_frontmatter(md_text: str) -> Dict[str, str]:
    """Parse simple key: value YAML frontmatter from rendered Markdown."""
    m = re.match(r"^---\r?\n(.*?)\r?\n---", md_text, re.DOTALL)
    if not m:
        return {}
    out: Dict[str, str] = {}
    for ln in m.group(1).splitlines():
        if ":" in ln:
            k, v = ln.split(":", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


_CANONICAL_CSV_COLUMNS = [
    "case_id", "status", "title", "authors", "year", "venue", "language",
    "research_question", "data_and_materials", "method_and_conditions",
    "key_findings", "conclusions", "limitations_and_boundaries",
    "unreported_items", "conflicts", "uncertainty",
]


def _load_expected_csv_columns() -> List[str]:
    cfg = Path(__file__).resolve().parent.parent / "templates" / "paper_card_columns.json"
    if cfg.exists():
        try:
            data = common.load_json(cfg)
            cols = data.get("columns") if isinstance(data, dict) else None
            if isinstance(cols, list) and cols:
                if all(isinstance(c, dict) and c.get("name") for c in cols):
                    return [str(c["name"]) for c in cols]
                if all(isinstance(c, str) for c in cols):
                    return list(cols)
        except Exception:
            pass
    return list(_CANONICAL_CSV_COLUMNS)


def _classify_structured_warnings(
    contract_res: Dict[str, Any],
    anchor_res: Dict[str, Any],
    semantic_res: Dict[str, Any],
    numeric_res: Dict[str, Any],
    section_res: Dict[str, Any],
    qual_res: Dict[str, Any],
    rendered_res: Dict[str, Any],
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """A5: Classify all warnings into high / medium / low with machine-readable code & disposition."""
    items: List[Dict[str, Any]] = []
    counts = {"high": 0, "medium": 0, "low": 0}

    def _add(severity: str, code: str, message: str, jpath: str = "$") -> None:
        counts[severity] += 1
        disp = "blocking_high_warning" if severity == "high" else ("needs_review" if severity == "medium" else "informational")
        items.append({"severity": severity, "code": code, "json_path": jpath, "message": message, "disposition": disp})

    def _extract_jpath(msg: str) -> str:
        m = re.search(r"(\$\.[A-Za-z0-9_\[\]\.]+)", msg)
        return m.group(1) if m else "$"

    for w in contract_res.get("warnings", []):
        _add("medium", "contract_warning", w, _extract_jpath(w))
    for w in anchor_res.get("warnings", []):
        if "very short" in w:
            _add("medium", "short_quote", w, _extract_jpath(w))
        else:
            _add("low", "anchor_warning", w, _extract_jpath(w))
    for w in semantic_res.get("warnings", []):
        if "Unanchored finding" in w:
            _add("high", "unanchored_finding", w, _extract_jpath(w))
        elif "Dropped critical atmosphere" in w or "Missing experimental preconditions" in w:
            _add("high", "missing_condition_regime", w, _extract_jpath(w))
        else:
            _add("medium", "semantic_warning", w, _extract_jpath(w))
    for w in numeric_res.get("warnings", []):
        if w.startswith("Synthesis cross-section number"):
            _add("low", "synthesis_cross_section_number", w, _extract_jpath(w))
        else:
            _add("medium", "numeric_grounding_mismatch", w, _extract_jpath(w))
    for w in section_res.get("warnings", []):
        if "No explicit section_summaries" in w:
            _add("low", "section_list_absent", w, "$.sections")
        elif "Section order drift" in w:
            sev = "high" if (section_res.get("order_fidelity") is not None and section_res["order_fidelity"] < 0.85) else "medium"
            _add(sev, "section_order_drift", w, "$.sections")
        else:
            sev = "high" if (section_res.get("coverage_rate") is not None and section_res["coverage_rate"] < 0.80) else "medium"
            _add(sev, "missing_core_sections", w, "$.sections")
    for w in qual_res.get("warnings", []):
        if "extraction status" in w and "claims status=" in w:
            _add("high", "status_honesty_conflict", w, "$.status")
        elif "used OCR on pages" in w and "not disclosed" in w:
            _add("high", "ocr_undisclosed", w, "$.uncertainty")
        elif "Label mismatch alert existed" in w:
            _add("high", "label_mismatch_undisclosed", w, "$.conflicts")
        elif "Duplicate knowledge point" in w or "Alias collision" in w:
            _add("medium", "duplicate_kp_term", w, "$.knowledge_points")
        elif "Core scientific dimensions missing" in w:
            _add("medium", "missing_core_dimensions", w, "$.paper_card")
        else:
            _add("medium", "quality_warning", w, "$")
    for w in rendered_res.get("warnings", []):
        if "Draft " in w and "not yet synced" in w:
            _add("low", "draft_companion_unsynced", w, "$")
        else:
            _add("medium", "companion_warning", w, "$")
    return items, counts


def audit_rendered_companions(
    result_data: Dict[str, Any],
    result_sha256: str,
    summary_metrics: Dict[str, Any],
    output_dir: Path,
    verify_rendered: bool,
    case_plan: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """R4 + A6: Verify rendered Markdown/CSV/JSONL content, columns, row counts, cross-references, and SHA-256."""
    errors: List[str] = []
    warnings: List[str] = []
    checks: Dict[str, Any] = {}
    companion_sha256: Dict[str, str] = {}
    cid = str(result_data.get("case_id", ""))

    req_files = list((case_plan or {}).get("output_contract", {}).get("required_files") or [])

    def _rel_out_path(raw_rf: str) -> str:
        s = str(raw_rf).replace("\\", "/").strip()
        if s.startswith("/app/output/"):
            return s[len("/app/output/"):].lstrip("/")
        if s.startswith("output/"):
            return s[len("output/"):].lstrip("/")
        return s.lstrip("/") if "/" in s and not s.startswith("/") else Path(s).name

    req_rels = [_rel_out_path(f) for f in req_files]
    md_names = [n for n in req_rels if n.lower().endswith(".md")] or ["structured_notes.md"]
    if "structured_notes.md" not in md_names and (output_dir / "structured_notes.md").exists():
        md_names.append("structured_notes.md")
    csv_names = [n for n in req_rels if n.lower().endswith(".csv")] or ["paper_card.csv"]
    jsonl_names = [n for n in req_rels if n.lower().endswith(".jsonl")] or ["knowledge_points.jsonl"]

    for md_name in md_names:
        md_path = output_dir / md_name
        if not md_path.exists():
            continue
        companion_sha256[md_name] = common.sha256_file(md_path)
        md_txt = md_path.read_text(encoding="utf-8", errors="replace")
        fm = _parse_md_frontmatter(md_txt)
        md_ok = True
        reasons: List[str] = []
        if fm.get("case_id") != cid:
            md_ok = False
            reasons.append(f"frontmatter case_id='{fm.get('case_id')}' != '{cid}'")
        if fm.get("result_sha256") != result_sha256:
            md_ok = False
            reasons.append(f"frontmatter result_sha256='{fm.get('result_sha256')}' != current '{result_sha256}' (stale Markdown!)")
        if verify_rendered:
            exp_anc = "N/A" if summary_metrics["anchor_valid_rate"] is None else str(summary_metrics["anchor_valid_rate"])
            exp_q = "N/A" if summary_metrics["quote_verified_rate"] is None else str(summary_metrics["quote_verified_rate"])
            if fm.get("anchor_valid_rate") != exp_anc:
                md_ok = False
                reasons.append(f"frontmatter anchor_valid_rate='{fm.get('anchor_valid_rate')}' != report '{exp_anc}'")
            if fm.get("quote_verified_rate") != exp_q:
                md_ok = False
                reasons.append(f"frontmatter quote_verified_rate='{fm.get('quote_verified_rate')}' != report '{exp_q}'")
            if not md_ok:
                errors.append(f"Rendered {md_name} binding mismatch: {'; '.join(reasons)}. Re-run render_notes.py --report.")
        elif not md_ok:
            warnings.append(f"Draft {md_name} not yet synced to latest verified report ({'; '.join(reasons)}).")
        checks[md_name] = {"ok": md_ok, "reasons": reasons, "sha256": companion_sha256[md_name]}

    # A6: Strict CSV column schema, multi-paper row coverage, and case_id check
    expected_csv_cols = _load_expected_csv_columns()
    multi_cards = result_data.get("paper_cards") if isinstance(result_data.get("paper_cards"), list) else []
    expected_min_rows = len([c for c in multi_cards if isinstance(c, dict)]) if len(multi_cards) >= 2 else 1

    for csv_name in csv_names:
        csv_path = output_dir / csv_name
        if not csv_path.exists():
            continue
        companion_sha256[csv_name] = common.sha256_file(csv_path)
        try:
            with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f)
                fieldnames = list(reader.fieldnames or [])
                rows = list(reader)
            csv_reasons: List[str] = []
            missing_cols = [c for c in expected_csv_cols if c not in fieldnames]
            if missing_cols:
                csv_reasons.append(f"missing required columns: {missing_cols}")
            if len(rows) < expected_min_rows:
                csv_reasons.append(f"row count {len(rows)} < expected papers {expected_min_rows}")
            for r_i, r in enumerate(rows):
                if r.get("case_id") != cid:
                    csv_reasons.append(f"row[{r_i}].case_id='{r.get('case_id')}' != '{cid}'")
                if not str(r.get("title") or "").strip():
                    csv_reasons.append(f"row[{r_i}].title is empty")
            csv_ok = len(csv_reasons) == 0
            if not csv_ok:
                (errors if verify_rendered else warnings).append(f"{csv_name} companion audit failed: {'; '.join(csv_reasons)}.")
            checks[csv_name] = {"ok": csv_ok, "rows": len(rows), "columns": len(fieldnames), "reasons": csv_reasons, "sha256": companion_sha256[csv_name]}
        except Exception as exc:
            (errors if verify_rendered else warnings).append(f"{csv_name} parse error: {exc}")
            checks[csv_name] = {"ok": False, "error": str(exc), "sha256": companion_sha256[csv_name]}

    # A6: Strict JSONL schema, deduplication, and cross-reference back to result.json (rejects orphan records!)
    valid_kp_ids: set[str] = set()
    for kp_key in ("knowledge_points", "glossary", "concepts"):
        if isinstance(result_data.get(kp_key), list):
            for idx_k, kp in enumerate(result_data[kp_key], start=1):
                if isinstance(kp, dict):
                    valid_kp_ids.add(str(kp.get("id") or kp.get("kp_id") or f"KP{idx_k}"))
    valid_finding_ids: set[str] = set()
    for f_key in ("key_findings", "findings", "claims"):
        if isinstance(result_data.get(f_key), list):
            for idx_f, f in enumerate(result_data[f_key], start=1):
                if isinstance(f, dict):
                    valid_finding_ids.add(str(f.get("id") or f.get("finding_id") or f"F{idx_f}"))

    for jsonl_name in jsonl_names:
        jsonl_path = output_dir / jsonl_name
        if not jsonl_path.exists():
            continue
        companion_sha256[jsonl_name] = common.sha256_file(jsonl_path)
        bad_lines = 0
        line_cnt = 0
        seen_rec_keys: set[Tuple[str, str]] = set()
        jsonl_reasons: List[str] = []
        for lno, ln in enumerate(jsonl_path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
            if not ln.strip():
                continue
            line_cnt += 1
            try:
                rec = json.loads(ln)
                if not isinstance(rec, dict):
                    bad_lines += 1
                    jsonl_reasons.append(f"line {lno}: not a JSON object")
                    continue
                if rec.get("case_id") != cid:
                    bad_lines += 1
                    jsonl_reasons.append(f"line {lno}: case_id='{rec.get('case_id')}' != '{cid}'")
                    continue
                rtype = str(rec.get("record_type") or "")
                rid = str(rec.get("id") or "").strip()
                if rtype not in ("knowledge_point", "finding") or not rid or not str(rec.get("statement") or "").strip():
                    bad_lines += 1
                    jsonl_reasons.append(f"line {lno}: missing required fields (record_type/id/statement)")
                    continue
                if (rtype, rid) in seen_rec_keys:
                    bad_lines += 1
                    jsonl_reasons.append(f"line {lno}: duplicate ({rtype}, {rid})")
                    continue
                seen_rec_keys.add((rtype, rid))
                # Cross-reference against main result.json (reject orphan records!)
                if rtype == "knowledge_point" and rid not in valid_kp_ids:
                    bad_lines += 1
                    jsonl_reasons.append(f"line {lno}: orphan knowledge_point id='{rid}' not found in result.json")
                elif rtype == "finding" and rid not in valid_finding_ids:
                    bad_lines += 1
                    jsonl_reasons.append(f"line {lno}: orphan finding id='{rid}' not found in result.json")
            except Exception as exc:
                bad_lines += 1
                jsonl_reasons.append(f"line {lno}: invalid JSON ({exc})")
        j_ok = bad_lines == 0
        if not j_ok:
            (errors if verify_rendered else warnings).append(
                f"{jsonl_name} companion audit failed ({bad_lines}/{line_cnt} bad lines): {'; '.join(jsonl_reasons[:5])}."
            )
        checks[jsonl_name] = {"ok": j_ok, "records": line_cnt, "bad_lines": bad_lines, "reasons": jsonl_reasons[:8], "sha256": companion_sha256[jsonl_name]}

    return {"checks": checks, "companion_sha256": companion_sha256, "errors": errors, "warnings": warnings}


def _fmt_rate(val: Optional[float]) -> str:
    return "N/A" if val is None else f"{val * 100:.1f}%"


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify structured reading notes against contract, doc_index, semantic rules, and rendered companions.")
    parser.add_argument("--result", default="/app/output/result.json", help="Path to result.json")
    parser.add_argument("--index", default="/app/work/doc_index.json", help="Path to doc_index.json")
    parser.add_argument("--plan", default="/app/work/case_plan.json", help="Path to case_plan.json")
    parser.add_argument("--output-dir", default="/app/output", help="Output directory")
    parser.add_argument("--report", default="/app/work/verification_report.json", help="Where to save verification_report.json")
    parser.add_argument("--strict", action="store_true", help="Exit nonzero if errors or high-severity warnings exist, or anchor/quote rates < 0.95")
    parser.add_argument("--allow-high-warnings", action="store_true", help="Debug only: do not fail --strict on high-severity warnings")
    parser.add_argument("--verify-rendered", action="store_true", help="Strictly enforce companion Markdown/CSV/JSONL binding to current result_sha256 & metrics")
    args = parser.parse_args()

    result_path = Path(args.result)
    index_path = Path(args.index)
    plan_path = Path(args.plan)
    output_dir = Path(args.output_dir)
    report_path = Path(args.report)

    if not result_path.exists():
        print(f"ERROR: Result file not found: {result_path}", file=sys.stderr)
        return 2
    raw_result_bytes = result_path.read_bytes()
    result_sha256 = common.sha256_bytes(raw_result_bytes)
    try:
        result_data = json.loads(raw_result_bytes.decode("utf-8-sig"))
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
    semantic_res = audit_finding_semantics(result_data, lookup, strict=args.strict, case_plan=case_plan)
    numeric_res = audit_numeric_grounding(result_data, lookup)
    section_res = audit_section_alignment(result_data, lookup)
    qual_res = audit_scientific_quality(result_data, doc_index)

    summary_metrics = {
        "contract_ok": contract_res["contract_ok"],
        "semantic_audit_passed": semantic_res["semantic_audit_passed"],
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
    }
    rendered_res = audit_rendered_companions(result_data, result_sha256, summary_metrics, output_dir, verify_rendered=args.verify_rendered, case_plan=case_plan)

    all_errors = contract_res["errors"] + anchor_res["errors"] + semantic_res["errors"] + rendered_res["errors"]
    all_warnings = (
        contract_res["warnings"]
        + anchor_res["warnings"]
        + semantic_res["warnings"]
        + numeric_res["warnings"]
        + section_res["warnings"]
        + qual_res["warnings"]
        + rendered_res["warnings"]
    )
    structured_warnings, warn_by_sev = _classify_structured_warnings(
        contract_res, anchor_res, semantic_res, numeric_res, section_res, qual_res, rendered_res,
    )
    summary_metrics["error_count"] = len(all_errors)
    summary_metrics["warning_count"] = len(all_warnings)
    summary_metrics["warning_counts_by_severity"] = warn_by_sev

    passed = len(all_errors) == 0
    if args.strict and not args.allow_high_warnings and warn_by_sev["high"] > 0:
        passed = False
    if args.strict and anchor_res["total_anchors"] > 0:
        if anchor_res["anchor_valid_rate"] < 0.95:
            passed = False
        if anchor_res["quote_verified_rate"] is not None and anchor_res["quote_verified_rate"] < 0.95:
            passed = False

    report = {
        "schema_version": "verification-report/v4",
        "case_id": result_data.get("case_id"),
        "result_sha256": result_sha256,
        "passed": passed,
        "result_path": str(result_path.resolve()),
        "summary_metrics": summary_metrics,
        "warning_counts_by_severity": warn_by_sev,
        "structured_warnings": structured_warnings,
        "contract_audit": contract_res,
        "anchor_audit": anchor_res,
        "semantic_audit": semantic_res,
        "numeric_audit": numeric_res,
        "section_audit": section_res,
        "knowledge_and_honesty_audit": qual_res,
        "rendered_companions_audit": rendered_res,
    }
    common.save_json(report_path, report)

    print(f"[verify_notes v4] passed={passed} | sha256={result_sha256[:12]} | report -> {report_path}")
    print(
        f"  contract_ok={summary_metrics['contract_ok']} | semantic_ok={summary_metrics['semantic_audit_passed']} "
        f"| anchors={anchor_res['valid_anchors']}/{summary_metrics['total_anchors']} ({_fmt_rate(summary_metrics['anchor_valid_rate'])}) "
        f"| quote_text_hits={anchor_res['verified_quotes']}/{summary_metrics['total_quotes']} ({_fmt_rate(summary_metrics['quote_verified_rate'])}) "
        f"| numbers={numeric_res['numbers_grounded']}/{summary_metrics['numbers_checked']} ({_fmt_rate(summary_metrics['numeric_grounding_rate'])}) "
        f"| dims={summary_metrics['core_dimensions_covered']} | precond_bound={summary_metrics['precondition_binding_rate']}"
        f" | warnings(H/M/L)={warn_by_sev['high']}/{warn_by_sev['medium']}/{warn_by_sev['low']}"
    )
    if summary_metrics["section_coverage_rate"] is not None:
        print(f"  sections: coverage={_fmt_rate(summary_metrics['section_coverage_rate'])} | order_fidelity={_fmt_rate(summary_metrics['section_order_fidelity'])}")
    if all_errors:
        print(f"  HARD ERRORS ({len(all_errors)}) — FIX THESE:")
        for e in all_errors[:25]:
            print(f"    [ERR] {e}")
    high_warns = [w for w in structured_warnings if w["severity"] == "high"]
    if high_warns:
        print(f"  HIGH-SEVERITY WARNINGS ({len(high_warns)}) — BLOCKING RELEASE GATE:")
        for hw in high_warns[:15]:
            print(f"    [HIGH/{hw['code']}] {hw['message']}")
    if all_warnings:
        print(f"  QUALITY WARNINGS ({len(all_warnings)}) — REVIEW:")
        for w in all_warnings[:20]:
            print(f"    [WARN] {w}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

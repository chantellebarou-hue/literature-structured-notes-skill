#!/usr/bin/env python3
"""Shared utilities for the literature-structured-notes Skill.

Zero third-party dependencies required; gracefully probes optional PDF/OCR/Office
libraries and CLI tools available in the runtime container.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

sys.dont_write_bytecode = True


def configure_utf8_stdio() -> None:
    """Reconfigure stdout/stderr to UTF-8 so CJK headings/JSON never trigger cp950/cp936 UnicodeEncodeError on Windows."""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def subprocess_utf8_env() -> Dict[str, str]:
    """Return child-process environment forcing UTF-8 Python stdio."""
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


configure_utf8_stdio()

LIGATURE_MAP = str.maketrans({
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "st",
    "\ufb06": "st",
    "\u00a0": " ",
    "\u2002": " ",
    "\u2003": " ",
    "\u2009": " ",
    "\u200a": " ",
    "\u200b": "",
    "\u200c": "",
    "\u200d": "",
    "\ufeff": "",
    "\u00ad": "",
})

PUNCT_NORMALIZE_MAP = str.maketrans({
    "\u2018": "'",
    "\u2019": "'",
    "\u201a": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u201e": '"',
    "\u2010": "-",
    "\u2011": "-",
    "\u2012": "-",
    "\u2013": "-",
    "\u2014": "-",
    "\u2212": "-",
    "\u00b7": ".",
    "\u3002": ".",
    "\uff0c": ",",
    "\uff1a": ":",
    "\uff1b": ";",
    "\uff08": "(",
    "\uff09": ")",
    "\uff3b": "[",
    "\uff3d": "]",
    "\uff05": "%",
})

# Compound prefixes that clearly remain hyphenated across line breaks (avoiding short English word starts like in-/re-/co-/sub-/pre-).
KEEP_HYPHEN_PREFIXES = {
    "self", "non", "multi", "cross", "high", "low", "long", "short",
    "real", "full", "semi", "quasi", "meta", "zero", "one", "two",
    "three", "few", "fine", "well", "open", "closed", "large", "small",
    "deep", "wide", "state", "anti", "counter",
}


def clean_pdf_text(text: str) -> str:
    """Normalize ligatures, control chars, and line-wrap hyphens without distorting meaning."""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.translate(LIGATURE_MAP)
    # Remove stray control chars except newline and tab
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    # De-hyphenate words split across line breaks
    def _join_hyphen(m: re.Match[str]) -> str:
        left, right = m.group(1), m.group(2)
        if left.lower() in KEEP_HYPHEN_PREFIXES:
            return f"{left}-{right}"
        return f"{left}{right}"

    text = re.sub(r"([A-Za-z]{2,})-\s*\n\s*([a-z]{2,})", _join_hyphen, text)
    # Collapse excess spaces inside lines while preserving paragraph newlines
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")]
    return "\n".join(lines).strip()


def collapse_whitespace(text: str) -> str:
    """Collapse all whitespace runs into single spaces."""
    return re.sub(r"\s+", " ", text or "").strip()


def normalize_for_match(text: str) -> str:
    """Produce a canonical comparison form tolerant to PDF ligatures, quotes, dashes, and spacing."""
    if not text:
        return ""
    t = clean_pdf_text(text)
    t = unicodedata.normalize("NFKC", t)
    t = t.translate(PUNCT_NORMALIZE_MAP)
    # Join broken line-wrap hyphens that might appear as '- ' after flattening
    t = re.sub(r"([A-Za-z]{2,})-\s+([a-z]{2,})", r"\1\2", t)
    # Normalize exponent caret so both "10^18"/"n^2" and PDF-flattened "1018"/"n2" match cleanly
    t = re.sub(r"([a-z0-9])\^([+-]?[a-z0-9]+)", r"\1\2", t)
    # Collapse whitespace
    t = re.sub(r"\s+", " ", t).strip().lower()
    # Remove spaces directly adjacent to CJK characters so PDF CJK spacing noise doesn't break match
    t = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", t)
    return t


def normalize_alnum_compact(text: str) -> str:
    """Ultra-tolerant comparison string keeping letters, CJK, digits, decimals, and numeric signs."""
    base = normalize_for_match(text)
    # Remove hyphens strictly between letters (handles multi-scale vs multiscale line wraps) while preserving numeric minus signs
    base = re.sub(r"(?<=[a-z])-(?=[a-z])", "", base)
    return re.sub(r"[^a-z0-9\u4e00-\u9fff.%+-]+", "", base)


def split_ellipsis_segments(quote: str) -> List[str]:
    """Split an ellipsis-bridged quote ('...','…','[...]') into ordered non-empty segments."""
    if not quote:
        return []
    parts = re.split(r"\s*(?:\[\s*(?:\.\.\.|…)\s*\]|\.{3,}|…+)\s*", quote.strip())
    return [p.strip() for p in parts if p.strip()]


def detect_script_stats(text: str) -> Dict[str, Any]:
    """Compute language/script and text quality diagnostics."""
    if not text:
        return {
            "total_chars": 0,
            "cjk_chars": 0,
            "latin_chars": 0,
            "digit_chars": 0,
            "replacement_chars": 0,
            "pua_chars": 0,
            "cid_tokens": 0,
            "garbled_ratio": 0.0,
            "primary_language": "unknown",
        }
    total = len(text)
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    latin = sum(1 for ch in text if ("A" <= ch <= "Z") or ("a" <= ch <= "z"))
    digits = sum(1 for ch in text if ch.isdigit())
    repl = text.count("\ufffd")
    pua = sum(1 for ch in text if 0xE000 <= ord(ch) <= 0xF8FF)
    cid_tokens = len(re.findall(r"\(cid:\d+\)", text))
    non_ws = max(1, sum(1 for ch in text if not ch.isspace()))
    garbled_ratio = round((repl + pua + cid_tokens * 5) / non_ws, 4)

    if cjk > 50 and cjk >= latin * 0.25:
        lang = "zh" if latin < cjk * 0.5 else "zh-en-mixed"
    elif latin > 50:
        lang = "en-or-latin"
    else:
        lang = "unknown"

    return {
        "total_chars": total,
        "cjk_chars": cjk,
        "latin_chars": latin,
        "digit_chars": digits,
        "replacement_chars": repl,
        "pua_chars": pua,
        "cid_tokens": cid_tokens,
        "garbled_ratio": garbled_ratio,
        "primary_language": lang,
    }


_NUM_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"([+-]?\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?|[+-]?\d+(?:\.\d+)?)"
    r"(?:\s*[eE]\s*([+-]?\d+)|(?:\s*[xX×·•*]\s*10\s*\^?\s*\{?([+-]?\d+)\}?))?"
    r"(%|(?<![A-Za-z])[KMB](?![A-Za-z0-9_]))?"
    r"(?![A-Za-z0-9_])(?!\.\d)"
)

_ANCHOR_REF_NUM_RE = re.compile(
    r"(?:¶\s*\d+|§\s*S?[A-Za-z0-9]+(?:\.[A-Za-z0-9]+)*|\bp\.\s*\d+(?:-\d+)?|"
    r"\b(?:Tab(?:le)?|Fig(?:ure)?|Eq(?:uation)?|Sec(?:tion)?)\.?\s*[S]?\d+(?:\.\d+)*|\[\s*\d+(?:\s*,\s*\d+)*\s*\])",
    re.IGNORECASE,
)

_RANGE_OR_ID_PREV_CHARS = set("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_年月日至%)]")


def extract_numeric_tokens(text: str, strip_refs: bool = True) -> List[Dict[str, Any]]:
    """Extract normalized numerical quantities from prose for grounding checks.

    Strips inline anchor/reference numbers (p.8, ¶133, §6.3, Table 2, [39]) by default so
    citations in prose never trigger false numeric grounding warnings.
    """
    if not text:
        return []
    # Preserve scientific multiplication middot before '10^...' before PUNCT_NORMALIZE_MAP maps middot -> '.'
    cleaned = re.sub(r"[\u00b7\u22c5]\s*(?=10\s*\^?\s*\{?[+-]?\d)", "×", text).translate(PUNCT_NORMALIZE_MAP)
    if strip_refs:
        cleaned = _ANCHOR_REF_NUM_RE.sub(" ", cleaned)
    results: List[Dict[str, Any]] = []
    seen = set()
    for m in _NUM_PATTERN.finditer(cleaned):
        raw = m.group(0).strip()
        mantissa = m.group(1).replace(",", "")
        exp = m.group(2) or m.group(3)
        suffix = m.group(4) or ""
        # Distinguish range/identifier hyphens (2023-2024, 0.864-0.951, ResNet-152, SC-15) from real negative signs
        if mantissa.startswith("-") and m.start() > 0 and cleaned[m.start() - 1] in _RANGE_OR_ID_PREV_CHARS:
            mantissa = mantissa[1:]
            if raw.startswith("-"):
                raw = raw[1:]
        pct = "%" if suffix == "%" else ""
        scale_suffix = suffix if suffix in ("K", "M", "B") else ""
        try:
            val = float(mantissa)
            if exp is not None:
                val *= 10.0 ** int(exp)
            elif scale_suffix == "K":
                val *= 1e3
            elif scale_suffix == "M":
                val *= 1e6
            elif scale_suffix == "B":
                val *= 1e9
        except ValueError:
            continue
        canonical = f"{mantissa}{('e' + exp) if exp else ''}{suffix}"
        key = (canonical, round(val, 8))
        if key not in seen:
            seen.add(key)
            results.append({
                "raw": raw,
                "canonical": canonical,
                "mantissa": mantissa,
                "exp": exp,
                "scale_suffix": scale_suffix,
                "value": val,
                "is_percent": bool(pct),
                "has_exponent": exp is not None,
            })
    return results


def number_matches_source(num_item: Dict[str, Any], source_text: str) -> bool:
    """Check whether a numeric quantity extracted from a claim appears in source_text."""
    if not source_text:
        return False
    src_norm = source_text.translate(PUNCT_NORMALIZE_MAP)
    mantissa = num_item["mantissa"].lstrip("+")
    exp = num_item.get("exp")
    scale_suffix = num_item.get("scale_suffix") or ""
    # Direct match with or without thousand separators
    candidates = {num_item["raw"], num_item["canonical"], mantissa}
    # Handle PDF-flattened scientific notation (e.g. "6.4×10^13", "3.1×10^8", "1.3e9" matching PDF "3.1 × 108" / "1.3 · 109")
    if num_item.get("has_exponent") and exp is not None:
        if "^" in num_item["raw"]:
            flat_exp = num_item["raw"].replace("^", "").replace("{", "").replace("}", "")
            candidates.add(flat_exp)
            candidates.add(re.sub(r"\s*[×xX·•*]\s*", " × ", flat_exp))
        sci_pat = (
            r"(?<![0-9A-Za-z])(?<!\d\.)"
            + re.escape(mantissa)
            + r"\s*(?:[×xX·•*.]|\s)\s*10\s*\^?\s*\{?"
            + re.escape(str(exp))
            + r"\}?(?![0-9A-Za-z])"
        )
        if re.search(sci_pat, src_norm):
            return True
    # Handle scale suffixes (4.5M <-> 4.5 million / 4.5M, 40K <-> 40,000 / 40K / 40k, 1.4B <-> 1.4 billion)
    if scale_suffix:
        candidates.add(f"{mantissa}{scale_suffix.lower()}")
        candidates.add(f"{mantissa}{scale_suffix}")
        scale_words = {"K": r"(?:k|thousand)", "M": r"(?:m|million)", "B": r"(?:b|billion)"}
        if re.search(r"(?<![0-9A-Za-z])(?<!\d\.)" + re.escape(mantissa) + r"\s*" + scale_words[scale_suffix] + r"\b", src_norm, re.IGNORECASE):
            return True
    # Also allow thousand-grouped integer form
    if "." not in mantissa and mantissa.lstrip("-").isdigit() and len(mantissa.lstrip("-")) >= 4:
        try:
            candidates.add(f"{int(mantissa):,}")
        except ValueError:
            pass
    # Also allow trailing zero trimming (e.g. 94.20 -> 94.2)
    if "." in mantissa:
        trimmed = mantissa.rstrip("0").rstrip(".")
        if trimmed:
            candidates.add(trimmed)

    for cand in candidates:
        if not cand:
            continue
        pattern = r"(?<![0-9A-Za-z])(?<!\d\.)" + re.escape(cand) + r"(?![0-9A-Za-z])(?!\.\d)"
        if re.search(pattern, src_norm):
            return True

    # Numeric value tolerance match against all numbers in source (handles 0.942 vs 94.2% or 1e-3 vs 0.001)
    src_nums = extract_numeric_tokens(src_norm, strip_refs=False)
    target_val = num_item["value"]
    for sn in src_nums:
        sval = sn["value"]
        if target_val == sval:
            return True
        if abs(target_val) > 1e-12 and abs(sval - target_val) / max(abs(target_val), 1e-12) < 1e-4:
            return True
        # Signed delta or negative power-law exponent notation (e.g. "-24.5%" for "24.5% reduction", "-0.095" for "αD = 0.095")
        if target_val < 0 and sval > 0 and abs(abs(target_val) - sval) / max(sval, 1e-12) < 1e-4:
            if re.search(
                r"(?:reduc|decreas|drop|lower|declin|less|loss|fell|shrink|下降|降低|减少|降幅|α|alpha|power.?law|scaling|exponent|decay|∝|幂律|指数)",
                src_norm,
                re.IGNORECASE,
            ):
                return True
        # Handle percentage <-> fraction conversion (e.g., 94.2% vs 0.942)
        if num_item["is_percent"] and not sn["is_percent"] and abs(sval * 100.0 - abs(target_val)) < 1e-3:
            return True
        if not num_item["is_percent"] and sn["is_percent"] and abs(abs(target_val) * 100.0 - sval) < 1e-3:
            return True
    return False


def format_anchor(
    doc_id: str,
    pdf_page: Optional[int] = None,
    section_id: Optional[str] = None,
    para_idx: Optional[int] = None,
    printed_page: Optional[str] = None,
    element_ref: Optional[str] = None,
) -> str:
    """Format a canonical, human- and machine-readable source anchor."""
    parts = [f"[{doc_id}]"]
    if pdf_page is not None:
        if printed_page and str(printed_page).strip() and str(printed_page).strip() != str(pdf_page):
            parts.append(f"p.{pdf_page}(printed p.{printed_page})")
        else:
            parts.append(f"p.{pdf_page}")
    if section_id:
        parts.append(f"§{section_id}")
    if para_idx is not None:
        parts.append(f"¶{para_idx}")
    if element_ref:
        parts.append(f"({element_ref})")
    return " ".join(parts)


def sha256_bytes(data: bytes) -> str:
    """Compute SHA-256 hex digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# Scientific units for strict token-boundary grounding checks (prevents W/(m·K) falsely matching mW/(m·K))
# Exclude '_' in boundaries so math subscripts like S_min, C_min, T_K never trigger false unit matches.
_SCI_UNIT_PATTERN = re.compile(
    r"(?<![A-Za-z_µμ°])("
    r"mW/\(m[·.*]K\)|W/\(m[·.*]K\)|mW\s*m-1\s*K-1|W\s*m-1\s*K-1|"
    r"mg/L|g/L|µg/L|ug/L|mol/L|mmol/L|mm/min|m/s|km/h|"
    r"kPa|MPa|GPa|Pa|atm|bar|mmHg|"
    r"meV|keV|MeV|GeV|TeV|eV|"
    r"mW|kW|MW|GW|W|"
    r"nm|µm|μm|um|mm|cm|km|"
    r"µg|μg|ug|mg|kg|"
    r"mL|ml|µL|μL|uL|"
    r"kHz|MHz|GHz|THz|Hz|"
    r"wt%|vol%|mol%|at%|"
    r"mM|µM|μM|uM|mol|"
    r"°C|K|ms|min|hr|h|FLOPs|TFLOPs|TFLOPS|BLEU|dB"
    r")(?![A-Za-z_µμ])"
)

# Ambiguous short or math/prose-overlapping units that must immediately follow a numeric token (e.g. "15 min", "298 K")
_STRICT_POST_NUM_UNITS = {"W", "K", "h", "s", "g", "L", "m", "min", "hr", "ms", "bar", "Pa", "atm", "mol"}


def extract_unit_tokens(text: str) -> List[str]:
    """Extract scientific measurement units attached to numerical expressions."""
    if not text:
        return []
    cleaned = text.replace("\u00b7", "·").replace("\u22c5", "·").replace("\u2212", "-")
    units: List[str] = []
    seen = set()
    # Require unit to appear near a number (within 28 chars after a digit) to avoid prose false positives
    for m in _SCI_UNIT_PATTERN.finditer(cleaned):
        unit = m.group(1)
        prefix = cleaned[max(0, m.start() - 28):m.start()]
        if not re.search(r"\d", prefix):
            continue
        # Single-letter & ambiguous short/math units (e.g. min, hr, K, W, bar) MUST immediately follow a number
        if (len(unit) == 1 or unit in _STRICT_POST_NUM_UNITS) and not re.search(r"\d\s*$", prefix):
            continue
        # Kelvin 'K' requires whitespace after the number (e.g. "298 K") so thousand-suffixes like "100K steps" / "300K" never match Kelvin
        if unit == "K" and not re.search(r"\d\s+$", prefix):
            continue
        # Never treat function calls like min(...) as measurement units
        if unit == "min" and cleaned[m.end():].lstrip().startswith("("):
            continue
        if unit not in seen:
            seen.add(unit)
            units.append(unit)
    return units


def unit_matches_source(unit: str, source_text: str) -> bool:
    """Strictly verify a scientific unit appears in source_text with token boundaries (W/(m·K) != mW/(m·K))."""
    if not unit or not source_text:
        return False
    src = source_text.replace("\u00b7", "·").replace("\u22c5", "·").replace("\u2212", "-")
    u_norm = unit.replace("\u00b7", "·").replace("\u22c5", "·")
    variants = {u_norm}
    if "µ" in u_norm:
        variants.add(u_norm.replace("µ", "μ"))
        variants.add(u_norm.replace("µ", "u"))
    if "μ" in u_norm:
        variants.add(u_norm.replace("μ", "µ"))
        variants.add(u_norm.replace("μ", "u"))
    if "·" in u_norm:
        variants.add(u_norm.replace("·", "."))
        variants.add(u_norm.replace("·", "*"))
        variants.add(u_norm.replace("·", " "))
    if u_norm.lower() in ("flops", "tflops"):
        variants.update({"FLOPs", "FLOP", "flops", "flop", "TFLOPs", "TFLOPS", "TFLOP", "PF-days", "PF-day", "petaflop", "floating point operations", "floating point operators"})
    elif u_norm in ("h", "hr"):
        variants.update({"h", "hr", "hrs", "hour", "hours", "小时"})
    elif u_norm == "min":
        variants.update({"min", "mins", "minute", "minutes", "分钟"})
    elif u_norm == "s":
        variants.update({"s", "sec", "secs", "second", "seconds", "秒"})
    elif u_norm == "ms":
        variants.update({"ms", "msec", "millisecond", "milliseconds", "毫秒"})
    case_insensitive_u = u_norm.lower() in ("flops", "tflops") or u_norm in ("h", "hr", "min", "s", "ms")
    for v in variants:
        if any("\u4e00" <= ch <= "\u9fff" for ch in v):
            if v in src:
                return True
        else:
            pat = r"(?<![A-Za-z_µμ°])" + re.escape(v) + r"(?![A-Za-z_µμ])"
            if re.search(pat, src, re.IGNORECASE if case_insensitive_u else 0):
                return True
    return False


def validate_preview_file(path: Path) -> Tuple[bool, str]:
    """Verify a PDF or PNG preview file is non-empty and structurally valid (magic bytes + dimensions/pages)."""
    if not path.exists():
        return False, "file does not exist"
    size = path.stat().st_size
    if size == 0:
        return False, "file is 0 bytes"
    ext = path.suffix.lower()
    head = path.read_bytes()[:32]
    if ext == ".png":
        if not head.startswith(b"\x89PNG\r\n\x1a\n") or len(head) < 24:
            return False, "invalid PNG header"
        import struct
        w, h = struct.unpack(">II", head[16:24])
        if w <= 0 or h <= 0:
            return False, f"invalid PNG dimensions {w}x{h}"
        return True, f"valid PNG {w}x{h} ({size} bytes)"
    if ext == ".pdf":
        if not head.startswith(b"%PDF-"):
            return False, "invalid PDF header"
        try:
            import pymupdf as fitz  # type: ignore
            d = fitz.open(str(path))
            n_pages = len(d)
            d.close()
            if n_pages <= 0:
                return False, "PDF has 0 pages"
            return True, f"valid PDF {n_pages} page(s) ({size} bytes)"
        except ImportError:
            return True, f"valid PDF header ({size} bytes; page count unchecked without pymupdf)"
        except Exception as exc:
            return False, f"corrupted PDF: {exc}"
    return size > 0, f"non-empty file ({size} bytes)"


def load_json(path: Path) -> Any:
    """Read UTF-8 JSON file (transparently strips optional UTF-8 BOM)."""
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save_json(path: Path, data: Any) -> None:
    """Atomically write UTF-8 JSON file with readable formatting."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def probe_runtime_tools() -> Dict[str, Any]:
    """Probe available Python libraries and CLI tools without crashing."""
    py_mods: Dict[str, bool] = {}
    for mod in ("pymupdf", "pdfplumber", "pypdf", "PyPDF2", "docx", "openpyxl", "PIL", "pytesseract", "yaml", "jsonschema"):
        try:
            __import__(mod)
            py_mods[mod] = True
        except Exception:
            py_mods[mod] = False
    if py_mods.get("pymupdf"):
        py_mods["fitz"] = True
    else:
        try:
            __import__("fitz")
            py_mods["fitz"] = True
        except Exception:
            py_mods["fitz"] = False

    cli_bins: Dict[str, Optional[str]] = {}
    for cmd in ("pdftotext", "pdfinfo", "pdftohtml", "pdftoppm", "pdfimages", "tesseract", "soffice", "libreoffice", "pdflatex", "xelatex"):
        cli_bins[cmd] = shutil.which(cmd)

    tesseract_langs: List[str] = []
    if cli_bins.get("tesseract"):
        try:
            proc = subprocess.run(
                [cli_bins["tesseract"], "--list-langs"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
            for ln in combined.splitlines():
                ln = ln.strip()
                if (
                    ln
                    and not ln.lower().startswith("list of available languages")
                    and not ln.startswith("script/")
                    and not ln.startswith("script\\")
                ):
                    tesseract_langs.append(ln)
        except Exception:
            pass

    return {
        "python_version": sys.version.split()[0],
        "python_modules": py_mods,
        "cli_tools": {k: bool(v) for k, v in cli_bins.items()},
        "cli_paths": {k: v for k, v in cli_bins.items() if v},
        "tesseract_langs": tesseract_langs,
    }


def make_doc_id(path: Path, index: int = 1) -> str:
    """Create a short, deterministic document ID from filename."""
    stem = re.sub(r"[^A-Za-z0-9_\-\u4e00-\u9fff]+", "_", path.stem).strip("_")
    if not stem:
        return f"doc{index}"
    return stem[:32]

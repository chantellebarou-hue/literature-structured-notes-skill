#!/usr/bin/env python3
"""Stage 3: Fast BM25, regex, section, page, element, and unreported-probe query CLI over doc_index.json."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402


def _tokenize_bm25(text: str) -> List[str]:
    """Mixed English word + CJK bigram/unigram tokenizer for BM25."""
    norm = common.normalize_for_match(text)
    tokens: List[str] = []
    # ASCII/Latin/numeric tokens
    tokens.extend(re.findall(r"[a-z0-9]+(?:[._-][a-z0-9]+)*", norm))
    # CJK runs -> unigrams + bigrams
    for run in re.findall(r"[\u4e00-\u9fff]+", norm):
        if len(run) == 1:
            tokens.append(run)
        else:
            for ch in run:
                tokens.append(ch)
            for i in range(len(run) - 1):
                tokens.append(run[i:i + 2])
    return tokens


def bm25_search(
    paragraphs: List[Dict[str, Any]],
    query: str,
    top_k: int = 12,
    k1: float = 1.5,
    b: float = 0.75,
) -> List[Tuple[float, Dict[str, Any]]]:
    """Rank paragraphs with standard Okapi BM25."""
    q_tokens = _tokenize_bm25(query)
    if not q_tokens or not paragraphs:
        return []

    doc_tokens = [_tokenize_bm25(p["text"]) for p in paragraphs]
    N = len(doc_tokens)
    avgdl = sum(len(dt) for dt in doc_tokens) / max(1, N)

    df: Counter[str] = Counter()
    for dt in doc_tokens:
        for tok in set(dt):
            df[tok] += 1

    scored: List[Tuple[float, Dict[str, Any]]] = []
    for p, dt in zip(paragraphs, doc_tokens):
        if not dt:
            continue
        tf = Counter(dt)
        dl = len(dt)
        score = 0.0
        for qt in q_tokens:
            if qt not in tf:
                continue
            idf = math.log((N - df[qt] + 0.5) / (df[qt] + 0.5) + 1.0)
            freq = tf[qt]
            score += idf * (freq * (k1 + 1.0)) / (freq + k1 * (1.0 - b + b * dl / max(1.0, avgdl)))
        if score > 0:
            scored.append((round(score, 4), p))

    scored.sort(key=lambda x: (-x[0], x[1]["para_idx"]))
    return scored[:top_k]


def regex_search(paragraphs: List[Dict[str, Any]], pattern: str, top_k: int = 25) -> List[Dict[str, Any]]:
    """Case-insensitive regex search over paragraphs."""
    rx = re.compile(pattern, re.IGNORECASE)
    hits = [p for p in paragraphs if rx.search(p["text"])]
    return hits[:top_k]


def _parse_page_range(spec: str) -> Tuple[int, int]:
    if "-" in spec:
        a, b = spec.split("-", 1)
        return int(a), int(b)
    v = int(spec)
    return v, v


def main() -> int:
    parser = argparse.ArgumentParser(description="Search and inspect doc_index.json with exact source anchors.")
    parser.add_argument("--index", default="/app/work/doc_index.json", help="Path to doc_index.json")
    parser.add_argument("--doc", default=None, help="Optional filter by doc_id")
    parser.add_argument("--search", default=None, help="BM25 natural-language keyword search")
    parser.add_argument("--regex", default=None, help="Case-insensitive regex search")
    parser.add_argument("--section", default=None, help="Inspect all paragraphs in a section id (e.g. S2 or S2.1)")
    parser.add_argument("--pages", default=None, help="Inspect PDF page or range (e.g. 4 or 3-5)")
    parser.add_argument("--para", type=int, default=None, help="Inspect specific paragraph index (±1 context)")
    parser.add_argument(
        "--elements",
        choices=["figures", "tables", "equations", "abbreviations", "warnings", "all"],
        default=None,
        help="List extracted elements with anchors",
    )
    parser.add_argument(
        "--check-unreported",
        default=None,
        help="Comma-separated probe terms to verify absence across the full corpus",
    )
    parser.add_argument("--top-k", type=int, default=12, help="Max results to return")
    parser.add_argument("--json", action="store_true", help="Emit JSON output instead of human-readable text")
    args = parser.parse_args()

    idx_path = Path(args.index)
    if not idx_path.exists():
        print(f"ERROR: Index file not found: {idx_path}", file=sys.stderr)
        return 2

    data = common.load_json(idx_path)
    docs = data.get("documents", [])
    if args.doc:
        docs = [d for d in docs if d["doc_id"] == args.doc]

    all_paras: List[Dict[str, Any]] = []
    for d in docs:
        all_paras.extend(d.get("paragraphs", []))

    output: Dict[str, Any] = {}

    if args.elements:
        elems: Dict[str, Any] = {}
        for d in docs:
            did = d["doc_id"]
            if args.elements in ("figures", "all"):
                elems.setdefault("figures", {})[did] = d.get("figures", [])
            if args.elements in ("tables", "all"):
                elems.setdefault("tables", {})[did] = d.get("tables", [])
            if args.elements in ("equations", "all"):
                elems.setdefault("equations", {})[did] = d.get("equations", [])
            if args.elements in ("abbreviations", "all"):
                elems.setdefault("abbreviations", {})[did] = d.get("detected_abbreviations", [])
            if args.elements in ("warnings", "all"):
                elems.setdefault("warnings", {})[did] = d.get("page_warnings", [])
        output["elements"] = elems
        if args.json:
            print(json.dumps(output, ensure_ascii=False, indent=2))
        else:
            for kind, by_doc in elems.items():
                print(f"=== {kind.upper()} ===")
                for did, items in by_doc.items():
                    print(f"[{did}] ({len(items)} items)")
                    for it in items:
                        if kind == "figures":
                            print(f"  {it['anchor']} :: {it['caption'][:200]}")
                        elif kind == "tables":
                            cap = it.get("caption") or f"{it.get('row_count','?')}x{it.get('col_count','?')} table"
                            print(f"  {it['anchor']} :: {cap[:200]}")
                            if it.get("rows_preview"):
                                for row in it["rows_preview"][:4]:
                                    print(f"      | {' | '.join(row[:8])} |")
                        elif kind == "equations":
                            print(f"  {it['anchor']} :: {it['text'][:200]}")
                        elif kind == "abbreviations":
                            print(f"  {it['abbreviation']} = {it['expansion']} ({it['anchor']})")
                        elif kind == "warnings":
                            print(f"  p.{it['pdf_page']}: {'; '.join(it['warnings'])}")
        return 0

    if args.check_unreported:
        probes = [p.strip() for p in args.check_unreported.split(",") if p.strip()]
        probe_results = []
        for term in probes:
            # Support pipe-separated synonyms inside each probe
            rx = re.compile("|".join(re.escape(s.strip()) for s in term.split("|") if s.strip()), re.IGNORECASE)
            hits = [p for p in all_paras if rx.search(p["text"])]
            probe_results.append({
                "probe": term,
                "found": len(hits) > 0,
                "hit_count": len(hits),
                "sample_anchors": [h["anchor"] for h in hits[:4]],
                "sample_snippets": [common.collapse_whitespace(h["text"])[:180] for h in hits[:2]],
            })
        if args.json:
            print(json.dumps({"unreported_probes": probe_results}, ensure_ascii=False, indent=2))
        else:
            print("=== UNREPORTED PROBE AUDIT ===")
            for pr in probe_results:
                status = f"FOUND ({pr['hit_count']} hits)" if pr["found"] else "NOT FOUND (candidate not_reported)"
                print(f"  * {pr['probe']}: {status}")
                for anc, snip in zip(pr["sample_anchors"], pr["sample_snippets"]):
                    print(f"      {anc}: {snip}")
        return 0

    matched: List[Tuple[Optional[float], Dict[str, Any]]] = []
    if args.section:
        target = args.section.strip().lower()
        for p in all_paras:
            if p["sec_id"].lower() == target or p["sec_id"].lower().startswith(target + "."):
                matched.append((None, p))
    elif args.pages:
        p_lo, p_hi = _parse_page_range(args.pages)
        for p in all_paras:
            if p_lo <= p["pdf_page"] <= p_hi:
                matched.append((None, p))
    elif args.para is not None:
        for p in all_paras:
            if abs(p["para_idx"] - args.para) <= 1:
                matched.append((None, p))
    elif args.regex:
        for p in regex_search(all_paras, args.regex, top_k=args.top_k):
            matched.append((None, p))
    elif args.search:
        for score, p in bm25_search(all_paras, args.search, top_k=args.top_k):
            matched.append((score, p))
    else:
        print("Provide one of --search, --regex, --section, --pages, --para, --elements, or --check-unreported.")
        return 1

    if args.json:
        print(json.dumps({
            "count": len(matched),
            "results": [
                {
                    "score": sc,
                    "anchor": p["anchor"],
                    "doc_id": p["doc_id"],
                    "pdf_page": p["pdf_page"],
                    "printed_page": p.get("printed_page"),
                    "sec_id": p["sec_id"],
                    "sec_heading": p["sec_heading"],
                    "para_idx": p["para_idx"],
                    "text": p["text"],
                }
                for sc, p in matched
            ],
        }, ensure_ascii=False, indent=2))
    else:
        print(f"Matched {len(matched)} paragraph(s):")
        for sc, p in matched:
            sc_str = f" [score={sc}]" if sc is not None else ""
            print(f"\n{p['anchor']}{sc_str}  ({p['sec_heading']})")
            print(p["text"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

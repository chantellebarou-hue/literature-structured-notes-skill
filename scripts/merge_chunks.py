#!/usr/bin/env python3
"""Deterministic JSON chunk merger for long/multi-paper structured notes (v5.0).

Eliminates 16,384-token response truncations and JSON quote-escaping failures by
merging compact chunk files (meta, <=10 sections per chunk, findings/KPs) cleanly
into /app/output/result.json with UTF-8 validation.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402


LIST_CONCAT_KEYS = {
    "sections", "key_findings", "findings", "claims", "knowledge_points",
    "paper_cards", "unreported_items", "conflicts", "uncertainty",
    "change_records", "sources", "glossary", "concepts",
}


def merge_json_chunks(chunk_paths: List[Path]) -> Dict[str, Any]:
    merged: Dict[str, Any] = {}
    for cp in chunk_paths:
        data = common.load_json(cp)
        if not isinstance(data, dict):
            raise ValueError(f"Chunk {cp} root must be a JSON object, got {type(data).__name__}")
        for k, v in data.items():
            if k in merged and isinstance(merged[k], list) and isinstance(v, list):
                merged[k].extend(v)
            elif k in merged and isinstance(merged[k], dict) and isinstance(v, dict):
                merged[k].update(v)
            else:
                merged[k] = v
    return merged


def main() -> int:
    parser = argparse.ArgumentParser(description="Merge ordered JSON chunk files into result.json safely.")
    parser.add_argument("--inputs", nargs="+", required=True, help="Ordered chunk JSON paths")
    parser.add_argument("--out", default="/app/output/result.json", help="Output merged JSON path")
    args = parser.parse_args()

    paths = [Path(p) for p in args.inputs]
    for p in paths:
        if not p.exists():
            print(f"ERROR: chunk file not found: {p}", file=sys.stderr)
            return 2

    try:
        merged = merge_json_chunks(paths)
    except Exception as exc:
        print(f"ERROR: failed merging chunks: {exc}", file=sys.stderr)
        return 1

    out_path = Path(args.out)
    common.save_json(out_path, merged)
    # Round-trip sanity check
    reloaded = common.load_json(out_path)
    sz = out_path.stat().st_size
    n_sec = len(reloaded.get("sections", [])) if isinstance(reloaded.get("sections"), list) else 0
    n_f = len(reloaded.get("key_findings", [])) if isinstance(reloaded.get("key_findings"), list) else 0
    n_kp = len(reloaded.get("knowledge_points", [])) if isinstance(reloaded.get("knowledge_points"), list) else 0
    print(f"[merge_chunks] WROTE {out_path} ({sz:,} bytes) | sections={n_sec} | key_findings={n_f} | knowledge_points={n_kp}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

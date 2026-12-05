#!/usr/bin/env python3
"""Stage 1: Inspect /input/case.json, task.md, actual input files, and output_contract.

Generates /app/work/case_plan.json and prints a concise execution checklist so the
Agent never guesses filenames, domain labels, or output_contract fields.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402


SOURCE_EXT_ROLES = {
    ".pdf": "source_pdf",
    ".md": "source_text",
    ".markdown": "source_text",
    ".txt": "source_text",
    ".tex": "source_latex",
    ".latex": "source_latex",
    ".html": "source_html",
    ".htm": "source_html",
    ".xml": "source_xml",
    ".nxml": "source_xml",
    ".docx": "source_office",
    ".pptx": "source_office",
    ".xlsx": "source_office",
    ".csv": "source_data",
    ".tsv": "source_data",
    ".jsonl": "source_data",
    ".json": "source_json",
    ".png": "source_image",
    ".jpg": "source_image",
    ".jpeg": "source_image",
    ".tif": "source_image",
    ".tiff": "source_image",
}


def find_case_files(input_dir: Path) -> Tuple[Optional[Path], Optional[Path]]:
    """Locate case.json and task.md in input_dir (with safe fallback)."""
    case_json = input_dir / "case.json"
    if not case_json.exists():
        matches = sorted(input_dir.glob("*case*.json"))
        case_json = matches[0] if matches else None

    task_md = input_dir / "task.md"
    if not task_md.exists():
        for cand in (input_dir / "instruction.md", input_dir.parent / "task.md", Path("/app/task.md")):
            if cand.exists():
                task_md = cand
                break
        else:
            matches = sorted(input_dir.glob("*task*.md"))
            task_md = matches[0] if matches else None
    return case_json, task_md


def extract_contract_summary(case_data: Dict[str, Any], task_text: str) -> Dict[str, Any]:
    """Parse output_contract flexibly across JSON Schema, field lists, or artifact maps."""
    raw_contract = (
        case_data.get("output_contract")
        or case_data.get("outputContract")
        or case_data.get("expected_output")
        or case_data.get("expected_outputs")
        or {}
    )

    required_fields: List[str] = []
    optional_fields: List[str] = []
    field_types: Dict[str, str] = {}
    field_enums: Dict[str, List[Any]] = {}
    required_files: List[str] = []
    additional_properties: Optional[bool] = None

    def _absorb_schema(schema_obj: Any) -> None:
        nonlocal additional_properties
        if not isinstance(schema_obj, dict):
            return
        if "additionalProperties" in schema_obj and isinstance(schema_obj["additionalProperties"], bool):
            additional_properties = schema_obj["additionalProperties"]
        req = schema_obj.get("required") or schema_obj.get("required_fields") or schema_obj.get("requiredFields")
        if isinstance(req, list):
            for k in req:
                if isinstance(k, str) and k not in required_fields:
                    required_fields.append(k)
        opt = schema_obj.get("optional_fields") or schema_obj.get("optionalFields")
        if isinstance(opt, list):
            for k in opt:
                if isinstance(k, str) and k not in optional_fields:
                    optional_fields.append(k)
        props = schema_obj.get("properties") or schema_obj.get("fields")
        if isinstance(props, dict):
            for fname, fspec in props.items():
                if isinstance(fspec, dict):
                    ftype = fspec.get("type")
                    if isinstance(ftype, list):
                        field_types[fname] = "|".join(str(x) for x in ftype)
                    elif isinstance(ftype, str):
                        field_types[fname] = ftype
                    if isinstance(fspec.get("enum"), list):
                        field_enums[fname] = fspec["enum"]
                    if fspec.get("required") is True and fname not in required_fields:
                        required_fields.append(fname)
                    elif fname not in required_fields and fname not in optional_fields:
                        optional_fields.append(fname)
                elif isinstance(fspec, str):
                    field_types[fname] = fspec
                    if fname not in required_fields and fname not in optional_fields:
                        optional_fields.append(fname)
        elif isinstance(props, list):
            for item in props:
                if isinstance(item, str) and item not in required_fields:
                    required_fields.append(item)
                elif isinstance(item, dict) and isinstance(item.get("name"), str):
                    nm = item["name"]
                    if item.get("required", True):
                        if nm not in required_fields:
                            required_fields.append(nm)
                    else:
                        if nm not in optional_fields:
                            optional_fields.append(nm)
                    if isinstance(item.get("type"), str):
                        field_types[nm] = item["type"]

        # Nested schema containers commonly found in Harbor case.json
        for nested_key in ("result_json", "result_schema", "schema", "json_schema", "result"):
            nested = schema_obj.get(nested_key)
            if isinstance(nested, dict):
                _absorb_schema(nested)

        # Files/artifacts declarations
        for fkey in ("files", "required_files", "artifacts", "outputs", "expected_files"):
            fval = schema_obj.get(fkey)
            if isinstance(fval, list):
                for entry in fval:
                    if isinstance(entry, str) and entry not in required_files:
                        required_files.append(entry)
                    elif isinstance(entry, dict):
                        p = entry.get("path") or entry.get("file") or entry.get("filename") or entry.get("name")
                        if isinstance(p, str) and p not in required_files:
                            required_files.append(p)
            elif isinstance(fval, dict):
                for k, v in fval.items():
                    if isinstance(v, str) and ("/" in v or "." in v) and v not in required_files:
                        required_files.append(v)
                    elif isinstance(k, str) and ("/" in k or "." in k) and k not in required_files:
                        required_files.append(k)

    if isinstance(raw_contract, dict):
        _absorb_schema(raw_contract)
    elif isinstance(raw_contract, list):
        for item in raw_contract:
            if isinstance(item, str):
                if "." in item or "/" in item:
                    required_files.append(item)
                else:
                    required_fields.append(item)
            elif isinstance(item, dict):
                _absorb_schema(item)

    # Also detect explicit /app/output/... paths mentioned in task.md
    for m in re.finditer(r"(?:/app/output/[A-Za-z0-9_.\-/]+)", task_text or ""):
        p = m.group(0).rstrip(".,;:)`'\"")
        if p not in required_files:
            required_files.append(p)

    # Always ensure runtime-contract core fields are noted
    if "/app/output/result.json" not in required_files and "result.json" not in required_files:
        required_files.insert(0, "/app/output/result.json")

    return {
        "raw_contract": raw_contract,
        "required_fields": required_fields,
        "optional_fields": optional_fields,
        "field_types": field_types,
        "field_enums": field_enums,
        "required_files": required_files,
        "strict_additional_properties": additional_properties is False,
        "runtime_baseline_fields": ["case_id", "status", "sources", "uncertainty", "change_records"],
    }


def detect_declared_labels(case_data: Dict[str, Any]) -> Dict[str, Any]:
    """Capture any metadata/domain labels from case.json so they can be verified against real content."""
    keys = (
        "title", "paper_title", "domain", "discipline", "field", "topic",
        "subject", "category", "language", "authors", "year", "venue", "doi",
    )
    labels: Dict[str, Any] = {}
    for k in keys:
        if k in case_data and case_data[k] not in (None, "", [], {}):
            labels[k] = case_data[k]
    for sub in ("metadata", "paper", "material", "materials", "context"):
        val = case_data.get(sub)
        if isinstance(val, dict):
            for k in keys:
                if k in val and val[k] not in (None, "", [], {}):
                    labels[f"{sub}.{k}"] = val[k]
    return labels


def detect_preferred_output_language(task_text: str, case_data: Dict[str, Any]) -> str:
    """Infer target note language from task.md/case.json (never alters verbatim quote language)."""
    explicit = case_data.get("output_language") or case_data.get("language")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    lower = (task_text or "").lower()
    if re.search(r"(?:用中文|中文输出|以中文|简体中文|output in chinese|in chinese)", lower):
        return "zh"
    if re.search(r"(?:output in english|write in english|respond in english|用英文|英文输出)", lower):
        return "en"
    stats = common.detect_script_stats(task_text or "")
    if stats["cjk_chars"] >= 30:
        return "zh"
    if stats["latin_chars"] >= 50:
        return "en"
    return "zh"


def inventory_input_files(
    input_dir: Path,
    case_json: Optional[Path],
    task_md: Optional[Path],
    case_data: Dict[str, Any],
) -> Dict[str, Any]:
    """Enumerate all actual files in input_dir and cross-check any file references in case.json."""
    files: List[Dict[str, Any]] = []
    source_materials: List[Dict[str, Any]] = []

    if input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if not p.is_file():
                continue
            if any(part.startswith(".") or part == "__pycache__" for part in p.relative_to(input_dir).parts):
                continue
            rel = p.relative_to(input_dir).as_posix()
            ext = p.suffix.lower()
            is_manifest = case_json is not None and p.resolve() == case_json.resolve()
            is_task = task_md is not None and p.resolve() == task_md.resolve()
            if is_manifest:
                role = "case_manifest"
            elif is_task:
                role = "task_instruction"
            else:
                role = SOURCE_EXT_ROLES.get(ext, "other")

            entry = {
                "path": str(p.resolve()),
                "rel_path": rel,
                "name": p.name,
                "ext": ext,
                "size_bytes": p.stat().st_size,
                "sha256": common.sha256_file(p),
                "role": role,
                "empty": p.stat().st_size == 0,
            }
            files.append(entry)
            if role.startswith("source_"):
                source_materials.append(entry)

    # Check if case.json references any paths that are missing on disk
    referenced_paths: List[str] = []

    def _walk_refs(obj: Any) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, str) and any(
                    tok in k.lower() for tok in ("path", "file", "pdf", "material", "doc", "source", "input")
                ):
                    if "/" in v or "." in v:
                        referenced_paths.append(v)
                else:
                    _walk_refs(v)
        elif isinstance(obj, list):
            for item in obj:
                _walk_refs(item)

    _walk_refs(case_data)
    missing_refs: List[str] = []
    for ref in sorted(set(referenced_paths)):
        # Skip URLs and output paths
        if re.match(r"^https?://", ref) or ref.startswith("/app/output"):
            continue
        p = Path(ref)
        candidates = [p] if p.is_absolute() else [input_dir / ref, Path("/input") / ref]
        if not any(c.exists() for c in candidates):
            missing_refs.append(ref)

    return {
        "total_files": len(files),
        "all_files": files,
        "source_materials": source_materials,
        "missing_referenced_paths": missing_refs,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect case.json, task.md, and input materials.")
    parser.add_argument("--input-dir", default="/input", help="Input directory (default: /input)")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory (default: /app/work)")
    parser.add_argument("--case-json", default=None, help="Optional explicit path to case.json")
    parser.add_argument("--task-md", default=None, help="Optional explicit path to task.md")
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    auto_case, auto_task = find_case_files(input_dir)
    case_json_path = Path(args.case_json) if args.case_json else auto_case
    task_md_path = Path(args.task_md) if args.task_md else auto_task

    warnings: List[str] = []
    case_data: Dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            loaded = common.load_json(case_json_path)
            if isinstance(loaded, dict):
                case_data = loaded
            else:
                warnings.append(f"case.json root is {type(loaded).__name__}, expected object.")
        except Exception as exc:
            warnings.append(f"Failed to parse case.json ({case_json_path}): {exc}")
    else:
        warnings.append(f"case.json not found in {input_dir}.")

    task_text = ""
    if task_md_path and task_md_path.exists():
        task_text = task_md_path.read_text(encoding="utf-8", errors="replace")
    else:
        warnings.append(f"task.md not found in {input_dir}.")

    case_id = (
        case_data.get("case_id")
        or case_data.get("id")
        or case_data.get("caseId")
        or "unknown_case"
    )
    contract = extract_contract_summary(case_data, task_text)
    inventory = inventory_input_files(input_dir, case_json_path, task_md_path, case_data)
    declared_labels = detect_declared_labels(case_data)
    target_lang = detect_preferred_output_language(task_text, case_data)
    tools = common.probe_runtime_tools()

    if not inventory["source_materials"]:
        warnings.append("No source material files (.pdf/.md/.txt/.tex/.html/.docx/...) found in input_dir.")
    if inventory["missing_referenced_paths"]:
        warnings.append(
            f"case.json references missing input paths: {inventory['missing_referenced_paths']}"
        )

    plan = {
        "case_id": case_id,
        "input_dir": str(input_dir.resolve()) if input_dir.exists() else str(input_dir),
        "case_json_path": str(case_json_path.resolve()) if case_json_path and case_json_path.exists() else None,
        "task_md_path": str(task_md_path.resolve()) if task_md_path and task_md_path.exists() else None,
        "target_output_language": target_lang,
        "declared_labels": declared_labels,
        "output_contract": contract,
        "inventory": inventory,
        "runtime_tools": tools,
        "warnings": warnings,
        "task_excerpt": task_text[:2000],
    }

    plan_path = work_dir / "case_plan.json"
    common.save_json(plan_path, plan)

    # Concise terminal summary for the Agent
    print(f"[inspect_case] Saved plan -> {plan_path}")
    print(f"  case_id: {case_id}")
    print(f"  target_output_language: {target_lang}")
    print(f"  source_materials ({len(inventory['source_materials'])}):")
    for m in inventory["source_materials"]:
        print(f"    - {m['rel_path']} ({m['role']}, {m['size_bytes']} bytes)")
    print(f"  required_output_files: {contract['required_files']}")
    print(f"  required_json_fields: {contract['required_fields']}")
    if contract["optional_fields"]:
        print(f"  optional_json_fields: {contract['optional_fields']}")
    if contract["strict_additional_properties"]:
        print("  CONTRACT MODE: STRICT (additionalProperties=false -> ONLY put contracted keys in result.json!)")
    if declared_labels:
        print(f"  declared_labels (VERIFY against actual file content, DO NOT trust blindly): {json.dumps(declared_labels, ensure_ascii=False)}")
    available_pdf = [
        k for k in ("pymupdf", "fitz", "pdfplumber", "pypdf")
        if tools["python_modules"].get(k)
    ] + [k for k in ("pdftotext", "pdfinfo", "pdftoppm", "tesseract") if tools["cli_tools"].get(k)]
    print(f"  available_pdf_ocr_tools: {available_pdf} | tesseract_langs: {tools['tesseract_langs']}")
    if warnings:
        print("  WARNINGS:")
        for w in warnings:
            print(f"    ! {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Parse powermetrics plist output: single document or NUL-separated stream.

Handles the is_delta flag: when false, counters are absolute since boot and are
differenced between consecutive samples; when true, each sample is already a
per-interval delta. Validates any reported residency fraction against
used_ns / elapsed_ns. Schema differs across macOS versions, so the discovered
schema is dumped alongside the summary.

Usage: parse_plist_stream.py FILE [--schema-out SCHEMA.json]
Writes FILE.summary.json next to the input and prints a summary.
"""
import json
import plistlib
import re
import sys
from pathlib import Path

STATE_KEYS = {"c2", "c3", "c6", "c7", "c8", "c9", "c10"}


def iter_plists(data: bytes):
    chunks = [c for c in data.split(b"\x00") if c.strip()]
    if len(chunks) <= 1:
        chunks = [data]
    docs = []
    for c in chunks:
        try:
            docs.append(plistlib.loads(c))
        except Exception:
            pass
    return docs


def walk(obj, path=""):
    yield path, obj
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from walk(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk(v, f"{path}[{i}]")


def find_samples(docs):
    samples = []
    for doc in docs:
        for path, obj in walk(doc):
            if isinstance(obj, dict) and any(
                k in obj for k in ("used_ns", "elapsed_ns", "is_delta")
            ):
                samples.append((path, obj))
    return samples


def find_state_maps(obj):
    found = []
    for path, node in walk(obj):
        if isinstance(node, dict):
            keys = {str(k).lower().lstrip("c") for k in node if re.fullmatch(r"(?i)c?(2|3|6|7|8|9|10)", str(k))}
            if len(keys & {"2", "3", "6", "7", "8", "9", "10"}) >= 3:
                found.append((path, {str(k).upper(): v for k, v in node.items()}))
    return found


def num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def parse(path: Path):
    docs = iter_plists(path.read_bytes())
    samples = find_samples(docs)
    schema = {}
    rows = []
    prev_counters = None
    for spath, s in samples:
        for k, v in s.items():
            schema[f"{spath}.{k}"] = type(v).__name__
        is_delta = bool(s.get("is_delta", False))
        elapsed = num(s.get("elapsed_ns"))
        used = num(s.get("used_ns"))
        if not is_delta and prev_counters is not None:
            if used is not None and prev_counters.get("used_ns") is not None:
                used = used - prev_counters["used_ns"]
            if elapsed is not None and prev_counters.get("elapsed_ns") is not None:
                elapsed = elapsed - prev_counters["elapsed_ns"]
        prev_counters = {"used_ns": num(s.get("used_ns")), "elapsed_ns": num(s.get("elapsed_ns"))}
        computed = used / elapsed if used is not None and elapsed else None
        reported = []
        for k, v in s.items():
            if "residen" in str(k).lower() and num(v) is not None and 0 <= v <= 1:
                reported.append((str(k), v))
        errs = [abs(r - computed) for _, r in reported if computed is not None]
        states = find_state_maps(s)
        rows.append({
            "path": spath,
            "is_delta": is_delta,
            "elapsed_ns": elapsed,
            "used_ns": used,
            "computed_residency": computed,
            "reported_residency": reported,
            "max_validation_error": max(errs) if errs else None,
            "state_maps": states,
            "package_power_w": next((num(v) for k, v in s.items() if "power" in str(k).lower() and num(v) is not None), None),
        })
    summary = {
        "file": str(path),
        "documents": len(docs),
        "samples": len(rows),
        "schema": schema,
        "rows": rows,
        "max_validation_error": max((r["max_validation_error"] for r in rows if r["max_validation_error"] is not None), default=None),
    }
    return summary


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    schema_out = None
    if "--schema-out" in sys.argv:
        schema_out = sys.argv[sys.argv.index("--schema-out") + 1]
    src = Path(args[0])
    summary = parse(src)
    out = src.with_suffix(src.suffix + ".summary.json") if src.suffix else Path(str(src) + ".summary.json")
    out.write_text(json.dumps(summary, indent=2, default=str))
    if schema_out:
        Path(schema_out).write_text(json.dumps(summary["schema"], indent=2))
    print(f"documents={summary['documents']} samples={summary['samples']} "
          f"max_validation_error={summary['max_validation_error']}")
    print(f"summary: {out}")
    for r in summary["rows"]:
        print(f"  {r['path']}: delta={r['is_delta']} elapsed_ns={r['elapsed_ns']} "
              f"computed={r['computed_residency']} reported={r['reported_residency']} "
              f"pkg_power={r['package_power_w']} states={[p for p, _ in r['state_maps']]}")


if __name__ == "__main__":
    main()

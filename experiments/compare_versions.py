#!/usr/bin/env python3
"""Compare per-OS summary JSONs produced by parse_plist_stream.py.

Usage: compare_versions.py SUMMARY.json [SUMMARY.json ...] [--csv OUT.csv]
Prints a Markdown table with one row per macOS version.
"""
import csv
import json
import re
import sys
from pathlib import Path


def load(p):
    d = json.loads(Path(p).read_text())
    os_version = None
    for key in d["schema"]:
        m = re.search(r"productVersion[\"']?\s*[:=]\s*([0-9.]+)", key)
    text = Path(p).read_text()
    m = re.search(r"capture_([0-9.]+)_", Path(p).name) or re.search(r'"os_version":\s*"?([0-9.]+)', text)
    os_version = m.group(1) if m else Path(p).name
    rows = d["rows"]
    states = {}
    power = []
    for r in rows:
        for _, smap in r["state_maps"]:
            for k, v in smap.items():
                if isinstance(v, (int, float)):
                    states.setdefault(k, []).append(v)
        if r["package_power_w"] is not None:
            power.append(r["package_power_w"])
    return {
        "file": Path(p).name,
        "os": os_version,
        "samples": d["samples"],
        "states": {k: sum(v) / len(v) for k, v in states.items()},
        "package_power_w": sum(power) / len(power) if power else None,
        "max_validation_error": d["max_validation_error"],
    }


def main():
    args = sys.argv[1:]
    csv_out = None
    if "--csv" in args:
        csv_out = args[args.index("--csv") + 1]
        args = [a for a in args if a != "--csv" and a != csv_out]
    entries = [load(a) for a in args]
    entries.sort(key=lambda e: [int(x) for x in re.findall(r"\d+", e["os"])])
    state_keys = sorted({k for e in entries for k in e["states"]}, key=lambda k: int(k[1:]))
    header = ["macOS", "samples", "pkg power W", "validation max err"] + state_keys
    print("| " + " | ".join(header) + " |")
    print("|" + "|".join(["---"] * len(header)) + "|")
    for e in entries:
        row = [e["os"], str(e["samples"]),
               f"{e['package_power_w']:.3f}" if e["package_power_w"] is not None else "n/a",
               f"{e['max_validation_error']:.6f}" if e["max_validation_error"] is not None else "n/a"]
        row += [f"{e['states'][k]:.4f}" if k in e["states"] else "n/a" for k in state_keys]
        print("| " + " | ".join(row) + " |")
    if csv_out:
        with open(csv_out, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            for e in entries:
                w.writerow([e["os"], e["samples"], e["package_power_w"], e["max_validation_error"]] +
                           [e["states"].get(k) for k in state_keys])
        print(f"csv: {csv_out}")


if __name__ == "__main__":
    main()

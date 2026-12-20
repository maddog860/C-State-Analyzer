# Experiments: cross-version powermetrics telemetry (Ventura / Sonoma / Sequoia)

Standalone experiment tooling. The production engine in `engine/` is unchanged.

## Workflow per test machine (run on each OS version)

```sh
cd experiments
sh collect.sh                 # writes capture_<os>_<stamp>/ with text + plist stream
python3 parse_plist_stream.py capture_*/cpu_power.pliststream --schema-out schema_<os>.json
python3 parse_plist_stream.py capture_*/all_samplers.pliststream
```

Send back the `capture_*` directories (or just the `*.summary.json` + `schema_*.json`).

## Cross-version comparison

```sh
python3 compare_versions.py capture_*/cpu_power.pliststream.summary.json --csv comparison.csv
```

## IOReport probe (Intel machine, as root)

```sh
sudo python3 ioreport_probe.py --out ioreport_channels.json
```

Looks for channels matching C-state / residency / package / idle. For actual
sampling (not just enumeration) use IOReportCreateSubscription — see
https://github.com/freedomtan/test-ioreport

## What we are validating

- NUL-separated plist stream parsing (streaming mode) vs single-shot plist.
- `is_delta` handling: absolute counters are differenced between samples;
  delta samples are used as-is.
- Reported residency fraction vs `used_ns / elapsed_ns` (max abs error per OS).
- Whether IOReport directly exposes Intel package C-state residency counters
  (expected reporter: AppleIntelCPUPowerManagement family on Intel).

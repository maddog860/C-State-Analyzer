# ⚡ C-State Analyzer

**A visual macOS diagnostic utility for investigating CPU package idle behavior, power consumption, and subsystem activity on Intel systems.**

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-macOS%2013%2B-lightgrey.svg)](https://www.apple.com/macos/)
[![Tests](https://img.shields.io/badge/tests-120%20passing-brightgreen.svg)](#development-technical-references--acknowledgments)

> C-State Analyzer brings together CPU C-state residency, package power, workload activity, graphics behavior, PCIe interrupts, storage, USB, Wi-Fi, battery information, and platform observations into a single diagnostic capture. Rather than guessing at causes, it makes the relationships visible — save a healthy capture as a reference and compare any later run against it.

**Developed by BringBackPhysicalMedia / Maddog860** with the assistance of multiple AI systems.

## ⬇️ Download

**[Download C-State Analyzer v0.8.0 for macOS (Intel)](https://github.com/maddog860/C-State-Analyzer/releases/download/v0.8.0/CState_Analyzer_V0_8_0.release.zip)**

Unzip, then open `C-State Analyzer Viewer.app`. macOS 13 or newer, Intel Mac. The app is ad-hoc signed locally; if Gatekeeper complains, right-click → Open.

<details>
<summary><b>Build from source instead</b></summary>

Requires Apple Command Line Tools or Xcode:

```sh
git clone https://github.com/maddog860/C-State-Analyzer.git
cd C-State-Analyzer
./viewer/build_viewer.sh
open "viewer/C-State Analyzer Viewer.app"
```

Terminal edition: `python3 -B engine/cstate_analyzer.py --interactive`

</details>

## What's new in v0.8.0

- **Ventura fix** — on macOS 13, partial package C-state sets are exported instead of showing all `n/a`
- **GUI bridge update** — GUI captures include an `nvme_trace` diagnostic field to investigate NVMe interrupt plots on Sequoia (plain IRQ counts/rates only)
- Version 0.8.0, build 92

---

## What It Does

Answers questions like:

- Is the CPU actually reaching deep package idle states?
- Does package power fall when workload goes quiet?
- Are cores idle while the package stays in a shallow state?
- Is Wi-Fi, NVMe, USB, or graphics generating unusually high interrupt activity?
- Did a driver or hardware change alter idle behavior?
- How does a problematic capture compare with a known-good baseline?

## Visual Diagnostics

| Section | What you get |
|---|---|
| **CPU & Package Idle** | Package C2–C10 residency, C6+ residency, per-core C7, C7 overlap lower bound, CPU activity, package power, per-interval data |
| **Workload** | Total / kernel / remaining task CPU, interrupt & package-idle wakeup attribution |
| **Graphics** | GPU Active, GPU DC6, per-interval behavior |
| **PCIe Interrupts** | Multi-line graph of Wi-Fi / Graphics / NVMe / USB on one shared IRQ/s scale, controller detail below |
| **Platform & Battery** | Selected platform observations, on-demand battery snapshot |

Interrupt activity is an observation of device activity — not device wattage, and not by itself proof of causation.

## Capture Comparison

Load any saved capture as a reference and compare side-by-side: package power, CPU activity, C6+ residency, C-states, core C7, GPU, workload, PCIe interrupts, platform data, and diagnostic signatures. Older captures stay usable; missing measurements remain `n/a`, never zero.

## Diagnostic Reports

One-click **self-contained HTML report** — same visual style as the app, single portable file, no external assets, prints/PDF-ready. Includes graphs, per-interval data, signatures, and A/B comparison when a reference is loaded.

## Standard vs Advanced

| | Standard | Advanced |
|---|---|---|
| Intervals | 3 × 10 s | 6 × 10 s |
| Use | General idle checks | Deep investigation & comparison |
| Extras | — | PCIe mapping, platform snapshots |

## Diagnostic Philosophy

Conservative by design: it distinguishes **measured zero**, **missing information**, **correlation**, **evidence**, and **possible causes** — and never claims a device caused a problem just because its activity coincided. Thresholds are screening heuristics, not verdicts.

## Example Uses

Healthy vs. problematic idle • different Wi-Fi drivers on the same hardware • driver revisions • macOS configs • before/after troubleshooting. Keep hardware and OS constant, change one driver, compare captures.

## Saved Data

Captures save as **JSON** and reopen later as comparison references; the schema is separate from the viewer so old captures keep working. HTML reports export separately.

## Platform Notes

Built around **Intel macOS** power management; tested mainly on recent macOS with stock and modified drivers. Telemetry varies by machine, driver, and OS release. Some observations are post-capture snapshots and are labeled as such.

## Privacy

Collects only what's relevant to power/subsystem diagnostics — no process lists, PIDs, registry dumps, or identifiers. Saved files are owner-only (`0600`) and never overwrite. **Review reports before publishing them publicly.**

## Development, Technical References & Acknowledgments

Stdlib-only Python engine, native Swift/SwiftUI viewer, built on Apple diagnostic utilities/IOKit, Intel processor docs, and ACPI/PCIe specs. 120 automated engine tests cover parsing, malformed data, privacy filtering, comparison logic, and safe report handling. Sentry was used externally during development only — not bundled. Independent AI-assisted source review covered privilege boundaries, diagnostic accuracy, privacy, and error handling.

## Project Status

Experimental research/troubleshooting tool — useful repeatable measurements already, more hardware and driver testing encouraged. Bug reports, unusual captures, and validation results welcome.

> Not a replacement for macOS power tools — it brings several useful signals together so they're easier to see, compare, and reason about.

---

<details>
<summary><b>Full version history (V0.8.0 and earlier)</b></summary>

### V0.8.0 (build 92)
Ventura (macOS 13) partial package C-state export fix; GUI bridge adds `nvme_trace` diagnostic field for Sequoia NVMe plot investigation.

### V0.7.9 (build 91)
**Save Diagnostic Report…** HTML export with inline graphs and A/B data; combined four-role PCIe activity graph (Wi-Fi/Graphics/NVMe/USB); bounded allowlisted Broadcom Wi-Fi IORegistry snapshot; schema stays 1 via additive `platform.broadcom_wifi`.

### Signature library (V0.7.8 rev 1)
`idle.deep-observed` · `idle.zero-high-overlap` · `graphics.active-with-zero-idle` · `software.virtualsmc-sequoia-perfpower` — rule IDs identify rules, not machines.

### Earlier highlights
V0.7.8: Save JSON, GUI battery info, GUI captures · V0.7.7: A/B diagnostic priorities · V0.7.6: workload/IRQ comparison · V0.7.5: graphs + A/B viewer · V0.7.0–0.7.4: schema-1 JSON, Terminal UI, signature rules.

See commit history for full build-by-build notes.

</details>

# ⚡ C-State Analyzer

**A visual macOS diagnostic utility for investigating CPU package idle behavior, power consumption, and subsystem activity on Intel systems.**

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-macOS%2013%2B-lightgrey.svg)](https://www.apple.com/macos/)
[![Engine](https://img.shields.io/badge/engine-Python%203.8%2B%20(stdlib%20only)-blue.svg)](https://www.python.org/)
[![Viewer](https://img.shields.io/badge/viewer-Swift%2F%20SwiftUI-blue.svg)](https://developer.apple.com/swiftui/)
[![Tests](https://img.shields.io/badge/tests-130%20passing-brightgreen.svg)](#development-technical-references--acknowledgments)

> C-State Analyzer brings together CPU C-state residency, package power, workload activity, graphics behavior, PCIe interrupts, storage, USB, Wi-Fi, battery information, and platform observations into a single diagnostic capture. Rather than trying to guess what is causing poor idle behavior, it helps make the relationships visible. Save a healthy capture as a reference and compare it against another run to see what changed when a system stops reaching deep package C-states or starts consuming more power at idle.

**Developed by BringBackPhysicalMedia / Maddog860** with the assistance of multiple AI systems.

## ⬇️ Download

**[Download C-State Analyzer v0.8.1 for macOS (Intel) — precompiled release](https://github.com/maddog860/C-State-Analyzer/releases/download/v0.8.1/CState_Analyzer_V0_8_1.release.zip)**

Unzip, then open `C-State Analyzer Viewer.app`. macOS 13 or newer, Intel Mac. The app is ad-hoc signed locally; if Gatekeeper complains, right-click → Open. More releases: **[Releases page](https://github.com/maddog860/C-State-Analyzer/releases)**.

## What's new in v0.8.1 (build 94)

- **Expanded Wi-Fi hardware identification** — 46 recognized PCI vendor/device IDs (30 controller families): Intel Centrino/3160/7260/7265/3165/3168/4165/8260/8265/9260, CNVi (Gemini Lake/Ice Lake/Tiger Lake, 300–700 series), AX200/Killer AX1650, plus Broadcom BCM4322/43224/43225/4331/4352/4356 and extra BCM4360/43602 variants. Newly recognized cards automatically appear in the Wi-Fi interrupt graph, reports, and comparisons
- **NVMe plot fix (Sequoia)** — NVMe interrupt plot lines no longer collapse at low activity; advanced captures reconcile per-interval IRQs against the native usage summary
- **Version strings corrected** — About panel and reports now show 0.8.1 / build 94
- **CI & repo protection** — `engine-tests` workflow runs the 127-test suite on every PR to `main`; branch protection and immutable release tags enabled
- From v0.8.0: Ventura (macOS 13) partial package C-state export fix; `nvme_trace` diagnostic field in GUI captures

## Contents

- [What's new in v0.8.1](#whats-new-in-v081)
- [What It Does](#what-it-does)
- [Visual Diagnostics](#visual-diagnostics)
- [Capture Comparison](#capture-comparison)
- [Diagnostic Reports](#diagnostic-reports)
- [Standard vs Advanced Diagnostics](#standard-vs-advanced-diagnostics)
- [Diagnostic Philosophy](#diagnostic-philosophy)
- [Example Uses](#example-uses)
- [Building the Viewer](#building-the-viewer)
- [Saved Data](#saved-data)
- [Platform Notes](#platform-notes)
- [Privacy](#privacy)
- [Development, Technical References & Acknowledgments](#development-technical-references--acknowledgments)
- [Project Status](#project-status)
- [Full Version History](#full-version-history)

---

## What It Does

C-State Analyzer is designed to answer questions such as:

- Is the CPU actually reaching deep package idle states?
- Does package power fall when CPU workload becomes quiet?
- Are the CPU cores idle while the package remains stuck in a shallow state?
- Is graphics activity increasing at the same time package power rises?
- Is Wi-Fi, NVMe, USB, or another PCIe device generating unusually high interrupt activity?
- Did a driver or hardware change alter idle behavior?
- How does a problematic capture compare with a known-good baseline?

The program collects the measurements and presents them together, so patterns that are hard to see in raw command-line output become much easier to recognize.

## Visual Diagnostics

The viewer presents captured data in expandable diagnostic sections:

| Section | What you get |
|---|---|
| **CPU & Package Idle** | Package C2/C3/C6/C7/C8/C9/C10 residency, C6-or-deeper residency, per-core C7, core C7 overlap lower bound, CPU activity, estimated package power, per-interval measurements |
| **Workload** | Total / kernel / remaining task CPU, interrupt & package-idle wakeup attribution, selected workload categories |
| **Graphics** | GPU Active, GPU DC6, per-interval graphics behavior |
| **PCIe Interrupt Activity** | A multi-line graph of Wi-Fi, Graphics, NVMe, and USB interrupt activity over the capture, each plotted independently on one shared IRQ/s scale, with detailed controller rows below the graph |
| **Platform & Battery** | Selected platform observations and an on-demand battery snapshot |

Known Wi-Fi hardware now spans 46 PCI IDs across 30 controller families — Intel Centrino 6205/6235/6300, Wireless 3160/7260/7265, Wireless-AC 3165/3168/4165/8260/8265/9260, AX200/AX210/AX1675, Killer AX1650, CNVi (Gemini Lake, Ice Lake, Tiger Lake, 300–700 series), and Broadcom BCM4322/43224/43225/4331/4352/4356/4360/43602-family. Interrupt activity is an observation of device activity — not a measurement of device wattage, and not by itself proof of causation.

## Capture Comparison

Any saved capture can be loaded as a reference. Comparison mode places the current capture beside the reference and compares package power, CPU activity, package C6+ residency, individual C-states, core C7, GPU activity, workload, PCIe interrupts, platform observations, and recorded diagnostic signatures.

- Older captures remain usable even when newer versions collect more
- Missing measurements stay `n/a` — never treated as zero
- A/B graphs share one scale, so differences are directly visible

## Diagnostic Reports

C-State Analyzer can export a **self-contained HTML diagnostic report** in the same visual style as the app, with sections auto-expanded. The report is a single portable file — no external CSS, JavaScript, images, or internet connection — and can be printed or saved as PDF from any browser. It includes capture info, diagnostic status, graphs, per-interval measurements, workload/graphics/PCIe/platform/battery data, signatures, and A/B comparison data when a reference is loaded.

## Standard vs Advanced Diagnostics

| | Standard | Advanced |
|---|---|---|
| Intervals | 3 × 10 s | 6 × 10 s |
| Use | General idle-behavior checks | Deeper investigation & comparison |
| Extras | — | PCIe interrupt mapping, platform snapshots |

Advanced captures are especially useful for intermittent activity or hardware/driver comparisons.

## Diagnostic Philosophy

The analyzer is intentionally conservative about its conclusions. It distinguishes **measured zero**, **missing information**, **observed correlation**, **diagnostic evidence**, and **possible causes** — and never claims a device caused a power-management problem just because its activity coincided. Its purpose is to shrink the search space. Thresholds are provisional screening heuristics, not verdicts.

## Example Uses

- Healthy vs. problematic idle behavior
- Different Wi-Fi drivers on the same hardware
- Driver revisions, macOS configurations, power-management changes
- Before/after troubleshooting captures
- Deep-idle vs. shallow-state systems

One particularly useful test: keep hardware and OS constant, change a driver, and compare captures — changes in interrupt activity, package power, workload, and residency may otherwise go unnoticed.

## Building the Viewer

Prefer the precompiled release above; to build from source, macOS 13+ with Command Line Tools or Xcode is required:

```sh
./viewer/build_viewer.sh
open \"viewer/C-State Analyzer Viewer.app\"
```

The build script compiles the Swift viewer, bundles the Python engine, and ad-hoc signs the app locally. Nothing is installed globally and no administrator privileges are needed.

**Terminal edition:**

```sh
python3 -B engine/cstate_analyzer.py --interactive
```

## Saved Data

Captures are saved as **JSON** and can be reopened or used as comparison references later. The JSON schema is deliberately separate from the viewer, so captures stay useful as the interface evolves. HTML reports are exported separately.

## Platform Notes

Designed around **Intel macOS** power-management behavior. Testing has focused on Intel systems running recent macOS versions, including those with third-party/modified drivers. Available telemetry varies by machine, driver, and macOS release. Some observations are post-capture snapshots and are labeled as such — not interval-synchronized.

## Privacy

The analyzer collects only what's relevant to power/subsystem diagnostics — not a general system inventory. Output intentionally avoids personally identifying information (no raw process lists, PIDs, registry dumps, or identifiers), saved files are owner-only (`0600`) and never overwrite existing files. Reports are designed to be shareable during troubleshooting, but **review files before publishing them publicly**.

## Development, Technical References & Acknowledgments

Developed with AI assistance alongside human-directed research, hardware testing, and iterative refinement. Technical foundations include Apple's native diagnostic utilities and IOKit, Intel processor documentation (C-states, RAPL, power management), ACPI/PCIe specifications (ASPM), Python (stdlib-only engine), and Swift/SwiftUI (native viewer).

- **130 automated Python tests** (CI-enforced on every PR) cover parsing, malformed/incomplete data, privacy filtering, comparison logic, and safe report handling
- Sentry was used externally during development only — not bundled, not required
- Independent AI-assisted source review covered privilege boundaries, diagnostic accuracy, privacy, and error handling

## Project Status

An experimental diagnostic project for research, troubleshooting, and learning — already capable of useful repeatable measurements, but more hardware and driver testing is encouraged. Bug reports, unusual captures, and validation results are welcome.

> C-State Analyzer is not a replacement for macOS power-management tools. It exists to bring several useful signals together so they're easier to see, compare, and reason about.

---

<details>
<summary><b>Full version history (V0.8.1 and earlier)</b></summary>

### V0.8.1 (build 94)
Expanded Wi-Fi controller identification in PCIe interrupt diagnostics (46 PCI IDs, 30 families; AX210/AX1675 and Broadcom mappings preserved). 130 tests. Build 94.

### V0.8.1 (build 93)
NVMe interrupt plot fix for low activity on Sequoia (usage-summary reconciliation with provenance); version strings corrected; CI test workflow and branch/tag protection. 127 tests.

### V0.8.0 (build 92)

Ventura (macOS 13) partial package C-state export fix — C-state activity displays again on Ventura. GUI bridge adds an `nvme_trace` diagnostic field for investigating NVMe interrupt plots on Sequoia. Version 0.8.0, build 92.

### V0.7.9 — diagnostic signature library (build 91)

Adds **Save Diagnostic Report…**: a self-contained HTML export mirroring the expanded viewer layout, with inline graphs and loaded A/B comparison data. The standalone Wi-Fi IRQ graph is replaced by a four-role graph (Wi-Fi, Graphics, NVMe, USB) in the PCIe section; each role has its own keyed color, missing samples remain gaps, and ambiguous controller mappings are never silently combined. Advanced platform diagnostics add one bounded, post-capture `AirPort_BrcmNIC` IORegistry snapshot exporting only allowlisted Broadcom fields (PCI ID, driver, power state, CapabilityFlags, TruePowerOff) — no MAC, firmware, or raw registry data. Schema stays 1 via an additive optional `platform.broadcom_wifi` object.

### Signature library (V0.7.8, revision 1)

Four bundled rules: `idle.deep-observed`, `idle.zero-high-overlap`, `graphics.active-with-zero-idle`, `software.virtualsmc-sequoia-perfpower`. Rule IDs identify rules, not machines; thresholds are provisional screens.

### Earlier highlights

- **V0.7.8** — Save JSON… (byte-identical export, `0600`, refuses overwrite), on-demand GUI battery info, standard/advanced GUI capture via fixed authorized `powermetrics` sampler
- **V0.7.7** — read-only Diagnostic Priorities section in the A/B viewer
- **V0.7.6** — workload & PCIe interrupt comparison means
- **V0.7.5** — per-interval graphs + two-capture comparison in the native viewer
- **V0.7.4** — distinct shareable-report filename
- **V0.7.3** — shared engine/viewer version, stable `engine/` and `viewer/` layout
- **V0.7.0–0.7.2** — schema-1 JSON export, interactive Terminal menu, signature rules

See the repository commit history for the complete build-by-build notes.

</details>

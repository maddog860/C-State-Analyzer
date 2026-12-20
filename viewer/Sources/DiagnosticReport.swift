import Foundation
#if canImport(Darwin)
import Darwin
#elseif canImport(Glibc)
import Glibc
#endif

// Self-contained, static HTML export. It reuses the decoded capture/evidence models
// and does not alter engine classifications or saved JSON.
enum DiagnosticReportError: LocalizedError {
    case alreadyExists
    case invalidReport
    var errorDescription: String? {
        switch self {
        case .alreadyExists: return "That file already exists. Choose a new filename; existing files are never replaced."
        case .invalidReport: return "Could not create a diagnostic report."
        }
    }
}

enum DiagnosticReport {
    static func saveHTML(current: Capture, currentName: String, reference: Capture?, referenceName: String, to url: URL) throws {
        let html = render(current: current, currentName: currentName, reference: reference, referenceName: referenceName)
        guard let bytes = html.data(using: .utf8), !bytes.isEmpty else { throw DiagnosticReportError.invalidReport }
        let fd = url.withUnsafeFileSystemRepresentation { path -> Int32 in
            guard let path = path else { return -1 }
            return open(path, O_WRONLY | O_CREAT | O_EXCL, mode_t(0o600))
        }
        guard fd >= 0 else {
            let code = errno
            if code == EEXIST { throw DiagnosticReportError.alreadyExists }
            throw NSError(domain: NSPOSIXErrorDomain, code: Int(code))
        }
        let handle = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
        do {
            try handle.write(contentsOf: bytes)
            try handle.close()
        } catch {
            try? handle.close()
            try? FileManager.default.removeItem(at: url)
            throw error
        }
    }

    static func render(current: Capture, currentName: String, reference: Capture?, referenceName: String) -> String {
        var body = header(current: current, currentName: currentName, reference: reference, referenceName: referenceName)
        if let reference = reference, !SavedCaptureIdentity.matches(current.sourceJSON, reference.sourceJSON) {
            body += comparison(primary: current, primaryName: currentName, reference: reference, referenceName: referenceName)
        }
        body += captureReport(current, name: currentName)
        return """
        <!doctype html>
        <html lang="en">
        <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>C-State Analyzer Diagnostic Report</title>
        <style>
        :root{color-scheme:dark;--bg:#1e2227;--panel:#292e34;--panel2:#24292f;--border:#4a5058;--text:#edf0f3;--muted:#aeb5bf;--blue:#0a84ff;--orange:#ff9f0a;--green:#32d74b;--purple:#bf5af2;--track:#3a4048}
        *{box-sizing:border-box} html,body{margin:0;background:var(--bg);color:var(--text);font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","Helvetica Neue",Arial,sans-serif;font-size:14px;line-height:1.35}
        body{padding:26px} main{max-width:1180px;margin:0 auto}.top{display:flex;justify-content:space-between;gap:24px;align-items:flex-start;margin-bottom:18px}.top h1{margin:0;font-size:25px}.subtitle,.muted,.note{color:var(--muted)}.subtitle{margin-top:3px;font-size:12px}.credit{text-align:right;font-size:12px;color:var(--muted)}
        .section{background:var(--panel);border:1px solid var(--border);border-radius:9px;padding:14px 15px;margin:14px 0;break-inside:avoid-page}.section h2{font-size:15px;margin:0 0 12px}.section h3{font-size:14px;margin:14px 0 7px}.section h4{font-size:13px;margin:9px 0 4px}.divider{border:0;border-top:1px solid var(--border);margin:12px 0}
        .meta{color:var(--muted);margin:2px 0}.metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:14px 0}.metric{background:var(--panel2);border-radius:8px;padding:12px}.metric .label{font-size:12px;color:var(--muted)}.metric .value{font:600 21px ui-monospace,SFMono-Regular,Menlo,monospace;margin:5px 0}.metric .detail{font-size:11px;color:var(--muted)}
        .status{font-weight:650;font-size:15px;margin-bottom:7px}.note{font-size:12px;margin:3px 0}.kv{display:grid;grid-template-columns:minmax(190px,1fr) minmax(150px,1fr);gap:10px;padding:3px 0}.kv .v{text-align:right;font-variant-numeric:tabular-nums}.small{font-size:11px;color:var(--muted)}
        table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{padding:6px 7px;border-bottom:1px solid #3e444c;text-align:right;white-space:nowrap}th{font-size:11px;color:#d7dce2}th:first-child,td:first-child{text-align:left}.table-wrap{overflow-x:auto}
        .barrow{display:grid;grid-template-columns:55px minmax(180px,1fr) 72px minmax(180px,1fr) 72px;gap:9px;align-items:center;margin:5px 0}.track{height:16px;background:var(--track);border-radius:3px;overflow:hidden}.fill{height:100%;border-radius:3px}.blue{background:var(--blue)}.orange{background:var(--orange)}.barvalue{text-align:right;font-variant-numeric:tabular-nums;font-size:12px}.twocol{display:grid;grid-template-columns:1fr 1fr;gap:18px}.colA{border-right:1px solid var(--border);padding-right:18px}.A{color:var(--blue)}.B{color:var(--orange)}
        .graphwrap{display:grid;grid-template-columns:minmax(0,1fr) 210px;gap:15px;align-items:start}.graph{width:100%;min-width:420px;background:var(--panel2);border-radius:4px}.legend{font-size:12px}.legenditem{display:grid;grid-template-columns:22px 1fr;gap:7px;margin:7px 0}.swatch{height:3px;border-radius:2px;margin-top:7px}.legend .name{font-weight:650}.legend .detail{font-size:11px;color:var(--muted)}.axis{display:flex;justify-content:space-between;color:var(--muted);font-size:11px;margin-top:2px}.finding{margin:10px 0}.finding .title{font-weight:650}.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace}.signature{margin:10px 0;padding-bottom:8px;border-bottom:1px solid #3e444c}.signature:last-child{border-bottom:0}.footer{color:var(--muted);font-size:11px;margin:20px 0 8px}
        @media(max-width:800px){body{padding:12px}.metrics,.twocol,.graphwrap{grid-template-columns:1fr}.colA{border-right:0;border-bottom:1px solid var(--border);padding-right:0;padding-bottom:14px}.graph{min-width:0}.barrow{grid-template-columns:45px 1fr 62px}.barrow .powertrack,.barrow .powervalue{grid-column:auto}.top{display:block}.credit{text-align:left;margin-top:8px}}
        @media print{:root{color-scheme:light;--bg:#fff;--panel:#f4f5f6;--panel2:#fff;--border:#b8bdc4;--text:#111;--muted:#555;--track:#ddd}body{padding:0}.section{break-inside:avoid-page}.graph{background:#f6f7f8}a{color:inherit}}
        </style>
        </head>
        <body><main>
        \(body)
        <div class="footer">Static report generated by C-State Analyzer. Values are recorded observations and presentation-only summaries; interrupt activity is not device wattage or proof of causation.</div>
        </main></body></html>
        """
    }

    private static func header(current: Capture, currentName: String, reference: Capture?, referenceName: String) -> String {
        let compare = reference == nil ? "" : "<div>Reference: \(esc(referenceName.isEmpty ? "Saved capture" : referenceName))</div>"
        return """
        <div class="top"><div><h1>C-State Analyzer — Diagnostic Report</h1><div class="subtitle">Analyzer \(esc(current.analyzer_version)) · Schema \(current.schema_version) · fully expanded static report</div></div><div class="credit"><div>BringBackPhysicalMedia / Maddog860</div><div>Current: \(esc(currentName.isEmpty ? "Capture" : currentName))</div>\(compare)</div></div>
        """
    }

    private static func captureReport(_ c: Capture, name: String) -> String {
        let m = CaptureMetrics(capture: c)
        var out = """
        <div class="meta"><strong>\(esc(c.host.cpu_model ?? "CPU unavailable"))</strong></div>
        <div class="meta">macOS \(esc(c.host.os_version ?? "n/a")) (\(esc(c.host.os_build ?? "n/a"))) · \(c.host.physical_cores.map(String.init) ?? "n/a") cores / \(c.host.logical_cpus.map(String.init) ?? "n/a") logical CPUs</div>
        <div class="meta">\(esc(c.capture.mode.capitalized)) capture · Analyzer \(esc(c.analyzer_version)) · Schema \(c.schema_version)</div>
        <div class="meta">\(esc(c.capture.start_utc)) — \(esc(c.capture.end_utc))</div>
        <div class="meta">\(esc(name))</div>
        <div class="metrics">\(metric("Estimated package power", formatted(c.summary.mean_package_power_w, unit: " W"), c.summary.package_power_mean_method))\(metric("CPU activity", formatted(c.summary.cpu_activity_percent, unit: "%"), "Logical CPU capacity"))\(metric("Sampling intervals", String(c.intervals.count), "\(c.intervals.filter { $0.duplicate }.count) marked duplicate"))</div>
        \(section("Diagnostic status", "<div class=\"status\">\(esc(c.summary.diagnostic_status))</div>" + notes(c.summary.notes)))
        \(section("Diagnostic signature library", signatures(c.signature_library)))
        \(intervalSection(c))
        \(intervalTable(c))
        \(workload(c))
        \(graphics(c))
        \(interrupts(c))
        \(platform(c))
        \(battery(c))
        """
        if m.valid.isEmpty { out += "" }
        return out
    }

    private static func comparison(primary a: Capture, primaryName: String, reference b: Capture, referenceName: String) -> String {
        let am = CaptureMetrics(capture: a), bm = CaptureMetrics(capture: b)
        let evidence = EvidenceComparison(a: a, b: b)
        var metricsHTML = ""
        for x in am.metrics {
            let y = bm.metrics.first { $0.title == x.title } ?? ComparisonMetric(title: x.title, unit: x.unit, value: nil, detail: "No corresponding metric")
            let scale = max(x.unit == "%" ? 100 : 0.01, max(x.value ?? 0, y.value ?? 0))
            metricsHTML += "<h4>\(esc(x.title))</h4><div class=\"twocol\"><div class=\"colA\">\(compareBar("A", x, scale, "blue"))</div><div>\(compareBar("B", y, scale, "orange"))</div></div>"
        }
        let headings = """
        <div class="twocol"><div class="colA"><h3 class="A">A · Current capture</h3>\(captureHeading(a, name: primaryName))</div><div><h3 class="B">B · Reference capture</h3>\(captureHeading(b, name: referenceName))</div></div>
        """
        var out = section("Capture comparison", headings + notes(["Observed differences only; viewer guidance does not establish a diagnosis or causation. Match OS, hardware, workload, power source and capture conditions before interpreting differences.", "Each metric uses a shared scale across A and B, not across different metrics. Missing data is n/a; zero is measured zero."] + evidence.contextNotes + ["The reference is retained when a new current capture is opened. Matching metadata does not establish identical machines or workloads."]) + metricsHTML)
        out += comparisonIntervals(a, b)
        var findings = notes(["Viewer-derived investigation guidance, not a new diagnosis. Quiet ≤5% logical CPU capacity; C7 overlap screen ≥70%; GPU Active contrast ≥95% versus ≤5%. These are heuristics. Match capture conditions before interpreting."])
        for f in DiagnosticPriorities(a: a, b: b).findings {
            findings += "<div class=\"finding\"><div class=\"title\">\(esc(f.title))</div><div class=\"small\">\(esc(f.evidence))</div><div>\(esc(f.next))</div></div>"
        }
        out += section("Diagnostic priorities", findings)
        out += section("Recorded signature matches", "<div class=\"twocol\"><div class=\"colA\"><h3 class=\"A\">A · Current capture</h3>\(signatures(a.signature_library))</div><div><h3 class=\"B\">B · Reference capture</h3>\(signatures(b.signature_library))</div></div>" + notes(["Matches are stored with each capture. Different library revisions or missing library data are not equivalent to different hardware behavior."]))
        out += comparisonRows(title: "Workload comparison", rows: evidence.workloadRows, note: "A on left, B on right. Engine-supplied means; task wakeups are attribution metrics, not physical transitions or PCIe interrupts.")
        out += comparisonInterrupts(a, b, evidence: evidence)
        out += xcpmComparison(a, b)
        return out
    }

    private static func captureHeading(_ c: Capture, name: String) -> String {
        "<div>\(esc(name.isEmpty ? "Capture" : name))</div><div class=\"small\">\(esc(c.host.cpu_model ?? "CPU unavailable")) · macOS \(esc(c.host.os_version ?? "n/a")) (\(esc(c.host.os_build ?? "n/a"))) · \(esc(c.capture.mode)) · \(esc(c.capture.start_utc))</div>"
    }

    private static func metric(_ title: String, _ value: String, _ detail: String) -> String {
        "<div class=\"metric\"><div class=\"label\">\(esc(title))</div><div class=\"value\">\(esc(value))</div><div class=\"detail\">\(esc(detail))</div></div>"
    }

    private static func section(_ title: String, _ body: String) -> String { "<section class=\"section\"><h2>\(esc(title))</h2>\(body)</section>" }
    private static func notes(_ lines: [String]) -> String { lines.map { "<div class=\"note\">\(esc($0))</div>" }.joined() }
    private static func kv(_ name: String, _ value: String) -> String { "<div class=\"kv\"><div>\(esc(name))</div><div class=\"v\">\(esc(value))</div></div>" }
    private static func meanRow(_ name: String, _ mean: Mean, unit: String) -> String { kv(name, formatted(mean.value, unit: unit)) + "<div class=\"small\">\(mean.interval_count) intervals · \(esc(mean.method))</div>" }

    private static func signatures(_ library: SignatureLibrary?) -> String {
        guard let library = library else { return "<div class=\"muted\">Signature library was not recorded in this capture. Older captures remain readable.</div>" }
        var s = "<div class=\"small\">Library r\(library.revision) · \(library.quiet_intervals)/\(library.valid_intervals) quiet intervals</div>"
        if library.matches.isEmpty { s += "<div>No library match established; this does not rule out a problem.</div>" }
        for m in library.matches {
            s += "<div class=\"signature\"><div><strong>\(esc(m.title))</strong></div><div class=\"small\">\(esc(m.kind)) · \(esc(m.rule_id))</div><div class=\"small\">Intervals: \(m.intervals.map(String.init).joined(separator: ", "))</div><div>\(esc(m.evidence))</div><div class=\"small\">\(esc(m.next_step))</div></div>"
        }
        return s + notes(["Recorded engine findings, not confirmed causes or a new diagnostic status."])
    }

    private static func intervalSection(_ c: Capture) -> String {
        let points = CaptureMetrics(capture: c).intervalGraphPoints
        let deepScale = max(100, points.compactMap(\.deepResidencyPercent).max() ?? 0)
        let powerScale = max(0.01, points.compactMap(\.packagePowerW).max() ?? 0)
        var rows = ""
        for p in points {
            rows += barRow(index: p.index, deep: p.deepResidencyPercent, deepScale: deepScale, power: p.packagePowerW, powerScale: powerScale)
        }
        if rows.isEmpty { rows = "<div class=\"muted\">No non-duplicate intervals.</div>" }
        return section("Interval graphs", rows + notes(["C6+ sums C6 through C10 only when all five values are available. Percent scale: 0–\(formatted(deepScale, unit: "%")); power scale: 0–\(formatted(powerScale, unit: " W")). Duplicate intervals excluded."]))
    }

    private static func barRow(index: Int, deep: Double?, deepScale: Double, power: Double?, powerScale: Double) -> String {
        let dw = width(deep, scale: deepScale), pw = width(power, scale: powerScale)
        return "<div class=\"barrow\"><div>#\(index)</div><div class=\"track\"><div class=\"fill blue\" style=\"width:\(dw)%\"></div></div><div class=\"barvalue\">\(esc(formatted(deep, unit: "%")))</div><div class=\"track powertrack\"><div class=\"fill orange\" style=\"width:\(pw)%\"></div></div><div class=\"barvalue powervalue\">\(esc(formatted(power, unit: " W")))</div></div>"
    }

    private static func intervalTable(_ c: Capture) -> String {
        let states = ["c2","c3","c6","c7","c8","c9","c10"]
        let headers = ["#","Seconds","CPU %","CPU ms/s","Core C7 %","C7 LB %"] + states.map { $0.uppercased() + " %" } + ["Power W","Status"]
        var body = "<div class=\"table-wrap\"><table><thead><tr>" + headers.map { "<th>\(esc($0))</th>" }.joined() + "</tr></thead><tbody>"
        for r in c.intervals {
            let cells = [String(r.index), formatted(r.seconds), formatted(r.cpu_activity_percent), formatted(r.cpu_ms_per_s), formatted(r.mean_core_c7_percent), formatted(r.core_c7_overlap_lower_bound_percent)] + states.map { formatted(r.package($0)) } + [formatted(r.package_power_w), r.duplicate ? "Duplicate / excluded" : r.cpu_screen ?? "n/a"]
            body += "<tr>" + cells.enumerated().map { $0.offset == 0 ? "<td>\(esc($0.element))</td>" : "<td>\(esc($0.element))</td>" }.joined() + "</tr>"
        }
        body += "</tbody></table></div>"
        body += notes(["Core C7 LB is a mathematical lower bound, not measured synchronization or uninterrupted idle duration.", "Package C-state columns are distinct from core C-states. n/a is not zero."])
        return section("Per-interval measurements", body)
    }

    private static func workload(_ c: Capture) -> String {
        guard let w = c.workload else { return section("Workload", "<div class=\"muted\">Unavailable in this capture.</div>") }
        let keys = [("all_tasks_cpu_ms_per_s","All tasks CPU"," ms/s"),("interrupt_wakeups_per_s","Attributed interrupt wakeups","/s"),("package_idle_wakeups_per_s","Attributed package-idle wakeups","/s"),("kernel_cpu_ms_per_s","Kernel CPU"," ms/s"),("other_task_cpu_ms_per_s","Remaining task CPU"," ms/s"),("kernel_package_idle_wakeups_per_s","Attributed kernel package-idle wakeups","/s")]
        var s = "<div class=\"small\">\(w.usable_intervals) usable intervals · \(w.eligible_group_intervals) eligible group intervals</div>"
        for (key,label,unit) in keys { if let mean = w.means[key] { s += meanRow(label, mean, unit: unit) } }
        s += "<hr class=\"divider\"><h3>Task categories — means when listed</h3>"
        for key in w.group_means_when_listed.keys.sorted(by: { (w.group_means_when_listed[$0]?.value ?? -1) > (w.group_means_when_listed[$1]?.value ?? -1) }) {
            if let mean = w.group_means_when_listed[key] { s += meanRow(key, mean, unit: " ms/s") }
        }
        return section("Workload", s + notes(w.notes))
    }

    private static func graphics(_ c: Capture) -> String {
        guard let g = c.graphics else { return section("Graphics", "<div class=\"muted\">Unavailable in this capture.</div>") }
        var s = ""
        for x in g.intervals { s += kv("Interval \(x.index)", "Active \(formatted(x.gpu_active_percent, unit: "%")) · DC6 \(formatted(x.gpu_dc6_percent, unit: "%"))") }
        return section("Graphics", s + notes(g.notes))
    }

    private static func interrupts(_ c: Capture) -> String {
        guard let irq = c.interrupts else { return section("PCIe interrupts", "<div class=\"muted\">Unavailable in this capture.</div>") }
        var s = irqGraph(c, scale: irqScale([c])) + "<hr class=\"divider\"><div class=\"small\">\(esc(irq.mapping_status ?? "Mapping unavailable"))</div>"
        if irq.series.isEmpty { s += "<div class=\"muted\">No mapped observations available.</div>" }
        for x in irq.series { s += meanRow("\(x.label) (vector \(x.vector))", x.mean_when_listed, unit: "/s") + "<div class=\"small\">Max interval-average: \(esc(formatted(x.max_interval_average_per_s, unit: "/s")))</div>" }
        return section("PCIe interrupts", s + notes(irq.notes))
    }

    private static func platform(_ c: Capture) -> String {
        guard let p = c.platform, p.requested else { return section("Platform observations", "<div class=\"muted\">Not collected or unavailable in this capture.</div>") }
        var s = notes(p.notes) + "<h3>XCPM</h3>" + dict(p.xcpm)
        s += "<h3>Latency properties</h3>"
        if let props = p.latency_properties, !props.isEmpty { for k in props.keys.sorted() { s += kv(k, props[k]?.joined(separator: ", ") ?? "n/a") } } else { s += unavailable() }
        s += "<h3>Driver-defined power states</h3>"
        if let power = p.driver_power_states, power.recognized_table {
            for r in power.rows { s += kv(r.driver, "\(r.current)/\(r.maximum) · \(r.listed_rows) rows") }
            s += kv("Other / invalid rows", "\(power.other_rows) / \(power.invalid_rows)")
        } else { s += unavailable() }
        s += "<h3>PMC observations</h3>"
        if let pmc = p.pmc, !pmc.isEmpty { for k in pmc.keys.sorted() { s += "<h4>\(esc(k))</h4>" + dict(pmc[k] ?? nil) } } else { s += unavailable() }
        s += "<h3>Broadcom Wi-Fi</h3>"
        if let w = p.broadcom_wifi {
            s += kv("PCI ID", w.pci_id ?? "n/a") + kv("Driver", w.driver ?? "n/a") + kv("Driver power state", "\(w.current_power_state ?? "n/a")/\(w.max_power_state ?? "n/a")") + kv("CapabilityFlags", w.capability_flags ?? "n/a") + kv("True power-off capable", w.true_power_off.map { $0 ? "Yes" : "No" } ?? "n/a") + kv("Direct device watts", "Unavailable from current sampler")
        } else { s += "<div class=\"muted\">Not detected or unavailable in this post-capture snapshot.</div>" }
        s += "<h3>Selected loaded drivers</h3>" + dict(p.selected_loaded_drivers)
        return section("Platform observations", s)
    }

    private static func battery(_ c: Capture) -> String {
        guard let b = c.battery else { return section("Battery snapshot", "<div class=\"muted\">No battery snapshot attached. Local readings do not modify imported captures.</div>") }
        var s = "<div class=\"small\">Independent snapshot · \(esc(b.start_utc)) — \(esc(b.end_utc))</div>"
        s += notes(["Power source during capture: not established.", EvidenceComparison.batterySnapshotText(c), "Not synchronized to the sampling intervals."])
        s += kv("External power connected", yesNo(b.external_power_connected)) + kv("Charging", yesNo(b.charging)) + kv("Voltage", formatted(b.voltage_v, unit: " V", digits: 3)) + kv("Instantaneous current (reported)", formatted(b.instantaneous_current_ma, unit: " mA", digits: 0)) + kv("Average current (reported)", formatted(b.average_current_ma, unit: " mA", digits: 0)) + kv("Instantaneous discharge", formatted(b.instantaneous_discharge_w, unit: " W")) + kv("Average discharge", formatted(b.average_discharge_w, unit: " W")) + kv("Condition", b.condition ?? "n/a") + kv("Cycle count", b.cycle_count.map(String.init) ?? "n/a") + kv("Maximum capacity", formatted(b.maximum_capacity_percent, unit: "%"))
        if let e = b.telemetry_error { s += "<div>\(esc(e))</div>" }; if let e = b.health_error { s += "<div>\(esc(e))</div>" }
        s += notes(["Current is as reported by the battery gauge. Whole-system draw is unavailable on external power from these fields.", "Battery condition alone does not establish a package idle restriction."])
        return section("Battery snapshot", s)
    }

    private static func comparisonIntervals(_ a: Capture, _ b: Capture) -> String {
        let ap = CaptureMetrics(capture: a).intervalGraphPoints, bp = CaptureMetrics(capture: b).intervalGraphPoints
        let all = ap + bp
        let ds = max(100, all.compactMap(\.deepResidencyPercent).max() ?? 0), ps = max(0.01, all.compactMap(\.packagePowerW).max() ?? 0)
        func col(_ title: String, _ points: [IntervalGraphPoint], _ css: String, _ cpu: Double?) -> String {
            var s = "<h3 class=\"\(css == "blue" ? "A" : "B")\">\(esc(title))</h3><div class=\"small\">Mean CPU activity: \(esc(formatted(cpu, unit: "%")))</div>"
            if points.isEmpty { return s + "<div class=\"muted\">No non-duplicate intervals.</div>" }
            for p in points { s += barRow(index: p.index, deep: p.deepResidencyPercent, deepScale: ds, power: p.packagePowerW, powerScale: ps) }
            return s
        }
        let body = "<div class=\"twocol\"><div class=\"colA\">\(col("A · Current capture", ap, "blue", a.summary.cpu_activity_percent))</div><div>\(col("B · Reference capture", bp, "orange", b.summary.cpu_activity_percent))</div></div>" + notes(["Each capture keeps its own interval sequence; interval numbers are not assumed to be synchronized across A and B.", "C6+ sums C6 through C10 only when all five values are available. Duplicate intervals are excluded; missing stays n/a.", "Both sides share the same C6+ and power scales so bar length is directly comparable."])
        return section("A/B interval graphs", body)
    }

    private static func compareBar(_ side: String, _ m: ComparisonMetric, _ scale: Double, _ css: String) -> String {
        let w = width(m.value, scale: scale)
        return "<div><strong>\(esc(side))</strong> · \(esc(formatted(m.value, unit: m.unit)))</div><div class=\"track\"><div class=\"fill \(css)\" style=\"width:\(w)%\"></div></div><div class=\"small\">\(esc(m.detail))</div>"
    }

    private static func comparisonRows(title: String, rows: [EvidenceComparison.Row], note: String) -> String {
        var s = ""
        for r in rows {
            let scale = max(0.01, max(r.left.value ?? 0, r.right.value ?? 0))
            s += "<h4>\(esc(r.title))</h4><div class=\"twocol\"><div class=\"colA\">\(compareBar("A", r.left, scale, "blue"))</div><div>\(compareBar("B", r.right, scale, "orange"))</div></div>"
        }
        return section(title, s + notes([note]))
    }

    private static func comparisonInterrupts(_ a: Capture, _ b: Capture, evidence: EvidenceComparison) -> String {
        let scale = irqScale([a,b])
        var s = "<h3 class=\"A\">A · Current capture</h3>" + irqGraph(a, scale: scale) + "<div class=\"small\">\(esc(a.interrupts?.mapping_status ?? "Mapping unavailable"))</div><hr class=\"divider\"><h3 class=\"B\">B · Reference capture</h3>" + irqGraph(b, scale: scale) + "<div class=\"small\">\(esc(b.interrupts?.mapping_status ?? "Mapping unavailable"))</div><hr class=\"divider\">"
        for r in evidence.interruptRows {
            let sc = max(0.01, max(r.left.value ?? 0, r.right.value ?? 0))
            s += "<h4>\(esc(r.title))</h4><div class=\"twocol\"><div class=\"colA\">\(compareBar("A", r.left, sc, "blue"))</div><div>\(compareBar("B", r.right, sc, "orange"))</div></div>"
        }
        return section("PCIe interrupt comparison", s + notes(["Graph lines: Wi-Fi, Graphics, NVMe and USB. A and B share one IRQ/s scale. Roles with ambiguous or multiple mappings are not combined; unresolved observations remain gaps; summary-reconciled zeros are identified in the legend.", "Detailed means remain matched by exported controller label, not vector number or device identity. IRQ rates are activity attribution, not device watts or causal evidence."]))
    }

    private static func xcpmComparison(_ a: Capture, _ b: Capture) -> String {
        let keys = ["maxbusdelay","maxintdelay","mbd_applications","mbd_relaxations","deep_idle_count"]
        var s = "<div class=\"twocol\"><div class=\"colA\"><h3 class=\"A\">A · Current capture</h3></div><div><h3 class=\"B\">B · Reference capture</h3></div></div>"
        for k in keys { s += "<h4>\(esc(k))</h4><div class=\"twocol\"><div class=\"colA mono\">\(esc(EvidenceComparison.platformText(a, key: k)))</div><div class=\"mono\">\(esc(EvidenceComparison.platformText(b, key: k)))</div></div>" }
        return section("XCPM comparison", s + notes(["A on left, B on right. Selected policy fields. Exact strings from post-capture snapshots, not synchronized measurements or hardware limits."]))
    }

    private static func dict(_ values: [String:String]?) -> String {
        guard let values = values, !values.isEmpty else { return unavailable() }
        return values.keys.sorted().map { kv($0, values[$0] ?? "n/a") }.joined()
    }
    private static func unavailable() -> String { "<div class=\"muted\">Unavailable in this capture.</div>" }
    private static func yesNo(_ v: Bool?) -> String { v.map { $0 ? "Yes" : "No" } ?? "n/a" }
    private static func width(_ value: Double?, scale: Double) -> String {
        guard let value = value, value.isFinite, scale.isFinite, scale > 0 else { return "0" }
        return String(format: "%.3f", max(0, min(100, value / scale * 100)))
    }

    private static let irqColors = ["wifi":"#0a84ff","graphics":"#32d74b","nvme":"#ff9f0a","usb":"#bf5af2"]
    private static func irqScale(_ captures: [Capture]) -> Double {
        let values = captures.flatMap { EvidenceComparison.interruptGraphRoles($0) }.compactMap(\.series).flatMap { $0.intervals ?? [] }.compactMap(\.irq_per_s).filter { $0.isFinite && $0 >= 0 }
        return max(0.01, values.max() ?? 0)
    }

    private static func irqGraph(_ c: Capture, scale: Double) -> String {
        let roles = EvidenceComparison.interruptGraphRoles(c)
        let samples = roles.compactMap(\.series).flatMap { $0.intervals ?? [] }
        let indices = Array(Set(samples.map(\.index))).sorted()
        var svg = "<svg class=\"graph\" viewBox=\"0 0 760 190\" role=\"img\" aria-label=\"PCIe interrupt activity graph\"><rect x=\"0\" y=\"0\" width=\"760\" height=\"190\" fill=\"transparent\"/><line x1=\"18\" y1=\"168\" x2=\"744\" y2=\"168\" stroke=\"#4a5058\" stroke-width=\"1\"/>"
        if !indices.isEmpty {
            for role in roles {
                guard let series = role.series else { continue }
                let map = Dictionary(uniqueKeysWithValues: (series.intervals ?? []).map { ($0.index, $0.irq_per_s) })
                var segments: [[(Double,Double)]] = [], current: [(Double,Double)] = []
                for (pos,index) in indices.enumerated() {
                    guard let value = map[index] ?? nil, value.isFinite, value >= 0 else {
                        if !current.isEmpty { segments.append(current); current = [] }; continue
                    }
                    let x = indices.count == 1 ? 381.0 : 18.0 + Double(pos) / Double(indices.count - 1) * 726.0
                    let y = 168.0 - min(1, value / max(scale,0.01)) * 146.0
                    current.append((x,y))
                }
                if !current.isEmpty { segments.append(current) }
                let color = irqColors[role.id] ?? "#ffffff"
                for seg in segments where seg.count >= 2 {
                    let pts = seg.map { String(format: "%.2f,%.2f", $0.0,$0.1) }.joined(separator: " ")
                    svg += "<polyline points=\"\(pts)\" fill=\"none\" stroke=\"\(color)\" stroke-width=\"2.5\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/>"
                }
                for seg in segments { for p in seg { svg += String(format: "<circle cx=\"%.2f\" cy=\"%.2f\" r=\"3\" fill=\"%@\"/>", p.0,p.1,color) } }
            }
        }
        svg += "</svg>"
        let legend = roles.map { r in
            let color = irqColors[r.id] ?? "#fff"
            let opacity = r.series == nil ? "0.28" : "1"
            return "<div class=\"legenditem\"><div class=\"swatch\" style=\"background:\(color);opacity:\(opacity)\"></div><div><div class=\"name\">\(esc(r.title))</div><div class=\"detail\">\(esc(r.status))</div></div></div>"
        }.joined()
        let first = indices.first.map { "#\($0)" } ?? "n/a", last = indices.last.map { "#\($0)" } ?? "n/a"
        return "<div class=\"graphwrap\"><div>\(svg)<div class=\"axis\"><span>\(first)</span><span>0–\(esc(formatted(scale, unit: "/s")))</span><span>\(last)</span></div></div><div class=\"legend\">\(legend)</div></div>"
    }

    private static func esc(_ text: String) -> String {
        text.replacingOccurrences(of: "&", with: "&amp;")
            .replacingOccurrences(of: "<", with: "&lt;")
            .replacingOccurrences(of: ">", with: "&gt;")
            .replacingOccurrences(of: "\"", with: "&quot;")
            .replacingOccurrences(of: "'", with: "&#39;")
    }
}

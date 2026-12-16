import SwiftUI
import AppKit
import UniformTypeIdentifiers

@main
struct CStateViewer: App {
    @StateObject private var live = LiveCaptureController()
    var body: some Scene {
        WindowGroup("C-State Analyzer — Capture Viewer") {
            ViewerWindow(live: live).frame(minWidth: 640, minHeight: 440)
        }
        .defaultSize(width: 860, height: 680)
        .commands {
            CommandGroup(replacing: .appInfo) {
                Button("About C-State Analyzer") {
                    let description = "C-State Analyzer is a macOS diagnostic utility designed to help identify the hardware, driver, and workload activity associated with poor CPU package idle behavior and elevated power consumption. It combines C-state residency, package power, CPU activity, PCIe interrupt activity, graphics, storage, USB, Wi-Fi, battery, and platform observations into a single capture that can be reviewed visually or compared against a reference run. The goal is not to guess at a cause, but to make relationships between subsystem activity, deep idle residency, and power behavior easier to see and investigate. C-State Analyzer is developed by BringBackPhysicalMedia / Maddog860."
                    let credits = NSMutableAttributedString(string: description)
                    let paragraph = NSMutableParagraphStyle()
                    paragraph.alignment = .center
                    credits.addAttributes([
                        .font: NSFont.systemFont(ofSize: NSFont.systemFontSize),
                        .paragraphStyle: paragraph
                    ], range: NSRange(location: 0, length: credits.length))
                    let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "unknown"
                    let build = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "?"
                    NSApp.orderFrontStandardAboutPanel(options: [
                        .applicationName: "C-State Analyzer",
                        .applicationVersion: version,
                        .version: "Build \(build)",
                        .credits: credits
                    ])
                }
            }
        }
    }
}

// App-wide busy state prevents simultaneous GUI captures in multiple windows.
final class LiveCaptureController: ObservableObject {
    @Published private(set) var activeMode: LiveCaptureMode?
    @Published private(set) var collectingBattery = false
    var busy: Bool { activeMode != nil || collectingBattery }
    var status: String? { collectingBattery ? "Collecting independent battery snapshot…" : activeMode?.status }

    func startBattery(completion: @escaping (Result<BatteryReading, Error>) -> Void) {
        guard !busy else { return }
        guard let resources = Bundle.main.resourceURL else {
            completion(.failure(LiveCaptureError.missingEngine)); return
        }
        let engine = resources.appendingPathComponent("engine/gui_capture.py")
        collectingBattery = true
        DispatchQueue.global(qos: .userInitiated).async {
            let result = Result { try LiveCapture.battery(engine: engine) }
            DispatchQueue.main.async {
                self.collectingBattery = false
                completion(result)
            }
        }
    }

    func start(mode: LiveCaptureMode, completion: @escaping (Result<Capture, Error>) -> Void) {
        guard !busy else { return }
        guard let resources = Bundle.main.resourceURL else {
            completion(.failure(LiveCaptureError.missingEngine)); return
        }
        let engine = resources.appendingPathComponent("engine/gui_capture.py")
        activeMode = mode
        DispatchQueue.global(qos: .userInitiated).async {
            let result = Result { try LiveCapture.run(engine: engine, mode: mode) }
            DispatchQueue.main.async {
                self.activeMode = nil
                completion(result)
            }
        }
    }
}

struct ViewerWindow: View {
    @ObservedObject var live: LiveCaptureController
    @State private var data: Capture?
    @State private var errorMessage: String?
    @State private var filename = ""
    @State private var reference: Capture?
    @State private var referenceName = ""
    @State private var isLiveCapture = false
    @State private var batteryUpdate = 0
    @State private var standaloneBattery: Battery?
    @State private var standaloneBatteryUpdate = 0
    @State private var saveMessage: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                VStack(alignment: .leading, spacing: 3) {
                    Text("C-State Analyzer").font(.title2.bold())
                    Text("Capture Viewer \(Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "unknown") · Build \(Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "?")").font(.caption).foregroundStyle(.secondary)
                }
                Spacer()
                Button("Open Capture…", action: openCapture).keyboardShortcut("o", modifiers: .command).disabled(live.busy)
                Button(reference == nil ? "Compare…" : "Replace Reference…") { chooseCapture(asReference: true) }
                    .disabled(live.busy || data == nil)
                if reference != nil {
                    Button("Clear Reference") { reference = nil; referenceName = "" }.disabled(live.busy)
                }
            }.padding(18)
            Divider()
            VStack(alignment: .leading, spacing: 5) {
                HStack(spacing: 12) {
                    Button("Run Standard Capture") { runCapture(.standard) }.disabled(live.busy)
                    Button("Run Advanced Diagnostics") { runCapture(.advanced) }.disabled(live.busy)
                    Button("Battery Information", action: runBattery)
                        .disabled(live.busy)
                        .help("Collect local battery information without running a capture. Imported captures are unchanged.")
                    Spacer()
                }
                HStack {
                    Text(live.status ?? saveMessage ?? "Standard: 30 seconds · Advanced: 60 seconds + snapshots · Battery: on demand")
                        .font(.caption).foregroundStyle(.secondary)
                    Spacer()
                    Button("Save Diagnostic Report…", action: saveDiagnosticReport)
                        .disabled(live.busy || data == nil)
                        .help("Save a self-contained HTML report with all diagnostic sections expanded. If a reference is loaded, the comparison is included.")
                    Button("Save JSON…", action: saveCapture)
                        .keyboardShortcut("s", modifiers: .command)
                        .disabled(live.busy || data == nil)
                        .help("Save the current capture, including an attached battery snapshot. Existing files are never replaced.")
                }
            }.padding(10)
            Divider()
            if let errorMessage = errorMessage {
                HStack(alignment: .top) {
                    Image(systemName: "exclamationmark.triangle")
                    Text(errorMessage).textSelection(.enabled)
                    Spacer()
                    Button("Dismiss") { self.errorMessage = nil }
                }.padding(12)
                Divider()
            }
            if data != nil || standaloneBattery != nil {
                ScrollViewReader { proxy in
                ScrollView {
                    VStack(alignment: .leading, spacing: 18) {
                        if let battery = standaloneBattery {
                            SectionBox(title: "Local battery information", initiallyOpen: true) {
                                BatteryDetails(battery: battery, context: ["Standalone reading from this computer. Not attached to any capture."])
                            }.id(standaloneBatteryUpdate).id("local-battery")
                        }
                        if let capture = data {
                            if let reference = reference {
                                if SavedCaptureIdentity.matches(capture.sourceJSON, reference.sourceJSON) {
                                    Notes(lines: ["Current and retained reference are the same saved JSON. Comparison hidden; select a different capture to compare."])
                                } else {
                                    ComparisonView(primary: capture, primaryName: filename, reference: reference, referenceName: referenceName)
                                        .id(referenceName + reference.capture.start_utc)
                                }
                            }
                            CaptureView(data: capture, filename: filename, batteryUpdate: batteryUpdate)
                                .id(filename + capture.capture.start_utc)
                        }
                    }
                        .padding(20)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                .onChange(of: batteryUpdate) { _ in proxy.scrollTo("battery-snapshot", anchor: .top) }
                .onChange(of: standaloneBatteryUpdate) { _ in proxy.scrollTo("local-battery", anchor: .top) }
                }
            } else {
                VStack(spacing: 14) {
                    Image(systemName: "doc.text.magnifyingglass").font(.system(size: 40)).foregroundStyle(.secondary)
                    Text("Open a saved diagnostic capture").font(.title2)
                    Text("Open a JSON file, run a capture or view local battery information above.")
                        .multilineTextAlignment(.center).foregroundStyle(.secondary)
                    Button("Open Capture…", action: openCapture).disabled(live.busy)
                }.frame(maxWidth: .infinity, maxHeight: .infinity).padding()
            }
            Divider()
            Text("On-demand capture · No background monitoring · Missing values shown as n/a")
                .font(.caption).foregroundStyle(.secondary).padding(10)
        }
    }
    private func runCapture(_ mode: LiveCaptureMode) {
        errorMessage = nil
        live.start(mode: mode) { result in
            switch result {
            case .success(let capture):
                data = capture
                isLiveCapture = true
                saveMessage = nil
                standaloneBattery = nil
                filename = "Live \(mode.rawValue) capture"
                errorMessage = nil
            case .failure(let error):
                errorMessage = "\(error.localizedDescription) Previous capture retained."
            }
        }
    }
    private func runBattery() {
        guard !live.busy else { return }
        let current = isLiveCapture ? data : nil
        errorMessage = nil
        live.startBattery { result in
            switch result {
            case .success(let reading):
                if let current = current {
                    do {
                        data = try current.attachingBattery(reading)
                        standaloneBattery = nil
                        saveMessage = nil
                        batteryUpdate += 1
                    } catch {
                        errorMessage = "Could not attach battery snapshot: \(error.localizedDescription) Previous capture retained."
                    }
                } else {
                    standaloneBattery = reading.battery
                    // Do not reset the imported capture's disclosure state.
                    standaloneBatteryUpdate += 1
                }
            case .failure(let error):
                errorMessage = "\(error.localizedDescription) Previous capture and battery snapshot retained."
            }
        }
    }
    private func saveDiagnosticReport() {
        guard !live.busy, let capture = data else { return }
        let panel = NSSavePanel()
        panel.allowedContentTypes = [UTType.html]
        panel.canCreateDirectories = true
        panel.message = "Save a self-contained HTML diagnostic report. All sections are expanded; a loaded reference comparison is included. Existing files will not be replaced."
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(secondsFromGMT: 0)
        formatter.dateFormat = "yyyyMMdd'T'HHmmss_SSS'Z'"
        panel.nameFieldStringValue = "cstate_diagnostic_report_\(formatter.string(from: Date())).html"
        guard panel.runModal() == .OK, let url = panel.url else { return }
        do {
            try DiagnosticReport.saveHTML(current: capture, currentName: filename, reference: reference, referenceName: referenceName, to: url)
            saveMessage = "Saved \(url.lastPathComponent)"
            errorMessage = nil
        } catch {
            errorMessage = "Could not save diagnostic report: \(error.localizedDescription) Current capture retained."
        }
    }

    private func saveCapture() {
        guard !live.busy, let capture = data else { return }
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.json]
        panel.canCreateDirectories = true
        panel.message = "Save the current capture as a new JSON file. Existing files will not be replaced."
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(secondsFromGMT: 0)
        formatter.dateFormat = "yyyyMMdd'T'HHmmss_SSS'Z'"
        panel.nameFieldStringValue = "cstate_data_\(formatter.string(from: Date())).json"
        guard panel.runModal() == .OK, let url = panel.url else { return }
        do {
            try CaptureExport.save(capture, to: url)
            saveMessage = "Saved \(url.lastPathComponent)"
            errorMessage = nil
        } catch {
            errorMessage = "Could not save JSON: \(error.localizedDescription) Current capture retained."
        }
    }
    private func openCapture() { chooseCapture(asReference: false) }

    private func chooseCapture(asReference: Bool) {
        guard !live.busy else { return }
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = false
        panel.message = asReference ? "Choose a reference JSON capture for comparison." : "Choose a C-State Analyzer JSON capture."
        guard panel.runModal() == .OK, let url = panel.url else { return }
        let slot = asReference ? "Reference" : "Current capture"
        do {
            // Explicit import only. Export creates a new file, never replacing an input.
            let limit = CaptureExport.limit
            let handle = try FileHandle(forReadingFrom: url)
            defer { try? handle.close() }
            let bytes = try handle.read(upToCount: limit + 1) ?? Data()
            guard bytes.count <= limit else {
                errorMessage = "\(slot) exceeds the viewer's 8 MiB import limit. Previous selection retained."
                return
            }
            let decoded = try Capture.load(bytes)
            if asReference {
                guard !SavedCaptureIdentity.matches(data?.sourceJSON, bytes) else {
                    errorMessage = "Selected JSON is already the current capture. Previous reference retained (if any)."
                    return
                }
                reference = decoded
                referenceName = url.lastPathComponent
            } else {
                data = decoded
                isLiveCapture = false
                saveMessage = nil
                standaloneBattery = nil
                filename = url.lastPathComponent
            }
            errorMessage = nil
        } catch {
            errorMessage = "Could not open \(slot.lowercased()): \(error.localizedDescription). Previous selection retained."
        }
    }
}

struct CaptureView: View {
    let data: Capture
    let filename: String
    let batteryUpdate: Int
    let states = ["c2", "c3", "c6", "c7", "c8", "c9", "c10"]
    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            VStack(alignment: .leading, spacing: 5) {
                Text(data.host.cpu_model ?? "CPU unavailable").font(.headline)
                Text("macOS \(data.host.os_version ?? "n/a") (\(data.host.os_build ?? "n/a")) · \(data.host.physical_cores.map { String($0) } ?? "n/a") cores / \(data.host.logical_cpus.map { String($0) } ?? "n/a") logical CPUs")
                Text("\(data.capture.mode.capitalized) capture · Analyzer \(data.analyzer_version) · Schema \(data.schema_version)")
                Text("\(data.capture.start_utc) — \(data.capture.end_utc)").font(.caption)
                Text(filename).font(.caption)
            }.foregroundStyle(.secondary).textSelection(.enabled)
            HStack(alignment: .top, spacing: 14) {
                metric("Estimated package power", formatted(data.summary.mean_package_power_w, unit: " W"), data.summary.package_power_mean_method)
                metric("CPU activity", formatted(data.summary.cpu_activity_percent, unit: "%"), "Logical CPU capacity")
                metric("Sampling intervals", String(data.intervals.count), "\(data.intervals.filter { $0.duplicate }.count) marked duplicate")
            }
            GroupBox {
                VStack(alignment: .leading, spacing: 7) {
                    Text(data.summary.diagnostic_status).font(.headline).textSelection(.enabled)
                    Notes(lines: data.summary.notes)
                }.frame(maxWidth: .infinity, alignment: .leading).padding(4)
            } label: { Text("Diagnostic status") }
            Group {
                SectionBox(title: "Diagnostic signature library", initiallyOpen: true) {
                    SignatureLibraryView(library: data.signature_library)
                }
                IntervalGraphs(capture: data)
                SectionBox(title: "Per-interval measurements", initiallyOpen: true) {
                    ScrollView(.horizontal) {
                        VStack(alignment: .leading, spacing: 6) {
                            intervalRow(["#", "Seconds", "CPU %", "CPU ms/s", "Core C7 %", "C7 LB %"] + states.map { $0.uppercased() + " %" } + ["Power W", "Status"], header: true)
                            Divider()
                            ForEach(data.intervals) { item in
                                intervalRow([String(item.index), formatted(item.seconds), formatted(item.cpu_activity_percent), formatted(item.cpu_ms_per_s), formatted(item.mean_core_c7_percent), formatted(item.core_c7_overlap_lower_bound_percent)] + states.map { formatted(item.package($0)) } + [formatted(item.package_power_w), item.duplicate ? "Duplicate / excluded" : item.cpu_screen ?? "n/a"])
                            }
                        }.fixedSize(horizontal: true, vertical: false)
                    }
                    Notes(lines: ["Core C7 LB is a mathematical lower bound, not measured synchronization or uninterrupted idle duration.", "Package C-state columns are distinct from core C-states. n/a is not zero."])
                }
            }
            SectionBox(title: "Workload") {
                if let w = data.workload {
                    Text("\(w.usable_intervals) usable intervals · \(w.eligible_group_intervals) eligible group intervals").font(.caption)
                    ForEach(workloadKeys, id: \.key) { entry in
                        if let mean = w.means[entry.key] {
                            meanRow(entry.label, mean, unit: entry.unit)
                        }
                    }
                    Divider()
                    Text("Task categories — means when listed").font(.headline)
                    ForEach(w.group_means_when_listed.keys.sorted { (w.group_means_when_listed[$0]?.value ?? -1) > (w.group_means_when_listed[$1]?.value ?? -1) }, id: \.self) { key in
                        if let mean = w.group_means_when_listed[key] { meanRow(key, mean, unit: " ms/s") }
                    }
                    Notes(lines: w.notes)
                } else { unavailable }
            }
            SectionBox(title: "Graphics") {
                if let g = data.graphics {
                    ForEach(Array(g.intervals.enumerated()), id: \.offset) { entry in
                        let s = entry.element
                        valueRow("Interval \(s.index)", "Active \(formatted(s.gpu_active_percent, unit: "%")) · DC6 \(formatted(s.gpu_dc6_percent, unit: "%"))")
                    }
                    Notes(lines: g.notes)
                } else { unavailable }
            }
            SectionBox(title: "PCIe interrupts", initiallyOpen: true) {
                if let irq = data.interrupts {
                    PCIeInterruptActivityGraph(capture: data)
                    Divider()
                    Text(irq.mapping_status ?? "Mapping unavailable").font(.caption)
                    if irq.series.isEmpty { Text("No mapped observations available.").foregroundStyle(.secondary) }
                    ForEach(Array(irq.series.enumerated()), id: \.offset) { entry in
                        let series = entry.element
                        VStack(alignment: .leading, spacing: 3) {
                            meanRow(series.label + " (vector \(series.vector))", series.mean_when_listed, unit: "/s")
                            Text("Max interval-average: \(formatted(series.max_interval_average_per_s, unit: "/s"))").font(.caption).foregroundStyle(.secondary)
                        }
                    }
                    Notes(lines: irq.notes)
                } else { unavailable }
            }
            Group {
                SectionBox(title: "Platform observations") {
                if let p = data.platform, p.requested {
                    Notes(lines: p.notes)
                    Text("XCPM").font(.headline)
                    strings(p.xcpm)
                    Text("Latency properties").font(.headline)
                    if let props = p.latency_properties, !props.isEmpty {
                        ForEach(props.keys.sorted(), id: \.self) { key in
                            valueRow(key, props[key]?.joined(separator: ", ") ?? "n/a")
                        }
                    } else { unavailable }
                    Text("Driver-defined power states").font(.headline)
                    if let power = p.driver_power_states, power.recognized_table {
                        ForEach(Array(power.rows.enumerated()), id: \.offset) { entry in
                            let r = entry.element
                            valueRow(r.driver, "\(r.current)/\(r.maximum) · \(r.listed_rows) rows")
                        }
                        valueRow("Other / invalid rows", "\(power.other_rows) / \(power.invalid_rows)")
                    } else { unavailable }
                    Text("PMC observations").font(.headline)
                    if let pmc = p.pmc, !pmc.isEmpty {
                        ForEach(pmc.keys.sorted(), id: \.self) { key in
                            Text(key).font(.subheadline.bold())
                            strings(pmc[key] ?? nil)
                        }
                    } else { unavailable }
                    Group {
                        Text("Broadcom Wi-Fi").font(.headline)
                        if let wifi = p.broadcom_wifi {
                            valueRow("PCI ID", wifi.pci_id ?? "n/a")
                            valueRow("Driver", wifi.driver ?? "n/a")
                            valueRow("Driver power state", "\(wifi.current_power_state ?? "n/a")/\(wifi.max_power_state ?? "n/a")")
                            valueRow("CapabilityFlags", wifi.capability_flags ?? "n/a")
                            valueRow("True power-off capable", wifi.true_power_off.map { $0 ? "Yes" : "No" } ?? "n/a")
                            valueRow("Direct device watts", "Unavailable from current sampler")
                        } else {
                            Text("Not detected or unavailable in this post-capture snapshot.").foregroundStyle(.secondary)
                        }
                        Text("Selected loaded drivers").font(.headline)
                        if let drivers = p.selected_loaded_drivers, !drivers.isEmpty {
                            ForEach(drivers.keys.sorted(), id: \.self) { key in
                                valueRow(key, drivers[key] ?? "n/a")
                            }
                        } else {
                            unavailable
                        }
                    }
                    } else { Text("Not collected or unavailable in this capture.").foregroundStyle(.secondary) }
                }
                SectionBox(title: "Battery snapshot", initiallyOpen: data.battery != nil) {
                    if let b = data.battery {
                        BatteryDetails(battery: b, context: ["Power source during capture: not established.", EvidenceComparison.batterySnapshotText(data), "Not synchronized to the sampling intervals."])
                    } else { Text("No battery snapshot attached. Use Battery Information after a live GUI capture to attach a snapshot. Local readings do not modify imported captures.").foregroundStyle(.secondary) }
                }.id(batteryUpdate).id("battery-snapshot")
            }
        }
    }
    private var unavailable: some View { Text("Unavailable in this capture.").foregroundStyle(.secondary) }
    private func metric(_ title: String, _ value: String, _ note: String) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).font(.caption).foregroundStyle(.secondary)
            Text(value).font(.system(.title2, design: .monospaced).weight(.semibold)).textSelection(.enabled)
            Text(note).font(.caption).foregroundStyle(.secondary)
        }.padding(12).frame(maxWidth: .infinity, alignment: .leading)
            .background(Color(nsColor: .controlBackgroundColor), in: RoundedRectangle(cornerRadius: 8))
    }
    private func intervalRow(_ cells: [String], header: Bool = false) -> some View {
        HStack(spacing: 8) {
            ForEach(cells.indices, id: \.self) { i in
                Text(cells[i]).font(.system(.caption, design: .monospaced).weight(header ? .semibold : .regular))
                    .frame(width: i == 0 ? 28 : i == cells.count - 1 ? 155 : 72, alignment: i == cells.count - 1 ? .leading : .trailing)
            }
        }.textSelection(.enabled)
    }
    private func meanRow(_ name: String, _ mean: Mean, unit: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            valueRow(name, formatted(mean.value, unit: unit))
            Text("\(mean.interval_count) intervals · \(mean.method)").font(.caption2).foregroundStyle(.secondary)
        }
    }
    @ViewBuilder private func strings(_ values: [String: String]?) -> some View {
        if let values = values, !values.isEmpty {
            ForEach(values.keys.sorted(), id: \.self) { key in valueRow(key, values[key] ?? "n/a") }
        } else { unavailable }
    }
    private struct WorkloadKey { let key, label, unit: String }
    private var workloadKeys: [WorkloadKey] {
        [WorkloadKey(key: "all_tasks_cpu_ms_per_s", label: "All tasks CPU", unit: " ms/s"),
         WorkloadKey(key: "interrupt_wakeups_per_s", label: "Attributed interrupt wakeups", unit: "/s"),
         WorkloadKey(key: "package_idle_wakeups_per_s", label: "Attributed package-idle wakeups", unit: "/s"),
         WorkloadKey(key: "kernel_cpu_ms_per_s", label: "Kernel CPU", unit: " ms/s"),
         WorkloadKey(key: "other_task_cpu_ms_per_s", label: "Remaining task CPU", unit: " ms/s"),
         WorkloadKey(key: "kernel_package_idle_wakeups_per_s", label: "Attributed kernel package-idle wakeups", unit: "/s")]
    }
}

// Shared rendering for attached and standalone observations.
struct BatteryDetails: View {
    let battery: Battery
    let context: [String]
    var body: some View {
        let b = battery
        VStack(alignment: .leading, spacing: 9) {
            Text("Independent snapshot · \(b.start_utc) — \(b.end_utc)").font(.caption)
            Notes(lines: context)
            Group {
                valueRow("External power connected", yesNo(b.external_power_connected))
                valueRow("Charging", yesNo(b.charging))
                valueRow("Voltage", formatted(b.voltage_v, unit: " V", digits: 3))
                valueRow("Instantaneous current (reported)", formatted(b.instantaneous_current_ma, unit: " mA", digits: 0))
                valueRow("Average current (reported)", formatted(b.average_current_ma, unit: " mA", digits: 0))
                valueRow("Instantaneous discharge", formatted(b.instantaneous_discharge_w, unit: " W"))
            }
            Group {
                valueRow("Average discharge", formatted(b.average_discharge_w, unit: " W"))
                valueRow("Condition", b.condition ?? "n/a")
                valueRow("Cycle count", b.cycle_count.map { String($0) } ?? "n/a")
                valueRow("Maximum capacity", formatted(b.maximum_capacity_percent, unit: "%"))
                if let error = b.telemetry_error { Text(error) }
                if let error = b.health_error { Text(error) }
                Notes(lines: ["Current is as reported by the battery gauge. Whole-system draw is unavailable on external power from these fields.", "Battery condition alone does not establish a package idle restriction."])
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
    }
    private func yesNo(_ value: Bool?) -> String { value.map { $0 ? "Yes" : "No" } ?? "n/a" }
}

private func valueRow(_ name: String, _ value: String) -> some View {
    HStack(alignment: .top) {
        Text(name).frame(maxWidth: .infinity, alignment: .leading)
        Text(value).monospacedDigit().multilineTextAlignment(.trailing).textSelection(.enabled)
    }.font(.callout)
}

struct Notes: View {
    let lines: [String]
    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            ForEach(lines.indices, id: \.self) { i in
                Text(lines[i]).font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
    }
}
struct SectionBox<Content: View>: View {
    let title: String
    @State private var expanded: Bool
    let content: () -> Content
    init(title: String, initiallyOpen: Bool = false, @ViewBuilder content: @escaping () -> Content) {
        self.title = title
        self._expanded = State(initialValue: initiallyOpen)
        self.content = content
    }
    var body: some View {
        GroupBox {
            DisclosureGroup(isExpanded: $expanded) {
                VStack(alignment: .leading, spacing: 9, content: content)
                    .frame(maxWidth: .infinity, alignment: .leading).padding(.top, 10)
            } label: { Text(title).font(.headline) }
            .padding(4)
        }
    }
}

// Display engine-supplied matches without reclassifying imported captures.
struct SignatureLibraryView: View {
    let library: SignatureLibrary?
    var body: some View {
        if let library = library {
            Text("Library r\(library.revision) · \(library.quiet_intervals)/\(library.valid_intervals) quiet intervals").font(.caption).foregroundStyle(.secondary)
            if library.matches.isEmpty {
                Text("No library match established; this does not rule out a problem.")
            }
            ForEach(Array(library.matches.enumerated()), id: \.offset) { _, match in
                VStack(alignment: .leading, spacing: 4) {
                    Text(match.title).font(.callout.bold())
                    Text("\(match.kind) · \(match.rule_id)").font(.caption)
                    Text("Intervals: " + match.intervals.map { String($0) }.joined(separator: ", ")).font(.caption).foregroundStyle(.secondary)
                    Text(match.evidence).font(.callout).textSelection(.enabled)
                    Text(match.next_step).font(.caption).textSelection(.enabled)
                }.frame(maxWidth: .infinity, alignment: .leading)
            }
            Notes(lines: ["Recorded engine findings, not confirmed causes or a new diagnostic status."])
        } else {
            Text("Signature library was not recorded in this capture. Older captures remain readable.").foregroundStyle(.secondary)
        }
    }
}

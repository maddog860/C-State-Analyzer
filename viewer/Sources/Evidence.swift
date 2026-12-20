import Foundation

// Compare recorded evidence only. No diagnosis, hardware identity inference or IRQ summation.
struct EvidenceComparison {
    let a: Capture
    let b: Capture

    var contextNotes: [String] {
        var notes: [String] = []
        func compare(_ label: String, _ left: String?, _ right: String?) {
            if let left = left, let right = right {
                if left != right { notes.append("\(label) differs: A \(left); B \(right).") }
            } else { notes.append("\(label) unavailable for at least one capture.") }
        }
        compare("macOS version", a.host.os_version, b.host.os_version)
        compare("OS build", a.host.os_build, b.host.os_build)
        compare("CPU model", a.host.cpu_model, b.host.cpu_model)
        compare("Physical cores", a.host.physical_cores.map(String.init), b.host.physical_cores.map(String.init))
        compare("Logical CPUs", a.host.logical_cpus.map(String.init), b.host.logical_cpus.map(String.init))
        compare("Capture mode", a.capture.mode, b.capture.mode)
        notes.append("Power source during capture: not established for A or B; battery snapshots are separate observations.")
        notes.append("A · " + Self.batterySnapshotText(a))
        notes.append("B · " + Self.batterySnapshotText(b))
        return notes
    }

    // Schema 1 battery readings are independent snapshots, not capture-wide evidence.
    static func batterySnapshotText(_ capture: Capture) -> String {
        guard let battery = capture.battery else { return "Battery snapshot: not attached." }
        let power: String
        if battery.telemetry_error != nil {
            power = "power source unavailable (telemetry error)"
        } else {
            let external = battery.external_power_connected.map { $0 ? "external power connected" : "external power not connected" } ?? "external power unknown"
            let charging = battery.charging.map { $0 ? "charging" : "not charging" } ?? "charging unknown"
            power = external + ", " + charging
        }
        let parser = ISO8601DateFormatter()
        func date(_ text: String) -> Date? {
            parser.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
            if let value = parser.date(from: text) { return value }
            parser.formatOptions = [.withInternetDateTime]
            return parser.date(from: text)
        }
        var timing = "snapshot timing relative to capture not established"
        if let captureStart = date(capture.capture.start_utc), let captureEnd = date(capture.capture.end_utc),
           let snapshotStart = date(battery.start_utc), let snapshotEnd = date(battery.end_utc),
           captureEnd >= captureStart, snapshotEnd >= snapshotStart {
            let offset = snapshotStart.timeIntervalSince(captureEnd)
            if offset >= 0 {
                timing = "started " + String(format: "%.0f", offset) + " s after capture ended"
            } else if snapshotEnd < captureStart {
                timing = "snapshot precedes capture"
            } else {
                timing = "snapshot overlaps capture time; not capture-wide evidence"
            }
        }
        return "Battery snapshot: " + power + "; " + timing + "."
    }

    struct Row: Identifiable {
        let title: String
        let left: ComparisonMetric
        let right: ComparisonMetric
        var id: String { title }
    }

    private static let workloadFields = [
        ("all_tasks_cpu_ms_per_s", "All tasks CPU", " ms/s"),
        ("kernel_cpu_ms_per_s", "Kernel CPU", " ms/s"),
        ("other_task_cpu_ms_per_s", "Other task CPU", " ms/s"),
        ("interrupt_wakeups_per_s", "Attributed interrupt wakeups", "/s"),
        ("package_idle_wakeups_per_s", "Attributed package-idle wakeups", "/s")
    ]

    private func metric(_ title: String, _ unit: String, _ mean: Mean?, _ unavailable: String) -> ComparisonMetric {
        guard let mean = mean else { return ComparisonMetric(title: title, unit: unit, value: nil, detail: unavailable) }
        return ComparisonMetric(title: title, unit: unit, value: mean.value,
                                detail: "Engine · \(mean.interval_count) intervals · \(mean.method)")
    }

    var workloadRows: [Row] {
        Self.workloadFields.map { key, title, unit in
            Row(title: title,
                left: metric(title, unit, a.workload?.means[key], "No exported observation"),
                right: metric(title, unit, b.workload?.means[key], "No exported observation"))
        }
    }

    static func knownWiFiSeries(_ capture: Capture) -> [Interrupts.Series] {
        guard capture.interrupts?.requested == true else { return [] }
        return capture.interrupts?.series.filter { $0.label.hasSuffix(" Wi-Fi") } ?? []
    }

    struct InterruptGraphRole: Identifiable {
        let id: String
        let title: String
        let series: Interrupts.Series?
        let status: String
    }

    // Presentation-only controller roles for the PCIe activity graph. A role is
    // plotted only when it resolves to one unique exported vector; generic
    // labels are never silently summed across multiple controllers.
    static func interruptGraphRoles(_ capture: Capture) -> [InterruptGraphRole] {
        let definitions: [(String, String, (Interrupts.Series) -> Bool)] = [
            ("wifi", "Wi-Fi", { $0.label.hasSuffix(" Wi-Fi") }),
            ("graphics", "Graphics", { $0.label == "Graphics controller" }),
            ("nvme", "NVMe", { $0.label == "Non-volatile memory controller" }),
            ("usb", "USB", { $0.label == "USB controller" })
        ]
        guard let irq = capture.interrupts else {
            return definitions.map { InterruptGraphRole(id: $0.0, title: $0.1, series: nil, status: "Unavailable") }
        }
        guard irq.requested else {
            return definitions.map { InterruptGraphRole(id: $0.0, title: $0.1, series: nil, status: "Not collected") }
        }
        return definitions.map { id, title, predicate in
            let matches = irq.series.filter(predicate)
            guard matches.count == 1, let match = matches.first,
                  irq.series.filter({ $0.vector == match.vector }).count == 1 else {
                return InterruptGraphRole(id: id, title: title, series: nil,
                    status: matches.isEmpty ? "Not mapped" : "Ambiguous; not combined")
            }
            let reconciled = (match.intervals ?? []).filter {
                $0.provenance == "summary_reconciled_zero" && $0.irq_per_s == 0
            }.map { "#\($0.index)" }.joined(separator: ", ")
            let detail = reconciled.isEmpty ? match.label : "Summary zeros: " + reconciled
            return InterruptGraphRole(id: id, title: title, series: match, status: detail)
        }
    }

    private func knownWiFiMetric(_ capture: Capture) -> ComparisonMetric {
        guard let irq = capture.interrupts else { return metric("Known Wi-Fi controller", "/s", nil, "Collection status unknown") }
        guard irq.requested else { return metric("Known Wi-Fi controller", "/s", nil, "Not collected") }
        let matches = Self.knownWiFiSeries(capture)
        guard matches.count == 1, let match = matches.first,
              irq.series.filter({ $0.vector == match.vector }).count == 1 else {
            return metric("Known Wi-Fi controller", "/s", nil, matches.isEmpty ? "No known Wi-Fi mapping" : "Ambiguous Wi-Fi mapping; not combined")
        }
        let base = metric("Known Wi-Fi controller", "/s", match.mean_when_listed, "No exported observation")
        return ComparisonMetric(title: base.title, unit: base.unit, value: base.value,
                                detail: match.label + " · " + base.detail)
    }

    private func interruptMetric(_ capture: Capture, label: String) -> ComparisonMetric {
        guard let irq = capture.interrupts else { return metric(label, "/s", nil, "Collection status unknown") }
        guard irq.requested else { return metric(label, "/s", nil, "Not collected") }
        let matches = irq.series.filter { $0.label == label }
        guard matches.count == 1, let match = matches.first,
              irq.series.filter({ $0.vector == match.vector }).count == 1 else {
            return metric(label, "/s", nil, matches.isEmpty ? "No mapped observation" : "Ambiguous mapping; not combined")
        }
        return metric(label, "/s", match.mean_when_listed, "No exported observation")
    }

    var interruptRows: [Row] {
        let left = a.interrupts?.requested == true ? a.interrupts?.series ?? [] : []
        let right = b.interrupts?.requested == true ? b.interrupts?.series ?? [] : []
        let leftWiFi = Self.knownWiFiSeries(a)
        let rightWiFi = Self.knownWiFiSeries(b)
        let wifiLabels = Set((leftWiFi + rightWiFi).map(\.label))
        let labels = Set(left.map(\.label) + right.map(\.label)).subtracting(wifiLabels).sorted()
        var rows: [Row] = []
        if !leftWiFi.isEmpty || !rightWiFi.isEmpty {
            rows.append(Row(title: "Known Wi-Fi controller", left: knownWiFiMetric(a), right: knownWiFiMetric(b)))
        }
        rows += labels.map { label in
            Row(title: label, left: interruptMetric(a, label: label), right: interruptMetric(b, label: label))
        }
        return rows
    }

    static func platformText(_ capture: Capture, key: String) -> String {
        guard let platform = capture.platform else { return "Collection status unknown" }
        guard platform.requested else { return "Not collected" }
        return platform.xcpm?[key] ?? "n/a"
    }
}

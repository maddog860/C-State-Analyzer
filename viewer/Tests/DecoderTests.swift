import Foundation

// Foundation's two JSON number parsers can differ by a few ULPs.
// A real 0.7.7 export demonstrated a five-ULP difference on Linux.
private func sameNumber(_ a: Double?, _ b: Double?) -> Bool {
    switch (a, b) {
    case (nil, nil): return true
    case (.some(let x), .some(let y)):
        return x == y || abs(x-y) <= 8 * max(x.ulp, y.ulp)
    default: return false
    }
}

@main
struct DecoderTests {
    private static func libraryChecks(_ root: [String: Any], _ model: Capture) throws {
        if root["signature_library"] == nil { precondition(model.signature_library == nil) }
        var changed = root
        let match: [String: Any] = ["rule_id": "idle.deep-observed", "kind": "Healthy observation",
            "title": "Repeatable deep package idle", "intervals": [1,2],
            "evidence": "Two quiet observations", "next_step": "Retain as a reference"]
        changed["signature_library"] = ["revision": 1, "quiet_intervals": 2, "valid_intervals": 3, "matches": [match]] as [String: Any]
        let decoded = try Capture.load(JSONSerialization.data(withJSONObject: changed))
        precondition(decoded.signature_library?.revision == 1)
        precondition(decoded.signature_library?.quiet_intervals == 2)
        precondition(decoded.signature_library?.valid_intervals == 3)
        precondition(decoded.signature_library?.matches.first?.rule_id == "idle.deep-observed")
        precondition(decoded.signature_library?.matches.first?.intervals == [1,2])
        precondition(decoded.signature_library?.matches.first?.evidence == "Two quiet observations")
        precondition(decoded.summary.diagnostic_status == model.summary.diagnostic_status)
        changed["signature_library"] = ["revision": 1, "quiet_intervals": 0, "valid_intervals": 3, "matches": []] as [String: Any]
        let unmatched = try Capture.load(JSONSerialization.data(withJSONObject: changed))
        precondition(unmatched.signature_library?.matches.isEmpty == true)
        changed["signature_library"] = ["revision": "one", "quiet_intervals": 0, "valid_intervals": 3, "matches": []] as [String: Any]
        do { _ = try Capture.load(JSONSerialization.data(withJSONObject: changed)); fatalError("Accepted wrong library revision type") }
        catch is DecodingError {}
    }

    private static func evidenceChecks(_ root: [String: Any], _ model: Capture) throws {
        let original = EvidenceComparison(a: model, b: model)
        precondition(!original.contextNotes.contains { $0.contains(" differs:") })
        let workload = original.workloadRows.first { $0.title == "Kernel CPU" }!
        precondition(sameNumber(workload.left.value, model.workload?.means["kernel_cpu_ms_per_s"]?.value))
        precondition(sameNumber(workload.right.value, workload.left.value))
        func load(_ root: [String: Any]) throws -> Capture {
            try Capture.load(JSONSerialization.data(withJSONObject: root))
        }
        var left = root
        var right = root
        var host = root["host"] as! [String: Any]
        host["os_version"] = "left-test"
        left["host"] = host
        host["os_version"] = "right-test"
        right["host"] = host
        func series(_ label: String, _ vector: Int, _ value: Double) -> [String: Any] {
            ["label": label, "vector": vector,
             "intervals": [["index": 1, "irq_per_s": value], ["index": 2, "irq_per_s": NSNull()]],
             "mean_when_listed": ["value": value, "method": "time-weighted", "interval_count": 2],
             "max_interval_average_per_s": value]
        }
        func interrupts(_ rows: [[String: Any]], requested: Bool = true) -> [String: Any] {
            ["requested": requested, "valid_intervals": 2, "series": rows, "notes": []]
        }
        left["interrupts"] = interrupts([series("USB controller", 112, 0), series("Graphics controller", 116, 3), series("Non-volatile memory controller", 118, 1.5), series("Ambiguous", 120, 4), series("Ambiguous", 121, 9), series("Repeated vector", 130, 7), series("Other label", 130, 8), series("Broadcom BCM4360-family Wi-Fi", 140, 6)])
        right["interrupts"] = interrupts([series("USB controller", 200, 5), series("Other network controller", 116, 8), series("Intel AX210/AX1675-family Wi-Fi", 240, 2)])
        left["platform"] = ["requested": true, "capture_synchronized": false, "xcpm": ["maxbusdelay": "4294967295"],
                            "broadcom_wifi": ["pci_id": "14e4:43a0", "driver": "com.apple.driver.AirPort.BrcmNIC",
                                               "current_power_state": "2", "max_power_state": "2",
                                               "capability_flags": "61440", "true_power_off": true],
                            "notes": []] as [String: Any]
        right["platform"] = ["requested": false, "capture_synchronized": false, "notes": []] as [String: Any]
        left["workload"] = ["usable_intervals": 2, "eligible_group_intervals": 0, "means": ["kernel_cpu_ms_per_s": ["value": 0.0, "method": "time-weighted", "interval_count": 2]], "group_means_when_listed": [:], "notes": []] as [String: Any]
        right["workload"] = NSNull()
        let a = try load(left), b = try load(right)
        let evidence = EvidenceComparison(a: a, b: b)
        precondition(evidence.contextNotes.contains { $0.contains("macOS version differs: A left-test; B right-test.") })
        let rows = evidence.interruptRows
        let usb = rows.first { $0.title == "USB controller" }!
        precondition(usb.left.value == 0 && usb.right.value == 5)
        let graphics = rows.first { $0.title == "Graphics controller" }!
        precondition(graphics.left.value == 3 && graphics.right.value == nil && graphics.right.detail == "No mapped observation")
        let wifi = rows.first { $0.title == "Known Wi-Fi controller" }!
        precondition(wifi.left.value == 6 && wifi.right.value == 2)
        precondition(wifi.left.detail.contains("Broadcom BCM4360-family Wi-Fi"))
        precondition(wifi.right.detail.contains("Intel AX210/AX1675-family Wi-Fi"))
        precondition(EvidenceComparison.knownWiFiSeries(a).first?.intervals?.first?.irq_per_s == 6)
        let graphRoles = EvidenceComparison.interruptGraphRoles(a)
        precondition(graphRoles.map(\.id) == ["wifi", "graphics", "nvme", "usb"])
        precondition(graphRoles.first { $0.id == "wifi" }?.series?.label == "Broadcom BCM4360-family Wi-Fi")
        precondition(graphRoles.first { $0.id == "graphics" }?.series?.mean_when_listed.value == 3)
        precondition(graphRoles.first { $0.id == "nvme" }?.series?.mean_when_listed.value == 1.5)
        precondition(graphRoles.first { $0.id == "nvme" }?.series?.intervals?.last?.provenance == nil)
        var withSummary = left
        var nvme = series("Non-volatile memory controller", 118, 1.5)
        nvme["intervals"] = [["index": 1, "irq_per_s": 1.5] as [String: Any],
                             ["index": 2, "irq_per_s": 0.0, "provenance": "summary_reconciled_zero"] as [String: Any]]
        withSummary["interrupts"] = interrupts([nvme])
        let reconciled = try load(withSummary)
        let recoveredRole = EvidenceComparison.interruptGraphRoles(reconciled).first { $0.id == "nvme" }
        precondition(recoveredRole?.series?.intervals?.last?.irq_per_s == 0)
        precondition(recoveredRole?.status.contains("Summary zeros: #2") == true)
        precondition(graphRoles.first { $0.id == "usb" }?.series?.mean_when_listed.value == 0)
        precondition(EvidenceComparison.interruptGraphRoles(b).first { $0.id == "graphics" }?.status == "Not mapped")
        precondition(a.platform?.broadcom_wifi?.pci_id == "14e4:43a0")
        precondition(a.platform?.broadcom_wifi?.current_power_state == "2")
        for label in ["Ambiguous", "Repeated vector", "Other label"] {
            let row = rows.first { $0.title == label }!
            precondition(row.left.value == nil && row.left.detail == "Ambiguous mapping; not combined")
        }
        let kernel = evidence.workloadRows.first { $0.title == "Kernel CPU" }!
        precondition(kernel.left.value == 0 && kernel.right.value == nil && kernel.left.detail.contains("2 intervals"))
        precondition(EvidenceComparison.platformText(a, key: "maxbusdelay") == "4294967295")
        precondition(EvidenceComparison.platformText(a, key: "missing") == "n/a")
        precondition(EvidenceComparison.platformText(b, key: "maxbusdelay") == "Not collected")
        right["interrupts"] = interrupts([], requested: false)
        right["platform"] = NSNull()
        let notCollected = try load(right)
        precondition(EvidenceComparison(a: a, b: notCollected).interruptRows.first { $0.title == "USB controller" }?.right.detail == "Not collected")
        precondition(EvidenceComparison.platformText(notCollected, key: "maxbusdelay") == "Collection status unknown")
        right["interrupts"] = NSNull()
        let unknown = try load(right)
        precondition(EvidenceComparison(a: a, b: unknown).interruptRows.first { $0.title == "USB controller" }?.right.detail == "Collection status unknown")
        var ambiguousGraph = left
        ambiguousGraph["interrupts"] = interrupts([series("USB controller", 300, 2), series("USB controller", 301, 4)])
        let ambiguousCapture = try load(ambiguousGraph)
        let usbGraphRole = EvidenceComparison.interruptGraphRoles(ambiguousCapture).first { $0.id == "usb" }!
        precondition(usbGraphRole.series == nil && usbGraphRole.status == "Ambiguous; not combined")
    }

    private static func batteryEvidenceChecks(_ root: [String: Any]) throws {
        var changed = root
        changed["capture"] = ["start_utc": "2026-01-01T00:00:00+00:00", "end_utc": "2026-01-01T00:01:00+00:00", "mode": "advanced"]
        func load() throws -> Capture {
            try Capture.load(JSONSerialization.data(withJSONObject: changed))
        }
        changed["battery"] = NSNull()
        let missing = try load()
        precondition(EvidenceComparison.batterySnapshotText(missing) == "Battery snapshot: not attached.")
        var battery: [String: Any] = ["start_utc": "2026-01-01T00:01:18+00:00", "end_utc": "2026-01-01T00:01:18+00:00", "capture_synchronized": false, "external_power_connected": true, "charging": false]
        changed["battery"] = battery
        let ac = try load()
        let acText = "Battery snapshot: external power connected, not charging; started 18 s after capture ended."
        precondition(EvidenceComparison.batterySnapshotText(ac) == acText)
        let notes = EvidenceComparison(a: ac, b: missing).contextNotes
        precondition(notes.contains("A · " + acText))
        precondition(notes.contains("B · Battery snapshot: not attached."))
        precondition(notes.contains { $0.hasPrefix("Power source during capture: not established") })
        precondition(EvidenceComparison(a: ac, b: ac).contextNotes.contains("B · " + acText))
        battery["external_power_connected"] = false
        changed["battery"] = battery
        let unplugged = try load()
        precondition(EvidenceComparison.batterySnapshotText(unplugged).contains("external power not connected, not charging"))
        battery["external_power_connected"] = NSNull()
        battery["charging"] = NSNull()
        battery["start_utc"] = "unknown"
        changed["battery"] = battery
        let unknown = try load()
        precondition(EvidenceComparison.batterySnapshotText(unknown).contains("external power unknown, charging unknown; snapshot timing relative to capture not established"))
        battery["telemetry_error"] = "test error"
        battery["external_power_connected"] = true
        battery["start_utc"] = "2026-01-01T00:00:50.000Z"
        changed["battery"] = battery
        let error = try load()
        precondition(EvidenceComparison.batterySnapshotText(error).contains("power source unavailable (telemetry error); snapshot overlaps capture time"))
        battery["start_utc"] = "2026-01-01T00:02:00Z"
        changed["battery"] = battery
        let reversed = try load()
        precondition(EvidenceComparison.batterySnapshotText(reversed).contains("timing relative to capture not established"))
    }

    private static func priorityChecks(_ root: [String: Any]) throws {
        // Build independent known-answer pairs. Deliberately keep the original
        // engine status string: the guidance must use interval data, not labels.
        func load(_ root: [String: Any]) throws -> Capture {
            try Capture.load(JSONSerialization.data(withJSONObject: root))
        }
        func row(_ index: Int, deep: Double, cpu: Double = 2, bound: Double = 80) -> [String: Any] {
            ["index": index, "seconds": 10.0, "duplicate": false,
             "cpu_activity_percent": cpu, "core_c7_overlap_lower_bound_percent": bound,
             "package_residency_percent": ["c2": 0.0, "c3": 0.0, "c6": deep, "c7": 0.0, "c8": 0.0, "c9": 0.0, "c10": 0.0]]
        }
        func graphics(_ values: [Double]) -> [String: Any] {
            ["notes": [], "intervals": values.enumerated().map { ["index": $0.offset + 1, "gpu_active_percent": $0.element] as [String: Any] }]
        }
        var healthy = root, zero = root
        healthy["intervals"] = [row(1, deep: 80), row(2, deep: 70)]
        healthy["graphics"] = graphics([0.5, 0.8])
        healthy["platform"] = ["requested": true, "capture_synchronized": false, "xcpm": ["maxbusdelay": "0", "deep_idle_count": "0"], "notes": []] as [String: Any]
        let control = try load(healthy)
        zero["intervals"] = [row(1, deep: 0), row(2, deep: 0)]
        zero["graphics"] = graphics([100.04, 99.9])
        zero["platform"] = ["requested": true, "capture_synchronized": false, "xcpm": ["maxbusdelay": "4294967295", "deep_idle_count": "0"], "notes": []] as [String: Any]
        let target = try load(zero)
        let strong = DiagnosticPriorities(a: control, b: target).findings
        precondition(strong.first?.title == "First: verify reported package-idle discrepancy")
        precondition(strong.first?.evidence.hasPrefix("B: 2/2 quiet") == true)
        precondition(strong.contains { $0.title == "Investigate graphics power telemetry" && $0.evidence.contains("100.04%") })
        precondition(strong.contains { $0.title == "Compare XCPM policy observations" && $0.evidence == "maxbusdelay: B 4294967295; A 0" })
        precondition(DiagnosticPriorities(a: target, b: control).findings.first?.evidence.hasPrefix("A: 2/2 quiet") == true)
        precondition(DiagnosticPriorities(a: control, b: control).findings.first?.title == "Deep idle observed in both captures")
        precondition(DiagnosticPriorities(a: target, b: target).findings.count == 1)
        var changed = zero
        changed["intervals"] = [row(1, deep: 0, bound: 69.99), row(2, deep: 0, bound: 70)]
        let limited = DiagnosticPriorities(a: control, b: try load(changed)).findings
        precondition(limited.first?.title == "First: strengthen the idle evidence")
        changed["intervals"] = [row(1, deep: 0, cpu: 5.01), row(2, deep: 0)]
        let changedCapture1 = try load(changed)
        precondition(DiagnosticPriorities(a: control, b: changedCapture1).findings.first?.title == "Establish a comparable idle reference")
        var duplicate = row(2, deep: 0); duplicate["duplicate"] = true
        changed["intervals"] = [row(1, deep: 0), duplicate]
        let changedCapture2 = try load(changed)
        precondition(DiagnosticPriorities(a: control, b: changedCapture2).findings.count == 1)
        changed["intervals"] = [row(1, deep: 0), row(2, deep: 0), row(3, deep: 20, cpu: 9)]
        let changedCapture3 = try load(changed)
        precondition(DiagnosticPriorities(a: control, b: changedCapture3).findings.count == 1)
        var missing = row(2, deep: 0)
        var states = missing["package_residency_percent"] as! [String: Double]
        states.removeValue(forKey: "c10"); missing["package_residency_percent"] = states
        changed["intervals"] = [row(1, deep: 0), missing]
        let changedCapture4 = try load(changed)
        precondition(DiagnosticPriorities(a: control, b: changedCapture4).findings.count == 1)
        changed["intervals"] = [row(1, deep: 0), row(2, deep: -1)]
        let changedCapture5 = try load(changed)
        precondition(DiagnosticPriorities(a: control, b: changedCapture5).findings.count == 1)
        changed = zero
        changed["graphics"] = ["notes": [], "intervals": [["index": 1, "gpu_active_percent": 100.0], ["index": 1, "gpu_active_percent": 100.0], ["index": 2, "gpu_active_percent": 100.0]]] as [String: Any]
        changed["platform"] = NSNull()
        let incomplete = DiagnosticPriorities(a: control, b: try load(changed)).findings
        precondition(!incomplete.contains { $0.title == "Investigate graphics power telemetry" })
        precondition(incomplete.contains { $0.title == "Collect comparable platform observations" })
        changed = zero
        changed["graphics"] = graphics([100.0, 0.0])
        let changedCapture6 = try load(changed)
        precondition(!DiagnosticPriorities(a: control, b: changedCapture6).findings.contains { $0.title == "Investigate graphics power telemetry" })
        changed["graphics"] = NSNull()
        let changedCapture7 = try load(changed)
        precondition(!DiagnosticPriorities(a: control, b: changedCapture7).findings.contains { $0.title == "Investigate graphics power telemetry" })
    }

    private static func exportChecks(_ bytes: Data, _ model: Capture, _ updated: Capture, _ battery: [String: Any]) throws {
        precondition(model.sourceJSON == bytes)
        let fm = FileManager.default
        let directory = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
        try fm.createDirectory(at: directory, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        defer { try? fm.removeItem(at: directory) }
        let url = directory.appendingPathComponent("capture.json")
        try CaptureExport.save(model, to: url)
        let saved = try Data(contentsOf: url)
        precondition(saved == bytes)
        let attrs = try fm.attributesOfItem(atPath: url.path)
        precondition((attrs[.posixPermissions] as? NSNumber)?.intValue == 0o600)
        do { try CaptureExport.save(updated, to: url); fatalError("Overwrote existing capture") }
        catch CaptureExportError.alreadyExists {}
        let retained = try Data(contentsOf: url)
        precondition(retained == bytes)
        let symlink = directory.appendingPathComponent("link.json")
        try fm.createSymbolicLink(at: symlink, withDestinationURL: url)
        do { try CaptureExport.save(updated, to: symlink); fatalError("Overwrote symlink") }
        catch CaptureExportError.alreadyExists {}
        let next = directory.appendingPathComponent("updated.json")
        try CaptureExport.save(updated, to: next)
        let savedUpdated = try Data(contentsOf: next)
        let reloaded = try Capture.load(savedUpdated)
        precondition(reloaded.battery?.instantaneous_discharge_w == 8)
        precondition(reloaded.capture.start_utc == model.capture.start_utc)
        precondition(sameNumber(reloaded.summary.mean_package_power_w, model.summary.mean_package_power_w))
        var before = try JSONSerialization.jsonObject(with: bytes) as! [String: Any]
        let after = try JSONSerialization.jsonObject(with: savedUpdated) as! [String: Any]
        // Compare the whole payload (including fields not modeled in Swift) in canonical JSON form.
        before["battery"] = battery
        let canonicalBefore = try JSONSerialization.data(withJSONObject: before, options: [.sortedKeys])
        let canonicalAfter = try JSONSerialization.data(withJSONObject: after, options: [.sortedKeys])
        precondition(canonicalBefore == canonicalAfter, "Fields changed beyond the battery snapshot")
        // Additive future fields must survive both exact export and battery attachment.
        before["future_section"] = ["detail": "preserve", "nested": [1, 2, 3]] as [String: Any]
        let futureBytes = try JSONSerialization.data(withJSONObject: before)
        let future = try Capture.load(futureBytes)
        let readingBytes = try JSONSerialization.data(withJSONObject: battery)
        let reading = BatteryReading(battery: try LiveCapture.decodeBattery(readingBytes), bytes: readingBytes)
        let futureUpdated = try future.attachingBattery(reading)
        let futureRoot = try JSONSerialization.jsonObject(with: futureUpdated.sourceJSON) as! [String: Any]
        precondition((futureRoot["future_section"] as? [String: Any])?["detail"] as? String == "preserve")
        precondition(future.sourceJSON == futureBytes)
        let missingPath = directory.appendingPathComponent("missing/capture.json")
        do { try CaptureExport.save(model, to: missingPath); fatalError("Saved to missing directory") }
        catch let error as NSError { precondition(error.domain == NSPOSIXErrorDomain) }
    }

    static func main() throws {
        let args = Array(CommandLine.arguments.dropFirst())
        guard !args.isEmpty else { fatalError("Provide fixture JSON files") }
        var count = 0
        for path in args {
            let bytes = try Data(contentsOf: URL(fileURLWithPath: path))
            let model = try Capture.load(bytes)
            precondition(SavedCaptureIdentity.matches(bytes, Data(bytes)))
            precondition(!SavedCaptureIdentity.matches(nil, bytes))
            precondition(!SavedCaptureIdentity.matches(bytes, nil))
            precondition(!SavedCaptureIdentity.matches(nil, nil))
            precondition(!SavedCaptureIdentity.matches(bytes, bytes + Data([0x20])))
            let root = try JSONSerialization.jsonObject(with: bytes) as! [String: Any]
            let summary = root["summary"] as! [String: Any]
            precondition(sameNumber(model.summary.mean_package_power_w, summary["mean_package_power_w"] as? Double))
            precondition(sameNumber(model.summary.cpu_activity_percent, summary["cpu_activity_percent"] as? Double))
            precondition(model.summary.diagnostic_status == summary["diagnostic_status"] as? String)
            precondition(model.summary.notes == summary["notes"] as? [String])
            let rawIntervals = root["intervals"] as! [[String: Any]]
            precondition(model.intervals.count == rawIntervals.count)
            for (item, raw) in zip(model.intervals, rawIntervals) {
                precondition(item.index == raw["index"] as? Int)
                precondition(sameNumber(item.seconds, raw["seconds"] as? Double))
                precondition(sameNumber(item.cpu_activity_percent, raw["cpu_activity_percent"] as? Double))
                precondition(sameNumber(item.cpu_ms_per_s, raw["cpu_ms_per_s"] as? Double))
                precondition(sameNumber(item.mean_core_c7_percent, raw["mean_core_c7_percent"] as? Double))
                precondition(sameNumber(item.core_c7_overlap_lower_bound_percent, raw["core_c7_overlap_lower_bound_percent"] as? Double))
                precondition(sameNumber(item.package_power_w, raw["package_power_w"] as? Double))
                precondition(item.duplicate == raw["duplicate"] as? Bool)
                let pkg = raw["package_residency_percent"] as! [String: Any]
                for key in ["c2", "c3", "c6", "c7", "c8", "c9", "c10"] {
                    precondition(sameNumber(item.package(key), pkg[key] as? Double))
                }
            }
            if let raw = root["platform"] as? [String: Any], let p = model.platform {
                precondition(p.latency_properties == raw["latency_properties"] as? [String: [String]])
                precondition(p.xcpm == raw["xcpm"] as? [String: String])
            }
            if let raw = root["battery"] as? [String: Any], let b = model.battery {
                precondition(sameNumber(b.instantaneous_current_ma, raw["instantaneous_current_ma"] as? Double))
                precondition(sameNumber(b.instantaneous_discharge_w, raw["instantaneous_discharge_w"] as? Double))
            }
            if let raw = root["workload"] as? [String: Any], let w = model.workload {
                for (key, mean) in w.means {
                    let source = (raw["means"] as! [String: [String: Any]])[key]!
                    precondition(sameNumber(mean.value, source["value"] as? Double))
                    precondition(mean.interval_count == source["interval_count"] as? Int)
                }
            }
            if let raw = root["interrupts"] as? [String: Any], let irq = model.interrupts {
                let rows = raw["series"] as! [[String: Any]]
                precondition(rows.count == irq.series.count)
                for (series, row) in zip(irq.series, rows) {
                    let mean = row["mean_when_listed"] as! [String: Any]
                    precondition(sameNumber(series.mean_when_listed.value, mean["value"] as? Double))
                    if let rawSamples = row["intervals"] as? [[String: Any]], let decoded = series.intervals {
                        precondition(rawSamples.count == decoded.count)
                        for (sample, rawSample) in zip(decoded, rawSamples) {
                            precondition(sample.index == rawSample["index"] as? Int)
                            precondition(sameNumber(sample.irq_per_s, rawSample["irq_per_s"] as? Double))
                        }
                    }
                }
            }
            // Independently calculate expected chart values from the raw JSON.
            let validRows = rawIntervals.filter { ($0["duplicate"] as? Bool) == false }
            let metrics = CaptureMetrics(capture: model)
            precondition(metrics.valid.count == validRows.count)
            for (interval, raw) in zip(metrics.valid, validRows) {
                let package = raw["package_residency_percent"] as! [String: Any]
                let deep = ["c6", "c7", "c8", "c9", "c10"].compactMap { package[$0] as? Double }
                let expected = deep.count == 5 ? deep.reduce(0, +) : nil
                precondition(sameNumber(CaptureMetrics.deepResidency(interval), expected))
            }
            let expectedPairs = validRows.compactMap { raw -> (Double, Double?)? in
                guard let package = raw["package_residency_percent"] as? [String: Any] else { return nil }
                let deep = ["c6", "c7", "c8", "c9", "c10"].compactMap { package[$0] as? Double }
                guard deep.count == 5 else { return nil }
                return (deep.reduce(0, +), raw["seconds"] as? Double)
            }
            let actualMean = metrics.mean(CaptureMetrics.deepResidency)
            precondition(actualMean.interval_count == expectedPairs.count)
            if !expectedPairs.isEmpty, expectedPairs.allSatisfy({ ($0.1 ?? 0) > 0 }) {
                let expected = expectedPairs.reduce(0.0) { $0 + $1.0 * $1.1! } / expectedPairs.reduce(0.0) { $0 + $1.1! }
                precondition(sameNumber(actualMean.value, expected))
                precondition(actualMean.method == "time-weighted")
            }
            precondition(metrics.metrics.count == 14)
            precondition(Set(metrics.metrics.map(\.title)).count == 14)
            let active = metrics.metrics.first { $0.title == "GPU Active (not render utilization)" }!
            let dc6 = metrics.metrics.first { $0.title == "GPU DC6 (not RC6)" }!
            if let rawGraphics = root["graphics"] as? [String: Any], let rows = rawGraphics["intervals"] as? [[String: Any]] {
                let indices = Set(validRows.compactMap { $0["index"] as? Int })
                let eligible = rows.filter { row in
                    guard let index = row["index"] as? Int else { return false }
                    return indices.contains(index) && rows.filter { $0["index"] as? Int == index }.count == 1
                }
                precondition(sameNumber(active.value, eligible.compactMap { $0["gpu_active_percent"] as? Double }.max()))
                precondition(sameNumber(dc6.value, eligible.compactMap { $0["gpu_dc6_percent"] as? Double }.max()))
            } else { precondition(active.value == nil && dc6.value == nil) }

            // Exercise weighting, missing components, zero, and exclusion with a fixed mutation.
            if var first = rawIntervals.first {
                var mutated = root
                first["index"] = 1; first["seconds"] = 10.0; first["duplicate"] = false
                first["package_residency_percent"] = ["c6": 0.0, "c7": 0.0, "c8": 0.0, "c9": 0.0, "c10": 0.0]
                var second = first
                second["index"] = 2; second["seconds"] = 30.0
                second["package_residency_percent"] = ["c6": 80.0, "c7": 0.0, "c8": 0.0, "c9": 0.0, "c10": 0.0]
                var incomplete = second
                incomplete["index"] = 3
                incomplete["package_residency_percent"] = ["c6": 80.0, "c7": 0.0, "c8": 0.0, "c9": 0.0]
                var duplicate = second
                duplicate["index"] = 4; duplicate["duplicate"] = true
                mutated["intervals"] = [first, second, incomplete, duplicate]
                // One good row, an ambiguous pair, a duplicate capture interval, and an orphan.
                mutated["graphics"] = ["notes": [], "intervals": [
                    ["index": 1, "gpu_active_percent": 2.0, "gpu_dc6_percent": 0.0],
                    ["index": 2, "gpu_active_percent": 80.0, "gpu_dc6_percent": 80.0],
                    ["index": 2, "gpu_active_percent": 90.0, "gpu_dc6_percent": 90.0],
                    ["index": 4, "gpu_active_percent": 99.0, "gpu_dc6_percent": 99.0],
                    ["index": 999, "gpu_active_percent": 100.0, "gpu_dc6_percent": 100.0]
                ]] as [String: Any]
                let weighted = CaptureMetrics(capture: try Capture.load(JSONSerialization.data(withJSONObject: mutated)))
                let graphPoints = weighted.intervalGraphPoints
                precondition(graphPoints.map(\.index) == [1, 2, 3])
                precondition(graphPoints[0].deepResidencyPercent == 0)
                precondition(graphPoints[2].deepResidencyPercent == nil)
                precondition(graphPoints[0].packagePowerW == weighted.capture.intervals[0].package_power_w)
                precondition(CaptureMetrics.deepResidency(weighted.capture.intervals[0]) == 0)
                precondition(CaptureMetrics.deepResidency(weighted.capture.intervals[2]) == nil)
                precondition(CaptureMetrics.deepResidency(weighted.capture.intervals[3]) == nil)
                precondition(weighted.metrics.first { $0.title == active.title }?.value == 2.0)
                precondition(weighted.metrics.first { $0.title == dc6.title }?.value == 0.0)
                let mean = weighted.mean(CaptureMetrics.deepResidency)
                precondition(sameNumber(mean.value, 60) && mean.interval_count == 2 && mean.method == "time-weighted")
                second["seconds"] = NSNull()
                mutated["intervals"] = [first, second, incomplete, duplicate]
                let fallback = CaptureMetrics(capture: try Capture.load(JSONSerialization.data(withJSONObject: mutated))).mean(CaptureMetrics.deepResidency)
                precondition(sameNumber(fallback.value, 40) && fallback.method.hasPrefix("unweighted") && fallback.interval_count == 2)
                first["seconds"] = "ten"
                mutated["intervals"] = [first]
                do { _ = try Capture.load(JSONSerialization.data(withJSONObject: mutated)); fatalError("Accepted wrong type") }
                catch is DecodingError {}
            }
            var changed = root
            changed["schema_version"] = 999
            do {
                _ = try Capture.load(JSONSerialization.data(withJSONObject: changed))
                fatalError("Accepted unsupported schema")
            } catch CaptureError.unsupported(999) {}
            changed = root
            changed["future_extension"] = ["test": 1]
            var extendedSummary = summary
            extendedSummary["future_optional_metric"] = 42
            changed["summary"] = extendedSummary
            _ = try Capture.load(JSONSerialization.data(withJSONObject: changed))
            // A missing normalized percentage must not hide the raw CPU rate.
            if var first = rawIntervals.first {
                first.removeValue(forKey: "cpu_activity_percent")
                first["cpu_ms_per_s"] = 123.45
                changed["intervals"] = [first]
                let partial = try Capture.load(JSONSerialization.data(withJSONObject: changed))
                precondition(partial.intervals[0].cpu_activity_percent == nil)
                precondition(sameNumber(partial.intervals[0].cpu_ms_per_s, 123.45))
            }
            changed = root
            changed["intervals"] = []
            let empty = try Capture.load(JSONSerialization.data(withJSONObject: changed))
            precondition(empty.intervals.isEmpty)
            changed = root
            changed["intervals"] = rawIntervals + rawIntervals.prefix(1)
            if !rawIntervals.isEmpty {
                do {
                    _ = try Capture.load(JSONSerialization.data(withJSONObject: changed))
                    fatalError("Accepted duplicate interval indices")
                } catch CaptureError.invalidIndices {}
            }
            // Live results must match the requested mode and interval count.
            if let sample = rawIntervals.first, var timing = root["capture"] as? [String: Any] {
                for mode in [LiveCaptureMode.standard, .advanced] {
                    var liveRoot = root
                    timing["mode"] = mode.rawValue
                    liveRoot["capture"] = timing
                    let complete = (1...mode.intervalCount).map { index -> [String: Any] in
                        var row = sample; row["index"] = index; row["duplicate"] = false; return row
                    }
                    liveRoot["intervals"] = complete
                    let live = try LiveCapture.decode(JSONSerialization.data(withJSONObject: liveRoot), mode: mode)
                    precondition(live.intervals.count == mode.intervalCount)
                    let other: LiveCaptureMode = mode == .standard ? .advanced : .standard
                    do { _ = try LiveCapture.decode(JSONSerialization.data(withJSONObject: liveRoot), mode: other); fatalError("Accepted wrong live mode") }
                    catch LiveCaptureError.invalidResult {}
                    timing["mode"] = other.rawValue
                    liveRoot["capture"] = timing
                    do { _ = try LiveCapture.decode(JSONSerialization.data(withJSONObject: liveRoot), mode: mode); fatalError("Accepted wrong mode with correct count") }
                    catch LiveCaptureError.invalidResult {}
                    timing["mode"] = mode.rawValue
                    liveRoot["capture"] = timing
                    liveRoot["intervals"] = Array(complete.dropLast())
                    do { _ = try LiveCapture.decode(JSONSerialization.data(withJSONObject: liveRoot), mode: mode); fatalError("Accepted incomplete live result") }
                    catch LiveCaptureError.invalidResult {}
                    var duplicate = complete
                    duplicate[0]["duplicate"] = true
                    liveRoot["intervals"] = duplicate
                    do { _ = try LiveCapture.decode(JSONSerialization.data(withJSONObject: liveRoot), mode: mode); fatalError("Accepted duplicate live interval") }
                    catch LiveCaptureError.invalidResult {}
                }
            }
            // Battery bridge returns only an independent snapshot; update a value copy.
            let batteryRoot: [String: Any] = ["start_utc":"2026-12-15T05:02:00Z", "end_utc":"2026-12-15T05:02:01Z", "capture_synchronized":false, "external_power_connected":false, "charging":false, "voltage_v":8.0, "instantaneous_current_ma":-1000, "instantaneous_discharge_w":8.0]
            let batteryBytes = try JSONSerialization.data(withJSONObject: batteryRoot)
            let battery = try LiveCapture.decodeBattery(batteryBytes)
            let updated = try model.attachingBattery(BatteryReading(battery: battery, bytes: batteryBytes))
            precondition(updated.battery?.instantaneous_discharge_w == 8)
            precondition(updated.battery?.external_power_connected == false)
            precondition(updated.battery?.maximum_capacity_percent == nil)
            precondition(updated.capture.start_utc == model.capture.start_utc)
            precondition(updated.intervals.map(\.index) == model.intervals.map(\.index))
            precondition(updated.summary.diagnostic_status == model.summary.diagnostic_status)
            precondition(model.battery?.start_utc != battery.start_utc)
            var wrong = batteryRoot
            wrong["capture_synchronized"] = true
            do { _ = try LiveCapture.decodeBattery(JSONSerialization.data(withJSONObject: wrong)); fatalError("Accepted synchronized battery") }
            catch LiveCaptureError.batteryUnavailable {}
            wrong = ["start_utc":"a", "end_utc":"b", "capture_synchronized":false]
            do { _ = try LiveCapture.decodeBattery(JSONSerialization.data(withJSONObject: wrong)); fatalError("Accepted empty battery") }
            catch LiveCaptureError.batteryUnavailable {}
            do { _ = try LiveCapture.decodeBattery(Data("null".utf8)); fatalError("Accepted null battery") }
            catch is DecodingError {}
            try exportChecks(bytes, model, updated, batteryRoot)
            try libraryChecks(root, model)
            try evidenceChecks(root, model)
            try batteryEvidenceChecks(root)
            try priorityChecks(root)
            let html = DiagnosticReport.render(current: model, currentName: "capture <&>.json", reference: nil, referenceName: "")
            precondition(html.contains("<!doctype html>"))
            precondition(html.contains("C-State Analyzer — Diagnostic Report"))
            precondition(html.contains("Per-interval measurements"))
            precondition(html.contains("PCIe interrupts"))
            precondition(html.contains("Platform observations"))
            precondition(html.contains("capture &lt;&amp;&gt;.json"))
            precondition(!html.contains("capture <&>.json"))
            precondition(!html.contains("https://") && !html.contains("http://"))
            precondition(!html.contains("<script"))
            count += 1
            print("PASS \(URL(fileURLWithPath: path).lastPathComponent)")
        }
        if args.count >= 2 {
            let a = try Capture.load(Data(contentsOf: URL(fileURLWithPath: args[0])))
            let b = try Capture.load(Data(contentsOf: URL(fileURLWithPath: args[1])))
            let comparisonHTML = DiagnosticReport.render(current: a, currentName: "A.json", reference: b, referenceName: "B.json")
            precondition(comparisonHTML.contains("Capture comparison"))
            precondition(comparisonHTML.contains("A/B interval graphs"))
            precondition(comparisonHTML.contains("Diagnostic priorities"))
            precondition(comparisonHTML.contains("PCIe interrupt comparison"))
            precondition(comparisonHTML.contains("XCPM comparison"))
        }
        do { _ = try Capture.load(Data("not JSON".utf8)); fatalError("Accepted invalid JSON") }
        catch is DecodingError {}
        precondition(formatted(nil, unit: "%") == "n/a")
        precondition(formatted(0, unit: "%") == "0.00%")
        print("\(count) capture fixtures passed; malformed JSON, schema, missing/zero and unknown-key comparison calculation and evidence comparison / diagnostic priority and signature library and JSON export checks passed.")
    }
}

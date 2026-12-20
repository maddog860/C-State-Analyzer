import SwiftUI

// Shared scales per metric, never turn a missing observation into a zero bar.
private struct MetricBar: View {
    let value: Double?
    let unit: String
    let scale: Double
    let tint: Color
    var body: some View {
        HStack(spacing: 8) {
            GeometryReader { geometry in
                ZStack(alignment: .leading) {
                    RoundedRectangle(cornerRadius: 3).fill(Color.secondary.opacity(0.12))
                    if let value = value, value.isFinite, value >= 0, scale > 0 {
                        RoundedRectangle(cornerRadius: 3).fill(tint)
                            .frame(width: geometry.size.width * CGFloat(min(1, value / scale)))
                    }
                }
            }.frame(height: 12)
            Text(formatted(value, unit: unit)).monospacedDigit()
                .frame(minWidth: 74, alignment: .trailing)
                .textSelection(.enabled)
        }.font(.caption)
        .accessibilityLabel(Text(formatted(value, unit: unit)))
    }
}

private func irqRoleColor(_ id: String) -> Color {
    switch id {
    case "wifi": return .blue
    case "graphics": return .green
    case "nvme": return .orange
    case "usb": return .purple
    default: return .secondary
    }
}

private func irqGraphScale(_ roleSets: [[EvidenceComparison.InterruptGraphRole]]) -> Double {
    let values = roleSets.flatMap { roles in
        roles.compactMap(\.series).flatMap { series in
            (series.intervals ?? []).compactMap(\.irq_per_s).filter { $0.isFinite && $0 >= 0 }
        }
    }
    return max(0.01, values.max() ?? 0)
}

private struct PCIeIRQMultiLinePlot: View {
    let roles: [EvidenceComparison.InterruptGraphRole]
    let scale: Double

    private var indices: [Int] {
        Array(Set(roles.compactMap(\.series).flatMap { ($0.intervals ?? []).map(\.index) })).sorted()
    }

    private func value(_ series: Interrupts.Series, at index: Int) -> Double? {
        let matches = (series.intervals ?? []).filter { $0.index == index }
        guard matches.count == 1, let value = matches[0].irq_per_s,
              value.isFinite, value >= 0 else { return nil }
        return value
    }

    private func point(index: Int, value: Double, size: CGSize) -> CGPoint {
        let domain = indices
        let x: CGFloat
        if domain.count <= 1 { x = size.width / 2 }
        else {
            let offset = domain.firstIndex(of: index) ?? 0
            x = size.width * CGFloat(offset) / CGFloat(domain.count - 1)
        }
        let fraction = CGFloat(min(1, max(0, value / max(scale, 0.01))))
        return CGPoint(x: x, y: size.height - size.height * fraction)
    }

    var body: some View {
        let active = roles.filter { $0.series != nil }
        if active.isEmpty || indices.isEmpty {
            Text("No unambiguous Wi-Fi, graphics, NVMe or USB IRQ series available for graphing.")
                .foregroundStyle(.secondary)
        } else {
            VStack(alignment: .leading, spacing: 4) {
                HStack(alignment: .top, spacing: 14) {
                    GeometryReader { geometry in
                        ZStack {
                            Rectangle().fill(Color.secondary.opacity(0.06))
                            ForEach(active) { role in
                                if let series = role.series {
                                    Path { path in
                                        var connected = false
                                        for index in indices {
                                            guard let irq = value(series, at: index) else {
                                                connected = false
                                                continue
                                            }
                                            let p = point(index: index, value: irq, size: geometry.size)
                                            if connected { path.addLine(to: p) }
                                            else { path.move(to: p); connected = true }
                                        }
                                    }.stroke(irqRoleColor(role.id), style: StrokeStyle(lineWidth: 2, lineCap: .round, lineJoin: .round))
                                    ForEach(indices, id: \.self) { index in
                                        if let irq = value(series, at: index) {
                                            Circle().fill(irqRoleColor(role.id)).frame(width: 5, height: 5)
                                                .position(point(index: index, value: irq, size: geometry.size))
                                        }
                                    }
                                }
                            }
                        }
                    }.frame(minHeight: 112)
                    VStack(alignment: .leading, spacing: 8) {
                        ForEach(roles) { role in
                            HStack(alignment: .top, spacing: 6) {
                                Capsule().fill(irqRoleColor(role.id).opacity(role.series == nil ? 0.25 : 1))
                                    .frame(width: 20, height: 3).padding(.top, 6)
                                VStack(alignment: .leading, spacing: 1) {
                                    Text(role.title).font(.caption.bold())
                                    Text(role.status).font(.caption2).foregroundStyle(.secondary).lineLimit(2)
                                }
                            }
                        }
                    }.frame(width: 190, alignment: .leading)
                }
                HStack {
                    Text(indices.first.map { "#\($0)" } ?? "n/a")
                    Spacer()
                    Text("0–\(formatted(scale, unit: "/s"))")
                    Spacer()
                    Text(indices.last.map { "#\($0)" } ?? "n/a")
                }.font(.caption2).foregroundStyle(.secondary)
            }
        }
    }
}

struct PCIeInterruptActivityGraph: View {
    let capture: Capture
    var body: some View {
        let roles = EvidenceComparison.interruptGraphRoles(capture)
        PCIeIRQMultiLinePlot(roles: roles, scale: irqGraphScale([roles]))
    }
}

struct IntervalGraphs: View {
    let capture: Capture
    var body: some View {
        let points = CaptureMetrics(capture: capture).intervalGraphPoints
        let deepScale = max(100, points.compactMap(\.deepResidencyPercent).max() ?? 0)
        let powerScale = max(0.01, points.compactMap(\.packagePowerW).max() ?? 0)
        SectionBox(title: "Interval graphs", initiallyOpen: true) {
            if points.isEmpty { Text("No non-duplicate intervals.").foregroundStyle(.secondary) }
            else {
                HStack {
                    Text("Interval").frame(width: 50, alignment: .leading)
                    Text("Package C6+").frame(maxWidth: .infinity, alignment: .leading)
                    Text("Package power").frame(maxWidth: .infinity, alignment: .leading)
                }.font(.caption.bold())
                ForEach(points) { point in
                    HStack(spacing: 10) {
                        Text("#\(point.index)").font(.caption.monospacedDigit()).frame(width: 50, alignment: .leading)
                        MetricBar(value: point.deepResidencyPercent, unit: "%", scale: deepScale, tint: .blue)
                        MetricBar(value: point.packagePowerW, unit: " W", scale: powerScale, tint: .orange)
                    }
                }
                Notes(lines: ["C6+ sums C6 through C10 only when all five values are available. Percent scale: 0–\(formatted(deepScale, unit: "%")); power scale: 0–\(formatted(powerScale, unit: " W")). Duplicate intervals excluded."])
            }
        }
    }
}

struct ComparisonIntervalGraphs: View {
    let primary: Capture
    let reference: Capture

    var body: some View {
        let a = CaptureMetrics(capture: primary).intervalGraphPoints
        let b = CaptureMetrics(capture: reference).intervalGraphPoints
        let all = a + b
        let deepScale = max(100, all.compactMap(\.deepResidencyPercent).max() ?? 0)
        let powerScale = max(0.01, all.compactMap(\.packagePowerW).max() ?? 0)

        SectionBox(title: "A/B interval graphs", initiallyOpen: true) {
            HStack(alignment: .top, spacing: 18) {
                captureColumn("A · Current capture", points: a, tint: .blue,
                              deepScale: deepScale, powerScale: powerScale,
                              cpuSummary: primary.summary.cpu_activity_percent)
                Divider()
                captureColumn("B · Reference capture", points: b, tint: .orange,
                              deepScale: deepScale, powerScale: powerScale,
                              cpuSummary: reference.summary.cpu_activity_percent)
            }
            Notes(lines: [
                "Each capture keeps its own interval sequence; interval numbers are not assumed to be synchronized across A and B.",
                "C6+ sums C6 through C10 only when all five values are available. Duplicate intervals are excluded; missing stays n/a.",
                "Both sides share the same C6+ and power scales so bar length is directly comparable."
            ])
        }
    }

    private func captureColumn(_ title: String, points: [IntervalGraphPoint], tint: Color,
                               deepScale: Double, powerScale: Double, cpuSummary: Double?) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(title).font(.headline).foregroundStyle(tint)
            Text("Mean CPU activity: \(formatted(cpuSummary, unit: "%"))")
                .font(.caption).foregroundStyle(.secondary)
            if points.isEmpty {
                Text("No non-duplicate intervals.").foregroundStyle(.secondary)
            } else {
                HStack {
                    Text("#").frame(width: 28, alignment: .leading)
                    Text("Package C6+").frame(maxWidth: .infinity, alignment: .leading)
                    Text("Package power").frame(maxWidth: .infinity, alignment: .leading)
                }.font(.caption.bold())
                ForEach(points) { point in
                    HStack(spacing: 8) {
                        Text(String(point.index)).font(.caption.monospacedDigit())
                            .frame(width: 28, alignment: .leading)
                        MetricBar(value: point.deepResidencyPercent, unit: "%", scale: deepScale, tint: tint)
                        MetricBar(value: point.packagePowerW, unit: " W", scale: powerScale, tint: tint)
                    }
                }
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
    }
}

struct ComparisonView: View {
    let primary: Capture
    let primaryName: String
    let reference: Capture
    let referenceName: String
    private let policyKeys = ["maxbusdelay", "maxintdelay", "mbd_applications", "mbd_relaxations", "deep_idle_count"]
    var body: some View {
        let a = CaptureMetrics(capture: primary)
        let b = CaptureMetrics(capture: reference)
        let left = a.metrics
        let right = b.metrics
        let evidence = EvidenceComparison(a: primary, b: reference)
        VStack(alignment: .leading, spacing: 12) {
            SectionBox(title: "Capture comparison", initiallyOpen: true) {
                HStack(alignment: .top, spacing: 16) {
                    heading("A · Current capture", primaryName, primary, .blue)
                    heading("B · Reference capture", referenceName, reference, .orange)
                }
                Notes(lines: ["Observed differences only; viewer guidance does not establish a diagnosis or causation. Match OS, hardware, workload, power source and capture conditions before interpreting differences.", "Each metric uses a shared scale across A and B, not across different metrics. Missing data is n/a; zero is measured zero."])
                Notes(lines: evidence.contextNotes + ["The reference is retained when a new current capture is opened. Matching metadata does not establish identical machines or workloads."])
                ForEach(left, id: \.title) { x in
                    let y = right.first { $0.title == x.title } ?? ComparisonMetric(title: x.title, unit: x.unit, value: nil, detail: "No corresponding metric")
                    let scale = max(x.unit == "%" ? 100.0 : 0.01, max(x.value ?? 0, y.value ?? 0))
                    VStack(alignment: .leading, spacing: 4) {
                        Text(x.title).font(.callout.bold())
                        HStack(alignment: .top, spacing: 16) {
                            barColumn(x, scale, .blue)
                            barColumn(y, scale, .orange)
                        }
                    }
                }
            }
            ComparisonIntervalGraphs(primary: primary, reference: reference)
            SectionBox(title: "Diagnostic priorities", initiallyOpen: true) {
                Notes(lines: ["Viewer-derived investigation guidance, not a new diagnosis. Quiet ≤5% logical CPU capacity; C7 overlap screen ≥70%; GPU Active contrast ≥95% versus ≤5%. These are heuristics. Match capture conditions before interpreting."])
                ForEach(DiagnosticPriorities(a: primary, b: reference).findings) { finding in
                    VStack(alignment: .leading, spacing: 4) {
                        Text(finding.title).font(.callout.bold())
                        Text(finding.evidence).font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
                        Text(finding.next).font(.callout).textSelection(.enabled)
                    }.frame(maxWidth: .infinity, alignment: .leading)
                }
            }
            SectionBox(title: "Recorded signature matches") {
                HStack(alignment: .top, spacing: 16) {
                    VStack(alignment: .leading, spacing: 8) {
                        Text("A · Current capture").font(.headline).foregroundStyle(.blue)
                        SignatureLibraryView(library: primary.signature_library)
                    }.frame(maxWidth: .infinity, alignment: .leading)
                    VStack(alignment: .leading, spacing: 8) {
                        Text("B · Reference capture").font(.headline).foregroundStyle(.orange)
                        SignatureLibraryView(library: reference.signature_library)
                    }.frame(maxWidth: .infinity, alignment: .leading)
                }
                Notes(lines: ["Matches are stored with each capture. Different library revisions or missing library data are not equivalent to different hardware behavior."])
            }
            SectionBox(title: "Workload comparison", initiallyOpen: true) {
                ForEach(evidence.workloadRows) { row in
                    evidenceRow(row)
                }
                Notes(lines: ["A on left, B on right. Engine-supplied means; task wakeups are attribution metrics, not physical transitions or PCIe interrupts."])
            }
            SectionBox(title: "PCIe interrupt comparison", initiallyOpen: true) {
                let aRoles = EvidenceComparison.interruptGraphRoles(primary)
                let bRoles = EvidenceComparison.interruptGraphRoles(reference)
                let sharedIRQScale = irqGraphScale([aRoles, bRoles])
                Group {
                    Text("A · Current capture").font(.headline).foregroundStyle(.blue)
                    PCIeIRQMultiLinePlot(roles: aRoles, scale: sharedIRQScale)
                    Text(primary.interrupts?.mapping_status ?? "Mapping unavailable").font(.caption)
                    Divider()
                    Text("B · Reference capture").font(.headline).foregroundStyle(.orange)
                    PCIeIRQMultiLinePlot(roles: bRoles, scale: sharedIRQScale)
                    Text(reference.interrupts?.mapping_status ?? "Mapping unavailable").font(.caption)
                    Divider()
                }
                if evidence.interruptRows.isEmpty {
                    Text("No mapped observations available for comparison.").foregroundStyle(.secondary)
                }
                ForEach(evidence.interruptRows) { row in
                    evidenceRow(row)
                }
                Notes(lines: ["Graph lines: Wi-Fi, Graphics, NVMe and USB. A and B share one IRQ/s scale. Roles with ambiguous or multiple mappings are not combined; unresolved observations remain gaps; summary-reconciled zeros are identified in the legend.", "Detailed means below remain matched by exported controller label, not vector number or device identity. IRQ rates are activity attribution, not device watts or causal evidence."])
            }
            SectionBox(title: "XCPM comparison", initiallyOpen: true) {
                ForEach(policyKeys, id: \.self) { key in
                    VStack(alignment: .leading, spacing: 4) {
                        Text(key).font(.caption.bold())
                        HStack {
                            Text(EvidenceComparison.platformText(primary, key: key)).frame(maxWidth: .infinity, alignment: .leading)
                            Text(EvidenceComparison.platformText(reference, key: key)).frame(maxWidth: .infinity, alignment: .leading)
                        }.font(.system(.callout, design: .monospaced)).textSelection(.enabled)
                    }
                }
                Notes(lines: ["A on left, B on right. Selected policy fields. Exact strings from post-capture snapshots, not synchronized measurements or hardware limits."])
            }
        }
    }
    private func evidenceRow(_ row: EvidenceComparison.Row) -> some View {
        let scale = max(0.01, max(row.left.value ?? 0, row.right.value ?? 0))
        return VStack(alignment: .leading, spacing: 4) {
            Text(row.title).font(.callout.bold())
            HStack(alignment: .top, spacing: 16) {
                barColumn(row.left, scale, .blue)
                barColumn(row.right, scale, .orange)
            }
        }
    }
    private func heading(_ label: String, _ name: String, _ capture: Capture, _ tint: Color) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(label).font(.headline).foregroundStyle(tint)
            Text(name).font(.caption).lineLimit(2)
            Text(capture.host.cpu_model ?? "CPU unavailable").font(.caption)
            Text("macOS \(capture.host.os_version ?? "n/a") (\(capture.host.os_build ?? "n/a")) · \(capture.capture.mode)").font(.caption)
            Text("\(capture.capture.start_utc) · Analyzer \(capture.analyzer_version)").font(.caption2)
            Text(capture.summary.diagnostic_status).font(.callout.bold())
        }.frame(maxWidth: .infinity, alignment: .leading).textSelection(.enabled)
    }
    private func barColumn(_ metric: ComparisonMetric, _ scale: Double, _ tint: Color) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            MetricBar(value: metric.value, unit: metric.unit, scale: scale, tint: tint)
            Text(metric.detail).font(.caption2).foregroundStyle(.secondary)
        }.frame(maxWidth: .infinity, alignment: .leading)
    }
}

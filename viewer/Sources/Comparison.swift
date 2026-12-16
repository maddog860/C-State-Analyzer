import Foundation

// Presentation-only summaries. Never replace the engine's diagnostic status.
struct ComparisonMetric {
    let title: String
    let unit: String
    let value: Double?
    let detail: String
}

// Presentation-only interval values used by the single-capture and A/B graphs.
// Duplicate intervals are excluded by CaptureMetrics.valid; missing stays nil.
struct IntervalGraphPoint: Identifiable {
    let index: Int
    let deepResidencyPercent: Double?
    let packagePowerW: Double?
    let cpuActivityPercent: Double?
    var id: Int { index }
}

struct CaptureMetrics {
    static let packageStates = ["c2", "c3", "c6", "c7", "c8", "c9", "c10"]
    static let deepStates = ["c6", "c7", "c8", "c9", "c10"]
    let capture: Capture
    var valid: [Interval] { capture.intervals.filter { !$0.duplicate } }

    var intervalGraphPoints: [IntervalGraphPoint] {
        valid.map { interval in
            IntervalGraphPoint(
                index: interval.index,
                deepResidencyPercent: Self.deepResidency(interval),
                packagePowerW: interval.package_power_w,
                cpuActivityPercent: interval.cpu_activity_percent
            )
        }
    }

    static func deepResidency(_ interval: Interval) -> Double? {
        guard !interval.duplicate else { return nil }
        let values = deepStates.compactMap { interval.package($0) }
        guard values.count == deepStates.count else { return nil }
        return values.reduce(0, +)
    }

    func mean(_ values: (Interval) -> Double?) -> Mean {
        let pairs = valid.compactMap { interval -> (Double, Double?)? in
            guard let value = values(interval), value.isFinite else { return nil }
            return (value, interval.seconds)
        }
        guard !pairs.isEmpty else { return Mean(value: nil, method: "unavailable", interval_count: 0) }
        let durations = pairs.compactMap { $0.1 }.filter { $0.isFinite && $0 > 0 }
        if durations.count == pairs.count, let largest = durations.max() {
            // Normalize weights first to avoid overflowing on large durations.
            let weights = durations.map { $0 / largest }
            let total = weights.reduce(0, +)
            let value = zip(pairs, weights).reduce(0.0) { $0 + $1.0.0 * ($1.1 / total) }
            return Mean(value: value.isFinite ? value : nil, method: "time-weighted", interval_count: pairs.count)
        }
        let value = pairs.reduce(0.0) { $0 + $1.0 / Double(pairs.count) }
        return Mean(value: value.isFinite ? value : nil, method: "unweighted (duration missing or invalid)", interval_count: pairs.count)
    }

    func meanMetric(_ title: String, unit: String = "%", values: (Interval) -> Double?) -> ComparisonMetric {
        let m = mean(values)
        return ComparisonMetric(title: title, unit: unit, value: m.value,
                                detail: "\(m.interval_count)/\(valid.count) non-duplicate intervals · viewer · \(m.method)")
    }

    private func peak(_ title: String, values: [Double]) -> ComparisonMetric {
        ComparisonMetric(title: title, unit: "%", value: values.max(),
                         detail: "Maximum reported · \(values.count)/\(valid.count) non-duplicate intervals · viewer")
    }

    var metrics: [ComparisonMetric] {
        // Join graphics to valid capture intervals. Ambiguous graphics indices are not plotted.
        let validIndices = Set(valid.map(\.index))
        let groups = Dictionary(grouping: capture.graphics?.intervals ?? [], by: \.index)
        let graphics = groups.values.compactMap { rows -> Graphics.Sample? in
            guard rows.count == 1, let row = rows.first, validIndices.contains(row.index) else { return nil }
            return row
        }
        return [
            ComparisonMetric(title: "Estimated package power", unit: " W", value: capture.summary.mean_package_power_w, detail: capture.summary.package_power_mean_method),
            ComparisonMetric(title: "CPU activity", unit: "%", value: capture.summary.cpu_activity_percent, detail: "Engine summary · logical capacity"),
            meanMetric("Package C6 or deeper", values: Self.deepResidency),
            meanMetric("Mean core C7") { $0.mean_core_c7_percent },
            peak("Core C7 overlap lower bound", values: valid.compactMap(\.core_c7_overlap_lower_bound_percent)),
            peak("GPU Active (not render utilization)", values: graphics.compactMap(\.gpu_active_percent)),
            peak("GPU DC6 (not RC6)", values: graphics.compactMap(\.gpu_dc6_percent))
        ] + Self.packageStates.map { state in
            meanMetric("Package \(state.uppercased())") { $0.package(state) }
        }
    }

}

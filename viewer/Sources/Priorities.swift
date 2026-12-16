import Foundation

// Read-only comparative guidance, not a second signature classifier.
// These screening thresholds are heuristics, not hardware requirements.
struct DiagnosticPriorities {
    let a: Capture
    let b: Capture
    static let quietLimit = 5.0
    static let overlapLimit = 70.0
    static let activeHigh = 95.0
    static let activeLow = 5.0

    struct Finding: Identifiable {
        let title: String
        let evidence: String
        let next: String
        var id: String { title }
    }
    struct Profile {
        let capture: Capture
        var valid: [Interval] { CaptureMetrics(capture: capture).valid }
        // Require all exported package states, with a small rounding allowance.
        func package(_ row: Interval) -> [Double]? {
            let values = CaptureMetrics.packageStates.compactMap { row.package($0) }
            guard values.count == CaptureMetrics.packageStates.count,
                  values.allSatisfy({ $0.isFinite && $0 >= 0 && $0 <= 100 }),
                  values.reduce(0, +) <= 100.05 else { return nil }
            return values
        }
        var quiet: [Interval] {
            valid.filter { row in
                guard let cpu = row.cpu_activity_percent else { return false }
                return cpu.isFinite && cpu >= 0 && cpu <= DiagnosticPriorities.quietLimit
            }
        }
        var completeQuiet: [Interval] { quiet.filter { package($0) != nil } }
        func deep(_ row: Interval) -> Bool {
            guard package(row) != nil else { return false }
            return (CaptureMetrics.deepResidency(row) ?? 0) > 0
        }
        var quietDeep: [Interval] { completeQuiet.filter(deep) }
        var quietZero: [Interval] { completeQuiet.filter { package($0)?.allSatisfy { $0 == 0 } == true } }
        var highOverlapZero: [Interval] {
            quietZero.filter { row in
                guard let bound = row.core_c7_overlap_lower_bound_percent else { return false }
                return bound.isFinite && bound >= DiagnosticPriorities.overlapLimit && bound <= 100
            }
        }
        var reference: Bool {
            quiet.count >= 2 && quietDeep.count == quiet.count
        }
        var zeroPattern: Bool {
            quiet.count >= 2 && quietZero.count == quiet.count && !valid.contains(where: deep)
        }
        func active(_ rows: [Interval]) -> [Double]? {
            let grouped = Dictionary(grouping: capture.graphics?.intervals ?? [], by: \.index)
            let values = rows.compactMap { row -> Double? in
                guard let matches = grouped[row.index], matches.count == 1,
                      let value = matches[0].gpu_active_percent, value.isFinite, value >= 0 else { return nil }
                return value
            }
            return rows.count >= 2 && values.count == rows.count ? values : nil
        }
        var coverage: String {
            "\(quiet.count)/\(valid.count) quiet; \(completeQuiet.count) complete quiet package rows; \(quietDeep.count) quiet deep-idle; \(quietZero.count) quiet all-zero; \(highOverlapZero.count) quiet all-zero with C7 bound ≥70%."
        }
    }
    var findings: [Finding] {
        let left = Profile(capture: a), right = Profile(capture: b)
        let target: Profile, control: Profile, t: String, c: String
        if left.zeroPattern && right.reference { target = left; control = right; t = "A"; c = "B" }
        else if right.zeroPattern && left.reference { target = right; control = left; t = "B"; c = "A" }
        else {
            let both = left.reference && right.reference
            return [Finding(title: both ? "Deep idle observed in both captures" : "Establish a comparable idle reference",
                            evidence: "A: \(left.coverage) B: \(right.coverage)",
                            next: both ? "No repeatable all-zero versus deep-idle contrast established. Compare under matching conditions if further investigation is needed." : "Collect at least two complete quiet intervals on each side. Missing, mixed or busy measurements do not establish a persistent package-idle restriction.")]
        }
        var result: [Finding] = []
        let repeatable = target.highOverlapZero.count >= 2
        result.append(Finding(title: repeatable ? "First: verify reported package-idle discrepancy" : "First: strengthen the idle evidence",
            evidence: "\(t): \(target.coverage) \(c): \(control.coverage)",
            next: repeatable ? "Repeat under matched conditions and check package-counter validity. High C7 overlap is a lower bound, not uninterrupted idle duration; reported zeros are not proof of a hardware restriction." : "Repeat \(t) at settled idle; fewer than two quiet all-zero intervals reach the 70% C7 overlap screen. Counter validity and uninterrupted idle remain unresolved."))

        if let tv = target.active(target.quietZero), let cv = control.active(control.quietDeep),
           let tmin = tv.min(), let tmax = tv.max(), let cmin = cv.min(), let cmax = cv.max(),
           tmin >= Self.activeHigh && cmax <= Self.activeLow {
            result.append(Finding(title: "Investigate graphics power telemetry",
                evidence: "\(t) GPU Active \(formatted(tmin, unit: "%"))–\(formatted(tmax, unit: "%")) (\(tv.count) quiet all-zero intervals); \(c) \(formatted(cmin, unit: "%"))–\(formatted(cmax, unit: "%")) (\(cv.count) quiet deep-idle intervals).",
                next: "Check graphics power management and counter interpretation under the same OS and display conditions. GPU Active is not render utilization or RC6; this contrast does not identify a cause."))
        } else {
            result.append(Finding(title: "Graphics: no qualifying persistent contrast",
                evidence: "The ≥95% versus ≤5% GPU Active screen requires unique observations in every selected quiet interval on both sides (at least two each). Missing or ambiguous rows are not zero.",
                next: "Inspect the recorded graphics values; repeat if coverage is incomplete. This screen does not rule out graphics-related restrictions."))
        }
        if target.capture.platform?.requested == true, control.capture.platform?.requested == true {
            let keys = ["maxbusdelay", "maxintdelay", "mbd_applications", "mbd_relaxations"]
            let differences = keys.compactMap { key -> String? in
                guard let x = target.capture.platform?.xcpm?[key], let y = control.capture.platform?.xcpm?[key], x != y else { return nil }
                return "\(key): \(t) \(x); \(c) \(y)"
            }
            if !differences.isEmpty {
                result.append(Finding(title: "Compare XCPM policy observations",
                    evidence: differences.joined(separator: " · "),
                    next: "Repeat advanced captures and investigate the differing policy fields. These are post-capture snapshots with uncertain semantics, not hardware limits or measured PCIe latency."))
            }
        } else {
            result.append(Finding(title: "Collect comparable platform observations",
                evidence: "Advanced platform observations were not requested or collection status is unknown for at least one capture.",
                next: "Use advanced captures on both sides to compare XCPM and mapped IRQ evidence."))
        }
        result.append(Finding(title: "Keep workload and peripheral evidence in context",
            evidence: "Both sides have at least two quiet intervals. IRQ means and task-attributed wakeups do not measure device link states or uninterrupted idle.",
            next: "Use the workload and PCIe sections to choose one controlled follow-up at a time. Similar rates do not exclude a device; higher rates do not establish a culprit."))
        return result
    }
}

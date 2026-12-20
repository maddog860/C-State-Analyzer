import Foundation
#if canImport(Darwin)
import Darwin
#elseif canImport(Glibc)
import Glibc
#endif

// Schema 1 is additive. Keep the Python engine's values, labels and precision.
struct Capture: Decodable {
    let schema_version: Int
    let analyzer_version: String
    let host: Host
    let capture: Timing
    let summary: Summary
    let intervals: [Interval]
    let workload: Workload?
    let graphics: Graphics?
    let interrupts: Interrupts?
    let platform: Platform?
    let battery: Battery?
    private(set) var sourceJSON = Data()

    private enum CodingKeys: String, CodingKey {
        case schema_version, analyzer_version, host, capture, summary, intervals
        case workload, graphics, interrupts, platform, battery, signature_library
    }
    let signature_library: SignatureLibrary?

    static func load(_ data: Data) throws -> Capture {
        let decoder = JSONDecoder()
        let version = try decoder.decode(Schema.self, from: data).schema_version
        guard version == 1 else { throw CaptureError.unsupported(version) }
        var result = try decoder.decode(Capture.self, from: data)
        let indices = result.intervals.map(\.index)
        guard indices.allSatisfy({ $0 > 0 }), Set(indices).count == indices.count else {
            throw CaptureError.invalidIndices
        }
        result.sourceJSON = data
        return result
    }

    // Retain the full engine payload, including fields the viewer does not display.
    // Only a live capture may be updated by the UI; imported bytes stay untouched.
    func attachingBattery(_ reading: BatteryReading) throws -> Capture {
        guard var root = try JSONSerialization.jsonObject(with: sourceJSON) as? [String: Any],
              let snapshot = try JSONSerialization.jsonObject(with: reading.bytes) as? [String: Any] else {
            throw CaptureExportError.invalidPayload
        }
        root["battery"] = snapshot
        let bytes = try JSONSerialization.data(withJSONObject: root, options: [.prettyPrinted, .sortedKeys])
        guard bytes.count <= CaptureExport.limit else { throw CaptureExportError.oversized }
        return try Capture.load(bytes)
    }
    private struct Schema: Decodable { let schema_version: Int }
}
enum CaptureError: LocalizedError {
    case unsupported(Int), invalidIndices
    var errorDescription: String? {
        switch self {
        case .unsupported(let v): return "Unsupported capture schema \(v). This viewer supports schema 1."
        case .invalidIndices: return "Invalid or repeated interval indices."
        }
    }
}
struct SignatureLibrary: Decodable {
    struct Match: Decodable {
        let rule_id, kind, title, evidence, next_step: String
        let intervals: [Int]
    }
    let revision, quiet_intervals, valid_intervals: Int
    let matches: [Match]
}
struct Host: Decodable {
    let os_version, os_build, cpu_model: String?
    let physical_cores, logical_cpus: Int?
}
struct Timing: Decodable { let start_utc, end_utc, mode: String }
struct Summary: Decodable {
    let mean_package_power_w: Double?
    let package_power_mean_method: String
    let cpu_activity_percent: Double?
    let diagnostic_status: String
    let notes: [String]
}
struct Interval: Decodable, Identifiable {
    let index: Int
    var id: Int { index }
    let seconds, cpu_ms_per_s, cpu_activity_percent: Double?
    let cpu_screen: String?
    let mean_core_c7_percent, core_c7_overlap_lower_bound_percent: Double?
    let package_residency_percent: [String: Double?]
    let package_power_w: Double?
    let duplicate: Bool
    func package(_ state: String) -> Double? { package_residency_percent[state] ?? nil }
}
struct Mean: Decodable { let value: Double?; let method: String; let interval_count: Int }
struct Workload: Decodable {
    let usable_intervals, eligible_group_intervals: Int
    let means, group_means_when_listed: [String: Mean]
    let notes: [String]
}
struct Graphics: Decodable {
    struct Sample: Decodable, Identifiable {
        let index: Int
        var id: Int { index }
        let gpu_active_percent, gpu_dc6_percent: Double?
    }
    let intervals: [Sample]
    let notes: [String]
}
struct Interrupts: Decodable {
    struct Series: Decodable, Identifiable {
        struct Sample: Decodable, Identifiable {
            let index: Int
            var id: Int { index }
            let irq_per_s: Double?
            let provenance: String?
        }
        let vector: Int
        let label: String
        var id: Int { vector }
        let intervals: [Sample]?
        let mean_when_listed: Mean
        let max_interval_average_per_s: Double?
    }
    let requested: Bool
    let mapping_status: String?
    let valid_intervals: Int
    let series: [Series]
    let notes: [String]
}
struct Platform: Decodable {
    struct BroadcomWiFi: Decodable {
        let pci_id, driver: String?
        let current_power_state, max_power_state, capability_flags: String?
        let true_power_off: Bool?
    }
    struct PowerStates: Decodable {
        struct Row: Decodable { let driver: String; let current, maximum, listed_rows: Int }
        let recognized_table: Bool
        let other_rows, invalid_rows: Int
        let rows: [Row]
    }
    let requested, capture_synchronized: Bool
    let xcpm: [String: String]?
    let latency_properties: [String: [String]]?
    let driver_power_states: PowerStates?
    let pmc: [String: [String: String]?]?
    let broadcom_wifi: BroadcomWiFi?
    let selected_loaded_drivers: [String: String]?
    let notes: [String]
}
struct Battery: Decodable {
    let start_utc, end_utc: String
    let capture_synchronized: Bool
    let telemetry_error, health_error: String?
    let external_power_connected, charging: Bool?
    let voltage_v, instantaneous_current_ma, average_current_ma: Double?
    let instantaneous_discharge_w, average_discharge_w: Double?
    let condition: String?
    let cycle_count: Int?
    let maximum_capacity_percent: Double?
}
func formatted(_ value: Double?, unit: String = "", digits: Int = 2) -> String {
    guard let value = value else { return "n/a" }
    return String(format: "%.*f", digits, value) + unit
}

// Only exact saved content is sufficient to identify a duplicate here.
// File names and matching host metadata alone do not establish identity.
enum SavedCaptureIdentity {
    static func matches(_ current: Data?, _ candidate: Data?) -> Bool {
        guard let current = current, let candidate = candidate else { return false }
        return current == candidate
    }
}

// Explicit, private, non-overwriting export, mirroring the Terminal edition.
enum CaptureExportError: LocalizedError {
    case invalidPayload, oversized, alreadyExists
    var errorDescription: String? {
        switch self {
        case .invalidPayload: return "No valid capture payload to save."
        case .oversized: return "Capture exceeds the 8 MiB import limit."
        case .alreadyExists: return "That file already exists. Choose a new filename; existing files are never replaced."
        }
    }
}
enum CaptureExport {
    static let limit = 8 * 1024 * 1024
    static func save(_ capture: Capture, to url: URL) throws {
        let bytes = capture.sourceJSON
        guard !bytes.isEmpty else { throw CaptureExportError.invalidPayload }
        guard bytes.count <= limit else { throw CaptureExportError.oversized }
        // O_EXCL also refuses existing symlinks and prevents accidental input overwrite.
        let fd = url.withUnsafeFileSystemRepresentation { path -> Int32 in
            guard let path = path else { return -1 }
            return open(path, O_WRONLY | O_CREAT | O_EXCL, mode_t(0o600))
        }
        guard fd >= 0 else {
            let code = errno
            if code == EEXIST { throw CaptureExportError.alreadyExists }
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
}

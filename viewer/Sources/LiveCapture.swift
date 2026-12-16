import Foundation

// One bounded, foreground-requested job. No polling, temporary captures or password handling.
enum LiveCaptureMode: String {
    case standard, advanced
    var intervalCount: Int { self == .advanced ? 6 : 3 }
    var status: String {
        self == .advanced ? "Awaiting authorization, sampling 60 seconds or collecting snapshots…" : "Awaiting authorization or collecting 30-second capture…"
    }
}

enum LiveCaptureError: LocalizedError {
    case missingEngine, failed(Int32), oversized, invalidResult, batteryUnavailable
    var errorDescription: String? {
        switch self {
        case .missingEngine: return "Bundled capture engine is missing. Rebuild the application."
        case .failed(2): return "Live capture requires an ordinary user on Intel macOS."
        case .failed(3): return "Authorization was cancelled or the native sampler failed."
        case .failed(4): return "Capture failed or did not return the expected usable intervals."
        case .failed(let code): return "Capture engine exited with status \(code)."
        case .oversized: return "Capture exceeded the 8 MiB import limit."
        case .batteryUnavailable: return "Battery information unavailable or incomplete."
        case .invalidResult: return "The engine did not return a complete capture of the requested mode."
        }
    }
}

struct BatteryReading {
    let battery: Battery
    let bytes: Data
}

enum LiveCapture {
    static func run(engine: URL, mode: LiveCaptureMode = .standard) throws -> Capture {
        try decode(runBridge(engine: engine, argument: mode.rawValue), mode: mode)
    }

    static func battery(engine: URL) throws -> BatteryReading {
        do {
            let bytes = try runBridge(engine: engine, argument: "battery")
            return BatteryReading(battery: try decodeBattery(bytes), bytes: bytes)
        }
        catch LiveCaptureError.failed(4) { throw LiveCaptureError.batteryUnavailable }
    }

    static func decodeBattery(_ bytes: Data) throws -> Battery {
        let b = try JSONDecoder().decode(Battery.self, from: bytes)
        guard !b.capture_synchronized,
              b.external_power_connected != nil || b.charging != nil || b.voltage_v != nil ||
              b.instantaneous_current_ma != nil || b.average_current_ma != nil || b.condition != nil ||
              b.cycle_count != nil || b.maximum_capacity_percent != nil else {
            throw LiveCaptureError.batteryUnavailable
        }
        return b
    }

    private static func runBridge(engine: URL, argument: String) throws -> Data {
        guard FileManager.default.fileExists(atPath: engine.path) else { throw LiveCaptureError.missingEngine }
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        proc.arguments = ["-E", "-s", "-B", engine.path, argument]
        proc.currentDirectoryURL = engine.deletingLastPathComponent()
        proc.standardInput = FileHandle.nullDevice
        proc.standardError = FileHandle.nullDevice
        let pipe = Pipe()
        proc.standardOutput = pipe
        try proc.run()
        // Drain before waitUntilExit to avoid pipe-buffer deadlock. Retain at most 8 MiB.
        let limit = 8 * 1024 * 1024
        var bytes = Data()
        var oversized = false
        while true {
            let chunk = pipe.fileHandleForReading.availableData
            if chunk.isEmpty { break }
            if !oversized && chunk.count <= limit - bytes.count { bytes.append(chunk) }
            else { oversized = true }
        }
        proc.waitUntilExit()
        guard proc.terminationReason == .exit, proc.terminationStatus == 0 else {
            throw LiveCaptureError.failed(proc.terminationStatus)
        }
        guard !oversized else { throw LiveCaptureError.oversized }
        return bytes
    }

    static func decode(_ bytes: Data, mode: LiveCaptureMode = .standard) throws -> Capture {
        let capture = try Capture.load(bytes)
        guard capture.capture.mode == mode.rawValue, capture.intervals.count == mode.intervalCount,
              capture.intervals.allSatisfy({ !$0.duplicate }) else { throw LiveCaptureError.invalidResult }
        return capture
    }
}

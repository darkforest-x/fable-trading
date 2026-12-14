import Foundation

/// The only data leaving the app for review. No symbol, absolute price, timestamp,
/// account, free-form text, chart screenshot or settings are included.
struct RadarFeatures: Codable, Equatable {
    let id: Int
    let side: Int
    let cloudOnly: Bool
    let confirmed: Bool
    let hours: Int
    let cloud: [Int]
    let changeBP: [Int]
    let zoneDistanceBP: Int?
    let gap: Bool
    let trendline: Bool

    init(_ observation: RadarObservation, id: Int) {
        self.id = id
        side = observation.isLong ? 1 : -1
        cloudOnly = observation.cloudOnly
        confirmed = observation.stage == .msbConfirmed
        hours = observation.period == .h12 ? 12 : 1
        cloud = observation.clouds
        changeBP = observation.movesBP
        gap = observation.hasGap
        trendline = observation.hasTrendline
        if let low = observation.zoneLow, let high = observation.zoneHigh, low > 0,
           high >= low, observation.lastClose > 0 {
            let close = observation.lastClose
            let edge = min(high, max(low, close))
            zoneDistanceBP = Int(min(1_000_000, (abs(edge / close - 1) * 10000).rounded()))
        } else {
            zoneDistanceBP = nil
        }
    }
}

enum RadarReview {
    static let maxRows = 6
    enum Failure: Error { case missingCLI, timedOut, unavailable, invalid }
    struct Decision: Codable {
        let picks: [Int]
    }

    static func shortlist(_ rows: [RadarObservation]) -> [RadarObservation] {
        var seen = Set<String>()
        return Array(rows.filter(\.reviewable).sorted(by: RadarObservation.ranked)
            .filter { seen.insert($0.symbol).inserted }.prefix(maxRows))
    }

    static func prompt(_ rows: [RadarObservation]) throws -> String {
        guard !rows.isEmpty, rows.count <= maxRows, rows.allSatisfy(\.reviewable) else { throw Failure.invalid }
        let encoder = JSONEncoder()
        encoder.outputFormatting = .sortedKeys
        let data = try encoder.encode(rows.enumerated().map { RadarFeatures($0.element, id: $0.offset + 1) })
        return """
        Rank up to 3 anonymized market observations for manual chart inspection only. No tools.
        Return only their integer ids, best first. An empty list is valid and preferred if weak.
        side and EMA20/50 cloud use 1 up, -1 down. cloud and close-to-close changeBP arrays
        are 12h,4h,1h,15m. hours is the setup timeframe. confirmed means a structure break,
        still waiting for retest. cloudOnly means contact with an hourly EMA band only, no model signal.
        Otherwise the structure is only developing. Prefer coherent
        higher timeframes, price near zone, confirming lower timeframe, gap or trendline support.
        Downrank chasing extended moves or conflict. Never infer fills or generate trade instructions.
        \(String(decoding: data, as: UTF8.self))
        """
    }

    static func validate(_ data: Data, rows: [RadarObservation]) throws -> [String] {
        let picks = try JSONDecoder().decode(Decision.self, from: data).picks
        guard picks.count <= 3, Set(picks).count == picks.count,
              picks.allSatisfy({ $0 > 0 && $0 <= rows.count && rows[$0 - 1].reviewable })
        else { throw Failure.invalid }
        return picks.map { rows[$0 - 1].id }
    }

    private static let schema = """
    {"type":"object","properties":{"picks":{"type":"array","items":{"type":"integer"}}},
     "additionalProperties":false,"required":["picks"]}
    """

    static func review(_ rows: [RadarObservation]) async throws -> [String] {
        try Task.checkCancellation()
        let input = try prompt(rows)
        let fs = FileManager.default
        let paths = [
            "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex",
            "/Applications/Codex.app/Contents/Resources/codex",
            "/opt/homebrew/bin/codex", "/usr/local/bin/codex",
        ]
        guard let path = paths.first(where: fs.isExecutableFile(atPath:)) else { throw Failure.missingCLI }
        let folder = fs.temporaryDirectory.appendingPathComponent("spike-radar-" + UUID().uuidString)
        try fs.createDirectory(at: folder, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        defer { try? fs.removeItem(at: folder) }
        let shape = folder.appendingPathComponent("shape.json")
        let output = folder.appendingPathComponent("decision.json")
        try Data(schema.utf8).write(to: shape)
        let pipe = Pipe()
        let process = Process()
        process.executableURL = URL(fileURLWithPath: path)
        process.currentDirectoryURL = folder
        process.standardInput = pipe
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        process.environment = ProcessInfo.processInfo.environment.filter {
            ["HOME", "USER", "LANG", "TMPDIR", "PATH", "CODEX_HOME", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY"].contains($0.key)
        }
        process.arguments = [
            "exec", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config", "--sandbox", "read-only",
            "--disable", "shell_tool", "--disable", "apps", "--disable", "plugins", "--disable", "hooks",
            "--disable", "multi_agent", "-c", "web_search=\"disabled\"", "-c", "project_doc_max_bytes=0",
            "--model", "gpt-6-luna", "-c", "model_reasoning_effort=\"max\"",
            "--color", "never", "--output-schema", shape.path, "-o", output.path, "-"
        ]
        try Task.checkCancellation()
        try process.run()
        defer { if process.isRunning { process.terminate() } }
        try pipe.fileHandleForWriting.write(contentsOf: Data(input.utf8))
        try pipe.fileHandleForWriting.close()
        let timeout = ContinuousClock.now.advanced(by: .seconds(60))
        while process.isRunning {
            guard ContinuousClock.now < timeout else { throw Failure.timedOut }
            try await Task.sleep(for: .milliseconds(150))
        }
        try Task.checkCancellation()
        guard process.terminationStatus == 0, let data = try? Data(contentsOf: output) else {
            throw Failure.unavailable
        }
        return try validate(data, rows: rows)
    }
}

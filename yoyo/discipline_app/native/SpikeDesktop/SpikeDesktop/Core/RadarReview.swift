import Foundation
import os

/// Anonymous features for the lightweight batch. No symbol, absolute price, timestamp,
/// account, free-form text, chart screenshot or settings are included.
struct RadarFeatures: Equatable {
    let line: String

    init(_ row: RadarObservation) {
        let e = row.evidence
        let stage = row.cloudOnly ? "C" : e.manualOnly ? "X" : row.stage == .msbConfirmed ? "B" : "W"
        let side = row.isLong ? "+" : "-"
        let clouds = row.clouds.map { $0 == 1 ? "U" : $0 == -1 ? "D" : "?" }.joined()
        var distance: Int?
        if let low = row.zoneLow, let high = row.zoneHigh, low > 0, high >= low, row.lastClose > 0 {
            let edge = min(high, max(low, row.lastClose))
            distance = Int(exactly: ((row.lastClose / edge - 1) * 10000).rounded())
        }
        var fields: [Int?] = row.movesBP.map { Optional($0) }
        fields += [distance, e.relativeBP, e.rangePosition]
        if !row.cloudOnly {
            fields += [Self.modelCode(row.kind), row.period == .h12 ? 12 : 1, row.score,
                       row.hasGap ? 1 : 0, row.hasTrendline ? 1 : 0, e.outsideRun]
        }
        if row.cloudOnly || row.kind == .m3a || row.kind == .m3b {
            fields += [e.fan4, e.fan1, e.contacts, e.flip ? 1 : 0, e.breakVolumePct,
                       e.returnVolumePct, e.microBreak ? 1 : 0]
        }
        let values = fields.map { $0.map(String.init) ?? "?" }.joined(separator: ",")
        line = stage + side + clouds + (row.canPrioritize ? "* " : " ") + values
    }

    private static func modelCode(_ kind: PlaybookModelKind) -> Int {
        switch kind {
        case .m1a, .m1b: return 1
        case .m1c, .m1d: return 2
        case .m2a, .m2d: return 3
        case .m3a, .m3b: return 4
        case .m4a, .m4b: return 5
        case .none: return 0
        }
    }
}

enum RadarReview {
    static let model = "gpt-6-luna"
    static let effort = "max"
    static let batchSize = 42
    private static let logger = Logger(subsystem: "com.spike.desktop", category: "RadarReview")

    enum Stage: String {
        case startup, awaitingReply, finishing

        // Measured from launch, not reset per event. Only an active turn gets grace.
        var deadlineSeconds: Int { self == .startup ? 180 : 240 }

        var description: String {
            switch self {
            case .startup: return "启动"
            case .awaitingReply: return "等待回复"
            case .finishing: return "收尾"
            }
        }
    }

    struct Timeout: Error { let stage: Stage }

    // The only retained diagnostic is a stage name. Never log raw CLI events,
    // credentials, prompts, thread IDs or market features.
    final class Progress: Sendable {
        private struct State {
            var pending = Data()
            var stage = Stage.startup
        }
        private let state = OSAllocatedUnfairLock(initialState: State())
        var stage: Stage { state.withLock { $0.stage } }
        func ingest(_ data: Data) {
            state.withLock { state in
                state.pending.append(data)
                while let end = state.pending.firstIndex(of: 10) {
                    let line = state.pending.prefix(upTo: end)
                    defer { state.pending.removeSubrange(...end) }
                    guard let event = try? JSONSerialization.jsonObject(with: line) as? [String: Any] else { continue }
                    switch event["type"] as? String {
                    case "turn.started": state.stage = .awaitingReply
                    case "turn.completed": state.stage = .finishing
                    default: break
                    }
                }
                if state.pending.count > 65536 { state.pending.removeAll() }
            }
        }
    }

    static func merge(_ parts: [Result], ranked: [RadarObservation]) -> Result {
        // Additional nominations remain visible in tracking, never silently dropped.
        if parts.count == 1 { return parts[0] }
        let nominations = Set(parts.flatMap(\.picks))
        let ids = ranked.map(\.id)
        let picks = Array(ids.filter(nominations.contains).prefix(3))
        let watch = Set(parts.flatMap(\.watch)).union(nominations).subtracting(picks)
        let deferred = Set(parts.flatMap(\.deferred))
        return Result(picks: picks, watch: ids.filter(watch.contains), deferred: ids.filter(deferred.contains))
    }

    enum Failure: Error { case missingCLI, timedOut, unavailable, invalid }
    private struct Decision: Decodable {
        let picks: [Int]
        let watch: [Int]
        let deferIDs: [Int]
    }

    struct Result: Equatable {
        let picks: [String]
        let watch: [String]
        let deferred: [String]
        var order: [String] { picks + watch + deferred }

        func covers(_ rows: [RadarObservation]) -> Bool {
            let eligible = Set(rows.filter(\.canPrioritize).map(\.id))
            return order.count == rows.count && Set(order).count == order.count &&
                Set(order) == Set(rows.map(\.id)) && picks.count <= 3 &&
                Set(picks).count == picks.count && Set(picks).isSubset(of: eligible)
        }
    }

    static func candidates(_ rows: [RadarObservation]) -> [RadarObservation] {
        var seen = Set<String>()
        return rows.filter(\.reviewable).sorted(by: RadarObservation.ranked)
            .filter { seen.insert($0.id).inserted }
    }

    static func prompt(_ rows: [RadarObservation]) throws -> String {
        guard !rows.isEmpty, rows.allSatisfy(\.reviewable), Set(rows.map(\.id)).count == rows.count
        else { throw Failure.invalid }
        let matrix = rows.enumerated().map { "\($0.offset + 1) \(RadarFeatures($0.element).line)" }
        var rules = """
        Classify each row independently for manual inspection in one pass. No tools, trades or explanations.
        Put each id 1...\(rows.count) exactly once in picks (0-3 starred rows only; [] if weak), watch (developing
        with supporting evidence) or deferIDs (weak/conflicted/insufficient). No sorting within groups.
        id stage +/-side EMA20/50 trends U/D 12h,4h,1h,15m (* priority eligible). ? unknown.
        Values: close changes bp same order, signed zone gap bp, 1h excess vs benchmark bp,
        range position (0 low,1000 high,-618/1618 extensions).
        """
        if rows.contains(where: { !$0.cloudOnly }) {
            rules += """

            W developing, B structure broken awaiting retest, X outside consolidation (never pick).
            Non-C append model(1 continuation sweep,2 reversal sweep,3 trendline,4 cloud,5 divergence),
            scope hours(1 weekly,12 monthly),V3 quality,pre-sweep gap,4h line,prior outside closes.
            Prefer coherent confirmed structure near retest. Avoid chasing.
            """
        }
        if rows.contains(where: { $0.cloudOnly || $0.kind == .m3a || $0.kind == .m3b }) {
            rules += """

            C is hourly contact ONLY, no entry. C and model 4 append: 4h and 1h slopes (2 expanding aligned,
            1 aligned,-1 conflict,0 unknown),returns since break,held pivot flip,break/prior volume %,
            return/break volume %,later 15m swing restart. Favor both expanding, first/second
            lower-volume retest at flipped pivot then restart. Incomplete setups at most watch.
            """
        }
        if !rows.contains(where: \.canPrioritize) { rules += "\nNo stars. picks must be empty." }
        return rules + "\n" + matrix.joined(separator: "\n")
    }

    static func validate(_ data: Data, rows: [RadarObservation]) throws -> Result {
        guard let decision = try? JSONDecoder().decode(Decision.self, from: data),
              rows.allSatisfy(\.reviewable), !rows.isEmpty else { throw Failure.invalid }
        let all = decision.picks + decision.watch + decision.deferIDs
        guard all.count == rows.count, Set(all) == Set(1...rows.count) else { throw Failure.invalid }
        // Preserve the evidence-based input order within each group. Never sort by ticker.
        func ids(_ indices: [Int]) -> [String] { indices.sorted().map { rows[$0 - 1].id } }
        let result = Result(picks: ids(decision.picks), watch: ids(decision.watch), deferred: ids(decision.deferIDs))
        guard result.covers(rows) else { throw Failure.invalid }
        return result
    }

    private static let schema = """
    {"type":"object","properties":{"picks":{"type":"array","items":{"type":"integer"}},
     "watch":{"type":"array","items":{"type":"integer"}},"deferIDs":{"type":"array","items":{"type":"integer"}}},
     "additionalProperties":false,"required":["picks","watch","deferIDs"]}
    """

    static func review(_ rows: [RadarObservation]) async throws -> Result {
        try Task.checkCancellation()
        let data = try await run(input: prompt(rows), schema: schema, model: model, effort: effort)
        return try validate(data, rows: rows)
    }

    static func arguments(model: String, effort: String, schema: URL, output: URL, image: URL?) -> [String] {
        var args = [
            "exec", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config", "--sandbox", "read-only",
            "--disable", "shell_tool", "--disable", "apps", "--disable", "plugins", "--disable", "hooks",
            "--disable", "multi_agent", "-c", "web_search=\"disabled\"", "-c", "project_doc_max_bytes=0",
            "--model", model, "-c", "model_reasoning_effort=\"\(effort)\""
        ]
        if let image { args += ["--image", image.path] }
        else { args.append("--json") }
        return args + ["--color", "never", "--output-schema", schema.path, "-o", output.path, "-"]
    }

    static func run(input: String, schema: String, model: String, effort: String, png: Data? = nil) async throws -> Data {
        try Task.checkCancellation()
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
        let events = Pipe()
        let progress = Progress()
        if png == nil {
            process.standardOutput = events
            events.fileHandleForReading.readabilityHandler = { reader in
                let data = reader.availableData
                if data.isEmpty { reader.readabilityHandler = nil }
                else { progress.ingest(data) }
            }
        } else {
            process.standardOutput = FileHandle.nullDevice
        }
        defer { events.fileHandleForReading.readabilityHandler = nil }
        process.standardError = FileHandle.nullDevice
        process.environment = ProcessInfo.processInfo.environment.filter {
            ["HOME", "USER", "LANG", "TMPDIR", "PATH", "CODEX_HOME", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY"].contains($0.key)
        }
        let image = try png.map { data in
            guard !data.isEmpty else { throw Failure.invalid }
            let url = folder.appendingPathComponent("frames.png")
            try data.write(to: url)
            return url
        }
        process.arguments = arguments(model: model, effort: effort, schema: shape, output: output, image: image)
        try Task.checkCancellation()
        try process.run()
        defer { if process.isRunning { process.terminate() } }
        try pipe.fileHandleForWriting.write(contentsOf: Data(input.utf8))
        try pipe.fileHandleForWriting.close()
        let started = ContinuousClock.now
        while process.isRunning {
            let stage = progress.stage
            let limit = png == nil ? stage.deadlineSeconds : 300
            guard ContinuousClock.now < started.advanced(by: .seconds(limit)) else {
                if png != nil { throw Failure.timedOut }
                logger.error("Batch timed out during \(stage.rawValue, privacy: .public)")
                throw Timeout(stage: stage)
            }
            try await Task.sleep(for: .milliseconds(150))
        }
        try Task.checkCancellation()
        if png == nil {
            let seconds = started.duration(to: .now).components.seconds
            logger.info("Batch CLI exited \(process.terminationStatus, privacy: .public) after \(seconds, privacy: .public)s")
        }
        guard process.terminationStatus == 0, let data = try? Data(contentsOf: output) else {
            throw Failure.unavailable
        }
        return data
    }
}

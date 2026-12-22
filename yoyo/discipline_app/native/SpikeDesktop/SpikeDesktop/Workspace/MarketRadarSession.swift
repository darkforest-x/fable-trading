import Foundation
import Observation

extension ChartTabState {
    var blocksMarketRadar: Bool {
        barReplayActive || barReplayPicking || barReplayLoading || replayLoading || replayPayload != nil
    }
}

struct MarketRadarHistoryEntry: Identifiable, Codable, Equatable, Sendable {
    let id: UUID
    let asOf: Date
    let symbol: String?
    let checked: Int
    let reviewed: Int
    let pickCount: Int
    let answerCount: Int
    let picks: [String]
}

private struct MarketRadarStoredPinned: Codable {
    let rows: [RadarObservation]
    let clouds: [Int]
    let range: PlaybookV3MotherRange?
}

private struct MarketRadarStoredBatch: Codable {
    let entry: MarketRadarHistoryEntry
    let watchlistCount: Int
    let queue: [String]
    let processed: Int
    let unavailable: [String]
    let pinned: [String: MarketRadarStoredPinned]
    let rows: [RadarObservation]
    let picks: [String]
    let reviewed: [String]
    let tracking: [String]
    let settings: IndicatorSettings?
    let answers: [String: RadarDeepReview.Answer]
    var frameFiles: [String: String]
    let chunkSize: Int
}

private struct MarketRadarStoredSingle: Codable {
    let entry: MarketRadarHistoryEntry
    let row: RadarObservation
    let answer: RadarDeepReview.Answer
    var frameFile: String?
}

private struct MarketRadarStoredSnapshot: Codable {
    let version: Int
    var batch: MarketRadarStoredBatch?
    var single: MarketRadarStoredSingle?
}

/// Disk work runs on an actor; candle frames stay in separate per-symbol files.
private actor MarketRadarHistoryStore {
    // SwiftUI can create more than one window. Serialize updates to the shared index.
    static let shared: MarketRadarHistoryStore = {
        let support = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first ??
            FileManager.default.temporaryDirectory
        let root = support.appendingPathComponent(Bundle.main.bundleIdentifier ?? "com.spike.desktop", isDirectory: true)
            .appendingPathComponent("MarketRadarHistory", isDirectory: true)
        return MarketRadarHistoryStore(root: root)
    }()

    private struct Index: Codable { var entries: [MarketRadarHistoryEntry] }
    private let root: URL
    private let files = FileManager.default

    init(root: URL) { self.root = root }

    func entries() throws -> [MarketRadarHistoryEntry] {
        let url = root.appendingPathComponent("index.json")
        guard files.fileExists(atPath: url.path) else { return [] }
        let data = try Data(contentsOf: url)
        return try Self.decoder().decode(Index.self, from: data).entries.sorted { $0.asOf > $1.asOf }
    }

    func snapshot(_ id: UUID) throws -> MarketRadarStoredSnapshot {
        let url = folder(id).appendingPathComponent("snapshot.json")
        return try Self.decoder().decode(MarketRadarStoredSnapshot.self, from: Data(contentsOf: url))
    }

    func frames(_ id: UUID, file: String) throws -> [[Candle]] {
        guard !file.contains("/") && !file.contains("\\") else { throw CocoaError(.fileReadInvalidFileName) }
        let url = folder(id).appendingPathComponent("frames", isDirectory: true).appendingPathComponent(file)
        let encoded = try NSData(contentsOf: url, options: []).decompressed(using: .lzfse)
        return try PropertyListDecoder().decode([[Candle]].self, from: encoded as Data)
    }

    func save(_ snapshot: MarketRadarStoredSnapshot, frames: [String: [[Candle]]]) throws -> [MarketRadarHistoryEntry] {
        guard let id = snapshot.batch?.entry.id ?? snapshot.single?.entry.id else {
            throw CocoaError(.coderInvalidValue)
        }
        try files.createDirectory(at: root, withIntermediateDirectories: true)
        var stored = snapshot
        let destination = folder(id)
        let isNew = !files.fileExists(atPath: destination.path)
        let writeFolder = isNew ? root.appendingPathComponent(".pending-\(UUID().uuidString)", isDirectory: true) : destination
        if isNew { try files.createDirectory(at: writeFolder, withIntermediateDirectories: false) }
        do {
            let frameFolder = writeFolder.appendingPathComponent("frames", isDirectory: true)
            try files.createDirectory(at: frameFolder, withIntermediateDirectories: true)
            if var batch = stored.batch {
                for (symbol, values) in frames {
                    let name = batch.frameFiles[symbol] ?? "\(UUID().uuidString).plist.lzfse"
                    batch.frameFiles[symbol] = name
                    let url = frameFolder.appendingPathComponent(name)
                    if isNew || !files.fileExists(atPath: url.path) {
                        try Self.encodeFrames(values).write(to: url, options: .atomic)
                    }
                }
                stored.batch = batch
            }
            if var single = stored.single, let values = frames.values.first {
                let name = single.frameFile ?? "\(UUID().uuidString).plist.lzfse"
                try Self.encodeFrames(values).write(to: frameFolder.appendingPathComponent(name), options: .atomic)
                // A single archive uses its row's symbol as the sole frame key.
                single.frameFile = name
                stored.single = single
            }
            try Self.encoder().encode(stored).write(to: writeFolder.appendingPathComponent("snapshot.json"), options: .atomic)
            if isNew { try files.moveItem(at: writeFolder, to: destination) }
            guard let entry = stored.batch?.entry ?? stored.single?.entry else { throw CocoaError(.coderInvalidValue) }
            return try upsert(entry)
        } catch {
            if isNew {
                try? files.removeItem(at: writeFolder)
                try? files.removeItem(at: destination)
            }
            throw error
        }
    }

    func delete(_ id: UUID) throws -> [MarketRadarHistoryEntry] {
        let updated = try entries().filter { $0.id != id }
        let directory = folder(id)
        if files.fileExists(atPath: directory.path) { try files.removeItem(at: directory) }
        try writeIndex(updated)
        return updated
    }

    private func upsert(_ entry: MarketRadarHistoryEntry) throws -> [MarketRadarHistoryEntry] {
        var updated = try entries().filter { $0.id != entry.id }
        updated.insert(entry, at: 0)
        updated.sort { $0.asOf > $1.asOf }
        try writeIndex(updated)
        return updated
    }

    private func writeIndex(_ entries: [MarketRadarHistoryEntry]) throws {
        try files.createDirectory(at: root, withIntermediateDirectories: true)
        let data = try Self.encoder().encode(Index(entries: entries))
        try data.write(to: root.appendingPathComponent("index.json"), options: .atomic)
    }

    private func folder(_ id: UUID) -> URL { root.appendingPathComponent(id.uuidString, isDirectory: true) }

    private static func encoder() -> JSONEncoder {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]
        encoder.dateEncodingStrategy = .millisecondsSince1970
        encoder.nonConformingFloatEncodingStrategy = .convertToString(
            positiveInfinity: "Infinity", negativeInfinity: "-Infinity", nan: "NaN")
        return encoder
    }

    private static func encodeFrames(_ frames: [[Candle]]) throws -> Data {
        let encoder = PropertyListEncoder()
        encoder.outputFormat = .binary
        return try (encoder.encode(frames) as NSData).compressed(using: .lzfse) as Data
    }

    private static func decoder() -> JSONDecoder {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .millisecondsSince1970
        decoder.nonConformingFloatDecodingStrategy = .convertFromString(
            positiveInfinity: "Infinity", negativeInfinity: "-Infinity", nan: "NaN")
        return decoder
    }
}

/// One explicit scan owns one snapshot. Anonymous responses commit in bounded chunks.
@MainActor @Observable
final class MarketRadarSession {
    private static let autoKey = "marketRadar.analyzeOnOpen"
    @ObservationIgnored private let preferences: UserDefaults
    @ObservationIgnored private let historyStore: MarketRadarHistoryStore?
    @ObservationIgnored private var historyLoadTask: Task<Void, Never>?
    @ObservationIgnored private var deferredAutoAnalyzeStore: WorkspaceStore?
    @ObservationIgnored private var startedAutomatically = false
    var autoAnalyze: Bool {
        didSet {
            preferences.set(autoAnalyze, forKey: Self.autoKey)
            if !autoAnalyze && startedAutomatically && phase != nil { stop() }
        }
    }

    typealias HistoryEntry = MarketRadarHistoryEntry
    private(set) var history: [HistoryEntry] = []
    private(set) var selectedHistoryID: UUID?
    private(set) var historyError: String?
    private(set) var historyLoading = false
    var historySaving: Bool { historyWriteCount > 0 }
    private var viewingHistory = false
    @ObservationIgnored private var historyRequestID = UUID()
    private var historyWriteCount = 0

    init(preferences: UserDefaults? = nil, historyDirectory: URL? = nil) {
        let testing = ProcessInfo.processInfo.environment["XCTestConfigurationFilePath"] != nil ||
            ProcessInfo.processInfo.environment["XCTestBundlePath"] != nil
        if let preferences {
            self.preferences = preferences
        } else if testing, let isolated = UserDefaults(suiteName: "MarketRadarSession.\(UUID().uuidString)") {
            self.preferences = isolated
        } else {
            self.preferences = .standard
        }
        if let historyDirectory {
            self.historyStore = MarketRadarHistoryStore(root: historyDirectory)
        } else if testing {
            self.historyStore = nil
        } else {
            self.historyStore = .shared
        }
        self.autoAnalyze = self.preferences.bool(forKey: Self.autoKey)
        self.historyLoading = self.historyStore != nil
        if self.historyStore != nil {
            self.historyLoadTask = Task { [weak self] in await self?.restoreLatestOnLaunch() }
        }
    }

    private(set) var visible = false
    // A refresh builds a replacement. Only a completed scan supersedes the displayed snapshot.
    private struct Batch {
        var watchlistCount = 0
        var queue: [String] = []
        var processed = 0
        var unavailable = Set<String>()
        var pinnedResults: [String: RadarInspection] = [:]
        var asOf: Date?
        var rows: [RadarObservation] = []
        var picks: [String] = []
        var reviewed = Set<String>()
        var tracking = Set<String>()
        var settings: IndicatorSettings?
        var frames: [String: [[Candle]]] = [:]
        var frameFiles: [String: String] = [:]
        var answers: [String: RadarDeepReview.Answer] = [:]
        var failure: String?
        var completed: [RadarReview.Result] = []
        var chunkSize = RadarReview.batchSize
        var historyID: UUID?
    }
    private var batch = Batch()
    @ObservationIgnored private var previous: Batch?
    @ObservationIgnored private var returnBatch: Batch?
    @ObservationIgnored private var returnSelection: UUID?
    @ObservationIgnored private var returnMessage: String?
    var canReturnToLatest: Bool { viewingHistory }
    // A newer scan may stall on its first response. Keep its exact inputs available
    // for an explicit resume without hiding the last successful snapshot.
    private var interrupted: Batch?
    private(set) var reused = false
    var watchlistCount: Int { batch.watchlistCount }
    var queue: [String] { batch.queue }
    var processed: Int { batch.processed }
    var unavailable: Set<String> { batch.unavailable }
    var pinnedResults: [String: RadarInspection] { batch.pinnedResults }
    var checked: Int { processed - unavailable.count }
    var asOf: Date? { batch.asOf }
    var rows: [RadarObservation] { batch.rows }
    var picks: [String] { batch.picks }
    var reviewed: Set<String> { batch.reviewed }
    var tracking: Set<String> { batch.tracking }

    func isHistorical(at date: Date) -> Bool {
        guard let asOf else { return false }
        return floor(date.timeIntervalSince1970 / 900) != floor(asOf.timeIntervalSince1970 / 900)
    }

    private(set) var message: String?
    private(set) var phase: String?
    private(set) var reviewInProgress = false
    @ObservationIgnored private var task: Task<Void, Never>?
    @ObservationIgnored private var cached: (features: [String: RadarFeatures], result: RadarReview.Result, interval: Double)?

    var building: Bool {
        guard let cut = asOf?.timeIntervalSince1970 else { return false }
        return cut < SpikeCloudV19Engine.nyMondayBounds(for: cut).ready
    }
    var reviewableCount: Int { rows.filter(\.reviewable).count }
    var selected: [RadarObservation] { picks.compactMap { id in rows.first { $0.id == id } } }

    // Display groups never affect the anonymous review batch.
    enum Group: String, CaseIterable {
        case tracking = "AI 跟踪"
        case deferred = "AI 暂缓"
        case outside = "区间外 · 单列待核"
        case local = "仅本地 · 未复核"
        case history = "已触发 · 仅回看"
    }

    var foldedRows: [Group: [RadarObservation]] {
        var groups = [Group: [RadarObservation]]()
        for row in rows where !picks.contains(row.id) {
            let group: Group
            if !row.reviewable { group = .history }
            else if row.evidence.manualOnly { group = .outside }
            else if tracking.contains(row.id) { group = .tracking }
            else if reviewed.contains(row.id) { group = .deferred }
            else { group = .local }
            groups[group, default: []].append(row)
        }
        return groups
    }

    private func restoreLatestOnLaunch() async {
        guard let historyStore else { historyLoading = false; return }
        var skippedUnreadableBatch = false
        do {
            let entries = try await historyStore.entries()
            history = entries
            for entry in entries where entry.symbol == nil {
                do {
                    let archive = try await historyStore.snapshot(entry.id)
                    guard archive.version == 1, let saved = archive.batch, saved.entry.id == entry.id else {
                        throw CocoaError(.coderReadCorrupt)
                    }
                    batch = makeBatch(saved)
                    selectedHistoryID = entry.id
                    break
                } catch {
                    skippedUnreadableBatch = true
                }
            }
            historyError = skippedUnreadableBatch ? "有一条历史记录无法读取，已跳过。" : nil
        } catch {
            historyError = "历史记录索引无法读取。"
        }
        historyLoading = false
        historyLoadTask = nil
        if let store = deferredAutoAnalyzeStore {
            deferredAutoAnalyzeStore = nil
            if visible { automaticallyAnalyzeIfNeeded(store: store) }
        }
    }

    private func makeBatch(_ saved: MarketRadarStoredBatch) -> Batch {
        let pinned = saved.pinned.mapValues {
            RadarInspection(rows: $0.rows, clouds: $0.clouds, frames: [], range: $0.range)
        }
        let candidates = saved.rows.filter(\.reviewable).map(\.id)
        let picks = saved.picks.filter(candidates.contains)
        let tracking = saved.tracking.filter(candidates.contains)
        let deferred = candidates.filter { !picks.contains($0) && !tracking.contains($0) }
        let complete = candidates.count == saved.reviewed.count
        let results = complete && !candidates.isEmpty
            ? [RadarReview.Result(picks: picks, watch: tracking, deferred: deferred)] : []
        return Batch(watchlistCount: saved.watchlistCount, queue: saved.queue, processed: saved.processed,
                     unavailable: Set(saved.unavailable), pinnedResults: pinned, asOf: saved.entry.asOf,
                     rows: saved.rows, picks: saved.picks, reviewed: Set(saved.reviewed), tracking: Set(saved.tracking),
                     settings: saved.settings, frames: [:], frameFiles: saved.frameFiles, answers: saved.answers,
                     failure: nil, completed: results, chunkSize: saved.chunkSize, historyID: saved.entry.id)
    }

    private func makeStoredBatch(id: UUID) -> MarketRadarStoredBatch? {
        guard let cut = batch.asOf, batch.processed > 0, batch.failure == nil else { return nil }
        for symbol in batch.frames.keys where batch.frameFiles[symbol] == nil {
            batch.frameFiles[symbol] = "\(UUID().uuidString).plist.lzfse"
        }
        let prioritySymbols = batch.picks.compactMap { itemID in batch.rows.first { $0.id == itemID }?.symbol }
        let entry = MarketRadarHistoryEntry(id: id, asOf: cut, symbol: nil, checked: checked,
            reviewed: batch.reviewed.count, pickCount: batch.picks.count, answerCount: batch.answers.count,
            picks: prioritySymbols)
        let pinned = batch.pinnedResults.mapValues {
            MarketRadarStoredPinned(rows: $0.rows, clouds: $0.clouds, range: $0.range)
        }
        return MarketRadarStoredBatch(entry: entry, watchlistCount: batch.watchlistCount,
            queue: batch.queue, processed: batch.processed, unavailable: batch.unavailable.sorted(), pinned: pinned,
            rows: batch.rows, picks: batch.picks, reviewed: batch.reviewed.sorted(), tracking: batch.tracking.sorted(),
            settings: batch.settings, answers: batch.answers, frameFiles: batch.frameFiles, chunkSize: batch.chunkSize)
    }

    private func persistBatchHistory() {
        let id = batch.historyID ?? UUID()
        guard historyStore != nil, let saved = makeStoredBatch(id: id) else { return }
        batch.historyID = id
        persist(.init(version: 1, batch: saved, single: nil), frames: batch.frames)
    }

    private func persistSingleHistory(row: RadarObservation, cut: Date, frames: [[Candle]],
                                      answer: RadarDeepReview.Answer) {
        guard frames.count == MarketRadar.periods.count else { return }
        let entry = HistoryEntry(id: UUID(), asOf: cut, symbol: row.symbol, checked: 1, reviewed: 1,
                                 pickCount: 0, answerCount: 1, picks: [row.symbol])
        let saved = MarketRadarStoredSingle(entry: entry, row: row, answer: answer,
                                            frameFile: "\(UUID().uuidString).plist.lzfse")
        persist(.init(version: 1, batch: nil, single: saved), frames: [row.symbol: frames])
    }

    private func persist(_ archive: MarketRadarStoredSnapshot, frames: [String: [[Candle]]]) {
        guard let historyStore else { return }
        historyWriteCount += 1
        Task {
            defer { historyWriteCount -= 1 }
            await historyLoadTask?.value
            do {
                history = try await historyStore.save(archive, frames: frames)
                historyError = nil
                if let saved = archive.batch, batch.historyID == saved.entry.id {
                    selectedHistoryID = saved.entry.id
                } else if let saved = archive.single, detail?.item == saved.row, detail?.cut == saved.entry.asOf {
                    detailHistoryID = saved.entry.id
                }
            } catch {
                historyError = "历史记录保存失败，当前分析仍保留在本次会话中。"
            }
        }
    }

    /// Selects a stored batch or opens a stored single-symbol answer without fetching data.
    func showHistory(_ id: UUID) {
        guard phase == nil, let entry = history.first(where: { $0.id == id }), let historyStore else { return }
        if let symbol = entry.symbol {
            dismissDetail()
            historyLoading = true
            loadingSymbol = symbol
            detailHistoryID = id
            let request = historyRequestID
            detailTask = Task { [weak self] in
                guard let self else { return }
                do {
                    let archive = try await historyStore.snapshot(id)
                    guard archive.version == 1, let saved = archive.single, saved.entry.id == id,
                          saved.row.symbol == symbol, let file = saved.frameFile else {
                        throw CocoaError(.coderReadCorrupt)
                    }
                    let frames = try await historyStore.frames(id, file: file)
                    guard self.historyRequestID == request else { return }
                    self.historyLoading = false
                    self.loadingSymbol = nil
                    self.historyError = nil
                    self.render(saved.row, cut: saved.entry.asOf, frames: frames,
                                answer: saved.answer, independent: true)
                    self.detailHistoryID = id
                } catch {
                    guard self.historyRequestID == request else { return }
                    self.historyLoading = false
                    self.loadingSymbol = nil
                    self.loadingError = "历史单币数据无法读取。"
                    self.historyError = "历史单币记录无法读取。"
                }
            }
            return
        }
        if returnSelection == id, returnBatch != nil {
            showLatest()
        } else if selectedHistoryID != id {
            loadBatch(id, browsing: true)
        }
    }

    // Commit the selection only after decoding; unreadable records remain deletable.
    private func loadBatch(_ id: UUID, browsing: Bool) {
        guard let historyStore else { return }
        dismissDetail()
        historyLoading = true
        let request = historyRequestID
        Task { [weak self] in
            do {
                let archive = try await historyStore.snapshot(id)
                guard archive.version == 1, let saved = archive.batch, saved.entry.id == id else {
                    throw CocoaError(.coderReadCorrupt)
                }
                guard let self, self.historyRequestID == request else { return }
                if browsing && !self.viewingHistory {
                    self.returnBatch = self.batch.asOf == nil ? nil : self.batch
                    self.returnSelection = self.selectedHistoryID
                    self.returnMessage = self.message
                }
                self.viewingHistory = browsing
                self.batch = self.makeBatch(saved)
                self.message = nil
                self.reused = false
                self.selectedHistoryID = id
                self.historyLoading = false
                self.historyError = nil
            } catch {
                guard let self, self.historyRequestID == request else { return }
                self.historyLoading = false
                self.historyError = "历史自选分析无法读取，已保留原列表。"
            }
        }
    }

    /// Preserve even a partial scan that the user can resume after viewing history.
    func showLatest() {
        guard phase == nil else { return }
        dismissDetail()
        if let returnBatch {
            batch = returnBatch
            selectedHistoryID = returnSelection
            message = returnMessage
            self.returnBatch = nil
            returnSelection = nil
            returnMessage = nil
            viewingHistory = false
            historyError = nil
        } else if let latest = history.first(where: { $0.symbol == nil }) {
            loadBatch(latest.id, browsing: false)
        }
    }

    func deleteHistory(_ id: UUID) {
        guard phase == nil, !historySaving, let historyStore,
              let removed = history.first(where: { $0.id == id }) else { return }
        if detailHistoryID == id { dismissDetail() }
        historyWriteCount += 1
        Task {
            defer { historyWriteCount -= 1 }
            do {
                history = try await historyStore.delete(id)
                historyError = nil
                if let symbol = removed.symbol {
                    if singles[symbol]?.cut == removed.asOf { singles.removeValue(forKey: symbol) }
                    return
                }
                if returnBatch?.historyID == id {
                    returnBatch = nil
                    returnSelection = nil
                    returnMessage = nil
                }
                if selectedHistoryID == id {
                    dismissDetail()
                    cached = nil
                    batch = Batch()
                    message = nil
                    selectedHistoryID = nil
                    viewingHistory = false
                    showLatest()
                }
            } catch {
                historyError = "历史记录删除失败。"
            }
        }
    }

    /// The 15m clock governs reuse on automatic entry, never the lifetime of a result.
    func toggle(store: WorkspaceStore) {
        guard !store.activeTab.blocksMarketRadar else { close(); return }
        if visible { close(); return }
        visible = true
        guard !viewingHistory, autoAnalyze else { return }
        if historyLoading {
            deferredAutoAnalyzeStore = store
            return
        }
        automaticallyAnalyzeIfNeeded(store: store)
    }

    private func automaticallyAnalyzeIfNeeded(store: WorkspaceStore) {
        guard autoAnalyze, !canResume, !viewingHistory else { return }
        if asOf != nil, !isHistorical(at: Date()), batch.failure == nil,
           batch.settings == store.indicatorSettings, processed == queue.count,
           Set(queue) == Set(store.filteredWatchlist.map { $0.uppercased() }).union(MarketRadar.pinned) {
            reused = true
        } else {
            start(store: store, automatic: true)
        }
    }

    private func restore(_ reason: String) {
        if let previous {
            batch = previous
            selectedHistoryID = previous.historyID
            message = reason + "，已保留上次结果"
        } else {
            batch = Batch()
            selectedHistoryID = nil
            message = reason
        }
        viewingHistory = false
        previous = nil
        reviewInProgress = false
        phase = nil
        reused = false
        startedAutomatically = false
    }

    func stop() {
        guard phase != nil else { return }
        task?.cancel()
        if reviewInProgress {
            pauseReview("已停止复核，已提交的请求可能消耗额度")
        } else {
            restore("分析已停止，未调用 AI")
        }
    }

    func close() {
        deferredAutoAnalyzeStore = nil
        dismissDetail()
        stop()
        visible = false
    }

    private func beginRefresh() {
        dismissDetail()
        interrupted = nil
        previous = asOf != nil && processed > 0 ? batch : nil
        batch = Batch()
        selectedHistoryID = nil
        viewingHistory = false
        returnBatch = nil
        returnSelection = nil
        returnMessage = nil
        reused = false
        message = nil
        reviewInProgress = false
    }

    struct Detail {
        let item: RadarObservation
        let cut: Date
        var frames: [[Candle]]
        var image: Data?
        var localImage: Data?
        var independent = false
        var answer: RadarDeepReview.Answer?
        var running = false
        var error: String?
    }
    private(set) var detail: Detail?
    private(set) var loadingSymbol: String?
    private(set) var loadingError: String?
    @ObservationIgnored private var detailHistoryID: UUID?
    var showingDetail: Bool { loadingSymbol != nil || detail != nil }
    private struct SingleRead {
        let row: RadarObservation
        let cut: Date
        let frames: [[Candle]]
        let settings: IndicatorSettings
        var answer: RadarDeepReview.Answer?
    }
    @ObservationIgnored private var singles: [String: SingleRead] = [:]
    @ObservationIgnored private var detailTask: Task<Void, Never>?

    private func matches(_ row: RadarObservation, cut: Date, frames: [[Candle]]) -> Bool {
        guard let asOf, floor(asOf.timeIntervalSince1970 / 900) == floor(cut.timeIntervalSince1970 / 900)
            else { return false }
        return rows.contains(row) && batch.frames[row.symbol] == frames
    }

    func hasAnswer(_ item: RadarObservation) -> Bool { batch.answers[item.id] != nil }

    /// Row actions bypass analyze-on-open. They fetch only this instrument and the BTC reference.
    func previewSymbol(_ symbol: String, store: WorkspaceStore, now: Date = Date(),
                       load: @escaping (String, IndicatorSettings, Double) async -> RadarInspection? = RadarFeed.single) {
        guard !store.activeTab.blocksMarketRadar, !symbol.isEmpty, detail?.running != true else { return }
        dismissDetail()
        visible = true
        let settings = store.indicatorSettings
        let slot = floor(now.timeIntervalSince1970 / 900)
        singles = singles.filter { floor($0.value.cut.timeIntervalSince1970 / 900) == slot }
        if phase == nil, asOf != nil, !isHistorical(at: now), batch.settings == settings,
           let row = rows.first(where: { $0.symbol == symbol && $0.reviewable }) {
            preview(row, store: store)
            return
        }
        if let saved = singles[symbol], saved.settings == settings {
            render(saved.row, cut: saved.cut, frames: saved.frames, answer: saved.answer, independent: true)
            return
        }
        loadingSymbol = symbol
        detailTask = Task {
            guard !Task.isCancelled else { return }
            let result = await load(symbol, settings, now.timeIntervalSince1970)
            guard !Task.isCancelled, loadingSymbol == symbol else { return }
            guard let result, let row = result.focus(symbol) else {
                loadingError = "四周期行情或结构基准不完整，未调用 AI。"
                return
            }
            let answer = matches(row, cut: now, frames: result.frames) ? batch.answers[row.id] : nil
            singles[symbol] = SingleRead(row: row, cut: now, frames: result.frames, settings: settings, answer: answer)
            render(row, cut: now, frames: result.frames, answer: answer, independent: true)
        }
    }

    /// A scan card always opens its original data, even if the watchlist is now newer.
    func preview(_ row: RadarObservation, store: WorkspaceStore) {
        guard !store.activeTab.blocksMarketRadar, phase == nil, row.reviewable,
              rows.contains(row), let asOf, !showingDetail else { return }
        if let saved = singles[row.symbol], saved.row == row, matches(row, cut: saved.cut, frames: saved.frames),
           let answer = saved.answer { batch.answers[row.id] = answer }
        if let frames = batch.frames[row.symbol] {
            render(row, cut: asOf, frames: frames, answer: batch.answers[row.id], independent: false)
            return
        }
        guard let id = batch.historyID, let file = batch.frameFiles[row.symbol], let historyStore else {
            historyError = "原始 K 线快照不可用。"
            return
        }
        let request = UUID()
        historyRequestID = request
        historyLoading = true
        loadingSymbol = row.symbol
        detailTask = Task { [weak self] in
            guard let self else { return }
            do {
                let frames = try await historyStore.frames(id, file: file)
                guard self.historyRequestID == request, self.batch.historyID == id else { return }
                self.batch.frames[row.symbol] = frames
                self.historyLoading = false
                self.loadingSymbol = nil
                self.render(row, cut: asOf, frames: frames, answer: self.batch.answers[row.id], independent: false)
            } catch {
                guard self.historyRequestID == request else { return }
                self.historyLoading = false
                self.loadingSymbol = nil
                self.loadingError = "历史 K 线快照无法读取。"
                self.historyError = "历史 K 线快照无法读取。"
            }
        }
    }

    private func render(_ row: RadarObservation, cut: Date, frames: [[Candle]],
                        answer: RadarDeepReview.Answer?, independent: Bool) {
        loadingSymbol = nil
        detail = Detail(item: row, cut: cut, frames: frames, independent: independent, answer: answer)
        guard frames.count == MarketRadar.periods.count,
              zip(frames, MarketRadar.periods).allSatisfy({ bars, period in
                  MarketRadar.closed(bars, period, at: cut.timeIntervalSince1970) == bars
              }), frames.last?.last?.close == row.lastClose else {
            detail?.error = "原始快照不完整，未调用 AI。请重新获取行情。"
            return
        }
        detailTask = Task {
            do {
                let images = try await Task.detached(priority: .userInitiated) {
                    let anonymous = try RadarChartSheet.render(frames, row: row)
                    let local = try RadarChartSheet.render(frames, row: row, localAxes: true)
                    return (anonymous, local)
                }.value
                try Task.checkCancellation()
                detail?.localImage = images.1
                detail?.image = images.0
            } catch {
                guard !Task.isCancelled else { return }
                detail?.error = "无法生成完整的四周期图，未调用 AI"
            }
        }
    }

    func reviewDetail(store: WorkspaceStore,
                      review: @escaping (RadarObservation, Data) async throws -> RadarDeepReview.Answer = RadarDeepReview.review) {
        guard !store.activeTab.blocksMarketRadar, let current = detail, !current.running,
              let png = current.image, !png.isEmpty, current.answer == nil,
              current.independent || (current.cut == asOf && rows.contains(current.item)) else { return }
        detail?.running = true
        detail?.error = nil
        detailTask = Task {
            do {
                try Task.checkCancellation()
                let answer = try await review(current.item, png)
                try Task.checkCancellation()
                guard detail?.cut == current.cut, detail?.item == current.item else { return }
                if current.independent {
                    singles[current.item.symbol]?.answer = answer
                    if let saved = singles[current.item.symbol], matches(saved.row, cut: saved.cut, frames: saved.frames) {
                        batch.answers[current.item.id] = answer
                    }
                    persistSingleHistory(row: current.item, cut: current.cut, frames: current.frames, answer: answer)
                } else {
                    batch.answers[current.item.id] = answer
                    persistBatchHistory()
                }
                detail?.answer = answer
            } catch {
                guard !Task.isCancelled else { return }
                switch error {
                case RadarReview.Failure.missingCLI: detail?.error = "未找到本机 Codex"
                case RadarReview.Failure.invalid: detail?.error = "未完整返回四个周期和逐项依据，未采纳。"
                case RadarReview.Failure.timedOut: detail?.error = "复核超时，未自动重试。"
                default: detail?.error = "复核未完成，请检查网络、Codex 登录或模型权限。未切换模型。"
                }
            }
            detail?.running = false
        }
    }

    func stopDetail() {
        guard detail?.running == true else { return }
        detailTask?.cancel()
        detail?.running = false
        detail?.error = "已停止。已提交的请求可能消耗额度。"
    }

    func dismissDetail() {
        detailTask?.cancel()
        detailTask = nil
        historyRequestID = UUID()
        historyLoading = historyLoadTask != nil
        loadingSymbol = nil
        loadingError = nil
        detail = nil
        detailHistoryID = nil
    }

    func open(_ row: RadarObservation, store: WorkspaceStore) {
        open(row.symbol, store: store)
    }

    func open(_ symbol: String, period: CandlePeriod? = nil, store: WorkspaceStore) {
        guard !store.activeTab.blocksMarketRadar else { return }
        let tab = store.activeTab
        guard tab.symbol != symbol || (period ?? tab.period) != tab.period else { return }
        tab.setSymbol(symbol, period: period)
    }

    func start(store: WorkspaceStore, automatic: Bool = false) {
        guard !store.activeTab.blocksMarketRadar else { close(); return }
        guard phase == nil, !historyLoading, !automatic || (autoAnalyze && !viewingHistory) else { return }
        task?.cancel()
        beginRefresh()
        visible = true
        startedAutomatically = automatic
        let symbols = store.filteredWatchlist
        batch.watchlistCount = Set(symbols.map { $0.uppercased() }.filter { !$0.isEmpty }).count
        let settings = store.indicatorSettings
        batch.settings = settings
        let quotes = store.rawQuotesSnapshot
        phase = "正在读取自选行情"
        task = Task {
            do {
                try Task.checkCancellation()
                let snapshot = try await RadarFeed.snapshot()
                try Task.checkCancellation()
                let cut = snapshot.nowMs / 1000
                batch.asOf = Date(timeIntervalSince1970: cut)
                batch.queue = MarketRadar.ranking(symbols, entries: snapshot.items, quotes: quotes, building: building)
                let benchmark = await RadarFeed.candles("BTC-USDT-SWAP", .h1, cut)
                try Task.checkCancellation()
                guard let benchmark else {
                    restore("BTC 基准 K 线未更新")
                    return
                }
                await scan(queue, cut: cut, inspect: { symbol in
                    await RadarFeed.inspect(symbol, btc: benchmark, settings: settings, cut: cut)
                }, review: { try await RadarReview.review($0) })
            } catch {
                guard !Task.isCancelled else { return }
                restore("本机行情不可用，请检查 127.0.0.1:8766")
            }
        }
    }

    /// Two simultaneous cold reads, paced across the full queue. Publish local results
    /// as each symbol completes and review every candidate once the local queue is complete.
    func scan(_ ordered: [String], cut: Double, spacing: Duration = .milliseconds(550),
              inspect: @escaping @Sendable (String) async -> RadarInspection?,
              review: ([RadarObservation]) async throws -> RadarReview.Result) async {
        await historyLoadTask?.value
        guard !Task.isCancelled else { return }
        if batch.processed > 0 { beginRefresh() }
        batch.asOf = Date(timeIntervalSince1970: cut)
        batch.queue = ordered
        phase = "正在核对多周期"
        for start in stride(from: 0, to: ordered.count, by: 2) {
            let next = ContinuousClock.now.advanced(by: spacing)
            let end = min(start + 2, ordered.count)
            await withTaskGroup(of: (String, RadarInspection?).self) { jobs in
                for symbol in ordered[start..<end] {
                    jobs.addTask { (symbol, await inspect(symbol)) }
                }
                for await (symbol, result) in jobs {
                    guard !Task.isCancelled else { return }
                    batch.processed += 1
                    guard let result else {
                        batch.unavailable.insert(symbol)
                        continue
                    }
                    if MarketRadar.pinned.contains(symbol) { batch.pinnedResults[symbol] = result }
                    if !result.rows.isEmpty {
                        if result.rows.contains(where: \.reviewable), !result.frames.isEmpty { batch.frames[symbol] = result.frames }
                        batch.rows.append(contentsOf: result.rows)
                    }
                }
            }
            guard !Task.isCancelled else { return }
            if end < ordered.count {
                do { try await Task.sleep(until: next, clock: .continuous) }
                catch { return }
            }
        }
        guard checked > 0 else { restore("本轮行情数据不足"); return }
        let candidates = RadarReview.candidates(rows)
        let historical = rows.filter { !$0.reviewable }
        batch.rows = candidates + historical
        guard !candidates.isEmpty else {
            previous = nil
            phase = nil
            persistBatchHistory()
            return
        }
        await reviewRemaining(review)
    }

    var pendingCount: Int { reviewableCount - reviewed.count }
    var canResume: Bool { !viewingHistory && phase == nil && (interrupted != nil || (batch.failure != nil && pendingCount > 0)) }
    var resumeTitle: String {
        let source = interrupted ?? batch
        let count = source.rows.filter(\.reviewable).count - source.reviewed.count
        return "继续复核 \(count) 项 · 每批最多 \(min(count, source.chunkSize)) 项"
    }

    func resume(store: WorkspaceStore,
                review: @escaping ([RadarObservation]) async throws -> RadarReview.Result = RadarReview.review) {
        guard canResume, !store.activeTab.blocksMarketRadar, !showingDetail else { return }
        if let interrupted {
            previous = batch
            batch = interrupted
            self.interrupted = nil
        }
        startedAutomatically = false
        reviewInProgress = true
        phase = "正在继续复核"
        task = Task { await reviewRemaining(review) }
    }

    private func pauseReview(_ reason: String) {
        batch.failure = reason
        if previous != nil, batch.completed.isEmpty {
            interrupted = batch
            restore(reason)
            return
        }
        previous = nil
        phase = nil
        reviewInProgress = false
        message = reason + "，剩余 \(pendingCount) 项未复核"
    }

    // Keep the original ranking for partitioning and for breaking ties across groups.
    func reviewRemaining(_ review: ([RadarObservation]) async throws -> RadarReview.Result) async {
        guard let asOf, !Task.isCancelled, pendingCount > 0 else { return }
        let candidates = rows.filter(\.reviewable)
        guard !candidates.isEmpty else { return }
        let interval = floor(asOf.timeIntervalSince1970 / 900)
        let key = Dictionary(uniqueKeysWithValues: candidates.map { ($0.id, RadarFeatures($0)) })
        let width = batch.chunkSize
        let total = batch.completed.count + (pendingCount + width - 1) / width
        message = nil
        batch.failure = nil
        do {
            let result: RadarReview.Result
            if batch.completed.isEmpty, let cached, cached.interval == interval, cached.features == key {
                reused = true
                result = cached.result
            } else {
                reviewInProgress = true
                // Group size may shrink after a timeout. Resume at the validated
                // prefix, never at (number of batches * new group size).
                while reviewed.count < candidates.count {
                    try Task.checkCancellation()
                    let group = Array(candidates.dropFirst(reviewed.count).prefix(width))
                    phase = "第 \(batch.completed.count + 1)/\(total) 批 · 已复核 \(reviewed.count)/\(candidates.count)"
                    let part = try await review(group)
                    try Task.checkCancellation()
                    guard part.covers(group) else { throw RadarReview.Failure.invalid }
                    batch.completed.append(part)
                    batch.reviewed.formUnion(part.order)
                    let partial = RadarReview.merge(batch.completed, ranked: candidates)
                    batch.picks = partial.picks
                    batch.tracking = Set(partial.watch)
                }
                result = RadarReview.merge(batch.completed, ranked: candidates)
            }
            guard result.covers(candidates) else { throw RadarReview.Failure.invalid }
            cached = (key, result, interval)
            let byID = Dictionary(uniqueKeysWithValues: candidates.map { ($0.id, $0) })
            batch.rows = result.order.compactMap { byID[$0] } + rows.filter { !$0.reviewable }
            batch.picks = result.picks
            batch.tracking = Set(result.watch)
            batch.reviewed = Set(result.order)
            if let previous, previous.asOf.map({ floor($0.timeIntervalSince1970 / 900) }) == interval {
                for row in candidates where previous.answers[row.id] != nil {
                    if previous.rows.contains(row), previous.frames[row.symbol] == batch.frames[row.symbol] {
                        batch.answers[row.id] = previous.answers[row.id]
                    }
                }
            }
        } catch {
            guard !Task.isCancelled else { return }
            let reason: String
            switch error {
            case RadarReview.Failure.invalid: reason = "复核结果不完整或无效"
            case RadarReview.Failure.missingCLI: reason = "未找到 Codex"
            case RadarReview.Failure.timedOut, is RadarReview.Timeout:
                let stalled = min(width, pendingCount)
                batch.chunkSize = max(1, (stalled + 1) / 2)
                let stage = (error as? RadarReview.Timeout)?.stage ?? .startup
                reason = "第 \(batch.completed.count + 1) 批\(stage.description)超时（\(stage.deadlineSeconds) 秒）"
            default: reason = "Codex 未完成复核，请检查登录或网络"
            }
            pauseReview(reason)
            return
        }
        previous = nil
        reviewInProgress = false
        phase = nil
        persistBatchHistory()
    }
}

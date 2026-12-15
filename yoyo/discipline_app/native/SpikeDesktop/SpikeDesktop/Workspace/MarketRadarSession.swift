import Foundation
import Observation

extension ChartTabState {
    var blocksMarketRadar: Bool {
        barReplayActive || barReplayPicking || barReplayLoading || replayLoading || replayPayload != nil
    }
}

/// One explicit scan owns one snapshot and at most one anonymous review across the entire queue.
@MainActor @Observable
final class MarketRadarSession {
    private static let autoKey = "marketRadar.analyzeOnOpen"
    @ObservationIgnored private let preferences: UserDefaults
    @ObservationIgnored private var startedAutomatically = false
    var autoAnalyze: Bool {
        didSet {
            preferences.set(autoAnalyze, forKey: Self.autoKey)
            if !autoAnalyze && startedAutomatically && phase != nil { stop() }
        }
    }

    init(preferences: UserDefaults = .standard) {
        self.preferences = preferences
        self.autoAnalyze = preferences.bool(forKey: Self.autoKey)
    }

    private(set) var visible = false
    private(set) var reused = false
    private(set) var watchlistCount = 0
    private(set) var queue: [String] = []
    private(set) var processed = 0
    private(set) var unavailable = Set<String>()
    private(set) var pinnedResults: [String: RadarInspection] = [:]
    var checked: Int { processed - unavailable.count }
    private(set) var asOf: Date?
    private(set) var rows: [RadarObservation] = []
    private(set) var picks: [String] = []
    private(set) var reviewed = Set<String>()
    private(set) var tracking = Set<String>()
    private(set) var message: String?
    private(set) var phase: String?
    private(set) var reviewInProgress = false
    @ObservationIgnored private var task: Task<Void, Never>?
    @ObservationIgnored private var cached: (features: [String: RadarFeatures], result: RadarReview.Result, interval: Double)?
    @ObservationIgnored private var expiryTask: Task<Void, Never>?
    @ObservationIgnored private var scannedSettings: IndicatorSettings?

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

    /// Collapsing a completed panel is a display change. Never keep a hidden scan running.
    func toggle(store: WorkspaceStore) {
        guard !store.activeTab.blocksMarketRadar else { close(); return }
        if visible {
            if phase == nil && message == nil { visible = false } else { close() }
            return
        }
        if let asOf, floor(asOf.timeIntervalSince1970 / 900) == floor(Date().timeIntervalSince1970 / 900),
           scannedSettings == store.indicatorSettings, processed == queue.count,
           Set(queue) == Set(store.filteredWatchlist.map { $0.uppercased() }).union(MarketRadar.pinned) {
            visible = true
            reused = true
            return
        }
        close()
        visible = true
        if autoAnalyze { start(store: store, automatic: true) }
    }

    /// Cancelling a run does not change the user's preference for the next open.
    func stop() {
        guard phase != nil else { return }
        let sent = reviewInProgress
        close()
        visible = true
        message = sent ? "已停止复核，已提交的请求可能消耗额度" : "扫描已停止，未调用 AI"
    }

    func close() {
        task?.cancel()
        expiryTask?.cancel()
        phase = nil
        visible = false
        clear()
    }

    private func clear() {
        reused = false
        startedAutomatically = false
        reviewInProgress = false
        rows = []
        picks = []
        reviewed = []
        tracking = []
        asOf = nil
        processed = 0
        watchlistCount = 0
        queue = []
        unavailable = []
        pinnedResults = [:]
        scannedSettings = nil
        message = nil
    }

    func open(_ row: RadarObservation, store: WorkspaceStore) {
        open(row.symbol, store: store)
    }

    func open(_ symbol: String, period: CandlePeriod? = nil, store: WorkspaceStore) {
        guard !store.activeTab.blocksMarketRadar else { return }
        let tab = store.activeTab
        guard tab.symbol != symbol || (period ?? tab.period) != tab.period else { return }
        tab.setSymbol(symbol, period: period, pineScripts: store.pineScripts)
    }

    func start(store: WorkspaceStore, automatic: Bool = false) {
        guard !store.activeTab.blocksMarketRadar else { close(); return }
        guard phase == nil, !automatic || autoAnalyze else { return }
        task?.cancel()
        expiryTask?.cancel()
        clear()
        visible = true
        startedAutomatically = automatic
        let symbols = store.filteredWatchlist
        watchlistCount = Set(symbols.map { $0.uppercased() }.filter { !$0.isEmpty }).count
        let settings = store.indicatorSettings
        scannedSettings = settings
        let quotes = store.rawQuotesSnapshot
        phase = "正在读取自选行情"
        task = Task {
            do {
                try Task.checkCancellation()
                let snapshot = try await RadarFeed.snapshot()
                try Task.checkCancellation()
                let cut = snapshot.nowMs / 1000
                asOf = Date(timeIntervalSince1970: cut)
                scheduleExpiry(cut)
                queue = MarketRadar.ranking(symbols, entries: snapshot.items, quotes: quotes, building: building)
                let benchmark = await RadarFeed.candles("BTC-USDT-SWAP", .h1, cut)
                try Task.checkCancellation()
                guard let benchmark else {
                    phase = nil
                    message = "BTC 基准 K 线未更新，请稍后刷新"
                    return
                }
                await scan(queue, cut: cut, inspect: { symbol in
                    await RadarFeed.inspect(symbol, btc: benchmark, settings: settings, cut: cut)
                }, review: { try await RadarReview.review($0) })
            } catch {
                guard !Task.isCancelled else { return }
                phase = nil
                message = "本机行情不可用，请检查 127.0.0.1:8766 后刷新"
            }
        }
    }

    private func scheduleExpiry(_ cut: Double) {
        let next = (floor(cut / 900) + 1) * 900
        expiryTask = Task { [weak self] in
            try? await Task.sleep(for: .seconds(max(0, next - Date().timeIntervalSince1970)))
            guard !Task.isCancelled, let self else { return }
            self.task?.cancel()
            self.phase = nil
            self.clear()
            self.message = "新 15m K 线已收盘，上次结果已过期"
        }
    }

    /// Two simultaneous cold reads, paced across the full queue. Publish local results
    /// as each symbol completes and reserve a single review for the full set of observations.
    func scan(_ ordered: [String], cut: Double, spacing: Duration = .milliseconds(550),
              inspect: @escaping @Sendable (String) async -> RadarInspection?,
              review: ([RadarObservation]) async throws -> RadarReview.Result) async {
        guard !Task.isCancelled else { return }
        queue = ordered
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
                    processed += 1
                    guard let result else {
                        unavailable.insert(symbol)
                        continue
                    }
                    if MarketRadar.pinned.contains(symbol) { pinnedResults[symbol] = result }
                    if !result.rows.isEmpty {
                        rows = (rows + result.rows).sorted(by: RadarObservation.ranked)
                    }
                }
            }
            guard !Task.isCancelled else { return }
            if end < ordered.count {
                do { try await Task.sleep(until: next, clock: .continuous) }
                catch { return }
            }
        }
        let candidates = RadarReview.candidates(rows)
        let historical = rows.filter { !$0.reviewable }
        rows = candidates + historical
        guard !candidates.isEmpty else { phase = nil; return }
        phase = "Codex 正在复核 \(candidates.count) 个候选"
        do {
            let key = Dictionary(uniqueKeysWithValues: candidates.map { ($0.id, RadarFeatures($0)) })
            let interval = floor(cut / 900)
            let result: RadarReview.Result
            if let cached, cached.interval == interval, cached.features == key {
                reused = true
                result = cached.result
            } else {
                reviewInProgress = true
                result = try await review(candidates)
                try Task.checkCancellation()
            }
            guard result.covers(candidates) else { throw RadarReview.Failure.invalid }
            cached = (key, result, interval)
            let byID = Dictionary(uniqueKeysWithValues: candidates.map { ($0.id, $0) })
            rows = result.order.compactMap { byID[$0] } + historical
            picks = result.picks
            tracking = Set(result.watch)
            reviewed = Set(result.order)
        } catch {
            guard !Task.isCancelled else { return }
            switch error {
            case RadarReview.Failure.invalid: message = "复核结果不完整或无效，仅显示本地结果"
            case RadarReview.Failure.missingCLI: message = "未找到 Codex，仅显示本地结果"
            case RadarReview.Failure.timedOut: message = "Codex 复核超时，保留本地结果"
            default: message = "Codex 未完成复核，请检查登录或网络。仅显示本地结果"
            }
        }
        reviewInProgress = false
        phase = nil
    }
}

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
        var answers: [String: RadarDeepReview.Answer] = [:]
        var failure: String?
    }
    private var batch = Batch()
    @ObservationIgnored private var previous: Batch?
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

    /// The 15m clock governs reuse on automatic entry, never the lifetime of a result.
    func toggle(store: WorkspaceStore) {
        guard !store.activeTab.blocksMarketRadar else { close(); return }
        if visible { close(); return }
        visible = true
        guard autoAnalyze else { return }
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
            message = reason + "，已保留上次结果"
        } else {
            batch = Batch()
            message = reason
        }
        previous = nil
        reviewInProgress = false
        phase = nil
        reused = false
        startedAutomatically = false
    }

    func stop() {
        guard phase != nil else { return }
        task?.cancel()
        restore(reviewInProgress ? "已停止复核，已提交的请求可能消耗额度" : "分析已停止，未调用 AI")
    }

    func close() {
        dismissDetail()
        stop()
        visible = false
    }

    private func beginRefresh() {
        dismissDetail()
        previous = asOf != nil && processed > 0 ? batch : nil
        batch = Batch()
        reused = false
        message = nil
        reviewInProgress = false
    }

    struct Detail {
        let item: RadarObservation
        let cut: Date
        var image: Data?
        var answer: RadarDeepReview.Answer?
        var running = false
        var error: String?
    }
    private(set) var detail: Detail?
    @ObservationIgnored private var detailTask: Task<Void, Never>?

    func hasAnswer(_ item: RadarObservation) -> Bool { batch.answers[item.id] != nil }

    /// The preview uses the original scan, even after another candle closes.
    /// Preview and model invocation are deliberately separate user actions.
    func preview(_ row: RadarObservation, store: WorkspaceStore) {
        guard !store.activeTab.blocksMarketRadar, phase == nil, row.reviewable,
              rows.contains(row), let asOf, detail == nil else { return }
        detail = Detail(item: row, cut: asOf, answer: batch.answers[row.id])
        guard let frames = batch.frames[row.symbol], frames.count == MarketRadar.periods.count,
              zip(frames, MarketRadar.periods).allSatisfy({ bars, period in
                  MarketRadar.closed(bars, period, at: asOf.timeIntervalSince1970) == bars
              }), frames.last?.last?.close == row.lastClose else {
            detail?.error = "原始快照不完整，未调用 AI。请重新分析自选。"
            return
        }
        detailTask = Task {
            do {
                let png = try await Task.detached(priority: .userInitiated) {
                    try RadarChartSheet.render(frames)
                }.value
                try Task.checkCancellation()
                detail?.image = png
            } catch {
                guard !Task.isCancelled else { return }
                detail?.error = "无法生成完整的四周期图，未调用 AI"
            }
        }
    }

    func reviewDetail(store: WorkspaceStore,
                      review: @escaping (RadarObservation, Data) async throws -> RadarDeepReview.Answer = RadarDeepReview.review) {
        guard !store.activeTab.blocksMarketRadar, phase == nil, let current = detail,
              !current.running, current.cut == asOf, let png = current.image, !png.isEmpty,
              current.answer == nil, !hasAnswer(current.item), rows.contains(current.item) else { return }
        detail?.running = true
        detail?.error = nil
        detailTask = Task {
            do {
                try Task.checkCancellation()
                let answer = try await review(current.item, png)
                try Task.checkCancellation()
                guard current.cut == asOf, detail?.item == current.item else { return }
                batch.answers[current.item.id] = answer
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
        detail = nil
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
    /// as each symbol completes and reserve a single review for the full set of observations.
    func scan(_ ordered: [String], cut: Double, spacing: Duration = .milliseconds(550),
              inspect: @escaping @Sendable (String) async -> RadarInspection?,
              review: ([RadarObservation]) async throws -> RadarReview.Result) async {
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
                        if !result.frames.isEmpty { batch.frames[symbol] = result.frames }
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
        guard !candidates.isEmpty else { previous = nil; phase = nil; return }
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
            batch.rows = result.order.compactMap { byID[$0] } + historical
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
            case RadarReview.Failure.timedOut: reason = "Codex 复核超时"
            default: reason = "Codex 未完成复核，请检查登录或网络"
            }
            if previous != nil { restore(reason); return }
            batch.failure = reason
            message = reason + "，仅显示本地结果"
        }
        previous = nil
        reviewInProgress = false
        phase = nil
    }
}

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
    var visible = false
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
        } else {
            start(store: store)
        }
    }

    func close() {
        task?.cancel()
        expiryTask?.cancel()
        phase = nil
        visible = false
        clear()
    }

    private func clear() {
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
        open(row.symbol, period: row.period, store: store)
    }

    func open(_ symbol: String, period: CandlePeriod, store: WorkspaceStore) {
        guard !store.activeTab.blocksMarketRadar else { return }
        store.activeTab.setSymbol(symbol, period: period, pineScripts: store.pineScripts)
    }

    func start(store: WorkspaceStore) {
        guard !store.activeTab.blocksMarketRadar else { close(); return }
        task?.cancel()
        expiryTask?.cancel()
        clear()
        visible = true
        phase = nil
        let symbols = store.filteredWatchlist
        watchlistCount = Set(symbols.map { $0.uppercased() }.filter { !$0.isEmpty }).count
        let settings = store.indicatorSettings
        scannedSettings = settings
        let quotes = store.rawQuotesSnapshot
        phase = "正在读取自选行情"
        task = Task {
            do {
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
            self.message = "新的 15m K 线已收盘，请刷新后复核"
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
                result = cached.result
            } else {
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
        phase = nil
    }
}

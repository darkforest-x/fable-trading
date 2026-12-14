import Foundation
import Observation

extension ChartTabState {
    var blocksMarketRadar: Bool {
        barReplayActive || barReplayPicking || barReplayLoading || replayLoading || replayPayload != nil
    }
}

/// One explicit scan owns one snapshot and at most one anonymous review per batch.
@MainActor @Observable
final class MarketRadarSession {
    var visible = false
    private(set) var total = 0
    private(set) var queue: [String] = []
    private(set) var processed = 0
    private(set) var batchEnd = 0
    private(set) var missing = 0
    private(set) var asOf: Date?
    private(set) var rows: [RadarObservation] = []
    private(set) var picks: [String] = []
    private(set) var reviewed = Set<String>()
    private(set) var message: String?
    private(set) var phase: String?
    @ObservationIgnored private var task: Task<Void, Never>?
    @ObservationIgnored private var btc: [Candle] = []
    @ObservationIgnored private var settings = IndicatorSettings.default
    @ObservationIgnored private var cached: (String, [String], Double)?
    @ObservationIgnored private var expiryTask: Task<Void, Never>?

    var building: Bool {
        guard let cut = asOf?.timeIntervalSince1970 else { return false }
        return cut < SpikeCloudV19Engine.nyMondayBounds(for: cut).ready
    }
    var hasMore: Bool { processed < queue.count && !btc.isEmpty }
    var selected: [RadarObservation] { picks.compactMap { id in rows.first { $0.id == id } } }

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
        asOf = nil
        processed = 0
        batchEnd = 0
        queue = []
        missing = 0
        message = nil
        btc = []
    }

    func open(_ row: RadarObservation, store: WorkspaceStore) {
        guard !store.activeTab.blocksMarketRadar else { return }
        store.activeTab.setSymbol(row.symbol, period: row.period, pineScripts: store.pineScripts)
    }

    func start(store: WorkspaceStore) {
        guard !store.activeTab.blocksMarketRadar else { close(); return }
        task?.cancel()
        expiryTask?.cancel()
        clear()
        visible = true
        phase = nil
        let symbols = store.filteredWatchlist
        total = Set(symbols).count
        guard total > 0 else { message = "当前自选为空，请检查自选分组和筛选条件"; return }
        settings = store.indicatorSettings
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
                guard !queue.isEmpty else { phase = nil; message = "自选合约没有对应的 OKX 行情"; return }
                let benchmark = await RadarFeed.candles("BTC-USDT-SWAP", .h1, cut)
                try Task.checkCancellation()
                guard let benchmark else {
                    phase = nil
                    message = "BTC 基准 K 线未更新，请稍后刷新"
                    return
                }
                btc = benchmark
                await runBatch()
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

    func nextBatch() {
        guard visible, phase == nil, hasMore else { return }
        phase = "正在核对多周期"
        task = Task { await runBatch() }
    }

    private func runBatch() async {
        guard let cut = asOf?.timeIntervalSince1970 else { return }
        let end = min(processed + MarketRadar.batchSize, queue.count)
        batchEnd = end
        var batch: [RadarObservation] = []
        message = nil
        let config = settings, reference = btc
        while processed < end {
            phase = "多周期核对 \(processed)/\(end)"
            let symbols = Array(queue[processed..<min(processed + 2, end)])
            await withTaskGroup(of: [RadarObservation]?.self) { jobs in
                for symbol in symbols {
                    jobs.addTask {
                        await RadarFeed.inspect(symbol, btc: reference, settings: config, cut: cut)
                    }
                }
                for await observations in jobs where !Task.isCancelled {
                    processed += 1
                    if let observations { batch += observations } else { missing += 1 }
                }
            }
            guard !Task.isCancelled else { return }
        }
        rows = (rows + batch).sorted(by: RadarObservation.ranked)
        let candidates = RadarReview.shortlist(batch)
        guard !candidates.isEmpty else { phase = nil; return }
        phase = "Codex 正在复核 \(candidates.count) 个候选"
        do {
            let key = try RadarReview.prompt(candidates)
            let interval = floor(cut / 900)
            let result: [String]
            if let cached, cached.0 == key, cached.2 == interval,
               cached.1.allSatisfy({ id in candidates.contains { $0.id == id } }) {
                result = cached.1
            } else {
                result = try await RadarReview.review(candidates)
                try Task.checkCancellation()
                cached = (key, result, interval)
            }
            picks += result
            reviewed.formUnion(candidates.map(\.id))
        } catch {
            guard !Task.isCancelled else { return }
            switch error {
            case RadarReview.Failure.missingCLI: message = "未找到 Codex，仅显示 V3 筛选"
            case RadarReview.Failure.timedOut: message = "Codex 复核超时，本批保留 V3 结果"
            default: message = "Codex 未完成复核，请检查登录或网络。本批仅显示 V3"
            }
        }
        phase = nil
    }
}

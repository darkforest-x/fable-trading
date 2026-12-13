import Foundation

struct CandleGap: Equatable {
    let leftTime: Double
    let rightTime: Double
    let missingBars: Int
}

/// Thread-safe candle store combining disk cache, local/remote HTTP snapshots,
/// on-demand historical pagination, automatic gap repair, and direct OKX WebSocket live bar updates.
@MainActor @Observable
final class CandleRepository {
    private(set) var candles: [Candle] = []
    private(set) var loading = false
    private(set) var loadingMore = false
    private(set) var error: String?
    private(set) var wsConnected = false
    private(set) var livePrice: Double?

    private(set) var activeSymbol = ""
    /// Period shown to the chart (may be a locally derived period such as 8H).
    private(set) var activePeriod: CandlePeriod = .h1
    /// Exchange-native period actually fetched / streamed / cached (8H -> 4H).
    private var fetchPeriod: CandlePeriod = .h1
    private var lastCloseMs: Double = 0
    private(set) var hasMoreHistory = true
    private var nextBeforeMs: Int64?
    private var lastHistoryFailureAt: Date?
    private var loadTask: Task<Void, Never>?
    private var wsTask: Task<Void, Never>?
    private var refreshTask: Task<Void, Never>?
    private var repairTask: Task<Void, Never>?
    private var unfillableGapKeys: Set<String> = []
    private var wsWasEverConnected = false

    private var closedBars: [Candle] = []
    private var liveMap: [Double: Candle] = [:]

    private let encoder = JSONEncoder()
    private let decoder = JSONDecoder()
    private let customCacheDir: URL?

    init(cacheDir: URL? = nil) {
        self.customCacheDir = cacheDir
    }

    private var cacheDir: URL {
        if let customCacheDir { return customCacheDir }
        let base = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        return base.appendingPathComponent("com.spike.desktop/candles", isDirectory: true)
    }

    // MARK: - Pure Contiguity & Gap Helpers

    /// Finds every internal timestamp jump strictly larger than `1.5 * period.seconds`.
    nonisolated static func internalGaps(in bars: [Candle], period: CandlePeriod) -> [CandleGap] {
        guard bars.count > 1 else { return [] }
        let step = period.seconds
        let threshold = step * 1.5
        var gaps: [CandleGap] = []
        for i in 1..<bars.count {
            let dt = bars[i].time - bars[i - 1].time
            if dt > threshold {
                let missing = max(1, Int((dt / step).rounded()) - 1)
                gaps.append(CandleGap(leftTime: bars[i - 1].time, rightTime: bars[i].time, missingBars: missing))
            }
        }
        return gaps
    }

    /// Returns the newest contiguous tail of `bars` with zero internal gaps.
    nonisolated static func trailingContiguousSlice(from bars: [Candle], period: CandlePeriod) -> [Candle] {
        guard bars.count > 1 else { return bars }
        let threshold = period.seconds * 1.5
        for i in stride(from: bars.count - 1, through: 1, by: -1) {
            if bars[i].time - bars[i - 1].time > threshold {
                return Array(bars[i...])
            }
        }
        return bars
    }

    /// Merges a fresh recent snapshot (`incoming`) onto `existing` closed bars.
    /// If `existing` is stale and disconnected from `incoming` (e.g. disk cache from days ago),
    /// drops the stale disconnected prefix instead of stitching a multi-day hole into the chart.
    nonisolated static func mergeFreshSnapshot(
        existing: [Candle],
        incoming: [Candle],
        period: CandlePeriod
    ) -> (merged: [Candle], droppedStalePrefix: Bool) {
        let validIncoming = incoming.filter(\.isValid)
        guard !validIncoming.isEmpty else { return (existing, false) }
        var inMap: [Double: Candle] = [:]
        for c in validIncoming { inMap[c.time] = c }
        let sortedIncoming = inMap.values.sorted { $0.time < $1.time }

        guard let existingLast = existing.last, let incomingFirst = sortedIncoming.first else {
            return (sortedIncoming, false)
        }
        if incomingFirst.time > existingLast.time + period.seconds * 1.5 {
            return (sortedIncoming, true)
        }
        var combined: [Double: Candle] = [:]
        for c in existing { combined[c.time] = c }
        for c in sortedIncoming { combined[c.time] = c }
        return (combined.values.sorted { $0.time < $1.time }, false)
    }

    func switchTo(symbol: String, period: CandlePeriod) {
        let normalized = symbol.isEmpty ? "ETH-USDT-SWAP" : symbol
        guard normalized != activeSymbol || period != activePeriod || candles.isEmpty else { return }
        activeSymbol = normalized
        activePeriod = period
        fetchPeriod = period.fetchSource
        let display = period
        let fp = period.fetchSource
        error = nil
        hasMoreHistory = true
        nextBeforeMs = nil
        lastHistoryFailureAt = nil
        lastCloseMs = 0
        liveMap.removeAll()
        livePrice = nil
        unfillableGapKeys.removeAll()
        wsWasEverConnected = false

        loadTask?.cancel()
        wsTask?.cancel()
        refreshTask?.cancel()
        repairTask?.cancel()
        repairTask = nil

        // 1. Instant disk cache hydration (<1ms) so switching tabs/coins feels immediate.
        if let cached = readDiskCache(symbol: normalized, period: fp) {
            closedBars = cached
            candles = CandleAggregator.aggregate(cached, into: display)
            livePrice = cached.last?.close
        } else {
            closedBars = []
            candles = []
        }

        loadTask = Task { [weak self] in
            await self?.fetchInitial(symbol: normalized, period: fp)
        }
        startWebSocket(symbol: normalized, period: fp)
        startLivePoll(symbol: normalized, period: fp)
    }

    func forceRefresh() {
        guard !activeSymbol.isEmpty else { return }
        loadTask?.cancel()
        loadTask = Task { [weak self] in
            guard let self else { return }
            await self.fetchInitial(symbol: self.activeSymbol, period: self.fetchPeriod)
        }
    }

    func ensureCovers(timeSeconds: Double, maxPages: Int = 10) {
        guard timeSeconds.isFinite, timeSeconds > 0, !activeSymbol.isEmpty else { return }
        let sym = activeSymbol
        let per = fetchPeriod
        Task { [weak self] in
            guard let self else { return }
            for _ in 0..<25 where self.loading {
                try? await Task.sleep(for: .milliseconds(80))
            }
            for _ in 0..<maxPages {
                guard sym == self.activeSymbol, per == self.fetchPeriod, self.hasMoreHistory else { break }
                guard let earliest = self.closedBars.first?.time, earliest > timeSeconds - per.seconds * 20 else { break }
                if self.loadingMore {
                    try? await Task.sleep(for: .milliseconds(120))
                    continue
                }
                self.loadingMore = true
                let added = await self.fetchOlderPage(symbol: sym, period: per, beforeSeconds: earliest)
                self.loadingMore = false
                if !added { break }
            }
        }
    }

    func loadOlderIfNeeded() {
        guard !loadingMore, hasMoreHistory, let earliest = closedBars.first?.time, !activeSymbol.isEmpty else { return }
        if let failAt = lastHistoryFailureAt, Date().timeIntervalSince(failAt) < 2.0 { return }
        let sym = activeSymbol
        let per = fetchPeriod
        loadingMore = true
        Task { [weak self] in
            guard let self else { return }
            defer { self.loadingMore = false }
            _ = await self.fetchOlderPage(symbol: sym, period: per, beforeSeconds: earliest)
        }
    }

    @discardableResult
    private func fetchOlderPage(symbol: String, period: CandlePeriod, beforeSeconds: Double) async -> Bool {
        let earliestMs = Int64(beforeSeconds * 1000)
        let beforeMs = min(nextBeforeMs ?? earliestMs, earliestMs)

        // Fast-path: 1-2ms read from local SSD full-history SQLite when available
        if let localSnap: FullHistoryCandlesPayload = try? await MonitorAPI.shared.get(
            "/api/full-history/candles",
            query: [
                URLQueryItem(name: "symbol", value: symbol),
                URLQueryItem(name: "period", value: period.rawValue),
                URLQueryItem(name: "before_ms", value: String(beforeMs)),
                URLQueryItem(name: "limit", value: "600"),
            ],
            timeout: 3
        ), localSnap.source == "local_full_history" {
            guard symbol == activeSymbol, period == fetchPeriod else { return false }
            let older = localSnap.candles.filter(\.isValid).sorted { $0.time < $1.time }
            let stepMs = Int64(period.seconds * 1000)
            let isContiguousAtJoin: Bool
            if let lastOlder = older.last {
                isContiguousAtJoin = Int64(lastOlder.time * 1000) >= beforeMs - Int64(Double(stepMs) * 1.5)
            } else {
                isContiguousAtJoin = (localSnap.hasMoreOlder == false)
            }
            if isContiguousAtJoin {
                if localSnap.hasMoreOlder == false || older.isEmpty {
                    hasMoreHistory = false
                }
                if !older.isEmpty {
                    lastHistoryFailureAt = nil
                    if let oldest = older.first {
                        nextBeforeMs = min(nextBeforeMs ?? Int64(oldest.time * 1000), Int64(oldest.time * 1000))
                    }
                    mergeClosed(older, preferIncoming: false)
                    writeDiskCache(closedBars, symbol: symbol, period: period)
                    scheduleGapRepairIfNeeded()
                    return true
                }
                if localSnap.hasMoreOlder == false {
                    return false
                }
            }
        }

        do {
            let payload: HistoryCandlesPayload = try await MonitorAPI.shared.get(
                "/api/monday-fib/history",
                query: [
                    URLQueryItem(name: "symbol", value: symbol),
                    URLQueryItem(name: "period", value: period.rawValue),
                    URLQueryItem(name: "before_ms", value: String(beforeMs)),
                ],
                timeout: 12
            )
            guard symbol == activeSymbol, period == fetchPeriod else { return false }
            lastHistoryFailureAt = nil
            let older = (payload.candles ?? []).filter(\.isValid)
            if let nb = payload.nextBeforeMs, nb.isFinite, nb > 0 {
                nextBeforeMs = min(nextBeforeMs ?? Int64(nb), Int64(nb))
            } else if let oldest = older.min(by: { $0.time < $1.time }) {
                nextBeforeMs = min(nextBeforeMs ?? Int64(oldest.time * 1000), Int64(oldest.time * 1000))
            }
            if payload.hasMore == false || older.isEmpty {
                hasMoreHistory = false
            }
            if !older.isEmpty {
                mergeClosed(older, preferIncoming: false)
                writeDiskCache(closedBars, symbol: symbol, period: period)
                scheduleGapRepairIfNeeded()
                return true
            }
            // Fallback to direct OKX public history-candles when local monitor hasn't backfilled this cold symbol yet
            let okxOlder = await MonitorAPI.shared.fetchOkxHistoricalCandles(
                instId: symbol,
                period: period,
                startMs: max(0, beforeMs - Int64(period.seconds * 300_000)),
                endMs: beforeMs - 1,
                maxPages: 1
            )
            guard symbol == activeSymbol, period == fetchPeriod else { return false }
            if !okxOlder.isEmpty {
                hasMoreHistory = true
                if let oldest = okxOlder.first {
                    nextBeforeMs = min(nextBeforeMs ?? Int64(oldest.time * 1000), Int64(oldest.time * 1000))
                }
                mergeClosed(okxOlder, preferIncoming: false)
                writeDiskCache(closedBars, symbol: symbol, period: period)
                scheduleGapRepairIfNeeded()
                return true
            }
            return false
        } catch {
            // Direct OKX fallback on local timeout/error so cold symbols always paginate smoothly
            let okxOlder = await MonitorAPI.shared.fetchOkxHistoricalCandles(
                instId: symbol,
                period: period,
                startMs: max(0, beforeMs - Int64(period.seconds * 300_000)),
                endMs: beforeMs - 1,
                maxPages: 1
            )
            guard symbol == activeSymbol, period == fetchPeriod else { return false }
            if !okxOlder.isEmpty {
                lastHistoryFailureAt = nil
                if let oldest = okxOlder.first {
                    nextBeforeMs = min(nextBeforeMs ?? Int64(oldest.time * 1000), Int64(oldest.time * 1000))
                }
                mergeClosed(okxOlder, preferIncoming: false)
                writeDiskCache(closedBars, symbol: symbol, period: period)
                scheduleGapRepairIfNeeded()
                return true
            }
            lastHistoryFailureAt = Date()
            return false
        }
    }

    private func applyFreshSnapshot(_ incoming: [Candle], symbol: String, period: CandlePeriod) {
        let valid = incoming.filter(\.isValid)
        guard !valid.isEmpty else { return }
        let (merged, droppedStale) = Self.mergeFreshSnapshot(existing: closedBars, incoming: valid, period: period)
        closedBars = merged
        if droppedStale {
            nextBeforeMs = nil
            hasMoreHistory = true
            unfillableGapKeys.removeAll()
        }
        rebuildMerged()
        writeDiskCache(closedBars, symbol: symbol, period: period)
    }

    private func fetchInitial(symbol: String, period: CandlePeriod) async {
        loading = true
        defer { loading = false }

        // Race direct OKX public 300-bar fetch (~150ms) alongside local monitor cache so ANY cold symbol opens instantly!
        let directOkxTask = Task {
            await MonitorAPI.shared.fetchOkxDirectCandles(instId: symbol, period: period, limit: 300)
        }
        let localSnapTask = Task<MondayCandlesPayload?, Never> {
            try? await MonitorAPI.shared.get(
                "/api/monday-fib/candles",
                query: [
                    URLQueryItem(name: "symbol", value: symbol),
                    URLQueryItem(name: "period", value: period.rawValue),
                    URLQueryItem(name: "wait_ms", value: "2200"),
                ],
                timeout: 6
            )
        }
        let liveReqTask = Task<LiveCandlesPayload?, Never> {
            try? await MonitorAPI.shared.get(
                "/api/monday-fib/live-candles",
                query: [
                    URLQueryItem(name: "symbol", value: symbol),
                    URLQueryItem(name: "period", value: period.rawValue),
                ],
                timeout: 4
            )
        }

        // 1. Apply direct OKX candles immediately (~150ms) so canvas fills with 300 contiguous bars on the spot
        let okxBars = await directOkxTask.value
        guard !Task.isCancelled, symbol == activeSymbol, period == fetchPeriod else {
            localSnapTask.cancel(); liveReqTask.cancel(); return
        }
        if !okxBars.isEmpty {
            let closed = okxBars.filter(\.confirmed)
            if !closed.isEmpty {
                applyFreshSnapshot(closed, symbol: symbol, period: period)
            }
            if let forming = okxBars.last, !forming.confirmed {
                liveMap[forming.time] = forming
                livePrice = forming.close
                rebuildMerged()
            }
            error = nil
        }

        // 2. Merge authoritative local backend snapshot & live bars seamlessly when ready
        let snap = await localSnapTask.value
        let live = await liveReqTask.value
        guard !Task.isCancelled, symbol == activeSymbol, period == fetchPeriod else { return }

        if let snap {
            let validClosed = snap.candles.filter(\.isValid).sorted { $0.time < $1.time }
            if !validClosed.isEmpty {
                applyFreshSnapshot(validClosed, symbol: symbol, period: period)
                lastCloseMs = snap.lastCloseMs ?? ((validClosed.last!.time + period.seconds) * 1000)
            }
            if candles.isEmpty {
                error = snap.error
            }
        }
        if let live {
            ingestLivePayload(live)
        }
        promoteContiguousConfirmedLiveBars(symbol: symbol, period: period)
        rebuildMerged()

        // Pre-warm one extra page of older history if initial snapshot is shallow (< 350 bars)
        if closedBars.count < 350, hasMoreHistory, let earliest = closedBars.first?.time {
            _ = await fetchOlderPage(symbol: symbol, period: period, beforeSeconds: earliest)
        }

        // Backfill any residual internal gaps before settling
        await repairInternalGaps(symbol: symbol, period: period)
    }

    private func startLivePoll(symbol: String, period: CandlePeriod) {
        refreshTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(12))
                guard !Task.isCancelled, let self else { break }
                if let live: LiveCandlesPayload = try? await MonitorAPI.shared.get(
                    "/api/monday-fib/live-candles",
                    query: [
                        URLQueryItem(name: "symbol", value: symbol),
                        URLQueryItem(name: "period", value: period.rawValue),
                    ],
                    timeout: 6
                ), symbol == self.activeSymbol, period == self.fetchPeriod {
                    self.ingestLivePayload(live)
                    self.promoteContiguousConfirmedLiveBars(symbol: symbol, period: period)
                    self.rebuildMerged()
                    self.scheduleGapRepairIfNeeded()
                }
            }
        }
    }

    private func startWebSocket(symbol: String, period: CandlePeriod) {
        wsTask = Task { [weak self] in
            let endpoints = [
                URL(string: "wss://ws.okx.com:8443/ws/v5/business")!,
                URL(string: "wss://wsaws.okx.com:8443/ws/v5/business")!,
            ]
            let channel = "candle" + period.nativeBar
            var attempt = 0

            while !Task.isCancelled {
                let cfg = URLSessionConfiguration.ephemeral
                cfg.timeoutIntervalForRequest = 12
                cfg.waitsForConnectivity = false
                let session = URLSession(configuration: cfg)
                let url = endpoints[attempt % endpoints.count]
                let ws = session.webSocketTask(with: url)
                ws.resume()

                let sub = "{\"op\":\"subscribe\",\"args\":[{\"channel\":\"\(channel)\",\"instId\":\"\(symbol)\"}]}"
                do {
                    try await ws.send(.string(sub))
                } catch {
                    ws.cancel(with: .goingAway, reason: nil)
                    session.invalidateAndCancel()
                    await MainActor.run { self?.wsConnected = false }
                    attempt += 1
                    let backoff = min(6, max(1, attempt))
                    try? await Task.sleep(for: .seconds(backoff))
                    continue
                }

                let pingTask = Task {
                    while !Task.isCancelled {
                        try? await Task.sleep(for: .seconds(20))
                        guard !Task.isCancelled else { break }
                        do {
                            try await ws.send(.string("ping"))
                        } catch {
                            ws.cancel(with: .goingAway, reason: nil)
                            break
                        }
                    }
                }

                var receivedAny = false
                while !Task.isCancelled {
                    do {
                        let message = try await ws.receive()
                        if !receivedAny {
                            receivedAny = true
                            attempt = 0
                            await MainActor.run {
                                guard let self else { return }
                                let isReconnect = self.wsWasEverConnected
                                self.wsWasEverConnected = true
                                self.wsConnected = true
                                if isReconnect, symbol == self.activeSymbol, period == self.fetchPeriod {
                                    self.scheduleGapRepairIfNeeded(forceTailSync: true)
                                }
                            }
                        }
                        if case .string(let text) = message, text != "pong" {
                            self?.handleWSMessage(text, expectedSymbol: symbol, expectedChannel: channel, period: period)
                        }
                    } catch {
                        break
                    }
                }
                pingTask.cancel()
                ws.cancel(with: .goingAway, reason: nil)
                session.invalidateAndCancel()
                await MainActor.run { self?.wsConnected = false }
                guard !Task.isCancelled else { break }
                attempt += 1
                let backoff = min(6, max(1, attempt))
                try? await Task.sleep(for: .seconds(backoff))
            }
        }
    }

    private func handleWSMessage(_ text: String, expectedSymbol: String, expectedChannel: String, period: CandlePeriod) {
        guard expectedSymbol == activeSymbol, period == fetchPeriod,
              let data = text.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let arg = obj["arg"] as? [String: Any],
              arg["instId"] as? String == expectedSymbol,
              arg["channel"] as? String == expectedChannel,
              let rows = obj["data"] as? [[Any]] else {
            return
        }

        var changed = false
        for r in rows where r.count >= 9 {
            guard let tMs = Double(String(describing: r[0])),
                  let o = Double(String(describing: r[1])),
                  let h = Double(String(describing: r[2])),
                  let l = Double(String(describing: r[3])),
                  let c = Double(String(describing: r[4])),
                  let v = Double(String(describing: r[5])) else { continue }
            let conf = String(describing: r[8]) == "1"
            let candle = Candle(time: tMs / 1000.0, open: o, high: h, low: l, close: c, volume: v, confirmed: conf)
            guard candle.isValid else { continue }
            if let existing = liveMap[candle.time], existing.confirmed && !candle.confirmed { continue }
            liveMap[candle.time] = candle
            changed = true
        }
        if changed {
            promoteContiguousConfirmedLiveBars(symbol: expectedSymbol, period: period)
            rebuildMerged()
            scheduleGapRepairIfNeeded()
        }
    }

    private func ingestLivePayload(_ live: LiveCandlesPayload) {
        for var c in live.closedCandles ?? [] where c.isValid {
            c.confirmed = true
            liveMap[c.time] = c
        }
        if var forming = live.formingCandle, forming.isValid {
            forming.confirmed = false
            if liveMap[forming.time]?.confirmed != true {
                liveMap[forming.time] = forming
            }
        }
    }

    /// Promotes confirmed bars from `liveMap` into `closedBars` only when contiguous with `closedBars.last`.
    /// Disconnected future bars remain in `liveMap` until gap repair backfills the missing span.
    private func promoteContiguousConfirmedLiveBars(symbol: String, period: CandlePeriod) {
        guard !closedBars.isEmpty, !liveMap.isEmpty else { return }
        let threshold = period.seconds * 1.5
        let confirmedSorted = liveMap.values.filter(\.confirmed).sorted { $0.time < $1.time }
        var promoted: [Candle] = []
        var cursorLast = closedBars.last!.time
        for bar in confirmedSorted {
            if bar.time <= cursorLast + threshold {
                promoted.append(bar)
                cursorLast = max(cursorLast, bar.time)
                liveMap.removeValue(forKey: bar.time)
            } else {
                break
            }
        }
        if !promoted.isEmpty {
            mergeClosed(promoted, preferIncoming: true)
            writeDiskCache(closedBars, symbol: symbol, period: period)
        }
    }

    // MARK: - Automatic Internal Gap Repair

    private func gapKey(symbol: String, period: CandlePeriod, gap: CandleGap) -> String {
        "\(symbol)|\(period.rawValue)|\(Int64(gap.leftTime))|\(Int64(gap.rightTime))"
    }

    private func repairableGaps(symbol: String, period: CandlePeriod) -> [CandleGap] {
        Self.internalGaps(in: rawMergedBars(), period: period).filter { gap in
            gap.missingBars <= 1200 && !unfillableGapKeys.contains(gapKey(symbol: symbol, period: period, gap: gap))
        }
    }

    private func scheduleGapRepairIfNeeded(forceTailSync: Bool = false) {
        guard !activeSymbol.isEmpty, repairTask == nil else { return }
        let sym = activeSymbol
        let per = fetchPeriod
        guard forceTailSync || !repairableGaps(symbol: sym, period: per).isEmpty else { return }

        repairTask = Task { [weak self] in
            defer { self?.repairTask = nil }
            guard let self else { return }
            if forceTailSync {
                await self.syncRecentTailAfterReconnect(symbol: sym, period: per)
            }
            await self.repairInternalGaps(symbol: sym, period: per)
        }
    }

    private func syncRecentTailAfterReconnect(symbol: String, period: CandlePeriod) async {
        guard symbol == activeSymbol, period == fetchPeriod else { return }
        if let lastClosed = closedBars.last?.time,
           Date().timeIntervalSince1970 - lastClosed < period.seconds * 1.5 {
            return
        }
        let okxBars = await MonitorAPI.shared.fetchOkxDirectCandles(instId: symbol, period: period, limit: 300)
        guard !Task.isCancelled, symbol == activeSymbol, period == fetchPeriod, !okxBars.isEmpty else { return }
        let closed = okxBars.filter(\.confirmed)
        if !closed.isEmpty {
            applyFreshSnapshot(closed, symbol: symbol, period: period)
        }
        if let forming = okxBars.last, !forming.confirmed {
            liveMap[forming.time] = forming
            rebuildMerged()
        }
    }

    private func repairInternalGaps(symbol: String, period: CandlePeriod) async {
        guard !Task.isCancelled, symbol == activeSymbol, period == fetchPeriod else { return }
        // Prioritize gaps closest to the live right edge; cap per pass to stay snappy.
        let targets = Array(repairableGaps(symbol: symbol, period: period).reversed().prefix(4))
        guard !targets.isEmpty else { return }

        let step = period.seconds
        let stepMs = period.ms
        let nowMs = Int64(Date().timeIntervalSince1970 * 1000)

        for gap in targets {
            guard !Task.isCancelled, symbol == activeSymbol, period == fetchPeriod else { return }
            let key = gapKey(symbol: symbol, period: period, gap: gap)
            let minSec = gap.leftTime + step * 0.5
            let maxSec = gap.rightTime - step * 0.5
            let startMs = Int64((gap.leftTime + step) * 1000)
            let endMs = Int64((gap.rightTime - step) * 1000)
            guard startMs <= endMs else {
                unfillableGapKeys.insert(key)
                continue
            }

            var collected: [Double: Candle] = [:]

            // 1. Local SSD full-history fast path (1-2ms)
            let localLimit = min(2400, max(20, gap.missingBars + 12))
            if let localSnap: FullHistoryCandlesPayload = try? await MonitorAPI.shared.get(
                "/api/full-history/candles",
                query: [
                    URLQueryItem(name: "symbol", value: symbol),
                    URLQueryItem(name: "period", value: period.rawValue),
                    URLQueryItem(name: "before_ms", value: String(endMs + stepMs)),
                    URLQueryItem(name: "limit", value: String(localLimit)),
                ],
                timeout: 3
            ), localSnap.source == "local_full_history" {
                for bar in localSnap.candles where bar.isValid && bar.time >= minSec && bar.time <= maxSec {
                    collected[bar.time] = bar
                }
            }

            // 2. If still incomplete and close to now, fetch direct OKX recent candles (~150ms)
            if collected.count < gap.missingBars, nowMs - startMs <= Int64(290.0 * Double(stepMs)) {
                let recent = await MonitorAPI.shared.fetchOkxDirectCandles(
                    instId: symbol,
                    period: period,
                    limit: min(300, max(50, gap.missingBars + 30))
                )
                for bar in recent where bar.isValid && bar.confirmed && bar.time >= minSec && bar.time <= maxSec {
                    collected[bar.time] = bar
                }
            }

            // 3. Fallback to OKX public history-candles for exact range
            if collected.count < gap.missingBars {
                let pages = min(6, max(1, (gap.missingBars + 299) / 300 + 1))
                let hist = await MonitorAPI.shared.fetchOkxHistoricalCandles(
                    instId: symbol,
                    period: period,
                    startMs: startMs,
                    endMs: endMs,
                    maxPages: pages
                )
                for bar in hist where bar.isValid && bar.time >= minSec && bar.time <= maxSec {
                    collected[bar.time] = bar
                }
            }

            guard !Task.isCancelled, symbol == activeSymbol, period == fetchPeriod else { return }
            let filled = collected.values.sorted { $0.time < $1.time }
            if filled.isEmpty {
                unfillableGapKeys.insert(key)
                continue
            }

            mergeClosed(filled, preferIncoming: false)
            promoteContiguousConfirmedLiveBars(symbol: symbol, period: period)
            rebuildMerged()
            writeDiskCache(closedBars, symbol: symbol, period: period)

            // Mark any residual sub-gaps inside this attempted span as unfillable (e.g. genuine exchange maintenance)
            for residual in Self.internalGaps(in: rawMergedBars(), period: period)
            where residual.leftTime >= gap.leftTime - 1 && residual.rightTime <= gap.rightTime + 1 {
                unfillableGapKeys.insert(gapKey(symbol: symbol, period: period, gap: residual))
            }
        }
    }

    private func mergeClosed(_ incoming: [Candle], preferIncoming: Bool = false) {
        var map: [Double: Candle] = [:]
        if preferIncoming {
            for c in closedBars { map[c.time] = c }
            for c in incoming { map[c.time] = c }
        } else {
            for c in incoming { map[c.time] = c }
            for c in closedBars { map[c.time] = c }
        }
        closedBars = map.values.sorted { $0.time < $1.time }
        rebuildMerged()
    }

    private func rebuildMerged() {
        var map: [Double: Candle] = [:]
        for c in closedBars { map[c.time] = c }
        for (t, c) in liveMap {
            if let old = map[t], old.confirmed && !c.confirmed { continue }
            map[t] = c
        }
        let sorted = map.values.sorted { $0.time < $1.time }
        candles = CandleAggregator.aggregate(sorted, into: activePeriod)
        if let last = sorted.last {
            livePrice = last.close
        }
    }

    /// Fetch-period bars (closed + live) before any derived-period aggregation; used for gap detection.
    private func rawMergedBars() -> [Candle] {
        guard activePeriod.isDerived else { return candles }
        var map: [Double: Candle] = [:]
        for c in closedBars { map[c.time] = c }
        for (t, c) in liveMap where map[t] == nil || !(map[t]!.confirmed && !c.confirmed) { map[t] = c }
        return map.values.sorted { $0.time < $1.time }
    }

    private func cacheFile(symbol: String, period: CandlePeriod) -> URL {
        cacheDir.appendingPathComponent("\(symbol)_\(period.rawValue).json")
    }

    func readDiskCache(symbol: String, period: CandlePeriod) -> [Candle]? {
        let url = cacheFile(symbol: symbol, period: period)
        guard let attrs = try? FileManager.default.attributesOfItem(atPath: url.path),
              let modified = attrs[.modificationDate] as? Date,
              Date().timeIntervalSince(modified) < 7 * 86_400,
              let data = try? Data(contentsOf: url),
              let rows = try? decoder.decode([Candle].self, from: data) else {
            return nil
        }
        let sorted = rows.filter(\.isValid).sorted { $0.time < $1.time }
        guard !sorted.isEmpty else { return nil }
        let clean = Self.trailingContiguousSlice(from: sorted, period: period)
        if clean.count < sorted.count {
            writeDiskCache(clean, symbol: symbol, period: period)
        }
        return clean
    }

    func writeDiskCache(_ rows: [Candle], symbol: String, period: CandlePeriod) {
        let sorted = rows.filter(\.isValid).sorted { $0.time < $1.time }
        let contiguous = Self.trailingContiguousSlice(from: sorted, period: period)
        guard !contiguous.isEmpty else { return }
        let trimmed = Array(contiguous.suffix(2400))
        try? FileManager.default.createDirectory(at: cacheDir, withIntermediateDirectories: true)
        if let data = try? encoder.encode(trimmed) {
            try? data.write(to: cacheFile(symbol: symbol, period: period), options: .atomic)
        }
    }
}

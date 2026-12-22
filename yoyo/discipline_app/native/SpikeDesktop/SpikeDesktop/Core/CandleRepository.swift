import AppKit
import Foundation

struct CandleGap: Equatable {
    let leftTime: Double
    let rightTime: Double
    let missingBars: Int
}

private final class WorkspaceWakeObservation {
    private let center: NotificationCenter
    private let token: NSObjectProtocol

    init(center: NotificationCenter, token: NSObjectProtocol) {
        self.center = center
        self.token = token
    }

    deinit {
        center.removeObserver(token)
    }
}

private struct PrewarmDiskSnapshot: @unchecked Sendable {
    let candles: [Candle]
    let modifiedAt: Date
}

private struct PrewarmJob {
    let generation: UInt64
    let diskTask: Task<PrewarmDiskSnapshot?, Never>
    let commitTask: Task<Void, Never>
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
    private(set) var lastSuccessfulUpdateAt: Date?
    private(set) var lastUpdateError: String?
    private(set) var isPaused = true
    private(set) var hasLiveUpdate = false
    private(set) var historyRevision: UInt64 = 0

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
    private var activeWebSocket: URLSessionWebSocketTask?
    private var refreshTask: Task<Void, Never>?
    private var repairTask: Task<Void, Never>?
    private var wsGeneration: UInt64 = 0
    private var pollGeneration: UInt64 = 0
    private var repairGeneration: UInt64 = 0
    private var unfillableGapKeys: Set<String> = []
    private var wsWasEverConnected = false
    @ObservationIgnored private var wakeObserver: WorkspaceWakeObservation?

    private var closedBars: [Candle] = []
    private var liveMap: [Double: Candle] = [:]

    private let encoder = JSONEncoder()
    private let decoder = JSONDecoder()
    private let customCacheDir: URL?

    private struct WarmCacheEntry {
        var candles: [Candle]
        var lastAccess: UInt64
        var modifiedAt: Date
    }

    private static let warmCacheEntryLimit = 2400
    private static let warmCacheCapacity = 8
    private static var warmCache: [String: WarmCacheEntry] = [:]
    private static var warmCacheClock: UInt64 = 0
    private static var prewarmJobs: [String: PrewarmJob] = [:]
    private static var prewarmGenerationClock: UInt64 = 0

    init(cacheDir: URL? = nil) {
        self.customCacheDir = cacheDir
        let center = NSWorkspace.shared.notificationCenter
        let token = center.addObserver(
            forName: NSWorkspace.didWakeNotification,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            Task { @MainActor [weak self] in
                self?.handleSystemWake()
            }
        }
        self.wakeObserver = WorkspaceWakeObservation(center: center, token: token)
    }

    private var cacheDir: URL {
        if let customCacheDir { return customCacheDir }
        return Self.defaultCacheDir
    }

    private static var defaultCacheDir: URL {
        let base = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        return base.appendingPathComponent("com.spike.desktop/candles", isDirectory: true)
    }

    private static func warmCacheKey(symbol: String, period: CandlePeriod) -> String {
        "\(symbol.uppercased())|\(period.rawValue)"
    }

    /// Keeps only recent valid bars so adjacent-tab warming has a predictable memory ceiling.
    nonisolated static func boundedWarmSnapshot(_ bars: [Candle], limit: Int = 600) -> [Candle] {
        guard limit > 0 else { return [] }
        var byTime: [Double: Candle] = [:]
        for candle in bars where candle.isValid {
            byTime[candle.time] = candle
        }
        return Array(byTime.values.sorted { $0.time < $1.time }.suffix(limit))
    }

    nonisolated static func adjacentPrewarmCandidates(_ symbols: [String], limit: Int = 2) -> [String] {
        guard limit > 0 else { return [] }
        var seen: Set<String> = []
        var candidates: [String] = []
        for rawSymbol in symbols {
            let symbol = rawSymbol.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
            guard !symbol.isEmpty, seen.insert(symbol).inserted else { continue }
            candidates.append(symbol)
            if candidates.count >= limit { break }
        }
        return candidates
    }

    private static func cachedWarmSnapshot(symbol: String, period: CandlePeriod) -> [Candle]? {
        let key = warmCacheKey(symbol: symbol, period: period)
        guard var entry = warmCache[key] else { return nil }
        guard Date().timeIntervalSince(entry.modifiedAt) < 7 * 86_400 else {
            warmCache.removeValue(forKey: key)
            return nil
        }
        warmCacheClock &+= 1
        entry.lastAccess = warmCacheClock
        warmCache[key] = entry
        return entry.candles
    }

    private static func cacheWarmSnapshot(
        _ bars: [Candle],
        symbol: String,
        period: CandlePeriod,
        modifiedAt: Date = Date(),
        alreadySortedAndUnique: Bool = false
    ) {
        let snapshot = alreadySortedAndUnique
            ? Array(bars.suffix(warmCacheEntryLimit))
            : boundedWarmSnapshot(bars, limit: warmCacheEntryLimit)
        guard !snapshot.isEmpty else { return }
        warmCacheClock &+= 1
        warmCache[warmCacheKey(symbol: symbol, period: period)] = WarmCacheEntry(
            candles: snapshot,
            lastAccess: warmCacheClock,
            modifiedAt: modifiedAt
        )
        while warmCache.count > warmCacheCapacity {
            guard let oldestKey = warmCache.min(by: { $0.value.lastAccess < $1.value.lastAccess })?.key else { break }
            warmCache.removeValue(forKey: oldestKey)
        }
    }

    /// Warms only the two caller-selected adjacent symbols from the bounded memory/disk cache.
    /// Disk reads and decoding run in cancellable background tasks; no network request is made.
    static func prewarmAdjacent(symbols: [String], period: CandlePeriod) {
        let fetchPeriod = period.fetchSource
        let candidates = adjacentPrewarmCandidates(symbols)
        let candidateKeys = Set(candidates.map { warmCacheKey(symbol: $0, period: fetchPeriod) })
        for key in Array(prewarmJobs.keys) where !candidateKeys.contains(key) {
            guard let job = prewarmJobs.removeValue(forKey: key) else { continue }
            job.commitTask.cancel()
            job.diskTask.cancel()
        }

        for symbol in candidates {
            let key = warmCacheKey(symbol: symbol, period: fetchPeriod)
            guard cachedWarmSnapshot(symbol: symbol, period: fetchPeriod) == nil,
                  prewarmJobs[key] == nil else { continue }

            let file = defaultCacheDir.appendingPathComponent("\(symbol)_\(fetchPeriod.rawValue).json")
            let periodRawValue = fetchPeriod.rawValue
            let diskTask = Task.detached(priority: .utility) { () -> PrewarmDiskSnapshot? in
                guard !Task.isCancelled,
                      let attributes = try? FileManager.default.attributesOfItem(atPath: file.path),
                      let modifiedAt = attributes[.modificationDate] as? Date,
                      Date().timeIntervalSince(modifiedAt) < 7 * 86_400,
                      let data = try? Data(contentsOf: file),
                      !Task.isCancelled,
                      let decoded = try? JSONDecoder().decode([Candle].self, from: data),
                      let period = CandlePeriod(rawValue: periodRawValue) else {
                    return nil
                }
                let bounded = CandleRepository.boundedWarmSnapshot(decoded, limit: 2400)
                let contiguous = CandleRepository.trailingContiguousSlice(from: bounded, period: period)
                guard !Task.isCancelled, !contiguous.isEmpty else { return nil }
                return PrewarmDiskSnapshot(candles: contiguous, modifiedAt: modifiedAt)
            }

            prewarmGenerationClock &+= 1
            let generation = prewarmGenerationClock
            let commitTask = Task { @MainActor in
                let result = await diskTask.value
                guard !Task.isCancelled,
                      prewarmJobs[key]?.generation == generation else { return }
                if let result, Date().timeIntervalSince(result.modifiedAt) < 7 * 86_400 {
                    if cachedWarmSnapshot(symbol: symbol, period: fetchPeriod) == nil {
                        cacheWarmSnapshot(
                            result.candles,
                            symbol: symbol,
                            period: fetchPeriod,
                            modifiedAt: result.modifiedAt,
                            alreadySortedAndUnique: true
                        )
                    }
                }
                prewarmJobs.removeValue(forKey: key)
            }
            prewarmJobs[key] = PrewarmJob(
                generation: generation,
                diskTask: diskTask,
                commitTask: commitTask
            )
        }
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

    nonisolated static func expectedLatestClosedBarOpenTime(now: Double, period: CandlePeriod) -> Double {
        let step = period.seconds
        if period == .w1 {
            let mondayOffset = 3 * 86_400.0
            return floor((now + mondayOffset) / step) * step - mondayOffset - step
        }
        return floor(now / step) * step - step
    }

    nonisolated static func needsTailSync(lastClosedTime: Double?, now: Double, period: CandlePeriod) -> Bool {
        guard now.isFinite, now > 0 else { return false }
        guard let lastClosedTime, lastClosedTime.isFinite, lastClosedTime > 0 else { return true }
        let expected = expectedLatestClosedBarOpenTime(now: now, period: period)
        return expected - lastClosedTime > period.seconds * 0.5
    }

    nonisolated static func aggregateRealtimeTail(from bars: [Candle], into period: CandlePeriod) -> Candle? {
        CandleAggregator.aggregate(bars.sorted { $0.time < $1.time }, into: period).last
    }

    nonisolated static func latestRealtimeCandle(closedBars: [Candle], liveBars: [Candle]) -> Candle? {
        var latest = closedBars.last
        for bar in liveBars {
            if let current = latest {
                if bar.time < current.time { continue }
                if bar.time == current.time && current.confirmed && !bar.confirmed { continue }
            }
            latest = bar
        }
        return latest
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

    nonisolated static func mergeReconnectSnapshot(
        existing: [Candle],
        incoming: [Candle],
        period: CandlePeriod
    ) -> (merged: [Candle], droppedStalePrefix: Bool) {
        let fresh = mergeFreshSnapshot(existing: existing, incoming: incoming, period: period)
        guard fresh.droppedStalePrefix,
              let existingLast = existing.last?.time,
              let incomingFirst = incoming.filter(\.isValid).min(by: { $0.time < $1.time })?.time else {
            return fresh
        }
        let gapSeconds = incomingFirst - existingLast
        let missingBars = Int((gapSeconds / period.seconds).rounded()) - 1
        guard missingBars > 0, missingBars <= 1200 else { return fresh }
        var byTime: [Double: Candle] = [:]
        for candle in existing where candle.isValid { byTime[candle.time] = candle }
        for candle in incoming where candle.isValid { byTime[candle.time] = candle }
        return (byTime.values.sorted { $0.time < $1.time }, false)
    }

    func switchTo(symbol: String, period: CandlePeriod, startStreaming: Bool = true) {
        let normalized = symbol.isEmpty ? "ETH-USDT-SWAP" : symbol
        let alreadySelected = normalized == activeSymbol && period == activePeriod
        guard !alreadySelected || candles.isEmpty || (isPaused && startStreaming) else { return }
        if !alreadySelected {
            lastSuccessfulUpdateAt = nil
            lastUpdateError = nil
        }
        activeSymbol = normalized
        activePeriod = period
        fetchPeriod = period.fetchSource
        let display = period
        let fp = period.fetchSource
        isPaused = !startStreaming
        wsConnected = false
        hasLiveUpdate = false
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
        wsGeneration &+= 1
        pollGeneration &+= 1
        repairGeneration &+= 1
        wsTask?.cancel()
        activeWebSocket?.cancel(with: .goingAway, reason: nil)
        activeWebSocket = nil
        refreshTask?.cancel()
        repairTask?.cancel()
        repairTask = nil

        // 1. Instant disk cache hydration (<1ms) so switching tabs/coins feels immediate.
        if customCacheDir == nil,
           let cached = Self.cachedWarmSnapshot(symbol: normalized, period: fp) {
            closedBars = cached
            candles = CandleAggregator.aggregate(cached, into: display)
            livePrice = cached.last?.close
        } else if let cached = readDiskCache(symbol: normalized, period: fp) {
            closedBars = cached
            candles = CandleAggregator.aggregate(cached, into: display)
            livePrice = cached.last?.close
        } else {
            closedBars = []
            candles = []
        }

        guard startStreaming else {
            wsConnected = false
            loadTask = nil
            refreshTask = nil
            return
        }
        loadTask = Task { [weak self] in
            await self?.fetchInitial(symbol: normalized, period: fp)
        }
        startWebSocket(symbol: normalized, period: fp)
        startLivePoll(symbol: normalized, period: fp)
    }

    func pause() {
        guard !isPaused else { return }
        isPaused = true
        hasLiveUpdate = false
        wsConnected = false
        loadTask?.cancel()
        loadTask = nil
        wsGeneration &+= 1
        pollGeneration &+= 1
        repairGeneration &+= 1
        wsTask?.cancel()
        wsTask = nil
        activeWebSocket?.cancel(with: .goingAway, reason: nil)
        activeWebSocket = nil
        refreshTask?.cancel()
        refreshTask = nil
        repairTask?.cancel()
        repairTask = nil
        loading = false
        loadingMore = false
    }

    func resume() {
        guard isPaused, !activeSymbol.isEmpty else { return }
        isPaused = false
        let symbol = activeSymbol
        let period = fetchPeriod
        if candles.isEmpty {
            loadTask = Task { [weak self] in
                await self?.fetchInitial(symbol: symbol, period: period)
            }
        }
        startWebSocket(symbol: symbol, period: period)
        startLivePoll(symbol: symbol, period: period)
        scheduleGapRepairIfNeeded(forceTailSync: true)
    }

    private func handleSystemWake() {
        guard !isPaused, !activeSymbol.isEmpty else { return }
        let symbol = activeSymbol
        let period = fetchPeriod
        wsTask?.cancel()
        refreshTask?.cancel()
        activeWebSocket?.cancel(with: .goingAway, reason: nil)
        activeWebSocket = nil
        repairGeneration &+= 1
        repairTask?.cancel()
        repairTask = nil
        wsConnected = false
        startWebSocket(symbol: symbol, period: period)
        startLivePoll(symbol: symbol, period: period)
        scheduleGapRepairIfNeeded(forceTailSync: true)
    }

    func forceRefresh() {
        guard !isPaused, !activeSymbol.isEmpty else { return }
        loadTask?.cancel()
        loadTask = Task { [weak self] in
            guard let self else { return }
            await self.fetchInitial(symbol: self.activeSymbol, period: self.fetchPeriod)
        }
    }

    func ensureCovers(timeSeconds: Double, maxPages: Int = 10) {
        guard !isPaused, timeSeconds.isFinite, timeSeconds > 0, !activeSymbol.isEmpty else { return }
        let sym = activeSymbol
        let per = fetchPeriod
        Task { [weak self] in
            guard let self else { return }
            for _ in 0..<25 where self.loading {
                try? await Task.sleep(for: .milliseconds(80))
            }
            for _ in 0..<maxPages {
                guard !self.isPaused, sym == self.activeSymbol, per == self.fetchPeriod, self.hasMoreHistory else { break }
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
        guard !isPaused, !loadingMore, hasMoreHistory, let earliest = closedBars.first?.time, !activeSymbol.isEmpty else { return }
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
            guard !isPaused, !Task.isCancelled, symbol == activeSymbol, period == fetchPeriod else { return false }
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
            guard !isPaused, !Task.isCancelled, symbol == activeSymbol, period == fetchPeriod else { return false }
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
            guard !isPaused, !Task.isCancelled, symbol == activeSymbol, period == fetchPeriod else { return false }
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
            guard !isPaused, !Task.isCancelled, symbol == activeSymbol, period == fetchPeriod else { return false }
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
        markUpdateSucceeded()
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

    private func applyReconnectSnapshot(_ incoming: [Candle], symbol: String, period: CandlePeriod) {
        let valid = incoming.filter(\.isValid)
        guard !valid.isEmpty else { return }
        let (merged, droppedStale) = Self.mergeReconnectSnapshot(
            existing: closedBars,
            incoming: valid,
            period: period
        )
        closedBars = merged
        if droppedStale {
            nextBeforeMs = nil
            hasMoreHistory = true
            unfillableGapKeys.removeAll()
        }
        markUpdateSucceeded()
        rebuildMerged()
        writeDiskCache(closedBars, symbol: symbol, period: period)
    }

    private func fetchInitial(symbol: String, period: CandlePeriod) async {
        loading = true
        defer { loading = false }
        let previousSuccessAt = lastSuccessfulUpdateAt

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
                if closedBarIndex(at: forming.time).map({ !closedBars[$0].confirmed }) ?? true {
                    liveMap[forming.time] = forming
                    livePrice = forming.close
                    rebuildMerged()
                    markUpdateSucceeded()
                }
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
        if lastSuccessfulUpdateAt == previousSuccessAt {
            let detail = snap?.error?.trimmingCharacters(in: .whitespacesAndNewlines)
            markUpdateFailed(detail.flatMap { $0.isEmpty ? nil : $0 } ?? "K 线快照暂不可用")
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
        guard !isPaused else { return }
        pollGeneration &+= 1
        let generation = pollGeneration
        refreshTask?.cancel()
        refreshTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(12))
                guard !Task.isCancelled, let self else { break }
                guard !self.isPaused else { break }
                do {
                    let live: LiveCandlesPayload = try await MonitorAPI.shared.get(
                        "/api/monday-fib/live-candles",
                        query: [
                            URLQueryItem(name: "symbol", value: symbol),
                            URLQueryItem(name: "period", value: period.rawValue),
                        ],
                        timeout: 6
                    )
                    guard !Task.isCancelled, generation == self.pollGeneration,
                          !self.isPaused, symbol == self.activeSymbol, period == self.fetchPeriod else { continue }
                    let update = self.ingestLivePayload(live)
                    let promoted = self.promoteContiguousConfirmedLiveBars(symbol: symbol, period: period)
                    if !promoted && update.changed {
                        self.rebuildRealtimeTail(earliestChange: update.confirmedChanged ? nil : live.formingCandle?.time)
                    }
                    if promoted || update.confirmedChanged {
                        self.scheduleGapRepairIfNeeded()
                    }
                } catch {
                    if !Task.isCancelled, generation == self.pollGeneration,
                       !self.isPaused, symbol == self.activeSymbol, period == self.fetchPeriod {
                        self.markUpdateFailed("K 线轮询失败")
                    }
                }
            }
        }
    }

    private func startWebSocket(symbol: String, period: CandlePeriod) {
        guard !isPaused else { return }
        wsGeneration &+= 1
        let generation = wsGeneration
        wsTask?.cancel()
        activeWebSocket?.cancel(with: .goingAway, reason: nil)
        activeWebSocket = nil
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
                self?.activeWebSocket = ws

                let sub = "{\"op\":\"subscribe\",\"args\":[{\"channel\":\"\(channel)\",\"instId\":\"\(symbol)\"}]}"
                do {
                    try await ws.send(.string(sub))
                } catch {
                    ws.cancel(with: .goingAway, reason: nil)
                    session.invalidateAndCancel()
                    await MainActor.run {
                        guard let self, self.wsGeneration == generation else { return }
                        self.wsConnected = false
                    }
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
                        guard !Task.isCancelled, let self, self.wsGeneration == generation,
                              !self.isPaused else { break }
                        guard case .string(let text) = message,
                              let rows = try Self.subscriptionRows(text, symbol: symbol, channel: channel) else { continue }
                        if !receivedAny {
                            receivedAny = true
                            attempt = 0
                            let isReconnect = self.wsWasEverConnected
                            self.wsWasEverConnected = true
                            self.wsConnected = true
                            if isReconnect { self.scheduleGapRepairIfNeeded(forceTailSync: true) }
                        }
                        if !rows.isEmpty {
                            self.handleWSRows(rows, expectedSymbol: symbol, period: period)
                        }
                    } catch {
                        break
                    }
                }
                pingTask.cancel()
                ws.cancel(with: .goingAway, reason: nil)
                session.invalidateAndCancel()
                await MainActor.run {
                    guard let self, self.wsGeneration == generation else { return }
                    self.activeWebSocket = nil
                    self.wsConnected = false
                }
                guard !Task.isCancelled else { break }
                attempt += 1
                let backoff = min(6, max(1, attempt))
                try? await Task.sleep(for: .seconds(backoff))
            }
        }
    }

    /// A heartbeat or a message for another stream cannot establish a subscription.
    /// An explicit rejection closes the socket so the normal reconnect loop can retry.
    nonisolated static func subscriptionRows(_ text: String, symbol: String, channel: String) throws -> [[Any]]? {
        guard text != "pong", let data = text.data(using: .utf8),
              let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return nil }
        let event = object["event"] as? String
        if event == "error" { throw URLError(.badServerResponse) }
        guard let arg = object["arg"] as? [String: Any],
              arg["instId"] as? String == symbol, arg["channel"] as? String == channel else { return nil }
        if event == "subscribe" { return [] }
        guard let rows = object["data"] as? [[Any]], rows.contains(where: { $0.count >= 9 }) else { return nil }
        return rows
    }

    private func handleWSRows(_ rows: [[Any]], expectedSymbol: String, period: CandlePeriod) {
        guard !isPaused, expectedSymbol == activeSymbol, period == fetchPeriod else { return }
        var changed = false
        var confirmedChanged = false
        var earliestChange = Double.infinity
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
            if !candle.confirmed,
               let closedIndex = closedBarIndex(at: candle.time), closedBars[closedIndex].confirmed {
                continue
            }
            guard liveMap[candle.time] != candle else { continue }
            liveMap[candle.time] = candle
            earliestChange = min(earliestChange, candle.time)
            changed = true
            if candle.confirmed { confirmedChanged = true }
        }
        if changed {
            markUpdateSucceeded()
            let promoted = promoteContiguousConfirmedLiveBars(symbol: expectedSymbol, period: period)
            if !promoted { rebuildRealtimeTail(earliestChange: earliestChange) }
            if confirmedChanged { scheduleGapRepairIfNeeded() }
        }
    }

    @discardableResult
    private func ingestLivePayload(_ live: LiveCandlesPayload) -> (changed: Bool, confirmedChanged: Bool) {
        var changed = false
        var confirmedChanged = false
        var receivedValidBar = false
        for var c in live.closedCandles ?? [] where c.isValid {
            c.confirmed = true
            receivedValidBar = true
            guard liveMap[c.time] != c else { continue }
            liveMap[c.time] = c
            changed = true
            confirmedChanged = true
        }
        if var forming = live.formingCandle, forming.isValid {
            forming.confirmed = false
            receivedValidBar = true
            if liveMap[forming.time]?.confirmed != true {
                if closedBarIndex(at: forming.time).map({ closedBars[$0].confirmed }) != true,
                   liveMap[forming.time] != forming {
                    liveMap[forming.time] = forming
                    changed = true
                }
            }
        }
        if receivedValidBar {
            markUpdateSucceeded()
        }
        return (changed, confirmedChanged)
    }

    private func markUpdateSucceeded() {
        hasLiveUpdate = true
        lastSuccessfulUpdateAt = Date()
        lastUpdateError = nil
    }

    private func markUpdateFailed(_ message: String) {
        lastUpdateError = message
    }

    /// Promotes confirmed bars from `liveMap` into `closedBars` only when contiguous with `closedBars.last`.
    /// Disconnected future bars remain in `liveMap` until gap repair backfills the missing span.
    @discardableResult
    private func promoteContiguousConfirmedLiveBars(symbol: String, period: CandlePeriod) -> Bool {
        guard !closedBars.isEmpty, !liveMap.isEmpty else { return false }
        let threshold = period.seconds * 1.5
        let confirmedSorted = liveMap.values.filter(\.confirmed).sorted { $0.time < $1.time }
        var promoted: [Candle] = []
        var cursorLast = closedBars.last!.time
        for bar in confirmedSorted {
            if bar.time <= cursorLast + threshold {
                if closedBarIndex(at: bar.time).map({ closedBars[$0] != bar }) ?? true {
                    promoted.append(bar)
                }
                cursorLast = max(cursorLast, bar.time)
                liveMap.removeValue(forKey: bar.time)
            } else {
                break
            }
        }
        if !promoted.isEmpty {
            mergeClosed(promoted, preferIncoming: true)
            writeDiskCache(closedBars, symbol: symbol, period: period)
            return true
        }
        return false
    }

    private func closedBarIndex(at time: Double) -> Int? {
        var lower = 0
        var upper = closedBars.count
        while lower < upper {
            let mid = (lower + upper) / 2
            if closedBars[mid].time < time {
                lower = mid + 1
            } else {
                upper = mid
            }
        }
        return lower < closedBars.count && closedBars[lower].time == time ? lower : nil
    }

    private func closedBarLowerBound(at time: Double) -> Int {
        var lower = 0
        var upper = closedBars.count
        while lower < upper {
            let mid = (lower + upper) / 2
            if closedBars[mid].time < time {
                lower = mid + 1
            } else {
                upper = mid
            }
        }
        return lower
    }

    private func candleIndex(at time: Double) -> Int? {
        var lower = 0
        var upper = candles.count
        while lower < upper {
            let mid = (lower + upper) / 2
            if candles[mid].time < time {
                lower = mid + 1
            } else {
                upper = mid
            }
        }
        return lower < candles.count && candles[lower].time == time ? lower : nil
    }

    private func rebuildRealtimeTail(earliestChange: Double?) {
        // Only a single last-bucket mutation is safe to apply in place. Older corrections
        // and a multi-bar reconnect packet need the full confirmed-first merge.
        guard let earliestChange, let previous = candles.last, earliestChange >= previous.time else {
            rebuildMerged()
            return
        }
        guard let latest = Self.latestRealtimeCandle(closedBars: closedBars, liveBars: Array(liveMap.values)) else { return }

        guard earliestChange == latest.time else {
            rebuildMerged()
            return
        }
        if !activePeriod.isDerived {
            if let index = candleIndex(at: latest.time) {
                candles[index] = latest
            } else if latest.time > (candles.last?.time ?? 0) {
                candles.append(latest)
            }
            livePrice = latest.close
            return
        }

        let step = activePeriod.seconds
        let bucketStart = floor(latest.time / step) * step
        let firstIndex = closedBarLowerBound(at: bucketStart)
        var bucketByTime: [Double: Candle] = [:]
        if firstIndex < closedBars.count {
            for bar in closedBars[firstIndex...] where bar.time < bucketStart + step {
                bucketByTime[bar.time] = bar
            }
        }
        for (time, bar) in liveMap where time >= bucketStart && time < bucketStart + step {
            if let existing = bucketByTime[time], existing.confirmed && !bar.confirmed { continue }
            bucketByTime[time] = bar
        }
        guard let tail = Self.aggregateRealtimeTail(from: Array(bucketByTime.values), into: activePeriod) else { return }
        if let index = candleIndex(at: tail.time) {
            candles[index] = tail
        } else if tail.time > (candles.last?.time ?? 0) {
            candles.append(tail)
        } else {
            rebuildMerged()
            return
        }
        livePrice = latest.close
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
        guard !isPaused, !activeSymbol.isEmpty, repairTask == nil else { return }
        let sym = activeSymbol
        let per = fetchPeriod
        guard forceTailSync || !repairableGaps(symbol: sym, period: per).isEmpty else { return }

        repairGeneration &+= 1
        let generation = repairGeneration
        repairTask = Task { [weak self] in
            guard let self else { return }
            defer {
                if self.repairGeneration == generation {
                    self.repairTask = nil
                }
            }
            if forceTailSync {
                await self.syncRecentTailAfterReconnect(symbol: sym, period: per)
            }
            await self.repairInternalGaps(symbol: sym, period: per)
        }
    }

    private func syncRecentTailAfterReconnect(symbol: String, period: CandlePeriod) async {
        guard symbol == activeSymbol, period == fetchPeriod else { return }
        let now = Date().timeIntervalSince1970
        if !Self.needsTailSync(lastClosedTime: closedBars.last?.time, now: now, period: period) {
            return
        }
        let okxBars = await MonitorAPI.shared.fetchOkxDirectCandles(instId: symbol, period: period, limit: 300)
        guard !Task.isCancelled, symbol == activeSymbol, period == fetchPeriod else { return }
        guard !okxBars.isEmpty else {
            markUpdateFailed("重连后未取得新的 K 线")
            return
        }
        let closed = okxBars.filter(\.confirmed)
        if !closed.isEmpty {
            applyReconnectSnapshot(closed, symbol: symbol, period: period)
        }
        if let forming = okxBars.last, !forming.confirmed {
            if closedBarIndex(at: forming.time).map({ !closedBars[$0].confirmed }) ?? true {
                liveMap[forming.time] = forming
                rebuildMerged()
                markUpdateSucceeded()
            }
        }
    }

    private func repairInternalGaps(symbol: String, period: CandlePeriod) async {
        guard !Task.isCancelled, !isPaused, symbol == activeSymbol, period == fetchPeriod else { return }
        // Prioritize gaps closest to the live right edge; cap per pass to stay snappy.
        let targets = Array(repairableGaps(symbol: symbol, period: period).reversed().prefix(4))
        guard !targets.isEmpty else { return }

        let step = period.seconds
        let stepMs = period.ms
        let nowMs = Int64(Date().timeIntervalSince1970 * 1000)

        for gap in targets {
            guard !Task.isCancelled, !isPaused, symbol == activeSymbol, period == fetchPeriod else { return }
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
        let merged = CandleAggregator.aggregate(sorted, into: activePeriod)
        if candles != merged {
            candles = merged
            historyRevision &+= 1
        }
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
        if customCacheDir == nil {
            Self.cacheWarmSnapshot(clean, symbol: symbol, period: period, modifiedAt: modified)
        }
        if clean.count < sorted.count {
            writeDiskCache(clean, symbol: symbol, period: period)
        }
        return clean
    }

    func writeDiskCache(_ rows: [Candle], symbol: String, period: CandlePeriod) {
        let sorted = rows.filter(\.isValid).sorted { $0.time < $1.time }
        let contiguous = Self.trailingContiguousSlice(from: sorted, period: period)
        guard !contiguous.isEmpty else { return }
        if customCacheDir == nil {
            Self.cacheWarmSnapshot(
                contiguous,
                symbol: symbol,
                period: period,
                alreadySortedAndUnique: true
            )
        }
        let trimmed = Array(contiguous.suffix(2400))
        try? FileManager.default.createDirectory(at: cacheDir, withIntermediateDirectories: true)
        if let data = try? encoder.encode(trimmed) {
            try? data.write(to: cacheFile(symbol: symbol, period: period), options: .atomic)
        }
    }
}

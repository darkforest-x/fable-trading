import Foundation

// MARK: - SPIKE V7.0 Curated Multi-Symbol Read-Only Market Scanner

enum PlaybookV7ScanMode: String, CaseIterable, Identifiable, Codable, Sendable {
    case swing1H = "1H"
    case sniper5m = "5m"

    var id: String { rawValue }

    var period: CandlePeriod {
        switch self {
        case .swing1H: return .h1
        case .sniper5m: return .m5
        }
    }

    var shortLabel: String {
        switch self {
        case .swing1H: return "1H 波段"
        case .sniper5m: return "5m 狙击"
        }
    }

    var subtitle: String {
        switch self {
        case .swing1H: return "TL4H-L3 · ±1.618 反转（回看 72h · 历史留存 7 天）"
        case .sniper5m: return "1H箱体/周一 + 顺1H云带 + 5m MSB（回看 24h · 历史留存 7 天）"
        }
    }

    var defaultScanLimit: Int {
        60
    }
}

enum PlaybookV7ScanLimit: Int, CaseIterable, Identifiable, Codable, Sendable {
    case top30 = 30
    case top60 = 60
    case top100 = 100

    var id: Int { rawValue }
    var shortLabel: String { "\(rawValue)币" }
    var menuLabel: String {
        switch self {
        case .top30: return "Top 30 币（极速）"
        case .top60: return "Top 60 币（推荐）"
        case .top100: return "Top 100 币（广覆盖）"
        }
    }
}

enum PlaybookV7DirectionFilter: String, CaseIterable, Identifiable, Sendable {
    case all = "全部"
    case long = "多"
    case short = "空"
    var id: String { rawValue }
}

/// Real-time post-trigger lifecycle status so dead/stopped-out signals are never presented as live entries.
enum PlaybookV7HitStatus: String, Codable, Equatable, Sendable {
    case freshEntry = "fresh"
    case watching = "watching"
    case running = "running"
    case hitTarget = "hit_target"
    case stoppedOut = "stopped_out"
    case archived = "archived"

    var isFinished: Bool {
        self == .stoppedOut || self == .hitTarget || self == .archived
    }

    var sortRank: Int {
        switch self {
        case .freshEntry: return 0
        case .watching: return 1
        case .running: return 2
        case .hitTarget: return 3
        case .stoppedOut: return 4
        case .archived: return 5
        }
    }
}

struct PlaybookV7ScanHit: Identifiable, Codable, Equatable, Sendable {
    let id: String
    let symbol: String
    let period: CandlePeriod
    let kind: PlaybookV7ModelKind
    let isLong: Bool
    let stage: PlaybookV7Stage
    let status: PlaybookV7HitStatus
    let statusLabel: String
    let badgeText: String
    let eventTime: Double
    let entryPrice: Double?
    let stopLossPrice: Double?
    let target1RPrice: Double?
    let target2RPrice: Double?
    let target3RPrice: Double?
    let riskPct: Double?
    let lastPrice: Double?
    let change24hPct: Double?
    let turnover24hUsdt: Double
    let summaryNote: String
    let tags: [String]

    var isTriggered: Bool {
        stage == .active || stage == .confirmed
    }

    var isFinished: Bool {
        status.isFinished
    }
}

// MARK: - Restart-Persistent V7 Radar History Store (7-Day Retention)

struct PlaybookV7PersistedRadarHistory: Codable, Equatable {
    var hitsByMode: [String: [PlaybookV7ScanHit]] = [:]
    var lastScannedAt: [String: Double] = [:]
    var lastUniverseCount: [String: Int] = [:]
}

enum PlaybookV7RadarHistoryStore {
    static let retentionSeconds: Double = 7.0 * 86_400.0

    static var defaultFileURL: URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        return base
            .appendingPathComponent("com.spike.desktop", isDirectory: true)
            .appendingPathComponent("v7_radar_history_v1.json")
    }

    static func load(from url: URL = defaultFileURL, nowSec: Double = Date().timeIntervalSince1970) -> PlaybookV7PersistedRadarHistory {
        guard let data = try? Data(contentsOf: url),
              var decoded = try? JSONDecoder().decode(PlaybookV7PersistedRadarHistory.self, from: data) else {
            return PlaybookV7PersistedRadarHistory()
        }
        let cutoff = nowSec - retentionSeconds
        for (k, list) in decoded.hitsByMode {
            let kept = list.filter { $0.eventTime >= cutoff }
            decoded.hitsByMode[k] = PlaybookV7MarketScanner.sortHits(kept)
        }
        return decoded
    }

    static func save(_ history: PlaybookV7PersistedRadarHistory, to url: URL = defaultFileURL) {
        let dir = url.deletingLastPathComponent()
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        if let data = try? JSONEncoder().encode(history) {
            try? data.write(to: url, options: .atomic)
        }
    }

    static func clear(at url: URL = defaultFileURL) {
        try? FileManager.default.removeItem(at: url)
    }
}

/// Short-TTL in-memory cache for fetched 1H candles so switching from 1H scan -> 5m scan reuses 1H bars
/// with zero duplicate OKX requests (halving request volume and preventing HTTP 429 throttling).
private actor V7HourlyCandleCache {
    static let shared = V7HourlyCandleCache()
    private struct Entry {
        let bars: [Candle]
        let fetchedAt: Double
    }
    private var entries: [String: Entry] = [:]
    private let ttlSeconds: Double = 600.0

    func get(symbol: String, nowSec: Double) -> [Candle]? {
        let key = symbol.uppercased()
        guard let e = entries[key], nowSec - e.fetchedAt <= ttlSeconds, e.bars.count >= 180 else { return nil }
        return e.bars
    }

    func set(symbol: String, bars: [Candle], nowSec: Double) {
        guard bars.count >= 180 else { return }
        let key = symbol.uppercased()
        entries[key] = Entry(bars: bars, fetchedAt: nowSec)
        if entries.count > 160 {
            let expired = entries.filter { nowSec - $0.value.fetchedAt > ttlSeconds }.map(\.key)
            for k in expired { entries.removeValue(forKey: k) }
        }
    }
}

enum PlaybookV7MarketScanner {
    private static let excludedStableBases: Set<String> = [
        "USDC", "USDT", "USDG", "DAI", "FDUSD", "USDE", "PYUSD", "TUSD", "USDP", "EUR", "EURC", "BUSD", "PAXG", "XAUT"
    ]

    /// Selects top-liquidity pure-crypto OKX USDT-SWAP symbols, always preserving user-flagged crypto symbols first.
    static func selectUniverse(
        tickers: [String: OkxSwapTickerInfo],
        stockSymbols: Set<String>,
        flaggedSymbols: [String],
        maxCount: Int
    ) -> [String] {
        guard maxCount > 0 else { return [] }

        func isEligibleCrypto(_ sym: String) -> Bool {
            let up = sym.uppercased()
            guard up.hasSuffix("-USDT-SWAP") else { return false }
            if stockSymbols.contains(up) { return false }
            let base = PlaybookModelV3Engine.normalizedBase(up)
            if excludedStableBases.contains(base) { return false }
            return true
        }

        var chosen: [String] = []
        var seen: Set<String> = []

        let eligibleFlagged = flaggedSymbols
            .map { $0.uppercased() }
            .filter(isEligibleCrypto)
            .sorted { (tickers[$0]?.turnover24hUsdt ?? 0) > (tickers[$1]?.turnover24hUsdt ?? 0) }
        for sym in eligibleFlagged {
            if seen.insert(sym).inserted {
                chosen.append(sym)
                if chosen.count >= maxCount { return chosen }
            }
        }

        let ranked = tickers.values
            .filter { isEligibleCrypto($0.symbol) && $0.last > 0 }
            .sorted { $0.turnover24hUsdt > $1.turnover24hUsdt }
        for info in ranked {
            let sym = info.symbol.uppercased()
            if seen.insert(sym).inserted {
                chosen.append(sym)
                if chosen.count >= maxCount { break }
            }
        }
        return chosen
    }

    /// Incrementally merges newly scanned hits into persisted 7-day history:
    /// - Fresh hits overwrite older records with the same ID (updating live status fresh -> running -> hitTarget / stoppedOut).
    /// - Stale `.watching` records for symbols that were just rescanned and are no longer watching are pruned cleanly.
    /// - Triggered historical records within `retentionSeconds` (default 7 days) are preserved across refreshes & restarts.
    static func mergeHistoricalHits(
        existing: [PlaybookV7ScanHit],
        fresh: [PlaybookV7ScanHit],
        scannedSymbols: Set<String>,
        mode: PlaybookV7ScanMode,
        nowSec: Double,
        retentionSeconds: Double = PlaybookV7RadarHistoryStore.retentionSeconds
    ) -> [PlaybookV7ScanHit] {
        let cutoff = nowSec - retentionSeconds
        let freshIds = Set(fresh.map(\.id))
        let freshEntryCapSec: Double = (mode == .sniper5m) ? (45.0 * 60.0) : (6.0 * 3600.0)
        let lookbackCapSec: Double = (mode == .sniper5m) ? (24.0 * 3600.0) : (72.0 * 3600.0)
        var byId: [String: PlaybookV7ScanHit] = [:]

        for old in existing where old.eventTime >= cutoff {
            let age = nowSec - old.eventTime
            if old.status == .watching {
                if (scannedSymbols.contains(old.symbol.uppercased()) && !freshIds.contains(old.id)) || age > lookbackCapSec {
                    continue
                }
            }
            // Once a previously-active hit ages past the live bar-fetch lookback window and wasn't refreshed,
            // archive it honestly into the finished review drawer so it never lingers as a stale live entry.
            if !old.isFinished && !freshIds.contains(old.id) && age > lookbackCapSec {
                byId[old.id] = PlaybookV7ScanHit(
                    id: old.id, symbol: old.symbol, period: old.period, kind: old.kind, isLong: old.isLong,
                    stage: old.stage, status: .archived, statusLabel: "历史归档", badgeText: old.badgeText,
                    eventTime: old.eventTime, entryPrice: old.entryPrice, stopLossPrice: old.stopLossPrice,
                    target1RPrice: old.target1RPrice, target2RPrice: old.target2RPrice, target3RPrice: old.target3RPrice,
                    riskPct: old.riskPct, lastPrice: old.lastPrice, change24hPct: old.change24hPct,
                    turnover24hUsdt: old.turnover24hUsdt, summaryNote: old.summaryNote, tags: old.tags
                )
            } else if old.status == .freshEntry && age > freshEntryCapSec {
                byId[old.id] = PlaybookV7ScanHit(
                    id: old.id, symbol: old.symbol, period: old.period, kind: old.kind, isLong: old.isLong,
                    stage: old.stage, status: .running, statusLabel: "运行中", badgeText: old.badgeText,
                    eventTime: old.eventTime, entryPrice: old.entryPrice, stopLossPrice: old.stopLossPrice,
                    target1RPrice: old.target1RPrice, target2RPrice: old.target2RPrice, target3RPrice: old.target3RPrice,
                    riskPct: old.riskPct, lastPrice: old.lastPrice, change24hPct: old.change24hPct,
                    turnover24hUsdt: old.turnover24hUsdt, summaryNote: old.summaryNote, tags: old.tags
                )
            } else {
                byId[old.id] = old
            }
        }
        for hit in fresh where hit.eventTime >= cutoff {
            byId[hit.id] = hit
        }

        let sorted = sortHits(Array(byId.values))
        return Array(sorted.prefix(300))
    }

    /// Evaluates post-trigger price path strictly bar-by-bar (SL-first) + live price to classify live vs finished status.
    static func evaluateLifecycleStatus(
        ann: PlaybookV7Annotation,
        evalBars: [Candle],
        livePrice: Double?,
        period: CandlePeriod,
        nowSec: Double
    ) -> (status: PlaybookV7HitStatus, label: String) {
        if ann.stage == .watching {
            return (.watching, "待破 MSB")
        }
        guard let trigTime = ann.triggerTime,
              let entry = ann.entryPrice,
              let sl = ann.stopLossPrice else {
            return (.running, "触发运行")
        }
        let risk = abs(entry - sl)
        guard risk > 1e-12 else { return (.running, "触发运行") }

        let isLong = ann.isLong
        let t1 = ann.target1RPrice ?? (isLong ? entry + risk : entry - risk)
        let t2 = ann.target2RPrice ?? (isLong ? entry + 2.0 * risk : entry - 2.0 * risk)
        let t3 = ann.target3RPrice

        var reached1R = false
        var reached2R = false
        var reached3R = false
        var hitSL = false

        for bar in evalBars where bar.time > trigTime + 1.0 {
            let slTouch = isLong ? (bar.low <= sl) : (bar.high >= sl)
            let t1Touch = isLong ? (bar.high >= t1) : (bar.low <= t1)
            let t2Touch = isLong ? (bar.high >= t2) : (bar.low <= t2)
            let t3Touch = t3.map { isLong ? (bar.high >= $0) : (bar.low <= $0) } ?? false

            if slTouch {
                hitSL = true
                break
            }
            if t3Touch {
                reached3R = true
                reached2R = true
                reached1R = true
                break
            }
            if t2Touch {
                reached2R = true
                reached1R = true
                if t3 == nil { break }
            } else if t1Touch {
                reached1R = true
            }
        }

        if !hitSL, let px = livePrice, px.isFinite, px > 0 {
            if isLong ? (px <= sl) : (px >= sl) {
                hitSL = true
            } else if let t3Px = t3, isLong ? (px >= t3Px) : (px <= t3Px) {
                reached3R = true
                reached2R = true
            } else if isLong ? (px >= t2) : (px <= t2) {
                reached2R = true
            } else if isLong ? (px >= t1) : (px <= t1) {
                reached1R = true
            }
        }

        if hitSL {
            return (.stoppedOut, reached1R ? "先达1R·已损" : "已止损")
        }
        if reached3R {
            return (.hitTarget, "已达 3R")
        }
        if reached2R {
            return (.hitTarget, "已达 2R")
        }

        let curPx = livePrice ?? evalBars.last?.close ?? entry
        let curR = isLong ? (curPx - entry) / risk : (entry - curPx) / risk
        let ageSec = max(0, nowSec - trigTime)
        let freshWindowSec: Double = (period.seconds < CandlePeriod.h1.seconds) ? (45.0 * 60.0) : (6.0 * 3600.0)

        if ageSec <= freshWindowSec && !reached1R && curR < 0.85 {
            return (.freshEntry, "可入场")
        }
        if reached1R {
            return (.running, String(format: "已过1R (%+.1fR)", curR))
        }
        return (.running, String(format: "运行中 %+.1fR", curR))
    }

    /// Detects cross-symbol simultaneous Beta crowding (e.g. >= 3 active coins firing same direction within one 4H block).
    static func crowdingWarning(for hits: [PlaybookV7ScanHit]) -> String? {
        let activeTriggered = hits.filter { $0.isTriggered && !$0.isFinished }
        guard activeTriggered.count >= 3 else { return nil }
        var buckets: [String: (count: Int, isLong: Bool)] = [:]
        for h in activeTriggered {
            let blk = Int64(floor(h.eventTime / 14400.0))
            let key = "\(blk)-\(h.isLong ? "L" : "S")"
            let prev = buckets[key]?.count ?? 0
            buckets[key] = (prev + 1, h.isLong)
        }
        guard let worst = buckets.values.max(by: { $0.count < $1.count }), worst.count >= 3 else {
            return nil
        }
        let side = worst.isLong ? "多单" : "空单"
        return "同期 \(worst.count) 币同向\(side)（同源大盘 Beta）· 仅选 1–2 个最强龙头，切忌全买"
    }

    /// Strictly causal read-only evaluation of a single symbol for V7 empirically validated setups.
    static func evaluateSymbol(
        symbol: String,
        mode: PlaybookV7ScanMode,
        h1Bars: [Candle],
        h4Bars: [Candle],
        m5Bars: [Candle],
        btcH1Bars: [Candle],
        btcH4Bars: [Candle],
        ticker: OkxSwapTickerInfo?,
        settings: PlaybookV7Settings,
        nowSec: Double
    ) -> [PlaybookV7ScanHit] {
        var scanSettings = settings
        scanSettings.curatedEdgeOnly = true

        let isBTC = PlaybookModelV3Engine.normalizedBase(symbol) == "BTC"
        let effectiveBtcH1 = isBTC ? h1Bars : btcH1Bars
        let effectiveBtcH4 = isBTC ? (h4Bars.isEmpty ? btcH4Bars : h4Bars) : btcH4Bars

        let snapshot: PlaybookV7Snapshot
        let lookbackWindowSec: Double
        let pathBars: [Candle]

        switch mode {
        case .swing1H:
            let closedH1 = h1Bars
                .filter { $0.isValid && $0.confirmed && $0.time + 3600.0 <= nowSec + 1.0 }
                .sorted { $0.time < $1.time }
            guard closedH1.count >= 60 else { return [] }
            pathBars = h1Bars.filter(\.isValid).sorted { $0.time < $1.time }
            let ranges = PlaybookV7RangeEngine.compute(
                candles: closedH1,
                period: .h1,
                cutoffTime: nowSec,
                settings: scanSettings
            )
            var tlSettings = CloudV19Settings.default
            tlSettings.tlShowSupport = false
            let trendlines = SpikeCloudV19Engine.compute4HTrendlines(
                chartCandles: closedH1,
                chartPeriod: .h1,
                nativeH4Candles: h4Bars,
                settings: tlSettings,
                cutoffTime: nowSec
            )
            let v19 = SpikeCloudV19Engine.compute(
                symbol: symbol,
                candles: closedH1,
                period: .h1,
                backendWeeks: [],
                backendCloudSignals: [],
                h4Candles: h4Bars,
                h1Candles: closedH1,
                settings: tlSettings,
                cutoffTime: nowSec
            )
            snapshot = PlaybookV7ModelEngine.compute(
                symbol: symbol,
                period: .h1,
                candles: closedH1,
                ranges: ranges,
                h1Candles: closedH1,
                htfRanges: [],
                m15Candles: [],
                weeks: v19.weeks,
                mondayWicks: v19.mondayWicks,
                monthRanges: [],
                trendlines: trendlines,
                btcH1Candles: effectiveBtcH1,
                btcH4Candles: effectiveBtcH4,
                cloudSegments: [],
                settings: scanSettings,
                cutoffTime: nowSec
            )
            // Keep full 72h (3 days) of 1H setups from the 300-bar fetch (0 extra requests).
            lookbackWindowSec = 72.0 * 3600.0

        case .sniper5m:
            let closedM5 = m5Bars
                .filter { $0.isValid && $0.confirmed && $0.time + 300.0 <= nowSec + 1.0 }
                .sorted { $0.time < $1.time }
            let closedH1 = h1Bars
                .filter { $0.isValid && $0.confirmed && $0.time + 3600.0 <= nowSec + 1.0 }
                .sorted { $0.time < $1.time }
            guard closedM5.count >= 40, closedH1.count >= 60 else { return [] }
            pathBars = m5Bars.filter(\.isValid).sorted { $0.time < $1.time }

            let htfRanges = PlaybookV7RangeEngine.computeSwingBox(
                candles: closedH1,
                period: .h1,
                cutoffTime: nowSec,
                settings: scanSettings
            )
            let v19 = SpikeCloudV19Engine.compute(
                symbol: symbol,
                candles: closedH1,
                period: .h1,
                backendWeeks: [],
                backendCloudSignals: [],
                h4Candles: [],
                h1Candles: closedH1,
                settings: .default,
                cutoffTime: nowSec
            )
            snapshot = PlaybookV7ModelEngine.compute(
                symbol: symbol,
                period: .m5,
                candles: closedM5,
                ranges: [],
                h1Candles: closedH1,
                htfRanges: htfRanges,
                m15Candles: [],
                weeks: v19.weeks,
                mondayWicks: v19.mondayWicks,
                monthRanges: [],
                trendlines: [],
                btcH1Candles: effectiveBtcH1,
                btcH4Candles: effectiveBtcH4,
                cloudSegments: [],
                settings: scanSettings,
                cutoffTime: nowSec
            )
            // Keep full 24h of 5m setups from the 300-bar (~25h) fetch so full-day history is preserved.
            lookbackWindowSec = 24.0 * 3600.0
        }

        let lastPx = ticker?.last ?? pathBars.last?.close
        let chg = ticker?.change24hPct
        let turnover = ticker?.turnover24hUsdt ?? 0

        var hits: [PlaybookV7ScanHit] = []
        for ann in snapshot.annotations {
            guard ann.isValidatedEdge, !ann.isInvalidated else { continue }
            let isWatching = (ann.stage == .watching)
            if isWatching {
                guard ann.isLiveRange else { continue }
            } else {
                guard let tTrig = ann.triggerTime, nowSec - tTrig <= lookbackWindowSec else { continue }
            }

            let lifecycle = evaluateLifecycleStatus(
                ann: ann,
                evalBars: pathBars,
                livePrice: lastPx,
                period: mode.period,
                nowSec: nowSec
            )
            let eventTime = ann.triggerTime ?? ann.originTime
            let note = buildSummaryNote(ann: ann, isBTC: isBTC)
            hits.append(PlaybookV7ScanHit(
                id: "\(symbol)|\(mode.period.rawValue)|\(ann.kind.rawValue)|\(ann.isLong ? "L" : "S")|\(Int64(eventTime))",
                symbol: symbol,
                period: mode.period,
                kind: ann.kind,
                isLong: ann.isLong,
                stage: ann.stage,
                status: lifecycle.status,
                statusLabel: lifecycle.label,
                badgeText: ann.badgeText,
                eventTime: eventTime,
                entryPrice: ann.entryPrice,
                stopLossPrice: ann.stopLossPrice,
                target1RPrice: ann.target1RPrice,
                target2RPrice: ann.target2RPrice,
                target3RPrice: ann.target3RPrice,
                riskPct: ann.riskPct,
                lastPrice: lastPx,
                change24hPct: chg,
                turnover24hUsdt: turnover,
                summaryNote: note,
                tags: ann.score.tags
            ))
        }

        // Keep at most 1 active hit per direction + up to 5 recent finished historical hits per symbol for review.
        var activeByDir: [Bool: PlaybookV7ScanHit] = [:]
        var finishedHits: [PlaybookV7ScanHit] = []
        for hit in sortHits(hits) {
            if hit.isFinished {
                finishedHits.append(hit)
            } else if activeByDir[hit.isLong] == nil {
                activeByDir[hit.isLong] = hit
            }
        }
        return sortHits(Array(activeByDir.values) + Array(finishedHits.prefix(5)))
    }

    static func sortHits(_ hits: [PlaybookV7ScanHit]) -> [PlaybookV7ScanHit] {
        hits.sorted { lhs, rhs in
            if lhs.status.sortRank != rhs.status.sortRank {
                return lhs.status.sortRank < rhs.status.sortRank
            }
            if lhs.status != .watching {
                let bucketL = Int64(lhs.eventTime / 300.0)
                let bucketR = Int64(rhs.eventTime / 300.0)
                if bucketL != bucketR { return lhs.eventTime > rhs.eventTime }
            }
            return lhs.turnover24hUsdt > rhs.turnover24hUsdt
        }
    }

    private static func buildSummaryNote(ann: PlaybookV7Annotation, isBTC: Bool) -> String {
        if ann.stage == .watching {
            let msbStr = ann.msbPrice.map { "待破 MSB \(PlaybookV7ModelEngine.fmtPrice($0, isBTC: isBTC))" } ?? "等待收回破 MSB"
            return "\(msbStr) · 防守 \(PlaybookV7ModelEngine.fmtPrice(ann.originPrice, isBTC: isBTC))"
        }
        var parts: [String] = []
        if let rp = ann.riskPct {
            parts.append(String(format: "SL -%.1f%%", rp))
        }
        if let t1 = ann.target1RPrice {
            parts.append("1R保本 \(PlaybookV7ModelEngine.fmtPrice(t1, isBTC: isBTC))")
        }
        if let t2 = ann.target2RPrice {
            parts.append("2R \(PlaybookV7ModelEngine.fmtPrice(t2, isBTC: isBTC))")
        }
        if let t3 = ann.target3RPrice {
            parts.append("3R \(PlaybookV7ModelEngine.fmtPrice(t3, isBTC: isBTC))")
        }
        return parts.joined(separator: " · ")
    }

    /// Runs a concurrent read-only market scan across the target universe with bounded concurrency,
    /// reusing short-TTL 1H candle cache to halve API calls when switching between 1H & 5m modes.
    static func scanUniverse(
        symbols: [String],
        mode: PlaybookV7ScanMode,
        tickers: [String: OkxSwapTickerInfo],
        btcH1Bars: [Candle],
        btcH4Bars: [Candle],
        settings: PlaybookV7Settings,
        nowSec: Double = Date().timeIntervalSince1970,
        maxConcurrency: Int = 6,
        onProgress: @MainActor @Sendable (Int, Int, [PlaybookV7ScanHit]) -> Void
    ) async -> [PlaybookV7ScanHit] {
        guard !symbols.isEmpty else { return [] }

        var resolvedBtcH4 = btcH4Bars
        if resolvedBtcH4.count < 60 {
            resolvedBtcH4 = await MonitorAPI.shared.fetchOkxDirectCandles(instId: "BTC-USDT-SWAP", period: .h4, limit: 240)
        }
        var resolvedBtcH1 = btcH1Bars
        if resolvedBtcH1.count < 60 {
            resolvedBtcH1 = await MonitorAPI.shared.fetchOkxDirectCandles(instId: "BTC-USDT-SWAP", period: .h1, limit: 240)
        }

        let total = symbols.count
        var completed = 0
        var collected: [PlaybookV7ScanHit] = []
        // Gentle rate pacing for large 100-symbol sweeps so OKX public endpoints never throttle with HTTP 429.
        let effectiveConc = total >= 80 ? min(5, maxConcurrency) : maxConcurrency
        let paceNs: UInt64 = total >= 80 ? 35_000_000 : 0
        let limit = max(1, min(effectiveConc, total))

        await withTaskGroup(of: [PlaybookV7ScanHit].self) { group in
            var nextIdx = 0

            func enqueueOne() {
                guard nextIdx < total, !Task.isCancelled else { return }
                let sym = symbols[nextIdx]
                nextIdx += 1
                let ticker = tickers[sym]
                let btc1 = resolvedBtcH1
                let btc4 = resolvedBtcH4
                group.addTask {
                    if Task.isCancelled { return [] }
                    if paceNs > 0 { try? await Task.sleep(nanoseconds: paceNs) }
                    switch mode {
                    case .swing1H:
                        async let h1 = MonitorAPI.shared.fetchOkxDirectCandles(instId: sym, period: .h1, limit: 300)
                        async let h4 = MonitorAPI.shared.fetchOkxDirectCandles(instId: sym, period: .h4, limit: 240)
                        let (h1Bars, h4Bars) = await (h1, h4)
                        if Task.isCancelled { return [] }
                        await V7HourlyCandleCache.shared.set(symbol: sym, bars: h1Bars, nowSec: nowSec)
                        return evaluateSymbol(
                            symbol: sym, mode: .swing1H,
                            h1Bars: h1Bars, h4Bars: h4Bars, m5Bars: [],
                            btcH1Bars: btc1, btcH4Bars: btc4,
                            ticker: ticker, settings: settings, nowSec: nowSec
                        )
                    case .sniper5m:
                        let cachedH1 = await V7HourlyCandleCache.shared.get(symbol: sym, nowSec: nowSec)
                        let m5Bars: [Candle]
                        let h1Bars: [Candle]
                        if let cachedH1 {
                            m5Bars = await MonitorAPI.shared.fetchOkxDirectCandles(instId: sym, period: .m5, limit: 300)
                            h1Bars = cachedH1
                        } else {
                            async let m5 = MonitorAPI.shared.fetchOkxDirectCandles(instId: sym, period: .m5, limit: 300)
                            async let h1 = MonitorAPI.shared.fetchOkxDirectCandles(instId: sym, period: .h1, limit: 240)
                            (m5Bars, h1Bars) = await (m5, h1)
                            await V7HourlyCandleCache.shared.set(symbol: sym, bars: h1Bars, nowSec: nowSec)
                        }
                        if Task.isCancelled { return [] }
                        return evaluateSymbol(
                            symbol: sym, mode: .sniper5m,
                            h1Bars: h1Bars, h4Bars: [], m5Bars: m5Bars,
                            btcH1Bars: btc1, btcH4Bars: btc4,
                            ticker: ticker, settings: settings, nowSec: nowSec
                        )
                    }
                }
            }

            for _ in 0..<limit { enqueueOne() }

            for await symbolHits in group {
                if Task.isCancelled {
                    group.cancelAll()
                    break
                }
                completed += 1
                if !symbolHits.isEmpty {
                    collected.append(contentsOf: symbolHits)
                }
                let sortedSnapshot = sortHits(collected)
                await onProgress(completed, total, sortedSnapshot)
                enqueueOne()
            }
        }
        return sortHits(collected)
    }
}

import Foundation

enum CandlePeriod: String, CaseIterable, Codable, Identifiable {
    case m1 = "1m"
    case m3 = "3m"
    case m5 = "5m"
    case m15 = "15m"
    case m30 = "30m"
    case h1 = "1H"
    case h2 = "2H"
    case h4 = "4H"
    case h8 = "8H"
    case h12 = "12H"
    case d1 = "1D"
    case w1 = "1W"

    var id: String { rawValue }
    var label: String { rawValue }

    /// 1:1 TradingView Chinese chart header interval label (e.g. `1小时`, `2小时`, `4小时`, `1天`, `1周`).
    var tvLabel: String {
        switch self {
        case .m1: return "1分钟"
        case .m3: return "3分钟"
        case .m5: return "5分钟"
        case .m15: return "15分钟"
        case .m30: return "30分钟"
        case .h1: return "1小时"
        case .h2: return "2小时"
        case .h4: return "4小时"
        case .h8: return "8小时"
        case .h12: return "12小时"
        case .d1: return "1天"
        case .w1: return "1周"
        }
    }

    var seconds: Double {
        switch self {
        case .m1: return 60
        case .m3: return 180
        case .m5: return 300
        case .m15: return 900
        case .m30: return 1800
        case .h1: return 3600
        case .h2: return 7_200
        case .h4: return 14_400
        case .h8: return 28_800
        case .h12: return 43_200
        case .d1: return 86_400
        case .w1: return 604_800
        }
    }

    var ms: Int64 { Int64(seconds * 1000) }

    /// OKX has no native 8H bar: 8H is aggregated locally from 4H (UTC 00/08/16 buckets).
    var fetchSource: CandlePeriod { self == .h8 ? .h4 : self }
    var isDerived: Bool { fetchSource != self }

    /// OKX business websocket channel bar name (matches monday-candle-feed.js).
    var nativeBar: String {
        switch self {
        case .h8: return CandlePeriod.h4.nativeBar
        case .h12: return "12Hutc"
        case .d1: return "1Dutc"
        case .w1: return "1Wutc"
        default: return rawValue
        }
    }
}

enum CandleAggregator {
    /// Aggregates fetch-period bars into a derived period (identity for native periods).
    /// Buckets are UTC-aligned (`floor(t / period)`); a leading partial bucket is dropped, a trailing
    /// partial bucket stays as the forming (unconfirmed) bar.
    nonisolated static func aggregate(_ bars: [Candle], into period: CandlePeriod) -> [Candle] {
        guard period.isDerived, !bars.isEmpty else { return bars }
        let step = period.seconds
        let srcStep = period.fetchSource.seconds
        let perBucket = Int((step / srcStep).rounded())
        var out: [Candle] = []
        out.reserveCapacity(bars.count / max(1, perBucket) + 1)
        var i = 0
        while i < bars.count {
            let bucket = (bars[i].time / step).rounded(.down) * step
            var j = i
            var high = bars[i].high, low = bars[i].low, vol = 0.0
            var allConfirmed = true
            while j < bars.count, bars[j].time < bucket + step {
                high = max(high, bars[j].high)
                low = min(low, bars[j].low)
                vol += bars[j].volume
                allConfirmed = allConfirmed && bars[j].confirmed
                j += 1
            }
            let count = j - i
            let startsAtBucket = abs(bars[i].time - bucket) < 1
            let isLeading = out.isEmpty && !startsAtBucket
            if !isLeading {
                let complete = count >= perBucket && startsAtBucket
                out.append(Candle(
                    time: bucket, open: bars[i].open, high: high, low: low,
                    close: bars[j - 1].close, volume: vol,
                    confirmed: allConfirmed && complete
                ))
            }
            i = j
        }
        return out
    }
}

struct Candle: Codable, Equatable, Identifiable {
    /// Open timestamp in UTC epoch seconds.
    let time: Double
    let open: Double
    let high: Double
    let low: Double
    let close: Double
    let volume: Double
    var confirmed: Bool = true
    var firstWeek: Bool = false

    var id: Double { time }
    var isBullish: Bool { close >= open }

    enum CodingKeys: String, CodingKey {
        case time, open, high, low, close, volume, confirmed
        case firstWeek = "first_week"
    }

    init(time: Double, open: Double, high: Double, low: Double, close: Double, volume: Double = 0, confirmed: Bool = true, firstWeek: Bool = false) {
        self.time = time > 1e11 ? time / 1000.0 : time
        self.open = open
        self.high = high
        self.low = low
        self.close = close
        self.volume = volume
        self.confirmed = confirmed
        self.firstWeek = firstWeek
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let rawTime = try c.decode(Double.self, forKey: .time)
        time = rawTime > 1e11 ? rawTime / 1000.0 : rawTime
        open = try c.decode(Double.self, forKey: .open)
        high = try c.decode(Double.self, forKey: .high)
        low = try c.decode(Double.self, forKey: .low)
        close = try c.decode(Double.self, forKey: .close)
        volume = (try? c.decodeIfPresent(Double.self, forKey: .volume)) ?? 0
        confirmed = (try? c.decodeIfPresent(Bool.self, forKey: .confirmed)) ?? true
        firstWeek = (try? c.decodeIfPresent(Bool.self, forKey: .firstWeek)) ?? false
    }

    var isValid: Bool {
        [time, open, high, low, close, volume].allSatisfy(\.isFinite)
            && time > 0
            && min(open, high, low, close) > 0
            && high >= max(open, close, low)
            && low <= min(open, close)
            && volume >= 0
    }
}

// MARK: - Symbol Color Flags (TradingView Flagged Lists)

enum SymbolFlagColor: String, CaseIterable, Identifiable, Codable {
    case red
    case orange
    case green
    case blue
    case purple

    var id: String { rawValue }

    var title: String {
        switch self {
        case .red: return "红色列表"
        case .orange: return "橙色列表"
        case .green: return "绿色列表"
        case .blue: return "蓝色列表"
        case .purple: return "紫色列表"
        }
    }

    var shortName: String {
        switch self {
        case .red: return "红"
        case .orange: return "橙"
        case .green: return "绿"
        case .blue: return "蓝"
        case .purple: return "紫"
        }
    }

    var hex: UInt32 {
        switch self {
        case .red: return 0xF23645
        case .orange: return 0xFF9800
        case .green: return 0x089981
        case .blue: return 0x2962FF
        case .purple: return 0xA855F7
        }
    }
}

// MARK: - Signal Sources

enum SignalSource: String, CaseIterable, Identifiable, Codable {
    case watchlist = "watchlist"
    case flagged = "flagged"
    case monthTouch = "month"
    case weekTouch = "week"
    case cloud12H = "cloud"
    case trendlineBreak = "trendline"
    case marketAlarm = "alarm"

    var id: String { rawValue }

    var title: String {
        switch self {
        case .watchlist: return "Watchlist"
        case .flagged: return "标签列表"
        case .monthTouch: return "月首周触价"
        case .weekTouch: return "周一触价"
        case .cloud12H: return "12H 云带"
        case .trendlineBreak: return "趋势线"
        case .marketAlarm: return "全市场报警"
        }
    }

    var defaultChartPeriod: CandlePeriod {
        switch self {
        case .watchlist, .flagged, .monthTouch, .trendlineBreak: return .h1
        case .weekTouch, .marketAlarm: return .m15
        case .cloud12H: return .h12
        }
    }
    var shortGlyph: String {
        switch self {
        case .watchlist: return "W"
        case .flagged: return "标"
        case .monthTouch: return "月"
        case .weekTouch: return "周"
        case .cloud12H: return "云"
        case .trendlineBreak: return "趋"
        case .marketAlarm: return "警"
        }
    }
}

enum RightDockTab: String, CaseIterable, Identifiable {
    case signals
    case alarms
    case paper
    case booklet

    var id: String { rawValue }
    var title: String {
        switch self {
        case .signals: return "触价信号"
        case .alarms: return "全市场报警"
        case .paper: return "模拟盘对照"
        case .booklet: return "策略小册与回测"
        }
    }
}

// MARK: - Touch Reclaim Models (/api/touch-reclaims)

struct ReclaimCell: Codable, Equatable {
    let bar: String?
    let status: String // reclaimed | not_reclaimed | pending | unavailable
    let close: Double?
    let closeMs: Double?
    let reason: String?

    enum CodingKeys: String, CodingKey {
        case bar, status, close, reason
        case closeMs = "close_ms"
    }
}

struct TouchReclaimItem: Codable, Identifiable, Equatable {
    let eventId: String
    let symbol: String
    let side: String // upper | lower
    let level: Double?
    let price: Double?
    let candleMs: Double?
    let occurredMs: Double?
    let observedMs: Double?
    let score: Double?
    let scoreBasis: String?
    let reclaims: [String: ReclaimCell]?

    var id: String { eventId }
    var eventMs: Double { candleMs ?? occurredMs ?? observedMs ?? 0 }
    var isUpper: Bool { side == "upper" }

    enum CodingKeys: String, CodingKey {
        case symbol, side, level, price, score, reclaims
        case eventId = "event_id"
        case candleMs = "candle_ms"
        case occurredMs = "occurred_ms"
        case observedMs = "observed_ms"
        case scoreBasis = "score_basis"
    }
}

struct TouchReclaimsPayload: Codable {
    let kind: String
    let period: String
    let nowMs: Double
    let hasMore: Bool?
    let nextCursor: String?
    let items: [TouchReclaimItem]

    enum CodingKeys: String, CodingKey {
        case kind, period, items
        case nowMs = "now_ms"
        case hasMore = "has_more"
        case nextCursor = "next_cursor"
    }
}

// MARK: - Monday 1.618 Snapshot & Levels

struct MondayFibTouch: Codable, Equatable {
    let source: String?
    let candleMs: Double?
    let observedMs: Double?

    enum CodingKeys: String, CodingKey {
        case source
        case candleMs = "candle_ms"
        case observedMs = "observed_ms"
    }
}

struct MondayFibMarketItem: Codable, Identifiable, Equatable {
    let symbol: String
    let state: String?
    let high: Double?
    let low: Double?
    let upper: Double?
    let lower: Double?
    let price: Double?
    let candleMs: Double?
    let touches: [String: MondayFibTouch]?

    var id: String { symbol }

    enum CodingKeys: String, CodingKey {
        case symbol, state, high, low, upper, lower, price, touches
        case candleMs = "candle_ms"
    }
}

struct MondayFibSnapshot: Codable {
    let nowMs: Double
    let week: String
    let mondayComplete: Bool?
    let items: [MondayFibMarketItem]

    enum CodingKeys: String, CodingKey {
        case week, items
        case nowMs = "now_ms"
        case mondayComplete = "monday_complete"
    }
}

struct MondayLevelsPayload: Codable, Equatable {
    let symbol: String
    let timezone: String?
    let week: String
    let startMs: Double
    let endMs: Double
    let expiresMs: Double
    let state: String
    let high: Double?
    let low: Double?
    let highMs: Double?
    let lowMs: Double?
    let upper: Double?
    let lower: Double?
    let displayPrevious: Bool?
    let currentWeek: String?

    enum CodingKeys: String, CodingKey {
        case symbol, timezone, week, state, high, low, upper, lower
        case startMs = "start_ms"
        case endMs = "end_ms"
        case expiresMs = "expires_ms"
        case highMs = "high_ms"
        case lowMs = "low_ms"
        case displayPrevious = "display_previous"
        case currentWeek = "current_week"
    }

    var isReady: Bool {
        state == "ready"
            && [high, low, upper, lower].allSatisfy { ($0 ?? -1).isFinite && ($0 ?? -1) > 0 }
    }
}

struct MondayWeeklyLevelsPayload: Codable {
    let symbol: String
    let weeks: [MondayLevelsPayload]
    let nextBeforeMs: Double?

    enum CodingKeys: String, CodingKey {
        case symbol, weeks
        case nextBeforeMs = "next_before_ms"
    }
}

// MARK: - Month First Week 1.618

struct MonthFirstWeekRange: Codable, Equatable, Identifiable {
    let month: String
    let startMs: Double
    let readyMs: Double
    let expiresMs: Double
    let high: Double
    let low: Double
    let upper: Double
    let lower: Double

    var id: String { month }

    enum CodingKeys: String, CodingKey {
        case month, high, low, upper, lower
        case startMs = "start_ms"
        case readyMs = "ready_ms"
        case expiresMs = "expires_ms"
    }

    var isValid: Bool {
        startMs < readyMs && readyMs < expiresMs
            && [high, low, upper, lower].allSatisfy(\.isFinite)
            && high > low && low > 0 && upper > high && lower < low
    }
}

struct MonthLevelsPayload: Codable {
    let symbol: String
    let ranges: [MonthFirstWeekRange]
}

// MARK: - Candles (/api/monday-fib/candles, /live-candles, /history)

struct MondayCandlesPayload: Codable {
    let symbol: String
    let bar: String
    let candles: [Candle]
    let loading: Bool?
    let lastCloseMs: Double?
    let nowMs: Double?
    let nextCloseMs: Double?
    let historyComplete: Bool?
    let error: String?

    enum CodingKeys: String, CodingKey {
        case symbol, bar, candles, loading, error
        case lastCloseMs = "last_close_ms"
        case nowMs = "now_ms"
        case nextCloseMs = "next_close_ms"
        case historyComplete = "history_complete"
    }
}

struct LiveCandlesPayload: Codable {
    let symbol: String
    let bar: String
    let nowMs: Double
    let closedCandles: [Candle]?
    let formingCandle: Candle?

    enum CodingKeys: String, CodingKey {
        case symbol, bar
        case nowMs = "now_ms"
        case closedCandles = "closed_candles"
        case formingCandle = "forming_candle"
    }
}

struct HistoryCandlesPayload: Codable {
    let state: String
    let candles: [Candle]?
    let hasMore: Bool?
    let nextBeforeMs: Double?
    let error: String?

    enum CodingKeys: String, CodingKey {
        case state, candles, error
        case hasMore = "has_more"
        case nextBeforeMs = "next_before_ms"
    }
}

// MARK: - Cloud Signals (/api/cloud-signals)

struct CloudSignalRange: Codable, Equatable {
    let week: String?
    let startMs: Double?
    let endMs: Double?
    let expiresMs: Double?
    let high: Double?
    let low: Double?
    let upper: Double?
    let lower: Double?

    enum CodingKeys: String, CodingKey {
        case week, high, low, upper, lower
        case startMs = "start_ms"
        case endMs = "end_ms"
        case expiresMs = "expires_ms"
    }
}

struct CloudSignalItem: Codable, Identifiable, Equatable {
    let id: String
    let symbol: String
    let side: Int // 1 long, -1 short
    let timeframe: String?
    let signalOpenMs: Double
    let confirmedMs: Double
    let entry: Double?
    let confirmationClose: Double?
    let stop: Double?
    let target: Double?
    let plannedRr: Double?
    let ema20: Double?
    let ema50: Double?
    let range: CloudSignalRange?

    enum CodingKeys: String, CodingKey {
        case id, symbol, side, timeframe, entry, stop, target, ema20, ema50, range
        case signalOpenMs = "signal_open_ms"
        case confirmedMs = "confirmed_ms"
        case confirmationClose = "confirmation_close"
        case plannedRr = "planned_rr"
    }
}

struct CloudSignalsPayload: Codable {
    let total: Int?
    let nowMs: Double?
    let items: [CloudSignalItem]

    enum CodingKeys: String, CodingKey {
        case total, items
        case nowMs = "now_ms"
    }
}

// MARK: - Trendline Breaks (/api/trendline-breaks, /api/trendline-line)

struct TrendlineBreakItem: Codable, Identifiable, Equatable {
    let eventId: String
    let symbol: String
    let kind: String? // break | touch
    let timeframe: String?
    let confirmedMs: Double
    let candleMs: Double
    let level: Double
    let close: Double
    let high: Double?
    let aMs: Double
    let aPrice: Double
    let bMs: Double
    let bPrice: Double
    let currentPrice: Double?
    let changePct: Double?

    var id: String { eventId }

    enum CodingKeys: String, CodingKey {
        case symbol, kind, timeframe, level, close, high
        case eventId = "event_id"
        case confirmedMs = "confirmed_ms"
        case candleMs = "candle_ms"
        case aMs = "a_ms"
        case aPrice = "a_price"
        case bMs = "b_ms"
        case bPrice = "b_price"
        case currentPrice = "current_price"
        case changePct = "change_pct"
    }

    var computedChangePct: Double? {
        if let changePct, changePct.isFinite { return changePct }
        let ref = (kind == "touch" ? high : nil) ?? close
        guard let cur = currentPrice, cur > 0, ref > 0 else { return nil }
        return (cur / ref - 1) * 100
    }
}

struct TrendlineBreaksPayload: Codable {
    let state: String?
    let total: Int?
    let lookbackDays: Int?
    let items: [TrendlineBreakItem]

    enum CodingKeys: String, CodingKey {
        case state, total, items
        case lookbackDays = "lookback_days"
    }
}

struct TrendlineSegment: Codable, Equatable {
    let aMs: Double
    let aPrice: Double
    let bMs: Double
    let bPrice: Double
    /// Causal confirmation timestamp when the right pivot B became knowable in real time.
    var knownMs: Double? = nil
    /// When non-nil, this segment originates from a specific break/touch event rather than `/api/trendline-line`.
    var eventCandleMs: Double? = nil
    var eventKind: String? = nil

    enum CodingKeys: String, CodingKey {
        case aMs = "a_ms"
        case aPrice = "a_price"
        case bMs = "b_ms"
        case bPrice = "b_price"
        case knownMs = "known_ms"
    }
}

struct TrendlineLinePayload: Codable {
    let symbol: String
    let status: String
    let reason: String?
    let line: TrendlineSegment?
}

// MARK: - Market Alarms (/api/spike-alerts)

struct SpikeAlertMemberDetail: Codable, Equatable {
    let level: Double?
    let price: Double?
    let candleMs: Double?
    let observedMs: Double?
    let score: Double?
    let scoreBasis: String?

    enum CodingKeys: String, CodingKey {
        case level, price, score
        case candleMs = "candle_ms"
        case observedMs = "observed_ms"
        case scoreBasis = "score_basis"
    }
}

struct SpikeAlertBatch: Codable, Identifiable, Equatable {
    let id: Int
    let side: String
    let firstMs: Double
    let lastMs: Double
    let n: Int
    let symbols: [String]
    let triggerN: Int?
    let triggerSymbols: [String]?
    let test: Bool?
    let complete: Bool?
    let active: Bool?
    let memberDetails: [String: SpikeAlertMemberDetail]?

    enum CodingKeys: String, CodingKey {
        case id, side, n, symbols, test, complete, active
        case firstMs = "first_ms"
        case lastMs = "last_ms"
        case triggerN = "trigger_n"
        case triggerSymbols = "trigger_symbols"
        case memberDetails = "member_details"
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(Int.self, forKey: .id)
        side = try c.decode(String.self, forKey: .side)
        firstMs = try c.decode(Double.self, forKey: .firstMs)
        lastMs = try c.decode(Double.self, forKey: .lastMs)
        n = try c.decode(Int.self, forKey: .n)
        symbols = (try? c.decode([String].self, forKey: .symbols)) ?? []
        triggerN = try? c.decodeIfPresent(Int.self, forKey: .triggerN)
        triggerSymbols = try? c.decodeIfPresent([String].self, forKey: .triggerSymbols)
        if let b = try? c.decodeIfPresent(Bool.self, forKey: .test) {
            test = b
        } else if let intVal = try? c.decodeIfPresent(Int.self, forKey: .test) {
            test = (intVal != 0)
        } else {
            test = nil
        }
        complete = try? c.decodeIfPresent(Bool.self, forKey: .complete)
        active = try? c.decodeIfPresent(Bool.self, forKey: .active)
        memberDetails = try? c.decodeIfPresent([String: SpikeAlertMemberDetail].self, forKey: .memberDetails)
    }
}

struct SpikeAlertsPayload: Codable {
    let nowMs: Double
    let active: [SpikeAlertBatch]?
    let alerts: [SpikeAlertBatch]

    enum CodingKeys: String, CodingKey {
        case active, alerts
        case nowMs = "now_ms"
    }
}

// MARK: - Paper Ledger (/api/monday-reclaim-paper)

struct PaperPositionItem: Codable, Identifiable, Equatable {
    let id: Int
    let symbol: String
    let side: Int
    let entry: Double?
    let target: Double?
    let backstop: Double?
    let bePrice: Double?
    let beFromMs: Double?
    let fillMs: Double?
    let exitPrice: Double?
    let exitMs: Double?
    let stage: String?
    let taken: Int?
    let notional: Double?
    let pnl: Double?
    let netBp: Double?
    let score: Double?
    let reason: String?
    let note: String?

    /// Matches web frontend (`taken === 1 && notional > 0`) so shadow/skipped `order_0` observations
    /// never pollute live funded positions & closed trade counts with bogus `+0.00U` rows.
    var isFunded: Bool {
        if let taken, taken == 0 { return false }
        if let notional, notional <= 0 { return false }
        return true
    }

    enum CodingKeys: String, CodingKey {
        case id, symbol, side, entry, target, backstop, stage, taken, notional, pnl, score, reason, note
        case bePrice = "be_price"
        case beFromMs = "be_from_ms"
        case fillMs = "fill_ms"
        case exitPrice = "exit_price"
        case exitMs = "exit_ms"
        case netBp = "net_bp"
    }
}

struct PaperTrackStats: Codable, Equatable {
    let takenClosed: Int?
    let wins: Int?
    let meanNetBp: Double?

    enum CodingKeys: String, CodingKey {
        case wins
        case takenClosed = "taken_closed"
        case meanNetBp = "mean_net_bp"
    }
}

struct PaperTrackSnapshot: Codable, Equatable {
    let rule: String?
    let equity: Double?
    let startEquity: Double?
    let open: [PaperPositionItem]?
    let closed: [PaperPositionItem]?
    let fundedClosed: [PaperPositionItem]?
    let stats: PaperTrackStats?

    init(
        rule: String? = nil,
        equity: Double? = nil,
        startEquity: Double? = nil,
        open: [PaperPositionItem]? = nil,
        closed: [PaperPositionItem]? = nil,
        fundedClosed: [PaperPositionItem]? = nil,
        stats: PaperTrackStats? = nil
    ) {
        self.rule = rule
        self.equity = equity
        self.startEquity = startEquity
        self.open = open
        self.closed = closed
        self.fundedClosed = fundedClosed
        self.stats = stats
    }

    enum CodingKeys: String, CodingKey {
        case rule, equity, open, closed, stats
        case startEquity = "start_equity"
        case fundedClosed = "funded_closed"
    }

    /// Always sorted newest-first by fill time so open positions never appear out of order.
    var sortedOpen: [PaperPositionItem] {
        (open ?? []).sorted { a, b in
            let ta = a.fillMs ?? 0, tb = b.fillMs ?? 0
            return ta == tb ? a.id > b.id : ta > tb
        }
    }

    /// Prefers dedicated `funded_closed` (immune to shadow eviction), sorted strictly newest-first by exit time.
    var sortedFundedClosed: [PaperPositionItem] {
        let base = fundedClosed ?? (closed ?? []).filter(\.isFunded)
        return base.sorted { a, b in
            let ta = a.exitMs ?? a.fillMs ?? 0, tb = b.exitMs ?? b.fillMs ?? 0
            return ta == tb ? a.id > b.id : ta > tb
        }
    }

    /// Combined closed list (funded + shadow) deduplicated by id and sorted strictly newest-first by exit time.
    var sortedAllClosed: [PaperPositionItem] {
        var byId: [Int: PaperPositionItem] = [:]
        for item in (closed ?? []) { byId[item.id] = item }
        for item in (fundedClosed ?? []) { byId[item.id] = item }
        return byId.values.sorted { a, b in
            let ta = a.exitMs ?? a.fillMs ?? 0, tb = b.exitMs ?? b.fillMs ?? 0
            return ta == tb ? a.id > b.id : ta > tb
        }
    }
}

struct PaperLedgerSnapshot: Codable {
    let nowMs: Double
    let tracks: [String: PaperTrackSnapshot]?

    enum CodingKeys: String, CodingKey {
        case tracks
        case nowMs = "now_ms"
    }
}

struct PaperHistoryPagePayload: Codable {
    let rows: [PaperPositionItem]
    let total: Int
    let hasMore: Bool

    enum CodingKeys: String, CodingKey {
        case rows, total
        case hasMore = "has_more"
    }
}

// MARK: - Cloud V1.7 Forward Paper (/static/strategy-booklet/live-cloud-v17-forward.json)

struct CloudForwardAccount: Codable {
    let startEquity: Double?
    let equity: Double?
    let realizedPnl: Double?

    enum CodingKeys: String, CodingKey {
        case equity
        case startEquity = "start_equity"
        case realizedPnl = "realized_pnl"
    }
}

struct CloudForwardTradeItem: Codable {
    let positionId: Int?
    let eventId: String?
    let symbol: String
    let side: Int
    let status: String?
    let entryMs: Double?
    let entryPrice: Double?
    let stopPrice: Double?
    let initialNotionalUsdt: Double?
    let remainingQty: Double?
    let realizedPnl: Double?
    let markPrice: Double?
    let exitMs: Double?
    let exitPrice: Double?
    let exitReason: String?

    enum CodingKeys: String, CodingKey {
        case symbol, side, status
        case positionId = "position_id"
        case eventId = "event_id"
        case entryMs = "entry_ms"
        case entryPrice = "entry_price"
        case stopPrice = "stop_price"
        case initialNotionalUsdt = "initial_notional_usdt"
        case remainingQty = "remaining_qty"
        case realizedPnl = "realized_pnl"
        case markPrice = "mark_price"
        case exitMs = "exit_ms"
        case exitPrice = "exit_price"
        case exitReason = "exit_reason"
    }
}

struct CloudForwardPayload: Codable {
    let account: CloudForwardAccount?
    let positions: [CloudForwardTradeItem]?
    let recentTrades: [CloudForwardTradeItem]?

    enum CodingKeys: String, CodingKey {
        case account, positions
        case recentTrades = "recent_trades"
    }

    func asPaperTrackSnapshot() -> PaperTrackSnapshot {
        var openItems: [PaperPositionItem] = []
        var closedItems: [PaperPositionItem] = []
        let all = recentTrades ?? positions ?? []
        for (idx, item) in all.enumerated() {
            let pid = item.positionId ?? max(1, all.count - idx)
            let isClosed = (item.status == "closed")
            let entry = item.entryPrice ?? 0
            let notional = item.initialNotionalUsdt ?? 0
            let pnlValue: Double? = {
                if isClosed { return item.realizedPnl }
                let real = item.realizedPnl ?? 0
                if let mk = item.markPrice, let rq = item.remainingQty, entry > 0, mk > 0 {
                    return real + Double(item.side) * (mk - entry) * rq
                }
                return item.realizedPnl
            }()
            let netBp: Double? = (notional > 0 && pnlValue != nil) ? ((pnlValue! / notional) * 10_000.0) : nil
            let pos = PaperPositionItem(
                id: pid,
                symbol: item.symbol,
                side: item.side,
                entry: item.entryPrice,
                target: nil,
                backstop: item.stopPrice,
                bePrice: nil,
                beFromMs: nil,
                fillMs: item.entryMs,
                exitPrice: item.exitPrice,
                exitMs: item.exitMs,
                stage: isClosed ? "closed" : "open",
                taken: 1,
                notional: item.initialNotionalUsdt,
                pnl: pnlValue,
                netBp: netBp,
                score: nil,
                reason: item.exitReason,
                note: nil
            )
            if isClosed {
                closedItems.append(pos)
            } else {
                openItems.append(pos)
            }
        }
        openItems.sort { ($0.fillMs ?? 0) > ($1.fillMs ?? 0) }
        closedItems.sort { ($0.exitMs ?? $0.fillMs ?? 0) > ($1.exitMs ?? $1.fillMs ?? 0) }
        let wins = closedItems.filter { ($0.pnl ?? 0) > 0 }.count
        return PaperTrackSnapshot(
            rule: "live-cloud-v17",
            equity: account?.equity,
            startEquity: account?.startEquity ?? 1000.0,
            open: openItems,
            closed: closedItems,
            fundedClosed: closedItems,
            stats: PaperTrackStats(takenClosed: closedItems.count, wins: wins, meanNetBp: nil)
        )
    }
}

// MARK: - Custom K-Line Price Alerts (/api/price-alerts)

struct PriceAlertItem: Codable, Identifiable, Equatable {
    let id: Int
    let symbol: String
    let targetPrice: Double
    let direction: String // "above" | "below"
    let note: String
    let status: String // "active" | "triggered"
    let createdMs: Double
    let triggeredMs: Double?
    let triggeredPrice: Double?

    var isAbove: Bool { direction == "above" }
    var isActive: Bool { status == "active" }
    var isPaused: Bool { status == "paused" }
    var isConfigured: Bool { status == "active" || status == "paused" }

    enum CodingKeys: String, CodingKey {
        case id, symbol, direction, note, status
        case targetPrice = "target_price"
        case createdMs = "created_ms"
        case triggeredMs = "triggered_ms"
        case triggeredPrice = "triggered_price"
    }
}

struct PriceAlertsPayload: Codable {
    let nowMs: Double?
    let activeCount: Int?
    let items: [PriceAlertItem]
    let alert: PriceAlertItem?

    enum CodingKeys: String, CodingKey {
        case items, alert
        case nowMs = "now_ms"
        case activeCount = "active_count"
    }
}

struct CreatePriceAlertBody: Encodable {
    let symbol: String
    let target_price: Double
    let reference_price: Double?
    let direction: String?
    let note: String
}

struct UpdatePriceAlertBody: Encodable {
    let target_price: Double?
    let reference_price: Double?
    let direction: String?
    let note: String?
    let enabled: Bool?
}

// MARK: - Unified Alert Rules & Condition Alerts (/api/alert-rules)

enum AlertCreatorMode: String, CaseIterable, Equatable {
    case price = "价格涨跌破"
    case condition = "条件信号报警"
}

struct AlertRuleParams: Codable, Equatable {
    var timeframes: [String]?
    var signals: [String]?
    var boundary: String?
    var scope: String?
    var minTurnoverMusd: Double?
    var direction: String?
    var minScore: Int?

    enum CodingKeys: String, CodingKey {
        case timeframes, signals, boundary, scope, direction
        case minTurnoverMusd = "min_turnover_musd"
        case minScore = "min_score"
    }
}

struct AlertRuleOptions: Codable, Equatable {
    var timeframes: [String]?
    var signals: [String]?
    var boundaries: [String]?
    var scopes: [String]?
    var directions: [String]?
    var turnoverPresets: [Double]?
    var minScores: [Int]?

    enum CodingKeys: String, CodingKey {
        case timeframes, signals, boundaries, scopes, directions
        case turnoverPresets = "turnover_presets"
        case minScores = "min_scores"
    }
}

enum OrderV3SignalTier {
    static let allKeys: [String] = ["agg_perfect", "agg", "spa", "real"]

    static func shortLabel(_ key: String) -> String {
        switch key {
        case "agg_perfect": return "⭐聚(RR≥3)"
        case "agg": return "🔥聚(全)"
        case "spa": return "SPA完美"
        case "real": return "Real多/空"
        default: return key
        }
    }
}

struct AlertRuleItem: Codable, Identifiable, Equatable {
    let id: String
    let group: String
    let groupLabel: String
    let title: String
    let conditionSummary: String
    var enabled: Bool
    var params: AlertRuleParams
    let options: AlertRuleOptions
    var activatedMs: Double?
    var updatedMs: Double?
    var lastTriggeredMs: Double?
    var triggerCount: Int?

    enum CodingKeys: String, CodingKey {
        case id, group, title, enabled, params, options
        case groupLabel = "group_label"
        case conditionSummary = "condition_summary"
        case activatedMs = "activated_ms"
        case updatedMs = "updated_ms"
        case lastTriggeredMs = "last_triggered_ms"
        case triggerCount = "trigger_count"
    }

    static let fallbackDefaults: [AlertRuleItem] = [
        AlertRuleItem(
            id: "fanshen_markers", group: "signal", groupLabel: "技术信号",
            title: "1.618 勾叉信号 (✓ / ×)",
            conditionSummary: "K线收盘确认：超选定边界 + Stoch(5,3,3) <20金叉✓(多) / >80死叉×(空)，过滤纽约周末",
            enabled: false,
            params: AlertRuleParams(timeframes: ["1H", "4H"], boundary: "week_1618", scope: "all", minTurnoverMusd: 5.0, direction: "both"),
            options: AlertRuleOptions(timeframes: ["15m", "30m", "1H", "4H", "12H", "1D"], boundaries: ["week_1618", "month_1618", "monday_hl"], scopes: ["all", "watchlist"], directions: ["both", "long", "short"], turnoverPresets: [0, 2, 5, 20])
        ),
        AlertRuleItem(
            id: "order_signal_v3", group: "signal", groupLabel: "技术信号",
            title: "做单指标 V3.0 精选信号",
            conditionSummary: "收盘确认：13路共振 + 多周期滤网，精选 ⭐聚(RR≥3) / 🔥聚 / SPA完美 / Real",
            enabled: false,
            params: AlertRuleParams(timeframes: ["5m", "15m"], signals: ["agg_perfect", "spa", "real"], scope: "watchlist", direction: "both"),
            options: AlertRuleOptions(timeframes: ["5m", "15m"], signals: ["agg_perfect", "agg", "spa", "real"], scopes: ["watchlist"], directions: ["both", "long", "short"])
        ),
        AlertRuleItem(
            id: "cloud_12h_reclaim", group: "signal", groupLabel: "技术信号",
            title: "12H 云带插针收回",
            conditionSummary: "UTC 12H 收盘确认：顺 EMA20/50 云带刺破周 1.618 后收盘收回区间内（每币每周首笔）",
            enabled: false,
            params: AlertRuleParams(scope: "all", direction: "both"),
            options: AlertRuleOptions(scopes: ["all", "watchlist"], directions: ["both", "long", "short"])
        ),
        AlertRuleItem(
            id: "tl4h_break_1h", group: "signal", groupLabel: "技术信号",
            title: "4H 趋势线 · 1H 收盘上破",
            conditionSummary: "4H 下降主趋势线确立后，1H K线收盘价有效上破趋势线",
            enabled: true,
            params: AlertRuleParams(scope: "all", minTurnoverMusd: 0.0),
            options: AlertRuleOptions(scopes: ["all", "watchlist"], turnoverPresets: [0, 2, 5, 20])
        ),
        AlertRuleItem(
            id: "tl4h_touch", group: "signal", groupLabel: "技术信号",
            title: "4H 趋势线 · 盘中触达",
            conditionSummary: "K线高点首次触达 4H 下降主趋势线但尚未上破",
            enabled: true,
            params: AlertRuleParams(timeframes: ["5m", "15m", "1H"], scope: "all", minTurnoverMusd: 0.0),
            options: AlertRuleOptions(timeframes: ["5m", "15m", "1H"], scopes: ["all", "watchlist"], turnoverPresets: [0, 2, 5, 20])
        ),
        AlertRuleItem(
            id: "playbook_v3_retest_15m", group: "signal", groupLabel: "技术信号",
            title: "SPIKE 模型标注 V3.0",
            conditionSummary: "真 2/2 Swing MSB 确认后 12h 内，价格盘中首次反抽进 Supply (M1-D) 或回踩进 Demand (M1-C) 立即报警",
            enabled: true,
            params: AlertRuleParams(timeframes: ["1H"], scope: "all", minTurnoverMusd: 0.0, direction: "both", minScore: 0),
            options: AlertRuleOptions(timeframes: ["15m", "30m", "1H", "2H", "4H"], scopes: ["all", "watchlist"], directions: ["both", "short", "long"], turnoverPresets: [0, 2, 5, 20], minScores: [0, 60, 70, 85])
        ),
        AlertRuleItem(
            id: "playbook_msb_1h", group: "signal", groupLabel: "技术信号",
            title: "SPIKE 模型右侧 MSB V2.0 (M1–M4 · 1H)",
            conditionSummary: "1H 刚收盘首次确认 M1 扫高/扫低、M2 破 4H 趋势线、M3 顺云或 M4 SMT 背离的右侧 MSB（严格去重不重弹）",
            enabled: true,
            params: AlertRuleParams(timeframes: ["1H"], scope: "watchlist", direction: "both"),
            options: AlertRuleOptions(timeframes: ["1H"], scopes: ["watchlist"], directions: ["both", "long", "short"])
        ),
        AlertRuleItem(
            id: "monday_1618_score", group: "level", groupLabel: "关键位与共振",
            title: "周一 1.618 触价高分信号 (>0.4)",
            conditionSummary: "纽约周一区间就绪后首次触及上下 1.618，触价 5m 收盘回测评分 > 0.4（90s 时效）",
            enabled: true, params: AlertRuleParams(), options: AlertRuleOptions()
        ),
        AlertRuleItem(
            id: "month_1618_reclaim", group: "level", groupLabel: "关键位与共振",
            title: "月首周 1.618 · 1H 收回",
            conditionSummary: "触及纽约月首周上下 1.618，且该小时 UTC 1H K线收盘收回 1.618 内侧",
            enabled: true, params: AlertRuleParams(), options: AlertRuleOptions()
        ),
        AlertRuleItem(
            id: "market_spike_25", group: "level", groupLabel: "关键位与共振",
            title: "全市场 1.618 插针共振 (5m≥25币)",
            conditionSummary: "5 分钟内 ≥ 25 个币同方向首次触及周一 1.618（同侧 30 分钟冷却，只通知不动仓位）",
            enabled: true, params: AlertRuleParams(), options: AlertRuleOptions()
        ),
        AlertRuleItem(
            id: "paper_monday_live", group: "paper", groupLabel: "模拟盘通知（仅控 TG/Bark 推送）",
            title: "周一 live- 模拟盘开仓提示",
            conditionSummary: "live-allin3 / live-wick 系列模拟账户在触价 5m 收盘开仓或满仓提示（关闭不影响记账）",
            enabled: true, params: AlertRuleParams(), options: AlertRuleOptions()
        ),
        AlertRuleItem(
            id: "paper_live_breadth", group: "paper", groupLabel: "模拟盘通知（仅控 TG/Bark 推送）",
            title: "全市场宽度模拟盘 (live-breadth)",
            conditionSummary: "单根 5m 内 31–62 币首触周下轨 1.618 + 30m 零新增 → SOL 模拟开平仓通知",
            enabled: true, params: AlertRuleParams(), options: AlertRuleOptions()
        ),
        AlertRuleItem(
            id: "paper_live_tl4h", group: "paper", groupLabel: "模拟盘通知（仅控 TG/Bark 推送）",
            title: "4H 趋势线模拟盘 (live-tl4h)",
            conditionSummary: "24h 成交额 ≥ 500万U 标的触发 L3 趋势线突破模拟开仓与止盈止损平仓通知",
            enabled: true, params: AlertRuleParams(), options: AlertRuleOptions()
        ),
    ]
}

struct CustomConditionAlertItem: Codable, Identifiable, Equatable {
    let id: Int
    let kind: String
    let kindLabel: String
    let targetScope: String // "symbol" | "watchlist" | "all"
    let symbol: String
    var timeframes: [String]
    var signals: [String]?
    var signalsLabel: String?
    var boundary: String
    var boundaryLabel: String
    var direction: String
    var directionLabel: String
    var minTurnoverMusd: Double
    var note: String
    var enabled: Bool
    var activatedMs: Double
    let createdMs: Double
    var lastTriggeredMs: Double?
    var triggerCount: Int

    enum CodingKeys: String, CodingKey {
        case id, kind, symbol, timeframes, signals, boundary, direction, note, enabled
        case kindLabel = "kind_label"
        case targetScope = "target_scope"
        case signalsLabel = "signals_label"
        case boundaryLabel = "boundary_label"
        case directionLabel = "direction_label"
        case minTurnoverMusd = "min_turnover_musd"
        case activatedMs = "activated_ms"
        case createdMs = "created_ms"
        case lastTriggeredMs = "last_triggered_ms"
        case triggerCount = "trigger_count"
    }

    var effectiveSignalsLabel: String {
        if let lbl = signalsLabel, !lbl.isEmpty { return lbl }
        let list = signals ?? []
        return list.map { OrderV3SignalTier.shortLabel($0) }.joined(separator: " / ")
    }

    var scopeDisplayText: String {
        switch targetScope {
        case "symbol":
            return symbol.isEmpty ? "当前合约" : PriceFormatter.shortSymbol(symbol)
        case "watchlist":
            return "Watchlist 自选"
        default:
            return minTurnoverMusd > 0 ? "全市场 ≥\(Int(minTurnoverMusd))M" : "全市场"
        }
    }
}

struct AlertTriggerLogItem: Codable, Identifiable, Equatable {
    let id: String
    let category: String
    let ruleId: String
    let ruleTitle: String
    let symbol: String
    let timeframe: String
    let direction: String
    let summary: String
    let price: Double?
    let level: Double?
    let eventMs: Double

    enum CodingKeys: String, CodingKey {
        case id, category, symbol, timeframe, direction, summary, price, level
        case ruleId = "rule_id"
        case ruleTitle = "rule_title"
        case eventMs = "event_ms"
    }
}

struct AlertChannelOverview: Codable, Equatable {
    let telegramConfigured: Bool
    let barkConfigured: Bool

    enum CodingKeys: String, CodingKey {
        case telegramConfigured = "telegram_configured"
        case barkConfigured = "bark_configured"
    }
}

struct AlertRulesSnapshot: Codable {
    let nowMs: Double?
    let channels: AlertChannelOverview?
    let enabledRuleCount: Int?
    let totalRuleCount: Int?
    let watchlistCount: Int?
    let rules: [AlertRuleItem]
    let customAlerts: [CustomConditionAlertItem]
    let recentTriggers: [AlertTriggerLogItem]
    let triggersClearedMs: Double?

    enum CodingKeys: String, CodingKey {
        case channels, rules
        case nowMs = "now_ms"
        case enabledRuleCount = "enabled_rule_count"
        case totalRuleCount = "total_rule_count"
        case watchlistCount = "watchlist_count"
        case customAlerts = "custom_alerts"
        case recentTriggers = "recent_triggers"
        case triggersClearedMs = "triggers_cleared_ms"
    }
}

// MARK: - Watchlist Screener & Signal List Hygiene Models (/api/watchlist-screener)

enum WatchlistMarketScope: String, CaseIterable, Codable, Identifiable, Hashable {
    case all
    case hideStocks
    case cryptoOnly

    var id: String { rawValue }

    var label: String {
        switch self {
        case .all: return "全部"
        case .hideStocks: return "隐藏美股"
        case .cryptoOnly: return "仅纯加密"
        }
    }

    var chipLabel: String {
        switch self {
        case .all: return ""
        case .hideStocks: return "隐藏美股"
        case .cryptoOnly: return "仅纯加密"
        }
    }
}

enum WatchlistCloudTimeframe: String, CaseIterable, Codable, Identifiable, Hashable {
    case h12 = "12H"
    case h4 = "4H"
    case h1 = "1H"

    var id: String { rawValue }
    var label: String { rawValue }
}

enum WatchlistCloudDirection: String, CaseIterable, Codable, Identifiable, Hashable {
    case any
    case bull
    case bear

    var id: String { rawValue }

    var label: String {
        switch self {
        case .any: return "不限"
        case .bull: return "多头"
        case .bear: return "空头"
        }
    }
}

enum WatchlistTrendlinePosition: String, CaseIterable, Codable, Identifiable, Hashable {
    case any
    case above
    case below

    var id: String { rawValue }

    var label: String {
        switch self {
        case .any: return "不限"
        case .above: return "线上 ↑"
        case .below: return "线下 ↓"
        }
    }

    var chipLabel: String {
        switch self {
        case .any: return ""
        case .above: return "趋势线上"
        case .below: return "趋势线下"
        }
    }
}

enum WatchlistMondayReclaimFilter: String, CaseIterable, Codable, Identifiable, Hashable {
    case any
    case reclaimed
    case upperReclaimed
    case lowerReclaimed

    var id: String { rawValue }

    var label: String {
        switch self {
        case .any: return "不限"
        case .reclaimed: return "已收回"
        case .upperReclaimed: return "上轨"
        case .lowerReclaimed: return "下轨"
        }
    }
}

enum WatchlistPlaybookModelFilter: String, CaseIterable, Codable, Identifiable, Hashable {
    case any
    case anyModel
    case longAll
    case shortAll
    case m1a
    case m1b
    case m1c
    case m1d
    case m4a
    case m2a
    case m2d

    var id: String { rawValue }

    var label: String {
        switch self {
        case .any: return "不限"
        case .anyModel: return "全部模型"
        case .longAll: return "做多"
        case .shortAll: return "做空"
        case .m1a: return "M1-A 中继多"
        case .m1b: return "M1-B 中继空"
        case .m1c: return "M1-C 反转多"
        case .m1d: return "M1-D 反转空"
        case .m4a: return "M4-A 清算二探"
        case .m2a: return "M2-A 破线多"
        case .m2d: return "M2-D 假破空"
        }
    }

    var chipLabel: String {
        switch self {
        case .any: return ""
        case .anyModel: return "全部模型"
        case .longAll: return "模型做多"
        case .shortAll: return "模型做空"
        case .m1a: return "M1-A"
        case .m1b: return "M1-B"
        case .m1c: return "M1-C"
        case .m1d: return "M1-D"
        case .m4a: return "M4-A"
        case .m2a: return "M2-A"
        case .m2d: return "M2-D"
        }
    }
}

enum WatchlistPlaybookStageFilter: String, CaseIterable, Codable, Identifiable, Hashable {
    case any
    case watching
    case msbWait
    case triggered

    var id: String { rawValue }

    var label: String {
        switch self {
        case .any: return "不限"
        case .watching: return "扫破监控中"
        case .msbWait: return "待反抽回踩"
        case .triggered: return "已触发运行"
        }
    }

    var chipLabel: String {
        switch self {
        case .any: return ""
        case .watching: return "监控中"
        case .msbWait: return "待回踩"
        case .triggered: return "已触发"
        }
    }
}

struct WatchlistFilterState: Codable, Equatable, Hashable {
    var marketScope: WatchlistMarketScope = .all
    var cloudTimeframe: WatchlistCloudTimeframe = .h12
    var cloudDirection: WatchlistCloudDirection = .any
    var trendlinePosition: WatchlistTrendlinePosition = .any
    /// When enabled (or when trendline position/sort is active), symbols without an active/extended 4H trendline sink to the bottom.
    var sinkNoTrendline: Bool = false
    var mondayReclaim: WatchlistMondayReclaimFilter = .any
    var mondayReclaimDays: Int = 3 // 1 | 2 | 3
    var mondayReclaimTf: WatchlistCloudTimeframe = .h12 // 12H | 4H | 1H
    var playbookModel: WatchlistPlaybookModelFilter = .any
    var playbookStage: WatchlistPlaybookStageFilter = .any
    var playbookMinScore: Int = 0 // 0 | 60 | 70 | 85

    enum CodingKeys: String, CodingKey {
        case marketScope, cloudTimeframe, cloudDirection, trendlinePosition, sinkNoTrendline
        case mondayReclaim, mondayReclaimDays, mondayReclaimTf
        case playbookModel, playbookStage, playbookMinScore
    }

    init(
        marketScope: WatchlistMarketScope = .all,
        cloudTimeframe: WatchlistCloudTimeframe = .h12,
        cloudDirection: WatchlistCloudDirection = .any,
        trendlinePosition: WatchlistTrendlinePosition = .any,
        sinkNoTrendline: Bool = false,
        mondayReclaim: WatchlistMondayReclaimFilter = .any,
        mondayReclaimDays: Int = 3,
        mondayReclaimTf: WatchlistCloudTimeframe = .h12,
        playbookModel: WatchlistPlaybookModelFilter = .any,
        playbookStage: WatchlistPlaybookStageFilter = .any,
        playbookMinScore: Int = 0
    ) {
        self.marketScope = marketScope
        self.cloudTimeframe = cloudTimeframe
        self.cloudDirection = cloudDirection
        self.trendlinePosition = trendlinePosition
        self.sinkNoTrendline = sinkNoTrendline
        self.mondayReclaim = mondayReclaim
        self.mondayReclaimDays = mondayReclaimDays
        self.mondayReclaimTf = mondayReclaimTf
        self.playbookModel = playbookModel
        self.playbookStage = playbookStage
        self.playbookMinScore = playbookMinScore
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        marketScope = try c.decodeIfPresent(WatchlistMarketScope.self, forKey: .marketScope) ?? .all
        cloudTimeframe = try c.decodeIfPresent(WatchlistCloudTimeframe.self, forKey: .cloudTimeframe) ?? .h12
        cloudDirection = try c.decodeIfPresent(WatchlistCloudDirection.self, forKey: .cloudDirection) ?? .any
        trendlinePosition = try c.decodeIfPresent(WatchlistTrendlinePosition.self, forKey: .trendlinePosition) ?? .any
        sinkNoTrendline = try c.decodeIfPresent(Bool.self, forKey: .sinkNoTrendline) ?? false
        mondayReclaim = try c.decodeIfPresent(WatchlistMondayReclaimFilter.self, forKey: .mondayReclaim) ?? .any
        mondayReclaimDays = try c.decodeIfPresent(Int.self, forKey: .mondayReclaimDays) ?? 3
        mondayReclaimTf = try c.decodeIfPresent(WatchlistCloudTimeframe.self, forKey: .mondayReclaimTf) ?? .h12
        playbookModel = try c.decodeIfPresent(WatchlistPlaybookModelFilter.self, forKey: .playbookModel) ?? .any
        playbookStage = try c.decodeIfPresent(WatchlistPlaybookStageFilter.self, forKey: .playbookStage) ?? .any
        playbookMinScore = try c.decodeIfPresent(Int.self, forKey: .playbookMinScore) ?? 0
    }

    var isPlaybookActive: Bool {
        playbookModel != .any || playbookStage != .any || playbookMinScore > 0
    }

    var activeCount: Int {
        var n = 0
        if marketScope != .all { n += 1 }
        if cloudDirection != .any { n += 1 }
        if trendlinePosition != .any || sinkNoTrendline { n += 1 }
        if mondayReclaim != .any { n += 1 }
        if isPlaybookActive { n += 1 }
        return n
    }

    var isActive: Bool { activeCount > 0 }

    mutating func reset() {
        marketScope = .all
        cloudDirection = .any
        trendlinePosition = .any
        sinkNoTrendline = false
        mondayReclaim = .any
        playbookModel = .any
        playbookStage = .any
        playbookMinScore = 0
    }
}

enum SignalTimeWindow: String, CaseIterable, Codable, Identifiable, Hashable {
    case h24
    case d3
    case d5
    case d7
    case d14
    case all

    var id: String { rawValue }

    var shortLabel: String {
        switch self {
        case .h24: return "24H"
        case .d3: return "近3天"
        case .d5: return "近5天"
        case .d7: return "近7天"
        case .d14: return "近14天"
        case .all: return "全部"
        }
    }

    var menuLabel: String {
        switch self {
        case .h24: return "近 24 小时"
        case .d3: return "近 3 天"
        case .d5: return "近 5 天"
        case .d7: return "近 7 天"
        case .d14: return "近 14 天"
        case .all: return "全部历史"
        }
    }

    var durationMs: Double? {
        switch self {
        case .h24: return 86_400_000.0
        case .d3: return 3.0 * 86_400_000.0
        case .d5: return 5.0 * 86_400_000.0
        case .d7: return 7.0 * 86_400_000.0
        case .d14: return 14.0 * 86_400_000.0
        case .all: return nil
        }
    }

    static func defaultWindow(for source: SignalSource) -> SignalTimeWindow {
        switch source {
        case .weekTouch: return .d5
        case .monthTouch: return .d7
        case .cloud12H: return .d5
        case .trendlineBreak: return .d3
        default: return .d5
        }
    }

    static func options(for source: SignalSource) -> [SignalTimeWindow] {
        switch source {
        case .weekTouch:
            // Rolling 5-day cap: older Monday touches auto-expire from display
            return [.h24, .d3, .d5]
        default:
            return [.h24, .d3, .d5, .d7, .d14, .all]
        }
    }

    var broaderFallback: SignalTimeWindow? {
        switch self {
        case .h24: return .d3
        case .d3: return .d5
        case .d5: return .d7
        case .d7: return .d14
        case .d14: return .all
        case .all: return nil
        }
    }
}

struct WatchlistScreenerTrendline: Codable, Equatable {
    let aMs: Double
    let aPrice: Double
    let bMs: Double
    let bPrice: Double
    let broken: Bool?

    enum CodingKeys: String, CodingKey {
        case broken
        case aMs = "a_ms"
        case aPrice = "a_price"
        case bMs = "b_ms"
        case bPrice = "b_price"
    }

    func level(atMs timestampMs: Double) -> Double? {
        let span = bMs - aMs
        guard span > 0 else { return nil }
        let val = bPrice + (bPrice - aPrice) * (timestampMs - bMs) / span
        return (val.isFinite && val > 0) ? val : nil
    }
}

struct WatchlistScreenerMondayTouch: Codable, Equatable {
    let side: String // "u" | "l"
    let timeMs: Double
    let r1: Int // 1 reclaimed | -1 not_reclaimed | 0 pending/unavailable
    let r4: Int
    let r12: Int

    enum CodingKeys: String, CodingKey {
        case r1, r4, r12
        case side = "s"
        case timeMs = "t"
    }

    var isUpper: Bool { side == "u" }

    func reclaimCode(for tf: WatchlistCloudTimeframe) -> Int {
        switch tf {
        case .h12: return r12
        case .h4: return r4
        case .h1: return r1
        }
    }
}

struct WatchlistScreenerPlaybookV3: Codable, Equatable {
    let kind: String      // "M1-A" | "M1-B" | "M1-C" | "M1-D" | "M4-A" | "M2-A" | "M2-D"
    let side: String      // "long" | "short"
    let stage: String     // "watching" | "msb_wait" | "triggered"
    let score: Int
    let timeframe: String
    let zoneLow: Double?
    let zoneHigh: Double?
    let msbPrice: Double?
    let hasTL4H: Int?
    let btcAligned: Int?
    let resonance: Int?

    init(
        kind: String,
        side: String,
        stage: String,
        score: Int,
        timeframe: String,
        zoneLow: Double? = nil,
        zoneHigh: Double? = nil,
        msbPrice: Double? = nil,
        hasTL4H: Int? = nil,
        btcAligned: Int? = nil,
        resonance: Int? = nil
    ) {
        self.kind = kind
        self.side = side
        self.stage = stage
        self.score = score
        self.timeframe = timeframe
        self.zoneLow = zoneLow
        self.zoneHigh = zoneHigh
        self.msbPrice = msbPrice
        self.hasTL4H = hasTL4H
        self.btcAligned = btcAligned
        self.resonance = resonance
    }

    var isLong: Bool { side == "long" }
    var isTL4HConfluence: Bool { (hasTL4H ?? 0) > 0 }
    var isBTCAligned: Bool { (btcAligned ?? 0) > 0 }

    enum CodingKeys: String, CodingKey {
        case kind = "k"
        case side = "s"
        case stage = "st"
        case score = "sc"
        case timeframe = "tf"
        case zoneLow = "zl"
        case zoneHigh = "zh"
        case msbPrice = "msb"
        case hasTL4H = "tl"
        case btcAligned = "btc"
        case resonance = "res"
    }
}

struct WatchlistScreenerEntry: Codable, Equatable {
    let cat: String // "1" crypto | "3" stock/pre_market | "4" commodity
    let rule: String?
    let c12: Int // 1 bull | -1 bear | 0 unready
    let c4: Int
    let c1: Int
    let tl: WatchlistScreenerTrendline?
    let mr: [WatchlistScreenerMondayTouch]?
    let pv3: WatchlistScreenerPlaybookV3?

    var isStock: Bool { cat == "3" }
    var isCrypto: Bool { cat == "1" }

    func cloudDirection(for tf: WatchlistCloudTimeframe) -> Int {
        switch tf {
        case .h12: return c12
        case .h4: return c4
        case .h1: return c1
        }
    }
}

struct WatchlistScreenerCoverage: Codable, Equatable {
    let symbols: Int
    let cloud12h: Int?
    let cloud4h: Int?
    let cloud1h: Int?
    let trendlinesActive: Int?
    let mondayTouches: Int?
    let playbookV3: Int?

    enum CodingKeys: String, CodingKey {
        case symbols
        case cloud12h = "cloud_12h"
        case cloud4h = "cloud_4h"
        case cloud1h = "cloud_1h"
        case trendlinesActive = "trendlines_active"
        case mondayTouches = "monday_touches"
        case playbookV3 = "playbook_v3"
    }
}

struct WatchlistScreenerPayload: Codable, Equatable {
    let schema: String?
    let nowMs: Double
    let days: Int?
    let coverage: WatchlistScreenerCoverage?
    let items: [String: WatchlistScreenerEntry]

    enum CodingKeys: String, CodingKey {
        case schema, days, coverage, items
        case nowMs = "now_ms"
    }
}

struct UpdateAlertRuleBody: Encodable {
    let enabled: Bool?
    let params: AlertRuleParams?
}

struct CreateCustomConditionBody: Encodable {
    let kind: String
    let target_scope: String
    let symbol: String
    let timeframes: [String]
    let signals: [String]?
    let boundary: String
    let direction: String
    let min_turnover_musd: Double
    let note: String
}

struct UpdateCustomConditionBody: Encodable {
    let enabled: Bool?
    let timeframes: [String]?
    let signals: [String]?
    let boundary: String?
    let direction: String?
    let min_turnover_musd: Double?
    let note: String?
}

struct SyncWatchlistBody: Encodable {
    let symbols: [String]
}

struct SyncWatchlistResponse: Decodable {
    let syncedCount: Int?
    enum CodingKeys: String, CodingKey {
        case syncedCount = "synced_count"
    }
}

// MARK: - Full History Offline Store (/api/full-history/*)

struct FullHistorySymbolStatus: Codable, Identifiable, Equatable {
    let symbol: String
    let status: String // "not_downloaded" | "queued" | "syncing" | "ready"
    let source: String?
    let progressPct: Double
    let earliestMs: Double?
    let latestMs: Double?
    let total5mBars: Int?

    var id: String { symbol }
    var isReady: Bool { status == "ready" }
    var isSyncing: Bool { status == "syncing" || status == "queued" }

    enum CodingKeys: String, CodingKey {
        case symbol, status, source
        case progressPct = "progress_pct"
        case earliestMs = "earliest_ms"
        case latestMs = "latest_ms"
        case total5mBars = "total_5m_bars"
    }
}

struct FullHistoryStatusPayload: Codable {
    let nowMs: Double?
    let readyCount: Int?
    let totalCount: Int?
    let selected: FullHistorySymbolStatus?
    let items: [FullHistorySymbolStatus]

    enum CodingKeys: String, CodingKey {
        case selected, items
        case nowMs = "now_ms"
        case readyCount = "ready_count"
        case totalCount = "total_count"
    }
}

struct FullHistoryEarliestPayload: Codable {
    let symbol: String
    let period: String
    let earliestMs: Double

    enum CodingKeys: String, CodingKey {
        case symbol, period
        case earliestMs = "earliest_ms"
    }
}

struct FullHistoryCandlesPayload: Codable {
    let symbol: String
    let period: String
    let source: String
    let candles: [Candle]
    let earliestMs: Double?
    let newestMs: Double?
    let backwardsComplete: Bool?
    let hasMoreOlder: Bool?

    enum CodingKeys: String, CodingKey {
        case symbol, period, source, candles
        case earliestMs = "earliest_ms"
        case newestMs = "newest_ms"
        case backwardsComplete = "backwards_complete"
        case hasMoreOlder = "has_more_older"
    }
}

struct RequestFullHistoryBody: Encodable {
    let symbol: String
}

// MARK: - OKX Public SWAP Tickers (Volume Ranking)

struct OkxTickerRow: Decodable {
    let instId: String
    let last: String?
    let open24h: String?
    let volCcy24h: String?
    let ts: String?
}

struct OkxTickersEnvelope: Decodable {
    let data: [OkxTickerRow]
}

struct OkxSwapTickerInfo: Equatable {
    let symbol: String
    let last: Double
    let turnover24hUsdt: Double
    let change24hPct: Double?
}

// MARK: - Formatting

enum PriceFormatter {
    private static let grouped1: NumberFormatter = {
        let f = NumberFormatter()
        f.numberStyle = .decimal
        f.groupingSeparator = ","
        f.minimumFractionDigits = 1
        f.maximumFractionDigits = 1
        return f
    }()

    private static let grouped2: NumberFormatter = {
        let f = NumberFormatter()
        f.numberStyle = .decimal
        f.groupingSeparator = ","
        f.minimumFractionDigits = 2
        f.maximumFractionDigits = 2
        return f
    }()

    /// Compact single-line TradingView price formatter with thousands separators (e.g. `61,353.5`, `1,722.43`, `0.00516`).
    static func format(_ value: Double?) -> String {
        guard let value, value.isFinite else { return "—" }
        let absVal = abs(value)
        if absVal >= 10_000 {
            return grouped1.string(from: NSNumber(value: value)) ?? String(format: "%.1f", value)
        }
        if absVal >= 100 {
            return grouped2.string(from: NSNumber(value: value)) ?? String(format: "%.2f", value)
        }
        if absVal >= 10 { return String(format: "%.3f", value) }
        if absVal >= 1 { return String(format: "%.4f", value) }
        if absVal >= 0.01 { return String(format: "%.5f", value) }
        if absVal >= 0.0001 { return String(format: "%.6f", value) }
        if absVal >= 0.000001 { return String(format: "%.7f", value) }
        if absVal == 0 { return "0" }
        return String(format: "%.2e", value)
    }

    static func shortSymbol(_ swapSymbol: String) -> String {
        swapSymbol.replacingOccurrences(of: "-USDT-SWAP", with: "")
    }

    static func tabSymbol(_ swapSymbol: String) -> String {
        shortSymbol(swapSymbol) + "USDT.P"
    }

    /// TradingView-style digit-diff split: keeps unchanged leading characters neutral and
    /// highlights only the changed trailing digits in bull/bear color.
    static func diffSplit(previous: String?, current: String) -> (prefix: String, changed: String) {
        guard let previous, !previous.isEmpty, !current.isEmpty, previous != current else {
            return (current, "")
        }
        let prevChars = Array(previous)
        let curChars = Array(current)
        // If total formatted length changed (e.g. crossed a magnitude boundary), highlight the full price
        if prevChars.count != curChars.count {
            return ("", current)
        }
        var idx = 0
        while idx < curChars.count && prevChars[idx] == curChars[idx] {
            idx += 1
        }
        if idx >= curChars.count {
            return (current, "")
        }
        return (String(curChars[..<idx]), String(curChars[idx...]))
    }

    private static let clockShort: DateFormatter = {
        let f = DateFormatter()
        f.timeZone = TimeZone(identifier: "Asia/Shanghai")
        f.locale = Locale(identifier: "zh_CN")
        f.dateFormat = "MM/dd HH:mm"
        return f
    }()

    private static let clockFull: DateFormatter = {
        let f = DateFormatter()
        f.timeZone = TimeZone(identifier: "Asia/Shanghai")
        f.locale = Locale(identifier: "zh_CN")
        f.dateFormat = "yyyy-MM-dd HH:mm"
        return f
    }()

    private static let clockTimeOnly: DateFormatter = {
        let f = DateFormatter()
        f.timeZone = TimeZone(identifier: "Asia/Shanghai")
        f.locale = Locale(identifier: "zh_CN")
        f.dateFormat = "HH:mm:ss"
        return f
    }()

    private static let clockHourMin: DateFormatter = {
        let f = DateFormatter()
        f.timeZone = TimeZone(identifier: "Asia/Shanghai")
        f.locale = Locale(identifier: "zh_CN")
        f.dateFormat = "HH:mm"
        return f
    }()

    private static let clockMonthDay: DateFormatter = {
        let f = DateFormatter()
        f.timeZone = TimeZone(identifier: "Asia/Shanghai")
        f.locale = Locale(identifier: "zh_CN")
        f.dateFormat = "MM/dd"
        return f
    }()

    private static let shanghaiCalendar: Calendar = {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = TimeZone(identifier: "Asia/Shanghai") ?? .current
        return cal
    }()

    static func shanghaiShort(epochSeconds: Double) -> String {
        guard epochSeconds.isFinite, epochSeconds > 0 else { return "—" }
        return clockShort.string(from: Date(timeIntervalSince1970: epochSeconds))
    }

    static func shanghaiShort(ms: Double?) -> String {
        guard let ms, ms.isFinite, ms > 0 else { return "—" }
        return clockShort.string(from: Date(timeIntervalSince1970: ms / 1000.0))
    }

    static func shanghaiFull(epochSeconds: Double) -> String {
        guard epochSeconds.isFinite, epochSeconds > 0 else { return "—" }
        return clockFull.string(from: Date(timeIntervalSince1970: epochSeconds))
    }

    private static let weekdayLabels = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"]

    private static let clockDateOnly: DateFormatter = {
        let f = DateFormatter()
        f.timeZone = TimeZone(identifier: "Asia/Shanghai")
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        return f
    }()

    private static let clockFullIntraday: DateFormatter = {
        let f = DateFormatter()
        f.timeZone = TimeZone(identifier: "Asia/Shanghai")
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd HH:mm"
        return f
    }()

    /// 1:1 TradingView bottom time-axis hover badge: e.g. `周五 2026-07-03` on 1D or `周日 2026-11-22 20:00` intraday.
    static func shanghaiWeekdayBadge(epochSeconds: Double, period: CandlePeriod) -> String {
        guard epochSeconds.isFinite, epochSeconds > 0 else { return "—" }
        let d = Date(timeIntervalSince1970: epochSeconds)
        let wd = shanghaiCalendar.component(.weekday, from: d)
        let wdStr = weekdayLabels[max(0, min(6, wd - 1))]
        if period.seconds >= 86_400 {
            return "\(wdStr) \(clockDateOnly.string(from: d))"
        }
        return "\(wdStr) \(clockFullIntraday.string(from: d))"
    }

    static func shanghaiClockNow() -> String {
        clockTimeOnly.string(from: Date())
    }

    /// TradingView-style smart adaptive time-axis label: emphasizes year/month/day transitions cleanly.
    static func shanghaiAxisTick(
        epochSeconds: Double,
        previousEpoch: Double?,
        visibleSpanSeconds: Double
    ) -> (text: String, isMajor: Bool) {
        guard epochSeconds.isFinite, epochSeconds > 0 else { return ("", false) }
        let d = Date(timeIntervalSince1970: epochSeconds)
        let comps = shanghaiCalendar.dateComponents([.year, .month, .day, .hour, .minute], from: d)
        let prevComps = previousEpoch.map {
            shanghaiCalendar.dateComponents([.year, .month, .day], from: Date(timeIntervalSince1970: $0))
        }

        if let p = prevComps, p.year != comps.year, let y = comps.year {
            return ("\(y)", true)
        }
        if let p = prevComps, p.month != comps.month, let m = comps.month {
            return ("\(m)月", true)
        }
        if visibleSpanSeconds > 18 * 86_400 {
            if let day = comps.day {
                return (prevComps == nil ? clockMonthDay.string(from: d) : "\(day)", false)
            }
        }
        if let p = prevComps, p.day != comps.day {
            return (clockMonthDay.string(from: d), true)
        }
        // Within the same day, always show HH:mm instead of repeating MM/dd across adjacent ticks!
        return (clockHourMin.string(from: d), false)
    }

    static func formatTurnover(_ usdt: Double) -> String {
        guard usdt.isFinite, usdt > 0 else { return "" }
        if usdt >= 1e8 {
            return String(format: "%.1f亿", usdt / 1e8)
        }
        if usdt >= 1e4 {
            return String(format: "%.0f万", usdt / 1e4)
        }
        return String(format: "%.0f", usdt)
    }

    static func formatDuration(_ seconds: Double) -> String {
        let s = max(0, Int(round(abs(seconds))))
        let days = s / 86_400
        let hours = (s % 86_400) / 3600
        let mins = (s % 3600) / 60
        if days > 0 {
            return hours > 0 ? "\(days)天\(hours)时" : "\(days)天"
        }
        if hours > 0 {
            return mins > 0 ? "\(hours)时\(mins)分" : "\(hours)小时"
        }
        return "\(max(1, mins))分"
    }
}

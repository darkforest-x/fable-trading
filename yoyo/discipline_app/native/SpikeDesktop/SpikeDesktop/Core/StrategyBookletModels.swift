import Foundation

struct StrategyTrackInfo: Identifiable, Hashable {
    let key: String
    let label: String
    let group: String

    var id: String { key }

    static let allTracks: [StrategyTrackInfo] = [
        StrategyTrackInfo(key: "spike", label: "spike · 插针高胜率", group: "常规"),
        StrategyTrackInfo(key: "live-tl4h-combo", label: "live-tl4h-combo · 4H趋势线组合", group: "前向"),
        StrategyTrackInfo(key: "live-tl4h-l3", label: "live-tl4h-l3 · 4H趋势线纯多", group: "前向"),
        StrategyTrackInfo(key: "live-tl4h-b3", label: "live-tl4h-b3 · 4H趋势线三步共振", group: "前向"),
        StrategyTrackInfo(key: "live-allin3", label: "live-allin3 · 触价前", group: "前向"),
        StrategyTrackInfo(key: "live-wick6x3", label: "live-wick6x3 · 6份3x", group: "前向"),
        StrategyTrackInfo(key: "live-wick3x3", label: "live-wick3x3 · 3份3x", group: "前向"),
        StrategyTrackInfo(key: "live-wick6x3hi", label: "live-wick6x3hi · 高分1.5x", group: "观察"),
        StrategyTrackInfo(key: "live-wick3x3far", label: "live-wick3x3far · 远距", group: "观察"),
        StrategyTrackInfo(key: "live-wick6x3mid", label: "live-wick6x3mid · 浅穿中点", group: "观察"),
        StrategyTrackInfo(key: "live-breadth", label: "live-breadth · 下轨宽度", group: "前向"),
        StrategyTrackInfo(key: "live-cloud-v17", label: "live-cloud-v17 · 12H云带", group: "前向"),
        StrategyTrackInfo(key: "m1-tl4h-btcred", label: "m1-tl4h-btcred · M1-D 4H线+BTC红云", group: "M1研究"),
        StrategyTrackInfo(key: "m1-prefvg-b514", label: "m1-prefvg-b514 · M1 扫前FVG+5-14共振", group: "M1研究"),
        StrategyTrackInfo(key: "m1-top20-maker", label: "m1-top20-maker · M1 Top20主流限价", group: "M1研究"),
        StrategyTrackInfo(key: "allin3", label: "allin3 · 满仓", group: "历史"),
        StrategyTrackInfo(key: "v3", label: "v3 · 经典", group: "历史"),
        StrategyTrackInfo(key: "v3add", label: "v3add · 加仓", group: "历史"),
        StrategyTrackInfo(key: "v3add20", label: "v3add20 · 加仓20", group: "历史"),
        StrategyTrackInfo(key: "v3lock", label: "v3lock · 利润锁", group: "历史"),
        StrategyTrackInfo(key: "60", label: "60m 确认", group: "历史"),
        StrategyTrackInfo(key: "5", label: "5m 确认", group: "历史"),
    ]

    /// Merges known ordered tracks with any newly added backend track keys so new strategies never go missing.
    static func mergedTracks(extraKeys: [String]) -> [StrategyTrackInfo] {
        var list = allTracks
        let existing = Set(list.map(\.key))
        for k in extraKeys.sorted() where !existing.contains(k) {
            let group = k.hasPrefix("live-") ? "前向" : "新增"
            list.insert(StrategyTrackInfo(key: k, label: k, group: group), at: min(1, list.count))
        }
        return list
    }

    static func defaultReplayPeriod(for track: String) -> CandlePeriod {
        if track == "live-cloud-v17" { return .h12 }
        if track.hasPrefix("live-tl4h-") || track.hasPrefix("m1-") { return .h1 }
        return .m15
    }

    static func allowedReplayPeriods(for track: String, isPaper: Bool = false) -> [CandlePeriod] {
        if isPaper {
            return [.m1, .m3, .m5, .m15, .h1, .h4, .h12]
        }
        if track == "live-cloud-v17" { return [.h1, .h4, .h12] }
        if track.hasPrefix("live-tl4h-") || track.hasPrefix("m1-") { return [.m5, .m15, .m30, .h1, .h4, .h12] }
        return [.m1, .m3, .m5, .m15, .h1, .h4]
    }
}

enum BacktestOriginFilter: String, CaseIterable, Identifiable {
    case all = ""
    case paper = "paper"
    case backtest = "backtest"

    var id: String { rawValue }
    var label: String {
        switch self {
        case .all: return "全部"
        case .paper: return "模拟"
        case .backtest: return "回测"
        }
    }
}

// MARK: - /static/strategy-booklet/research.json

enum JSONCellValue: Decodable, Equatable {
    case string(String)
    case number(Double)
    case bool(Bool)
    case null

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null; return }
        if let b = try? c.decode(Bool.self) { self = .bool(b); return }
        if let d = try? c.decode(Double.self) { self = .number(d); return }
        if let s = try? c.decode(String.self) { self = .string(s); return }
        self = .null
    }

    var displayText: String {
        switch self {
        case .string(let s): return s
        case .number(let d):
            if abs(d - d.rounded()) < 1e-6 && abs(d) < 1e9 { return String(Int(d.rounded())) }
            return String(format: "%.2f", d)
        case .bool(let b): return b ? "是" : "否"
        case .null: return "—"
        }
    }
}

struct ResearchAccountBooklet: Decodable, Equatable {
    let status: String?
    let note: String?
    let headers: [String]?
    let rows: [[JSONCellValue]]?
    let capitalHeaders: [String]?
    let capitalRows: [[JSONCellValue]]?

    enum CodingKeys: String, CodingKey {
        case status, note, headers, rows
        case capitalHeaders = "capital_headers"
        case capitalRows = "capital_rows"
    }
}

struct ResearchBookletPayload: Decodable {
    let reviewedOn: String?
    let methodology: String?
    let accounts: [String: ResearchAccountBooklet]

    enum CodingKeys: String, CodingKey {
        case methodology, accounts
        case reviewedOn = "reviewed_on"
    }
}

// MARK: - /static/strategy-booklet/<track>-history.json

struct BookletEquityPoint: Identifiable, Equatable {
    let timeMs: Double
    let equity: Double
    let drawdownPct: Double
    let returnPct: Double

    var id: Double { timeMs }
}

struct BookletYearReturn: Identifiable, Equatable {
    let year: String
    let returnPct: Double
    var id: String { year }
}

struct BookletSummary: Decodable, Equatable {
    let start: Double?
    let end: Double?
    let pnl: Double?
    let returnPct: Double?
    let maxDrawdownPct: Double?
    let winPct: Double?
    let trades: Double?
    let profitFactor: Double?
    let avgWin: Double?
    let avgLoss: Double?

    enum CodingKeys: String, CodingKey {
        case start, end, pnl, trades
        case returnPct = "return_pct"
        case maxDrawdownPct = "max_drawdown_pct"
        case winPct = "win_pct"
        case profitFactor = "profit_factor"
        case avgWin = "avg_win"
        case avgLoss = "avg_loss"
    }
}

struct BookletHistoryPayload: Decodable {
    let metaNote: String?
    let summary: BookletSummary?
    let points: [BookletEquityPoint]
    let yearly: [BookletYearReturn]

    enum CodingKeys: String, CodingKey {
        case meta, summary, points, yearly
    }

    private struct MetaBox: Decodable {
        let note: String?
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        metaNote = (try? c.decodeIfPresent(MetaBox.self, forKey: .meta))?.note
        summary = try? c.decodeIfPresent(BookletSummary.self, forKey: .summary)

        var pts: [BookletEquityPoint] = []
        if let rawPts = try? c.decodeIfPresent([[Double]].self, forKey: .points) {
            for arr in rawPts where arr.count >= 4 {
                pts.append(BookletEquityPoint(timeMs: arr[0], equity: arr[1], drawdownPct: arr[2], returnPct: arr[3]))
            }
        }
        points = pts

        var yrs: [BookletYearReturn] = []
        if let rawYrs = try? c.decodeIfPresent([[JSONCellValue]].self, forKey: .yearly) {
            for pair in rawYrs where pair.count >= 2 {
                let yr = pair[0].displayText
                let val: Double
                if case .number(let d) = pair[1] { val = d } else { val = 0 }
                yrs.append(BookletYearReturn(year: yr, returnPct: val))
            }
        }
        yearly = yrs
    }
}

// MARK: - /api/strategy-backtest & /api/strategy-backtest/candles

struct BacktestEntryRules: Codable, Equatable {
    let status: String?
    let score: Double?
    let minimum: Double?
    let kind: String?
}

struct BacktestExitLeg: Codable, Equatable {
    let timeMs: Double?
    let startMs: Double?
    let endMs: Double?
    let price: Double?
    let action: String?
    let label: String?

    enum CodingKeys: String, CodingKey {
        case price, action, label
        case timeMs = "time_ms"
        case startMs = "start_ms"
        case endMs = "end_ms"
    }
}

struct BacktestFills: Codable, Equatable {
    let entryPrice: Double?
    let exitPrice: Double?
    let stopPrice: Double?
    let targetPrice: Double?
    let entryStartMs: Double?
    let entryEndMs: Double?
    let exitStartMs: Double?
    let exitEndMs: Double?
    let scoreCloseMs: Double?
    let exitKind: String?
    let exitLegs: [BacktestExitLeg]?

    init(
        entryPrice: Double? = nil,
        exitPrice: Double? = nil,
        stopPrice: Double? = nil,
        targetPrice: Double? = nil,
        entryStartMs: Double? = nil,
        entryEndMs: Double? = nil,
        exitStartMs: Double? = nil,
        exitEndMs: Double? = nil,
        scoreCloseMs: Double? = nil,
        exitKind: String? = nil,
        exitLegs: [BacktestExitLeg]? = nil
    ) {
        self.entryPrice = entryPrice
        self.exitPrice = exitPrice
        self.stopPrice = stopPrice
        self.targetPrice = targetPrice
        self.entryStartMs = entryStartMs
        self.entryEndMs = entryEndMs
        self.exitStartMs = exitStartMs
        self.exitEndMs = exitEndMs
        self.scoreCloseMs = scoreCloseMs
        self.exitKind = exitKind
        self.exitLegs = exitLegs
    }

    enum CodingKeys: String, CodingKey {
        case entryPrice = "entry_price"
        case exitPrice = "exit_price"
        case stopPrice = "stop_price"
        case targetPrice = "target_price"
        case entryStartMs = "entry_start_ms"
        case entryEndMs = "entry_end_ms"
        case exitStartMs = "exit_start_ms"
        case exitEndMs = "exit_end_ms"
        case scoreCloseMs = "score_close_ms"
        case exitKind = "exit_kind"
        case exitLegs = "exit_legs"
    }
}

struct BacktestPaperSummary: Codable, Equatable {
    let count: Int
    let openCount: Int
    let closedCount: Int
    let closedPnl: Double?

    enum CodingKeys: String, CodingKey {
        case count
        case openCount = "open_count"
        case closedCount = "closed_count"
        case closedPnl = "closed_pnl"
    }
}

struct BacktestTradeRow: Codable, Identifiable, Equatable {
    static let paperIdBase = 1_000_000_000

    let id: Int
    let symbol: String
    let side: Int
    let entryMs: Double
    let exitMs: Double
    let entryStartMs: Double?
    let pnl: Double?
    let returnPct: Double?
    let event: String?
    let origin: String?
    let status: String?
    let source: String?
    let swapSymbolField: String?
    let entryRules: BacktestEntryRules?
    let fills: BacktestFills?

    init(
        id: Int,
        symbol: String,
        side: Int,
        entryMs: Double,
        exitMs: Double,
        entryStartMs: Double? = nil,
        pnl: Double? = nil,
        returnPct: Double? = nil,
        event: String? = nil,
        origin: String? = nil,
        status: String? = nil,
        source: String? = nil,
        swapSymbolField: String? = nil,
        entryRules: BacktestEntryRules? = nil,
        fills: BacktestFills? = nil
    ) {
        self.id = id
        self.symbol = symbol
        self.side = side
        self.entryMs = entryMs
        self.exitMs = exitMs
        self.entryStartMs = entryStartMs
        self.pnl = pnl
        self.returnPct = returnPct
        self.event = event
        self.origin = origin
        self.status = status
        self.source = source
        self.swapSymbolField = swapSymbolField
        self.entryRules = entryRules
        self.fills = fills
    }

    enum CodingKeys: String, CodingKey {
        case id, symbol, side, pnl, event, origin, status, source, fills
        case entryMs = "entry_ms"
        case exitMs = "exit_ms"
        case entryStartMs = "entry_start_ms"
        case returnPct = "return_pct"
        case swapSymbolField = "swap_symbol"
        case entryRules = "entry_rules"
    }

    var isPaper: Bool { origin == "paper" || id >= Self.paperIdBase }
    var isOpenPaper: Bool { isPaper && status == "open" }

    var swapSymbol: String {
        if let explicit = swapSymbolField, !explicit.isEmpty { return explicit }
        return symbol.hasSuffix("-USDT-SWAP") ? symbol : symbol.replacingOccurrences(of: "USDT", with: "") + "-USDT-SWAP"
    }
}

struct StrategyBacktestPage: Codable {
    let track: String
    let total: Int
    let offset: Int
    let hasMore: Bool
    let rows: [BacktestTradeRow]
    let paperSummary: BacktestPaperSummary?

    init(
        track: String,
        total: Int,
        offset: Int,
        hasMore: Bool,
        rows: [BacktestTradeRow],
        paperSummary: BacktestPaperSummary? = nil
    ) {
        self.track = track
        self.total = total
        self.offset = offset
        self.hasMore = hasMore
        self.rows = rows
        self.paperSummary = paperSummary
    }

    enum CodingKeys: String, CodingKey {
        case track, total, offset, rows
        case hasMore = "has_more"
        case paperSummary = "paper_summary"
    }
}

struct BacktestTrendlineOverlay: Codable, Equatable {
    let aMs: Double
    let aPrice: Double
    let bMs: Double
    let bPrice: Double
    let stopPrice: Double?
    let targetPrice: Double?
    let side: Int?
    let tag: String?
    let entryMs: Double?
    let exitMs: Double?
    let endMs: Double?

    enum CodingKeys: String, CodingKey {
        case side, tag
        case aMs = "a_ms"
        case aPrice = "a_price"
        case bMs = "b_ms"
        case bPrice = "b_price"
        case stopPrice = "stop_price"
        case targetPrice = "target_price"
        case entryMs = "entry_ms"
        case exitMs = "exit_ms"
        case endMs = "end_ms"
    }

    var asTrendlineSegment: TrendlineSegment {
        TrendlineSegment(
            aMs: aMs, aPrice: aPrice, bMs: bMs, bPrice: bPrice,
            eventCandleMs: entryMs, eventKind: tag
        )
    }
}

struct StrategyBacktestCandlesPayload: Codable {
    let track: String
    let tradeId: Int
    let symbol: String
    let source: String?
    let bar: String
    let candles: [Candle]
    let weeklyRanges: [MondayLevelsPayload]?
    let trendline: BacktestTrendlineOverlay?
    let backtestTrade: BacktestTradeRow
    let note: String?

    enum CodingKeys: String, CodingKey {
        case track, symbol, source, bar, candles, trendline, note
        case tradeId = "trade_id"
        case weeklyRanges = "weekly_ranges"
        case backtestTrade = "backtestTrade"
    }

    func replacingCandles(_ nextCandles: [Candle], bar nextBar: String, source nextSource: String? = nil) -> StrategyBacktestCandlesPayload {
        StrategyBacktestCandlesPayload(
            track: track,
            tradeId: tradeId,
            symbol: symbol,
            source: nextSource ?? source,
            bar: nextBar,
            candles: nextCandles,
            weeklyRanges: weeklyRanges,
            trendline: trendline,
            backtestTrade: backtestTrade,
            note: note
        )
    }
}

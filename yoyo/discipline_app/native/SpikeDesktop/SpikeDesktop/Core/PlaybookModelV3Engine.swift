import Foundation
import SwiftUI

// MARK: - SPIKE Playbook Native Model Annotation Engine V3.0 (Independent Versioned Engine)
// Empirically calibrated by 6-year 632-coin NautilusTrader backtests:
//   - exp-playbook-m1-swing-msb-sd-20261206-v1 (Causal 2/2 Swing Pivot MSB + Outer Supply/Demand + Pre-Sweep FVG + 4H TL)
//   - exp-playbook-m1-retest-refinement-20261206-v2 (R15m_deep_reject_12h: >=30% outer depth + 15m body reclaim within 12h)
// Completely isolated from V1.0 and V2.0 (`PlaybookModelEngine.swift` remains untouched).

enum PlaybookV3RangeScope: String, Codable, Equatable {
    case weeklyMonday = "Mon"
    case monthlyFirstWeek = "MoW1"
    case structure = "Structure"

    var title: String {
        switch self {
        case .weeklyMonday: return "周一区间"
        case .monthlyFirstWeek: return "月首周区间"
        case .structure: return "结构区间"
        }
    }

    func usesQuarterHourRetests(_ period: CandlePeriod) -> Bool {
        self == .weeklyMonday || (self == .structure && period.seconds >= 900 && period.seconds <= 14400)
    }

    var highTag: String {
        self == .structure ? "结构高点" : (self == .weeklyMonday ? "MonH" : "MoH")
    }

    var lowTag: String {
        self == .structure ? "结构低点" : (self == .weeklyMonday ? "MonL" : "MoL")
    }
}

struct PlaybookV3MotherRange: Codable, Equatable {
    let key: String
    let scope: PlaybookV3RangeScope
    let startTime: Double
    let readyTime: Double
    var expiresTime: Double
    // Set only by V4 for the one post-break sweep. The original window stays closed.
    var recoverySweepTime: Double? = nil
    let high: Double
    let low: Double
    let upper1618: Double
    let lower1618: Double

    var span: Double { high - low }
    var mid: Double { (high + low) * 0.5 }
    var upper113: Double { low + 1.13 * span }
    var lower113: Double { high - 1.13 * span }

    init(structure: StructureRange) {
        key = structure.id
        scope = .structure
        startTime = min(structure.highTime, structure.lowTime)
        readyTime = structure.readyTime
        expiresTime = .infinity
        high = structure.high
        low = structure.low
        upper1618 = structure.upper
        lower1618 = structure.lower
    }

    init(from wk: V19WeekRange) {
        self.key = wk.weekKey
        self.scope = .weeklyMonday
        self.startTime = wk.startTime
        self.readyTime = wk.readyTime
        self.expiresTime = wk.expiresTime
        self.high = wk.high
        self.low = wk.low
        self.upper1618 = wk.upper1618
        self.lower1618 = wk.lower1618
    }

    init(from mo: MonthFirstWeekRange) {
        self.key = mo.month
        self.scope = .monthlyFirstWeek
        self.startTime = mo.startMs / 1000.0
        self.readyTime = mo.readyMs / 1000.0
        self.expiresTime = mo.expiresMs / 1000.0
        self.high = mo.high
        self.low = mo.low
        self.upper1618 = mo.upper
        self.lower1618 = mo.lower
    }
}

struct PlaybookV3QualityScore: Codable, Equatable {
    let score: Int        // 0...100
    let grade: String     // "S" | "A" | "B" | "C"
    let reasons: [String]

    var shortBadge: String { "\(grade)·\(score)" }
    var fullBadge: String { "\(grade) \(score)" }
}

struct PlaybookV3Annotation: Codable, Equatable, Identifiable {
    let rangeKey: String
    let rangeScope: PlaybookV3RangeScope
    let isLiveRange: Bool
    let kind: PlaybookModelKind
    let isLong: Bool
    let stage: PlaybookLiveStage
    let badgeText: String
    let movePct: Double

    // Key pivot 1: sweep extreme / trendline break / flush low / cloud anchor
    let originTime: Double
    let originPrice: Double
    let originLabel: String

    // Key pivot 2: Causal 2/2 Swing Pivot MSB (or Micro-MSB / Cloud / Bound break)
    let msbStartTime: Double?
    let msbEndTime: Double?
    let msbPrice: Double?
    let msbLabel: String?
    let msbDashed: Bool
    let msbSource: String // "swing22" | "fallback6" | "trendline" | "cloud" | "smt"

    // Key pivot 3: Strictly outer Supply / Demand zone ([MonH or +1.618, sweepHigh] or [sweepLow, MonL or -1.618])
    let zoneStartTime: Double?
    let zoneEndTime: Double?
    let zoneLow: Double?
    let zoneHigh: Double?
    let zoneLabel: String?
    let isDemandZone: Bool

    // V3.0 empirical additions: 30% deep retest trigger line + 12h expiry + 15m rejection confirmation
    let deepRetestPrice: Double?
    let msbConfirmedTime: Double?
    let retestExpiryTime: Double?
    let retestExpiredOrInvalidated: Bool
    let retestStatusNote: String?
    let isDeepRejectConfirmed: Bool

    // Empirical factor badges & transparent multi-factor score (strictly causal)
    let hasPreSweepFVG: Bool
    var fvgStartTime: Double? = nil
    var fvgEndTime: Double? = nil
    var fvgLow: Double? = nil
    var fvgHigh: Double? = nil
    var fvgIsBullish: Bool = false
    let has4HTrendlineConfluence: Bool
    let isTop20Major: Bool
    let factorTags: [String]
    var qualityScore: PlaybookV3QualityScore? = nil

    // Entry (15m deep/edge rejection close + pullback wick extreme pin / SMT HL / M2 retest) & target
    var retestExtremeTime: Double? = nil
    var retestExtremePrice: Double? = nil
    let entryTime: Double?
    let entryPrice: Double?
    let entryLabel: String?
    let targetTime: Double?
    let targetPrice: Double?
    let targetLabel: String?
    let isProjectedTarget: Bool

    // Mid reference line
    let showMidLine: Bool
    let midStartTime: Double
    let midEndTime: Double
    let midPrice: Double
    var isRecovery: Bool = false

    var id: String {
        "\(rangeScope.rawValue)-\(rangeKey)-\(kind.rawValue)-\(Int64(originTime))"
    }
}

struct PlaybookV3TradePlan: Equatable {
    let isLong: Bool
    let kind: PlaybookModelKind
    let entryTime: Double
    let entryPrice: Double
    let tpPrice: Double
    let tpMidPrice: Double
    let slPrice: Double
    let note: String

    var rrRatio: Double {
        let risk = abs(entryPrice - slPrice)
        let reward = abs(tpPrice - entryPrice)
        guard risk > 1e-12, reward > 0 else { return 0 }
        return reward / risk
    }

    var rrText: String {
        rrRatio > 0 ? String(format: "1:%.1f", min(rrRatio, 99.9)) : "—"
    }
}

struct PlaybookV3HistoryStats: Equatable {
    let windowDays: Int
    let sampleCount: Int
    let hitMidCount: Int
    let hitOppCount: Int
    let stoppedCount: Int
    let avgMovePct: Double

    var hitMidPct: Int { sampleCount > 0 ? Int((Double(hitMidCount) / Double(sampleCount) * 100.0).rounded()) : 0 }
    var hitOppPct: Int { sampleCount > 0 ? Int((Double(hitOppCount) / Double(sampleCount) * 100.0).rounded()) : 0 }
    var summaryText: String {
        "近\(windowDays)天 M1 \(sampleCount)次 · 达Mid \(hitMidPct)% · 达对侧 \(hitOppPct)%"
    }
}

struct PlaybookV3LiveRadar: Equatable {
    let rangeKey: String
    let rangeScope: PlaybookV3RangeScope
    let timeframeLabel: String
    let kind: PlaybookModelKind
    let stage: PlaybookLiveStage
    let badgeText: String
    let headline: String
    let triggerDetail: String
    let riskTargetDetail: String
    let warningNote: String?
    let factorTags: [String]
    var qualityScore: PlaybookV3QualityScore? = nil
    let retestRemainingSec: Double?
    let isLong: Bool?
    var tradePlan: PlaybookV3TradePlan? = nil
}

struct PlaybookModelV3Snapshot: Equatable {
    let fingerprint: String
    let rangeScope: PlaybookV3RangeScope
    let timeframeLabel: String
    let annotations: [PlaybookV3Annotation]
    let liveRadar: PlaybookV3LiveRadar?
    var historyStats: PlaybookV3HistoryStats? = nil

    // Only the extension and its old boundaries are references for the reversal.
    // Keep them separate from the active range, its lifetime and pin selection.
    var recoveryEnds: [String: Double] {
        var result: [String: Double] = [:]
        for ann in annotations where ann.isRecovery {
            result[ann.rangeKey] = ann.isLiveRange ? .infinity : ann.midEndTime
        }
        return result
    }

    static let empty = PlaybookModelV3Snapshot(
        fingerprint: "",
        rangeScope: .weeklyMonday,
        timeframeLabel: "1H",
        annotations: [],
        liveRadar: nil,
        historyStats: nil
    )
}

/// Stage-1 (1H closed bar) causal 2/2 Swing MSB forecast event for V3.0 two-stage desktop alerts.
struct PlaybookV3MSBForecastHit: Equatable {
    let symbol: String
    let weekKey: String
    let kind: PlaybookModelKind      // .m1c or .m1d
    let isLong: Bool
    let confirmBarOpenSec: Double
    let confirmCloseSec: Double
    let confirmClosePrice: Double
    let sweepTimeSec: Double
    let sweepExtreme: Double
    let stopPrice: Double
    let monH: Double
    let monL: Double
    let midPrice: Double
    let oppTarget: Double
    let msbPrice: Double
    let msbSource: String
    let deepRetestPrice: Double
    let retestExpiresSec: Double
    let rangeExpiresSec: Double
    let hasPreSweepFVG: Bool
    let has4HTrendlineConfluence: Bool
    let isTop20Major: Bool
    let factorTags: [String]
}

/// Persisted Stage-1 -> Stage-2 12h watch item tracked every UTC 15m close.
struct PlaybookV3PendingRetest: Codable, Equatable, Identifiable {
    let id: String                   // "\(symbol):\(Int64(confirmBarOpenSec * 1000)):\(kindRaw)"
    let symbol: String
    let weekKey: String
    let kindRaw: String              // "M1-C" or "M1-D"
    let isLong: Bool
    let confirmBarOpenSec: Double
    let confirmCloseSec: Double
    let confirmClosePrice: Double
    let sweepExtreme: Double
    let stopPrice: Double
    let monH: Double
    let monL: Double
    let midPrice: Double
    let oppTarget: Double
    let msbPrice: Double
    let deepRetestPrice: Double
    let retestExpiresSec: Double
    let rangeExpiresSec: Double
    let hasPreSweepFVG: Bool
    let has4HTrendlineConfluence: Bool
    let isTop20Major: Bool
    let factorTags: [String]
    let sameWeekResonanceCount: Int
}

enum PlaybookV3DeepRetestEval: Equatable {
    case waiting(touchedDeep: Bool)
    case invalidated(reason: String)
    case triggered(barOpenSec: Double, barCloseSec: Double, closePrice: Double, extremePrice: Double)
}

enum PlaybookV3ZoneTouchEval: Equatable {
    case waiting
    case invalidated(reason: String)
    case touched(price: Double, isDeep: Bool)
}

enum PlaybookModelV3Engine {
    /// Exact Top 20 liquid USDT perpetual bases verified in `exp-playbook-m1-retest-refinement-20261206-v2`
    /// (0/5/10bp all-stress PASS under 35% 1H MTM drawdown).
    static let top20MajorBases: Set<String> = [
        "BTC", "ETH", "SOL", "BNB", "XRP",
        "DOGE", "ADA", "AVAX", "LINK", "DOT",
        "TRX", "LTC", "SUI", "NEAR", "ATOM",
        "UNI", "AAVE", "ARB", "OP", "BCH",
    ]

    static let top20SwapSymbols: [String] = [
        "BTC-USDT-SWAP", "ETH-USDT-SWAP", "SOL-USDT-SWAP", "BNB-USDT-SWAP", "XRP-USDT-SWAP",
        "DOGE-USDT-SWAP", "ADA-USDT-SWAP", "AVAX-USDT-SWAP", "LINK-USDT-SWAP", "DOT-USDT-SWAP",
        "TRX-USDT-SWAP", "LTC-USDT-SWAP", "SUI-USDT-SWAP", "NEAR-USDT-SWAP", "ATOM-USDT-SWAP",
        "UNI-USDT-SWAP", "AAVE-USDT-SWAP", "ARB-USDT-SWAP", "OP-USDT-SWAP", "BCH-USDT-SWAP",
    ]

    static func normalizedBase(_ symbol: String) -> String {
        let up = symbol.uppercased()
        if let dash = up.firstIndex(of: "-") {
            return String(up[..<dash])
        }
        if up.hasSuffix("USDT") {
            return String(up.dropLast(4))
        }
        return up
    }

    static func isTop20Major(_ symbol: String) -> Bool {
        top20MajorBases.contains(normalizedBase(symbol))
    }

    /// Transparent multi-factor empirical quality score (0–100, S/A/B/C) strictly built from IS/OOS validated factors:
    /// - Base confirmed structure (true 2/2 Swing MSB + outer SD): 45
    /// - Entry quality: >=30% deep rejection (+15) | outer-edge rejection (+8)
    /// - Top 20 liquid major (+15) | Pre-Sweep FVG magnet (+15) | Fast retest <=6h (+10)
    /// - 4H Resistance Trendline confluence (+10) | ±1.618 deep sweep (+5)
    /// - Optional causal same-week resonance: 5..14 moderate (+10) | lone-wolf/overcrowded (-5)
    static func computeQualityScore(
        isTop20: Bool,
        hasPreSweepFVG: Bool,
        has4HTrendline: Bool,
        swept1618: Bool,
        isDeepReject: Bool,
        isEdgeReject: Bool,
        retestDelaySec: Double?,
        sameWeekResonance: Int? = nil
    ) -> PlaybookV3QualityScore {
        var pts = 45
        var reasons: [String] = []
        if isDeepReject {
            pts += 15
            reasons.append("Deep +15")
        } else if isEdgeReject {
            pts += 8
            reasons.append("Retest +8")
        }
        if isTop20 {
            pts += 15
            reasons.append("Top20 +15")
        }
        if hasPreSweepFVG {
            pts += 15
            reasons.append("PreFVG +15")
        }
        if let delay = retestDelaySec, delay >= 0, delay <= 6.0 * 3600.0 {
            pts += 10
            reasons.append("<=6h +10")
        }
        if has4HTrendline {
            pts += 10
            reasons.append("TL4H +10")
        } else if swept1618 {
            pts += 5
            reasons.append("1.618 +5")
        }
        if let res = sameWeekResonance, res > 0 {
            if res >= 5 && res <= 14 {
                pts += 10
                reasons.append("Sync(\(res)) +10")
            } else if res < 5 || res >= 15 {
                pts -= 5
                reasons.append(res < 5 ? "Solo(\(res)) -5" : "Crowd(\(res)) -5")
            }
        }
        let clamped = min(100, max(0, pts))
        let grade: String = {
            if clamped >= 85 { return "S" }
            if clamped >= 70 { return "A" }
            if clamped >= 55 { return "B" }
            return "C"
        }()
        return PlaybookV3QualityScore(score: clamped, grade: grade, reasons: reasons)
    }

    /// Multi-timeframe mother range routing:
    /// - `1m / 3m / 5m / 15m / 30m / 1H / 2H / 4H` -> NY Monday weekly range
    /// - `12H / 1D / 1W` -> NY Month First-Week range
    static func rangeScope(for period: CandlePeriod) -> PlaybookV3RangeScope {
        switch period {
        case .h8, .h12, .d1, .w1:
            return .monthlyFirstWeek
        case .m1, .m3, .m5, .m15, .m30, .h1, .h2, .h4:
            return .weeklyMonday
        }
    }

    // MARK: - Main Unified Strictly-Causal Entry Point (Zero History/Live Jump)

    static func compute(
        symbol: String,
        chartPeriod: CandlePeriod,
        evalCandles: [Candle],
        evalPeriod: CandlePeriod,
        m15Candles: [Candle] = [],
        weeks: [V19WeekRange],
        monthRanges: [MonthFirstWeekRange] = [],
        trendlines: [V19TrendlineRec] = [],
        btcH1Candles: [Candle] = [],
        settings: PlaybookV3Settings = .default,
        isLastEvalBarLive: Bool,
        cutoffTime: Double? = nil
    ) -> PlaybookModelV3Snapshot {
        let scope = rangeScope(for: chartPeriod)
        let sorted = evalCandles.filter { c in
            guard c.isValid else { return false }
            if let cut = cutoffTime, c.time + evalPeriod.seconds > cut + 1.0 { return false }
            return true
        }.sorted { $0.time < $1.time }

        let ranges: [PlaybookV3MotherRange] = {
            switch scope {
            case .structure:
                return [] // Only V4 supplies structure windows.
            case .weeklyMonday:
                return weeks
                    .filter { $0.span > 0 && $0.low > 0 && $0.span / $0.low >= 0.004 }
                    .map { PlaybookV3MotherRange(from: $0) }
                    .sorted { $0.startTime < $1.startTime }
            case .monthlyFirstWeek:
                var list = monthRanges
                    .filter { $0.isValid && ($0.high - $0.low) / $0.low >= 0.005 }
                    .map { PlaybookV3MotherRange(from: $0) }
                    .sorted { $0.startTime < $1.startTime }
                // Extend each month's first-week range smoothly until the NEXT month's first complete week finishes,
                // eliminating the 1–14 day dead gap at the start of every new calendar month!
                for i in list.indices {
                    if i + 1 < list.count {
                        list[i].expiresTime = max(list[i].expiresTime, list[i + 1].readyTime)
                    } else {
                        list[i].expiresTime = max(list[i].expiresTime, list[i].expiresTime + 14.0 * 86_400.0)
                    }
                }
                return list
            }
        }()

        return evaluate(symbol: symbol, chartPeriod: chartPeriod, sorted: sorted, evalPeriod: evalPeriod,
                        m15Candles: m15Candles, scope: scope, ranges: ranges, trendlines: trendlines,
                        btcH1Candles: btcH1Candles, settings: settings, isLastEvalBarLive: isLastEvalBarLive,
                        cutoffTime: cutoffTime)
    }

    /// V3 and V4 share every model, scoring rule, filter and plan. Callers own the anchor clock.
    static func evaluate(
        symbol: String, chartPeriod: CandlePeriod, sorted: [Candle], evalPeriod: CandlePeriod,
        m15Candles: [Candle], scope: PlaybookV3RangeScope, ranges: [PlaybookV3MotherRange],
        trendlines: [V19TrendlineRec], btcH1Candles: [Candle], settings: PlaybookV3Settings,
        isLastEvalBarLive: Bool, cutoffTime: Double?
    ) -> PlaybookModelV3Snapshot {
        guard sorted.count >= 12 else {
            return PlaybookModelV3Snapshot(
                fingerprint: "",
                rangeScope: scope,
                timeframeLabel: evalPeriod.label,
                annotations: [],
                liveRadar: nil
            )
        }

        let closedEndIdx = isLastEvalBarLive ? max(0, sorted.count - 2) : (sorted.count - 1)
        guard closedEndIdx >= 8 else {
            return PlaybookModelV3Snapshot(
                fingerprint: "",
                rangeScope: scope,
                timeframeLabel: evalPeriod.label,
                annotations: [],
                liveRadar: nil
            )
        }
        let lastClosed = sorted[closedEndIdx]
        let lastClosedTime = lastClosed.time
        let lastClosedCloseTime = lastClosedTime + evalPeriod.seconds

        let m15Closed: [Candle] = {
            guard scope.usesQuarterHourRetests(evalPeriod) else { return [] }
            let raw = (evalPeriod == .m15) ? sorted : m15Candles
            return raw.filter { c in
                guard c.isValid else { return false }
                let closeSec = c.time + 900.0
                if let cut = cutoffTime, closeSec > cut + 1.0 { return false }
                return closeSec <= lastClosedCloseTime + 1.0
            }.sorted { $0.time < $1.time }
        }()

        let isBTC = normalizedBase(symbol) == "BTC"
        let isTop20 = isTop20Major(symbol)
        let btcSorted: [Candle] = isBTC ? [] : btcH1Candles.filter { c in
            guard c.isValid else { return false }
            if let cut = cutoffTime, c.time + 3600.0 > cut + 1.0 { return false }
            return true
        }.sorted { $0.time < $1.time }

        let version = scope == .structure ? "v4" : "v3"
        let fp = "\(version)|\(symbol)|\(chartPeriod.rawValue)|\(evalPeriod.rawValue)|\(scope.rawValue)|\(sorted.count)|\(Int64(lastClosedTime))|r\(ranges.count)|\(ranges.last?.key ?? "")|m15:\(m15Closed.count)|tl:\(trendlines.count)|btc:\(btcSorted.count)|\(settings.fingerprint)|\(Int64(cutoffTime ?? 0))"

        guard !ranges.isEmpty else {
            return PlaybookModelV3Snapshot(
                fingerprint: fp,
                rangeScope: scope,
                timeframeLabel: evalPeriod.label,
                annotations: [],
                liveRadar: nil
            )
        }

        let step = evalPeriod.seconds
        let (isSH, isSL) = precomputeCausalSwings22(bars: sorted, periodSeconds: step)
        let (ema20, ema50) = computeEMA20_50(sorted)
        let btcIdxMap = Dictionary(uniqueKeysWithValues: btcSorted.enumerated().map { ($0.element.time, $0.offset) })
        let (btcEma20, btcEma50) = btcSorted.isEmpty ? ([], []) : computeEMA20_50(btcSorted)

        var allAnnotations: [PlaybookV3Annotation] = []
        var liveRadar: PlaybookV3LiveRadar?
        var rangeLookup: [String: PlaybookV3MotherRange] = [:]

        for range in ranges {
            // Skip future ranges not yet formed at lastClosedCloseTime
            if range.readyTime > lastClosedCloseTime + 1.0 {
                continue
            }
            rangeLookup[range.key] = range
            let isLive = lastClosedCloseTime < range.expiresTime - 1.0
            var enabled = settings
            if range.recoverySweepTime != nil {
                for kind in enabled.enabledModelList where kind != .m1c {
                    enabled.setEnabled(kind, false)
                }
            }
            let (anns, radar) = evaluateMotherRangeCausal(
                symbol: symbol,
                range: range,
                bars: sorted,
                closedEndIdx: closedEndIdx,
                period: evalPeriod,
                isSH: isSH,
                isSL: isSL,
                ema20: ema20,
                ema50: ema50,
                m15Closed: m15Closed,
                trendlines: trendlines,
                btcBars: btcSorted,
                btcIdxMap: btcIdxMap,
                btcEma20: btcEma20,
                btcEma50: btcEma50,
                isBTC: isBTC,
                isTop20: isTop20,
                isLiveRange: isLive,
                settings: enabled
            )
            allAnnotations.append(contentsOf: anns)
            if isLive, range.recoverySweepTime == nil || radar?.kind == .m1c {
                liveRadar = radar
            }
        }

        // Compute per-symbol 90-day M1 historical "obedience" stats strictly from completed historical ranges (zero extra IO)
        let historyStats: PlaybookV3HistoryStats? = {
            let m1Kinds: Set<PlaybookModelKind> = [.m1a, .m1b, .m1c, .m1d]
            let cutoff90 = lastClosedTime - 90.0 * 86_400.0
            var sampleCnt = 0
            var midCnt = 0
            var oppCnt = 0
            var stopCnt = 0
            var moveSum = 0.0
            var earliestStart = lastClosedTime
            for ann in allAnnotations where !ann.isLiveRange && m1Kinds.contains(ann.kind) {
                guard ann.entryTime != nil, ann.entryPrice != nil,
                      let rg = rangeLookup[ann.rangeKey],
                      rg.startTime >= cutoff90 else { continue }
                sampleCnt += 1
                moveSum += ann.movePct
                earliestStart = min(earliestStart, rg.startTime)
                let tp = ann.targetPrice ?? ann.entryPrice!
                let hitMid = ann.isLong ? (tp >= rg.mid) : (tp <= rg.mid)
                let hitOpp = ann.isLong ? (tp >= rg.high) : (tp <= rg.low)
                if hitMid { midCnt += 1 }
                if hitOpp { oppCnt += 1 }
                if !hitMid && ann.movePct < 0.8 { stopCnt += 1 }
            }
            guard sampleCnt >= 2 else { return nil }
            let winDays = min(90, max(7, Int(((lastClosedTime - earliestStart) / 86_400.0).rounded())))
            return PlaybookV3HistoryStats(
                windowDays: winDays,
                sampleCount: sampleCnt,
                hitMidCount: midCnt,
                hitOppCount: oppCnt,
                stoppedCount: stopCnt,
                avgMovePct: moveSum / Double(sampleCnt)
            )
        }()

        // Apply optional minimum quality score filter (`settings.minDisplayScore`)
        let minScore = max(0, settings.minDisplayScore)
        if minScore > 0 {
            allAnnotations = allAnnotations.filter { ann in
                guard let qs = ann.qualityScore else { return false }
                return qs.score >= minScore
            }
            if let r = liveRadar, let qs = r.qualityScore, qs.score < minScore {
                liveRadar = nil
            }
        }

        // Monday building banner when latest bar sits inside a forming mother range
        if liveRadar == nil, scope == .weeklyMonday,
           SpikeCloudV19Engine.isNyMonday(epochSeconds: lastClosedTime, periodSeconds: step) {
            liveRadar = PlaybookV3LiveRadar(
                rangeKey: "本周",
                rangeScope: .weeklyMonday,
                timeframeLabel: evalPeriod.label,
                kind: .none,
                stage: .mondayBuilding,
                badgeText: "周一建区间中",
                headline: "纽约周一尚未收盘 · 等待区间定型",
                triggerDetail: "待周二 00:00 (NY) 锁定 MonH / MonL / ±1.618",
                riskTargetDetail: "已启用 \(settings.enabledModelSummary) · 观察窗 \(settings.retestWindowHours)h",
                warningNote: nil,
                factorTags: isTop20 ? ["Top20"] : [],
                qualityScore: nil,
                retestRemainingSec: nil,
                isLong: nil
            )
        }

        return PlaybookModelV3Snapshot(
            fingerprint: fp,
            rangeScope: scope,
            timeframeLabel: evalPeriod.label,
            annotations: allAnnotations,
            liveRadar: liveRadar,
            historyStats: historyStats
        )
    }

    private static func makeTradePlan(
        isLong: Bool,
        kind: PlaybookModelKind,
        entryTime: Double,
        entryPrice: Double,
        tpPrice: Double,
        tpMidPrice: Double,
        slPrice: Double,
        note: String
    ) -> PlaybookV3TradePlan? {
        guard entryPrice.isFinite, tpPrice.isFinite, slPrice.isFinite,
              entryPrice > 0, tpPrice > 0, slPrice > 0 else { return nil }
        if isLong {
            guard tpPrice > entryPrice && slPrice < entryPrice else { return nil }
        } else {
            guard tpPrice < entryPrice && slPrice > entryPrice else { return nil }
        }
        return PlaybookV3TradePlan(
            isLong: isLong,
            kind: kind,
            entryTime: entryTime,
            entryPrice: entryPrice,
            tpPrice: tpPrice,
            tpMidPrice: tpMidPrice,
            slPrice: slPrice,
            note: note
        )
    }

    // MARK: - Stage 1 (1H Closed Bar) & Stage 2 (15m Deep Rejection) Pure Evaluators for Alerts

    /// Strictly causal edge-detector for V3.0 Stage-1 forecast alert:
    /// Fires ONLY when the latest closed 1H bar JUST confirmed a true 2/2 Swing Pivot MSB (M1-C or M1-D),
    /// closing strictly before Mid and within validated [0.4%, 12%] stop risk geometry.
    static func evaluateFreshMSBForecast1H(
        symbol: String,
        h1ClosedBars: [Candle],
        weeks: [V19WeekRange],
        trendlines: [V19TrendlineRec] = [],
        settings: PlaybookV3Settings = .default
    ) -> PlaybookV3MSBForecastHit? {
        let sorted = h1ClosedBars.filter(\.isValid).sorted { $0.time < $1.time }
        guard sorted.count >= 40, !weeks.isEmpty, let lastBar = sorted.last else { return nil }
        let lastCloseSec = lastBar.time + 3600.0
        guard let curWk = weeks.last(where: { lastBar.time >= $0.readyTime && lastCloseSec <= $0.expiresTime + 1.0 }) else {
            return nil
        }

        let range = PlaybookV3MotherRange(from: curWk)
        guard range.span > 0, range.low > 0, range.span / range.low >= 0.005 else { return nil }

        let (isSH, isSL) = precomputeCausalSwings22(bars: sorted, periodSeconds: 3600.0)
        let (ema20, ema50) = computeEMA20_50(sorted)
        let lastIdx = sorted.count - 1
        let m1State = runM1CausalTracker(
            range: range,
            bars: sorted,
            endIdx: lastIdx,
            step: 3600.0,
            isSH: isSH,
            isSL: isSL
        )

        let ratio = min(max(settings.deepRetestRatio, 0.10), 0.70)
        let windowSec = Double(max(1, settings.retestWindowHours)) * 3600.0
        let isTop20 = isTop20Major(symbol)

        // Check M1-D / M1-B confirmed on THIS exact bar `lastIdx`
        if (settings.showM1D || settings.showM1B), let st = m1State.shortConfirmed.last, let cIdx = st.confirmedIdx, cIdx == lastIdx, !st.skippedPastMid {
            let swpI = st.sweepIdx
            let shortKind = classifyM1Kind(
                isLong: false, swept1618: st.swept1618, sweepIdx: swpI,
                r0: m1State.r0, bars: sorted, ema20: ema20, ema50: ema50, range: range
            )
            let shortAllowed = (shortKind == .m1b) ? settings.showM1B : settings.showM1D
            let swpHi = st.sweepExtreme
            let bound = st.anchorBound > 0 ? st.anchorBound : range.high
            let stopPx = swpHi * 1.0015
            let riskPct = (stopPx - bound) / max(bound, 1e-9)
            if shortAllowed && riskPct >= 0.004 && riskPct <= 0.12 && lastBar.close < bound && lastBar.close > range.mid {
                let fvgPre = hasBullishFVG(bars: sorted, step: 3600.0, from: max(m1State.minPivotIdx, swpI - 6), to: swpI)
                let tl4h = has4HResistanceTLConfluence(
                    trendlines: trendlines,
                    sweepOpenSec: sorted[swpI].time,
                    sweepHigh: swpHi,
                    confirmOpenSec: lastBar.time,
                    confirmCloseSec: lastCloseSec,
                    confirmClose: lastBar.close
                )
                let deepPx = bound + ratio * (swpHi - bound)
                var tags: [String] = []
                if isTop20 { tags.append("Top20") }
                if st.swept1618 { tags.append("+1.618") }
                if fvgPre { tags.append("PreFVG") }
                if tl4h { tags.append("TL4H") }
                return PlaybookV3MSBForecastHit(
                    symbol: symbol,
                    weekKey: range.key,
                    kind: shortKind,
                    isLong: false,
                    confirmBarOpenSec: lastBar.time,
                    confirmCloseSec: lastCloseSec,
                    confirmClosePrice: lastBar.close,
                    sweepTimeSec: sorted[swpI].time,
                    sweepExtreme: swpHi,
                    stopPrice: stopPx,
                    monH: bound,
                    monL: range.low,
                    midPrice: range.mid,
                    oppTarget: range.low,
                    msbPrice: st.msbPrice,
                    msbSource: st.msbSource,
                    deepRetestPrice: deepPx,
                    retestExpiresSec: min(range.expiresTime, lastCloseSec + windowSec),
                    rangeExpiresSec: range.expiresTime,
                    hasPreSweepFVG: fvgPre,
                    has4HTrendlineConfluence: tl4h,
                    isTop20Major: isTop20,
                    factorTags: tags
                )
            }
        }

        // Check M1-C / M1-A confirmed on THIS exact bar `lastIdx`
        if (settings.showM1C || settings.showM1A), let st = m1State.longConfirmed.last, let cIdx = st.confirmedIdx, cIdx == lastIdx, !st.skippedPastMid {
            let swpI = st.sweepIdx
            let longKind = classifyM1Kind(
                isLong: true, swept1618: st.swept1618, sweepIdx: swpI,
                r0: m1State.r0, bars: sorted, ema20: ema20, ema50: ema50, range: range
            )
            let longAllowed = (longKind == .m1a) ? settings.showM1A : settings.showM1C
            let swpLo = st.sweepExtreme
            let bound = st.anchorBound > 0 ? st.anchorBound : range.low
            let stopPx = swpLo * 0.9985
            let riskPct = (bound - stopPx) / max(bound, 1e-9)
            if longAllowed && riskPct >= 0.004 && riskPct <= 0.12 && lastBar.close > bound && lastBar.close < range.mid {
                let fvgPre = hasBearishFVG(bars: sorted, step: 3600.0, from: max(m1State.minPivotIdx, swpI - 6), to: swpI)
                let deepPx = bound - ratio * (bound - swpLo)
                var tags: [String] = []
                if isTop20 { tags.append("Top20") }
                if st.swept1618 { tags.append("-1.618") }
                if fvgPre { tags.append("PreFVG") }
                return PlaybookV3MSBForecastHit(
                    symbol: symbol,
                    weekKey: range.key,
                    kind: longKind,
                    isLong: true,
                    confirmBarOpenSec: lastBar.time,
                    confirmCloseSec: lastCloseSec,
                    confirmClosePrice: lastBar.close,
                    sweepTimeSec: sorted[swpI].time,
                    sweepExtreme: swpLo,
                    stopPrice: stopPx,
                    monH: range.high,
                    monL: bound,
                    midPrice: range.mid,
                    oppTarget: range.high,
                    msbPrice: st.msbPrice,
                    msbSource: st.msbSource,
                    deepRetestPrice: deepPx,
                    retestExpiresSec: min(range.expiresTime, lastCloseSec + windowSec),
                    rangeExpiresSec: range.expiresTime,
                    hasPreSweepFVG: fvgPre,
                    has4HTrendlineConfluence: false,
                    isTop20Major: isTop20,
                    factorTags: tags
                )
            }
        }

        return nil
    }

    /// Strictly causal Stage-2 evaluator on closed UTC 15m candles (exact match to `R15m_deep_reject_12h`):
    /// - Hard invalidation BEFORE entry if Mid is touched or sweep stop is breached.
    /// - Requires deep retest (`>= 30%` into outer Supply/Demand) + complete 15m directional body close inside boundary.
    static func evaluatePendingDeepRetest15m(
        pending: PlaybookV3PendingRetest,
        m15ClosedBars: [Candle],
        nowSec: Double
    ) -> PlaybookV3DeepRetestEval {
        let deadline = min(pending.retestExpiresSec, pending.rangeExpiresSec)
        let sorted = m15ClosedBars
            .filter { $0.isValid && $0.time >= pending.confirmCloseSec - 1.0 && ($0.time + 900.0) <= deadline + 1.0 }
            .sorted { $0.time < $1.time }

        var touchedDeep = false
        var bestExtreme = pending.isLong ? Double.greatestFiniteMagnitude : -Double.greatestFiniteMagnitude

        for bar in sorted {
            let closeSec = bar.time + 900.0
            if pending.isLong {
                // Invalidate immediately if Mid already reached or stop breached
                if bar.high >= pending.midPrice {
                    return .invalidated(reason: "提前触 Mid 自动撤单")
                }
                if bar.low <= pending.stopPrice {
                    return .invalidated(reason: "跌破扫低止损针尖失效")
                }
                if bar.low <= pending.deepRetestPrice {
                    touchedDeep = true
                    bestExtreme = min(bestExtreme, bar.low)
                }
                if touchedDeep && bar.close > pending.monL && bar.close > bar.open && bar.close < pending.midPrice {
                    return .triggered(
                        barOpenSec: bar.time,
                        barCloseSec: closeSec,
                        closePrice: bar.close,
                        extremePrice: bestExtreme.isFinite ? bestExtreme : bar.low
                    )
                }
            } else {
                if bar.low <= pending.midPrice {
                    return .invalidated(reason: "提前触 Mid 自动撤单")
                }
                if bar.high >= pending.stopPrice {
                    return .invalidated(reason: "涨破扫高止损针尖失效")
                }
                if bar.high >= pending.deepRetestPrice {
                    touchedDeep = true
                    bestExtreme = max(bestExtreme, bar.high)
                }
                if touchedDeep && bar.close < pending.monH && bar.close < bar.open && bar.close > pending.midPrice {
                    return .triggered(
                        barOpenSec: bar.time,
                        barCloseSec: closeSec,
                        closePrice: bar.close,
                        extremePrice: bestExtreme.isFinite ? bestExtreme : bar.high
                    )
                }
            }
        }

        if nowSec >= deadline {
            return .invalidated(reason: "超过 \(Int(max(1, (pending.retestExpiresSec - pending.confirmCloseSec) / 3600.0).rounded()))h 有效期自动过期")
        }
        return .waiting(touchedDeep: touchedDeep)
    }

    /// Scheme-B real-time intrabar full Supply/Demand zone-touch evaluator (fires immediately upon entering the zone!).
    /// - Hard invalidation BEFORE touch only if the opposite Monday boundary (`oppTarget`) is reached,
    ///   extreme stop blowout (`±1.5%` beyond sweep) occurs, or the watch window expires.
    /// - Triggers `.touched(price, isDeep)` the instant live price enters the full Supply/Demand box without waiting for bar close.
    static func evaluatePendingZoneTouch(
        pending: PlaybookV3PendingRetest,
        currentPrice: Double,
        nowSec: Double
    ) -> PlaybookV3ZoneTouchEval {
        guard currentPrice.isFinite, currentPrice > 0 else { return .waiting }
        let deadline = min(pending.retestExpiresSec, pending.rangeExpiresSec)
        if nowSec >= deadline {
            return .invalidated(reason: "Expired")
        }
        if pending.isLong {
            if currentPrice >= pending.oppTarget { return .invalidated(reason: "Hit Opp") }
            if currentPrice <= pending.sweepExtreme * 0.985 { return .invalidated(reason: "Stop Breached") }
            let span = max(0, (pending.midPrice - pending.monL) * 2.0)
            let v1Ceil = pending.monL + span * 0.15
            let rawHi = min(max(pending.monL, pending.msbPrice), v1Ceil)
            let zoneHi = max(rawHi, pending.sweepExtreme + span * 0.08)
            if currentPrice <= zoneHi {
                return .touched(price: currentPrice, isDeep: currentPrice <= pending.deepRetestPrice)
            }
        } else {
            if currentPrice <= pending.oppTarget { return .invalidated(reason: "Hit Opp") }
            if currentPrice >= pending.sweepExtreme * 1.015 { return .invalidated(reason: "Stop Breached") }
            let span = max(0, (pending.monH - pending.midPrice) * 2.0)
            let v1Floor = pending.monH - span * 0.15
            let rawLo = max(min(pending.monH, pending.msbPrice), v1Floor)
            let zoneLo = min(rawLo, pending.sweepExtreme - span * 0.08)
            if currentPrice >= zoneLo {
                return .touched(price: currentPrice, isDeep: currentPrice >= pending.deepRetestPrice)
            }
        }
        return .waiting
    }

    // MARK: - Core Causal Primitives (1:1 Aligned with `run_backtest.py` & `run_v2_refinement.py`)

    /// Precompute 2/2 fractal centers on `bars`.
    /// CAUSALITY CONTRACT: center `p` is ONLY known once bar `i >= p + 2` has closed!
    static func precomputeCausalSwings22(bars: [Candle], periodSeconds: Double) -> (isSH: [Bool], isSL: [Bool]) {
        let n = bars.count
        var isSH = Array(repeating: false, count: n)
        var isSL = Array(repeating: false, count: n)
        guard n >= 5 else { return (isSH, isSL) }
        let maxSpan = 4.0 * periodSeconds + 2.0

        for p in 2..<(n - 2) {
            let dt = bars[p + 2].time - bars[p - 2].time
            guard dt > 0 && dt <= maxSpan else { continue }

            let ch = bars[p].high
            if ch >= bars[p - 2].high && ch >= bars[p - 1].high
                && ch > bars[p + 1].high && ch > bars[p + 2].high
                && (ch > bars[p - 2].high || ch > bars[p - 1].high) {
                isSH[p] = true
            }

            let cl = bars[p].low
            if cl <= bars[p - 2].low && cl <= bars[p - 1].low
                && cl < bars[p + 1].low && cl < bars[p + 2].low
                && (cl < bars[p - 2].low || cl < bars[p - 1].low) {
                isSL[p] = true
            }
        }
        return (isSH, isSL)
    }

    private static func latestConfirmedSwing(
        isSwing: [Bool],
        bars: [Candle],
        minP: Int,
        maxP: Int,
        excludeGeIdx: Int,
        wantMax: Bool
    ) -> (idx: Int, price: Double, source: String)? {
        guard excludeGeIdx > 0, excludeGeIdx < bars.count else { return nil }
        let safeMin = max(0, minP)
        let hiP = min(maxP, excludeGeIdx - 1)
        var sw22: (idx: Int, price: Double, source: String)? = nil
        if hiP >= safeMin {
            for p in stride(from: hiP, through: safeMin, by: -1) {
                if p < isSwing.count && isSwing[p] {
                    sw22 = (p, wantMax ? bars[p].high : bars[p].low, "swing22")
                    break
                }
            }
        }

        // RektProof Origin-Swing refinement (strictly causal):
        // When a sharp impulse sweeps the range extreme right after a clear 1/1 minor pivot
        // (e.g. only 1 bar on the right before the sweep bar), 2/2 skips it and jumps way too far back.
        // Prefer a closer 1/1 origin pivot inside the last 12 bars if it sits strictly closer to the sweep!
        let nearLo = max(max(1, safeMin), excludeGeIdx - 12)
        let nearHi = excludeGeIdx - 1
        let sweepRef = wantMax ? bars[excludeGeIdx].low : bars[excludeGeIdx].high
        if nearHi >= nearLo {
            for p in stride(from: nearHi, through: nearLo, by: -1) {
                guard p - 1 >= 0, p + 1 < bars.count else { continue }
                if let existing = sw22, p <= existing.idx { break }
                if wantMax {
                    let ph = bars[p].high
                    let is11 = ph >= bars[p - 1].high && ph > bars[p + 1].high && (ph > bars[p - 1].high || ph > bars[p + 1].high)
                    if is11 && ph > sweepRef * 1.003 {
                        if let existing = sw22 {
                            if ph < existing.price {
                                return (p, ph, "swing11")
                            }
                        } else {
                            return (p, ph, "swing11")
                        }
                    }
                } else {
                    let pl = bars[p].low
                    let is11 = pl <= bars[p - 1].low && pl < bars[p + 1].low && (pl < bars[p - 1].low || pl < bars[p + 1].low)
                    if is11 && pl < sweepRef * 0.997 {
                        if let existing = sw22 {
                            if pl > existing.price {
                                return (p, pl, "swing11")
                            }
                        } else {
                            return (p, pl, "swing11")
                        }
                    }
                }
            }
        }

        if let sw22 { return sw22 }

        // Causal fallback ONLY when mother range just opened and no swing exists yet (CRASH-SAFE when fbLo == fbHi!)
        let fbLo = max(safeMin, excludeGeIdx - 6)
        let fbHi = excludeGeIdx - 1
        if fbHi >= fbLo, fbLo >= 0, fbHi < bars.count {
            var bestP = fbLo
            var bestV = wantMax ? bars[fbLo].high : bars[fbLo].low
            if fbLo < fbHi {
                for p in (fbLo + 1)...fbHi {
                    let v = wantMax ? bars[p].high : bars[p].low
                    if wantMax ? (v > bestV) : (v < bestV) {
                        bestV = v
                        bestP = p
                    }
                }
            }
            return (bestP, bestV, "fallback6")
        }
        return nil
    }

    /// Finds the cleanest, visually meaningful Pre-Sweep FVG to render on the chart.
    /// Strictly filters out hairline / paper-thin gaps and non-impulse middle bars:
    ///   1) Middle candle `bars[k]` must be a directional impulse body matching the sweep direction.
    ///   2) Gap thickness must be >= 5% of mother range span AND >= 0.30 * local median bar range.
    ///   3) Prefers FVGs overlapping inside the mother range `[range.low, range.high]` (the classic
    ///      ReKtProof "FVG on the way to untapped boundary"), picking the widest clean imbalance.
    /// Note: does NOT alter `hasBullishFVG` / `hasBearishFVG` scoring parity.
    private static func findVisualPreSweepFVG(
        bars: [Candle],
        step: Double,
        isBullish: Bool,
        from i0: Int,
        to i1: Int,
        range: PlaybookV3MotherRange
    ) -> (startTime: Double, low: Double, high: Double)? {
        let lo = max(1, i0)
        let hi = min(bars.count - 2, i1)
        guard hi >= lo else { return nil }

        // Local 14-bar average H-L range around the sweep for scale-invariant thickness check
        let atrStart = max(0, lo - 14)
        let atrEnd = min(bars.count - 1, hi + 1)
        var sumRange = 0.0
        var cntRange = 0
        if atrEnd >= atrStart {
            for idx in atrStart...atrEnd {
                sumRange += max(0, bars[idx].high - bars[idx].low)
                cntRange += 1
            }
        }
        let avgBarRange = cntRange > 0 ? (sumRange / Double(cntRange)) : 0.0
        let minGap = max(range.span * 0.055, avgBarRange * 0.35)
        guard minGap > 0 else { return nil }

        let maxSpan = 2.0 * step + 2.0
        var bestInside: (startTime: Double, low: Double, high: Double, gap: Double)? = nil
        var bestAny: (startTime: Double, low: Double, high: Double, gap: Double)? = nil

        for k in lo...hi {
            let dt = bars[k + 1].time - bars[k - 1].time
            guard dt > 0 && dt <= maxSpan else { continue }

            let midBar = bars[k]
            let fLow: Double
            let fHigh: Double
            if isBullish {
                // Upward sweep impulse: middle bar must be bullish body & clean gap
                guard midBar.close > midBar.open, bars[k + 1].low > bars[k - 1].high else { continue }
                fLow = bars[k - 1].high
                fHigh = bars[k + 1].low
            } else {
                // Downward sweep impulse: middle bar must be bearish body & clean gap
                guard midBar.close < midBar.open, bars[k + 1].high < bars[k - 1].low else { continue }
                fLow = bars[k + 1].high
                fHigh = bars[k - 1].low
            }

            let gap = fHigh - fLow
            guard gap >= minGap else { continue }

            // Check whether at least half of the FVG body sits inside the mother range [low, high]
            let overlapLo = max(fLow, range.low)
            let overlapHi = min(fHigh, range.high)
            let insideRatio = max(0.0, overlapHi - overlapLo) / gap
            let cand = (bars[k - 1].time, fLow, fHigh, gap)

            if insideRatio >= 0.5 {
                if bestInside == nil || gap > bestInside!.gap {
                    bestInside = cand
                }
            } else {
                if bestAny == nil || gap > bestAny!.gap {
                    bestAny = cand
                }
            }
        }

        if let pick = bestInside {
            return (pick.startTime, pick.low, pick.high)
        }
        // Only fall back to outside-range FVG if it is genuinely thick (>= 8% of range span)
        if let pick = bestAny, pick.gap >= range.span * 0.08 {
            return (pick.startTime, pick.low, pick.high)
        }
        return nil
    }

    private static func hasBullishFVG(bars: [Candle], step: Double, from i0: Int, to i1: Int) -> Bool {
        let lo = max(1, i0)
        let hi = min(bars.count - 2, i1)
        guard hi >= lo else { return false }
        let maxSpan = 2.0 * step + 2.0
        for k in lo...hi {
            let dt = bars[k + 1].time - bars[k - 1].time
            if dt > 0 && dt <= maxSpan && bars[k + 1].low > bars[k - 1].high {
                return true
            }
        }
        return false
    }

    private static func hasBearishFVG(bars: [Candle], step: Double, from i0: Int, to i1: Int) -> Bool {
        let lo = max(1, i0)
        let hi = min(bars.count - 2, i1)
        guard hi >= lo else { return false }
        let maxSpan = 2.0 * step + 2.0
        for k in lo...hi {
            let dt = bars[k + 1].time - bars[k - 1].time
            if dt > 0 && dt <= maxSpan && bars[k + 1].high < bars[k - 1].low {
                return true
            }
        }
        return false
    }

    private static func has4HResistanceTLConfluence(
        trendlines: [V19TrendlineRec],
        sweepOpenSec: Double,
        sweepHigh: Double,
        confirmOpenSec: Double,
        confirmCloseSec: Double,
        confirmClose: Double
    ) -> Bool {
        for tl in trendlines where !tl.isSupport {
            guard tl.bornTime <= confirmCloseSec else { continue }
            guard tl.endTime + 24 * 3600.0 >= sweepOpenSec else { continue }
            let lvSweep = tl.price(at: sweepOpenSec)
            let lvConf = tl.price(at: confirmOpenSec)
            guard lvSweep.isFinite, lvConf.isFinite, lvSweep > 0, lvConf > 0 else { continue }
            if sweepHigh >= lvSweep * 0.992 && confirmClose < lvConf {
                return true
            }
        }
        return false
    }

    /// Extends an M2-A Demand zone rightward until a closed bar closes strictly below `zoneLow`,
    /// or until the mother range expires (capped at `projEndTime` for a live/in-progress range).
    static func m2aDemandZoneEndTime(
        bars: [Candle],
        confirmIdx: Int,
        rangeEndIdx: Int,
        zoneLow: Double,
        step: Double,
        expiresTime: Double,
        isLiveRange: Bool,
        projEndTime: Double
    ) -> Double {
        let fallbackEnd = isLiveRange ? min(expiresTime, projEndTime) : expiresTime
        var endTime = fallbackEnd
        if confirmIdx < rangeEndIdx {
            for m in (confirmIdx + 1)...rangeEndIdx {
                if bars[m].close < zoneLow {
                    endTime = min(expiresTime, bars[m].time)
                    break
                }
            }
        }
        let minEnd = min(expiresTime, bars[confirmIdx].time + step)
        return max(minEnd, endTime)
    }

    private static func computeEMA20_50(_ bars: [Candle]) -> ([Double], [Double]) {
        let n = bars.count
        guard n > 0 else { return ([], []) }
        var e20 = Array(repeating: 0.0, count: n)
        var e50 = Array(repeating: 0.0, count: n)
        let k20 = 2.0 / 21.0
        let k50 = 2.0 / 51.0
        e20[0] = bars[0].close
        e50[0] = bars[0].close
        for i in 1..<n {
            let c = bars[i].close
            e20[i] = c * k20 + e20[i - 1] * (1.0 - k20)
            e50[i] = c * k50 + e50[i - 1] * (1.0 - k50)
        }
        return (e20, e50)
    }

    private static func fmtPrice(_ p: Double, isBTC: Bool) -> String {
        if isBTC { return String(format: "%.1fk", p / 1000.0) }
        if p >= 1000 { return String(format: "%.0f", p) }
        if p >= 10 { return String(format: "%.2f", p) }
        if p >= 1 { return String(format: "%.3f", p) }
        if p >= 0.01 { return String(format: "%.4f", p) }
        if p >= 0.0001 { return String(format: "%.6f", p) }
        return String(format: "%.8f", p)
    }

    /// Canonical structural classification aligning 1:1 with `docs/playbook/data.js`:
    /// - `M1-B` (Bearish Continuation): Non-+1.618 sweep of MonH AFTER either (a) failing to break MonL in the lower half
    ///   (leaving untapped downside liquidity below Range Low), OR (b) entering the range from a bearish cloud background.
    /// - `M1-D` (Top Reversal): Deep +1.618 sweep, or rally directly sweeping MonH from a bullish/neutral start without leaving a lower-half liquidity pool.
    /// - `M1-A` / `M1-C`: Exact bullish mirror for MonL / -1.618 sweeps.
    static func classifyM1Kind(
        isLong: Bool,
        swept1618: Bool,
        sweepIdx: Int,
        r0: Int,
        bars: [Candle],
        ema20: [Double],
        ema50: [Double],
        range: PlaybookV3MotherRange
    ) -> PlaybookModelKind {
        if isLong {
            if swept1618 { return .m1c }
            let bullStart = (r0 >= 0 && r0 < ema20.count && r0 < ema50.count) && (ema20[r0] > ema50[r0])
            var visitedUpperHalf = false
            var stayedBelowMonH = true
            if r0 >= 0 && sweepIdx > r0 && sweepIdx <= bars.count {
                for k in r0..<sweepIdx {
                    if bars[k].high > range.high { stayedBelowMonH = false }
                    if bars[k].high > range.mid { visitedUpperHalf = true }
                }
            }
            let leftUntappedHighLiq = visitedUpperHalf && stayedBelowMonH
            return (leftUntappedHighLiq || bullStart) ? .m1a : .m1c
        } else {
            if swept1618 { return .m1d }
            let bearStart = (r0 >= 0 && r0 < ema20.count && r0 < ema50.count) && (ema20[r0] < ema50[r0])
            var visitedLowerHalf = false
            var stayedAboveMonL = true
            if r0 >= 0 && sweepIdx > r0 && sweepIdx <= bars.count {
                for k in r0..<sweepIdx {
                    if bars[k].low < range.low { stayedAboveMonL = false }
                    if bars[k].low < range.mid { visitedLowerHalf = true }
                }
            }
            let leftUntappedLowLiq = visitedLowerHalf && stayedAboveMonL
            return (leftUntappedLowLiq || bearStart) ? .m1b : .m1d
        }
    }

    /// V1.0-exact crisp Supply/Demand zone bounds:
    /// Extends smoothly from the sweep extreme toward MSB by at most `0.15 * range.span` inside `anchorBound`,
    /// guaranteeing a clean minimum thickness of `0.08 * range.span` without ever bloating into a half-screen wall.
    static func sdZoneBounds(
        isLong: Bool,
        anchorBound: Double,
        msbPrice: Double,
        sweepExtreme: Double,
        range: PlaybookV3MotherRange
    ) -> (low: Double, high: Double) {
        if isLong {
            let v1Ceil = anchorBound + range.span * 0.15
            let rawHi = min(max(anchorBound, msbPrice), v1Ceil)
            let zoneHi = max(rawHi, sweepExtreme + range.span * 0.08)
            return (min(sweepExtreme, zoneHi), max(sweepExtreme, zoneHi))
        } else {
            let v1Floor = anchorBound - range.span * 0.15
            let rawLo = max(min(anchorBound, msbPrice), v1Floor)
            let zoneLo = min(rawLo, sweepExtreme - range.span * 0.08)
            return (min(zoneLo, sweepExtreme), max(zoneLo, sweepExtreme))
        }
    }

    private static func activeResistanceTL(at t: Double, in trendlines: [V19TrendlineRec], graceSec: Double = 24 * 3600.0) -> V19TrendlineRec? {
        let cands = trendlines.filter { !$0.isSupport && t >= $0.bornTime && t <= $0.endTime + graceSec }
        return cands.last(where: \.isLive) ?? cands.last
    }

    private static func hasBullishSMT(
        t1: Double,
        t2: Double,
        btcBars: [Candle],
        btcIdxMap: [Double: Int]
    ) -> Bool {
        guard !btcBars.isEmpty else { return false }
        func minLowAround(_ t: Double) -> Double? {
            if let idx = btcIdxMap[t] {
                let lo = max(0, idx - 2)
                let hi = min(btcBars.count - 1, idx + 2)
                return (lo...hi).map { btcBars[$0].low }.min()
            }
            let near = btcBars.filter { abs($0.time - t) <= 3 * 3600.0 }
            return near.map(\.low).min()
        }
        guard let b1 = minLowAround(t1), let b2 = minLowAround(t2), b1 > 0 else { return false }
        return b2 <= b1 * 1.0015
    }

    // MARK: - Causal Multi-Wave M1-C / M1-D State Machine (Zero Tolerance + ±1.618 Outer SD Anchoring + Multi-Sweep Rearm)

    private struct M1SideState {
        var armed: Bool = false
        var insideBars: Int = 0
        var sweeping: Bool = false
        var sweepIdx: Int = -1
        var sweepExtreme: Double = 0
        var swept1618: Bool = false
        /// Outer SD near boundary: `MonH/MonL` normally, or `+1.618 / -1.618` when the sweep strictly pierces `±1.618`.
        var anchorBound: Double = 0
        var msbIdx: Int = -1
        var msbPrice: Double = 0
        var msbSource: String = "none"
        var confirmedIdx: Int? = nil
        var skippedPastMid: Bool = false
        var invalidatedPostConfirm: Bool = false
        var reachedMidAfterConfirm: Bool = false
    }

    private struct M1TrackerResult {
        let r0: Int
        let r1: Int
        let minPivotIdx: Int
        let shortConfirmed: [M1SideState]
        let shortWatching: M1SideState?
        let longConfirmed: [M1SideState]
        let longWatching: M1SideState?
    }

    // Structure charts can have hundreds of ranges in one loaded history.
    static func firstIndex(atOrAfter time: Double, in bars: [Candle]) -> Int {
        var lo = 0
        var hi = bars.count
        while lo < hi {
            let mid = lo + (hi - lo) / 2
            if bars[mid].time < time { lo = mid + 1 } else { hi = mid }
        }
        return lo
    }

    private static func runM1CausalTracker(
        range: PlaybookV3MotherRange,
        bars: [Candle],
        endIdx: Int,
        step: Double,
        isSH: [Bool],
        isSL: [Bool]
    ) -> M1TrackerResult {
        let r0 = firstIndex(atOrAfter: range.recoverySweepTime ?? range.readyTime, in: bars)
        guard r0 <= endIdx, r0 < bars.count, bars[r0].time < range.expiresTime else {
            return M1TrackerResult(r0: 0, r1: -1, minPivotIdx: 2, shortConfirmed: [], shortWatching: nil, longConfirmed: [], longWatching: nil)
        }
        var r1 = r0
        while r1 + 1 <= endIdx && bars[r1 + 1].time < range.expiresTime {
            r1 += 1
        }
        let rangeStartIdx = firstIndex(atOrAfter: range.startTime, in: bars)
        let minPivotIdx = max(2, rangeStartIdx)

        var shortSt = M1SideState()
        var shortConfirmed: [M1SideState] = []
        var longSt = M1SideState(armed: range.recoverySweepTime != nil)
        var longConfirmed: [M1SideState] = []

        for i in r0...r1 {
            let b = bars[i]
            if b.time + step > range.expiresTime + 1.0 { break }

            // ---- M1-D (Short: Strict Sweep > MonH or > +1.618 -> Causal 2/2 Swing Low MSB -> Outer Supply) ----
            if let lastCIdx = shortSt.confirmedIdx {
                // Track lifecycle of latest confirmed M1-D to allow clean re-arming for a second independent wave!
                if b.low <= range.mid {
                    shortSt.reachedMidAfterConfirm = true
                }
                if b.close > shortSt.sweepExtreme * 1.0015 || b.high >= shortSt.sweepExtreme * 1.015 {
                    shortSt.invalidatedPostConfirm = true
                    if !shortConfirmed.isEmpty {
                        shortConfirmed[shortConfirmed.count - 1].invalidatedPostConfirm = true
                    }
                }
                let canStartNewWave = (i >= lastCIdx + 4) && (
                    (shortSt.invalidatedPostConfirm && b.high > range.high)
                        || (shortSt.reachedMidAfterConfirm && b.high > range.high)
                )
                if canStartNewWave {
                    shortSt = M1SideState(armed: true, insideBars: 2)
                }
            } else if shortSt.skippedPastMid {
                // Re-arm if price later climbs back and sweeps boundary again cleanly
                if b.high <= range.high && b.close < range.high {
                    shortSt = M1SideState(armed: true, insideBars: 2)
                }
            }

            if shortSt.confirmedIdx == nil && !shortSt.skippedPastMid {
                if !shortSt.armed {
                    if b.high <= range.high && b.close < range.high {
                        shortSt.insideBars += 1
                    }
                    // Exclude only genuine Tuesday opening gap inertia already outside MonH;
                    // a single closed bar cleanly inside MonH (or >=15% pullback) immediately arms M1-D across both 1H & 30m!
                    if b.low <= range.high - 0.15 * range.span || shortSt.insideBars >= 1 {
                        shortSt.armed = true
                    }
                }
                if shortSt.armed {
                    // Strict zero-tolerance pierce (> range.high); dynamic MSB refresh whenever a NEW higher sweep prints!
                    if b.high > range.high {
                        if !shortSt.sweeping || b.high > shortSt.sweepExtreme {
                            if let sw = latestConfirmedSwing(
                                isSwing: isSL, bars: bars, minP: minPivotIdx, maxP: i - 2,
                                excludeGeIdx: i, wantMax: false
                            ), sw.price < b.high {
                                shortSt.sweeping = true
                                shortSt.sweepIdx = i
                                shortSt.sweepExtreme = b.high
                                let hit1618 = b.high > range.upper1618
                                shortSt.swept1618 = hit1618
                                // Anchor outer Supply cleanly at +1.618 when +1.618 is swept, otherwise MonH
                                shortSt.anchorBound = hit1618 ? range.upper1618 : range.high
                                shortSt.msbIdx = sw.idx
                                shortSt.msbPrice = sw.price
                                shortSt.msbSource = sw.source
                            }
                        }
                    }
                    if shortSt.sweeping && i > shortSt.sweepIdx {
                        let bound = shortSt.anchorBound > 0 ? shortSt.anchorBound : range.high
                        if b.close < bound && b.close < shortSt.msbPrice {
                            if b.close <= range.mid {
                                shortSt.skippedPastMid = true
                            } else {
                                shortSt.confirmedIdx = i
                                shortConfirmed.append(shortSt)
                            }
                        }
                    }
                }
            }

            // ---- M1-C (Long: Strict Sweep < MonL or < -1.618 -> Causal 2/2 Swing High MSB -> Outer Demand) ----
            if let lastCIdx = longSt.confirmedIdx {
                if b.high >= range.mid {
                    longSt.reachedMidAfterConfirm = true
                }
                if b.close < longSt.sweepExtreme * 0.9985 || b.low <= longSt.sweepExtreme * 0.985 {
                    longSt.invalidatedPostConfirm = true
                    if !longConfirmed.isEmpty {
                        longConfirmed[longConfirmed.count - 1].invalidatedPostConfirm = true
                    }
                }
                let canStartNewWave = (i >= lastCIdx + 4) && (
                    (longSt.invalidatedPostConfirm && b.low < range.low)
                        || (longSt.reachedMidAfterConfirm && b.low < range.low)
                )
                if canStartNewWave {
                    longSt = M1SideState(armed: true, insideBars: 2)
                }
            } else if longSt.skippedPastMid {
                if b.low >= range.low && b.close > range.low {
                    longSt = M1SideState(armed: true, insideBars: 2)
                }
            }

            if longSt.confirmedIdx == nil && !longSt.skippedPastMid {
                if !longSt.armed {
                    if b.low >= range.low && b.close > range.low {
                        longSt.insideBars += 1
                    }
                    // Exclude only genuine Tuesday opening gap inertia already outside MonL;
                    // a single closed bar cleanly inside MonL (or >=15% bounce) immediately arms M1-C across both 1H & 30m!
                    if b.high >= range.low + 0.15 * range.span || longSt.insideBars >= 1 {
                        longSt.armed = true
                    }
                }
                if longSt.armed {
                    // Strict zero-tolerance pierce (< range.low); dynamic MSB refresh whenever a NEW lower sweep prints!
                    if b.low < range.low {
                        if !longSt.sweeping || b.low < longSt.sweepExtreme {
                            if let sw = latestConfirmedSwing(
                                isSwing: isSH, bars: bars, minP: minPivotIdx, maxP: i - 2,
                                excludeGeIdx: i, wantMax: true
                            ), sw.price > b.low {
                                longSt.sweeping = true
                                longSt.sweepIdx = i
                                longSt.sweepExtreme = b.low
                                let hit1618 = b.low < range.lower1618
                                longSt.swept1618 = hit1618
                                // Only a post-break recovery must also reclaim the original low.
                                longSt.anchorBound = hit1618 && range.recoverySweepTime == nil ? range.lower1618 : range.low
                                longSt.msbIdx = sw.idx
                                longSt.msbPrice = sw.price
                                longSt.msbSource = sw.source
                            }
                        }
                    }
                    if longSt.sweeping && i > longSt.sweepIdx {
                        let bound = longSt.anchorBound > 0 ? longSt.anchorBound : range.low
                        if b.close > bound && b.close > longSt.msbPrice {
                            if range.recoverySweepTime != nil {
                                // A late break still describes the pattern, never a tradable retest.
                                longSt.skippedPastMid = b.close >= range.mid
                                longSt.confirmedIdx = i
                                longConfirmed.append(longSt)
                                break
                            }
                            if b.close >= range.mid {
                                longSt.skippedPastMid = true
                            } else {
                                longSt.confirmedIdx = i
                                longConfirmed.append(longSt)
                            }
                        }
                    }
                }
            }
        }

        let shortWatch: M1SideState? = (shortSt.confirmedIdx == nil && !shortSt.skippedPastMid && shortSt.sweeping) ? shortSt : nil
        let longWatch: M1SideState? = (longSt.confirmedIdx == nil && !longSt.skippedPastMid && longSt.sweeping) ? longSt : nil

        return M1TrackerResult(
            r0: r0, r1: r1, minPivotIdx: minPivotIdx,
            shortConfirmed: shortConfirmed, shortWatching: shortWatch,
            longConfirmed: longConfirmed, longWatching: longWatch
        )
    }

    // MARK: - Unified Mother-Range Causal Evaluator (M1–M4 Filtered by `PlaybookV3Settings`)

    private static func evaluateMotherRangeCausal(
        symbol: String,
        range: PlaybookV3MotherRange,
        bars: [Candle],
        closedEndIdx: Int,
        period: CandlePeriod,
        isSH: [Bool],
        isSL: [Bool],
        ema20: [Double],
        ema50: [Double],
        m15Closed: [Candle],
        trendlines: [V19TrendlineRec],
        btcBars: [Candle],
        btcIdxMap: [Double: Int],
        btcEma20: [Double],
        btcEma50: [Double],
        isBTC: Bool,
        isTop20: Bool,
        isLiveRange: Bool,
        settings: PlaybookV3Settings
    ) -> ([PlaybookV3Annotation], PlaybookV3LiveRadar?) {
        let step = period.seconds
        let m1 = runM1CausalTracker(
            range: range,
            bars: bars,
            endIdx: closedEndIdx,
            step: step,
            isSH: isSH,
            isSL: isSL
        )
        guard m1.r1 >= m1.r0 else {
            return ([], nil)
        }
        let r0 = m1.r0
        let r1 = m1.r1
        let nowBar = bars[r1]
        let nowTime = nowBar.time
        let nowCloseTime = nowTime + step
        let nowPrice = nowBar.close
        let projEndTime = min(range.expiresTime, nowTime + 12.0 * step)
        let ratio = min(max(settings.deepRetestRatio, 0.10), 0.70)
        // Keep the V3 retest clock on each corresponding chart timeframe.
        let retestWindowSec: Double = range.scope == .weeklyMonday || (range.scope == .structure && step <= 14400)
            ? Double(max(1, settings.retestWindowHours)) * 3600.0
            : max(Double(settings.retestWindowHours) * 3600.0, 12.0 * step)

        func retestNote(_ boundary: String, at price: Double) -> String {
            let level = boundary + " " + fmtPrice(price, isBTC: isBTC)
            return range.scope == .structure ? "等待回踩 · " + level : "盘中触及" + level + " 即报"
        }

        var candidates: [(priority: Int, ann: PlaybookV3Annotation, radar: PlaybookV3LiveRadar?)] = []

        // Helper: scan post-confirm retest across BOTH channels:
        //   1) Outer Supply/Demand zone (`>=30%` Deep OR `<30%` Retest edge) + reclaim inside `reclaimLine`
        //   2) 0.618 OTE / MSB S/R-flip pullback (catches textbook strong-momentum retests like ETH 12/02 @ 0.618!)
        // Also verifies m15 lower timestamp bound before switching to 15m bars (fixes historical >21d false cancellations).
        var lastRecoveryCheck: Double?
        func scanDeepRetest(
            isLong: Bool,
            confirmIdx: Int,
            anchorBound: Double,
            msbPrice: Double,
            zoneLow: Double,
            zoneHigh: Double,
            sweepExtreme: Double,
            deepPrice: Double
        ) -> (
            triggered: (time: Double, price: Double, extremeTime: Double, extremePrice: Double, isDeep: Bool, isOte: Bool, is15m: Bool)?,
            invalidatedReason: String?,
            touchedEdge: Bool,
            touchedDeep: Bool
        ) {
            let confirmCloseSec = bars[confirmIdx].time + step
            if range.recoverySweepTime != nil && bars[confirmIdx].close >= range.mid {
                return (nil, "PastMid", false, false)
            }
            let deadline = min(range.expiresTime, confirmCloseSec + retestWindowSec)
            let closeStopPx = isLong ? sweepExtreme * 0.9985 : sweepExtreme * 1.0015
            let hardStopPx = isLong ? sweepExtreme * 0.985 : sweepExtreme * 1.015
            let recovery = range.recoverySweepTime != nil
            let reclaimLine = recovery ? range.low : (isLong ? min(anchorBound, msbPrice) : max(anchorBound, msbPrice))

            func scanBars(_ series: [Candle], barStep: Double, is15m: Bool) -> (
                triggered: (time: Double, price: Double, extremeTime: Double, extremePrice: Double, isDeep: Bool, isOte: Bool, is15m: Bool)?,
                invalidatedReason: String?,
                touchedEdge: Bool,
                touchedDeep: Bool
            ) {
                var touchedEdge = false
                var touchedDeep = false
                var touchedOte = false
                var extTime = confirmCloseSec
                var extPx = isLong ? Double.greatestFiniteMagnitude : -Double.greatestFiniteMagnitude
                var postImpulseExt = isLong
                    ? max(bars[confirmIdx].high, bars[confirmIdx].close)
                    : min(bars[confirmIdx].low, bars[confirmIdx].close)
                var bestTrig: (time: Double, price: Double, extremeTime: Double, extremePrice: Double, isDeep: Bool, isOte: Bool, is15m: Bool)? = nil

                for b in series {
                    if b.time < confirmCloseSec - 1.0 { continue }
                    if b.time + barStep > deadline + 1.0 { break }
                    if recovery { lastRecoveryCheck = b.time + barStep }
                    if isLong {
                        // Once a retest trigger is already captured, stop upgrading as soon as price expands past Mid or opposite boundary
                        if bestTrig != nil {
                            if b.high >= range.mid || b.high >= range.high { break }
                            if b.close < closeStopPx || b.low <= hardStopPx { break }
                        } else {
                            if b.high >= range.high { return (nil, "Hit Opp", touchedEdge, touchedDeep) }
                            if b.close < closeStopPx || b.low <= hardStopPx { return (nil, "Stopped", touchedEdge, touchedDeep) }
                        }
                        if recovery && b.close >= range.mid { return (nil, "PastMid", touchedEdge, touchedDeep) }
                        if b.low <= zoneHigh {
                            touchedEdge = true
                            if b.low < extPx { extPx = b.low; extTime = b.time }
                        }
                        if b.low <= deepPrice { touchedDeep = true }
                        let impulse = postImpulseExt - sweepExtreme
                        let oteLvl = postImpulseExt - 0.618 * impulse
                        let oteTrigger = min(msbPrice, oteLvl)
                        if !recovery && !touchedEdge && impulse > 0 && postImpulseExt > msbPrice && b.low <= oteTrigger {
                            touchedOte = true
                            if b.low < extPx { extPx = b.low; extTime = b.time }
                        }
                        if touchedEdge && b.close > reclaimLine && b.close > b.open && b.close < range.high {
                            let finalExt = extPx.isFinite ? extPx : b.low
                            if bestTrig == nil || finalExt < bestTrig!.extremePrice - 1e-9 || (touchedDeep && !bestTrig!.isDeep) {
                                bestTrig = (b.time, b.close, extTime, finalExt, touchedDeep, false, is15m)
                            }
                        } else if touchedOte && b.close > oteTrigger && b.close > b.open && b.close < range.high {
                            let finalExt = extPx.isFinite ? extPx : b.low
                            if bestTrig == nil || finalExt < bestTrig!.extremePrice - 1e-9 {
                                bestTrig = (b.time, b.close, extTime, finalExt, false, true, is15m)
                            }
                        }
                        if recovery && bestTrig != nil { break }
                        postImpulseExt = max(postImpulseExt, b.high)
                    } else {
                        if bestTrig != nil {
                            if b.low <= range.mid || b.low <= range.low { break }
                            if b.close > closeStopPx || b.high >= hardStopPx { break }
                        } else {
                            if b.low <= range.low { return (nil, "Hit Opp", touchedEdge, touchedDeep) }
                            if b.close > closeStopPx || b.high >= hardStopPx { return (nil, "Stopped", touchedEdge, touchedDeep) }
                        }
                        if b.high >= zoneLow {
                            touchedEdge = true
                            if b.high > extPx { extPx = b.high; extTime = b.time }
                        }
                        if b.high >= deepPrice { touchedDeep = true }
                        let impulse = sweepExtreme - postImpulseExt
                        let oteLvl = postImpulseExt + 0.618 * impulse
                        let oteTrigger = max(msbPrice, oteLvl)
                        if !touchedEdge && impulse > 0 && postImpulseExt < msbPrice && b.high >= oteTrigger {
                            touchedOte = true
                            if b.high > extPx { extPx = b.high; extTime = b.time }
                        }
                        if touchedEdge && b.close < reclaimLine && b.close < b.open && b.close > range.low {
                            let finalExt = extPx.isFinite ? extPx : b.high
                            if bestTrig == nil || finalExt > bestTrig!.extremePrice + 1e-9 || (touchedDeep && !bestTrig!.isDeep) {
                                bestTrig = (b.time, b.close, extTime, finalExt, touchedDeep, false, is15m)
                            }
                        } else if touchedOte && b.close < oteTrigger && b.close < b.open && b.close > range.low {
                            let finalExt = extPx.isFinite ? extPx : b.high
                            if bestTrig == nil || finalExt > bestTrig!.extremePrice + 1e-9 {
                                bestTrig = (b.time, b.close, extTime, finalExt, false, true, is15m)
                            }
                        }
                        postImpulseExt = min(postImpulseExt, b.low)
                    }
                }
                if let bt = bestTrig {
                    return (bt, nil, true, bt.isDeep)
                }
                if nowCloseTime >= deadline {
                    return (nil, "Expired", touchedEdge, touchedDeep)
                }
                return (nil, nil, touchedEdge, touchedDeep)
            }

            let use15m = range.scope.usesQuarterHourRetests(period)
                && !m15Closed.isEmpty
                && (m15Closed.first?.time ?? Double.greatestFiniteMagnitude) <= confirmCloseSec + 900.0
                && (m15Closed.last?.time ?? 0) >= confirmCloseSec
            if use15m {
                return scanBars(m15Closed, barStep: 900.0, is15m: true)
            }
            if confirmIdx < r1 {
                return scanBars(Array(bars[(confirmIdx + 1)...r1]), barStep: step, is15m: false)
            }
            if nowCloseTime >= deadline {
                return (nil, "Expired", false, false)
            }
            return (nil, nil, false, false)
        }

        // Helper: resolve endpoint inside mother range after entry or confirm (terminates cleanly at swing extreme once reversed!)
        func resolveOutcome(isLong: Bool, fromTime: Double, entryPx: Double, moveOnly: Bool = false) -> (time: Double, price: Double, pct: Double, label: String, projected: Bool) {
            let index = firstIndex(atOrAfter: fromTime, in: bars)
            let startI = index < bars.count ? index : r0
            var bestI = min(r1, startI)
            var bestP = isLong ? bars[bestI].high : bars[bestI].low
            if startI < r1 {
                for k in (startI + 1)...r1 {
                    if isLong {
                        if bars[k].high > bestP { bestP = bars[k].high; bestI = k }
                    } else {
                        if bars[k].low < bestP { bestP = bars[k].low; bestI = k }
                    }
                }
            }
            let bestPct = isLong
                ? max(0, (bestP - entryPx) / max(entryPx, 1e-9) * 100.0)
                : max(0, (entryPx - bestP) / max(entryPx, 1e-9) * 100.0)
            let sign = isLong ? "+" : "-"
            let format = moveOnly || range.recoverySweepTime != nil ? "波幅 %@%.1f%%" : "TP %@%.1f%%"

            if isLiveRange {
                let livePct = isLong
                    ? max(0, (nowPrice - entryPx) / max(entryPx, 1e-9) * 100.0)
                    : max(0, (entryPx - nowPrice) / max(entryPx, 1e-9) * 100.0)
                // If a major leg (>=2.5%) already printed and price has reversed >=20% off that extreme (e.g. BTC 41k -> 46.1k),
                // terminate the red/green dashed leg cleanly at the true extreme instead of dragging it across the bounce!
                let legRetraced = bestPct >= 2.5 && bestI < r1 && (bestPct - livePct) >= max(1.2, bestPct * 0.20)
                if legRetraced {
                    return (bars[bestI].time, bestP, bestPct, String(format: format, sign, bestPct), false)
                }
                return (nowTime, nowPrice, livePct, String(format: "%@%.1f%%", sign, livePct), true)
            }
            return (bars[bestI].time, bestP, bestPct, String(format: format, sign, bestPct), false)
        }

        // ---- 1) M1-B / M1-D (Short: Bearish Continuation M1-B vs Top Reversal M1-D) ----
        if settings.showM1B || settings.showM1D {
            let shortWaves = Array(m1.shortConfirmed.suffix(3))
            for (waveIdx, wave) in shortWaves.enumerated() {
                guard let cIdx = wave.confirmedIdx else { continue }
                let isLatestWave = (waveIdx == shortWaves.count - 1) && (m1.shortWatching == nil)
                let swpI = wave.sweepIdx
                let resolvedKind = classifyM1Kind(
                    isLong: false, swept1618: wave.swept1618, sweepIdx: swpI,
                    r0: r0, bars: bars, ema20: ema20, ema50: ema50, range: range
                )
                if !settings.isEnabled(resolvedKind) { continue }

                let swpHi = wave.sweepExtreme
                let bound = wave.anchorBound > 0 ? wave.anchorBound : range.high
                let msbI = wave.msbIdx
                let msbP = wave.msbPrice
                let (sdLo, sdHi) = sdZoneBounds(isLong: false, anchorBound: bound, msbPrice: msbP, sweepExtreme: swpHi, range: range)
                let confirmCloseSec = bars[cIdx].time + step
                let expirySec = min(range.expiresTime, confirmCloseSec + retestWindowSec)
                let deepPx = bound + ratio * (swpHi - bound)
                let fvgPre = hasBullishFVG(bars: bars, step: step, from: max(m1.minPivotIdx, swpI - 6), to: swpI)
                let fvgZone = findVisualPreSweepFVG(bars: bars, step: step, isBullish: true, from: max(m1.minPivotIdx, swpI - 6), to: swpI, range: range)
                let tl4h = has4HResistanceTLConfluence(
                    trendlines: trendlines,
                    sweepOpenSec: bars[swpI].time,
                    sweepHigh: swpHi,
                    confirmOpenSec: bars[cIdx].time,
                    confirmCloseSec: confirmCloseSec,
                    confirmClose: bars[cIdx].close
                )
                var tags: [String] = []
                if isTop20 { tags.append("Top20") }
                if wave.swept1618 { tags.append("+1.618") }
                if fvgPre { tags.append("PreFVG") }
                if tl4h { tags.append("TL4H") }

                let retest = scanDeepRetest(
                    isLong: false, confirmIdx: cIdx, anchorBound: bound, msbPrice: msbP,
                    zoneLow: sdLo, zoneHigh: sdHi, sweepExtreme: swpHi, deepPrice: deepPx
                )
                let expiredOrInvalid = (retest.triggered == nil) && (retest.invalidatedReason != nil)
                let showThis = isLiveRange || !expiredOrInvalid || settings.showHistoryExpiredZones

                if showThis {
                    let st: PlaybookLiveStage = {
                        if retest.triggered != nil { return .active }
                        if expiredOrInvalid { return .invalidated }
                        return .msbConfirmed
                    }()
                    let tagLvl = wave.swept1618 ? "+1.618" : range.scope.highTag
                    let outcomeAnchorTime = retest.triggered?.time ?? bars[cIdx].time
                    let outcomeAnchorPx = retest.triggered?.price ?? bars[cIdx].close
                    let outRes = resolveOutcome(isLong: false, fromTime: outcomeAnchorTime, entryPx: outcomeAnchorPx)
                    // V1.0-exact compact horizontal span:
                    // Once triggered, close Supply cleanly +6 bars past entry (never drag 5 days across the week!);
                    // Only stretch to projEndTime while actively waiting for a live retest!
                    let zoneEnd: Double = {
                        if let tr = retest.triggered {
                            return min(range.expiresTime, tr.time + 6.0 * step)
                        }
                        if isLiveRange && isLatestWave && !expiredOrInvalid {
                            return min(range.expiresTime, projEndTime)
                        }
                        return min(range.expiresTime, min(expirySec, bars[cIdx].time + 12.0 * step))
                    }()
                    let showTarget = ((retest.triggered != nil) && outRes.pct >= 0.5)
                        || (isLiveRange && isLatestWave && !expiredOrInvalid && outRes.pct >= 0.5)
                    let retestDelay: Double? = retest.triggered.map { max(0, $0.time - confirmCloseSec) }
                    let qScore = computeQualityScore(
                        isTop20: isTop20,
                        hasPreSweepFVG: fvgPre,
                        has4HTrendline: tl4h,
                        swept1618: wave.swept1618,
                        isDeepReject: retest.triggered?.isDeep == true,
                        isEdgeReject: retest.triggered != nil && retest.triggered?.isDeep == false,
                        retestDelaySec: retestDelay
                    )
                    let entryLbl: String? = retest.triggered.map { tr in
                        let prefix = tr.isDeep ? "Deep" : (tr.isOte ? "OTE" : "Retest")
                        return "\(prefix) \(fmtPrice(tr.extremePrice, isBTC: isBTC))"
                    }
                    let baseCode = resolvedKind.rawValue
                    let modelHead = tl4h ? "\(baseCode)+TL" : baseCode

                    let ann = PlaybookV3Annotation(
                        rangeKey: range.key,
                        rangeScope: range.scope,
                        isLiveRange: isLiveRange && isLatestWave,
                        kind: resolvedKind,
                        isLong: false,
                        stage: st,
                        badgeText: modelHead,
                        movePct: outRes.pct,
                        originTime: bars[swpI].time,
                        originPrice: swpHi,
                        originLabel: "\(modelHead) [\(qScore.score)]",
                        msbStartTime: bars[msbI].time,
                        msbEndTime: min(range.expiresTime, bars[cIdx].time + 6.0 * step),
                        msbPrice: msbP,
                        msbLabel: "MSB \(fmtPrice(msbP, isBTC: isBTC))",
                        msbDashed: false,
                        msbSource: wave.msbSource,
                        zoneStartTime: bars[swpI].time,
                        zoneEndTime: max(bars[cIdx].time + 2.0 * step, zoneEnd),
                        zoneLow: sdLo,
                        zoneHigh: sdHi,
                        zoneLabel: "Supply",
                        isDemandZone: false,
                        deepRetestPrice: deepPx,
                        msbConfirmedTime: confirmCloseSec,
                        retestExpiryTime: expirySec,
                        retestExpiredOrInvalidated: expiredOrInvalid,
                        retestStatusNote: retest.invalidatedReason,
                        isDeepRejectConfirmed: retest.triggered?.isDeep == true,
                        hasPreSweepFVG: fvgPre,
                        fvgStartTime: fvgZone?.startTime,
                        fvgEndTime: fvgZone != nil ? max(bars[cIdx].time + 2.0 * step, zoneEnd) : nil,
                        fvgLow: fvgZone?.low,
                        fvgHigh: fvgZone?.high,
                        fvgIsBullish: true,
                        has4HTrendlineConfluence: tl4h,
                        isTop20Major: isTop20,
                        factorTags: tags,
                        qualityScore: qScore,
                        retestExtremeTime: retest.triggered?.extremeTime,
                        retestExtremePrice: retest.triggered?.extremePrice,
                        entryTime: retest.triggered?.time,
                        entryPrice: retest.triggered?.price,
                        entryLabel: entryLbl,
                        targetTime: showTarget ? outRes.time : nil,
                        targetPrice: showTarget ? outRes.price : nil,
                        targetLabel: showTarget ? outRes.label : nil,
                        isProjectedTarget: outRes.projected,
                        showMidLine: isLatestWave,
                        midStartTime: range.readyTime,
                        midEndTime: isLiveRange ? projEndTime : range.expiresTime,
                        midPrice: range.mid
                    )

                    let remaining: Double? = (st == .msbConfirmed && isLiveRange && isLatestWave) ? max(0, expirySec - nowCloseTime) : nil
                    let radarHeadline: String = {
                        if let tr = retest.triggered {
                            return tr.isDeep ? "已深踩供应区拒收 · 空头运行中" : (tr.isOte ? "已触 0.618 OTE 拒收 · 空头运行中" : "已反抽供应区拒收 · 空头运行中")
                        }
                        if st == .invalidated {
                            let reasonCn: String = {
                                switch retest.invalidatedReason {
                                case "Hit Opp": return "已达对侧目标"
                                case "Stopped": return "破止损失效"
                                case "Expired": return "观察窗过期"
                                default: return "已失效"
                                }
                            }()
                            return "\(baseCode) 已撤单（\(reasonCn)）"
                        }
                        if retest.touchedDeep { return "已入深踩供应区 · 等待收阴确认" }
                        if retest.touchedEdge { return "已触供应区下沿 · 观察拒收" }
                        return "已破 MSB 确认 · 等待反抽供应区"
                    }()
                    let plan: PlaybookV3TradePlan? = (st != .invalidated) ? makeTradePlan(
                        isLong: false,
                        kind: resolvedKind,
                        entryTime: retest.triggered?.time ?? nowTime,
                        entryPrice: retest.triggered?.price ?? sdLo,
                        tpPrice: range.low,
                        tpMidPrice: range.mid,
                        slPrice: swpHi * 1.0015,
                        note: "\(modelHead) 计划 · Mid \(fmtPrice(range.mid, isBTC: isBTC))"
                    ) : nil
                    let radar: PlaybookV3LiveRadar? = (isLiveRange && isLatestWave) ? PlaybookV3LiveRadar(
                        rangeKey: range.key,
                        rangeScope: range.scope,
                        timeframeLabel: period.label,
                        kind: resolvedKind,
                        stage: st,
                        badgeText: modelHead,
                        headline: radarHeadline,
                        triggerDetail: "供应区 \(fmtPrice(sdLo, isBTC: isBTC))–\(fmtPrice(sdHi, isBTC: isBTC)) · MSB \(fmtPrice(msbP, isBTC: isBTC))",
                        riskTargetDetail: "止损 > \(fmtPrice(swpHi * 1.0015, isBTC: isBTC)) · 中轴 \(fmtPrice(range.mid, isBTC: isBTC)) · 目标 \(fmtPrice(range.low, isBTC: isBTC))",
                        warningNote: st == .invalidated ? "形态已失效 · 切勿追空" : (st == .msbConfirmed ? retestNote("供应区下沿", at: sdLo) : nil),
                        factorTags: tags,
                        qualityScore: qScore,
                        retestRemainingSec: remaining,
                        isLong: false,
                        tradePlan: plan
                    ) : nil

                    let prio = (st == .active ? (retest.triggered?.isDeep == true ? 100 : 96) : (st == .msbConfirmed ? 92 : 70))
                    candidates.append((prio, ann, radar))
                }
            }
            if isLiveRange, let watch = m1.shortWatching {
                let swpI = watch.sweepIdx
                let watchKind = classifyM1Kind(
                    isLong: false, swept1618: watch.swept1618, sweepIdx: swpI,
                    r0: r0, bars: bars, ema20: ema20, ema50: ema50, range: range
                )
                if settings.isEnabled(watchKind) {
                    let swpHi = watch.sweepExtreme
                    let msbI = watch.msbIdx
                    let msbP = watch.msbPrice
                    let tagLvl = watch.swept1618 ? "+1.618" : range.scope.highTag
                    let fvgPre = hasBullishFVG(bars: bars, step: step, from: max(m1.minPivotIdx, swpI - 6), to: swpI)
                    let fvgZone = findVisualPreSweepFVG(bars: bars, step: step, isBullish: true, from: max(m1.minPivotIdx, swpI - 6), to: swpI, range: range)
                    var tags: [String] = []
                    if isTop20 { tags.append("Top20") }
                    if watch.swept1618 { tags.append("+1.618") }
                    if fvgPre { tags.append("PreFVG") }

                    let ann = PlaybookV3Annotation(
                        rangeKey: range.key, rangeScope: range.scope, isLiveRange: true,
                        kind: watchKind, isLong: false, stage: .watching,
                        badgeText: watchKind.rawValue, movePct: 0,
                        originTime: bars[swpI].time, originPrice: swpHi,
                        originLabel: watchKind.rawValue,
                        msbStartTime: bars[msbI].time, msbEndTime: projEndTime,
                        msbPrice: msbP, msbLabel: "MSB \(fmtPrice(msbP, isBTC: isBTC))", msbDashed: true, msbSource: watch.msbSource,
                        zoneStartTime: nil, zoneEndTime: nil,
                        zoneLow: nil, zoneHigh: nil, zoneLabel: nil, isDemandZone: false,
                        deepRetestPrice: nil,
                        msbConfirmedTime: nil, retestExpiryTime: nil,
                        retestExpiredOrInvalidated: false, retestStatusNote: nil, isDeepRejectConfirmed: false,
                        hasPreSweepFVG: fvgPre, fvgStartTime: fvgZone?.startTime, fvgEndTime: fvgZone != nil ? projEndTime : nil, fvgLow: fvgZone?.low, fvgHigh: fvgZone?.high, fvgIsBullish: true,
                        has4HTrendlineConfluence: false, isTop20Major: isTop20, factorTags: tags,
                        entryTime: nil, entryPrice: nil, entryLabel: nil,
                        targetTime: nil, targetPrice: nil, targetLabel: nil, isProjectedTarget: true,
                        showMidLine: true, midStartTime: range.readyTime, midEndTime: projEndTime, midPrice: range.mid
                    )
                    let watchPlan = makeTradePlan(
                        isLong: false,
                        kind: watchKind,
                        entryTime: nowTime,
                        entryPrice: msbP,
                        tpPrice: range.low,
                        tpMidPrice: range.mid,
                        slPrice: swpHi * 1.0015,
                        note: "\(watchKind.rawValue) 预案 · 破MSB看空"
                    )
                    let radar = PlaybookV3LiveRadar(
                        rangeKey: range.key, rangeScope: range.scope, timeframeLabel: period.label,
                        kind: watchKind, stage: .watching, badgeText: "\(watchKind.rawValue) 监控中",
                        headline: "已扫 \(tagLvl) · 等待 \(period.label) 收盘破 MSB",
                        triggerDetail: "触发条件：收盘跌破 \(fmtPrice(msbP, isBTC: isBTC))",
                        riskTargetDetail: "防守 > \(fmtPrice(swpHi, isBTC: isBTC)) · 中轴 \(fmtPrice(range.mid, isBTC: isBTC))",
                        warningNote: "尚未破 MSB · 禁止提前左侧摸顶",
                        factorTags: tags, retestRemainingSec: nil, isLong: false,
                        tradePlan: watchPlan
                    )
                    candidates.append((60, ann, radar))
                }
            }
        }

        // ---- 2) M1-A / M1-C (Long: Bullish Continuation M1-A vs Bottom Reversal M1-C) ----
        if settings.showM1A || settings.showM1C {
            let longWaves = Array(m1.longConfirmed.suffix(3))
            for (waveIdx, wave) in longWaves.enumerated() {
                guard let cIdx = wave.confirmedIdx else { continue }
                let isLatestWave = (waveIdx == longWaves.count - 1) && (m1.longWatching == nil)
                let swpI = wave.sweepIdx
                let resolvedKind = classifyM1Kind(
                    isLong: true, swept1618: wave.swept1618, sweepIdx: swpI,
                    r0: r0, bars: bars, ema20: ema20, ema50: ema50, range: range
                )
                if !settings.isEnabled(resolvedKind) { continue }

                let swpLo = wave.sweepExtreme
                let bound = wave.anchorBound > 0 ? wave.anchorBound : range.low
                let msbI = wave.msbIdx
                let msbP = wave.msbPrice
                // The reclaimed M1-C demand spans the wick up to the original range low.
                let (sdLo, sdHi) = range.recoverySweepTime != nil ? (swpLo, range.low) :
                    sdZoneBounds(isLong: true, anchorBound: bound, msbPrice: msbP, sweepExtreme: swpLo, range: range)
                let confirmCloseSec = bars[cIdx].time + step
                let expirySec = min(range.expiresTime, confirmCloseSec + retestWindowSec)
                let deepPx = bound - ratio * (bound - swpLo)
                let fvgPre = hasBearishFVG(bars: bars, step: step, from: max(m1.minPivotIdx, swpI - 6), to: swpI)
                let fvgZone = findVisualPreSweepFVG(bars: bars, step: step, isBullish: false, from: max(m1.minPivotIdx, swpI - 6), to: swpI, range: range)
                var tags: [String] = []
                if isTop20 { tags.append("Top20") }
                if wave.swept1618 { tags.append("-1.618") }
                if fvgPre { tags.append("PreFVG") }

                let retest = scanDeepRetest(
                    isLong: true, confirmIdx: cIdx, anchorBound: bound, msbPrice: msbP,
                    zoneLow: sdLo, zoneHigh: sdHi, sweepExtreme: swpLo, deepPrice: deepPx
                )
                let expiredOrInvalid = (retest.triggered == nil) && (retest.invalidatedReason != nil)
                let recovery = range.recoverySweepTime != nil
                let tracking = isLiveRange && !(recovery && expiredOrInvalid)
                let showThis = tracking || !expiredOrInvalid || settings.showHistoryExpiredZones
                let msbText = recovery ? PriceFormatter.format(msbP) : fmtPrice(msbP, isBTC: isBTC)

                if showThis {
                    let st: PlaybookLiveStage = {
                        if retest.triggered != nil { return .active }
                        if expiredOrInvalid { return .invalidated }
                        return .msbConfirmed
                    }()
                    let tagLvl = wave.swept1618 ? "-1.618" : range.scope.lowTag
                    let outcomeAnchorTime = retest.triggered?.time ?? bars[cIdx].time
                    let outcomeAnchorPx = retest.triggered?.price ?? bars[cIdx].close
                    let outRes = resolveOutcome(isLong: true, fromTime: outcomeAnchorTime, entryPx: outcomeAnchorPx)
                    let zoneEnd: Double = {
                        if let tr = retest.triggered {
                            return min(range.expiresTime, tr.time + 6.0 * step)
                        }
                        if isLiveRange && isLatestWave && !expiredOrInvalid {
                            return min(range.expiresTime, projEndTime)
                        }
                        return min(range.expiresTime, min(expirySec, bars[cIdx].time + 12.0 * step))
                    }()
                    let showTarget = ((retest.triggered != nil) && outRes.pct >= 0.5)
                        || (range.recoverySweepTime == nil && isLiveRange && isLatestWave && !expiredOrInvalid && outRes.pct >= 0.5)
                    let retestDelay: Double? = retest.triggered.map { max(0, $0.time - confirmCloseSec) }
                    let qScore = computeQualityScore(
                        isTop20: isTop20,
                        hasPreSweepFVG: fvgPre,
                        has4HTrendline: false,
                        swept1618: wave.swept1618,
                        isDeepReject: retest.triggered?.isDeep == true,
                        isEdgeReject: retest.triggered != nil && retest.triggered?.isDeep == false,
                        retestDelaySec: retestDelay
                    )
                    let entryLbl: String? = retest.triggered.map { tr in
                        let prefix = tr.isDeep ? "Deep" : (tr.isOte ? "OTE" : "Retest")
                        if recovery { return "回踩 \(PriceFormatter.format(tr.extremePrice)) · 收 \(PriceFormatter.format(tr.price))" }
                        return "\(prefix) \(fmtPrice(tr.extremePrice, isBTC: isBTC))"
                    }
                    let baseCode = resolvedKind.rawValue

                    let ann = PlaybookV3Annotation(
                        rangeKey: range.key,
                        rangeScope: range.scope,
                        isLiveRange: tracking && isLatestWave,
                        kind: resolvedKind,
                        isLong: true,
                        stage: st,
                        badgeText: baseCode,
                        movePct: outRes.pct,
                        originTime: bars[swpI].time,
                        originPrice: swpLo,
                        originLabel: wave.skippedPastMid ? "\(baseCode) · 已过中轴" : "\(baseCode) [\(qScore.score)]",
                        msbStartTime: bars[msbI].time,
                        msbEndTime: min(range.expiresTime, bars[cIdx].time + 6.0 * step),
                        msbPrice: msbP,
                        msbLabel: "MSB \(msbText)",
                        msbDashed: false,
                        msbSource: wave.msbSource,
                        zoneStartTime: bars[swpI].time,
                        zoneEndTime: max(bars[cIdx].time + 2.0 * step, zoneEnd),
                        zoneLow: sdLo,
                        zoneHigh: sdHi,
                        zoneLabel: "Demand",
                        isDemandZone: true,
                        deepRetestPrice: deepPx,
                        msbConfirmedTime: confirmCloseSec,
                        retestExpiryTime: expirySec,
                        retestExpiredOrInvalidated: expiredOrInvalid,
                        retestStatusNote: retest.invalidatedReason,
                        isDeepRejectConfirmed: retest.triggered?.isDeep == true,
                        hasPreSweepFVG: fvgPre,
                        fvgStartTime: fvgZone?.startTime,
                        fvgEndTime: fvgZone != nil ? max(bars[cIdx].time + 2.0 * step, zoneEnd) : nil,
                        fvgLow: fvgZone?.low,
                        fvgHigh: fvgZone?.high,
                        fvgIsBullish: false,
                        has4HTrendlineConfluence: false,
                        isTop20Major: isTop20,
                        factorTags: tags,
                        qualityScore: qScore,
                        retestExtremeTime: retest.triggered?.extremeTime,
                        retestExtremePrice: retest.triggered?.extremePrice,
                        entryTime: retest.triggered?.time,
                        entryPrice: retest.triggered?.price,
                        entryLabel: entryLbl,
                        targetTime: showTarget ? outRes.time : nil,
                        targetPrice: showTarget ? outRes.price : nil,
                        targetLabel: showTarget ? outRes.label : nil,
                        isProjectedTarget: outRes.projected,
                        showMidLine: isLatestWave,
                        midStartTime: range.readyTime,
                        midEndTime: recovery && expiredOrInvalid
                            ? min(expirySec, lastRecoveryCheck ?? confirmCloseSec)
                            : (isLiveRange ? projEndTime : range.expiresTime),
                        midPrice: range.mid, isRecovery: range.recoverySweepTime != nil
                    )

                    let remaining: Double? = (st == .msbConfirmed && isLiveRange && isLatestWave) ? max(0, expirySec - nowCloseTime) : nil
                    let radarHeadline: String = {
                        if let tr = retest.triggered {
                            return tr.isDeep ? "已深踩需求区拒收 · 多头运行中" : (tr.isOte ? "已触 0.618 OTE 拒收 · 多头运行中" : "已回踩需求区拒收 · 多头运行中")
                        }
                        if st == .invalidated {
                            let reasonCn: String = {
                                switch retest.invalidatedReason {
                                case "Hit Opp": return "已达对侧目标"
                                case "Stopped": return "破止损失效"
                                case "Expired": return "观察窗过期"
                                default: return "已失效"
                                }
                            }()
                            return "\(baseCode) 已撤单（\(reasonCn)）"
                        }
                        if retest.touchedDeep { return "已入深踩需求区 · 等待收阳确认" }
                        if retest.touchedEdge { return "已触需求区上沿 · 观察企稳" }
                        return "已破 MSB 确认 · 等待回踩需求区"
                    }()
                    let plan: PlaybookV3TradePlan? = (st != .invalidated && (!recovery || st == .active)) ? makeTradePlan(
                        isLong: true,
                        kind: resolvedKind,
                        entryTime: retest.triggered?.time ?? nowTime,
                        entryPrice: retest.triggered?.price ?? sdHi,
                        tpPrice: range.high,
                        tpMidPrice: range.mid,
                        slPrice: swpLo * 0.9985,
                        note: "\(baseCode) 计划 · Mid \(fmtPrice(range.mid, isBTC: isBTC))"
                    ) : nil
                    let radar: PlaybookV3LiveRadar? = (tracking && isLatestWave) ? PlaybookV3LiveRadar(
                        rangeKey: range.key,
                        rangeScope: range.scope,
                        timeframeLabel: period.label,
                        kind: resolvedKind,
                        stage: st,
                        badgeText: baseCode,
                        headline: radarHeadline,
                        triggerDetail: "需求区 \(fmtPrice(sdLo, isBTC: isBTC))–\(fmtPrice(sdHi, isBTC: isBTC)) · MSB \(msbText)",
                        riskTargetDetail: "止损 < \(fmtPrice(swpLo * 0.9985, isBTC: isBTC)) · 中轴 \(fmtPrice(range.mid, isBTC: isBTC)) · 目标 \(fmtPrice(range.high, isBTC: isBTC))",
                        warningNote: st == .invalidated ? "形态已失效 · 切勿追多" : (st == .msbConfirmed ? retestNote("需求区上沿", at: sdHi) : nil),
                        factorTags: tags,
                        qualityScore: qScore,
                        retestRemainingSec: remaining,
                        isLong: true,
                        tradePlan: plan
                    ) : nil

                    let prio = (st == .active ? (retest.triggered?.isDeep == true ? 100 : 96) : (st == .msbConfirmed ? 92 : 70))
                    candidates.append((prio, ann, radar))
                }
            }
            if isLiveRange, let watch = m1.longWatching {
                let swpI = watch.sweepIdx
                let watchKind = classifyM1Kind(
                    isLong: true, swept1618: watch.swept1618, sweepIdx: swpI,
                    r0: r0, bars: bars, ema20: ema20, ema50: ema50, range: range
                )
                if settings.isEnabled(watchKind) {
                    let swpLo = watch.sweepExtreme
                    let msbI = watch.msbIdx
                    let msbP = watch.msbPrice
                    let msbText = range.recoverySweepTime != nil ? PriceFormatter.format(msbP) : fmtPrice(msbP, isBTC: isBTC)
                    let tagLvl = watch.swept1618 ? "-1.618" : range.scope.lowTag
                    let fvgPre = hasBearishFVG(bars: bars, step: step, from: max(m1.minPivotIdx, swpI - 6), to: swpI)
                    let fvgZone = findVisualPreSweepFVG(bars: bars, step: step, isBullish: false, from: max(m1.minPivotIdx, swpI - 6), to: swpI, range: range)
                    var tags: [String] = []
                    if isTop20 { tags.append("Top20") }
                    if watch.swept1618 { tags.append("-1.618") }
                    if fvgPre { tags.append("PreFVG") }

                    let ann = PlaybookV3Annotation(
                        rangeKey: range.key, rangeScope: range.scope, isLiveRange: true,
                        kind: watchKind, isLong: true, stage: .watching,
                        badgeText: watchKind.rawValue, movePct: 0,
                        originTime: bars[swpI].time, originPrice: swpLo,
                        originLabel: watchKind.rawValue,
                        msbStartTime: bars[msbI].time, msbEndTime: projEndTime,
                        msbPrice: msbP, msbLabel: "MSB \(msbText)", msbDashed: true, msbSource: watch.msbSource,
                        zoneStartTime: nil, zoneEndTime: nil,
                        zoneLow: nil, zoneHigh: nil, zoneLabel: nil, isDemandZone: true,
                        deepRetestPrice: nil,
                        msbConfirmedTime: nil, retestExpiryTime: nil,
                        retestExpiredOrInvalidated: false, retestStatusNote: nil, isDeepRejectConfirmed: false,
                        hasPreSweepFVG: fvgPre, fvgStartTime: fvgZone?.startTime, fvgEndTime: fvgZone != nil ? projEndTime : nil, fvgLow: fvgZone?.low, fvgHigh: fvgZone?.high, fvgIsBullish: false,
                        has4HTrendlineConfluence: false, isTop20Major: isTop20, factorTags: tags,
                        entryTime: nil, entryPrice: nil, entryLabel: nil,
                        targetTime: nil, targetPrice: nil, targetLabel: nil, isProjectedTarget: true,
                        showMidLine: true, midStartTime: range.readyTime, midEndTime: projEndTime, midPrice: range.mid,
                        isRecovery: range.recoverySweepTime != nil
                    )
                    let watchPlan = makeTradePlan(
                        isLong: true,
                        kind: watchKind,
                        entryTime: nowTime,
                        entryPrice: msbP,
                        tpPrice: range.high,
                        tpMidPrice: range.mid,
                        slPrice: swpLo * 0.9985,
                        note: "\(watchKind.rawValue) 预案 · 破MSB看多"
                    )
                    let radar = PlaybookV3LiveRadar(
                        rangeKey: range.key, rangeScope: range.scope, timeframeLabel: period.label,
                        kind: watchKind, stage: .watching, badgeText: "\(watchKind.rawValue) 监控中",
                        headline: range.recoverySweepTime != nil
                            ? "已扫下 1.618 · 等待收回区间并突破 MSB"
                            : "已扫 \(tagLvl) · 等待 \(period.label) 收盘破 MSB",
                        triggerDetail: range.recoverySweepTime != nil
                            ? "下沿 \(PriceFormatter.format(range.low)) · MSB \(PriceFormatter.format(msbP))"
                            : "触发条件：收盘站破 \(fmtPrice(msbP, isBTC: isBTC))",
                        riskTargetDetail: "防守 < \(fmtPrice(swpLo, isBTC: isBTC)) · 中轴 \(fmtPrice(range.mid, isBTC: isBTC))",
                        warningNote: "尚未破 MSB · 禁止提前左手抄底",
                        factorTags: tags, retestRemainingSec: nil, isLong: true,
                        tradePlan: range.recoverySweepTime == nil ? watchPlan : nil
                    )
                    candidates.append((60, ann, radar))
                }
            }
        }

        // ---- 3) M2-A / M2-D (Causal 4H Resistance Trendline Break / Retest / Fakeout) ----
        if (settings.showM2A || settings.showM2D),
           let tl = activeResistanceTL(at: nowTime, in: trendlines, graceSec: max(24 * 3600.0, nowTime - range.readyTime + 24 * 3600.0)) {
            var firstBreakIdx: Int? = nil
            for i in r0...r1 {
                if bars[i].time >= tl.bornTime && bars[i].close > tl.price(at: bars[i].time) * 1.0015 {
                    firstBreakIdx = i
                    break
                }
            }
            if var bi = firstBreakIdx {
                var postHigh = bars[bi].high
                var postHighIdx = bi
                var retestIdx: Int? = nil
                var retestLow = Double.greatestFiniteMagnitude
                var microMsbIdx: Int? = nil
                var fakeoutIdx: Int? = nil

                if bi < r1 {
                    for k in (bi + 1)...r1 {
                        let tlp = tl.price(at: bars[k].time)
                        // Re-arm on a fresh reclaim above the 4H trendline after an earlier fakeout (e.g. ZEC 12/07 reclaim)
                        if let fi = fakeoutIdx, k > fi, bars[k].close > tlp * 1.0015 {
                            bi = k
                            postHigh = bars[k].high
                            postHighIdx = k
                            retestIdx = nil
                            retestLow = Double.greatestFiniteMagnitude
                            microMsbIdx = nil
                            fakeoutIdx = nil
                            continue
                        }
                        if fakeoutIdx == nil && bars[k].close < tlp * 0.994 && bars[k].close < bars[bi].low {
                            fakeoutIdx = k
                        }
                        if retestIdx == nil && bars[k].low <= tlp * 1.016 && bars[k].close >= tlp * 0.993 {
                            retestIdx = k
                            retestLow = bars[k].low
                        } else if let ri = retestIdx {
                            if bars[k].low < retestLow && bars[k].close >= tlp * 0.993 {
                                retestLow = bars[k].low; retestIdx = k
                            }
                            if k > ri && microMsbIdx == nil && bars[k].close > postHigh {
                                microMsbIdx = k
                            }
                        }
                        if retestIdx == nil && bars[k].high > postHigh {
                            postHigh = bars[k].high; postHighIdx = k
                        }
                    }
                }

                if settings.showM2D, let fi = fakeoutIdx, microMsbIdx == nil {
                    let outRes = resolveOutcome(isLong: false, fromTime: bars[fi].time, entryPx: postHigh)
                    var tags = ["TL4H"]
                    if isTop20 { tags.insert("Top20", at: 0) }
                    let qScore = computeQualityScore(isTop20: isTop20, hasPreSweepFVG: false, has4HTrendline: true, swept1618: false, isDeepReject: false, isEdgeReject: true, retestDelaySec: nil)
                    let ann = PlaybookV3Annotation(
                        rangeKey: range.key, rangeScope: range.scope, isLiveRange: isLiveRange,
                        kind: .m2d, isLong: false, stage: .trap,
                        badgeText: "M2-D", movePct: outRes.pct,
                        originTime: bars[postHighIdx].time, originPrice: postHigh,
                        originLabel: "M2-D [\(qScore.score)]",
                        msbStartTime: bars[bi].time, msbEndTime: min(range.expiresTime, bars[fi].time + 8.0 * step),
                        msbPrice: bars[bi].low, msbLabel: "MSB \(fmtPrice(bars[bi].low, isBTC: isBTC))", msbDashed: false, msbSource: "trendline",
                        zoneStartTime: bars[bi].time, zoneEndTime: min(range.expiresTime, bars[fi].time + 6.0 * step),
                        zoneLow: min(bars[bi].low, tl.price(at: bars[fi].time)), zoneHigh: postHigh,
                        zoneLabel: "Supply", isDemandZone: false,
                        deepRetestPrice: nil, msbConfirmedTime: bars[fi].time + step, retestExpiryTime: nil,
                        retestExpiredOrInvalidated: false, retestStatusNote: nil, isDeepRejectConfirmed: false,
                        hasPreSweepFVG: false, has4HTrendlineConfluence: true, isTop20Major: isTop20, factorTags: tags,
                        qualityScore: qScore,
                        entryTime: nil, entryPrice: nil, entryLabel: nil,
                        targetTime: outRes.time, targetPrice: outRes.price, targetLabel: outRes.label, isProjectedTarget: outRes.projected,
                        showMidLine: false, midStartTime: range.readyTime, midEndTime: range.expiresTime, midPrice: range.mid
                    )
                    let m2dPlan = makeTradePlan(
                        isLong: false, kind: .m2d, entryTime: nowTime,
                        entryPrice: min(nowPrice, bars[bi].low),
                        tpPrice: range.low, tpMidPrice: range.mid,
                        slPrice: postHigh * 1.0015, note: "M2-D 假破空计划"
                    )
                    let radar: PlaybookV3LiveRadar? = isLiveRange ? PlaybookV3LiveRadar(
                        rangeKey: range.key, rangeScope: range.scope, timeframeLabel: period.label,
                        kind: .m2d, stage: .trap, badgeText: "M2-D 假破陷阱",
                        headline: "4H 趋势线假突破跌回 · 多头陷阱",
                        triggerDetail: "失败高点 \(fmtPrice(postHigh, isBTC: isBTC)) · 跌破 \(fmtPrice(bars[bi].low, isBTC: isBTC))",
                        riskTargetDetail: "止损 > \(fmtPrice(postHigh, isBTC: isBTC)) · 目标 \(fmtPrice(range.low, isBTC: isBTC))",
                        warningNote: "假突破陷阱 · 严禁追多",
                        factorTags: tags, qualityScore: qScore, retestRemainingSec: nil, isLong: false,
                        tradePlan: m2dPlan
                    ) : nil
                    candidates.append((78, ann, radar))
                } else if settings.showM2A, fakeoutIdx == nil {
                    var tags = ["TL4H"]
                    if isTop20 { tags.insert("Top20", at: 0) }
                    if let bk = microMsbIdx, let ri = retestIdx {
                        let outRes = resolveOutcome(isLong: true, fromTime: bars[ri].time, entryPx: retestLow)
                        let qScore = computeQualityScore(isTop20: isTop20, hasPreSweepFVG: false, has4HTrendline: true, swept1618: false, isDeepReject: false, isEdgeReject: true, retestDelaySec: nil)
                        let m2aZoneEnd = Self.m2aDemandZoneEndTime(
                            bars: bars,
                            confirmIdx: bk,
                            rangeEndIdx: r1,
                            zoneLow: retestLow,
                            step: step,
                            expiresTime: range.expiresTime,
                            isLiveRange: isLiveRange,
                            projEndTime: projEndTime
                        )
                        let ann = PlaybookV3Annotation(
                            rangeKey: range.key, rangeScope: range.scope, isLiveRange: isLiveRange,
                            kind: .m2a, isLong: true, stage: .active,
                            badgeText: "M2-A", movePct: outRes.pct,
                            originTime: bars[bi].time, originPrice: tl.price(at: bars[bi].time),
                            originLabel: "M2-A [\(qScore.score)]",
                            msbStartTime: bars[postHighIdx].time, msbEndTime: min(range.expiresTime, bars[bk].time + 6.0 * step),
                            msbPrice: postHigh, msbLabel: "MSB \(fmtPrice(postHigh, isBTC: isBTC))", msbDashed: false, msbSource: "trendline",
                            zoneStartTime: bars[bi].time, zoneEndTime: m2aZoneEnd,
                            zoneLow: retestLow, zoneHigh: max(postHigh, retestLow * 1.01),
                            zoneLabel: "Demand", isDemandZone: true,
                            deepRetestPrice: nil, msbConfirmedTime: bars[bk].time + step, retestExpiryTime: nil,
                            retestExpiredOrInvalidated: false, retestStatusNote: nil, isDeepRejectConfirmed: false,
                            hasPreSweepFVG: false, has4HTrendlineConfluence: true, isTop20Major: isTop20, factorTags: tags,
                            qualityScore: qScore,
                            retestExtremeTime: bars[ri].time, retestExtremePrice: retestLow,
                            entryTime: bars[ri].time, entryPrice: retestLow, entryLabel: "Retest \(fmtPrice(retestLow, isBTC: isBTC))",
                            targetTime: outRes.time, targetPrice: outRes.price, targetLabel: outRes.label, isProjectedTarget: outRes.projected,
                            showMidLine: false, midStartTime: range.readyTime, midEndTime: range.expiresTime, midPrice: range.mid
                        )
                        let m2aPlan = makeTradePlan(
                            isLong: true, kind: .m2a, entryTime: nowTime,
                            entryPrice: nowPrice,
                            tpPrice: max(range.high, postHigh * 1.05), tpMidPrice: range.mid,
                            slPrice: retestLow * 0.9985, note: "M2-A 破线多计划"
                        )
                        let radar: PlaybookV3LiveRadar? = isLiveRange ? PlaybookV3LiveRadar(
                            rangeKey: range.key, rangeScope: range.scope, timeframeLabel: period.label,
                            kind: .m2a, stage: .active, badgeText: "M2-A 破线多",
                            headline: "4H 趋势线回踩企稳 · 微结构 MSB 启动",
                            triggerDetail: "已破 MSB \(fmtPrice(postHigh, isBTC: isBTC)) · 趋势线 \(fmtPrice(tl.price(at: nowTime), isBTC: isBTC))",
                            riskTargetDetail: "止损 < \(fmtPrice(retestLow, isBTC: isBTC))",
                            warningNote: nil, factorTags: tags, qualityScore: qScore, retestRemainingSec: nil, isLong: true,
                            tradePlan: m2aPlan
                        ) : nil
                        candidates.append((84, ann, radar))
                    } else if isLiveRange {
                        let hasRet = (retestIdx != nil)
                        let tlNow = tl.price(at: nowTime)
                        let ann = PlaybookV3Annotation(
                            rangeKey: range.key, rangeScope: range.scope, isLiveRange: true,
                            kind: .m2a, isLong: true, stage: .watching,
                            badgeText: "M2-A", movePct: 0,
                            originTime: bars[bi].time, originPrice: tl.price(at: bars[bi].time),
                            originLabel: "M2-A",
                            msbStartTime: bars[postHighIdx].time, msbEndTime: projEndTime,
                            msbPrice: postHigh, msbLabel: "MSB \(fmtPrice(postHigh, isBTC: isBTC))", msbDashed: true, msbSource: "trendline",
                            zoneStartTime: nil, zoneEndTime: nil,
                            zoneLow: nil, zoneHigh: nil, zoneLabel: nil, isDemandZone: true,
                            deepRetestPrice: nil, msbConfirmedTime: nil, retestExpiryTime: nil,
                            retestExpiredOrInvalidated: false, retestStatusNote: nil, isDeepRejectConfirmed: false,
                            hasPreSweepFVG: false, has4HTrendlineConfluence: true, isTop20Major: isTop20, factorTags: tags,
                            retestExtremeTime: retestIdx.map { bars[$0].time }, retestExtremePrice: hasRet ? retestLow : nil,
                            entryTime: retestIdx.map { bars[$0].time }, entryPrice: hasRet ? retestLow : nil,
                            entryLabel: hasRet ? "Retest \(fmtPrice(retestLow, isBTC: isBTC))" : nil,
                            targetTime: nil, targetPrice: nil, targetLabel: nil, isProjectedTarget: true,
                            showMidLine: false, midStartTime: range.readyTime, midEndTime: projEndTime, midPrice: range.mid
                        )
                        let radar = PlaybookV3LiveRadar(
                            rangeKey: range.key, rangeScope: range.scope, timeframeLabel: period.label,
                            kind: .m2a, stage: .watching, badgeText: "M2-A 监控中",
                            headline: hasRet ? "已回踩 4H 趋势线 · 等待破微结构 MSB" : "已破 4H 趋势线 · 等待回踩蓄势",
                            triggerDetail: "趋势线 \(fmtPrice(tlNow, isBTC: isBTC)) · 待破 \(fmtPrice(postHigh, isBTC: isBTC))",
                            riskTargetDetail: "若跌回趋势线下转为 M2-D 假破陷阱",
                            warningNote: "等待右侧破位确认",
                            factorTags: tags, retestRemainingSec: nil, isLong: true
                        )
                        candidates.append((58, ann, radar))
                    }
                }
            }
        }

        // ---- 4) M4-A / M4-B (Causal Panic Flush + SMT Higher Low / Leader Cloud Reclaim) ----
        if settings.showM4A || settings.showM4B {
            var flushLowIdx = r0
            for i in r0...r1 where bars[i].low < bars[flushLowIdx].low { flushLowIdx = i }
            let flushLow = bars[flushLowIdx].low
            let preStart = max(0, flushLowIdx - 24)
            let preHigh = (preStart...flushLowIdx).map { bars[$0].high }.max() ?? flushLow
            let flushDropPct = (preHigh - flushLow) / max(preHigh, 1e-9) * 100.0

            if flushDropPct >= 5.5 && flushLow < range.low && r1 >= flushLowIdx + 5 {
                if settings.showM4A {
                    // Require a true causal 2/2 Swing High bounce peak (confirmed at `p + 2 <= r1`),
                    // preventing single-bar dead-cat spikes inside a waterfall from triggering false M4-A!
                    var bHiIdx: Int? = nil
                    if flushLowIdx + 2 <= r1 - 2 {
                        for p in (flushLowIdx + 2)...(r1 - 2) {
                            if isSH[p] && bars[p].high >= flushLow * 1.018 {
                                bHiIdx = p
                                break
                            }
                        }
                    }
                    if let bhi = bHiIdx, bhi + 2 < r1 {
                        let bHi = bars[bhi].high
                        // Scan strictly after causal confirmation of `bHi` (`bhi + 2`) for a true >=30% pullback Higher Low
                        // followed by an MSB close break above `bHi` that is NOT immediately invalidated!
                        var hlIdx: Int? = nil
                        var hlVal = Double.greatestFiniteMagnitude
                        var msbBrkIdx: Int? = nil
                        for k in (bhi + 1)...r1 {
                            if msbBrkIdx == nil {
                                if bars[k].low <= flushLow * 1.001 {
                                    // Made a lower low -> reset M4-A
                                    hlIdx = nil; break
                                }
                                if bars[k].low < hlVal {
                                    hlVal = bars[k].low
                                    hlIdx = k
                                }
                                if let hi = hlIdx, k > hi, hlVal <= bHi - 0.30 * (bHi - flushLow), bars[k].close > bHi {
                                    msbBrkIdx = k
                                }
                            }
                        }
                        if let hlI = hlIdx, let bk = msbBrkIdx {
                            // Post-break invalidation guard: if price later closes back below `hlVal`, or in live mode
                            // has collapsed back below `bHi` giving up >50% of the bounce leg, M4-A is INVALIDATED!
                            var m4Invalidated = false
                            if bk < r1 {
                                for k in (bk + 1)...r1 {
                                    if bars[k].close < hlVal {
                                        m4Invalidated = true
                                        break
                                    }
                                }
                            }
                            if isLiveRange && nowPrice < bHi - 0.35 * (bHi - hlVal) {
                                m4Invalidated = true
                            }
                            if !m4Invalidated {
                                let smt = !isBTC && hasBullishSMT(t1: bars[flushLowIdx].time, t2: bars[hlI].time, btcBars: btcBars, btcIdxMap: btcIdxMap)
                                var tags: [String] = []
                                if isTop20 { tags.append("Top20") }
                                if smt { tags.append("SMT") }

                                let outRes = resolveOutcome(isLong: true, fromTime: bars[hlI].time, entryPx: hlVal)
                                let zHi = min(bHi, hlVal + max(bHi - flushLow, range.span * 0.25) * 0.45)
                                let qScore = computeQualityScore(isTop20: isTop20, hasPreSweepFVG: smt, has4HTrendline: false, swept1618: false, isDeepReject: false, isEdgeReject: true, retestDelaySec: nil)
                                let ann = PlaybookV3Annotation(
                                    rangeKey: range.key, rangeScope: range.scope, isLiveRange: isLiveRange,
                                    kind: .m4a, isLong: true, stage: .active,
                                    badgeText: smt ? "M4-A SMT" : "M4-A", movePct: outRes.pct,
                                    originTime: bars[flushLowIdx].time, originPrice: flushLow,
                                    originLabel: "\(smt ? "M4-A+" : "M4-A") [\(qScore.score)]",
                                    msbStartTime: bars[bhi].time, msbEndTime: min(range.expiresTime, bars[bk].time + 6.0 * step),
                                    msbPrice: bHi, msbLabel: "MSB \(fmtPrice(bHi, isBTC: isBTC))", msbDashed: false, msbSource: "smt",
                                    zoneStartTime: bars[max(flushLowIdx, hlI - 2)].time, zoneEndTime: min(range.expiresTime, bars[hlI].time + 8.0 * step),
                                    zoneLow: hlVal, zoneHigh: zHi, zoneLabel: "Demand", isDemandZone: true,
                                    deepRetestPrice: nil, msbConfirmedTime: bars[bk].time + step, retestExpiryTime: nil,
                                    retestExpiredOrInvalidated: false, retestStatusNote: nil, isDeepRejectConfirmed: false,
                                    hasPreSweepFVG: false, has4HTrendlineConfluence: false, isTop20Major: isTop20, factorTags: tags,
                                    qualityScore: qScore,
                                    retestExtremeTime: bars[hlI].time, retestExtremePrice: hlVal,
                                    entryTime: bars[hlI].time, entryPrice: hlVal,
                                    entryLabel: smt ? "SMT HL \(fmtPrice(hlVal, isBTC: isBTC))" : "HL \(fmtPrice(hlVal, isBTC: isBTC))",
                                    targetTime: outRes.time, targetPrice: outRes.price, targetLabel: outRes.label, isProjectedTarget: outRes.projected,
                                    showMidLine: false, midStartTime: range.readyTime, midEndTime: range.expiresTime, midPrice: range.mid
                                )
                                let m4aPlan = makeTradePlan(
                                    isLong: true, kind: .m4a, entryTime: nowTime,
                                    entryPrice: nowPrice,
                                    tpPrice: max(preHigh, range.high), tpMidPrice: range.mid,
                                    slPrice: hlVal * 0.9985, note: smt ? "M4-A SMT多计划" : "M4-A 二探多计划"
                                )
                                let radar: PlaybookV3LiveRadar? = isLiveRange ? PlaybookV3LiveRadar(
                                    rangeKey: range.key, rangeScope: range.scope, timeframeLabel: period.label,
                                    kind: .m4a, stage: .active, badgeText: smt ? "M4-A SMT龙头" : "M4-A 清算二探",
                                    headline: smt ? "SMT 龙头高底 · 已破 MSB 启动" : "急跌清算二探高底 · 已破 MSB 启动",
                                    triggerDetail: "已破 MSB \(fmtPrice(bHi, isBTC: isBTC)) · 高底 \(fmtPrice(hlVal, isBTC: isBTC))",
                                    riskTargetDetail: "止损 < \(fmtPrice(hlVal, isBTC: isBTC)) · 看起跌平台 \(fmtPrice(preHigh, isBTC: isBTC))",
                                    warningNote: nil, factorTags: tags, qualityScore: qScore, retestRemainingSec: nil, isLong: true,
                                    tradePlan: m4aPlan
                                ) : nil
                                candidates.append((86, ann, radar))
                            }
                        }
                    }
                }

                if settings.showM4B && !isBTC && isLiveRange,
                   let btcIdx = btcIdxMap[nowTime], btcIdx < btcEma20.count, btcIdx < btcEma50.count {
                    let btcUnderRed = btcEma20[btcIdx] < btcEma50[btcIdx] && btcBars[btcIdx].close < btcEma50[btcIdx]
                    let leaderAbove = nowPrice > max(ema20[r1], ema50[r1])
                    let wasBelow = bars[flushLowIdx].close < min(ema20[flushLowIdx], ema50[flushLowIdx])
                    if btcUnderRed && leaderAbove && wasBelow {
                        let cloudTop = max(ema20[r1], ema50[r1])
                        let cloudBot = min(ema20[r1], ema50[r1])
                        let pct = (nowPrice - flushLow) / max(flushLow, 1e-9) * 100.0
                        var tags = ["Leader"]
                        if isTop20 { tags.insert("Top20", at: 0) }
                        let qScore = computeQualityScore(isTop20: isTop20, hasPreSweepFVG: false, has4HTrendline: false, swept1618: false, isDeepReject: false, isEdgeReject: true, retestDelaySec: nil)
                        let ann = PlaybookV3Annotation(
                            rangeKey: range.key, rangeScope: range.scope, isLiveRange: true,
                            kind: .m4b, isLong: true, stage: .active,
                            badgeText: "M4-B", movePct: pct,
                            originTime: bars[flushLowIdx].time, originPrice: flushLow,
                            originLabel: "M4-B [\(qScore.score)]",
                            msbStartTime: bars[max(flushLowIdx, r1 - 8)].time, msbEndTime: projEndTime,
                            msbPrice: cloudTop, msbLabel: "Cloud \(fmtPrice(cloudTop, isBTC: isBTC))", msbDashed: false, msbSource: "cloud",
                            zoneStartTime: bars[max(flushLowIdx, r1 - 4)].time, zoneEndTime: projEndTime,
                            zoneLow: cloudBot, zoneHigh: cloudTop, zoneLabel: "Demand", isDemandZone: true,
                            deepRetestPrice: nil, msbConfirmedTime: nowCloseTime, retestExpiryTime: nil,
                            retestExpiredOrInvalidated: false, retestStatusNote: nil, isDeepRejectConfirmed: false,
                            hasPreSweepFVG: false, has4HTrendlineConfluence: false, isTop20Major: isTop20, factorTags: tags,
                            qualityScore: qScore,
                            entryTime: nowTime, entryPrice: nowPrice, entryLabel: "Lead \(fmtPrice(nowPrice, isBTC: isBTC))",
                            targetTime: nil, targetPrice: nil, targetLabel: nil, isProjectedTarget: true,
                            showMidLine: false, midStartTime: range.readyTime, midEndTime: projEndTime, midPrice: range.mid
                        )
                        let radar = PlaybookV3LiveRadar(
                            rangeKey: range.key, rangeScope: range.scope, timeframeLabel: period.label,
                            kind: .m4b, stage: .active, badgeText: "M4-B 抢跑龙头",
                            headline: "大盘弱势水下 · 本币率先站回云带",
                            triggerDetail: "云带支撑 \(fmtPrice(cloudBot, isBTC: isBTC))–\(fmtPrice(cloudTop, isBTC: isBTC))",
                            riskTargetDetail: "止损 < \(fmtPrice(flushLow, isBTC: isBTC))",
                            warningNote: nil, factorTags: tags, qualityScore: qScore, retestRemainingSec: nil, isLong: true
                        )
                        candidates.append((80, ann, radar))
                    }
                }
            }
        }

        // ---- 5) M3-A / M3-B (Causal Cloud Trend Continuation Breaking Range Bounds) ----
        if settings.showM3A {
            var breakIdx: Int? = nil
            for i in r0...r1 {
                if ema20[i] >= ema50[i] && bars[i].close > range.high {
                    breakIdx = i; break
                }
            }
            if let bi = breakIdx {
                var supI = r0
                for k in r0...bi where bars[k].low < bars[supI].low { supI = k }
                let sp = bars[supI].low
                let outRes = resolveOutcome(isLong: true, fromTime: bars[bi].time, entryPx: sp, moveOnly: range.scope == .structure)
                let realExpansion = outRes.price >= range.high * 1.02
                if (isLiveRange && ema20[r1] >= ema50[r1] && nowPrice > range.high) || (!isLiveRange && outRes.pct >= 4.0 && realExpansion) {
                    let qScore = computeQualityScore(isTop20: isTop20, hasPreSweepFVG: false, has4HTrendline: false, swept1618: false, isDeepReject: false, isEdgeReject: false, retestDelaySec: nil)
                    let ann = PlaybookV3Annotation(
                        rangeKey: range.key, rangeScope: range.scope, isLiveRange: isLiveRange,
                        kind: .m3a, isLong: true, stage: .active,
                        badgeText: "M3-A", movePct: outRes.pct,
                        originTime: bars[supI].time, originPrice: sp,
                        originLabel: "M3-A [\(qScore.score)]",
                        msbStartTime: bars[max(r0, bi - 6)].time, msbEndTime: min(range.expiresTime, bars[bi].time + 6.0 * step),
                        msbPrice: range.high, msbLabel: "Break \(range.scope.highTag)", msbDashed: false, msbSource: "cloud",
                        zoneStartTime: bars[max(r0, supI - 2)].time, zoneEndTime: min(range.expiresTime, bars[supI].time + 6.0 * step),
                        zoneLow: sp, zoneHigh: max(ema20[supI], ema50[supI], sp * 1.008),
                        zoneLabel: "Demand", isDemandZone: true,
                        deepRetestPrice: nil, msbConfirmedTime: bars[bi].time + step, retestExpiryTime: nil,
                        retestExpiredOrInvalidated: false, retestStatusNote: nil, isDeepRejectConfirmed: false,
                        hasPreSweepFVG: false, has4HTrendlineConfluence: false, isTop20Major: isTop20,
                        factorTags: isTop20 ? ["Top20"] : [],
                        qualityScore: qScore,
                        entryTime: nil, entryPrice: nil, entryLabel: nil,
                        targetTime: outRes.time, targetPrice: outRes.price, targetLabel: outRes.label, isProjectedTarget: outRes.projected,
                        showMidLine: false, midStartTime: range.readyTime, midEndTime: range.expiresTime, midPrice: range.mid
                    )
                    let radar: PlaybookV3LiveRadar? = (isLiveRange && ema20[r1] >= ema50[r1] && nowPrice > range.high) ? PlaybookV3LiveRadar(
                        rangeKey: range.key, rangeScope: range.scope, timeframeLabel: period.label,
                        kind: .m3a, stage: .active, badgeText: "M3-A 绿云多",
                        headline: "\(period.label) 顺绿云突破区间上沿",
                        triggerDetail: "绿云支撑 \(fmtPrice(ema50[r1], isBTC: isBTC))–\(fmtPrice(ema20[r1], isBTC: isBTC))",
                        riskTargetDetail: "上方参考 +1.618 \(fmtPrice(range.upper1618, isBTC: isBTC))",
                        warningNote: nil,
                        factorTags: isTop20 ? ["Top20"] : [], qualityScore: qScore, retestRemainingSec: nil, isLong: true
                    ) : nil
                    candidates.append((52, ann, radar))
                }
            }
        }

        if settings.showM3B {
            var breakIdx: Int? = nil
            for i in r0...r1 {
                if ema20[i] <= ema50[i] && bars[i].close < range.low {
                    breakIdx = i; break
                }
            }
            if let bi = breakIdx {
                var rejI = r0
                for k in r0...bi where bars[k].high > bars[rejI].high { rejI = k }
                let sp = bars[rejI].high
                let outRes = resolveOutcome(isLong: false, fromTime: bars[bi].time, entryPx: sp, moveOnly: range.scope == .structure)
                let realExpansion = outRes.price <= range.low * 0.98
                if (isLiveRange && ema20[r1] <= ema50[r1] && nowPrice < range.low) || (!isLiveRange && outRes.pct >= 4.0 && realExpansion) {
                    let qScore = computeQualityScore(isTop20: isTop20, hasPreSweepFVG: false, has4HTrendline: false, swept1618: false, isDeepReject: false, isEdgeReject: false, retestDelaySec: nil)
                    let ann = PlaybookV3Annotation(
                        rangeKey: range.key, rangeScope: range.scope, isLiveRange: isLiveRange,
                        kind: .m3b, isLong: false, stage: .active,
                        badgeText: "M3-B", movePct: outRes.pct,
                        originTime: bars[rejI].time, originPrice: sp,
                        originLabel: "M3-B [\(qScore.score)]",
                        msbStartTime: bars[max(r0, bi - 6)].time, msbEndTime: min(range.expiresTime, bars[bi].time + 6.0 * step),
                        msbPrice: range.low, msbLabel: "Break \(range.scope.lowTag)", msbDashed: false, msbSource: "cloud",
                        zoneStartTime: bars[max(r0, rejI - 2)].time, zoneEndTime: min(range.expiresTime, bars[rejI].time + 6.0 * step),
                        zoneLow: min(ema20[rejI], ema50[rejI], sp * 0.992), zoneHigh: sp,
                        zoneLabel: "Supply", isDemandZone: false,
                        deepRetestPrice: nil, msbConfirmedTime: bars[bi].time + step, retestExpiryTime: nil,
                        retestExpiredOrInvalidated: false, retestStatusNote: nil, isDeepRejectConfirmed: false,
                        hasPreSweepFVG: false, has4HTrendlineConfluence: false, isTop20Major: isTop20,
                        factorTags: isTop20 ? ["Top20"] : [],
                        qualityScore: qScore,
                        entryTime: nil, entryPrice: nil, entryLabel: nil,
                        targetTime: outRes.time, targetPrice: outRes.price, targetLabel: outRes.label, isProjectedTarget: outRes.projected,
                        showMidLine: false, midStartTime: range.readyTime, midEndTime: range.expiresTime, midPrice: range.mid
                    )
                    let radar: PlaybookV3LiveRadar? = (isLiveRange && ema20[r1] <= ema50[r1] && nowPrice < range.low) ? PlaybookV3LiveRadar(
                        rangeKey: range.key, rangeScope: range.scope, timeframeLabel: period.label,
                        kind: .m3b, stage: .active, badgeText: "M3-B 红云空",
                        headline: "\(period.label) 顺红云跌破区间下沿",
                        triggerDetail: "红云压制 \(fmtPrice(ema20[r1], isBTC: isBTC))–\(fmtPrice(ema50[r1], isBTC: isBTC))",
                        riskTargetDetail: "下方参考 -1.618 \(fmtPrice(range.lower1618, isBTC: isBTC))",
                        warningNote: nil,
                        factorTags: isTop20 ? ["Top20"] : [], qualityScore: qScore, retestRemainingSec: nil, isLong: false
                    ) : nil
                    candidates.append((52, ann, radar))
                }
            }
        }

        // Non-erasing multi-model emission:
        // 1) Confirmed M1-C / M1-D waves are ALWAYS preserved and NEVER erased by a later M4-A/M2/M3 event!
        // 2) Active/confirmed non-M1 structures (M4-A/M4-B/M2-A/M2-D/M3) coexist cleanly when non-overlapping or opposite side,
        //    and take precedence over an unconfirmed `.watching` M1 on the exact same bottom/top!
        // 3) Live radar picks the freshest active/confirmed model for real-time actionability.
        var emitted: [PlaybookV3Annotation] = []
        let m1Kinds: Set<PlaybookModelKind> = [.m1a, .m1b, .m1c, .m1d]
        let m1ConfirmedCands = candidates.filter { m1Kinds.contains($0.ann.kind) && $0.ann.stage != .watching }
        let m1WatchingCands = candidates.filter { m1Kinds.contains($0.ann.kind) && $0.ann.stage == .watching }
        let nonM1Candidates = candidates
            .filter { !m1Kinds.contains($0.ann.kind) }
            .sorted { lhs, rhs in
                if lhs.priority != rhs.priority { return lhs.priority > rhs.priority }
                return (lhs.ann.msbConfirmedTime ?? lhs.ann.originTime) > (rhs.ann.msbConfirmedTime ?? rhs.ann.originTime)
            }

        for c in m1ConfirmedCands {
            emitted.append(c.ann)
        }
        for c in nonM1Candidates {
            // Suppress plain M3 trend annotations when a confirmed M1 already anchors that same direction in this range
            if (c.ann.kind == .m3a || c.ann.kind == .m3b),
               m1ConfirmedCands.contains(where: { $0.ann.isLong == c.ann.isLong }) {
                continue
            }
            let overlapsConfirmedSameSide = emitted.contains { existing in
                existing.isLong == c.ann.isLong && abs(existing.originTime - c.ann.originTime) < 6.0 * step
            }
            if !overlapsConfirmedSameSide {
                emitted.append(c.ann)
            }
        }
        for c in m1WatchingCands {
            // Only emit `.watching` M1 if no active/confirmed same-side structure already owns that pivot!
            let coveredByConfirmed = emitted.contains { existing in
                existing.isLong == c.ann.isLong && abs(existing.originTime - c.ann.originTime) < 6.0 * step
            }
            if !coveredByConfirmed {
                emitted.append(c.ann)
            }
        }
        emitted.sort { $0.originTime < $1.originTime }

        let radarCands = candidates.filter { $0.radar != nil }.sorted { lhs, rhs in
            let lFresh = (lhs.ann.stage == .active || lhs.ann.stage == .msbConfirmed || lhs.ann.stage == .trap) ? 1 : 0
            let rFresh = (rhs.ann.stage == .active || rhs.ann.stage == .msbConfirmed || rhs.ann.stage == .trap) ? 1 : 0
            if lFresh != rFresh { return lFresh > rFresh }
            let lTime = lhs.ann.msbConfirmedTime ?? lhs.ann.originTime
            let rTime = rhs.ann.msbConfirmedTime ?? rhs.ann.originTime
            if abs(lTime - rTime) > step { return lTime > rTime }
            return lhs.priority > rhs.priority
        }
        var chosenRadar: PlaybookV3LiveRadar? = radarCands.first?.radar

        if isLiveRange && chosenRadar == nil {
            let cloudBull = ema20[r1] >= ema50[r1]
            let scopeCn = range.scope.title
            chosenRadar = PlaybookV3LiveRadar(
                rangeKey: range.key,
                rangeScope: range.scope,
                timeframeLabel: period.label,
                kind: .none,
                stage: .flat,
                badgeText: "\(scopeCn)震荡",
                headline: "\(scopeCn)内运行 · \(period.label) \(cloudBull ? "多头绿云" : "空头红云")",
                triggerDetail: "上沿 \(fmtPrice(range.high, isBTC: isBTC)) · 下沿 \(fmtPrice(range.low, isBTC: isBTC))",
                riskTargetDetail: "监控模型 \(settings.enabledModelSummary) · 观察窗 \(settings.retestWindowHours)h",
                warningNote: nil,
                factorTags: isTop20 ? ["Top20"] : [],
                qualityScore: nil,
                retestRemainingSec: nil,
                isLong: nil
            )
        }

        return (emitted, chosenRadar)
    }
}

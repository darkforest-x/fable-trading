import Foundation
import SwiftUI

// MARK: - SPIKE Playbook Native Model Annotation Engine V2.0 (Full M1–M4 + Live Causal Radar + Watchlist MSB Alerts)
// Mode B (Owner-approved 2026-12-03):
//   - Completed historical weeks: clean single-main-leg retrospective review (1:1 aligned with /playbook/ archive)
//   - Active live week: strictly causal, non-repainting 4-stage state machine on closed 1H candles only.

enum PlaybookModelKind: String, Equatable {
    case m1a = "M1-A"
    case m1b = "M1-B"
    case m1c = "M1-C"
    case m1d = "M1-D"
    case m2a = "M2-A"
    case m2d = "M2-D"
    case m3a = "M3-A"
    case m3b = "M3-B"
    case m4a = "M4-A"
    case m4b = "M4-B"
    case none = "NONE"

    var shortTitle: String {
        switch self {
        case .m1a: return "M1-A 多头中继扫低"
        case .m1b: return "M1-B 空头中继扫高"
        case .m1c: return "M1-C 底部反转扫低"
        case .m1d: return "M1-D 顶部反转扫高"
        case .m2a: return "M2-A 破线蓄势多"
        case .m2d: return "M2-D 假破线空"
        case .m3a: return "M3-A 绿云多"
        case .m3b: return "M3-B 红云空"
        case .m4a: return "M4-A SMT二探多"
        case .m4b: return "M4-B 抢跑站云多"
        case .none: return "观望"
        }
    }

    var isLong: Bool? {
        switch self {
        case .m1a, .m1c, .m2a, .m3a, .m4a, .m4b: return true
        case .m1b, .m1d, .m2d, .m3b: return false
        case .none: return nil
        }
    }
}

enum PlaybookLiveStage: String, Equatable {
    case mondayBuilding = "周一建区间"
    case watching = "酝酿观察"
    case msbConfirmed = "MSB成立·待回踩"
    case active = "触发运行中"
    case trap = "假突破警示"
    case invalidated = "失效切换"
    case flat = "区间震荡"
}

struct PlaybookWeekAnnotation: Equatable, Identifiable {
    let weekKey: String
    let isLiveWeek: Bool
    let kind: PlaybookModelKind
    let isLong: Bool
    let stage: PlaybookLiveStage?
    let badgeText: String
    let movePct: Double

    // Key pivot 1: sweep / trendline retest / liquidation low / cloud rejection
    let originTime: Double
    let originPrice: Double
    let originLabel: String

    // Key pivot 2: coral MSB horizontal segment (dashed when watching in live mode)
    let msbStartTime: Double?
    let msbEndTime: Double?
    let msbPrice: Double?
    let msbLabel: String?
    let msbDashed: Bool

    // Key pivot 3: translucent Demand / Supply zone
    let zoneStartTime: Double?
    let zoneEndTime: Double?
    let zoneLow: Double?
    let zoneHigh: Double?
    let zoneLabel: String?
    let isDemandZone: Bool

    // Optional entry / retest / SMT HL point
    let entryTime: Double?
    let entryPrice: Double?
    let entryLabel: String?

    // Target / endpoint
    let targetTime: Double?
    let targetPrice: Double?
    let targetLabel: String?
    let isProjectedTarget: Bool

    // Mid reference line (shown when Mid is relevant target)
    let showMidLine: Bool
    let midStartTime: Double
    let midEndTime: Double
    let midPrice: Double

    var id: String { "\(weekKey)-\(isLiveWeek ? "live" : "hist")-\(kind.rawValue)" }
}

struct PlaybookLiveRadar: Equatable {
    let weekKey: String
    let kind: PlaybookModelKind
    let stage: PlaybookLiveStage
    let badgeText: String
    let headline: String
    let triggerDetail: String
    let riskTargetDetail: String
    let warningNote: String?
    let isLong: Bool?
}

struct PlaybookModelSnapshot: Equatable {
    let fingerprint: String
    let annotations: [PlaybookWeekAnnotation]
    let liveRadar: PlaybookLiveRadar?

    static let empty = PlaybookModelSnapshot(fingerprint: "", annotations: [], liveRadar: nil)
}

/// Fresh closed-bar MSB confirmation event emitted for watchlist desktop alerts (strictly non-repainting).
struct PlaybookMSBBreakHit: Equatable {
    let symbol: String
    let weekKey: String
    let kind: PlaybookModelKind
    let isLong: Bool
    let barOpenSec: Double
    let closePrice: Double
    let msbLevel: Double
    let stopLevel: Double
    let targetLevel: Double
    let summary: String
}

enum PlaybookModelEngine {
    private static let minHistoricalMovePct: Double = 5.0

    /// Archived Phase-1 V1.0 entrypoint (M1-C / M1-D / M3-A / M3-B + live radar only).
    /// Completely isolated from V2.0 (`compute`) and V3.0 (`PlaybookModelV3Engine`).
    static func computeV1Legacy(
        symbol: String,
        h1Candles: [Candle],
        weeks: [V19WeekRange],
        isLastH1BarLive: Bool,
        cutoffTime: Double? = nil
    ) -> PlaybookModelSnapshot {
        compute(
            symbol: symbol,
            h1Candles: h1Candles,
            weeks: weeks,
            trendlines: [],
            btcH1Candles: [],
            isLastH1BarLive: isLastH1BarLive,
            cutoffTime: cutoffTime,
            includeM2M4: false
        )
    }

    static func compute(
        symbol: String,
        h1Candles: [Candle],
        weeks: [V19WeekRange],
        trendlines: [V19TrendlineRec] = [],
        btcH1Candles: [Candle] = [],
        isLastH1BarLive: Bool,
        cutoffTime: Double? = nil,
        includeM2M4: Bool = true
    ) -> PlaybookModelSnapshot {
        let sorted = h1Candles.filter { c in
            if let cut = cutoffTime, c.time > cut { return false }
            return true
        }.sorted { $0.time < $1.time }

        guard sorted.count >= 30, !weeks.isEmpty else {
            return .empty
        }

        let closedEndIdx = isLastH1BarLive ? max(0, sorted.count - 2) : (sorted.count - 1)
        guard closedEndIdx >= 20 else { return .empty }
        let lastClosedTime = sorted[closedEndIdx].time

        let isBTC = symbol.uppercased().hasPrefix("BTC")
        let btcSorted: [Candle] = (!includeM2M4 || isBTC) ? [] : btcH1Candles.filter { c in
            if let cut = cutoffTime, c.time > cut { return false }
            return true
        }.sorted { $0.time < $1.time }
        let effTrendlines: [V19TrendlineRec] = includeM2M4 ? trendlines : []

        let fp = "\(includeM2M4 ? "v2" : "v1")-\(symbol)-\(sorted.count)-\(Int64(lastClosedTime))-\(weeks.count)-\(weeks.last?.weekKey ?? "")-tl\(effTrendlines.count)-btc\(btcSorted.count)-\(Int64(cutoffTime ?? 0))"

        let (ema20, ema50) = computeEMA20_50(sorted)
        let btcIndexByTime = Dictionary(uniqueKeysWithValues: btcSorted.enumerated().map { ($0.element.time, $0.offset) })
        let (btcEma20, btcEma50) = btcSorted.isEmpty ? ([], []) : computeEMA20_50(btcSorted)

        var out: [PlaybookWeekAnnotation] = []
        var liveRadar: PlaybookLiveRadar?

        let sortedWeeks = weeks.sorted { $0.startTime < $1.startTime }

        for wk in sortedWeeks {
            guard wk.span > 0 else { continue }
            let isLive = lastClosedTime < wk.expiresTime - 3600.0
            if isLive {
                let (liveAnn, radar) = evaluateLiveWeek(
                    wk: wk,
                    bars: sorted,
                    closedEndIdx: closedEndIdx,
                    ema20: ema20,
                    ema50: ema50,
                    trendlines: effTrendlines,
                    btcBars: btcSorted,
                    btcIdxMap: btcIndexByTime,
                    btcEma20: btcEma20,
                    btcEma50: btcEma50,
                    isBTC: isBTC,
                    includeM2M4: includeM2M4
                )
                if let ann = liveAnn {
                    out.append(ann)
                }
                liveRadar = radar
            } else {
                if let histAnn = evaluateHistoricalWeek(
                    wk: wk,
                    bars: sorted,
                    ema20: ema20,
                    ema50: ema50,
                    trendlines: effTrendlines,
                    btcBars: btcSorted,
                    btcIdxMap: btcIndexByTime,
                    isBTC: isBTC,
                    includeM2M4: includeM2M4
                ) {
                    out.append(histAnn)
                }
            }
        }

        if liveRadar == nil, let lastBar = sorted.last,
           SpikeCloudV19Engine.isNyMonday(epochSeconds: lastBar.time, periodSeconds: 3600.0) {
            liveRadar = PlaybookLiveRadar(
                weekKey: "本周",
                kind: .none,
                stage: .mondayBuilding,
                badgeText: "周一建区间中",
                headline: includeM2M4 ? "纽约周一区间形成中 · 暂不出 M1–M4 信号" : "纽约周一区间形成中 · 暂不出 M1/M3 信号",
                triggerDetail: "待周二 00:00 (NY) 锁定 MonH / MonL / ±1.618",
                riskTargetDetail: "周一高波动区间内只观察，不提前猜突破",
                warningNote: nil,
                isLong: nil
            )
        }

        return PlaybookModelSnapshot(fingerprint: fp, annotations: out, liveRadar: liveRadar)
    }

    /// Strictly causal edge-detector for Watchlist MSB Desktop Alerts:
    /// Fires ONLY when the latest closed 1H bar JUST transitioned into an MSB-confirmed / active breakout state
    /// (i.e. bar T-1 had NOT yet triggered that same model MSB, and bar T just closed confirming it).
    static func evaluateFreshMSBClosedBar(
        symbol: String,
        h1ClosedBars: [Candle],
        weeks: [V19WeekRange],
        trendlines: [V19TrendlineRec] = [],
        btcH1ClosedBars: [Candle] = []
    ) -> PlaybookMSBBreakHit? {
        guard h1ClosedBars.count >= 40, !weeks.isEmpty,
              let lastBar = h1ClosedBars.last,
              let prevBar = h1ClosedBars.dropLast().last else { return nil }

        // Only evaluate active current week
        guard let curWk = weeks.last(where: { lastBar.time >= $0.readyTime && lastBar.time < $0.expiresTime }) else {
            return nil
        }

        let snapNow = compute(
            symbol: symbol, h1Candles: h1ClosedBars, weeks: [curWk],
            trendlines: trendlines, btcH1Candles: btcH1ClosedBars,
            isLastH1BarLive: false, cutoffTime: lastBar.time
        )
        guard let radarNow = snapNow.liveRadar,
              let annNow = snapNow.annotations.last,
              radarNow.kind != .none,
              radarNow.kind != .m2d,
              (radarNow.stage == .msbConfirmed || radarNow.stage == .active),
              let isLong = radarNow.isLong else { return nil }

        // Check previous closed bar state: must NOT already be in same confirmed/active model!
        let prevBars = Array(h1ClosedBars.dropLast())
        let snapPrev = compute(
            symbol: symbol, h1Candles: prevBars, weeks: [curWk],
            trendlines: trendlines, btcH1Candles: btcH1ClosedBars.filter { $0.time <= prevBar.time },
            isLastH1BarLive: false, cutoffTime: prevBar.time
        )
        let alreadyTriggeredBefore: Bool = {
            guard let pr = snapPrev.liveRadar else { return false }
            return pr.kind == radarNow.kind && (pr.stage == .msbConfirmed || pr.stage == .active)
        }()
        guard !alreadyTriggeredBefore else { return nil }

        let msbLvl = annNow.msbPrice ?? lastBar.close
        let stopLvl = annNow.originPrice
        let mid = (curWk.high + curWk.low) * 0.5
        let targetLvl: Double = isLong
            ? (lastBar.close < mid ? mid : (lastBar.close < curWk.high ? curWk.high : curWk.upper1618))
            : (lastBar.close > mid ? mid : (lastBar.close > curWk.low ? curWk.low : curWk.lower1618))

        return PlaybookMSBBreakHit(
            symbol: symbol,
            weekKey: curWk.weekKey,
            kind: radarNow.kind,
            isLong: isLong,
            barOpenSec: lastBar.time,
            closePrice: lastBar.close,
            msbLevel: msbLvl,
            stopLevel: stopLvl,
            targetLevel: targetLvl,
            summary: "\(radarNow.badgeText) · \(radarNow.triggerDetail)"
        )
    }

    // MARK: - Helpers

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
        return String(format: "%.4f", p)
    }

    /// Check if BTC made a lower low (or equal low <= +0.15%) at `t2` relative to `t1`, while current altcoin made a Higher Low (SMT Divergence).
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
            // Fallback binary/linear within ±3h
            let near = btcBars.filter { abs($0.time - t) <= 3 * 3600.0 }
            return near.map(\.low).min()
        }
        guard let b1 = minLowAround(t1), let b2 = minLowAround(t2), b1 > 0 else { return false }
        return b2 <= b1 * 1.0015 // BTC made lower low (or retested exact bottom) while leader held clearly higher low
    }

    /// Find the most relevant active 4H resistance trendline covering timestamp `t`.
    private static func activeResistanceTL(at t: Double, in trendlines: [V19TrendlineRec], graceSec: Double = 24 * 3600.0) -> V19TrendlineRec? {
        let candidates = trendlines.filter { tl in
            !tl.isSupport && t >= tl.bornTime && t <= tl.endTime + graceSec
        }
        return candidates.last(where: \.isLive) ?? candidates.last
    }

    // MARK: - Mode B Historical Completed Week (Full M1 / M2 / M3 / M4 Clean Single Main Leg)

    private static func evaluateHistoricalWeek(
        wk: V19WeekRange,
        bars: [Candle],
        ema20: [Double],
        ema50: [Double],
        trendlines: [V19TrendlineRec],
        btcBars: [Candle],
        btcIdxMap: [Double: Int],
        isBTC: Bool,
        includeM2M4: Bool = true
    ) -> PlaybookWeekAnnotation? {
        guard let r0 = bars.firstIndex(where: { $0.time >= wk.readyTime && $0.time < wk.expiresTime }) else {
            return nil
        }
        var r1 = r0
        while r1 + 1 < bars.count && bars[r1 + 1].time < wk.expiresTime { r1 += 1 }
        guard r1 - r0 >= 24 else { return nil }

        var minV = bars[r0].low, minI = r0, bestUp = 0.0, upS = r0, upE = r0
        var maxV = bars[r0].high, maxI = r0, bestDn = 0.0, dnS = r0, dnE = r0
        for i in r0...r1 {
            if bars[i].low < minV { minV = bars[i].low; minI = i }
            let upMove = (bars[i].high - minV) / max(minV, 1e-9) * 100.0
            if upMove > bestUp { bestUp = upMove; upS = minI; upE = i }

            if bars[i].high > maxV { maxV = bars[i].high; maxI = i }
            let dnMove = (maxV - bars[i].low) / max(maxV, 1e-9) * 100.0
            if dnMove > bestDn { bestDn = dnMove; dnS = maxI; dnE = i }
        }

        let isLong = bestUp >= bestDn
        let mainPct = isLong ? bestUp : bestDn
        let si = isLong ? upS : dnS
        let ei = isLong ? upE : dnE
        guard mainPct >= minHistoricalMovePct, ei > si + 1 else { return nil }

        let sp = isLong ? bars[si].low : bars[si].high
        let ep = isLong ? bars[ei].high : bars[ei].low
        let legSpan = max(abs(ep - sp), 1e-9)
        let mh = wk.high, ml = wk.low
        let mid = (mh + ml) * 0.5
        let p16 = wk.upper1618, m16 = wk.lower1618

        var alignedCount = 0
        for i in si...ei {
            if isLong ? (ema20[i] >= ema50[i]) : (ema20[i] <= ema50[i]) { alignedCount += 1 }
        }
        let cloudAlignRatio = Double(alignedCount) / Double(ei - si + 1)
        let cloudAtS = isLong ? (ema20[si] >= ema50[si]) : (ema20[si] <= ema50[si])

        if isLong {
            // Prior 24h liquidation drop into `si`
            let p24Start = max(0, si - 24)
            let prev24High = (p24Start...si).map { bars[$0].high }.max() ?? sp
            let priorLiqPct = (prev24High - sp) / max(prev24High, 1e-9) * 100.0

            // 1) M4-A: Sharp panic flush (>=5.5%) + clear Higher Low second test (with optional SMT vs BTC!)
            if includeM2M4 && priorLiqPct >= 5.5 && ei > si + 6 {
                var bHiIdx: Int? = nil
                var bHiVal: Double = 0
                for k in (si + 1)..<min(ei, si + 24) {
                    if bars[k].high >= sp * 1.018 {
                        let endB = min(ei, k + 8)
                        var mxI = si + 1
                        for j in (si + 1)...endB where bars[j].high > bars[mxI].high { mxI = j }
                        bHiIdx = mxI
                        bHiVal = bars[mxI].high
                        break
                    }
                }
                if let bhi = bHiIdx, bHiVal < sp + 0.65 * legSpan {
                    var brkK: Int? = nil
                    for k in (bhi + 1)...ei {
                        if bars[k].close > bHiVal { brkK = k; break }
                    }
                    if let bk = brkK, bk >= bhi + 2 {
                        var hlIdx = bhi + 1
                        for j in (bhi + 1)...bk where bars[j].low < bars[hlIdx].low { hlIdx = j }
                        let hlVal = bars[hlIdx].low
                        if hlVal > sp * 1.001 && hlVal <= bHiVal - 0.30 * (bHiVal - sp) {
                            let smt = !isBTC && hasBullishSMT(t1: bars[si].time, t2: bars[hlIdx].time, btcBars: btcBars, btcIdxMap: btcIdxMap)
                            let badge = smt ? "M4-A SMT龙头多" : "M4-A 清算二探多"
                            let hlLbl = smt ? "② SMT高底 \(fmtPrice(hlVal, isBTC: isBTC))" : "② 二探高底 \(fmtPrice(hlVal, isBTC: isBTC))"
                            let zHi = min(bHiVal, hlVal + legSpan * 0.14)
                            return PlaybookWeekAnnotation(
                                weekKey: wk.weekKey, isLiveWeek: false, kind: .m4a, isLong: true, stage: nil,
                                badgeText: badge, movePct: mainPct,
                                originTime: bars[si].time, originPrice: sp, originLabel: "① 清算低 \(fmtPrice(sp, isBTC: isBTC))",
                                msbStartTime: bars[bhi].time, msbEndTime: bars[min(r1, bk + 6)].time,
                                msbPrice: bHiVal, msbLabel: "MSB \(fmtPrice(bHiVal, isBTC: isBTC))", msbDashed: false,
                                zoneStartTime: bars[max(si, hlIdx - 2)].time, zoneEndTime: bars[min(ei, hlIdx + 6)].time,
                                zoneLow: hlVal, zoneHigh: max(zHi, hlVal + legSpan * 0.08),
                                zoneLabel: smt ? "Demand · SMT" : "Demand · 高底", isDemandZone: true,
                                entryTime: bars[hlIdx].time, entryPrice: hlVal, entryLabel: hlLbl,
                                targetTime: bars[ei].time, targetPrice: ep,
                                targetLabel: String(format: "④ %@ (+%.1f%%)", fmtPrice(ep, isBTC: isBTC), mainPct),
                                isProjectedTarget: false,
                                showMidLine: (ep >= mid * 0.985 && ep <= mh * 1.015),
                                midStartTime: wk.readyTime, midEndTime: wk.expiresTime, midPrice: mid
                            )
                        }
                    }
                }
            }

            // 2) M1-C: Swept MonL / -1.618 + reclaimed MonL
            let swept16 = sp <= m16 * 1.002
            let sweptEdge = sp <= ml * 1.0015
            var recI: Int? = nil
            for k in si...ei { if bars[k].close > ml { recI = k; break } }

            if sweptEdge, let recIdx = recI {
                let tagLvl = swept16 ? "-1.618" : "MonL"
                let lb0 = max(r0, si - 16)
                var msbSrc = lb0
                for k in lb0...si where bars[k].high > bars[msbSrc].high { msbSrc = k }
                var msbY = bars[msbSrc].high
                if msbY >= ep - 0.12 * legSpan || msbY <= sp + 0.08 * legSpan {
                    msbY = max(ml, sp + 0.25 * legSpan)
                    msbSrc = max(r0, si - 4)
                }
                var msbBrk = recIdx
                for k in (si + 1)...ei { if bars[k].close > msbY { msbBrk = k; break } }

                let searchStart = min(recIdx, msbBrk) + 1
                let t78 = sp + 0.78 * legSpan
                var retI: Int? = nil
                var bestRetV = Double.greatestFiniteMagnitude
                if searchStart < ei {
                    for k in searchStart..<ei {
                        if bars[k].high >= t78 { break }
                        if bars[k].low < bestRetV && bars[k].low > sp * 1.001 {
                            bestRetV = bars[k].low; retI = k
                        }
                    }
                }
                let zStart: Double, zEnd: Double, zLo: Double, zHi: Double
                let eIdx: Int, ePrice: Double, eLabel: String
                if let ri = retI, bestRetV <= sp + 0.58 * legSpan {
                    zLo = (bestRetV >= ml * 0.985) ? min(bestRetV, ml) : bestRetV
                    let rawHi = min(zLo + legSpan * 0.16, max(ml, bestRetV * 1.012))
                    zHi = rawHi > zLo ? rawHi : (zLo + legSpan * 0.10)
                    zStart = bars[max(si, min(recIdx, ri) - 2)].time
                    zEnd = bars[min(ei, ri + 6)].time
                    eIdx = ri; ePrice = bestRetV
                    eLabel = "③ 回踩上车 \(fmtPrice(ePrice, isBTC: isBTC))"
                } else {
                    zLo = max(sp, ml - legSpan * 0.12)
                    zHi = ml + legSpan * 0.08
                    zStart = bars[si].time
                    zEnd = bars[min(ei, recIdx + 6)].time
                    eIdx = recIdx; ePrice = bars[recIdx].close
                    eLabel = "③ 收回 \(fmtPrice(ePrice, isBTC: isBTC))"
                }
                let hitMid = (ep >= mid * 0.985 && ep <= mh * 1.015)
                let tpPrefix = hitMid ? "TP·Mid " : (ep >= p16 * 0.995 ? "TP·+1.618 " : (ep >= mh * 0.99 ? "TP·MonH " : ""))
                return PlaybookWeekAnnotation(
                    weekKey: wk.weekKey, isLiveWeek: false, kind: .m1c, isLong: true, stage: nil,
                    badgeText: "M1-C 扫\(tagLvl)多", movePct: mainPct,
                    originTime: bars[si].time, originPrice: sp, originLabel: "① 扫破 \(tagLvl) \(fmtPrice(sp, isBTC: isBTC))",
                    msbStartTime: bars[msbSrc].time, msbEndTime: bars[min(r1, msbBrk + 6)].time,
                    msbPrice: msbY, msbLabel: "MSB \(fmtPrice(msbY, isBTC: isBTC))", msbDashed: false,
                    zoneStartTime: zStart, zoneEndTime: zEnd, zoneLow: zLo, zoneHigh: zHi,
                    zoneLabel: "Demand", isDemandZone: true,
                    entryTime: bars[eIdx].time, entryPrice: ePrice, entryLabel: eLabel,
                    targetTime: bars[ei].time, targetPrice: ep,
                    targetLabel: String(format: "④ %@%@ (+%.1f%%)", tpPrefix, fmtPrice(ep, isBTC: isBTC), mainPct),
                    isProjectedTarget: false,
                    showMidLine: hitMid, midStartTime: wk.readyTime, midEndTime: wk.expiresTime, midPrice: mid
                )
            }

            // 3) M2-A: 4H Main Resistance Trendline Break -> Retest -> Micro-MSB Launch
            if includeM2M4, let tl = activeResistanceTL(at: bars[si].time, in: trendlines) {
                let tlAtS = tl.price(at: bars[si].time)
                // Started below or near 4H resistance and broke cleanly above it during [si..ei]
                if sp <= tlAtS * 1.01 && ep > tl.price(at: bars[ei].time) * 1.02 {
                    var boIdx: Int? = nil
                    for k in si...ei {
                        if bars[k].close > tl.price(at: bars[k].time) * 1.002 {
                            boIdx = k; break
                        }
                    }
                    if let bi = boIdx, bi < ei - 2 {
                        // Look for retest near the broken trendline before 75% of move
                        var retIdx = bi
                        var retVal = bars[bi].low
                        var microHigh = bars[bi].high
                        let t75 = sp + 0.75 * legSpan
                        for k in (bi + 1)..<ei {
                            if bars[k].high >= t75 { break }
                            let tlp = tl.price(at: bars[k].time)
                            if bars[k].low <= tlp * 1.018 && bars[k].close >= tlp * 0.992 {
                                retIdx = k; retVal = bars[k].low
                            }
                            if k <= retIdx && bars[k].high > microHigh {
                                microHigh = bars[k].high
                            }
                        }
                        var mBrk = min(ei, retIdx + 1)
                        for k in (retIdx + 1)...ei {
                            if bars[k].close > microHigh { mBrk = k; break }
                        }
                        let zLo = retVal
                        let zHi = max(zLo + legSpan * 0.12, min(microHigh, zLo * 1.015))
                        return PlaybookWeekAnnotation(
                            weekKey: wk.weekKey, isLiveWeek: false, kind: .m2a, isLong: true, stage: nil,
                            badgeText: "M2-A 破4H线蓄势多", movePct: mainPct,
                            originTime: bars[bi].time, originPrice: tl.price(at: bars[bi].time),
                            originLabel: "① 破4H压线 \(fmtPrice(tl.price(at: bars[bi].time), isBTC: isBTC))",
                            msbStartTime: bars[bi].time, msbEndTime: bars[min(r1, mBrk + 6)].time,
                            msbPrice: microHigh, msbLabel: "Micro-MSB \(fmtPrice(microHigh, isBTC: isBTC))", msbDashed: false,
                            zoneStartTime: bars[bi].time, zoneEndTime: bars[min(ei, retIdx + 6)].time,
                            zoneLow: zLo, zoneHigh: zHi,
                            zoneLabel: "Demand · 线上蓄势", isDemandZone: true,
                            entryTime: bars[retIdx].time, entryPrice: retVal,
                            entryLabel: "③ 线上回踩 \(fmtPrice(retVal, isBTC: isBTC))",
                            targetTime: bars[ei].time, targetPrice: ep,
                            targetLabel: String(format: "④ %@ (+%.1f%%)", fmtPrice(ep, isBTC: isBTC), mainPct),
                            isProjectedTarget: false,
                            showMidLine: false, midStartTime: wk.readyTime, midEndTime: wk.expiresTime, midPrice: mid
                        )
                    }
                }
            }

            // 4) M3-A: Bullish 1H Green Cloud Continuation breaking MonH
            if ep >= mh * 0.998 && (cloudAlignRatio >= 0.55 || cloudAtS) {
                var boI = si
                for k in si...ei { if bars[k].close > mh { boI = k; break } }
                let zLo = sp
                let zHi = min(sp + legSpan * 0.16, max(ema20[si], ema50[si], sp * 1.015))
                return PlaybookWeekAnnotation(
                    weekKey: wk.weekKey, isLiveWeek: false, kind: .m3a, isLong: true, stage: nil,
                    badgeText: "M3-A 绿云多", movePct: mainPct,
                    originTime: bars[si].time, originPrice: sp, originLabel: "① 绿云回踩 \(fmtPrice(sp, isBTC: isBTC))",
                    msbStartTime: bars[max(r0, boI - 8)].time, msbEndTime: bars[min(r1, boI + 6)].time,
                    msbPrice: mh, msbLabel: "突破 MonH", msbDashed: false,
                    zoneStartTime: bars[max(r0, si - 3)].time, zoneEndTime: bars[min(ei, si + 8)].time,
                    zoneLow: zLo, zoneHigh: max(zHi, zLo + legSpan * 0.08),
                    zoneLabel: "Demand · 绿云", isDemandZone: true,
                    entryTime: nil, entryPrice: nil, entryLabel: nil,
                    targetTime: bars[ei].time, targetPrice: ep,
                    targetLabel: String(format: "④ %@ (+%.1f%%)", fmtPrice(ep, isBTC: isBTC), mainPct),
                    isProjectedTarget: false,
                    showMidLine: false, midStartTime: wk.readyTime, midEndTime: wk.expiresTime, midPrice: mid
                )
            }
            return nil
        } else {
            // Bearish main leg
            let swept16 = sp >= p16 * 0.998
            let sweptEdge = sp >= mh * 0.9985
            var recI: Int? = nil
            for k in si...ei { if bars[k].close < mh { recI = k; break } }

            // Check if this peak also printed an M2-D 4H trendline fakeout!
            let isM2DFakeout: Bool = {
                guard includeM2M4, let tl = activeResistanceTL(at: bars[si].time, in: trendlines) else { return false }
                let tlp = tl.price(at: bars[si].time)
                return sp > tlp * 1.003 && bars[min(ei, si + 12)].close < tl.price(at: bars[min(ei, si + 12)].time) * 0.995
            }()

            // 1) M1-D: Swept MonH / +1.618 + reclaimed below MonH
            if sweptEdge, let recIdx = recI {
                let tagLvl = swept16 ? "+1.618" : "MonH"
                let lb0 = max(r0, si - 16)
                var msbSrc = lb0
                for k in lb0...si where bars[k].low < bars[msbSrc].low { msbSrc = k }
                var msbY = bars[msbSrc].low
                if msbY <= ep + 0.12 * legSpan || msbY >= sp - 0.08 * legSpan {
                    msbY = min(mh, sp - 0.25 * legSpan)
                    msbSrc = max(r0, si - 4)
                }
                var msbBrk = recIdx
                for k in (si + 1)...ei { if bars[k].close < msbY { msbBrk = k; break } }

                let searchStart = min(recIdx, msbBrk) + 1
                let t78 = sp - 0.78 * legSpan
                var retI: Int? = nil
                var bestRetV = -Double.greatestFiniteMagnitude
                if searchStart < ei {
                    for k in searchStart..<ei {
                        if bars[k].low <= t78 { break }
                        if bars[k].high > bestRetV && bars[k].high < sp * 0.999 {
                            bestRetV = bars[k].high; retI = k
                        }
                    }
                }
                let zStart: Double, zEnd: Double, zLo: Double, zHi: Double
                let eIdx: Int, ePrice: Double, eLabel: String
                if let ri = retI, bestRetV >= sp - 0.58 * legSpan {
                    zHi = (bestRetV <= mh * 1.015) ? max(bestRetV, mh) : bestRetV
                    let rawLo = max(zHi - legSpan * 0.16, min(mh, bestRetV * 0.988))
                    zLo = rawLo < zHi ? rawLo : (zHi - legSpan * 0.10)
                    zStart = bars[max(si, min(recIdx, ri) - 2)].time
                    zEnd = bars[min(ei, ri + 6)].time
                    eIdx = ri; ePrice = bestRetV
                    eLabel = "③ 反抽空点 \(fmtPrice(ePrice, isBTC: isBTC))"
                } else {
                    zHi = min(sp, mh + legSpan * 0.12)
                    zLo = mh - legSpan * 0.08
                    zStart = bars[si].time
                    zEnd = bars[min(ei, recIdx + 6)].time
                    eIdx = recIdx; ePrice = bars[recIdx].close
                    eLabel = "③ 跌回 \(fmtPrice(ePrice, isBTC: isBTC))"
                }
                let hitMid = (ep <= mid * 1.015 && ep >= ml * 0.985)
                let tpPrefix = hitMid ? "TP·Mid " : (ep <= m16 * 1.005 ? "-1.618 " : (ep <= ml * 1.01 ? "TP·MonL " : ""))
                let origTxt = isM2DFakeout ? "① 扫\(tagLvl)+假破线 \(fmtPrice(sp, isBTC: isBTC))" : "① 扫破 \(tagLvl) \(fmtPrice(sp, isBTC: isBTC))"
                return PlaybookWeekAnnotation(
                    weekKey: wk.weekKey, isLiveWeek: false, kind: .m1d, isLong: false, stage: nil,
                    badgeText: isM2DFakeout ? "M1-D+M2-D 假破空" : "M1-D 扫\(tagLvl)空", movePct: mainPct,
                    originTime: bars[si].time, originPrice: sp, originLabel: origTxt,
                    msbStartTime: bars[msbSrc].time, msbEndTime: bars[min(r1, msbBrk + 6)].time,
                    msbPrice: msbY, msbLabel: "MSB \(fmtPrice(msbY, isBTC: isBTC))", msbDashed: false,
                    zoneStartTime: zStart, zoneEndTime: zEnd, zoneLow: zLo, zoneHigh: zHi,
                    zoneLabel: "Supply", isDemandZone: false,
                    entryTime: bars[eIdx].time, entryPrice: ePrice, entryLabel: eLabel,
                    targetTime: bars[ei].time, targetPrice: ep,
                    targetLabel: String(format: "④ %@%@ (-%.1f%%)", tpPrefix, fmtPrice(ep, isBTC: isBTC), mainPct),
                    isProjectedTarget: false,
                    showMidLine: hitMid, midStartTime: wk.readyTime, midEndTime: wk.expiresTime, midPrice: mid
                )
            }

            // 2) Pure M2-D 4H Trendline Fakeout Collapse (even without sweeping MonH)
            if isM2DFakeout {
                let lb0 = max(r0, si - 8)
                var msbSrc = lb0
                for k in lb0...si where bars[k].low < bars[msbSrc].low { msbSrc = k }
                let msbY = bars[msbSrc].low
                var msbBrk = min(ei, si + 6)
                for k in (si + 1)...ei { if bars[k].close < msbY { msbBrk = k; break } }
                return PlaybookWeekAnnotation(
                    weekKey: wk.weekKey, isLiveWeek: false, kind: .m2d, isLong: false, stage: nil,
                    badgeText: "M2-D 假破4H线空", movePct: mainPct,
                    originTime: bars[si].time, originPrice: sp, originLabel: "① 假破4H线 \(fmtPrice(sp, isBTC: isBTC))",
                    msbStartTime: bars[msbSrc].time, msbEndTime: bars[min(r1, msbBrk + 6)].time,
                    msbPrice: msbY, msbLabel: "MSB \(fmtPrice(msbY, isBTC: isBTC))", msbDashed: false,
                    zoneStartTime: bars[si].time, zoneEndTime: bars[min(ei, msbBrk + 4)].time,
                    zoneLow: max(msbY, sp - legSpan * 0.16), zoneHigh: sp,
                    zoneLabel: "Supply · 假突破", isDemandZone: false,
                    entryTime: nil, entryPrice: nil, entryLabel: nil,
                    targetTime: bars[ei].time, targetPrice: ep,
                    targetLabel: String(format: "④ %@ (-%.1f%%)", fmtPrice(ep, isBTC: isBTC), mainPct),
                    isProjectedTarget: false,
                    showMidLine: false, midStartTime: wk.readyTime, midEndTime: wk.expiresTime, midPrice: mid
                )
            }

            // 3) M3-B: Bearish 1H Red Cloud Continuation breaking MonL
            if ep <= ml * 1.002 && (cloudAlignRatio >= 0.55 || cloudAtS) {
                var boI = si
                for k in si...ei { if bars[k].close < ml { boI = k; break } }
                let zHi = sp
                let zLo = max(sp - legSpan * 0.16, min(ema20[si], ema50[si], sp * 0.985))
                return PlaybookWeekAnnotation(
                    weekKey: wk.weekKey, isLiveWeek: false, kind: .m3b, isLong: false, stage: nil,
                    badgeText: "M3-B 红云空", movePct: mainPct,
                    originTime: bars[si].time, originPrice: sp, originLabel: "① 红云压制 \(fmtPrice(sp, isBTC: isBTC))",
                    msbStartTime: bars[max(r0, boI - 8)].time, msbEndTime: bars[min(r1, boI + 6)].time,
                    msbPrice: ml, msbLabel: "跌破 MonL", msbDashed: false,
                    zoneStartTime: bars[max(r0, si - 3)].time, zoneEndTime: bars[min(ei, si + 8)].time,
                    zoneLow: min(zLo, zHi - legSpan * 0.08), zoneHigh: zHi,
                    zoneLabel: "Supply · 红云", isDemandZone: false,
                    entryTime: nil, entryPrice: nil, entryLabel: nil,
                    targetTime: bars[ei].time, targetPrice: ep,
                    targetLabel: String(format: "④ %@ (-%.1f%%)", fmtPrice(ep, isBTC: isBTC), mainPct),
                    isProjectedTarget: false,
                    showMidLine: false, midStartTime: wk.readyTime, midEndTime: wk.expiresTime, midPrice: mid
                )
            }
            return nil
        }
    }

    // MARK: - Strictly Causal Live Week State Machine (Full M1 / M2 / M3 / M4, Closed 1H Only)

    private static func evaluateLiveWeek(
        wk: V19WeekRange,
        bars: [Candle],
        closedEndIdx: Int,
        ema20: [Double],
        ema50: [Double],
        trendlines: [V19TrendlineRec],
        btcBars: [Candle],
        btcIdxMap: [Double: Int],
        btcEma20: [Double],
        btcEma50: [Double],
        isBTC: Bool,
        includeM2M4: Bool = true
    ) -> (PlaybookWeekAnnotation?, PlaybookLiveRadar) {
        let mh = wk.high, ml = wk.low
        let mid = (mh + ml) * 0.5
        let p16 = wk.upper1618, m16 = wk.lower1618
        let lastClosed = bars[closedEndIdx]
        let nowPrice = lastClosed.close
        let nowTime = lastClosed.time
        let cloudBull = ema20[closedEndIdx] >= ema50[closedEndIdx]
        let projEndTime = nowTime + 14.0 * 3600.0

        guard let r0 = bars.firstIndex(where: { $0.time >= wk.readyTime && $0.time <= nowTime }) else {
            let radar = PlaybookLiveRadar(
                weekKey: wk.weekKey, kind: .none, stage: .mondayBuilding,
                badgeText: "周一建区间中",
                headline: "纽约周一尚未收盘 · 等待区间定型",
                triggerDetail: "MonH \(fmtPrice(mh, isBTC: isBTC)) · MonL \(fmtPrice(ml, isBTC: isBTC))",
                riskTargetDetail: "周二 00:00 (NY) 后启动 M1–M4 实时剧本识别",
                warningNote: nil, isLong: nil
            )
            return (nil, radar)
        }

        // ---- A. Check M4-A (Panic Flush + SMT/HL Second Test) & M4-B (Leader First to Reclaim 1H Cloud while BTC below) ----
        // Panic flush must happen inside this week's Tue–Sun window and break below Monday Low.
        let look36Start = max(r0, closedEndIdx - 36)
        var flushLowIdx = look36Start
        for i in look36Start...closedEndIdx where bars[i].low < bars[flushLowIdx].low { flushLowIdx = i }
        let flushLow = bars[flushLowIdx].low
        let preFlushStart = max(0, flushLowIdx - 24)
        let preFlushHigh = (preFlushStart...flushLowIdx).map { bars[$0].high }.max() ?? flushLow
        let flushDropPct = (preFlushHigh - flushLow) / max(preFlushHigh, 1e-9) * 100.0

        if includeM2M4 && flushDropPct >= 5.5 && flushLow < ml && closedEndIdx >= flushLowIdx + 3 {
            // Find first bounce peak strictly AFTER flushLowIdx (never count the flush bar's own pre-drop high)
            var bounceHiIdx = flushLowIdx + 1
            var foundBounce = false
            for k in (flushLowIdx + 1)...closedEndIdx {
                if bars[k].high > bars[bounceHiIdx].high { bounceHiIdx = k }
                if bars[bounceHiIdx].high >= flushLow * 1.018 && k >= bounceHiIdx + 1 {
                    foundBounce = true
                    break
                }
            }
            if foundBounce && bounceHiIdx < closedEndIdx {
                let bHi = bars[bounceHiIdx].high
                // Find Higher Low after bounceHiIdx
                var hlIdx = bounceHiIdx + 1
                for k in (bounceHiIdx + 1)...closedEndIdx where bars[k].low < bars[hlIdx].low { hlIdx = k }
                let hlVal = bars[hlIdx].low
                let hlValid = hlVal > flushLow * 1.001 && hlVal <= bHi - 0.25 * (bHi - flushLow)

                if hlValid {
                    // Check if MSB (bHi) was broken after hlIdx
                    var msbBrkIdx: Int? = nil
                    if hlIdx < closedEndIdx {
                        for k in (hlIdx + 1)...closedEndIdx {
                            if bars[k].close > bHi { msbBrkIdx = k; break }
                        }
                    }
                    let smt = !isBTC && hasBullishSMT(t1: bars[flushLowIdx].time, t2: bars[hlIdx].time, btcBars: btcBars, btcIdxMap: btcIdxMap)
                    if let bk = msbBrkIdx, nowPrice > flushLow {
                        let upPct = (nowPrice - flushLow) / max(flushLow, 1e-9) * 100.0
                        let zHi = min(bHi, hlVal + max(bHi - flushLow, wk.span * 0.3) * 0.45)
                        let badge = smt ? "M4-A SMT龙头多" : "M4-A 清算二探多"
                        let ann = PlaybookWeekAnnotation(
                            weekKey: wk.weekKey, isLiveWeek: true, kind: .m4a, isLong: true, stage: .active,
                            badgeText: "实时 · \(badge)", movePct: upPct,
                            originTime: bars[flushLowIdx].time, originPrice: flushLow,
                            originLabel: "① 清算低 \(fmtPrice(flushLow, isBTC: isBTC))",
                            msbStartTime: bars[bounceHiIdx].time, msbEndTime: min(projEndTime, bars[bk].time + 10 * 3600),
                            msbPrice: bHi, msbLabel: "MSB \(fmtPrice(bHi, isBTC: isBTC))", msbDashed: false,
                            zoneStartTime: bars[max(flushLowIdx, hlIdx - 2)].time, zoneEndTime: projEndTime,
                            zoneLow: hlVal, zoneHigh: zHi,
                            zoneLabel: smt ? "Demand · SMT" : "Demand · 高底", isDemandZone: true,
                            entryTime: bars[hlIdx].time, entryPrice: hlVal,
                            entryLabel: smt ? "② SMT高底 \(fmtPrice(hlVal, isBTC: isBTC))" : "② 二探高底 \(fmtPrice(hlVal, isBTC: isBTC))",
                            targetTime: nowTime, targetPrice: nowPrice,
                            targetLabel: String(format: "实时 %@ (+%.1f%%)", fmtPrice(nowPrice, isBTC: isBTC), upPct),
                            isProjectedTarget: true,
                            showMidLine: nowPrice < mid, midStartTime: wk.readyTime, midEndTime: projEndTime, midPrice: mid
                        )
                        let radar = PlaybookLiveRadar(
                            weekKey: wk.weekKey, kind: .m4a, stage: .active,
                            badgeText: badge,
                            headline: smt ? "SMT 龙头强于 BTC · 已破 MSB 启动" : "急跌清算二探高底 · 已破 MSB 确认",
                            triggerDetail: "已破 MSB \(fmtPrice(bHi, isBTC: isBTC)) · 回踩 Demand \(fmtPrice(hlVal, isBTC: isBTC))–\(fmtPrice(zHi, isBTC: isBTC))",
                            riskTargetDetail: "硬止损 < \(fmtPrice(hlVal, isBTC: isBTC)) · 看起跌平台 \(fmtPrice(preFlushHigh, isBTC: isBTC))",
                            warningNote: nil, isLong: true
                        )
                        return (ann, radar)
                    } else if smt {
                        // Leader showing SMT Higher Low while waiting for MSB break!
                        let ann = PlaybookWeekAnnotation(
                            weekKey: wk.weekKey, isLiveWeek: true, kind: .m4a, isLong: true, stage: .watching,
                            badgeText: "酝酿 · M4-A SMT龙头", movePct: 0,
                            originTime: bars[flushLowIdx].time, originPrice: flushLow,
                            originLabel: "① 清算低 \(fmtPrice(flushLow, isBTC: isBTC))",
                            msbStartTime: bars[bounceHiIdx].time, msbEndTime: projEndTime,
                            msbPrice: bHi, msbLabel: "待破 MSB \(fmtPrice(bHi, isBTC: isBTC))", msbDashed: true,
                            zoneStartTime: bars[max(flushLowIdx, hlIdx - 1)].time, zoneEndTime: projEndTime,
                            zoneLow: hlVal, zoneHigh: hlVal + (bHi - hlVal) * 0.35,
                            zoneLabel: "SMT 高底", isDemandZone: true,
                            entryTime: bars[hlIdx].time, entryPrice: hlVal,
                            entryLabel: "② SMT高底 \(fmtPrice(hlVal, isBTC: isBTC))",
                            targetTime: nil, targetPrice: nil, targetLabel: nil, isProjectedTarget: true,
                            showMidLine: false, midStartTime: wk.readyTime, midEndTime: projEndTime, midPrice: mid
                        )
                        let radar = PlaybookLiveRadar(
                            weekKey: wk.weekKey, kind: .m4a, stage: .watching,
                            badgeText: "M4-A SMT观察",
                            headline: "大盘二探创低 · 本币拒跌走 SMT 高底",
                            triggerDetail: "触发条件：1H 收盘率先站破 \(fmtPrice(bHi, isBTC: isBTC)) (MSB)",
                            riskTargetDetail: "若破位：止损 < \(fmtPrice(hlVal, isBTC: isBTC)) · 看 \(fmtPrice(preFlushHigh, isBTC: isBTC))",
                            warningNote: "强弱背离已现 · 等 1H 实体破 MSB 再右侧介入", isLong: true
                        )
                        return (ann, radar)
                    }
                }
            }

            // M4-B: Leader First to Reclaim 1H Cloud while BTC is still under red cloud after panic flush
            if !isBTC, let btcIdx = btcIdxMap[nowTime], btcIdx < btcEma20.count, btcIdx < btcEma50.count {
                let btcUnderRedCloud = btcEma20[btcIdx] < btcEma50[btcIdx] && btcBars[btcIdx].close < btcEma50[btcIdx]
                let leaderAboveCloud = nowPrice > max(ema20[closedEndIdx], ema50[closedEndIdx])
                let wasBelowCloud = bars[flushLowIdx].close < min(ema20[flushLowIdx], ema50[flushLowIdx])
                if btcUnderRedCloud && leaderAboveCloud && wasBelowCloud {
                    let upPct = (nowPrice - flushLow) / max(flushLow, 1e-9) * 100.0
                    let cloudTop = max(ema20[closedEndIdx], ema50[closedEndIdx])
                    let ann = PlaybookWeekAnnotation(
                        weekKey: wk.weekKey, isLiveWeek: true, kind: .m4b, isLong: true, stage: .active,
                        badgeText: "实时 · M4-B 抢跑站云", movePct: upPct,
                        originTime: bars[flushLowIdx].time, originPrice: flushLow,
                        originLabel: "① 清算低 \(fmtPrice(flushLow, isBTC: isBTC))",
                        msbStartTime: bars[max(flushLowIdx, closedEndIdx - 8)].time, msbEndTime: projEndTime,
                        msbPrice: cloudTop, msbLabel: "站回1H云带", msbDashed: false,
                        zoneStartTime: bars[max(flushLowIdx, closedEndIdx - 4)].time, zoneEndTime: projEndTime,
                        zoneLow: min(ema20[closedEndIdx], ema50[closedEndIdx]), zoneHigh: cloudTop,
                        zoneLabel: "Demand · 1H云", isDemandZone: true,
                        entryTime: nowTime, entryPrice: nowPrice, entryLabel: "③ 抢跑站云 \(fmtPrice(nowPrice, isBTC: isBTC))",
                        targetTime: nowTime, targetPrice: nowPrice, targetLabel: nil, isProjectedTarget: true,
                        showMidLine: false, midStartTime: wk.readyTime, midEndTime: projEndTime, midPrice: mid
                    )
                    let radar = PlaybookLiveRadar(
                        weekKey: wk.weekKey, kind: .m4b, stage: .active,
                        badgeText: "M4-B 抢跑龙头",
                        headline: "BTC 仍在红云水下 · 本币率先站回 1H 云带",
                        triggerDetail: "回踩 1H 云带 \(fmtPrice(min(ema20[closedEndIdx], ema50[closedEndIdx]), isBTC: isBTC))–\(fmtPrice(cloudTop, isBTC: isBTC)) 承接做多",
                        riskTargetDetail: "硬止损 < 云带下沿 / 针尖 \(fmtPrice(flushLow, isBTC: isBTC))",
                        warningNote: nil, isLong: true
                    )
                    return (ann, radar)
                }
            }
        }

        // ---- B. Check M2-A (Live 4H Main Resistance Trendline Break -> Retest -> Micro-MSB) & M2-D (Fakeout Back Below) ----
        if includeM2M4, let tl = activeResistanceTL(at: nowTime, in: trendlines, graceSec: max(24 * 3600.0, nowTime - wk.readyTime + 24 * 3600.0)) {
            // Scan bars in current week for first 1H close above this 4H trendline
            var firstBreakIdx: Int? = nil
            for i in r0...closedEndIdx {
                if bars[i].time >= tl.bornTime && bars[i].close > tl.price(at: bars[i].time) * 1.0015 {
                    firstBreakIdx = i
                    break
                }
            }
            if let bi = firstBreakIdx {
                let tlNow = tl.price(at: nowTime)
                var postHigh = bars[bi].high
                var postHighIdx = bi
                var retestIdx: Int? = nil
                var retestLow = Double.greatestFiniteMagnitude
                var microMsbBrkIdx: Int? = nil

                if bi < closedEndIdx {
                    for k in (bi + 1)...closedEndIdx {
                        let tlp = tl.price(at: bars[k].time)
                        if retestIdx == nil && bars[k].low <= tlp * 1.016 && bars[k].close >= tlp * 0.993 {
                            retestIdx = k
                            retestLow = bars[k].low
                        } else if let ri = retestIdx {
                            if bars[k].low < retestLow && bars[k].close >= tlp * 0.993 {
                                retestLow = bars[k].low; retestIdx = k
                            }
                            if k > ri && microMsbBrkIdx == nil && bars[k].close > postHigh {
                                microMsbBrkIdx = k
                            }
                        }
                        if retestIdx == nil && bars[k].high > postHigh {
                            postHigh = bars[k].high; postHighIdx = k
                        }
                    }
                }

                // M2-D Fakeout: broke above 4H resistance earlier this week, but now closed back BELOW trendline!
                if nowPrice < tlNow * 0.994 && nowPrice < bars[bi].low {
                    let dropPct = (postHigh - nowPrice) / max(postHigh, 1e-9) * 100.0
                    let ann = PlaybookWeekAnnotation(
                        weekKey: wk.weekKey, isLiveWeek: true, kind: .m2d, isLong: false, stage: .trap,
                        badgeText: "M2-D 假破4H线", movePct: dropPct,
                        originTime: bars[postHighIdx].time, originPrice: postHigh,
                        originLabel: "① 假破4H线 \(fmtPrice(postHigh, isBTC: isBTC))",
                        msbStartTime: bars[bi].time, msbEndTime: projEndTime,
                        msbPrice: bars[bi].low, msbLabel: "跌回线下 \(fmtPrice(bars[bi].low, isBTC: isBTC))", msbDashed: false,
                        zoneStartTime: bars[bi].time, zoneEndTime: projEndTime,
                        zoneLow: min(bars[bi].low, tlNow), zoneHigh: postHigh,
                        zoneLabel: "Supply · 假突破", isDemandZone: false,
                        entryTime: nil, entryPrice: nil, entryLabel: nil,
                        targetTime: nowTime, targetPrice: nowPrice,
                        targetLabel: String(format: "实时 %@ (-%.1f%%)", fmtPrice(nowPrice, isBTC: isBTC), dropPct),
                        isProjectedTarget: true,
                        showMidLine: false, midStartTime: wk.readyTime, midEndTime: projEndTime, midPrice: mid
                    )
                    let radar = PlaybookLiveRadar(
                        weekKey: wk.weekKey, kind: .m2d, stage: .trap,
                        badgeText: "M2-D 假破线陷阱",
                        headline: "4H 压力线突破失败 · 已跌回斜线下方",
                        triggerDetail: "破线高点 \(fmtPrice(postHigh, isBTC: isBTC)) 转强压 · 跌破起冲点 \(fmtPrice(bars[bi].low, isBTC: isBTC))",
                        riskTargetDetail: "空头止损 > \(fmtPrice(postHigh, isBTC: isBTC)) · 下看 MonL \(fmtPrice(ml, isBTC: isBTC))",
                        warningNote: "M2-D 假突破形态 · 严禁追多或扛多单！", isLong: false
                    )
                    // Only return M2-D directly if price didn't already establish an even cleaner M1-D; fall through if MonH swept
                    if postHigh < mh * 0.999 {
                        return (ann, radar)
                    }
                } else if nowPrice >= tlNow * 0.993 {
                    // Valid M2-A progression above 4H resistance trendline!
                    if let bk = microMsbBrkIdx, let ri = retestIdx {
                        let upPct = (nowPrice - retestLow) / max(retestLow, 1e-9) * 100.0
                        let ann = PlaybookWeekAnnotation(
                            weekKey: wk.weekKey, isLiveWeek: true, kind: .m2a, isLong: true, stage: .active,
                            badgeText: "实时 · M2-A 破线启动", movePct: upPct,
                            originTime: bars[bi].time, originPrice: tl.price(at: bars[bi].time),
                            originLabel: "① 破4H压线 \(fmtPrice(tl.price(at: bars[bi].time), isBTC: isBTC))",
                            msbStartTime: bars[postHighIdx].time, msbEndTime: min(projEndTime, bars[bk].time + 10 * 3600),
                            msbPrice: postHigh, msbLabel: "Micro-MSB \(fmtPrice(postHigh, isBTC: isBTC))", msbDashed: false,
                            zoneStartTime: bars[bi].time, zoneEndTime: projEndTime,
                            zoneLow: retestLow, zoneHigh: max(postHigh, retestLow * 1.01),
                            zoneLabel: "Demand · 线上蓄势", isDemandZone: true,
                            entryTime: bars[ri].time, entryPrice: retestLow,
                            entryLabel: "③ 线上回踩 \(fmtPrice(retestLow, isBTC: isBTC))",
                            targetTime: nowTime, targetPrice: nowPrice,
                            targetLabel: String(format: "实时 %@ (+%.1f%%)", fmtPrice(nowPrice, isBTC: isBTC), upPct),
                            isProjectedTarget: true,
                            showMidLine: false, midStartTime: wk.readyTime, midEndTime: projEndTime, midPrice: mid
                        )
                        let radar = PlaybookLiveRadar(
                            weekKey: wk.weekKey, kind: .m2a, stage: .active,
                            badgeText: "M2-A 蓄势启动",
                            headline: "4H 压力线回踩蓄势 → Micro-MSB 启动多",
                            triggerDetail: "已破 Micro-MSB \(fmtPrice(postHigh, isBTC: isBTC)) · 线上支撑 \(fmtPrice(tlNow, isBTC: isBTC))",
                            riskTargetDetail: "硬止损 < 回踩低点 \(fmtPrice(retestLow, isBTC: isBTC))",
                            warningNote: nil, isLong: true
                        )
                        return (ann, radar)
                    } else {
                        let hasRetest = (retestIdx != nil)
                        let ann = PlaybookWeekAnnotation(
                            weekKey: wk.weekKey, isLiveWeek: true, kind: .m2a, isLong: true, stage: .watching,
                            badgeText: hasRetest ? "酝酿 · M2-A 等Micro-MSB" : "酝酿 · M2-A 破线不追", movePct: 0,
                            originTime: bars[bi].time, originPrice: tl.price(at: bars[bi].time),
                            originLabel: "① 破4H线 \(fmtPrice(tl.price(at: bars[bi].time), isBTC: isBTC))",
                            msbStartTime: bars[postHighIdx].time, msbEndTime: projEndTime,
                            msbPrice: postHigh, msbLabel: "待破 Micro-MSB \(fmtPrice(postHigh, isBTC: isBTC))", msbDashed: true,
                            zoneStartTime: bars[bi].time, zoneEndTime: projEndTime,
                            zoneLow: tlNow * 0.995, zoneHigh: tlNow * 1.012,
                            zoneLabel: "线上蓄势区", isDemandZone: true,
                            entryTime: retestIdx.map { bars[$0].time }, entryPrice: hasRetest ? retestLow : nil,
                            entryLabel: hasRetest ? "② 回踩贴线 \(fmtPrice(retestLow, isBTC: isBTC))" : nil,
                            targetTime: nil, targetPrice: nil, targetLabel: nil, isProjectedTarget: true,
                            showMidLine: false, midStartTime: wk.readyTime, midEndTime: projEndTime, midPrice: mid
                        )
                        let radar = PlaybookLiveRadar(
                            weekKey: wk.weekKey, kind: .m2a, stage: .watching,
                            badgeText: hasRetest ? "M2-A 回踩等MSB" : "M2-A 线上观察",
                            headline: hasRetest ? "已完成线上回踩 · 等破 Micro-MSB" : "4H 压力线第一脚破位 · 破线不追高",
                            triggerDetail: "观察回踩斜线 \(fmtPrice(tlNow, isBTC: isBTC)) → 站破 \(fmtPrice(postHigh, isBTC: isBTC)) 启动",
                            riskTargetDetail: "跌回斜线 \(fmtPrice(tlNow * 0.994, isBTC: isBTC)) 下方转 M2-D 假突破",
                            warningNote: hasRetest ? "线上蓄势完毕 · 等待 1H 收盘站破 Micro-MSB" : "第一脚破线严禁追高 · 谨防回落演变为假突破", isLong: true
                        )
                        return (ann, radar)
                    }
                }
            }
        }

        // ---- C. Causal M1-C / M1-D Tracker (Exact Phase 1 Core Logic) ----
        struct M1Tracker {
            var active: Bool = false
            var isLong: Bool = false
            var sweepIdx: Int = 0
            var sweepPrice: Double = 0
            var swept1618: Bool = false
            var msbIdx: Int = 0
            var msbPrice: Double = 0
            var msbConfirmedIdx: Int? = nil
            var retestedIdx: Int? = nil
            var retestedPrice: Double? = nil
            var invalidated: Bool = false
        }

        var shortM1 = M1Tracker(isLong: false)
        var longM1 = M1Tracker(isLong: true)

        for i in r0...closedEndIdx {
            let b = bars[i]

            if b.high >= mh * 0.999 {
                if !shortM1.active || shortM1.invalidated {
                    shortM1 = M1Tracker(
                        active: true, isLong: false, sweepIdx: i, sweepPrice: b.high,
                        swept1618: b.high >= p16 * 0.998
                    )
                    let lb0 = max(r0, i - 8)
                    var src = lb0
                    for k in lb0...i where bars[k].low < bars[src].low { src = k }
                    shortM1.msbIdx = src
                    shortM1.msbPrice = min(bars[src].low, mh * 0.997)
                } else if shortM1.msbConfirmedIdx == nil {
                    if b.high > shortM1.sweepPrice {
                        shortM1.sweepPrice = b.high; shortM1.sweepIdx = i
                        if b.high >= p16 * 0.998 { shortM1.swept1618 = true }
                    }
                } else if b.high > shortM1.sweepPrice * 1.0015 {
                    shortM1.invalidated = true
                }
            }
            if shortM1.active && !shortM1.invalidated {
                if shortM1.msbConfirmedIdx == nil && i > shortM1.sweepIdx {
                    if b.close < mh && b.close < shortM1.msbPrice {
                        shortM1.msbConfirmedIdx = i
                    }
                } else if let cIdx = shortM1.msbConfirmedIdx, i > cIdx {
                    if b.high > shortM1.sweepPrice * 1.0015 {
                        shortM1.invalidated = true
                    } else if shortM1.retestedIdx == nil {
                        let supplyLo = max(shortM1.msbPrice, mh - wk.span * 0.15)
                        if b.high >= supplyLo && b.close <= shortM1.sweepPrice {
                            shortM1.retestedIdx = i; shortM1.retestedPrice = b.high
                        }
                    }
                }
            }

            if b.low <= ml * 1.001 {
                if !longM1.active || longM1.invalidated {
                    longM1 = M1Tracker(
                        active: true, isLong: true, sweepIdx: i, sweepPrice: b.low,
                        swept1618: b.low <= m16 * 1.002
                    )
                    let lb0 = max(r0, i - 8)
                    var src = lb0
                    for k in lb0...i where bars[k].high > bars[src].high { src = k }
                    longM1.msbIdx = src
                    longM1.msbPrice = max(bars[src].high, ml * 1.003)
                } else if longM1.msbConfirmedIdx == nil {
                    if b.low < longM1.sweepPrice {
                        longM1.sweepPrice = b.low; longM1.sweepIdx = i
                        if b.low <= m16 * 1.002 { longM1.swept1618 = true }
                    }
                } else if b.low < longM1.sweepPrice * 0.9985 {
                    longM1.invalidated = true
                }
            }
            if longM1.active && !longM1.invalidated {
                if longM1.msbConfirmedIdx == nil && i > longM1.sweepIdx {
                    if b.close > ml && b.close > longM1.msbPrice {
                        longM1.msbConfirmedIdx = i
                    }
                } else if let cIdx = longM1.msbConfirmedIdx, i > cIdx {
                    if b.low < longM1.sweepPrice * 0.9985 {
                        longM1.invalidated = true
                    } else if longM1.retestedIdx == nil {
                        let demandHi = min(longM1.msbPrice, ml + wk.span * 0.15)
                        if b.low <= demandHi && b.close >= longM1.sweepPrice {
                            longM1.retestedIdx = i; longM1.retestedPrice = b.low
                        }
                    }
                }
            }
        }

        let validShortM1 = shortM1.active && !shortM1.invalidated && shortM1.msbConfirmedIdx != nil
        let validLongM1 = longM1.active && !longM1.invalidated && longM1.msbConfirmedIdx != nil

        if validShortM1 && (!validLongM1 || (shortM1.msbConfirmedIdx ?? 0) >= (longM1.msbConfirmedIdx ?? 0)) {
            let st: PlaybookLiveStage = (shortM1.retestedIdx != nil || nowPrice < ml) ? .active : .msbConfirmed
            let tag = shortM1.swept1618 ? "+1.618" : "MonH"
            let dropPct = max(0, (shortM1.sweepPrice - nowPrice) / shortM1.sweepPrice * 100.0)
            let zHi = shortM1.sweepPrice
            let zLo = max(shortM1.msbPrice, mh - wk.span * 0.12)
            let targetP = nowPrice > mid ? mid : (nowPrice > ml ? ml : m16)
            let targetName = nowPrice > mid ? "目标 Mid" : (nowPrice > ml ? "目标 MonL" : "已破 -1.618")

            let alsoFakeout: Bool = {
                guard let tl = activeResistanceTL(at: bars[shortM1.sweepIdx].time, in: trendlines) else { return false }
                return shortM1.sweepPrice > tl.price(at: bars[shortM1.sweepIdx].time) * 1.002 && nowPrice < tl.price(at: nowTime)
            }()

            let ann = PlaybookWeekAnnotation(
                weekKey: wk.weekKey, isLiveWeek: true, kind: .m1d, isLong: false, stage: st,
                badgeText: alsoFakeout ? "实时 · M1-D+M2-D 空" : "实时 · M1-D 扫\(tag)空", movePct: dropPct,
                originTime: bars[shortM1.sweepIdx].time, originPrice: shortM1.sweepPrice,
                originLabel: alsoFakeout ? "① 扫\(tag)+假破线 \(fmtPrice(shortM1.sweepPrice, isBTC: isBTC))" : "① 扫破 \(tag) \(fmtPrice(shortM1.sweepPrice, isBTC: isBTC))",
                msbStartTime: bars[shortM1.msbIdx].time, msbEndTime: min(projEndTime, bars[shortM1.msbConfirmedIdx!].time + 10 * 3600),
                msbPrice: shortM1.msbPrice, msbLabel: "MSB \(fmtPrice(shortM1.msbPrice, isBTC: isBTC))", msbDashed: false,
                zoneStartTime: bars[shortM1.sweepIdx].time, zoneEndTime: projEndTime,
                zoneLow: min(zLo, zHi - wk.span * 0.08), zoneHigh: zHi,
                zoneLabel: "Supply", isDemandZone: false,
                entryTime: shortM1.retestedIdx.map { bars[$0].time },
                entryPrice: shortM1.retestedPrice,
                entryLabel: shortM1.retestedPrice.map { "③ 反抽空点 \(fmtPrice($0, isBTC: isBTC))" },
                targetTime: nowTime, targetPrice: nowPrice,
                targetLabel: String(format: "实时 %@ (-%.1f%%)", fmtPrice(nowPrice, isBTC: isBTC), dropPct),
                isProjectedTarget: true,
                showMidLine: true, midStartTime: wk.readyTime, midEndTime: projEndTime, midPrice: mid
            )
            let warn: String? = (nowPrice < m16) ? "已跌破 -1.618 瀑布段 · 无多头 MSB 严禁左手抄底" : nil
            let trig = st == .msbConfirmed
                ? "等反抽 Supply \(fmtPrice(zLo, isBTC: isBTC))–\(fmtPrice(zHi, isBTC: isBTC))"
                : "MSB \(fmtPrice(shortM1.msbPrice, isBTC: isBTC)) 已确认 · \(targetName) \(fmtPrice(targetP, isBTC: isBTC))"
            let radar = PlaybookLiveRadar(
                weekKey: wk.weekKey, kind: .m1d, stage: st,
                badgeText: alsoFakeout ? "M1-D + M2-D" : "M1-D 扫高空",
                headline: st == .active ? (alsoFakeout ? "扫高 + 假破4H趋势线空 · 运行中" : "M1-D 扫高反转空 · 运行中") : "M1-D MSB 已确认 · 待反抽空",
                triggerDetail: trig,
                riskTargetDetail: "硬止损 > \(fmtPrice(shortM1.sweepPrice, isBTC: isBTC)) · 参考 \(fmtPrice(targetP, isBTC: isBTC))",
                warningNote: warn, isLong: false
            )
            return (ann, radar)
        }

        if validLongM1 {
            let st: PlaybookLiveStage = (longM1.retestedIdx != nil || nowPrice > mh) ? .active : .msbConfirmed
            let tag = longM1.swept1618 ? "-1.618" : "MonL"
            let upPct = max(0, (nowPrice - longM1.sweepPrice) / max(longM1.sweepPrice, 1e-9) * 100.0)
            let zLo = longM1.sweepPrice
            let zHi = min(longM1.msbPrice, ml + wk.span * 0.12)
            let targetP = nowPrice < mid ? mid : (nowPrice < mh ? mh : p16)
            let targetName = nowPrice < mid ? "目标 Mid" : (nowPrice < mh ? "目标 MonH" : "已破 +1.618")

            let ann = PlaybookWeekAnnotation(
                weekKey: wk.weekKey, isLiveWeek: true, kind: .m1c, isLong: true, stage: st,
                badgeText: "实时 · M1-C 扫\(tag)多", movePct: upPct,
                originTime: bars[longM1.sweepIdx].time, originPrice: longM1.sweepPrice,
                originLabel: "① 扫破 \(tag) \(fmtPrice(longM1.sweepPrice, isBTC: isBTC))",
                msbStartTime: bars[longM1.msbIdx].time, msbEndTime: min(projEndTime, bars[longM1.msbConfirmedIdx!].time + 10 * 3600),
                msbPrice: longM1.msbPrice, msbLabel: "MSB \(fmtPrice(longM1.msbPrice, isBTC: isBTC))", msbDashed: false,
                zoneStartTime: bars[longM1.sweepIdx].time, zoneEndTime: projEndTime,
                zoneLow: zLo, zoneHigh: max(zHi, zLo + wk.span * 0.08),
                zoneLabel: "Demand", isDemandZone: true,
                entryTime: longM1.retestedIdx.map { bars[$0].time },
                entryPrice: longM1.retestedPrice,
                entryLabel: longM1.retestedPrice.map { "③ 回踩多点 \(fmtPrice($0, isBTC: isBTC))" },
                targetTime: nowTime, targetPrice: nowPrice,
                targetLabel: String(format: "实时 %@ (+%.1f%%)", fmtPrice(nowPrice, isBTC: isBTC), upPct),
                isProjectedTarget: true,
                showMidLine: true, midStartTime: wk.readyTime, midEndTime: projEndTime, midPrice: mid
            )
            let warn: String? = (nowPrice > p16) ? "已拉过 +1.618 · 无空头 MSB 严禁盲目摸顶" : nil
            let trig = st == .msbConfirmed
                ? "等回踩 Demand \(fmtPrice(zLo, isBTC: isBTC))–\(fmtPrice(zHi, isBTC: isBTC))"
                : "MSB \(fmtPrice(longM1.msbPrice, isBTC: isBTC)) 已确认 · \(targetName) \(fmtPrice(targetP, isBTC: isBTC))"
            let radar = PlaybookLiveRadar(
                weekKey: wk.weekKey, kind: .m1c, stage: st,
                badgeText: "M1-C 扫低多",
                headline: st == .active ? "M1-C 扫低收回多 · 运行中" : "M1-C MSB 已确认 · 待回踩多",
                triggerDetail: trig,
                riskTargetDetail: "硬止损 < \(fmtPrice(longM1.sweepPrice, isBTC: isBTC)) · 参考 \(fmtPrice(targetP, isBTC: isBTC))",
                warningNote: warn, isLong: true
            )
            return (ann, radar)
        }

        // ---- D. Causal M3 Cloud Trend Breakout ----
        if !cloudBull && nowPrice < ml {
            var rejI = r0
            for k in r0...closedEndIdx where bars[k].high > bars[rejI].high { rejI = k }
            let sp = bars[rejI].high
            let pct = max(0, (sp - nowPrice) / max(sp, 1e-9) * 100.0)
            let lb0 = max(r0, closedEndIdx - 12)
            let revMsb = (lb0...closedEndIdx).map { bars[$0].high }.max() ?? ml
            let ann = PlaybookWeekAnnotation(
                weekKey: wk.weekKey, isLiveWeek: true, kind: .m3b, isLong: false, stage: .active,
                badgeText: "实时 · M3-B 红云空", movePct: pct,
                originTime: bars[rejI].time, originPrice: sp,
                originLabel: "① 红云压制 \(fmtPrice(sp, isBTC: isBTC))",
                msbStartTime: bars[max(r0, closedEndIdx - 12)].time, msbEndTime: projEndTime,
                msbPrice: ml, msbLabel: "跌破 MonL", msbDashed: false,
                zoneStartTime: bars[max(r0, rejI - 2)].time, zoneEndTime: bars[min(closedEndIdx, rejI + 6)].time,
                zoneLow: min(ema20[rejI], ema50[rejI], sp * 0.99), zoneHigh: sp,
                zoneLabel: "Supply · 红云", isDemandZone: false,
                entryTime: nil, entryPrice: nil, entryLabel: nil,
                targetTime: nowTime, targetPrice: nowPrice,
                targetLabel: String(format: "实时 %@ (-%.1f%%)", fmtPrice(nowPrice, isBTC: isBTC), pct),
                isProjectedTarget: true,
                showMidLine: false, midStartTime: wk.readyTime, midEndTime: projEndTime, midPrice: mid
            )
            let radar = PlaybookLiveRadar(
                weekKey: wk.weekKey, kind: .m3b, stage: .active,
                badgeText: "M3-B 红云空",
                headline: "1H 红云顺势破 MonL · 空头主导",
                triggerDetail: "顺势只等反抽 1H 红云 \(fmtPrice(ema20[closedEndIdx], isBTC: isBTC))–\(fmtPrice(ema50[closedEndIdx], isBTC: isBTC))",
                riskTargetDetail: "多头止跌需先站破 \(fmtPrice(revMsb, isBTC: isBTC)) (MSB)",
                warningNote: "红云水下 · 未出多头 MSB 严禁左手抄底", isLong: false
            )
            return (ann, radar)
        }

        if cloudBull && nowPrice > mh {
            var supI = r0
            for k in r0...closedEndIdx where bars[k].low < bars[supI].low { supI = k }
            let sp = bars[supI].low
            let pct = max(0, (nowPrice - sp) / max(sp, 1e-9) * 100.0)
            let ann = PlaybookWeekAnnotation(
                weekKey: wk.weekKey, isLiveWeek: true, kind: .m3a, isLong: true, stage: .active,
                badgeText: "实时 · M3-A 绿云多", movePct: pct,
                originTime: bars[supI].time, originPrice: sp,
                originLabel: "① 绿云回踩 \(fmtPrice(sp, isBTC: isBTC))",
                msbStartTime: bars[max(r0, closedEndIdx - 12)].time, msbEndTime: projEndTime,
                msbPrice: mh, msbLabel: "突破 MonH", msbDashed: false,
                zoneStartTime: bars[max(r0, supI - 2)].time, zoneEndTime: bars[min(closedEndIdx, supI + 6)].time,
                zoneLow: sp, zoneHigh: max(ema20[supI], ema50[supI], sp * 1.01),
                zoneLabel: "Demand · 绿云", isDemandZone: true,
                entryTime: nil, entryPrice: nil, entryLabel: nil,
                targetTime: nowTime, targetPrice: nowPrice,
                targetLabel: String(format: "实时 %@ (+%.1f%%)", fmtPrice(nowPrice, isBTC: isBTC), pct),
                isProjectedTarget: true,
                showMidLine: false, midStartTime: wk.readyTime, midEndTime: projEndTime, midPrice: mid
            )
            let radar = PlaybookLiveRadar(
                weekKey: wk.weekKey, kind: .m3a, stage: .active,
                badgeText: "M3-A 绿云多",
                headline: "1H 绿云顺势破 MonH · 多头主导",
                triggerDetail: "顺势等回踩 1H 绿云 \(fmtPrice(ema50[closedEndIdx], isBTC: isBTC))–\(fmtPrice(ema20[closedEndIdx], isBTC: isBTC))",
                riskTargetDetail: "上方参考 +1.618 \(fmtPrice(p16, isBTC: isBTC)) · 跌破云带失效",
                warningNote: "绿云上行段 · 未出空头 MSB 禁止逆势摸顶", isLong: true
            )
            return (ann, radar)
        }

        // ---- E. Watching M1 Sweep ----
        if longM1.active && !longM1.invalidated {
            let tag = longM1.swept1618 ? "-1.618" : "MonL"
            let ann = PlaybookWeekAnnotation(
                weekKey: wk.weekKey, isLiveWeek: true, kind: .m1c, isLong: true, stage: .watching,
                badgeText: "酝酿 · M1-C 等破 MSB", movePct: 0,
                originTime: bars[longM1.sweepIdx].time, originPrice: longM1.sweepPrice,
                originLabel: "① 已扫 \(tag) \(fmtPrice(longM1.sweepPrice, isBTC: isBTC))",
                msbStartTime: bars[longM1.msbIdx].time, msbEndTime: projEndTime,
                msbPrice: longM1.msbPrice, msbLabel: "待破 MSB \(fmtPrice(longM1.msbPrice, isBTC: isBTC))", msbDashed: true,
                zoneStartTime: nil, zoneEndTime: nil, zoneLow: nil, zoneHigh: nil, zoneLabel: nil, isDemandZone: true,
                entryTime: nil, entryPrice: nil, entryLabel: nil,
                targetTime: nil, targetPrice: nil, targetLabel: nil, isProjectedTarget: true,
                showMidLine: true, midStartTime: wk.readyTime, midEndTime: projEndTime, midPrice: mid
            )
            let radar = PlaybookLiveRadar(
                weekKey: wk.weekKey, kind: .m1c, stage: .watching,
                badgeText: "M1-C 酝酿",
                headline: "已扫破 \(tag) · 等待 1H 右侧 MSB",
                triggerDetail: "触发条件：1H 收盘站破 \(fmtPrice(longM1.msbPrice, isBTC: isBTC))",
                riskTargetDetail: "若成立：止损 < \(fmtPrice(longM1.sweepPrice, isBTC: isBTC)) · 看 Mid \(fmtPrice(mid, isBTC: isBTC))",
                warningNote: "尚未收回突破 MSB · 禁止提前左手抄底", isLong: true
            )
            return (ann, radar)
        }

        if shortM1.active && !shortM1.invalidated {
            let tag = shortM1.swept1618 ? "+1.618" : "MonH"
            let ann = PlaybookWeekAnnotation(
                weekKey: wk.weekKey, isLiveWeek: true, kind: .m1d, isLong: false, stage: .watching,
                badgeText: "酝酿 · M1-D 等破 MSB", movePct: 0,
                originTime: bars[shortM1.sweepIdx].time, originPrice: shortM1.sweepPrice,
                originLabel: "① 已扫 \(tag) \(fmtPrice(shortM1.sweepPrice, isBTC: isBTC))",
                msbStartTime: bars[shortM1.msbIdx].time, msbEndTime: projEndTime,
                msbPrice: shortM1.msbPrice, msbLabel: "待破 MSB \(fmtPrice(shortM1.msbPrice, isBTC: isBTC))", msbDashed: true,
                zoneStartTime: nil, zoneEndTime: nil, zoneLow: nil, zoneHigh: nil, zoneLabel: nil, isDemandZone: false,
                entryTime: nil, entryPrice: nil, entryLabel: nil,
                targetTime: nil, targetPrice: nil, targetLabel: nil, isProjectedTarget: true,
                showMidLine: true, midStartTime: wk.readyTime, midEndTime: projEndTime, midPrice: mid
            )
            let radar = PlaybookLiveRadar(
                weekKey: wk.weekKey, kind: .m1d, stage: .watching,
                badgeText: "M1-D 酝酿",
                headline: "已扫破 \(tag) · 等待 1H 空头 MSB",
                triggerDetail: "触发条件：1H 收盘跌破 \(fmtPrice(shortM1.msbPrice, isBTC: isBTC))",
                riskTargetDetail: "若成立：止损 > \(fmtPrice(shortM1.sweepPrice, isBTC: isBTC)) · 看 Mid \(fmtPrice(mid, isBTC: isBTC))",
                warningNote: "尚未跌破起冲点 MSB · 禁止提前摸顶", isLong: false
            )
            return (ann, radar)
        }

        // ---- F. Inside Monday Range ----
        let radar = PlaybookLiveRadar(
            weekKey: wk.weekKey, kind: cloudBull ? .m3a : .m3b, stage: .flat,
            badgeText: "区间观察中",
            headline: "价格在周一区间内 · 1H \(cloudBull ? "绿云偏多" : "红云偏空")",
            triggerDetail: "上盯 MonH \(fmtPrice(mh, isBTC: isBTC)) · 下盯 MonL \(fmtPrice(ml, isBTC: isBTC))",
            riskTargetDetail: "未触边界 / 4H 压力线破位前保持空仓耐心",
            warningNote: nil, isLong: nil
        )
        return (nil, radar)
    }
}

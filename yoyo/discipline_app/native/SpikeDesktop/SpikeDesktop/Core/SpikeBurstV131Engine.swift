import Foundation
import CoreGraphics

// MARK: - SPIKE V13.1 · 回踩再突破 (`spike_burst_v13_1.pine`, 1:1 Pine v6 port)

struct V131TrendPolyline: Equatable {
    let startTime: Double
    let startPrice: Double
    let endTime: Double
    let endPrice: Double
    let isLogScale: Bool
    let isHtf: Bool
    let isJoint: Bool
    let isActive: Bool
    let isDiagnostic: Bool
    let dashed: Bool
    let dotted: Bool
    let lineWidth: CGFloat
    let opacity: Double
    let customColorHex: UInt32? // nil means auto-contrast (black on light / white on dark)

    func price(at t: Double) -> Double {
        let span = endTime - startTime
        guard abs(span) > 1e-6 else { return startPrice }
        let frac = (t - startTime) / span
        if isLogScale && startPrice > 0 && endPrice > 0 {
            return exp(log(startPrice) + (log(endPrice) - log(startPrice)) * frac)
        }
        return startPrice + (endPrice - startPrice) * frac
    }
}

struct V131RetestBox: Equatable {
    let startTime: Double
    let endTime: Double
    let entry: Double
    let stop: Double
    let target3R: Double
    let side: Int
}

struct V131AuxCandles {
    var m5: [Candle] = []
    var m15: [Candle] = []
    var h1: [Candle] = []
    var h4: [Candle] = []
    var d1: [Candle] = []

    static let empty = V131AuxCandles()

    var fingerprint: String {
        "\(m5.count):\(m5.last?.time ?? 0)|\(m15.count):\(m15.last?.time ?? 0)|\(h1.count):\(h1.last?.time ?? 0)|\(h4.count):\(h4.last?.time ?? 0)|\(d1.count):\(d1.last?.time ?? 0)"
    }
}

struct SpikeBurstV131Snapshot: Equatable {
    let fingerprint: String
    let times: [Double]
    let sixMA: BurstSixMASnapshot
    let bb: BurstBBChannelSnapshot
    // Stepline HTF MA filters (15m -> 1H SMA60, 5m -> 15m EMA120)
    let htfFilterLine: [Double]
    let htfFilterTitle: String?
    // Legacy V9 risk & RR boxes
    let visibleProtection: [Double]
    let visibleProtectionArmed: [Bool]
    let visibleInitial: [Double]
    let visibleEntry: [Double]
    let rrGroups: [BurstRRBoxGroup]
    // V12.8 structural stop guidance line
    let v128StructuralStop: [Double]
    // V13.0/13.1 retest risk plots & boxes
    let v130Protection: [Double]
    let v130Entry: [Double]
    let v130WaitingLevel: [Double]
    let v130WaitingExtreme: [Double]
    let v130Boxes: [V131RetestBox]
    // Trendlines (active chart, active HTF, diagnostic, archived breaks & joints)
    let trendlines: [V131TrendPolyline]
    let triangles: [SpikeV9SignalTriangle]
    let labels: [BurstChartLabel]
    let abcMarks: [BurstChartLabel]
    // V12.6 candle coloring (nil = no override; UInt32.max = auto-contrast ink)
    let barColors: [UInt32?]
    let subPane: BurstSubPaneData

    static let empty = SpikeBurstV131Snapshot(
        fingerprint: "",
        times: [],
        sixMA: .empty,
        bb: .empty,
        htfFilterLine: [],
        htfFilterTitle: nil,
        visibleProtection: [],
        visibleProtectionArmed: [],
        visibleInitial: [],
        visibleEntry: [],
        rrGroups: [],
        v128StructuralStop: [],
        v130Protection: [],
        v130Entry: [],
        v130WaitingLevel: [],
        v130WaitingExtreme: [],
        v130Boxes: [],
        trendlines: [],
        triangles: [],
        labels: [],
        abcMarks: [],
        barColors: [],
        subPane: .empty
    )

    var isEmpty: Bool { times.isEmpty }
}

enum SpikeBurstV131Engine {
    static let bullHex: UInt32 = 0x008F82
    static let bearHex: UInt32 = 0xD34B66
    static let goldHex: UInt32 = 0xAD7B29
    static let blueHex: UInt32 = 0x4679C9
    /// Sentinel color hex meaning "adaptive auto-contrast ink (black on light canvas, white on dark canvas)".
    static let autoContrastSentinel: UInt32 = 0xFEFFFFFF

    /// Resolves the Pine `f_v11_autoHtf()` target seconds & label for a given chart period.
    static func autoHtfSpec(for period: CandlePeriod) -> (seconds: Double, label: String, fetchBase: CandlePeriod?) {
        let s = Int(period.seconds)
        if s <= 60 { return (300, "5m", .m5) }
        if s <= 300 { return (900, "15m", .m15) }
        if s <= 900 { return (3600, "1h", .h1) }
        if s <= 1800 { return (7200, "2h", .h1) } // 2H aggregated from 1H
        if s <= 3600 { return (14400, "4h", .h4) }
        if s <= 14400 { return (86400, "1D", .d1) }
        if s <= 86400 { return (604800, "1W", .d1) } // 1W aggregated from 1D
        return (0, "—", nil)
    }

    static func tfLabel(seconds: Double) -> String {
        let s = Int(round(seconds))
        guard s > 0 else { return "—" }
        if s % 604800 == 0 { return "\(s / 604800)W" }
        if s % 86400 == 0 { return "\(s / 86400)D" }
        if s % 3600 == 0 { return "\(s / 3600)h" }
        return "\(max(1, s / 60))m"
    }

    /// Returns which auxiliary timeframes `ChartTabState` should fetch for V13.1 on the given chart period.
    static func requiredAuxPeriods(for period: CandlePeriod, settings: SpikeBurstV131Settings) -> Set<CandlePeriod> {
        var req: Set<CandlePeriod> = []
        if period == .m15 && settings.useH1Sma60 { req.insert(.h1) }
        if period == .m5 && settings.useM15Ema120 { req.insert(.m15) }
        let pMin = Int(round(period.seconds / 60.0))
        if settings.v128Enabled && settings.mode == .legacy && pMin <= 60 && 60 % max(1, pMin) == 0 && period != .h1 {
            req.insert(.h1)
        }
        if settings.v10Enabled && settings.sourceMode != .chartOnly {
            if settings.autoHtf {
                if let base = autoHtfSpec(for: period).fetchBase, base != period {
                    req.insert(base)
                }
            } else if settings.manualHtfPeriod.seconds > period.seconds {
                req.insert(settings.manualHtfPeriod)
            }
        }
        return req
    }

    // MARK: - Internal V10 Trendline Structures

    private struct V10Line {
        var uid: Int = 0
        var ax: Int
        var ap: Double
        var bx: Int
        var bp: Double
        var cx: Int
        var cp: Double
        var wave: Double = 0
        var fit: Double = 0
        var score: Double = 0
        var born: Int
        var phase: Int = 1 // 1=active, 2=broken, 3=stopped/expired
        var above: Int = 0
        var stopped: Int? = nil
        var source: Int = 0 // 0=full wick, 1=soft/body
        var kind: Int = 0   // 0=3 major pivots, 1=major A/B + local C
        var confirmedTime: Double = 0
        var brokenBar: Int? = nil
        var usable: Bool = false
        var joined: Bool = false
        var spikeBar: Int? = nil
        var parentHigh: Double = Double.nan
        var parentLow: Double = Double.nan

        func at(_ targetBar: Int, isLog: Bool) -> Double {
            let denom = Double(bx - ax)
            guard abs(denom) > 1e-9 else { return ap }
            let frac = Double(targetBar - ax) / denom
            if isLog && ap > 0 && bp > 0 {
                return exp(log(ap) + (log(bp) - log(ap)) * frac)
            }
            return ap + (bp - ap) * frac
        }
    }

    private struct V12HeldHtf {
        let axT: Double
        let ap: Double
        let bxT: Double
        let bp: Double
        let cxT: Double
        let cp: Double
        let bornT: Double
        let breakTime: Double
        let visibleBar: Int
        let source: Int
    }

    private struct HtfStepOutput {
        let closeTime: Double
        let bTime: Double?
        let bCloseTime: Double?
        let bAxT: Double?
        let bAp: Double
        let bBxT: Double?
        let bBp: Double
        let bCxT: Double?
        let bCp: Double
        let bBornT: Double?
        let bSource: Int
        let aAxT: Double?
        let aAp: Double
        let aBxT: Double?
        let aBp: Double
        let aCxT: Double?
        let aCp: Double
    }

    private struct SignalDrawingRecord {
        var trend: V131TrendPolyline
        var tag: BurstChartLabel?
        var marks: [BurstChartLabel]
        let breakContext: Int // 0=joint, 1=chart break, 2=htf break
        let pivotB: Int64
        let pivotPrice: Double
        let firstBreak: Int
        var breakCount: Int
        let breakCaption: String
        let regionStart: Double
        let regionEnd: Double
        let regionPrice: Double
        let regionBand: Double
    }

    private struct V130Candidate {
        let anchor: Int
        let anchorTime: Double
        let side: Int
        let level: Double
        let stop: Double
        var stage: Int = 0 // 0=breakout, 1=retest, 2=rebreak
        var extreme: Double = Double.nan
        var breakout: Int? = nil
        var retest: Int? = nil
    }

    // MARK: - HTF Filter Helpers (1:1 `f_h1Sma60` & `f_m15Ema120`)

    private static func computeConfirmedH1Sma60(h1Bars: [Candle], chartBars: [Candle], cutoffTime: Double?) -> [Double] {
        let n = chartBars.count
        var out = Array(repeating: Double.nan, count: n)
        let src: [Candle] = {
            guard let c = cutoffTime else { return h1Bars }
            return h1Bars.filter { $0.time + 3600.0 <= c + 1.0 }
        }()
        guard src.count >= 60 else { return out }
        let closes = src.map(\.close)
        let sma60 = SpikeIndicatorMath.sma(closes, length: 60)
        // Map closeTime -> confirmed sma60 (strictly matching `h1SmaCloseTime == time("60")`)
        var byCloseTime: [Int64: Double] = [:]
        var contiguous = 0
        for i in 0..<src.count {
            let b = src[i]
            let valid = SpikeIndicatorMath.isValidBar(b) && b.volume.isFinite && b.volume >= 0
            if !valid {
                contiguous = 0
            } else if i > 0 && abs((b.time - src[i - 1].time) - 3600.0) <= 1.0 {
                contiguous += 1
            } else {
                contiguous = 1
            }
            if contiguous >= 60 && sma60[i].isFinite && sma60[i] > 0 {
                let closeKey = Int64(round(b.time + 3600.0))
                byCloseTime[closeKey] = sma60[i]
            }
        }
        for i in 0..<n {
            let h1BucketStart = Int64(floor(chartBars[i].time / 3600.0)) * 3600
            if let v = byCloseTime[h1BucketStart] {
                out[i] = v
            }
        }
        return out
    }

    private static func computeConfirmedM15Ema120(m15Bars: [Candle], chartBars: [Candle], cutoffTime: Double?) -> [Double] {
        let n = chartBars.count
        var out = Array(repeating: Double.nan, count: n)
        let src: [Candle] = {
            guard let c = cutoffTime else { return m15Bars }
            return m15Bars.filter { $0.time + 900.0 <= c + 1.0 }
        }()
        guard !src.isEmpty else { return out }
        var byCloseTime: [Int64: Double] = [:]
        var contiguous = 0
        var avg = Double.nan
        let alpha = 2.0 / 121.0
        for i in 0..<src.count {
            let b = src[i]
            let valid = SpikeIndicatorMath.isValidBar(b) && b.volume.isFinite && b.volume >= 0
            if !valid {
                contiguous = 0
                avg = Double.nan
            } else if i > 0 && abs((b.time - src[i - 1].time) - 900.0) <= 1.0 {
                contiguous += 1
                avg = alpha * b.close + (1.0 - alpha) * avg
            } else {
                contiguous = 1
                avg = b.close
            }
            if contiguous >= 1200 && avg.isFinite && avg > 0 {
                let closeKey = Int64(round(b.time + 900.0))
                byCloseTime[closeKey] = avg
            }
        }
        for i in 0..<n {
            let m15BucketStart = Int64(floor(chartBars[i].time / 900.0)) * 900
            if let v = byCloseTime[m15BucketStart] {
                out[i] = v
            }
        }
        return out
    }

    // MARK: - Shared V10/V12 Trendline Geometry Helpers

    private static func timePrice(ta: Double, pa: Double, tb: Double, pb: Double, t: Double, isLog: Bool) -> Double {
        let span = tb - ta
        guard abs(span) > 1e-6 else { return pa }
        let frac = (t - ta) / span
        if isLog && pa > 0 && pb > 0 {
            return exp(log(pa) + (log(pb) - log(pa)) * frac)
        }
        return pa + (pb - pa) * frac
    }

    private static func v10Bucket(span: Int, v10Span: Int) -> Int {
        span < v10Span * 2 ? 0 : (span < v10Span * 4 ? 1 : 2)
    }

    private static func v10Rank(bag: inout [V10Line], item: V10Line, v10Span: Int) {
        let bucket = v10Bucket(span: item.cx - item.ax, v10Span: v10Span)
        var count = 0
        var worst: Int? = nil
        var worstScore = -1.0
        for idx in 0..<bag.count {
            let old = bag[idx]
            if v10Bucket(span: old.cx - old.ax, v10Span: v10Span) == bucket {
                count += 1
                if old.score > worstScore {
                    worst = idx
                    worstScore = old.score
                }
            }
        }
        if count < 4 {
            bag.append(item)
        } else if let w = worst, item.score < worstScore {
            bag[w] = item
        }
    }

    private static func v10Same(
        first: V10Line,
        second: V10Line,
        barIdx: Int,
        atrBars: [Double],
        tick: Double,
        v10Gap: Int,
        v10Touch: Double,
        isLog: Bool
    ) -> Bool {
        if first.ax == second.ax && first.bx == second.bx
            && abs(first.ap - second.ap) < tick * 0.5
            && abs(first.bp - second.bp) < tick * 0.5 {
            return true
        }
        let leftEdge = max(first.ax, second.ax)
        let rightEdge = min(first.cx, second.cx)
        guard rightEdge - leftEdge >= v10Gap else { return false }
        let leftAtr = (leftEdge >= 0 && leftEdge < atrBars.count && atrBars[leftEdge].isFinite) ? atrBars[leftEdge] : tick
        let rightAtr = (rightEdge >= 0 && rightEdge < atrBars.count && atrBars[rightEdge].isFinite) ? atrBars[rightEdge] : tick
        let nowAtr = (barIdx >= 0 && barIdx < atrBars.count && atrBars[barIdx].isFinite) ? atrBars[barIdx] : tick
        let leftTol = max(tick, v10Touch * 0.5 * leftAtr)
        let rightTol = max(tick, v10Touch * 0.5 * rightAtr)
        let nowTol = max(tick, v10Touch * 0.5 * nowAtr)
        return abs(first.at(leftEdge, isLog: isLog) - second.at(leftEdge, isLog: isLog)) <= leftTol
            && abs(first.at(rightEdge, isLog: isLog) - second.at(rightEdge, isLog: isLog)) <= rightTol
            && abs(first.at(barIdx, isLog: isLog) - second.at(barIdx, isLog: isLog)) <= nowTol
    }

    /// Returns (reason: 0=ok, 1=body, 2=needle, 3=prior break; spikes: Int).
    private static func v10Validate(
        item: V10Line,
        barIdx: Int,
        candles: [Candle],
        atrBars: [Double],
        tick: Double,
        settings: SpikeBurstV131Settings
    ) -> (reason: Int, spikes: Int) {
        var reason = 0
        var spikes = 0
        var prevSpike: Int? = nil
        var aboveRun = 0
        let age = barIdx - item.ax
        let isLog = settings.logScaleLines
        let needleCap = max(settings.needleMax, settings.wickTol)

        for step in 0...age {
            let x = item.ax + step
            guard x >= 0 && x < candles.count else { break }
            let b = candles[x]
            let y = item.at(x, isLog: isLog)
            let rawA = (x < atrBars.count && atrBars[x].isFinite) ? atrBars[x] : tick
            let a = max(rawA, tick)

            if max(b.open, b.close) > y + settings.bodyTol * a + tick * 0.0001 {
                reason = 1; break
            }
            let pierce = (b.high - y) / a
            if pierce > settings.wickTol {
                spikes += 1
                if spikes > settings.maxNeedles || pierce > needleCap || (prevSpike != nil && step - prevSpike! == 1) {
                    reason = 2; break
                }
                prevSpike = step
            }
            aboveRun = (b.close > y + settings.breakBufferAtr * a) ? (aboveRun + 1) : 0
            if aboveRun >= settings.breakConfirmBars {
                reason = 3; break
            }
        }
        return (reason, spikes)
    }

    private static func v10Search(
        xs: [Int], ps: [Double], ats: [Double],
        sourceId: Int,
        barIdx: Int,
        candles: [Candle],
        atrBars: [Double],
        tick: Double,
        periodSec: Double,
        v10Gap: Int,
        v10Span: Int,
        settings: SpikeBurstV131Settings
    ) -> [V10Line] {
        var bag: [V10Line] = []
        let n = xs.count
        guard n >= 3 else { return bag }
        let isLog = settings.logScaleLines
        let c = n - 1
        let cx = xs[c], cp = ps[c], ca = ats[c]
        guard ca > 0 else { return bag }

        let oldest = xs[0]
        let total = cx - oldest
        guard total > 0 else { return bag }
        var suffixLows = Array(repeating: Double.nan, count: total + 1)
        var valley = Double.nan
        for step in 1...total {
            let x = cx - step
            let lo = candles[x].low
            valley = valley.isFinite ? min(valley, lo) : lo
            suffixLows[x - oldest] = valley
        }

        let barClose = candles[barIdx].close
        let confTime = candles[barIdx].time + periodSec

        for a in 0...(n - 3) {
            let ax = xs[a], ap = ps[a], aa = ats[a]
            guard cx - ax >= v10Span && ap > cp else { continue }
            var localBag: [V10Line] = []
            for b in (a + 1)..<c {
                let bx = xs[b], bp = ps[b], ba = ats[b]
                guard bx - ax >= v10Gap && cx - bx >= v10Gap && ap > bp && bp > cp && (ap - bp) >= settings.dropAtr * max(aa, ba) else { continue }
                let cand = V10Line(ax: ax, ap: ap, bx: bx, bp: bp, cx: cx, cp: cp, born: barIdx, source: sourceId, kind: 0, confirmedTime: confTime)
                let atC = cand.at(cx, isLog: isLog)
                let atNow = cand.at(barIdx, isLog: isLog)
                let fit = abs(cp - atC) / ca
                if fit <= settings.touchAtr && atNow > 0 && barClose <= atNow {
                    var item = cand
                    item.fit = fit
                    localBag.append(item)
                }
            }
            if !localBag.isEmpty {
                let len = cx - ax
                var prefix = Array(repeating: Double.nan, count: len + 1)
                var locLow = Double.nan
                if len >= 2 {
                    for step in 1...(len - 1) {
                        let lo = candles[ax + step].low
                        locLow = locLow.isFinite ? min(locLow, lo) : lo
                        prefix[step] = locLow
                    }
                }
                for var item in localBag {
                    let ba = max(atrBars[item.bx].isFinite ? atrBars[item.bx] : tick, tick)
                    let abIdx = item.bx - ax - 1
                    let bcIdx = item.bx + 1 - oldest
                    guard abIdx >= 1 && abIdx < prefix.count && bcIdx >= 0 && bcIdx < suffixLows.count else { continue }
                    let abLow = prefix[abIdx]
                    let bcLow = suffixLows[bcIdx]
                    guard abLow.isFinite && bcLow.isFinite else { continue }
                    let ab = (min(item.ap, item.bp) - abLow) / max(aa, ba)
                    let bc = (min(item.bp, cp) - bcLow) / max(ba, ca)
                    if ab >= settings.pullbackAtr && bc >= settings.pullbackAtr {
                        item.wave = min(ab, bc)
                        item.score = item.fit + 0.20 / (1.0 + item.wave)
                        v10Rank(bag: &bag, item: item, v10Span: v10Span)
                    }
                }
            }
        }
        return bag
    }

    private static func v12SearchLocal(
        xs: [Int], ps: [Double], ats: [Double],
        sourceId: Int,
        cx: Int, cp: Double, ca: Double,
        barIdx: Int,
        candles: [Candle],
        periodSec: Double,
        v10Gap: Int,
        v10Span: Int,
        v12TouchGap: Int,
        settings: SpikeBurstV131Settings
    ) -> [V10Line] {
        var bag: [V10Line] = []
        let n = xs.count
        guard n >= 2 && cp.isFinite && ca.isFinite && ca > 0 else { return bag }
        let isLog = settings.logScaleLines
        let barClose = candles[barIdx].close
        let confTime = candles[barIdx].time + periodSec

        for a in 0..<(n - 1) {
            let ax = xs[a], ap = ps[a], aa = ats[a]
            guard cx - ax >= v10Span && ap > cp else { continue }
            for b in (a + 1)..<n {
                let bx = xs[b], bp = ps[b], ba = ats[b]
                guard bx < cx && bx + settings.rightBars <= barIdx && bx - ax >= v10Gap && cx - bx >= v12TouchGap
                        && ap > bp && bp > cp && (ap - bp) >= settings.dropAtr * max(aa, ba) else { continue }
                var item = V10Line(ax: ax, ap: ap, bx: bx, bp: bp, cx: cx, cp: cp, born: barIdx, source: sourceId, kind: 1, confirmedTime: confTime)
                let atC = item.at(cx, isLog: isLog)
                let atNow = item.at(barIdx, isLog: isLog)
                let fit = abs(cp - atC) / ca
                guard fit <= settings.touchAtr && atNow > 0 && barClose <= atNow else { continue }
                var abLow = Double.nan
                var bcLow = Double.nan
                if ax + 1 <= cx - 1 {
                    for x in (ax + 1)...(cx - 1) {
                        let lo = candles[x].low
                        if x < bx { abLow = abLow.isFinite ? min(abLow, lo) : lo }
                        if x > bx { bcLow = bcLow.isFinite ? min(bcLow, lo) : lo }
                    }
                }
                guard abLow.isFinite && bcLow.isFinite else { continue }
                let abDenom = settings.reboundAtB ? ba : max(aa, ba)
                guard abDenom > 0 && max(ba, ca) > 0 else { continue }
                let ab = (min(ap, bp) - abLow) / abDenom
                let bc = (min(bp, cp) - bcLow) / max(ba, ca)
                if ab >= settings.pullbackAtr && bc >= settings.pullbackAtr {
                    item.fit = fit
                    item.wave = min(ab, bc)
                    item.score = item.fit + 0.20 / (1.0 + item.wave)
                    v10Rank(bag: &bag, item: item, v10Span: v10Span)
                }
            }
        }
        return bag
    }

    /// Returns 1=admitted, 0=duplicate, 2=body, 3=needle, 4=prior break, 5=capacity.
    private static func v10Store(
        pool: inout [V10Line],
        candidate: V10Line,
        barIdx: Int,
        candles: [Candle],
        atrBars: [Double],
        tick: Double,
        v10Gap: Int,
        v10Span: Int,
        settings: SpikeBurstV131Settings
    ) -> Int {
        for known in pool {
            if v10Same(first: known, second: candidate, barIdx: barIdx, atrBars: atrBars, tick: tick, v10Gap: v10Gap, v10Touch: settings.touchAtr, isLog: settings.logScaleLines) {
                return 0
            }
        }
        let val = v10Validate(item: candidate, barIdx: barIdx, candles: candles, atrBars: atrBars, tick: tick, settings: settings)
        if val.reason != 0 { return val.reason + 1 }

        var item = candidate
        item.score += 0.05 * Double(val.spikes)
        let bucket = v10Bucket(span: item.cx - item.ax, v10Span: v10Span)
        var groupCount = 0
        var worstIdx: Int? = nil
        var worstScore = -1.0
        for i in 0..<pool.count {
            let known = pool[i]
            if known.kind == item.kind && known.source == item.source && v10Bucket(span: known.cx - known.ax, v10Span: v10Span) == bucket {
                groupCount += 1
                let pendingPair = known.usable || known.spikeBar != nil
                if !pendingPair && known.score > worstScore {
                    worstIdx = i
                    worstScore = known.score
                }
            }
        }
        var room = groupCount < 2
        if !room, let w = worstIdx, item.score < worstScore {
            pool.remove(at: w)
            room = true
        }
        if room {
            pool.append(item)
            return 1
        }
        return 5
    }

    // MARK: - V11 Higher-Timeframe Line Engine (1:1 `f_v11_lineEngine`)

    private static func runHtfLineEngine(
        htfBars: [Candle],
        htfSec: Double,
        settings: SpikeBurstV131Settings
    ) -> [HtfStepOutput] {
        let n = htfBars.count
        guard n > 0 else { return [] }
        let tick = SpikeIndicatorMath.estimateMintick(candles: htfBars)
        let isLog = settings.logScaleLines
        let v10Gap = max(settings.minGap, settings.rightBars + 1)
        let v10Span = max(settings.minSpan, 2 * v10Gap)
        let v12TouchGap = max(settings.localMinGap, settings.localRight + 1)
        let useRaw = settings.peakMode == .dual || settings.peakMode == .fullWick
        let useSoft = settings.peakMode != .fullWick

        let atrBars = SpikeIndicatorMath.atr(htfBars, length: 14)
        let highs = htfBars.map(\.high)
        var peaks = Array(repeating: Double.nan, count: n)
        for i in 0..<n {
            let b = htfBars[i]
            let bodyTop = max(b.open, b.close)
            peaks[i] = settings.peakMode == .bodyTop ? bodyTop : (atrBars[i].isFinite ? min(b.high, bodyTop + settings.wickCap * atrBars[i]) : b.high)
        }
        let rawPivots = SpikeIndicatorMath.pivotHigh(highs, left: settings.leftBars, right: settings.rightBars)
        let softPivots = SpikeIndicatorMath.pivotHigh(peaks, left: settings.leftBars, right: settings.rightBars)
        let rawTouches = SpikeIndicatorMath.pivotHigh(highs, left: settings.localLeft, right: settings.localRight)
        let softTouches = SpikeIndicatorMath.pivotHigh(peaks, left: settings.localLeft, right: settings.localRight)

        var xs: [Int] = [], ps: [Double] = [], ats: [Double] = []
        var sxs: [Int] = [], sps: [Double] = [], sats: [Double] = []
        var pool: [V10Line] = []
        var segStart = 0

        var bTime: Double? = nil, bCloseTime: Double? = nil
        var bAxT: Double? = nil, bAp = Double.nan
        var bBxT: Double? = nil, bBp = Double.nan
        var bCxT: Double? = nil, bCp = Double.nan
        var bBornT: Double? = nil, bSource = 0

        var out: [HtfStepOutput] = []
        out.reserveCapacity(n)

        func prune(_ ax: inout [Int], _ ap: inout [Double], _ aa: inout [Double], cur: Int) {
            while !ax.isEmpty && (cur - ax[0] > settings.lookback || ax.count > 48) {
                ax.removeFirst(); ap.removeFirst(); aa.removeFirst()
            }
        }

        for i in 0..<n {
            let b = htfBars[i]
            let valid = SpikeIndicatorMath.isValidBar(b)
            let gap = i > 0 && (abs((b.time - htfBars[i - 1].time) - htfSec) > 1.0 || !valid || !SpikeIndicatorMath.isValidBar(htfBars[i - 1]))
            let canRun = valid && !gap && atrBars[i].isFinite && atrBars[i] > 0

            var aAxT: Double? = nil, aAp = Double.nan
            var aBxT: Double? = nil, aBp = Double.nan
            var aCxT: Double? = nil, aCp = Double.nan

            if !canRun {
                xs.removeAll(); ps.removeAll(); ats.removeAll()
                sxs.removeAll(); sps.removeAll(); sats.removeAll()
                pool.removeAll()
                segStart = i
            } else {
                var winnerIdx: Int? = nil
                for k in 0..<pool.count {
                    let y = pool[k].at(i, isLog: isLog)
                    if pool[k].phase == 1 {
                        if i - pool[k].born > settings.life || y <= 0 {
                            pool[k].phase = 3; pool[k].stopped = i
                        } else if i > pool[k].born {
                            pool[k].above = b.close > y + atrBars[i] * settings.breakBufferAtr ? (pool[k].above + 1) : 0
                            if pool[k].above >= settings.breakConfirmBars {
                                pool[k].phase = 2; pool[k].stopped = i; pool[k].brokenBar = i
                                if winnerIdx == nil || pool[k].score < pool[winnerIdx!].score {
                                    winnerIdx = k
                                }
                            }
                        }
                    }
                }
                if let wi = winnerIdx {
                    let w = pool[wi]
                    bTime = b.time
                    bCloseTime = b.time + htfSec
                    bAxT = htfBars[w.ax].time; bAp = w.ap
                    bBxT = htfBars[w.bx].time; bBp = w.bp
                    bCxT = htfBars[w.cx].time; bCp = w.cp
                    bBornT = w.confirmedTime
                    bSource = w.source + 2 * w.kind
                }

                var rawNew = false, softNew = false
                let pivotBar = i - settings.rightBars
                if pivotBar >= 0 && pivotBar - settings.leftBars >= segStart && atrBars[pivotBar].isFinite {
                    let pScale = max(atrBars[pivotBar], tick)
                    if useRaw && rawPivots[i].isFinite {
                        xs.append(pivotBar); ps.append(rawPivots[i]); ats.append(pScale); rawNew = true
                    }
                    if useSoft && softPivots[i].isFinite {
                        sxs.append(pivotBar); sps.append(softPivots[i]); sats.append(pScale); softNew = true
                    }
                }
                prune(&xs, &ps, &ats, cur: i)
                prune(&sxs, &sps, &sats, cur: i)
                pool.removeAll { $0.phase != 1 }

                if rawNew {
                    for cand in v10Search(xs: xs, ps: ps, ats: ats, sourceId: 0, barIdx: i, candles: htfBars, atrBars: atrBars, tick: tick, periodSec: htfSec, v10Gap: v10Gap, v10Span: v10Span, settings: settings) {
                        _ = v10Store(pool: &pool, candidate: cand, barIdx: i, candles: htfBars, atrBars: atrBars, tick: tick, v10Gap: v10Gap, v10Span: v10Span, settings: settings)
                    }
                }
                if softNew {
                    for cand in v10Search(xs: sxs, ps: sps, ats: sats, sourceId: 1, barIdx: i, candles: htfBars, atrBars: atrBars, tick: tick, periodSec: htfSec, v10Gap: v10Gap, v10Span: v10Span, settings: settings) {
                        _ = v10Store(pool: &pool, candidate: cand, barIdx: i, candles: htfBars, atrBars: atrBars, tick: tick, v10Gap: v10Gap, v10Span: v10Span, settings: settings)
                    }
                }

                let touchBar = i - settings.localRight
                if settings.localEnabled && touchBar >= 0 && touchBar - settings.localLeft >= segStart && atrBars[touchBar].isFinite {
                    let tScale = max(atrBars[touchBar], tick)
                    if useRaw && rawTouches[i].isFinite {
                        for cand in v12SearchLocal(xs: xs, ps: ps, ats: ats, sourceId: 0, cx: touchBar, cp: rawTouches[i], ca: tScale, barIdx: i, candles: htfBars, periodSec: htfSec, v10Gap: v10Gap, v10Span: v10Span, v12TouchGap: v12TouchGap, settings: settings) {
                            _ = v10Store(pool: &pool, candidate: cand, barIdx: i, candles: htfBars, atrBars: atrBars, tick: tick, v10Gap: v10Gap, v10Span: v10Span, settings: settings)
                        }
                    }
                    if useSoft && softTouches[i].isFinite {
                        for cand in v12SearchLocal(xs: sxs, ps: sps, ats: sats, sourceId: 1, cx: touchBar, cp: softTouches[i], ca: tScale, barIdx: i, candles: htfBars, periodSec: htfSec, v10Gap: v10Gap, v10Span: v10Span, v12TouchGap: v12TouchGap, settings: settings) {
                            _ = v10Store(pool: &pool, candidate: cand, barIdx: i, candles: htfBars, atrBars: atrBars, tick: tick, v10Gap: v10Gap, v10Span: v10Span, settings: settings)
                        }
                    }
                }

                var best: V10Line? = nil
                for item in pool where item.phase == 1 && b.close <= item.at(i, isLog: isLog) {
                    if best == nil || item.score < best!.score { best = item }
                }
                if let best {
                    aAxT = htfBars[best.ax].time; aAp = best.ap
                    aBxT = htfBars[best.bx].time; aBp = best.bp
                    aCxT = htfBars[best.cx].time; aCp = best.cp
                }
            }

            out.append(HtfStepOutput(
                closeTime: b.time + htfSec,
                bTime: bTime, bCloseTime: bCloseTime,
                bAxT: bAxT, bAp: bAp, bBxT: bBxT, bBp: bBp, bCxT: bCxT, bCp: bCp,
                bBornT: bBornT, bSource: bSource,
                aAxT: aAxT, aAp: aAp, aBxT: aBxT, aBp: aBp, aCxT: aCxT, aCp: aCp
            ))
        }
        return out
    }

    // MARK: - V13.0 Retest Step Function (1:1 `f_v130_step`)

    private static func v130Step(
        stage: Int, extreme: Double, side: Int, level: Double, stop: Double, age: Int,
        open: Double, high: Double, low: Double, close: Double, gap: Bool, rawSide: Int, limit: Int
    ) -> (nextStage: Int, nextExtreme: Double, result: Int) {
        var nextStage = stage
        var nextExtreme = extreme
        var result = 0
        if gap {
            result = 3
        } else if age == 1 && (open <= 0 || Double(side) * (open - stop) <= 0) {
            result = 7
        } else if rawSide == -side {
            result = 4
        } else if (side == 1 ? low <= stop : high >= stop) {
            result = 5
        } else if stage > 0 && Double(side) * (close - level) <= 0 {
            result = 6
        } else if age > limit {
            result = 2
        } else if stage == 0 {
            if Double(side) * (close - level) > 0 {
                nextStage = 1
                nextExtreme = (side == 1) ? high : low
            }
        } else if stage == 1 {
            if (side == 1 ? low <= level : high >= level) {
                nextStage = 2
            } else {
                nextExtreme = (side == 1) ? max(extreme, high) : min(extreme, low)
            }
        } else if Double(side) * (close - extreme) > 0 {
            result = 1
        }
        if result == 0 && age >= limit {
            result = 2
        }
        return (nextStage, nextExtreme, result)
    }

    private static func v130Reason(_ code: Int) -> String {
        switch code {
        case 2: return "24根到期"
        case 3: return "数据断档"
        case 4: return "原始反向信号"
        case 5: return "原止损触及"
        case 6: return "收盘失守原价位"
        case 7: return "原次开风险无效"
        default: return "等待确认"
        }
    }

    // MARK: - Main Compute Entrypoint

    static func compute(
        symbol: String,
        candles: [Candle],
        period: CandlePeriod,
        aux: V131AuxCandles = .empty,
        settings: SpikeBurstV131Settings = .default,
        cutoffTime: Double? = nil,
        isLastBarLive: Bool = false
    ) -> SpikeBurstV131Snapshot {
        let filtered: [Candle] = {
            guard let cutoff = cutoffTime else { return candles }
            return candles.filter { $0.time < cutoff }
        }()
        let n = filtered.count
        guard let first = filtered.first, let last = filtered.last else { return .empty }
        let fp = "\(symbol)|\(n)|\(period.rawValue)|\(first.time)|\(last.time)|\(last.close)|\(last.high)|\(last.low)|\(isLastBarLive)|\(aux.fingerprint)|\(settings.fingerprint)"

        // Effective display toggles (matching Pine compound expressions)
        let v130Retest = (settings.mode == .retest)
        let v130LegacyVisible = !v130Retest || settings.showBaseMarks
        let v126Minimal = settings.minimalMode
        let v10OnlyJoint = settings.onlyJoint && !v126Minimal
        let showMas = settings.showMas || v126Minimal
        let showLabels = settings.showLabels && !v126Minimal
        let showRisk = settings.showRisk && !v126Minimal && !v130Retest
        let showPanel = settings.showPanel && !v126Minimal
        let showMilestones = settings.showMilestones && !v126Minimal && !v130Retest
        let showExitLabels = settings.showExitLabels && !v126Minimal && !v130Retest
        let showBb = settings.showBb && !v126Minimal
        let v10ShowLine = settings.showActiveLine || v126Minimal
        let v10ShowBreak = settings.showBreak || v126Minimal
        let v10ShowJoint = settings.showJoint || v126Minimal
        let v10ShowABC = settings.showABC && !v126Minimal
        let v11ShowHtfLine = settings.showHtfLine || v126Minimal
        let v11ShowHtfBreak = settings.showHtfBreak || v126Minimal
        let v112ShowAllLines = settings.showAllDiagLines && !v126Minimal
        let v128Enabled = settings.v128Enabled && !v130Retest

        // 1. Confirmed HTF MA Direction Filters (15m -> 1H SMA60, 5m -> 15m EMA120)
        let h1SmaApplies = settings.useH1Sma60 && period == .m15
        let m15EmaApplies = settings.useM15Ema120 && period == .m5
        let h1SmaSeries = h1SmaApplies ? computeConfirmedH1Sma60(h1Bars: aux.h1, chartBars: filtered, cutoffTime: cutoffTime) : Array(repeating: Double.nan, count: n)
        let m15EmaSeries = m15EmaApplies ? computeConfirmedM15Ema120(m15Bars: aux.m15, chartBars: filtered, cutoffTime: cutoffTime) : Array(repeating: Double.nan, count: n)

        // 2. Run shared V4->V6->V7->V8->V9 core with HTF MA extra entry gates
        let core = SpikeBurstV9Engine.evaluateCore(
            symbol: symbol, candles: filtered, period: period,
            useBbFilter: settings.useBbFilter, bbLength: settings.bbLength, bbMult: settings.bbMult,
            useOverheatFilter: settings.useOverheatFilter,
            extraEntryFilter: { i, rawSide in
                var ok = true
                var reason = ""
                let c = filtered[i].close
                if h1SmaApplies {
                    let v = h1SmaSeries[i]
                    if !v.isFinite || v <= 0 {
                        ok = false; reason += "1h SMA60未就绪；"
                    } else if rawSide == 1 && !(c > v) {
                        ok = false; reason += "多头未站上1h SMA60；"
                    } else if rawSide == -1 && !(c < v) {
                        ok = false; reason += "空头未跌破1h SMA60；"
                    }
                }
                if m15EmaApplies {
                    let v = m15EmaSeries[i]
                    if !v.isFinite || v <= 0 {
                        ok = false; reason += "15m EMA120未就绪；"
                    } else if rawSide == 1 && !(c > v) {
                        ok = false; reason += "多头未站上15m EMA120；"
                    } else if rawSide == -1 && !(c < v) {
                        ok = false; reason += "空头未跌破15m EMA120；"
                    }
                }
                return (ok, reason)
            },
            isLastBarLive: isLastBarLive
        )

        // V13.1 key difference: 1H uses 2.0 ATR trailing, all other periods keep 4.0 ATR
        let trailAtr: Double = (period == .h1) ? 2.0 : 4.0
        let tick = core.tick
        let isLog = settings.logScaleLines
        let v10Atr = SpikeIndicatorMath.atr(filtered, length: 14)
        let highs = filtered.map(\.high)
        var peaks = Array(repeating: Double.nan, count: n)
        for i in 0..<n {
            let b = filtered[i]
            let bodyTop = max(b.open, b.close)
            peaks[i] = settings.peakMode == .bodyTop ? bodyTop : (v10Atr[i].isFinite ? min(b.high, bodyTop + settings.wickCap * v10Atr[i]) : b.high)
        }
        let v10Gap = max(settings.minGap, settings.rightBars + 1)
        let v10Span = max(settings.minSpan, 2 * v10Gap)
        let v12TouchGap = max(settings.localMinGap, settings.localRight + 1)
        let useRaw = settings.peakMode == .dual || settings.peakMode == .fullWick
        let useSoft = settings.peakMode != .fullWick

        let rawPivots = SpikeIndicatorMath.pivotHigh(highs, left: settings.leftBars, right: settings.rightBars)
        let softPivots = SpikeIndicatorMath.pivotHigh(peaks, left: settings.leftBars, right: settings.rightBars)
        let rawTouches = SpikeIndicatorMath.pivotHigh(highs, left: settings.localLeft, right: settings.localRight)
        let softTouches = SpikeIndicatorMath.pivotHigh(peaks, left: settings.localLeft, right: settings.localRight)

        // 3. Prepare V11 HTF line engine output aligned causally to chart bars
        let v11UseChart = settings.sourceMode != .htfOnly
        let v11UseHtfSource = settings.sourceMode != .chartOnly
        let htfTargetSec: Double
        let htfLabel: String
        let htfBarsResolved: [Candle]
        if settings.autoHtf {
            let spec = autoHtfSpec(for: period)
            htfTargetSec = spec.seconds
            htfLabel = spec.label
            switch spec.seconds {
            case 300: htfBarsResolved = aux.m5
            case 900: htfBarsResolved = aux.m15
            case 3600: htfBarsResolved = aux.h1
            case 7200: htfBarsResolved = SpikeIndicatorMath.aggregateBars(aux.h1, targetSeconds: 7200)
            case 14400: htfBarsResolved = aux.h4
            case 86400: htfBarsResolved = aux.d1
            case 604800: htfBarsResolved = SpikeIndicatorMath.aggregateBars(aux.d1, targetSeconds: 604800)
            default: htfBarsResolved = []
            }
        } else {
            htfTargetSec = settings.manualHtfPeriod.seconds
            htfLabel = tfLabel(seconds: htfTargetSec)
            switch settings.manualHtfPeriod {
            case .m5: htfBarsResolved = aux.m5
            case .m15: htfBarsResolved = aux.m15
            case .h1: htfBarsResolved = aux.h1
            case .h4: htfBarsResolved = aux.h4
            case .d1: htfBarsResolved = aux.d1
            default: htfBarsResolved = []
            }
        }
        let v11HtfOn = settings.v10Enabled && v11UseHtfSource && htfTargetSec > period.seconds && !htfBarsResolved.isEmpty
        let htfOutputs: [HtfStepOutput] = v11HtfOn
            ? runHtfLineEngine(
                htfBars: cutoffTime.map { c in htfBarsResolved.filter { $0.time + htfTargetSec <= c + 1.0 } } ?? htfBarsResolved,
                htfSec: htfTargetSec,
                settings: settings
            )
            : []

        // Prepare V12.8 completed 1H candles map for lower timeframes
        let pMin = Int(round(period.seconds / 60.0))
        let v128Supported = pMin <= 60 && 60 % max(1, pMin) == 0
        let v128ChartIsH1 = (period == .h1)
        let h1CompletedBars: [Candle] = {
            let src = v128ChartIsH1 ? filtered : aux.h1
            guard let c = cutoffTime else { return src }
            return src.filter { $0.time + 3600.0 <= c + 1.0 }
        }()

        // Colors
        let localLineCol: UInt32? = settings.autoContrast ? nil : settings.localLineHex
        let htfLineCol: UInt32? = settings.autoContrast ? nil : settings.htfLineHex
        let localLabelHex: UInt32 = settings.autoContrast ? autoContrastSentinel : settings.localLineHex
        let htfLabelHex: UInt32 = settings.autoContrast ? autoContrastSentinel : settings.htfLineHex

        // MARK: - Unified Bar-by-Bar State Machine

        // Legacy V9 reference state
        var trendSide = 0
        var entryBar: Int? = nil
        var entry = Double.nan
        var initialStop = Double.nan
        var risk = Double.nan
        var protection = Double.nan
        var peakR = 0.0
        var currentR = Double.nan
        var trailArmed = false

        var visProt = Array(repeating: Double.nan, count: n)
        var visProtArmed = Array(repeating: false, count: n)
        var visInit = Array(repeating: Double.nan, count: n)
        var visEntry = Array(repeating: Double.nan, count: n)

        // V10 / V12 chart trendline state
        var v10Xs: [Int] = [], v10Ps: [Double] = [], v10As: [Double] = []
        var v10SoftXs: [Int] = [], v10SoftPs: [Double] = [], v10SoftAs: [Double] = []
        var v10Tracks: [V10Line] = []
        var v12Held: [V10Line] = []
        var v10Main: V10Line? = nil
        var v10Promotion: Int? = nil
        var v10Serial = 0
        var v10SegmentStart = 0
        var v10ClosedBar: Int? = nil
        var v10ConsumedSpike = -1
        var v10LastEventBar: Int? = nil
        var v10LastJointPrice = Double.nan
        var v10LastJointTime: Double? = nil
        var v10LastJointOrder = "—"
        var v12SearchWhy = "局部回踩：等待确认"
        var v10PairWhy = "尚无配对事件"
        var v10ActiveCount = 0
        var v10WaitingCount = 0
        var v11LastBroken: V10Line? = nil

        // V11 HTF pairing state
        var htfCursor = -1
        var v11LastSeenBreak: Double? = nil
        var v11HtfBreakBar: Int? = nil
        var v11HtfBreakT = Double.nan
        var v11HtfAxT = Double.nan, v11HtfAp = Double.nan
        var v11HtfBxT = Double.nan, v11HtfBp = Double.nan
        var v11HtfCxT = Double.nan, v11HtfCp = Double.nan
        var v11HtfBornT = Double.nan
        var v11HtfSrc = 0
        var v11HtfUsable = false
        var v11SpikeBar: Int? = nil
        var v11SpikeTime = Double.nan
        var v11SpikePH = Double.nan, v11SpikePL = Double.nan
        var v11LastHtfBreakTime: Double? = nil
        var v11HtfPairWhy = "尚无上级突破"
        var latestHtfOut: HtfStepOutput? = nil

        // V11.2 / V12 held HTF & box pairing
        var v12HeldHtf: [V12HeldHtf] = []
        var v112BoxUsed: Int? = nil
        var v112BoxBroke: Int? = nil
        let v112UseBox = (settings.pairRule == .insideBox)

        // V12.8 roll hints state
        var h1RollCursor = -1
        var v128FrameLong = false
        var v128FrameEntryBar: Int? = nil
        var v128FrameConfirmTime = Double.nan
        var v128LastHourClose: Double? = nil
        var v128CandidateCount = 0
        var v128StructuralSetBar: Int? = nil
        var v128LastCandidatePrice = Double.nan
        var v128StructuralStop = Double.nan
        var v128RunningHigh = Double.nan
        var v128PreviousClose = Double.nan
        var v128PullbackLow = Double.nan
        var v128FrozenHurdle = Double.nan
        var v128Seeded = false
        var v128InPullback = false
        var v128EpisodeInvalid = false
        var v128EpisodePaused = false
        var v128HasStructuralProposal = false
        var v128StopSeries = Array(repeating: Double.nan, count: n)

        // V12.6 K-line color state
        var v126LocalLine: V10Line? = nil
        var v126LocalStart: Int? = nil
        var v126LocalB: Int? = nil
        var v126LocalBp = Double.nan
        var v126HtfStart: Int? = nil
        var v126HtfA = Double.nan, v126HtfAp = Double.nan
        var v126HtfB = Double.nan, v126HtfBp = Double.nan
        var barColors = Array<UInt32?>(repeating: nil, count: n)

        // V13.0 / V13.1 Retest layer state
        var v130Queue: [V130Candidate] = []
        var v130Scheduled: V130Candidate? = nil
        var v130ScheduledBar: Int? = nil
        var v130Side = 0
        var v130Entry = Double.nan
        var v130InitialStop = Double.nan
        var v130Risk = Double.nan
        var v130Protection = Double.nan
        var v130Peak = 0.0
        var v130Armed = false
        var v130ReversePending = false
        var v130LastStatus = "等待原始候选"
        var v130LastConfirm: Double? = nil
        var v130LastConfirmPrice = Double.nan
        var v130ConfirmedCount = 0
        var v130OccupiedCount = 0
        var v130FillCount = 0
        var v130Boxes: [V131RetestBox] = []
        var v130ActiveBoxIdx: Int? = nil
        var v130ProtArr = Array(repeating: Double.nan, count: n)
        var v130EntryArr = Array(repeating: Double.nan, count: n)
        var v130WaitLvlArr = Array(repeating: Double.nan, count: n)
        var v130WaitExtArr = Array(repeating: Double.nan, count: n)
        var barsSinceGap = 1_000_000

        // Drawings collections
        var signalHistory: [SignalDrawingRecord] = []
        var triangles: [SpikeV9SignalTriangle] = []
        var labels: [BurstChartLabel] = []
        var subMarkers: [BurstSubPaneMarker] = []

        struct ActiveRRState {
            let side: Int
            let startTime: Double
            let entry: Double
            let stop: Double
            let distance: Double
            var endTime: Double
            var maximum: Double
            var ended: Bool
            var hidden: Bool
            var exitPrice: Double?
            var exitGrossR: Double?
            var hit3R: Bool = false
            var hit5R: Bool = false
            var hit10R: Bool = false
            var milestoneTimes: [Double: Double] = [:]
        }
        var rrStates: [ActiveRRState] = []
        var activeRRIdx: Int? = nil

        // Helper closures for V12.2 region grouping & V12 break merging
        func regionFor(aStart: Double, aEnd: Double, aPrice: Double, curAtr: Double) -> (Double, Double, Double, Double) {
            var rS = aStart, rE = aEnd, rP = aPrice
            var rB = max(curAtr.isFinite ? curAtr : tick, 2.0 * tick)
            let pad = Double(settings.regionGap) * period.seconds
            if settings.localTidy {
                for g in signalHistory {
                    if aStart < g.regionEnd + pad && aEnd > g.regionStart - pad && abs(aPrice - g.regionPrice) <= g.regionBand {
                        rS = g.regionStart; rE = g.regionEnd; rP = g.regionPrice; rB = g.regionBand
                        break
                    }
                }
            }
            return (rS, rE, rP, rB)
        }

        func trimSignalHistory() {
            if settings.localTidy, let newest = signalHistory.last {
                var rCount = signalHistory.filter {
                    $0.regionStart == newest.regionStart && $0.regionEnd == newest.regionEnd && $0.regionPrice == newest.regionPrice
                }.count
                while rCount > max(1, settings.regionKeep) {
                    var victim: Int? = nil
                    for k in 0..<signalHistory.count {
                        let g = signalHistory[k]
                        if g.regionStart == newest.regionStart && g.regionEnd == newest.regionEnd && g.regionPrice == newest.regionPrice {
                            if victim == nil { victim = k }
                            if g.breakContext != 0 { victim = k; break }
                        }
                    }
                    if let v = victim { signalHistory.remove(at: v) }
                    rCount -= 1
                }
            }
            while signalHistory.count > max(1, settings.jointKeep) {
                signalHistory.removeFirst()
            }
            let cut = signalHistory.count - max(0, settings.abcKeep) - 1
            if cut >= 0 {
                for k in 0...cut { signalHistory[k].marks.removeAll() }
            }
            if settings.localTidy && !signalHistory.isEmpty {
                var seen: Set<String> = []
                for k in stride(from: signalHistory.count - 1, through: 0, by: -1) {
                    let g = signalHistory[k]
                    let key = "\(Int64(g.regionStart)):\(Int64(g.regionEnd)):\(PriceFormatter.format(g.regionPrice))"
                    if seen.contains(key) {
                        signalHistory[k].marks.removeAll()
                    } else {
                        seen.insert(key)
                    }
                }
            }
        }

        func tryMergeBreak(context: Int, pivotB: Int64, pivotPrice: Double, eventBar: Int) -> Bool {
            guard settings.compactBreaks && !signalHistory.isEmpty else { return false }
            for k in stride(from: signalHistory.count - 1, through: 0, by: -1) {
                if signalHistory[k].breakContext == 0 { break }
                if signalHistory[k].breakContext == context && signalHistory[k].pivotB == pivotB
                    && abs(signalHistory[k].pivotPrice - pivotPrice) < tick * 0.5
                    && eventBar >= signalHistory[k].firstBreak && eventBar - signalHistory[k].firstBreak <= 8 {
                    signalHistory[k].breakCount += 1
                    if let oldTag = signalHistory[k].tag {
                        signalHistory[k].tag = BurstChartLabel(
                            time: oldTag.time, price: oldTag.price,
                            text: "\(signalHistory[k].breakCaption) · \(signalHistory[k].breakCount)",
                            anchor: oldTag.anchor, bgHex: oldTag.bgHex, bgOpacity: oldTag.bgOpacity,
                            textHex: oldTag.textHex, small: oldTag.small, bold: oldTag.bold
                        )
                    }
                    return true
                }
            }
            return false
        }

        func makeIndexMarks(ln: V10Line, breakBar: Int?, toneHex: UInt32, withOk: Bool) -> [BurstChartLabel] {
            var m: [BurstChartLabel] = [
                BurstChartLabel(time: filtered[ln.ax].time, price: ln.ap, text: "A", anchor: .above, bgHex: nil, bgOpacity: 0, textHex: toneHex, small: true, bold: false),
                BurstChartLabel(time: filtered[ln.bx].time, price: ln.bp, text: "B", anchor: .above, bgHex: nil, bgOpacity: 0, textHex: toneHex, small: true, bold: false),
                BurstChartLabel(time: filtered[ln.cx].time, price: ln.cp, text: ln.kind == 1 ? "C·RT" : "C", anchor: .above, bgHex: nil, bgOpacity: 0, textHex: toneHex, small: true, bold: false),
                BurstChartLabel(time: filtered[ln.ax].time, price: ln.ap, text: "·", anchor: .none, bgHex: nil, bgOpacity: 0, textHex: settings.breakLabelHex, small: true, bold: true),
            ]
            if let bb = breakBar, bb >= 0 && bb < n {
                m.append(BurstChartLabel(time: filtered[bb].time, price: ln.at(bb, isLog: isLog), text: "·", anchor: .none, bgHex: nil, bgOpacity: 0, textHex: settings.breakLabelHex, small: true, bold: true))
            }
            if withOk && ln.born >= 0 && ln.born < n {
                m.append(BurstChartLabel(time: filtered[ln.born].time, price: ln.at(ln.born, isLog: isLog), text: "ok", anchor: .none, bgHex: nil, bgOpacity: 0, textHex: toneHex, small: true, bold: false))
            }
            return m
        }

        func makeTimeMarks(axT: Double, ap: Double, bxT: Double, bp: Double, cxT: Double, cp: Double, breakT: Double?, toneHex: UInt32) -> [BurstChartLabel] {
            var m: [BurstChartLabel] = [
                BurstChartLabel(time: axT, price: ap, text: "A", anchor: .above, bgHex: nil, bgOpacity: 0, textHex: toneHex, small: true, bold: false),
                BurstChartLabel(time: bxT, price: bp, text: "B", anchor: .above, bgHex: nil, bgOpacity: 0, textHex: toneHex, small: true, bold: false),
                BurstChartLabel(time: cxT, price: cp, text: "C", anchor: .above, bgHex: nil, bgOpacity: 0, textHex: toneHex, small: true, bold: false),
                BurstChartLabel(time: axT, price: ap, text: "·", anchor: .none, bgHex: nil, bgOpacity: 0, textHex: settings.breakLabelHex, small: true, bold: true),
            ]
            if let bt = breakT, bt.isFinite {
                m.append(BurstChartLabel(time: bt, price: timePrice(ta: axT, pa: ap, tb: bxT, pb: bp, t: bt, isLog: isLog), text: "·", anchor: .none, bgHex: nil, bgOpacity: 0, textHex: settings.breakLabelHex, small: true, bold: true))
            }
            return m
        }

        func prunePivots(_ ax: inout [Int], _ ap: inout [Double], _ aa: inout [Double], cur: Int) {
            while !ax.isEmpty && (cur - ax[0] > settings.lookback || ax.count > 48) {
                ax.removeFirst(); ap.removeFirst(); aa.removeFirst()
            }
        }

        let confirmedEnd = isLastBarLive ? max(0, n - 1) : n

        for i in 0..<n {
            let b = filtered[i]
            let isConfirmed = (i < confirmedEnd)
            let sigSide = core.confirmedLong[i] ? 1 : (core.confirmedShort[i] ? -1 : 0)
            let rawSide = core.rawSignalSide[i]
            let closeTimeSec = b.time + period.seconds

            if core.dataGap[i] { barsSinceGap = 0 } else { barsSinceGap += 1 }

            if trendSide != 0 {
                visProt[i] = protection; visProtArmed[i] = trailArmed
                visInit[i] = initialStop; visEntry[i] = entry
            }

            // Advance causal HTF output cursor (only completed HTF bar whose closeTime <= chart bar.time)
            if v11HtfOn {
                while htfCursor + 1 < htfOutputs.count && htfOutputs[htfCursor + 1].closeTime <= b.time + 1.0 {
                    htfCursor += 1
                }
                latestHtfOut = htfCursor >= 0 ? htfOutputs[htfCursor] : nil
            }

            // --- Step A: Original V9 Reference State ---
            var referenceStarted = false
            var exitReference = false
            var referenceGap = false
            var exitSide = 0
            var exitPeakR = Double.nan
            var exitRefPrice = Double.nan

            if isConfirmed {
                if core.dataGap[i] && trendSide != 0 {
                    referenceGap = true; trendSide = 0; currentR = Double.nan
                    visProt[i] = Double.nan; visInit[i] = Double.nan; visEntry[i] = Double.nan
                }
                var endedThisBar = false
                if core.ready[i] && trendSide != 0, let eb = entryBar, i > eb {
                    let activeSide = trendSide
                    let p = SpikeIndicatorMath.burstPath(
                        side: trendSide, entry: entry, risk: risk,
                        priorProtection: protection, priorPeak: peakR, wasArmed: trailArmed,
                        open: b.open, high: b.high, low: b.low, close: b.close,
                        atr: core.atr[i], activationR: SpikeBurstV9Engine.armR, distanceAtr: trailAtr, tick: tick
                    )
                    protection = p.protection; peakR = p.peakR; currentR = p.currentR; trailArmed = p.armed
                    if !p.alive {
                        exitReference = true; exitSide = activeSide
                        exitPeakR = peakR; exitRefPrice = p.exitPrice
                        endedThisBar = true; trendSide = 0
                        if showExitLabels && !v10OnlyJoint {
                            labels.append(BurstChartLabel(
                                time: b.time, price: p.exitPrice,
                                text: "\(activeSide == 1 ? "多头" : "空头")保护触及\n\(PriceFormatter.format(p.exitPrice))",
                                anchor: activeSide == 1 ? .above : .below,
                                bgHex: 0x1E222D, bgOpacity: 0.88, textHex: 0xD1D4DC, small: true, bold: false
                            ))
                        }
                    }
                }
                let oppStop = endedThisBar && exitSide != 0 && rawSide != exitSide
                if rawSide != 0 && (!endedThisBar || oppStop) && rawSide != trendSide {
                    let rOut = SpikeIndicatorMath.burstRisk(
                        side: rawSide, entry: b.close,
                        extreme: rawSide == 1 ? core.recentLow[i] : core.recentHigh[i],
                        atr: core.atr[i], floorAtr: SpikeBurstV9Engine.riskFloor, bufferAtr: SpikeBurstV9Engine.stopBuffer, tick: tick
                    )
                    if trendSide != 0 {
                        exitReference = true; exitSide = trendSide
                        exitPeakR = peakR; exitRefPrice = b.close
                        trendSide = 0
                        if showExitLabels && !v10OnlyJoint {
                            labels.append(BurstChartLabel(
                                time: b.time, price: b.close,
                                text: "\(exitSide == 1 ? "多头" : "空头")反向确认\n\(PriceFormatter.format(b.close))",
                                anchor: exitSide == 1 ? .above : .below,
                                bgHex: 0x1E222D, bgOpacity: 0.88, textHex: 0xD1D4DC, small: true, bold: false
                            ))
                        }
                    }
                    if sigSide != 0 && rOut.valid {
                        referenceStarted = true; trendSide = sigSide; entryBar = i
                        entry = b.close; initialStop = rOut.stop; risk = rOut.risk; protection = rOut.stop
                        peakR = 0.0; currentR = 0.0; trailArmed = false
                    }
                }
            }

            // --- Step B: V10 / V12 Chart Trendline Monitoring ---
            let v10CanRun = core.pricesValid[i] && !core.dataGap[i] && v10Atr[i].isFinite && v10Atr[i] > 0
            let v10LongDist = (core.atr[i].isFinite && core.atr[i] > 0 && core.six.ropeHigh[i].isFinite) ? (b.close - core.six.ropeHigh[i]) / core.atr[i] : Double.nan
            let v10LongAlive = core.ready[i] && core.pricesValid[i] && core.atr[i].isFinite && core.atr[i] > 0 && core.six.ropeHigh[i].isFinite && b.close > core.six.ropeHigh[i] && rawSide != -1
            let v10Momentum = i > 0 && core.imacd.md[i - 1].isFinite && core.imacd.sb[i].isFinite && core.imacd.md[i] > core.imacd.sb[i] && core.imacd.md[i] > core.imacd.md[i - 1]
            let v10CurrentGate = core.bbEntryAllowed[i] && core.v9BundleAllowed[i] && (!settings.useOverheatFilter || (v10LongDist.isFinite && v10LongDist <= SpikeBurstV9Engine.maxRopeDistanceAtr))

            var v10BreakEvent = false
            var v10JointEvent = false
            var v10JointLine: V10Line? = nil

            if isConfirmed && settings.v10Enabled {
                v10ClosedBar = i
                if !v10CanRun {
                    if var m = v10Main, m.phase == 1 { m.phase = 3; m.stopped = i - 1; v10Main = m }
                    v10Xs.removeAll(); v10Ps.removeAll(); v10As.removeAll()
                    v10SoftXs.removeAll(); v10SoftPs.removeAll(); v10SoftAs.removeAll()
                    v10Tracks.removeAll(); v12Held.removeAll()
                    v10SegmentStart = i; v10ActiveCount = 0; v10WaitingCount = 0
                    v10PairWhy = "数据未就绪"
                } else {
                    v12Held.removeAll { held in
                        let hy = held.at(i, isLog: isLog)
                        return held.joined || (held.brokenBar.map { i - $0 > settings.life } ?? true) || hy <= 0 || b.close <= hy
                    }

                    var breakWinnerIdx: Int? = nil
                    var jointWinnerIdx: Int? = nil
                    var available = 0
                    var pairAttempt = false
                    var failure = ""

                    for k in 0..<v10Tracks.count {
                        let y = v10Tracks[k].at(i, isLog: isLog)
                        if v10Tracks[k].phase == 1 {
                            if i - v10Tracks[k].born > settings.life || y <= 0 {
                                v10Tracks[k].phase = 3; v10Tracks[k].stopped = i; v10Tracks[k].spikeBar = nil
                            } else if i > v10Tracks[k].born {
                                v10Tracks[k].above = (b.close > y + v10Atr[i] * settings.breakBufferAtr) ? (v10Tracks[k].above + 1) : 0
                                if v10Tracks[k].above >= settings.breakConfirmBars {
                                    v10Tracks[k].phase = 2; v10Tracks[k].stopped = i
                                    v10Tracks[k].brokenBar = i; v10Tracks[k].usable = true
                                    if v112UseBox && settings.holdPair {
                                        if v12Held.count >= 24 { v12Held.removeFirst() }
                                        v12Held.append(v10Tracks[k])
                                    }
                                    if breakWinnerIdx == nil || v10Tracks[k].score < v10Tracks[breakWinnerIdx!].score {
                                        breakWinnerIdx = k
                                    }
                                }
                            }
                        }

                        if let sb = v10Tracks[k].spikeBar {
                            if sb <= v10ConsumedSpike || i - sb > settings.pairWindow
                                || !v10LongAlive || !v10Tracks[k].parentLow.isFinite || b.close < v10Tracks[k].parentLow
                                || (exitReference && exitSide == 1) {
                                v10Tracks[k].spikeBar = nil
                            }
                        }
                        if v10Tracks[k].usable {
                            if (v10Tracks[k].brokenBar.map { i - $0 > settings.pairWindow } ?? true) || b.close <= y || rawSide == -1 {
                                v10Tracks[k].usable = false; v10Tracks[k].spikeBar = nil
                            }
                        }
                        let lineAvail = v10Tracks[k].born < i && !v10Tracks[k].joined && (v10Tracks[k].phase == 1 || v10Tracks[k].usable)
                        if lineAvail { available += 1 }
                        if core.confirmedLong[i] && lineAvail {
                            v10Tracks[k].spikeBar = i
                            v10Tracks[k].parentHigh = core.legacyParentHigh[i]
                            v10Tracks[k].parentLow = core.legacyParentLow[i]
                        }
                        if v10Tracks[k].usable && !v10Tracks[k].joined, let sb = v10Tracks[k].spikeBar, let bb = v10Tracks[k].brokenBar, sb > v10ConsumedSpike {
                            let withinWin = abs(sb - bb) <= settings.pairWindow
                            let secondNow = (i == max(sb, bb))
                            let bornBefore = v10Tracks[k].born < min(sb, bb)
                            let parentRec = v10Tracks[k].parentHigh.isFinite && b.close > v10Tracks[k].parentHigh
                            if withinWin && secondNow && bornBefore {
                                pairAttempt = true
                                if v10LongAlive && v10Momentum && v10CurrentGate && parentRec {
                                    if jointWinnerIdx == nil || v10Tracks[k].score < v10Tracks[jointWinnerIdx!].score {
                                        jointWinnerIdx = k
                                    }
                                } else {
                                    failure = !v10LongAlive ? "失六线支撑" : !v10Momentum ? "动量未通过" : !parentRec ? "未站原区间" : "V9门控未通过"
                                }
                            }
                        }
                    }

                    if let bwi = breakWinnerIdx {
                        v10BreakEvent = true
                        v11LastBroken = v10Tracks[bwi]
                        v10PairWhy = "结构#\(v10Tracks[bwi].uid)突破；等待SPIKE"
                    }
                    if pairAttempt && jointWinnerIdx == nil { v10PairWhy = failure }

                    if !v112UseBox, let jwi = jointWinnerIdx, v11UseChart {
                        v10JointEvent = true
                        v10Tracks[jwi].joined = true; v10Tracks[jwi].usable = false
                        v10JointLine = v10Tracks[jwi]
                        if let sb = v10Tracks[jwi].spikeBar {
                            v10ConsumedSpike = sb
                            let bb = v10Tracks[jwi].brokenBar ?? i
                            v10LastJointOrder = (sb == bb ? "同根" : sb < bb ? "SPIKE→突破" : "突破→SPIKE") + " · 线#\(v10Tracks[jwi].uid)"
                        }
                        v10LastJointPrice = b.close; v10LastJointTime = closeTimeSec
                        for k in 0..<v10Tracks.count {
                            if let sb = v10Tracks[k].spikeBar, sb <= v10ConsumedSpike { v10Tracks[k].spikeBar = nil }
                        }
                        v10PairWhy = "联合成立"
                    }

                    let eventLine: V10Line? = (!v112UseBox && v10JointLine != nil && v11UseChart) ? v10JointLine : (breakWinnerIdx.map { v10Tracks[$0] })
                    if let el = eventLine {
                        if v10Main?.uid != el.uid { v10Promotion = i }
                        v10Main = el; v10LastEventBar = i
                    }
                    if core.confirmedLong[i] {
                        if !v10JointEvent && !pairAttempt {
                            v10PairWhy = available > 0 ? "SPIKE已确认，等待突破" : "此前无有效结构"
                        }
                    }

                    // Admit new pivots & search
                    var rawAdm = false, softAdm = false
                    let px = i - settings.rightBars
                    if px >= 0 && px - settings.leftBars >= v10SegmentStart && v10Atr[px].isFinite {
                        let pScale = max(v10Atr[px], tick)
                        if useRaw && rawPivots[i].isFinite {
                            v10Xs.append(px); v10Ps.append(rawPivots[i]); v10As.append(pScale); rawAdm = true
                        }
                        if useSoft && softPivots[i].isFinite {
                            v10SoftXs.append(px); v10SoftPs.append(softPivots[i]); v10SoftAs.append(pScale); softAdm = true
                        }
                    }
                    prunePivots(&v10Xs, &v10Ps, &v10As, cur: i)
                    prunePivots(&v10SoftXs, &v10SoftPs, &v10SoftAs, cur: i)
                    v10Tracks.removeAll { $0.phase != 1 && !$0.usable }

                    if rawAdm || softAdm {
                        if rawAdm {
                            for var cand in v10Search(xs: v10Xs, ps: v10Ps, ats: v10As, sourceId: 0, barIdx: i, candles: filtered, atrBars: v10Atr, tick: tick, periodSec: period.seconds, v10Gap: v10Gap, v10Span: v10Span, settings: settings) {
                                v10Serial += 1; cand.uid = v10Serial
                                if v10Store(pool: &v10Tracks, candidate: cand, barIdx: i, candles: filtered, atrBars: v10Atr, tick: tick, v10Gap: v10Gap, v10Span: v10Span, settings: settings) != 1 {
                                    v10Serial -= 1
                                }
                            }
                        }
                        if softAdm {
                            for var cand in v10Search(xs: v10SoftXs, ps: v10SoftPs, ats: v10SoftAs, sourceId: 1, barIdx: i, candles: filtered, atrBars: v10Atr, tick: tick, periodSec: period.seconds, v10Gap: v10Gap, v10Span: v10Span, settings: settings) {
                                v10Serial += 1; cand.uid = v10Serial
                                if v10Store(pool: &v10Tracks, candidate: cand, barIdx: i, candles: filtered, atrBars: v10Atr, tick: tick, v10Gap: v10Gap, v10Span: v10Span, settings: settings) != 1 {
                                    v10Serial -= 1
                                }
                            }
                        }
                    }

                    let touchBar = i - settings.localRight
                    if settings.localEnabled && touchBar >= 0 && touchBar - settings.localLeft >= v10SegmentStart && v10Atr[touchBar].isFinite {
                        let rawT = useRaw && rawTouches[i].isFinite
                        let softT = useSoft && softTouches[i].isFinite
                        if rawT || softT {
                            let tScale = max(v10Atr[touchBar], tick)
                            var passed = 0, tested = 0
                            if rawT {
                                for var cand in v12SearchLocal(xs: v10Xs, ps: v10Ps, ats: v10As, sourceId: 0, cx: touchBar, cp: rawTouches[i], ca: tScale, barIdx: i, candles: filtered, periodSec: period.seconds, v10Gap: v10Gap, v10Span: v10Span, v12TouchGap: v12TouchGap, settings: settings) {
                                    tested += 1; v10Serial += 1; cand.uid = v10Serial
                                    if v10Store(pool: &v10Tracks, candidate: cand, barIdx: i, candles: filtered, atrBars: v10Atr, tick: tick, v10Gap: v10Gap, v10Span: v10Span, settings: settings) == 1 {
                                        passed += 1
                                    } else { v10Serial -= 1 }
                                }
                            }
                            if softT {
                                for var cand in v12SearchLocal(xs: v10SoftXs, ps: v10SoftPs, ats: v10SoftAs, sourceId: 1, cx: touchBar, cp: softTouches[i], ca: tScale, barIdx: i, candles: filtered, periodSec: period.seconds, v10Gap: v10Gap, v10Span: v10Span, v12TouchGap: v12TouchGap, settings: settings) {
                                    tested += 1; v10Serial += 1; cand.uid = v10Serial
                                    if v10Store(pool: &v10Tracks, candidate: cand, barIdx: i, candles: filtered, atrBars: v10Atr, tick: tick, v10Gap: v10Gap, v10Span: v10Span, settings: settings) == 1 {
                                        passed += 1
                                    } else { v10Serial -= 1 }
                                }
                            }
                            v12SearchWhy = "局部C \(SpikeIndicatorMath.shanghaiCompactTime(epochSeconds: filtered[touchBar].time))：入池\(passed)/\(tested)"
                        }
                    }

                    // Select main display candidate
                    var best: V10Line? = nil
                    var mainInPool = false
                    v10ActiveCount = 0; v10WaitingCount = 0
                    for item in v10Tracks {
                        if item.phase == 1 {
                            v10ActiveCount += 1
                            if b.close <= item.at(i, isLog: isLog) && (best == nil || item.score < best!.score) { best = item }
                        }
                        if item.usable { v10WaitingCount += 1 }
                        if let m = v10Main, item.uid == m.uid { mainInPool = true }
                    }
                    let holdEv = v10LastEventBar.map { i - $0 <= settings.pairWindow + 1 } ?? false
                    if !holdEv {
                        if let best {
                            if v10Main == nil || v10Main!.phase != 1 || !mainInPool {
                                v10Main = best; v10Promotion = i
                            } else if let m = v10Main, best.uid != m.uid,
                                      let prom = v10Promotion, i - prom >= settings.rightBars,
                                      best.score + 0.10 < m.score {
                                v10Main = best; v10Promotion = i
                            }
                        } else if var m = v10Main, m.phase == 1 && !mainInPool {
                            m.phase = 3; m.stopped = i; v10Main = m
                        }
                    }
                }
            }

            // --- Step C: V11 HTF Break + Chart SPIKE Pairing ---
            var v11HtfBreakKnown = false
            var v11HtfJointEvent = false

            if isConfirmed && v11HtfOn {
                if core.dataGap[i] || !core.pricesValid[i] {
                    v11HtfUsable = false; v11SpikeBar = nil; v11HtfPairWhy = "数据断档"
                } else {
                    if let sb = v11SpikeBar {
                        if sb <= v10ConsumedSpike || i - sb > settings.pairWindow
                            || !v10LongAlive || !v11SpikePL.isFinite || b.close < v11SpikePL
                            || (exitReference && exitSide == 1) {
                            v11SpikeBar = nil
                        }
                    }
                    if v11HtfUsable, let bb = v11HtfBreakBar {
                        let yNow = timePrice(ta: v11HtfAxT, pa: v11HtfAp, tb: v11HtfBxT, pb: v11HtfBp, t: b.time, isLog: isLog)
                        if i - bb > settings.pairWindow || b.close <= yNow || rawSide == -1 {
                            v11HtfUsable = false
                        }
                    }
                    if let ho = latestHtfOut, let hbt = ho.bTime, v11LastSeenBreak != hbt {
                        v11LastSeenBreak = hbt
                        if let hbct = ho.bCloseTime, b.time - hbct < period.seconds,
                           let axT = ho.bAxT, let bxT = ho.bBxT, let cxT = ho.bCxT {
                            v11HtfBreakKnown = true; v11HtfBreakBar = i; v11HtfBreakT = hbt
                            v11HtfAxT = axT; v11HtfAp = ho.bAp
                            v11HtfBxT = bxT; v11HtfBp = ho.bBp
                            v11HtfCxT = cxT; v11HtfCp = ho.bCp
                            v11HtfBornT = ho.bBornT ?? Double.nan
                            v11HtfSrc = ho.bSource
                            v11HtfUsable = true; v11LastHtfBreakTime = b.time
                            v11HtfPairWhy = "\(htfLabel)突破；等待SPIKE"
                        }
                    }
                    if core.confirmedLong[i] {
                        v11SpikeBar = i; v11SpikeTime = b.time
                        v11SpikePH = core.legacyParentHigh[i]; v11SpikePL = core.legacyParentLow[i]
                    }
                    if !v112UseBox && v11HtfUsable, let sb = v11SpikeBar, let bb = v11HtfBreakBar, sb > v10ConsumedSpike {
                        let withinWin = abs(sb - bb) <= settings.pairWindow
                        let secondNow = (i == max(sb, bb))
                        let knownBefore = v11HtfBornT.isFinite && v11HtfBornT <= v11SpikeTime
                        let parentRec = v11SpikePH.isFinite && b.close > v11SpikePH
                        if withinWin && secondNow && knownBefore {
                            if v10LongAlive && v10Momentum && v10CurrentGate && parentRec {
                                v11HtfJointEvent = true
                                v10ConsumedSpike = sb; v11HtfUsable = false; v11SpikeBar = nil
                                v10LastJointPrice = b.close; v10LastJointTime = closeTimeSec
                                v10LastJointOrder = "\(htfLabel)上级联合"
                                v11HtfPairWhy = "突破+spike（上级突破）成立"; v10PairWhy = v11HtfPairWhy
                            }
                        }
                    }
                }
            }

            // --- Step D: V11.2 / V12 Ordered Box-First or Break-First Pairing ---
            let v112BreakChart = v11UseChart && v10BreakEvent
            let v112BreakHtf = v11HtfOn && v11HtfBreakKnown
            var v112BoxJoint = false
            var v112BoxJointHtf = false
            var v12SelectedLine: V10Line? = v11LastBroken
            var v12SelectedHtf: V12HeldHtf? = nil
            var v12BreakFirst = false

            if isConfirmed {
                if core.dataGap[i] || !core.pricesValid[i] || !v11HtfOn {
                    v12HeldHtf.removeAll()
                } else {
                    if v11HtfBreakKnown && v112UseBox && settings.holdPair {
                        if v12HeldHtf.count >= 24 { v12HeldHtf.removeFirst() }
                        v12HeldHtf.append(V12HeldHtf(
                            axT: v11HtfAxT, ap: v11HtfAp, bxT: v11HtfBxT, bp: v11HtfBp,
                            cxT: v11HtfCxT, cp: v11HtfCp, bornT: v11HtfBornT,
                            breakTime: v11HtfBreakT, visibleBar: i, source: v11HtfSrc
                        ))
                    }
                    v12HeldHtf.removeAll { h in
                        let y = timePrice(ta: h.axT, pa: h.ap, tb: h.bxT, pb: h.bp, t: b.time, isLog: isLog)
                        return i - h.visibleBar > settings.life || y <= 0 || b.close <= y
                    }
                }
                if settings.v10Enabled && trendSide == 1 && (v112BreakChart || v112BreakHtf) {
                    v112BoxBroke = entryBar
                }
                if settings.v10Enabled && v112UseBox && trendSide == 1 && v112BoxUsed != entryBar {
                    if v112BreakChart || v112BreakHtf {
                        v112BoxJoint = true; v112BoxJointHtf = v112BreakHtf
                    } else if settings.holdPair && core.confirmedLong[i] {
                        var heldBest: V10Line? = nil
                        if v11UseChart {
                            for h in v12Held where !h.joined && (h.brokenBar ?? Int.max) < i {
                                let hbb = h.brokenBar ?? -1
                                let bbb = heldBest?.brokenBar ?? -1
                                if heldBest == nil || hbb > bbb || (hbb == bbb && h.score < heldBest!.score) {
                                    heldBest = h
                                }
                            }
                        }
                        if v11HtfOn { v12SelectedHtf = v12HeldHtf.last }
                        let chooseHtf = v12SelectedHtf != nil && (heldBest == nil || v12SelectedHtf!.visibleBar >= (heldBest!.brokenBar ?? -1))
                        v112BoxJoint = (heldBest != nil || v12SelectedHtf != nil)
                        v112BoxJointHtf = v112BoxJoint && chooseHtf
                        v12SelectedLine = heldBest
                        v12BreakFirst = v112BoxJoint
                    }
                    if v112BoxJoint {
                        v112BoxUsed = entryBar; v112BoxBroke = entryBar
                        let ageFromEntry = entryBar.map { i - $0 } ?? 0
                        let orderTxt = v12BreakFirst ? "突破→连续站在线上→V9" : "\(v112BreakHtf ? "框内上级突破" : "框内突破") · V9后第\(ageFromEntry)根"
                        v10LastJointPrice = b.close; v10LastJointTime = closeTimeSec
                        v10LastJointOrder = orderTxt; v10PairWhy = "break+spike · \(orderTxt)"
                        if !v112BoxJointHtf, let uid = v12SelectedLine?.uid {
                            for k in 0..<v10Tracks.count where v10Tracks[k].uid == uid { v10Tracks[k].joined = true }
                        }
                        v12Held.removeAll(); v12HeldHtf.removeAll()
                    }
                }
                if settings.v10Enabled && settings.earlyExit && trendSide == 1, let eb = entryBar,
                   i > eb && i - eb >= settings.earlyExitBars && v112BoxBroke != eb {
                    exitReference = true; exitSide = 1; exitPeakR = peakR
                    exitRefPrice = b.close; trendSide = 0
                    if showExitLabels && !v10OnlyJoint {
                        labels.append(BurstChartLabel(time: b.time, price: b.close, text: "未突破离场\n\(PriceFormatter.format(b.close))", anchor: .above, bgHex: 0x1E222D, bgOpacity: 0.88, textHex: 0xD1D4DC, small: true, bold: false))
                    }
                }
            }

            let v112ChartShow = v112UseBox ? (v112BoxJoint && !v112BoxJointHtf) : v10JointEvent
            let v112HtfShow = v112UseBox ? (v112BoxJoint && v112BoxJointHtf) : v11HtfJointEvent
            let v112ChartLine: V10Line? = v112UseBox ? v12SelectedLine : v10JointLine
            let v11AnyJoint = v112ChartShow || v112HtfShow

            // --- Step E: V12.8 1H Roll Hints (chart guidance only) ---
            v128FrameLong = trendSide == 1 && entryBar != nil && entry.isFinite && initialStop.isFinite && risk.isFinite && entry > 0 && initialStop > 0 && risk > 0
            if isConfirmed {
                if !v128Enabled || !v128Supported || core.dataGap[i] || !core.pricesValid[i] || !v128FrameLong {
                    v128FrameEntryBar = nil; v128FrameConfirmTime = Double.nan; v128LastHourClose = nil
                    v128CandidateCount = 0; v128StructuralSetBar = nil; v128LastCandidatePrice = Double.nan
                    v128StructuralStop = Double.nan; v128RunningHigh = Double.nan; v128PreviousClose = Double.nan
                    v128PullbackLow = Double.nan; v128FrozenHurdle = Double.nan
                    v128Seeded = false; v128InPullback = false; v128EpisodeInvalid = false
                    v128EpisodePaused = false; v128HasStructuralProposal = false
                } else if referenceStarted || v128FrameEntryBar == nil || v128FrameEntryBar != entryBar {
                    v128FrameEntryBar = entryBar; v128FrameConfirmTime = closeTimeSec
                    v128LastHourClose = nil; v128CandidateCount = 0; v128StructuralSetBar = nil
                    v128LastCandidatePrice = entry; v128StructuralStop = initialStop; v128RunningHigh = entry
                    v128PreviousClose = Double.nan; v128PullbackLow = Double.nan; v128FrozenHurdle = Double.nan
                    v128Seeded = false; v128InPullback = false; v128EpisodeInvalid = false
                    v128EpisodePaused = false; v128HasStructuralProposal = false
                } else {
                    if v128HasStructuralProposal && !v128EpisodePaused, let sb = v128StructuralSetBar, i > sb, b.low <= v128StructuralStop {
                        v128EpisodePaused = true
                    }
                    // Resolve latest completed 1H candle strictly causally
                    let h1Bar: Candle? = {
                        if v128ChartIsH1 { return b }
                        while h1RollCursor + 1 < h1CompletedBars.count && h1CompletedBars[h1RollCursor + 1].time + 3600.0 <= b.time + 1.0 {
                            h1RollCursor += 1
                        }
                        return h1RollCursor >= 0 ? h1CompletedBars[h1RollCursor] : nil
                    }()
                    if let h1 = h1Bar, SpikeIndicatorMath.isValidBar(h1) {
                        let h1CloseT = h1.time + 3600.0
                        if v128LastHourClose == nil || abs(h1CloseT - v128LastHourClose!) > 1.0 {
                            let expectedFirst = ceil(v128FrameConfirmTime / 3600.0) * 3600.0
                            let beforeFrame = h1.time < expectedFirst - 1.0
                            let firstGap = !v128Seeded && !beforeFrame && h1.time > expectedFirst + 1.0
                            let laterGap = v128Seeded && v128LastHourClose != nil && abs(h1CloseT - (v128LastHourClose! + 3600.0)) > 1.0
                            v128LastHourClose = h1CloseT
                            if firstGap || laterGap {
                                v128EpisodeInvalid = true
                            } else if !beforeFrame && !v128EpisodeInvalid && !v128EpisodePaused {
                                if !v128Seeded {
                                    v128RunningHigh = max(entry, h1.high)
                                    v128PreviousClose = h1.close
                                    v128Seeded = true
                                } else if !v128InPullback {
                                    if h1.close < v128PreviousClose {
                                        v128InPullback = true
                                        v128FrozenHurdle = v128RunningHigh
                                        v128PullbackLow = h1.low
                                    } else {
                                        v128RunningHigh = max(v128RunningHigh, h1.high)
                                    }
                                } else {
                                    v128PullbackLow = min(v128PullbackLow, h1.low)
                                    if h1.close > v128FrozenHurdle {
                                        let prop = floor(v128PullbackLow / tick) * tick - tick
                                        let improves = prop > v128StructuralStop && prop > 0 && prop < h1.close
                                        let availCross = !v128ChartIsH1 && improves && b.low <= prop
                                        if improves {
                                            v128StructuralStop = prop; v128StructuralSetBar = i; v128HasStructuralProposal = true
                                        }
                                        if availCross { v128EpisodePaused = true }
                                        let elig = improves && !availCross && trendSide == 1
                                            && b.close >= entry + 2.0 * risk && h1.close >= entry + 2.0 * risk
                                            && b.close > v128LastCandidatePrice && b.close > prop
                                        if elig && v128CandidateCount < 2 {
                                            v128CandidateCount += 1
                                            v128LastCandidatePrice = b.close
                                            if !v126Minimal {
                                                let off = (core.atr[i].isFinite ? core.atr[i] : 0) * 0.25
                                                labels.append(BurstChartLabel(
                                                    time: b.time, price: max(tick, b.low - off),
                                                    text: "add候选\(v128CandidateCount)",
                                                    anchor: .below, bgHex: bullHex, bgOpacity: 0.20, textHex: bullHex, small: true, bold: true
                                                ))
                                            }
                                        }
                                        v128RunningHigh = max(v128RunningHigh, h1.high)
                                        v128InPullback = false; v128PullbackLow = Double.nan; v128FrozenHurdle = Double.nan
                                    }
                                }
                                v128PreviousClose = h1.close
                            }
                        }
                    }
                }
            }
            if v128Enabled && v128Supported && v128FrameLong && v128HasStructuralProposal && !v128EpisodePaused && !v128EpisodeInvalid && !v126Minimal {
                v128StopSeries[i] = v128StructuralStop
            }

            // --- Step F: Archive Joint & Ordinary Break Trendlines ---
            let v10JointVisible = settings.v10Enabled && (v10ShowJoint || v10OnlyJoint) && v112ChartShow
            let v11HtfJointVisible = settings.v10Enabled && (v10ShowJoint || v10OnlyJoint) && v112HtfShow

            if isConfirmed && v10JointVisible, let ln = v112ChartLine {
                let endBar = i + settings.extendBars
                let endTime = filtered[i].time + Double(settings.extendBars) * period.seconds
                let trend = V131TrendPolyline(
                    startTime: filtered[ln.ax].time, startPrice: ln.ap,
                    endTime: endTime, endPrice: ln.at(endBar, isLog: isLog),
                    isLogScale: isLog, isHtf: false, isJoint: true, isActive: false, isDiagnostic: false,
                    dashed: false, dotted: false, lineWidth: CGFloat(settings.jointLineWidth),
                    opacity: settings.jointFadeOpacity, customColorHex: localLineCol
                )
                let tag: BurstChartLabel? = (v126Minimal || !v130LegacyVisible) ? nil : BurstChartLabel(
                    time: b.time, price: max(tick, b.low - (v10Atr[i].isFinite ? v10Atr[i] : 0) * 0.8),
                    text: "bk+spike", anchor: .none, bgHex: nil, bgOpacity: 0, textHex: settings.jointLabelHex, small: false, bold: true
                )
                let marks = (v10ShowABC && settings.abcKeep > 0) ? makeIndexMarks(ln: ln, breakBar: ln.brokenBar, toneHex: localLabelHex, withOk: false) : []
                let (rS, rE, rP, rB) = regionFor(aStart: filtered[ln.ax].time, aEnd: filtered[ln.ax].time + period.seconds, aPrice: ln.ap, curAtr: v10Atr[i])
                signalHistory.append(SignalDrawingRecord(trend: trend, tag: tag, marks: marks, breakContext: 0, pivotB: 0, pivotPrice: 0, firstBreak: i, breakCount: 1, breakCaption: "bk+spike", regionStart: rS, regionEnd: rE, regionPrice: rP, regionBand: rB))
                trimSignalHistory()
            }

            if isConfirmed && v11HtfJointVisible {
                let axT = (v12BreakFirst && v112BoxJointHtf) ? (v12SelectedHtf?.axT ?? v11HtfAxT) : v11HtfAxT
                let ap = (v12BreakFirst && v112BoxJointHtf) ? (v12SelectedHtf?.ap ?? v11HtfAp) : v11HtfAp
                let bxT = (v12BreakFirst && v112BoxJointHtf) ? (v12SelectedHtf?.bxT ?? v11HtfBxT) : v11HtfBxT
                let bp = (v12BreakFirst && v112BoxJointHtf) ? (v12SelectedHtf?.bp ?? v11HtfBp) : v11HtfBp
                let cxT = (v12BreakFirst && v112BoxJointHtf) ? (v12SelectedHtf?.cxT ?? v11HtfCxT) : v11HtfCxT
                let cp = (v12BreakFirst && v112BoxJointHtf) ? (v12SelectedHtf?.cp ?? v11HtfCp) : v11HtfCp
                let brkT = (v12BreakFirst && v112BoxJointHtf) ? (v12SelectedHtf?.breakTime ?? v11HtfBreakT) : v11HtfBreakT
                if axT.isFinite && bxT.isFinite && bxT != axT {
                    let htfEnd = b.time + Double(settings.extendBars) * period.seconds
                    let trend = V131TrendPolyline(
                        startTime: axT, startPrice: ap,
                        endTime: htfEnd, endPrice: timePrice(ta: axT, pa: ap, tb: bxT, pb: bp, t: htfEnd, isLog: isLog),
                        isLogScale: isLog, isHtf: true, isJoint: true, isActive: false, isDiagnostic: false,
                        dashed: false, dotted: false, lineWidth: CGFloat(settings.jointLineWidth),
                        opacity: settings.jointFadeOpacity, customColorHex: htfLineCol
                    )
                    let tag: BurstChartLabel? = (v126Minimal || !v130LegacyVisible) ? nil : BurstChartLabel(
                        time: b.time, price: max(tick, b.low - (v10Atr[i].isFinite ? v10Atr[i] : 0) * 0.8),
                        text: "bk+spike", anchor: .none, bgHex: nil, bgOpacity: 0, textHex: htfLabelHex, small: false, bold: true
                    )
                    let marks = (v10ShowABC && settings.abcKeep > 0) ? makeTimeMarks(axT: axT, ap: ap, bxT: bxT, bp: bp, cxT: cxT, cp: cp, breakT: brkT, toneHex: htfLabelHex) : []
                    let (rS, rE, rP, rB) = regionFor(aStart: axT, aEnd: axT + htfTargetSec, aPrice: ap, curAtr: v10Atr[i])
                    signalHistory.append(SignalDrawingRecord(trend: trend, tag: tag, marks: marks, breakContext: 0, pivotB: 0, pivotPrice: 0, firstBreak: i, breakCount: 1, breakCaption: "bk+spike", regionStart: rS, regionEnd: rE, regionPrice: rP, regionBand: rB))
                    trimSignalHistory()
                }
            }

            if isConfirmed && !v10OnlyJoint && settings.v10Enabled && v10ShowBreak && v10BreakEvent && !v10JointVisible, let item = v11LastBroken {
                if !tryMergeBreak(context: 1, pivotB: Int64(item.bx), pivotPrice: item.bp, eventBar: i) {
                    let endBar = i + settings.extendBars
                    let endTime = b.time + Double(settings.extendBars) * period.seconds
                    let trend = V131TrendPolyline(
                        startTime: filtered[item.ax].time, startPrice: item.ap,
                        endTime: endTime, endPrice: item.at(endBar, isLog: isLog),
                        isLogScale: isLog, isHtf: false, isJoint: false, isActive: false, isDiagnostic: false,
                        dashed: false, dotted: false, lineWidth: CGFloat(settings.lineWidth),
                        opacity: settings.historyFadeOpacity, customColorHex: localLineCol
                    )
                    let tag: BurstChartLabel? = v126Minimal ? nil : BurstChartLabel(
                        time: b.time, price: max(tick, b.low - (v10Atr[i].isFinite ? v10Atr[i] : 0) * 0.8),
                        text: "bk", anchor: .none, bgHex: nil, bgOpacity: 0, textHex: settings.breakLabelHex, small: true, bold: false
                    )
                    let marks = (v10ShowABC && settings.abcKeep > 0) ? makeIndexMarks(ln: item, breakBar: item.brokenBar, toneHex: localLabelHex, withOk: false) : []
                    let (rS, rE, rP, rB) = regionFor(aStart: filtered[item.ax].time, aEnd: filtered[item.ax].time + period.seconds, aPrice: item.ap, curAtr: v10Atr[i])
                    signalHistory.append(SignalDrawingRecord(trend: trend, tag: tag, marks: marks, breakContext: 1, pivotB: Int64(item.bx), pivotPrice: item.bp, firstBreak: i, breakCount: 1, breakCaption: "bk", regionStart: rS, regionEnd: rE, regionPrice: rP, regionBand: rB))
                    trimSignalHistory()
                }
            }

            if isConfirmed && !v10OnlyJoint && v11HtfOn && v11ShowHtfBreak && v11HtfBreakKnown && !v11HtfJointVisible {
                if !tryMergeBreak(context: 2, pivotB: Int64(v11HtfBxT), pivotPrice: v11HtfBp, eventBar: i) {
                    let endT = b.time + Double(settings.extendBars) * period.seconds
                    let trend = V131TrendPolyline(
                        startTime: v11HtfAxT, startPrice: v11HtfAp,
                        endTime: endT, endPrice: timePrice(ta: v11HtfAxT, pa: v11HtfAp, tb: v11HtfBxT, pb: v11HtfBp, t: endT, isLog: isLog),
                        isLogScale: isLog, isHtf: true, isJoint: false, isActive: false, isDiagnostic: false,
                        dashed: false, dotted: false, lineWidth: CGFloat(settings.lineWidth),
                        opacity: settings.historyFadeOpacity, customColorHex: htfLineCol
                    )
                    let cap = "bk \(htfLabel)"
                    let gapMult = 0.8 + (v10BreakEvent ? 0.6 : 0.0)
                    let tag: BurstChartLabel? = v126Minimal ? nil : BurstChartLabel(
                        time: b.time, price: max(tick, b.low - (v10Atr[i].isFinite ? v10Atr[i] : 0) * gapMult),
                        text: cap, anchor: .none, bgHex: nil, bgOpacity: 0, textHex: htfLabelHex, small: true, bold: false
                    )
                    let marks = (v10ShowABC && settings.abcKeep > 0) ? makeTimeMarks(axT: v11HtfAxT, ap: v11HtfAp, bxT: v11HtfBxT, bp: v11HtfBp, cxT: v11HtfCxT, cp: v11HtfCp, breakT: v11HtfBreakT, toneHex: htfLabelHex) : []
                    let (rS, rE, rP, rB) = regionFor(aStart: v11HtfAxT, aEnd: v11HtfAxT + htfTargetSec, aPrice: v11HtfAp, curAtr: v10Atr[i])
                    signalHistory.append(SignalDrawingRecord(trend: trend, tag: tag, marks: marks, breakContext: 2, pivotB: Int64(v11HtfBxT), pivotPrice: v11HtfBp, firstBreak: i, breakCount: 1, breakCaption: cap, regionStart: rS, regionEnd: rE, regionPrice: rP, regionBand: rB))
                    trimSignalHistory()
                }
            }

            // --- Step G: Legacy V9 Triangles, Labels, Sub-pane Dots & RR Boxes ---
            if isConfirmed && sigSide != 0 && v130LegacyVisible && !v126Minimal && !v10OnlyJoint {
                triangles.append(SpikeV9SignalTriangle(barIndex: i, time: b.time, price: sigSide == 1 ? b.low : b.high, isLong: sigSide == 1))
                subMarkers.append(BurstSubPaneMarker(barIndex: i, time: b.time, value: core.imacd.md[i], isBullish: sigSide == 1, caption: nil))
                if showLabels {
                    let col = sigSide == 1 ? bullHex : bearHex
                    let off = (core.atr[i].isFinite ? core.atr[i] : 0) * 0.35
                    labels.append(BurstChartLabel(time: b.time, price: sigSide == 1 ? b.low - off : b.high + off, text: PriceFormatter.format(b.close), anchor: sigSide == 1 ? .below : .above, bgHex: col, bgOpacity: 0.14, textHex: col, small: true, bold: false))
                }
            }

            if isConfirmed {
                let rrCloseTime = closeTimeSec
                let rrRightTime = rrCloseTime + Double(settings.rrAhead) * period.seconds
                if referenceGap, let idx = activeRRIdx, idx < rrStates.count {
                    rrStates[idx].endTime = i > 0 ? (filtered[i - 1].time + period.seconds) : b.time
                    rrStates[idx].ended = true; activeRRIdx = nil
                }
                if let idx = activeRRIdx, idx < rrStates.count, !exitReference, rrStates[idx].hidden, rrStates[idx].side == 1, v11AnyJoint {
                    rrStates[idx].hidden = false
                }
                if let idx = activeRRIdx, idx < rrStates.count {
                    let ended = exitReference
                    let gPeak = ended ? exitPeakR : peakR
                    rrStates[idx].maximum = max(rrStates[idx].maximum, gPeak.isFinite ? gPeak : 0.0)
                    rrStates[idx].endTime = ended ? rrCloseTime : rrRightTime
                    if showMilestones && !v10OnlyJoint {
                        if rrStates[idx].maximum >= 3.0 && !rrStates[idx].hit3R { rrStates[idx].hit3R = true; rrStates[idx].milestoneTimes[3.0] = b.time }
                        if rrStates[idx].maximum >= 5.0 && !rrStates[idx].hit5R { rrStates[idx].hit5R = true; rrStates[idx].milestoneTimes[5.0] = b.time }
                        if rrStates[idx].maximum >= 10.0 && !rrStates[idx].hit10R { rrStates[idx].hit10R = true; rrStates[idx].milestoneTimes[10.0] = b.time }
                    }
                    if ended {
                        rrStates[idx].ended = true
                        if exitRefPrice.isFinite {
                            rrStates[idx].exitPrice = exitRefPrice
                            rrStates[idx].exitGrossR = Double(rrStates[idx].side) * (exitRefPrice - rrStates[idx].entry) / rrStates[idx].distance
                        }
                        if rrStates[idx].hidden {
                            rrStates.remove(at: idx)
                        }
                        activeRRIdx = nil
                    }
                }
                if referenceStarted && showRisk && settings.rrShow {
                    let dist = Double(trendSide) * (entry - initialStop)
                    if entry.isFinite && initialStop.isFinite && entry > 0 && initialStop > 0 && dist > 0 {
                        while rrStates.count >= max(1, settings.rrKeep) {
                            rrStates.removeFirst()
                            if let a = activeRRIdx { activeRRIdx = a > 0 ? a - 1 : nil }
                        }
                        let rrHide = v10OnlyJoint && !(v11AnyJoint && trendSide == 1)
                        rrStates.append(ActiveRRState(
                            side: trendSide, startTime: b.time, entry: entry, stop: initialStop,
                            distance: dist, endTime: rrRightTime, maximum: 0.0, ended: false, hidden: rrHide,
                            exitPrice: nil, exitGrossR: nil
                        ))
                        activeRRIdx = rrStates.count - 1
                    }
                }
            }

            // --- Step H: V12.6 Break Hold + Pin Bar Candle Coloring ---
            var v126LocalPaint = false
            var v126HtfPaint = false
            if isConfirmed {
                if core.dataGap[i] || !core.pricesValid[i] {
                    v126LocalLine = nil; v126LocalStart = nil; v126HtfStart = nil
                } else {
                    if settings.v10Enabled && v11UseChart && v10BreakEvent, let lb = v11LastBroken {
                        let sameEp = v126LocalStart != nil && v126LocalB == lb.bx && abs(v126LocalBp - lb.bp) < tick * 0.5 && (i - v126LocalStart! <= 8)
                        if !sameEp {
                            v126LocalLine = lb; v126LocalStart = i; v126LocalB = lb.bx; v126LocalBp = lb.bp
                        }
                    }
                    if v11HtfBreakKnown {
                        let sameEp = v126HtfStart != nil && abs(v126HtfB - v11HtfBxT) < 1.0 && abs(v126HtfBp - v11HtfBp) < tick * 0.5 && (i - v126HtfStart! <= 8)
                        if !sameEp {
                            v126HtfStart = i; v126HtfA = v11HtfAxT; v126HtfAp = v11HtfAp; v126HtfB = v11HtfBxT; v126HtfBp = v11HtfBp
                        }
                    }
                    if let ll = v126LocalLine, let ls = v126LocalStart {
                        let y = ll.at(i, isLog: isLog)
                        if y <= 0 || b.close <= y { v126LocalLine = nil } else { v126LocalPaint = (i - ls) < settings.breakBars }
                    }
                    if v126HtfA.isFinite, let hs = v126HtfStart {
                        let y = timePrice(ta: v126HtfA, pa: v126HtfAp, tb: v126HtfB, pb: v126HtfBp, t: b.time, isLog: isLog)
                        if y <= 0 || b.close <= y { v126HtfA = Double.nan } else { v126HtfPaint = (i - hs) < settings.breakBars }
                    }
                }
                let rng = b.high - b.low
                let body = abs(b.close - b.open)
                let loWick = min(b.open, b.close) - b.low
                let hiWick = b.high - max(b.open, b.close)
                let pinReady = core.pricesValid[i] && rng >= 4.0 * tick && body <= 0.30 * rng
                let loPin = pinReady && loWick >= 0.60 * rng && hiWick <= 0.20 * rng
                let hiPin = pinReady && hiWick >= 0.60 * rng && loWick <= 0.20 * rng
                let pinTone: UInt32? = settings.paintPin ? (loPin ? settings.lowerPinHex : hiPin ? settings.upperPinHex : nil) : nil
                let breakTone: UInt32? = (settings.paintBreak && (v126LocalPaint || v126HtfPaint))
                    ? (settings.customBreakColor ? settings.breakColorHex : (v126LocalPaint ? localLabelHex : htfLabelHex))
                    : nil
                let legTone: UInt32? = (v130LegacyVisible && !v126Minimal && !v10OnlyJoint && sigSide != 0) ? settings.signalColorHex : nil
                barColors[i] = (settings.pinPriority && pinTone != nil) ? pinTone : (breakTone ?? pinTone ?? legTone)
            }

            // --- Step I: V13.0 / V13.1 Retest & Rebreak Layer ---
            if v130Retest {
                var v130BarProt = (v130Side != 0) ? v130Protection : Double.nan
                var v130Exited = false
                var v130ExitPrice = Double.nan
                var v130ExitReason = ""

                let rLong = SpikeIndicatorMath.burstRisk(side: 1, entry: b.close, extreme: core.recentLow[i], atr: core.atr[i], floorAtr: SpikeBurstV9Engine.riskFloor, bufferAtr: SpikeBurstV9Engine.stopBuffer, tick: tick)
                let rShort = SpikeIndicatorMath.burstRisk(side: -1, entry: b.close, extreme: core.recentHigh[i], atr: core.atr[i], floorAtr: SpikeBurstV9Engine.riskFloor, bufferAtr: SpikeBurstV9Engine.stopBuffer, tick: tick)
                let stopHistValid = core.pricesValid[i] && i >= SpikeBurstV9Engine.stopLen - 1 && barsSinceGap >= SpikeBurstV9Engine.stopLen

                if isConfirmed {
                    if core.dataGap[i] || !core.pricesValid[i] {
                        v130Side = 0; v130ReversePending = false; v130Scheduled = nil
                        v130Queue.removeAll()
                        v130LastStatus = (!core.pricesValid[i] ? "OHLC无效" : "数据断档") + "：等待新候选"
                        if let bIdx = v130ActiveBoxIdx, bIdx < v130Boxes.count, i > 0 {
                            let old = v130Boxes[bIdx]
                            v130Boxes[bIdx] = V131RetestBox(startTime: old.startTime, endTime: filtered[i - 1].time, entry: old.entry, stop: old.stop, target3R: old.target3R, side: old.side)
                            v130ActiveBoxIdx = nil
                        }
                    } else {
                        if v130Side != 0 && v130ReversePending {
                            v130Exited = true; v130ExitPrice = b.open
                            v130ExitReason = (v130Side == 1 ? b.open <= v130Protection : b.open >= v130Protection) ? "开盘越过保护" : "原始反向后次开"
                            v130ReversePending = false
                        }

                        if let sched = v130Scheduled, let sb = v130ScheduledBar, i == sb + 1 && v130Side == 0 {
                            let dist = Double(sched.side) * (b.open - sched.stop)
                            if b.open > 0 && dist > 0 {
                                v130Side = sched.side; v130Entry = b.open
                                v130InitialStop = sched.stop; v130Risk = dist; v130Protection = sched.stop
                                v130BarProt = sched.stop; v130Peak = 0.0; v130Armed = false; v130ReversePending = false
                                v130FillCount += 1; v130LastStatus = "次开参考已建立"
                                if settings.showRetestRisk && !v126Minimal {
                                    while v130Boxes.count >= 20 {
                                        v130Boxes.removeFirst()
                                        if let a = v130ActiveBoxIdx { v130ActiveBoxIdx = a > 0 ? a - 1 : nil }
                                    }
                                    let t3 = max(tick, v130Entry + Double(v130Side) * 3.0 * v130Risk)
                                    v130Boxes.append(V131RetestBox(startTime: b.time, endTime: b.time + period.seconds, entry: v130Entry, stop: v130InitialStop, target3R: t3, side: v130Side))
                                    v130ActiveBoxIdx = v130Boxes.count - 1
                                }
                                if showLabels {
                                    let col = v130Side == 1 ? bullHex : bearHex
                                    labels.append(BurstChartLabel(time: b.time, price: b.open, text: "次开 \(PriceFormatter.format(b.open))", anchor: v130Side == 1 ? .below : .above, bgHex: col, bgOpacity: 0.16, textHex: col, small: true, bold: false))
                                }
                            } else {
                                v130LastStatus = "确认后次开风险无效"
                            }
                        }
                        v130Scheduled = nil

                        if v130Side != 0 && !v130Exited {
                            let stopTouched = (v130Side == 1) ? (b.low <= v130Protection) : (b.high >= v130Protection)
                            if stopTouched {
                                v130Exited = true
                                v130ExitPrice = (v130Side == 1) ? min(b.open, v130Protection) : max(b.open, v130Protection)
                                v130ExitReason = "保护触及"
                            } else {
                                v130Peak = max(v130Peak, Double(v130Side) * ((v130Side == 1 ? b.high : b.low) - v130Entry) / v130Risk)
                                let closeR = Double(v130Side) * (b.close - v130Entry) / v130Risk
                                v130Armed = v130Armed || closeR >= SpikeBurstV9Engine.armR
                                if v130Armed && core.atr[i].isFinite && core.atr[i] > 0 {
                                    let rawP = b.close - Double(v130Side) * trailAtr * core.atr[i]
                                    let nextP = (v130Side == 1) ? floor(rawP / tick) * tick : ceil(rawP / tick) * tick
                                    v130Protection = (v130Side == 1) ? max(v130Protection, nextP) : min(v130Protection, nextP)
                                }
                                v130ReversePending = (rawSide == -v130Side)
                            }
                        }

                        if v130Side != 0, let bIdx = v130ActiveBoxIdx, bIdx < v130Boxes.count {
                            let old = v130Boxes[bIdx]
                            let rightT = v130Exited ? max(old.startTime + period.seconds, b.time) : (b.time + period.seconds)
                            v130Boxes[bIdx] = V131RetestBox(startTime: old.startTime, endTime: rightT, entry: old.entry, stop: old.stop, target3R: old.target3R, side: old.side)
                        }
                        if v130Exited {
                            let netR = (Double(v130Side) * (v130ExitPrice / v130Entry - 1.0) - SpikeBurstV9Engine.roundTripCost) * v130Entry / v130Risk
                            v130LastStatus = "\(v130ExitReason) · 净 \(String(format: "%.2f", netR))R"
                            if settings.showRetestRisk && !v126Minimal {
                                labels.append(BurstChartLabel(time: b.time, price: v130ExitPrice, text: String(format: "结束 %.2fR", netR), anchor: .none, bgHex: nil, bgOpacity: 0, textHex: netR > 0 ? bullHex : bearHex, small: true, bold: false))
                            }
                            v130Side = 0; v130ReversePending = false; v130ActiveBoxIdx = nil
                        }

                        var q = 0
                        while q < v130Queue.count {
                            var item = v130Queue[q]
                            let age = i - item.anchor
                            let st = v130Step(stage: item.stage, extreme: item.extreme, side: item.side, level: item.level, stop: item.stop, age: age, open: b.open, high: b.high, low: b.low, close: b.close, gap: false, rawSide: rawSide, limit: 24)
                            if st.nextStage == 1 && item.stage == 0 { item.breakout = i }
                            if st.nextStage == 2 && item.stage == 1 { item.retest = i }
                            item.stage = st.nextStage; item.extreme = st.nextExtreme
                            v130Queue[q] = item
                            if st.result == 1 {
                                if v130Side == 0 && v130Scheduled == nil {
                                    v130Scheduled = item; v130ScheduledBar = i
                                    v130ConfirmedCount += 1; v130LastConfirm = closeTimeSec; v130LastConfirmPrice = b.close
                                    v130LastStatus = "回踩再突破已确认；等待次开"
                                    if showLabels {
                                        let col = item.side == 1 ? bullHex : bearHex
                                        let off = (core.atr[i].isFinite ? core.atr[i] : 0) * 0.4
                                        labels.append(BurstChartLabel(time: b.time, price: item.side == 1 ? b.low - off : b.high + off, text: "\(item.side == 1 ? "回踩多" : "回踩空") · \(PriceFormatter.format(b.close))", anchor: item.side == 1 ? .below : .above, bgHex: col, bgOpacity: 0.20, textHex: col, small: true, bold: true))
                                    }
                                    subMarkers.append(BurstSubPaneMarker(barIndex: i, time: b.time, value: core.imacd.md[i], isBullish: item.side == 1, caption: nil))
                                } else {
                                    v130OccupiedCount += 1
                                }
                            } else if st.result > 1 {
                                if v130Side == 0 && v130Scheduled == nil {
                                    v130LastStatus = v130Reason(st.result)
                                }
                            }
                            if st.result != 0 { v130Queue.remove(at: q) } else { q += 1 }
                        }

                        let anchorSide = (settings.armSource == .joint) ? (v11AnyJoint ? 1 : 0) : sigSide
                        let anchorValid = (anchorSide == 1) ? rLong.valid : (anchorSide == -1 ? rShort.valid : false)
                        if anchorSide != 0 && anchorValid && stopHistValid {
                            v130Queue.append(V130Candidate(anchor: i, anchorTime: closeTimeSec, side: anchorSide, level: anchorSide == 1 ? b.high : b.low, stop: anchorSide == 1 ? rLong.stop : rShort.stop))
                        }
                    }
                }

                if settings.showRetestRisk && !v126Minimal && (v130Side != 0 || v130Exited) {
                    v130ProtArr[i] = v130BarProt
                    v130EntryArr[i] = v130Entry
                }
                if settings.showLevels && !v126Minimal, let head = v130Queue.first {
                    v130WaitLvlArr[i] = head.level
                    v130WaitExtArr[i] = head.extreme
                }
            }
        }

        // MARK: - Assemble Final Renderable Trendlines, Labels, RR Boxes & Panels

        var trendlines: [V131TrendPolyline] = []
        var abcMarks: [BurstChartLabel] = []

        // 1. Archived historical signals & break lines
        for rec in signalHistory {
            trendlines.append(rec.trend)
            if let t = rec.tag { labels.append(t) }
            abcMarks.append(contentsOf: rec.marks)
        }

        // 2. Active current chart candidate main line
        if settings.v10Enabled && v10ShowLine && !v10OnlyJoint, let m = v10Main, let closedBar = v10ClosedBar,
           !(m.joined && v10ShowJoint), (m.phase == 1 || (settings.keepStopped && m.phase == 3)) {
            let endBar: Int? = (m.phase == 1) ? (closedBar + settings.lineAhead) : ((m.phase == 2 && m.brokenBar != nil) ? (m.brokenBar! + settings.extendBars) : m.stopped)
            if let eb = endBar, eb > m.ax, closedBar - m.ax < 9000 {
                let endTime = filtered[closedBar].time + Double(eb - closedBar) * period.seconds
                trendlines.append(V131TrendPolyline(
                    startTime: filtered[m.ax].time, startPrice: m.ap,
                    endTime: endTime, endPrice: m.at(eb, isLog: isLog),
                    isLogScale: isLog, isHtf: false, isJoint: false, isActive: m.phase == 1, isDiagnostic: false,
                    dashed: false, dotted: false, lineWidth: CGFloat(settings.lineWidth),
                    opacity: m.phase == 1 ? 0.95 : 0.35, customColorHex: localLineCol
                ))
                if v10ShowABC {
                    abcMarks.append(contentsOf: makeIndexMarks(ln: m, breakBar: m.phase == 2 ? m.brokenBar : nil, toneHex: localLabelHex, withOk: true))
                }
            }
        }

        // 3. Active HTF candidate line (dashed)
        if settings.v10Enabled && v11HtfOn && !v10OnlyJoint && v11ShowHtfLine,
           let ho = latestHtfOut, let axT = ho.aAxT, let bxT = ho.aBxT, let cxT = ho.aCxT, bxT != axT {
            let activeEnd = last.time + Double(settings.lineAhead) * period.seconds
            trendlines.append(V131TrendPolyline(
                startTime: axT, startPrice: ho.aAp,
                endTime: activeEnd, endPrice: timePrice(ta: axT, pa: ho.aAp, tb: bxT, pb: ho.aBp, t: activeEnd, isLog: isLog),
                isLogScale: isLog, isHtf: true, isJoint: false, isActive: true, isDiagnostic: false,
                dashed: true, dotted: false, lineWidth: CGFloat(settings.lineWidth),
                opacity: 0.80, customColorHex: htfLineCol
            ))
            if v10ShowABC {
                abcMarks.append(contentsOf: makeTimeMarks(axT: axT, ap: ho.aAp, bxT: bxT, bp: ho.aBp, cxT: cxT, cp: ho.aCp, breakT: nil, toneHex: htfLabelHex))
            }
        }

        // 4. Diagnostic: all active candidate lines in pool (dotted)
        if settings.v10Enabled && v112ShowAllLines, let closedBar = v10ClosedBar {
            let eb = closedBar + settings.lineAhead
            let endTime = filtered[closedBar].time + Double(settings.lineAhead) * period.seconds
            for item in v10Tracks where item.phase == 1 && closedBar - item.ax < 9000 {
                trendlines.append(V131TrendPolyline(
                    startTime: filtered[item.ax].time, startPrice: item.ap,
                    endTime: endTime, endPrice: item.at(eb, isLog: isLog),
                    isLogScale: isLog, isHtf: false, isJoint: false, isActive: false, isDiagnostic: true,
                    dashed: false, dotted: true, lineWidth: 1.0,
                    opacity: 0.45, customColorHex: localLineCol
                ))
                abcMarks.append(BurstChartLabel(time: filtered[item.cx].time, price: item.cp, text: "#\(item.uid)", anchor: .above, bgHex: nil, bgOpacity: 0, textHex: localLabelHex, small: true, bold: false))
            }
        }

        // 5. Legacy V9 RR Boxes
        var rrGroups: [BurstRRBoxGroup] = []
        if showRisk && settings.rrShow {
            for (idx, st) in rrStates.enumerated() where !st.hidden {
                let isLiveGroup = (idx == activeRRIdx && !st.ended)
                let extentR = max(3.0, st.maximum)
                let extent = st.entry + Double(st.side) * extentR * st.distance
                var tLines: [BurstGuideLine] = [], tLabels: [BurstChartLabel] = []
                var mLines: [BurstGuideLine] = [], mLabels: [BurstChartLabel] = []
                if showMilestones {
                    for slot in 1...3 {
                        if slot == 3 && st.hit3R { continue }
                        let tp = st.entry + Double(st.side) * Double(slot) * st.distance
                        if tp > 0 {
                            tLines.append(BurstGuideLine(startTime: st.startTime, endTime: st.endTime, price: tp, colorHex: bullHex, opacity: 0.28, dashed: true, lineWidth: 1.0))
                            if isLiveGroup {
                                tLabels.append(BurstChartLabel(time: st.endTime, price: tp, text: "\(slot)R · \(PriceFormatter.format(tp))", anchor: .left, bgHex: nil, bgOpacity: 0, textHex: bullHex, small: true, bold: false))
                            }
                        }
                    }
                    if !v10OnlyJoint {
                        for lvl in [3.0, 5.0, 10.0] {
                            if let hitT = st.milestoneTimes[lvl] {
                                let mp = st.entry + Double(st.side) * lvl * st.distance
                                if mp > 0 {
                                    mLines.append(BurstGuideLine(startTime: st.startTime, endTime: st.endTime, price: mp, colorHex: bullHex, opacity: 0.65, dashed: true, lineWidth: 1.0))
                                    mLabels.append(BurstChartLabel(time: hitT, price: mp, text: "\(Int(lvl))R 已达", anchor: .left, bgHex: bullHex, bgOpacity: 0.14, textHex: bullHex, small: true, bold: false))
                                }
                            }
                        }
                    }
                }
                let peakTxt = (showMilestones && st.maximum < 3.0) ? "" : (st.maximum >= 3.0 ? String(format: "峰值 %.2fR · %@", st.maximum, PriceFormatter.format(extent)) : "3R 观察位 · \(PriceFormatter.format(extent))")
                rrGroups.append(BurstRRBoxGroup(
                    side: st.side, startTime: st.startTime, endTime: st.endTime,
                    entry: st.entry, stop: st.stop, rewardExtent: extent, maxPeakR: st.maximum,
                    ended: st.ended, exitPrice: st.exitPrice, exitGrossR: st.exitGrossR, hidden: false,
                    targetLines: tLines, targetLabels: tLabels, milestoneLines: mLines, milestoneLabels: mLabels,
                    entryTagText: PriceFormatter.format(st.entry), stopTagText: "sl · \(PriceFormatter.format(st.stop))", peakTagText: peakTxt
                ))
            }
        }

        // 6. BB visibility & HTF filter stepline
        var bbU = Array(repeating: Double.nan, count: n)
        var bbL = Array(repeating: Double.nan, count: n)
        var bbM = Array(repeating: Double.nan, count: n)
        if showBb {
            for i in 0..<n where core.bbBandReady[i] && (!settings.bbOnlyCompressed || core.bbCompressed[i]) {
                bbU[i] = core.bbUpper[i]; bbL[i] = core.bbLower[i]
                if settings.bbShowBasis { bbM[i] = core.bbBasis[i] }
            }
        }
        let htfFilterLine: [Double]
        let htfFilterTitle: String?
        if h1SmaApplies && settings.showH1Sma60 && !v126Minimal {
            htfFilterLine = h1SmaSeries; htfFilterTitle = "1h SMA60"
        } else if m15EmaApplies && settings.showM15Ema120 && !v126Minimal {
            htfFilterLine = m15EmaSeries; htfFilterTitle = "15m EMA120"
        } else {
            htfFilterLine = []; htfFilterTitle = nil
        }

        // 7. Sub-pane IMACD & status panels
        var shownMd = core.imacd.md
        var shownSb = core.imacd.sb
        if isLastBarLive && n >= 2 {
            shownMd[n - 1] = core.imacd.md[n - 2]
            shownSb[n - 1] = core.imacd.sb[n - 2]
        }

        var panelRows: [BurstPanelRow] = []
        var secondaryRows: [BurstPanelRow] = []
        if showPanel {
            if v130Retest {
                panelRows = [
                    BurstPanelRow(label: "V13.1 · \(settings.armSource.label)", value: v130LastStatus, tone: v130Side == 0 ? .gold : .bull),
                    BurstPanelRow(label: "等待 / 获准 / 次开 / 跳过", value: "\(v130Queue.count) / \(v130ConfirmedCount) / \(v130FillCount) / \(v130OccupiedCount)", tone: .ink),
                    BurstPanelRow(label: "最近确认 · 北京", value: v130LastConfirm.map { "\(SpikeIndicatorMath.shanghaiCompactTime(epochSeconds: $0)) · \(PriceFormatter.format(v130LastConfirmPrice))" } ?? "—", tone: .ink),
                    BurstPanelRow(label: "追踪距离 / 周期研究", value: "\(period == .h1 ? "2ATR (1h)" : "4ATR") · \(period == .m15 || period == .h1 ? "已研究" : "未回测")", tone: .muted),
                ]
            } else {
                let stTxt = (v10OnlyJoint ? "仅联合 · " : "") + (trendSide == 1 ? "V9多头参考" : trendSide == -1 ? "V9空头参考" : "当前无跟踪参考")
                let recentJoint = v10LastJointTime.map { "\(SpikeIndicatorMath.shanghaiCompactTime(epochSeconds: $0)) · \(PriceFormatter.format(v10LastJointPrice)) · \(v10LastJointOrder)" } ?? "—"
                let htfState = !v11UseHtfSource ? "未启用" : !v11HtfOn ? "待拉取或无效" : "\(htfLabel) · \(v11LastHtfBreakTime.map { SpikeIndicatorMath.shanghaiCompactTime(epochSeconds: $0) } ?? "尚无突破") · \(v11HtfPairWhy)"
                panelRows = [
                    BurstPanelRow(label: "V13.1 · 原版参考", value: stTxt, tone: trendSide == 1 ? .bull : trendSide == -1 ? .bear : .muted),
                    BurstPanelRow(label: "参考 / 峰值", value: currentR.isFinite ? String(format: "%.2fR / %.2fR", currentR, peakR) : "—", tone: .ink),
                    BurstPanelRow(label: "最近原始确认", value: core.lastV9Reasons, tone: core.lastV9Reasons == "通过" ? .bull : .gold),
                    BurstPanelRow(label: "本周期结构 / 候选", value: "有效\(v10ActiveCount) · 待配\(v10WaitingCount) / \(v10Tracks.count) · \(v10PairWhy)", tone: .gold),
                    BurstPanelRow(label: "最近联合 · 北京", value: recentJoint, tone: .ink),
                    BurstPanelRow(label: "上级周期 · \(settings.pairRule.label)", value: htfState, tone: .htf),
                    BurstPanelRow(label: "局部回踩 / 持线", value: "\(v12LocalEnabledSummary(settings: settings, why: v12SearchWhy)) · 持\(v12Held.count + v12HeldHtf.count)", tone: .ink),
                ]
                if h1SmaApplies {
                    let v = h1SmaSeries.last ?? Double.nan
                    let s = v.isFinite ? "\(PriceFormatter.format(v)) · \(last.close > v ? "允许多头" : last.close < v ? "允许空头" : "暂停")" : "等待完整60小时"
                    panelRows.append(BurstPanelRow(label: "15m · 1h SMA60", value: s, tone: .ink))
                } else if m15EmaApplies {
                    let v = m15EmaSeries.last ?? Double.nan
                    let s = v.isFinite ? "\(PriceFormatter.format(v)) · \(last.close > v ? "允许多头" : last.close < v ? "允许空头" : "暂停")" : "等待完整15m历史"
                    panelRows.append(BurstPanelRow(label: "5m · 15m EMA120", value: s, tone: .ink))
                }
                if v128Enabled {
                    let v128Txt: String = !v128Supported ? "仅支持≤60m整除图"
                        : !v128FrameLong ? "等待原始V9多头参考"
                        : v128EpisodeInvalid ? "H1断档：本框停用"
                        : v128EpisodePaused ? "结构参考已触及"
                        : !v128Seeded ? "等待完整入场后H1"
                        : "候选 \(v128CandidateCount)/2 · 参考 \(PriceFormatter.format(v128StructuralStop))"
                    secondaryRows = [
                        BurstPanelRow(label: "V12.8 滚仓提示", value: v128Txt, tone: (v128EpisodeInvalid || v128EpisodePaused) ? .gold : .ink),
                        BurstPanelRow(label: "H1结构", value: v128HasStructuralProposal ? "\(PriceFormatter.format(v128StructuralStop)) · 非执行" : "尚无已提升参考", tone: .muted),
                    ]
                }
            }
        }

        let emptySix = BurstSixMASnapshot.empty
        return SpikeBurstV131Snapshot(
            fingerprint: fp,
            times: filtered.map(\.time),
            sixMA: showMas ? BurstSixMASnapshot(s20: core.six.s20, e20: core.six.e20, s60: core.six.s60, e60: core.six.e60, s120: core.six.s120, e120: core.six.e120) : emptySix,
            bb: BurstBBChannelSnapshot(upper: bbU, lower: bbL, basis: bbM, compressed: core.bbCompressed),
            htfFilterLine: htfFilterLine,
            htfFilterTitle: htfFilterTitle,
            visibleProtection: (showRisk && !v10OnlyJoint) ? visProt : [],
            visibleProtectionArmed: visProtArmed,
            visibleInitial: (showRisk && !v10OnlyJoint) ? visInit : [],
            visibleEntry: (showRisk && !v10OnlyJoint) ? visEntry : [],
            rrGroups: rrGroups,
            v128StructuralStop: v128StopSeries,
            v130Protection: v130ProtArr,
            v130Entry: v130EntryArr,
            v130WaitingLevel: v130WaitLvlArr,
            v130WaitingExtreme: v130WaitExtArr,
            v130Boxes: v130Boxes,
            trendlines: trendlines,
            triangles: triangles,
            labels: labels,
            abcMarks: abcMarks,
            barColors: barColors,
            subPane: BurstSubPaneData(
                times: filtered.map(\.time),
                md: shownMd,
                sb: shownSb,
                quietZeroLine: Array(repeating: Double.nan, count: n),
                markers: subMarkers,
                panelRows: panelRows,
                secondaryPanelRows: secondaryRows,
                hideOscillator: v126Minimal
            )
        )
    }

    private static func v12LocalEnabledSummary(settings: SpikeBurstV131Settings, why: String) -> String {
        settings.localEnabled ? why : "未启用"
    }
}

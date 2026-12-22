import Foundation
import SwiftUI

/// Native 1:1 port of `yoyo/evaluation/pine/spike_signal_cloud_v1_9.pine`.
/// Computes strictly causal:
/// - NY Monday complete ranges & 1.618 levels across full loaded history
/// - 12H EMA20/50 cloud signal reference plans (green profit box, red stop box, 5R / 10R / peak R ticks, key candle highlight)
/// - Current-timeframe Stoch(5,3,3) outside-1.618 Fanshen check (✓) / cross (×) glyphs
/// - NY Monday green (#30D158) / key signal blue (#0A84FF) / calm silver-grey (#8B9099) V1.9 candle roles.
struct V19WeekRange: Equatable, Identifiable {
    let weekKey: String
    let startTime: Double
    let readyTime: Double
    let expiresTime: Double
    let high: Double
    let low: Double

    var id: String { weekKey }
    var span: Double { high - low }
    var upper1618: Double { high + 0.618 * span }
    var lower1618: Double { low - 0.618 * span }
}

struct V19TradePlan: Equatable, Identifiable {
    let id: String
    let keyBarTime: Double
    let confirmedTime: Double
    let side: Int // 1 long, -1 short
    let entry: Double
    let confirmClose: Double?
    let stop: Double
    let target: Double
    let risk: Double
    let plannedRR: Double
    let peakR: Double
    let drawEndTime: Double
    /// Extended visual right bound (used only when `distinguishPreConfirmZone` is enabled):
    /// includes the exiting bar's close (min 1 signal bar width so first-bar exits never vanish),
    /// still strictly capped by the original 12-bar `drawEnd`, next signal, and replay cutoff.
    let inclusiveDrawEndTime: Double
    let ended: Bool
}

struct V19FanshenMarker: Equatable, Identifiable {
    let id: String
    let time: Double
    let price: Double
    let bullish: Bool // true -> green ✓ below low; false -> red × above high
}

struct V19KeyWindow: Equatable {
    let start: Double
    let end: Double
}

/// 1:1 port of `TrendRec` from `spike_signal_cloud_v1_9.pine` (4H Main Trendline Engine V1.3).
/// Retains BOTH the active live trendline (bright, extends right) and every historical broken/replaced trendline (faded, bounded in its own region).
struct V19TrendlineRec: Equatable, Identifiable {
    let seq: Int
    let startTime: Double
    let aTime: Double
    let aPrice: Double
    let bTime: Double
    let bPrice: Double
    let bornTime: Double
    let endTime: Double
    let isLive: Bool
    let isSupport: Bool

    var id: String { "\(isSupport ? "s" : "r")-\(seq)-\(Int64(aTime))" }

    func price(at time: Double) -> Double {
        let span = bTime - aTime
        guard abs(span) > 1e-6 else { return bPrice }
        return bPrice + (bPrice - aPrice) * (time - bTime) / span
    }
}

/// Display anchors only. Models and signals still use the completed range's readyTime.
struct MondayWickTimes: Equatable {
    var high: Double?
    var low: Double?
}

struct SpikeCloudV19Snapshot: Equatable {
    let fingerprint: String
    let weeks: [V19WeekRange]
    var mondayWicks: [String: MondayWickTimes] = [:]
    let plans: [V19TradePlan]
    let markers: [V19FanshenMarker]
    /// Sorted UTC open timestamps of confirmed 12H key bars.
    let keyCandleWindows: [V19KeyWindow]
    /// Full chronological list of 4H main resistance trendlines (historical faded + live bright).
    let trendlines: [V19TrendlineRec]

    static let empty = SpikeCloudV19Snapshot(
        fingerprint: "", weeks: [], plans: [], markers: [], keyCandleWindows: [], trendlines: []
    )
}

enum SpikeCloudV19Engine {
    private static let nyTimeZone = TimeZone(identifier: "America/New_York") ?? TimeZone(secondsFromGMT: -5 * 3600)!
    private static let step12H: Double = 43_200.0

    private static let nyCalendar: Calendar = {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = nyTimeZone
        return cal
    }()

    private static let weekKeyFmt: DateFormatter = {
        let f = DateFormatter()
        f.timeZone = nyTimeZone
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        return f
    }()

    /// Returns `(mondayStart, tuesdayStart, nextMondayStart)` in UTC epoch seconds (DST-aware America/New_York).
    static func nyMondayBounds(for epochSeconds: Double) -> (start: Double, ready: Double, expires: Double, key: String) {
        let cal = nyCalendar
        let date = Date(timeIntervalSince1970: epochSeconds)
        let comps = cal.dateComponents([.year, .month, .day, .weekday], from: date)
        // Greg weekday: Sun=1, Mon=2 ... Sat=7 -> days since Monday = (weekday + 5) % 7
        let offset = ((comps.weekday ?? 2) + 5) % 7
        var base = DateComponents()
        base.year = comps.year
        base.month = comps.month
        base.day = (comps.day ?? 1) - offset
        base.hour = 0
        base.minute = 0
        base.second = 0
        let monDate = cal.date(from: base) ?? date
        let tueDate = cal.date(byAdding: .day, value: 1, to: monDate) ?? monDate.addingTimeInterval(86_400)
        let nextMonDate = cal.date(byAdding: .day, value: 7, to: monDate) ?? monDate.addingTimeInterval(7 * 86_400)
        return (
            monDate.timeIntervalSince1970,
            tueDate.timeIntervalSince1970,
            nextMonDate.timeIntervalSince1970,
            weekKeyFmt.string(from: monDate)
        )
    }

    /// True if `bar.time` falls on New York Monday (for V1.9 green Monday candle tint).
    static func isNyMonday(epochSeconds: Double, periodSeconds: Double) -> Bool {
        let cal = nyCalendar
        let wd = cal.component(.weekday, from: Date(timeIntervalSince1970: epochSeconds))
        if wd == 2 { return true }
        // On 1D candles (UTC 00:00), NY is still Sunday 19:00/20:00 at open while 80% of the bar is NY Monday
        if periodSeconds >= 86_400 {
            let midWd = cal.component(.weekday, from: Date(timeIntervalSince1970: epochSeconds + periodSeconds * 0.5))
            return midWd == 2
        }
        return false
    }

    static func isNyWeekend(epochSeconds: Double) -> Bool {
        let wd = nyCalendar.component(.weekday, from: Date(timeIntervalSince1970: epochSeconds))
        return wd == 1 || wd == 7
    }

    static func compute(
        symbol: String,
        candles: [Candle],
        period: CandlePeriod,
        backendWeeks: [MondayLevelsPayload],
        backendCloudSignals: [CloudSignalItem],
        h4Candles: [Candle] = [],
        h1Candles: [Candle] = [],
        m15Candles: [Candle] = [],
        settings: CloudV19Settings = .default,
        cutoffTime: Double?
    ) -> SpikeCloudV19Snapshot {
        guard !candles.isEmpty else { return .empty }
        let last = candles[candles.count - 1]
        let effectiveCutoff = cutoffTime ?? (last.time + period.seconds)
        let h4LastT = h4Candles.last?.time ?? 0
        let h4FirstT = h4Candles.first?.time ?? 0
        let auxSig: String
        switch settings.planTimeframe {
        case .h1:
            auxSig = "h1:\(h1Candles.count):\(h1Candles.first?.time ?? 0):\(h1Candles.last?.time ?? 0)"
        case .m15:
            auxSig = "m15:\(m15Candles.count):\(m15Candles.first?.time ?? 0):\(m15Candles.last?.time ?? 0)"
        case .h4, .h12:
            auxSig = ""
        }
        let fp = "\(symbol)|\(period.rawValue)|\(candles.count)|\(candles[0].time)|\(last.time)|\(last.close)|\(backendWeeks.count)|\(backendCloudSignals.count)|\(h4Candles.count)|\(h4FirstT)|\(h4LastT)|\(auxSig)|\(settings.fingerprint)|\(effectiveCutoff)"

        let baseSym = PriceFormatter.shortSymbol(symbol).uppercased()
        let stopPct = max(0.001, ((baseSym == "BTC" || baseSym == "ETH") ? settings.btcEthStopPct : settings.otherStopPct) / 100.0)

        // 1. Merge authoritative backend NY Mondays + derive multi-year weeks from native 4H (6× finer than 1D) & chart candles
        let weeks = buildWeeks(
            candles: candles,
            period: period,
            h4Candles: h4Candles,
            backendWeeks: backendWeeks,
            cutoffTime: effectiveCutoff
        )

        // 2. Compute strictly causal EMA20/50 reference plans on selected signal timeframe (default 12H = 1:1 V1.9)
        let (plans, keyWindows) = buildPlans(
            symbol: symbol,
            candles: candles,
            period: period,
            h4Candles: h4Candles,
            h1Candles: h1Candles,
            m15Candles: m15Candles,
            planTimeframe: settings.planTimeframe,
            lock12HCloudDirection: settings.lock12HCloudDirection,
            weeks: weeks,
            backendSignals: backendCloudSignals,
            stopPct: stopPct,
            cutoffTime: effectiveCutoff
        )

        // 3. Compute current-timeframe Stoch(5,3,3) outside-boundary Fanshen markers (✓ / ×)
        let markers = buildFanshenMarkers(
            candles: candles,
            weeks: weeks,
            cutoffTime: effectiveCutoff,
            boundary: settings.markerBoundary
        )

        // 4. Compute 1:1 4H Main Trendline V1.3 full history + live line (strictly causal on confirmed 4H bars <= cutoffTime)
        let trendlines = compute4HTrendlines(
            chartCandles: candles,
            chartPeriod: period,
            nativeH4Candles: h4Candles,
            settings: settings,
            cutoffTime: cutoffTime
        )

        return SpikeCloudV19Snapshot(
            fingerprint: fp,
            weeks: weeks,
            mondayWicks: mondayWickTimes(weeks: weeks, candles: candles, period: period, backendWeeks: backendWeeks),
            plans: plans,
            markers: markers,
            keyCandleWindows: keyWindows,
            trendlines: trendlines
        )
    }

    // MARK: - NY Monday Weeks (Authoritative + Historical Chart Fallback)

    /// Resolve both wicks once per snapshot, outside the canvas redraw loop.
    static func mondayWickTimes(
        weeks: [V19WeekRange], candles: [Candle], period: CandlePeriod, backendWeeks: [MondayLevelsPayload]
    ) -> [String: MondayWickTimes] {
        guard let first = candles.first?.time, !weeks.isEmpty else { return [:] }
        let step = period.seconds
        var sources: [String: MondayLevelsPayload] = [:]
        for w in backendWeeks where w.isReady { sources[w.week] = w }
        var result: [String: MondayWickTimes] = [:]
        var index = 0
        for w in weeks {
            // A 5m source timestamp belongs to the containing chart bar, never the nearest one.
            func barOpen(_ ms: Double?) -> Double? {
                guard let ms, ms / 1000 >= w.startTime, ms / 1000 < w.readyTime else { return nil }
                return first + floor((ms / 1000 - first) / step) * step
            }
            let source = sources[w.weekKey]
            var times = MondayWickTimes(high: barOpen(source?.highMs), low: barOpen(source?.lowMs))
            // Use chart wicks for finer timeframes or missing source timestamps.
            // Keep the first exact match per side within the completed Monday.
            if step < CandlePeriod.m5.seconds || times.high == nil || times.low == nil {
                while index < candles.count && candles[index].time + step <= w.startTime { index += 1 }
                var high = step < CandlePeriod.m5.seconds ? nil : times.high
                var low = step < CandlePeriod.m5.seconds ? nil : times.low
                while index < candles.count && candles[index].time < w.readyTime {
                    let bar = candles[index]
                    if high == nil && bar.high == w.high { high = bar.time }
                    if low == nil && bar.low == w.low { low = bar.time }
                    index += 1
                    if high != nil && low != nil { break }
                }
                times.high = high ?? times.high
                times.low = low ?? times.low
            }
            result[w.weekKey] = times
        }
        return result
    }

    static func buildWeeks(
        candles: [Candle],
        period: CandlePeriod,
        h4Candles: [Candle],
        backendWeeks: [MondayLevelsPayload],
        cutoffTime: Double
    ) -> [V19WeekRange] {
        var byKey: [String: V19WeekRange] = [:]

        struct Accum {
            var start: Double
            var ready: Double
            var expires: Double
            var hi: Double
            var lo: Double
            var bars: Int
        }

        func deriveWeeks(from source: [Candle], barSeconds: Double, requireComplete: Bool) {
            var accums: [String: Accum] = [:]
            for c in source where c.time < cutoffTime {
                let probeTime = barSeconds >= 86_400 ? (c.time + barSeconds * 0.5) : c.time
                let b = nyMondayBounds(for: probeTime)
                let inMonday: Bool
                if barSeconds >= 86_400 {
                    inMonday = isNyMonday(epochSeconds: c.time, periodSeconds: barSeconds)
                } else {
                    inMonday = c.time >= b.start && c.time < b.ready
                }
                guard inMonday else { continue }
                if var cur = accums[b.key] {
                    cur.hi = max(cur.hi, c.high)
                    cur.lo = min(cur.lo, c.low)
                    cur.bars += 1
                    accums[b.key] = cur
                } else {
                    accums[b.key] = Accum(start: b.start, ready: b.ready, expires: b.expires, hi: c.high, lo: c.low, bars: 1)
                }
            }
            let minBars = requireComplete ? max(1, Int(round(86_400.0 / barSeconds * 0.75))) : 1
            for (k, a) in accums where a.ready <= cutoffTime && a.hi > a.lo && a.bars >= minBars {
                byKey[k] = V19WeekRange(
                    weekKey: k,
                    startTime: a.start,
                    readyTime: a.ready,
                    expiresTime: a.expires,
                    high: a.hi,
                    low: a.lo
                )
            }
        }

        // Layer 1 (coarsest): if chart is 1D/12H, populate long-range fallback first
        if period.seconds > step4H {
            deriveWeeks(from: candles, barSeconds: period.seconds, requireComplete: false)
        }
        // Layer 2 (native 4H multi-year): 6 bars per NY Monday -> exact DST-aware 4H Monday high/low across years
        if !h4Candles.isEmpty {
            deriveWeeks(from: h4Candles, barSeconds: step4H, requireComplete: true)
        }
        // Layer 3 (finer chart periods <= 4H): override covered weeks with finer chart precision (1H/15m/5m)
        if period.seconds <= step4H {
            deriveWeeks(from: candles, barSeconds: period.seconds, requireComplete: true)
        }

        // Layer 4 (authoritative backend 5m-precision NY Mondays): always win over chart approximations
        for w in backendWeeks where w.isReady {
            guard let hi = w.high, let lo = w.low, hi > lo else { continue }
            let readySec = w.endMs / 1000.0
            guard readySec <= cutoffTime else { continue }
            byKey[w.week] = V19WeekRange(
                weekKey: w.week,
                startTime: w.startMs / 1000.0,
                readyTime: readySec,
                expiresTime: w.expiresMs / 1000.0,
                high: hi,
                low: lo
            )
        }

        return byKey.values.sorted { $0.startTime < $1.startTime }
    }

    // MARK: - Cloud Signal Reference Plans (1:1 Port of spike_signal_cloud_v1_9.pine + Optional 15m/1H/4H Switch)

    /// Aggregates any source series with `barSeconds <= targetStep` into strictly confirmed UTC target bars.
    private static func aggregateBars(
        from source: [Candle],
        barSeconds: Double,
        targetStep: Double,
        cutoffTime: Double
    ) -> [Candle] {
        guard barSeconds <= targetStep + 1e-6, !source.isEmpty else { return [] }
        if abs(barSeconds - targetStep) < 1.0 {
            return source.filter { $0.time + targetStep <= cutoffTime + 1.0 }
        }
        var buckets: [Double: (o: Double, h: Double, l: Double, c: Double, v: Double, firstT: Double, lastT: Double, count: Int)] = [:]
        for bar in source where bar.time + barSeconds <= cutoffTime + 1.0 {
            let bucketStart = floor(bar.time / targetStep) * targetStep
            if var cur = buckets[bucketStart] {
                if bar.time < cur.firstT { cur.o = bar.open; cur.firstT = bar.time }
                if bar.time >= cur.lastT { cur.c = bar.close; cur.lastT = bar.time }
                cur.h = max(cur.h, bar.high)
                cur.l = min(cur.l, bar.low)
                cur.v += bar.volume
                cur.count += 1
                buckets[bucketStart] = cur
            } else {
                buckets[bucketStart] = (bar.open, bar.high, bar.low, bar.close, bar.volume, bar.time, bar.time, 1)
            }
        }
        let minExpected = max(1, Int(round(targetStep / barSeconds * 0.75)))
        return buckets
            .filter { $0.value.count >= minExpected && ($0.key + targetStep) <= cutoffTime + 1.0 }
            .sorted { $0.key < $1.key }
            .map { Candle(time: $0.key, open: $0.value.o, high: $0.value.h, low: $0.value.l, close: $0.value.c, volume: $0.value.v) }
    }

    /// Resolves the most complete native bar series for the chosen signal timeframe (`15m` / `1H` / `4H` / `12H`).
    private static func resolveEvalBars(
        targetTimeframe: CloudPlanTimeframe,
        candles: [Candle],
        period: CandlePeriod,
        h4Candles: [Candle],
        h1Candles: [Candle],
        m15Candles: [Candle],
        cutoffTime: Double
    ) -> [Candle] {
        let targetStep = targetTimeframe.seconds
        var byTime: [Double: Candle] = [:]

        switch targetTimeframe {
        case .h12:
            if !m15Candles.isEmpty {
                for bar in aggregateBars(from: m15Candles, barSeconds: 900.0, targetStep: targetStep, cutoffTime: cutoffTime) {
                    byTime[bar.time] = bar
                }
            }
            if !h1Candles.isEmpty {
                for bar in aggregateBars(from: h1Candles, barSeconds: 3_600.0, targetStep: targetStep, cutoffTime: cutoffTime) {
                    byTime[bar.time] = bar
                }
            }
            if !h4Candles.isEmpty {
                for bar in aggregateBars(from: h4Candles, barSeconds: step4H, targetStep: targetStep, cutoffTime: cutoffTime) {
                    byTime[bar.time] = bar
                }
            }
        case .h4:
            if !h4Candles.isEmpty {
                for bar in aggregateBars(from: h4Candles, barSeconds: step4H, targetStep: targetStep, cutoffTime: cutoffTime) {
                    byTime[bar.time] = bar
                }
            }
        case .h1:
            if !h1Candles.isEmpty {
                for bar in aggregateBars(from: h1Candles, barSeconds: 3_600.0, targetStep: targetStep, cutoffTime: cutoffTime) {
                    byTime[bar.time] = bar
                }
            }
        case .m15:
            if !m15Candles.isEmpty {
                for bar in aggregateBars(from: m15Candles, barSeconds: 900.0, targetStep: targetStep, cutoffTime: cutoffTime) {
                    byTime[bar.time] = bar
                }
            }
        }

        // Merge current chart candles whenever the chart period is equal to or finer than targetTimeframe
        if period.seconds <= targetStep + 1e-6 {
            for bar in aggregateBars(from: candles, barSeconds: period.seconds, targetStep: targetStep, cutoffTime: cutoffTime) {
                byTime[bar.time] = bar
            }
        }
        return byTime.values.sorted { $0.time < $1.time }
    }

    private static func buildPlans(
        symbol: String,
        candles: [Candle],
        period: CandlePeriod,
        h4Candles: [Candle],
        h1Candles: [Candle],
        m15Candles: [Candle],
        planTimeframe: CloudPlanTimeframe,
        lock12HCloudDirection: Bool,
        weeks: [V19WeekRange],
        backendSignals: [CloudSignalItem],
        stopPct: Double,
        cutoffTime: Double
    ) -> ([V19TradePlan], [V19KeyWindow]) {
        let evalBars = resolveEvalBars(
            targetTimeframe: planTimeframe,
            candles: candles,
            period: period,
            h4Candles: h4Candles,
            h1Candles: h1Candles,
            m15Candles: m15Candles,
            cutoffTime: cutoffTime
        )
        let evalStep = planTimeframe.seconds
        let use12HCloud = (planTimeframe == .h12 || lock12HCloudDirection)
        let split12HCloud = (use12HCloud && planTimeframe != .h12)
        let boxStep = use12HCloud ? step12H : evalStep

        let a20 = 2.0 / 21.0
        let a50 = 2.0 / 51.0

        // Higher-timeframe UTC 12H EMA20/50 state table (strictly closed 12H bars indexed by UTC 12H open time),
        // used when locking cloud direction & cloud-flip exits to 12H while confirming wick-reclaim early on 15m/1H/4H.
        struct Cloud12HState {
            let cur20: Double
            let cur50: Double
            let count: Int
        }
        var state12ByOpen: [Int64: Cloud12HState] = [:]
        if split12HCloud {
            let bars12H = resolveEvalBars(
                targetTimeframe: .h12,
                candles: candles,
                period: period,
                h4Candles: h4Candles,
                h1Candles: h1Candles,
                m15Candles: m15Candles,
                cutoffTime: cutoffTime
            )
            if !bars12H.isEmpty {
                state12ByOpen.reserveCapacity(bars12H.count)
                var e20 = bars12H[0].close
                var e50 = bars12H[0].close
                var cnt = 0
                var prevT: Double? = nil
                for bar12 in bars12H {
                    if let pt = prevT, abs((bar12.time - pt) - step12H) > 1.0 {
                        e20 = bar12.close
                        e50 = bar12.close
                        cnt = 0
                    }
                    e20 += (bar12.close - e20) * a20
                    e50 += (bar12.close - e50) * a50
                    cnt += 1
                    state12ByOpen[Int64(bar12.time)] = Cloud12HState(cur20: e20, cur50: e50, count: cnt)
                    prevT = bar12.time
                }
            }
        }

        // Precompute exact prevEMA20 / prevEMA50 for every eval bar (used by native 12H and pure lower-TF mode).
        var prev20Arr = Array(repeating: Double.nan, count: evalBars.count)
        var prev50Arr = Array(repeating: Double.nan, count: evalBars.count)
        var cur20Arr = Array(repeating: Double.nan, count: evalBars.count)
        var cur50Arr = Array(repeating: Double.nan, count: evalBars.count)
        var countArr = Array(repeating: 0, count: evalBars.count)
        var closeByKeyTime: [Int64: Double] = [:]
        closeByKeyTime.reserveCapacity(evalBars.count)
        if !evalBars.isEmpty {
            var e20 = evalBars[0].close
            var e50 = evalBars[0].close
            var cnt = 0
            var prevT: Double? = nil
            for i in 0..<evalBars.count {
                let bar = evalBars[i]
                closeByKeyTime[Int64(bar.time)] = bar.close
                if let pt = prevT, abs((bar.time - pt) - evalStep) > 1.0 {
                    e20 = bar.close
                    e50 = bar.close
                    cnt = 0
                }
                prev20Arr[i] = e20
                prev50Arr[i] = e50
                e20 += (bar.close - e20) * a20
                e50 += (bar.close - e50) * a50
                cnt += 1
                cur20Arr[i] = e20
                cur50Arr[i] = e50
                countArr[i] = cnt
                prevT = bar.time
            }
        }

        // Exact 1:1 port of Pine `method advance(Plan p, float prev20, float prev50)`:
        // Continues advancing peakR (lowerR) across ALL subsequent eval bars until stop-out or intrabar cloud-flip
        // — NEVER truncated by the horizontal box width `drawEnd`!
        func simulatePlanExcursion(
            confirmedAt: Double,
            side: Int,
            entry: Double,
            stop: Double,
            risk: Double
        ) -> (peakR: Double, endedAt: Double?, exitBarEnd: Double?, ended: Bool) {
            guard !evalBars.isEmpty else {
                // Fallback when eval bars haven't loaded yet: walk chart candles without 12-bar cap
                var peak = 0.0
                var endT: Double? = nil
                var exitEndT: Double? = nil
                let s = Double(side)
                for c in candles where c.time >= confirmedAt && c.time < cutoffTime {
                    let adv = side == 1 ? c.low : c.high
                    let fav = side == 1 ? c.high : c.low
                    let openR = (c.open - entry) * s / risk
                    let openStop = (c.open - stop) * s <= 0
                    if openStop || (adv - stop) * s <= 0 {
                        peak = max(peak, openR)
                        endT = c.time
                        exitEndT = openStop ? c.time : (c.time + period.seconds)
                        break
                    }
                    peak = max(peak, (fav - entry) * s / risk)
                }
                return (peak, endT, exitEndT, endT != nil)
            }

            var peak = 0.0
            var endT: Double? = nil
            var exitEndT: Double? = nil
            var through = confirmedAt
            let s = Double(side)

            // Binary-search first eval bar with bar.time >= confirmedAt
            var lo = 0
            var hi = evalBars.count
            while lo < hi {
                let mid = (lo + hi) >> 1
                if evalBars[mid].time < confirmedAt - 1.0 {
                    lo = mid + 1
                } else {
                    hi = mid
                }
            }

            for i in lo..<evalBars.count {
                let bar = evalBars[i]
                guard bar.time < cutoffTime else { break }
                // Exact Pine gap guard (L513): if bar.time != p.through -> data gap terminates tracking
                if abs(bar.time - through) > 1.0 {
                    endT = through
                    exitEndT = through
                    break
                }
                let p20: Double
                let p50: Double
                if split12HCloud {
                    let prev12Key = Int64(floor(bar.time / step12H) * step12H - step12H)
                    guard let prev12 = state12ByOpen[prev12Key] else {
                        endT = through
                        exitEndT = through
                        break
                    }
                    p20 = prev12.cur20
                    p50 = prev12.cur50
                } else {
                    p20 = prev20Arr[i]
                    p50 = prev50Arr[i]
                }
                let crossPrice = ((1.0 - a50) * p50 - (1.0 - a20) * p20) / (a20 - a50)
                let eps = 2.220446049250313e-16 * max(1.0, max(abs(p20), abs(p50))) * 8.0 / (a20 - a50)

                let adverse = side == 1 ? bar.low : bar.high
                let favorable = side == 1 ? bar.high : bar.low
                let openStop = (bar.open - stop) * s <= 0
                let openFlip = (bar.open - crossPrice) * s < -eps
                let hitStop = (adverse - stop) * s <= 0
                let hitFlip = (adverse - crossPrice) * s < -eps
                let openR = (bar.open - entry) * s / risk

                if openStop || openFlip || hitStop || hitFlip {
                    // Exact Pine L199-202: lowerR preserves confirmed lower bound (openR); exitBarEnd = bar.time if atOpen else bar.time + evalStep
                    let atOpen = openStop || openFlip
                    peak = max(peak, openR)
                    endT = bar.time
                    exitEndT = atOpen ? bar.time : (bar.time + evalStep)
                    break
                } else {
                    peak = max(peak, (favorable - entry) * s / risk)
                    through = bar.time + evalStep
                }
            }

            // Also incorporate any in-progress (not-yet-closed) eval bar from live chart candles after `through`
            if endT == nil, through < cutoffTime {
                let last20: Double
                let last50: Double
                if split12HCloud {
                    let livePrev12Key = Int64(floor(through / step12H) * step12H - step12H)
                    last20 = state12ByOpen[livePrev12Key]?.cur20 ?? .nan
                    last50 = state12ByOpen[livePrev12Key]?.cur50 ?? .nan
                } else {
                    last20 = cur20Arr.last ?? .nan
                    last50 = cur50Arr.last ?? .nan
                }
                let hasCloud = last20.isFinite && last50.isFinite
                let crossPrice = hasCloud ? ((1.0 - a50) * last50 - (1.0 - a20) * last20) / (a20 - a50) : .nan
                let eps = hasCloud ? 2.220446049250313e-16 * max(1.0, max(abs(last20), abs(last50))) * 8.0 / (a20 - a50) : 0
                let liveEnd = through + evalStep
                var liveOpen: Double? = nil
                var liveHigh = -Double.infinity
                var liveLow = Double.infinity
                for c in candles where c.time >= through && c.time < min(liveEnd, cutoffTime) {
                    if liveOpen == nil { liveOpen = c.open }
                    liveHigh = max(liveHigh, c.high)
                    liveLow = min(liveLow, c.low)
                }
                if let loOpen = liveOpen, liveHigh.isFinite, liveLow.isFinite {
                    let adverse = side == 1 ? liveLow : liveHigh
                    let favorable = side == 1 ? liveHigh : liveLow
                    let openStop = (loOpen - stop) * s <= 0
                    let openFlip = hasCloud && (loOpen - crossPrice) * s < -eps
                    let hitStop = (adverse - stop) * s <= 0
                    let hitFlip = hasCloud && (adverse - crossPrice) * s < -eps
                    let openR = (loOpen - entry) * s / risk
                    if openStop || openFlip || hitStop || hitFlip {
                        let atOpen = openStop || openFlip
                        peak = max(peak, openR)
                        endT = through
                        exitEndT = atOpen ? through : min(liveEnd, cutoffTime)
                    } else {
                        peak = max(peak, (favorable - entry) * s / risk)
                    }
                }
            }

            return (peak, endT, exitEndT, endT != nil)
        }

        struct RawPlan {
            var id: String
            var keyAt: Double
            var confirmedAt: Double
            var side: Int
            var entry: Double
            var confirmClose: Double?
            var stop: Double
            var target: Double
            var risk: Double
            var rr: Double
            var peakR: Double
            var drawEnd: Double
            var endedAt: Double?
            var exitBarEnd: Double?
            var ended: Bool
        }

        var rawByConfirmed: [Int64: RawPlan] = [:]
        var keyWindows: [V19KeyWindow] = []
        let modeTag = split12HCloud ? "12h-\(planTimeframe.rawValue)" : planTimeframe.rawValue

        // A. Causal bar-by-bar simulation on selected planTimeframe (strict weekly first signal)
        if !evalBars.isEmpty && !weeks.isEmpty {
            var usedWeekKey: String? = nil
            var weekIdx = 0

            for i in 0..<evalBars.count {
                let bar = evalBars[i]
                let barClose = bar.time + evalStep
                let e20: Double
                let e50: Double
                let cloudReady: Bool
                if split12HCloud {
                    let prev12Key = Int64(floor(bar.time / step12H) * step12H - step12H)
                    if let prev12 = state12ByOpen[prev12Key], prev12.count + 1 >= 50 {
                        e20 = prev12.cur20 + (bar.close - prev12.cur20) * a20
                        e50 = prev12.cur50 + (bar.close - prev12.cur50) * a50
                        cloudReady = true
                    } else {
                        e20 = .nan
                        e50 = .nan
                        cloudReady = false
                    }
                } else {
                    e20 = cur20Arr[i]
                    e50 = cur50Arr[i]
                    cloudReady = countArr[i] >= 50
                }

                while weekIdx + 1 < weeks.count && weeks[weekIdx + 1].readyTime <= bar.time {
                    weekIdx += 1
                }
                let w = weeks[weekIdx]
                let inWeek = bar.time >= w.readyTime && barClose <= w.expiresTime + 1.0
                if cloudReady && inWeek && usedWeekKey != w.weekKey {
                    let upper = w.upper1618
                    let lower = w.lower1618
                    let side: Int
                    if e20 > e50 && bar.low < lower && lower < bar.close && bar.close < upper {
                        side = 1
                    } else if e20 < e50 && lower < bar.close && bar.close < upper && upper < bar.high {
                        side = -1
                    } else {
                        side = 0
                    }
                    if side != 0 {
                        let entry = side == 1 ? lower : upper
                        let stop = entry * (1.0 - Double(side) * stopPct)
                        let target = side == 1 ? upper : lower
                        let risk = (entry - stop) * Double(side)
                        if risk > 0 && (target - entry) * Double(side) > 0 {
                            usedWeekKey = w.weekKey
                            let rr = (target - entry) * Double(side) / risk
                            let sim = simulatePlanExcursion(
                                confirmedAt: barClose,
                                side: side,
                                entry: entry,
                                stop: stop,
                                risk: risk
                            )
                            let key = Int64(barClose)
                            rawByConfirmed[key] = RawPlan(
                                id: "v19-\(modeTag)-\(key)-\(side)",
                                keyAt: bar.time,
                                confirmedAt: barClose,
                                side: side,
                                entry: entry,
                                confirmClose: bar.close,
                                stop: stop,
                                target: target,
                                risk: risk,
                                rr: rr,
                                peakR: sim.peakR,
                                drawEnd: barClose + 12.0 * boxStep,
                                endedAt: sim.endedAt,
                                exitBarEnd: sim.exitBarEnd,
                                ended: sim.ended
                            )
                            keyWindows.append(V19KeyWindow(start: bar.time, end: barClose))
                        }
                    }
                }
            }
        }

        // B. Merge authoritative backend 12H cloud signals ONLY when running on default 12H timeframe
        if planTimeframe == .h12 {
            let symNorm = symbol.uppercased()
            for sig in backendSignals where sig.symbol.uppercased() == symNorm {
                let confSec = sig.confirmedMs / 1000.0
                let keySec = sig.signalOpenMs / 1000.0
                guard confSec <= cutoffTime,
                      let entry = sig.entry, entry > 0,
                      let target = sig.target, target > 0 else { continue }
                let stop = sig.stop ?? (entry * (1.0 - Double(sig.side) * stopPct))
                let risk = abs(entry - stop)
                guard risk > 0 else { continue }
                let rr = sig.plannedRr ?? (abs(target - entry) / risk)

                let sim = simulatePlanExcursion(
                    confirmedAt: confSec,
                    side: sig.side,
                    entry: entry,
                    stop: stop,
                    risk: risk
                )
                let k = Int64(confSec)
                let resolvedClose = sig.confirmationClose
                    ?? rawByConfirmed[k]?.confirmClose
                    ?? closeByKeyTime[Int64(keySec)]
                rawByConfirmed[k] = RawPlan(
                    id: "v19-api-\(sig.id)",
                    keyAt: keySec,
                    confirmedAt: confSec,
                    side: sig.side,
                    entry: entry,
                    confirmClose: resolvedClose,
                    stop: stop,
                    target: target,
                    risk: risk,
                    rr: rr,
                    peakR: sim.peakR,
                    drawEnd: confSec + 12.0 * evalStep,
                    endedAt: sim.endedAt,
                    exitBarEnd: sim.exitBarEnd,
                    ended: sim.ended
                )
                keyWindows.append(V19KeyWindow(start: keySec, end: confSec))
            }
        }

        // C. Chronological finalize: exact Pine L538-540 prior.drawEnd clipping & L786 finish calculation
        var ordered = rawByConfirmed.values
            .filter { $0.confirmedAt <= cutoffTime }
            .sorted { $0.confirmedAt < $1.confirmedAt }

        for i in ordered.indices {
            if i + 1 < ordered.count {
                ordered[i].drawEnd = min(ordered[i].drawEnd, ordered[i + 1].confirmedAt)
            }
        }

        let sortedPlans: [V19TradePlan] = ordered.map { rp in
            let finish = rp.endedAt.map { min(rp.drawEnd, $0) } ?? rp.drawEnd
            let clippedEnd = min(finish, cutoffTime)
            let inclusiveFinish: Double
            if let endedAt = rp.endedAt {
                let exitEnd = max(endedAt, rp.exitBarEnd ?? endedAt, rp.confirmedAt + evalStep)
                inclusiveFinish = min(rp.drawEnd, exitEnd)
            } else {
                inclusiveFinish = rp.drawEnd
            }
            let clippedInclusive = min(inclusiveFinish, cutoffTime)
            return V19TradePlan(
                id: rp.id,
                keyBarTime: rp.keyAt,
                confirmedTime: rp.confirmedAt,
                side: rp.side,
                entry: rp.entry,
                confirmClose: rp.confirmClose,
                stop: rp.stop,
                target: rp.target,
                risk: rp.risk,
                plannedRR: rp.rr,
                peakR: rp.peakR,
                drawEndTime: clippedEnd,
                inclusiveDrawEndTime: clippedInclusive,
                ended: rp.ended
            )
        }

        return (sortedPlans, keyWindows)
    }

    // MARK: - Current-Timeframe Stoch(5,3,3) Outside-1.618 Fanshen Markers (✓ / ×)

    private static func buildFanshenMarkers(
        candles: [Candle],
        weeks: [V19WeekRange],
        cutoffTime: Double,
        boundary: V19MarkerBoundary = .mondayBounds
    ) -> [V19FanshenMarker] {
        let n = candles.count
        guard n >= 12, !weeks.isEmpty else { return [] }

        // 1. Raw Stoch(close, high, low, 5)
        var rawK = Array(repeating: Double.nan, count: n)
        for i in 4..<n {
            var hi = -Double.infinity
            var lo = Double.infinity
            for j in (i - 4)...i {
                hi = max(hi, candles[j].high)
                lo = min(lo, candles[j].low)
            }
            let span = hi - lo
            rawK[i] = span > 1e-12 ? (candles[i].close - lo) / span * 100.0 : 50.0
        }

        // 2. K = SMA(rawK, 3), D = SMA(K, 3)
        var kArr = Array(repeating: Double.nan, count: n)
        for i in 6..<n {
            let a = rawK[i - 2], b = rawK[i - 1], c = rawK[i]
            if a.isFinite && b.isFinite && c.isFinite {
                kArr[i] = (a + b + c) / 3.0
            }
        }
        var dArr = Array(repeating: Double.nan, count: n)
        for i in 8..<n {
            let a = kArr[i - 2], b = kArr[i - 1], c = kArr[i]
            if a.isFinite && b.isFinite && c.isFinite {
                dArr[i] = (a + b + c) / 3.0
            }
        }

        // 3. Gate by completed NY Monday 1.618 + hide NY weekends (exact V1.9 defaults)
        var out: [V19FanshenMarker] = []
        var weekIdx = 0
        for i in 9..<n {
            let bar = candles[i]
            guard bar.time < cutoffTime else { break }
            guard !isNyWeekend(epochSeconds: bar.time) else { continue }

            let kNow = kArr[i], dNow = dArr[i]
            let kPrev = kArr[i - 1], dPrev = dArr[i - 1]
            guard kNow.isFinite, dNow.isFinite, kPrev.isFinite, dPrev.isFinite else { continue }

            let crossUp = kNow > dNow && kPrev <= dPrev
            let crossDown = kNow < dNow && kPrev >= dPrev
            let longSig = crossUp && kNow < 20 && dNow < 20
            let shortSig = crossDown && kNow > 80 && dNow > 80
            guard longSig || shortSig else { continue }

            while weekIdx + 1 < weeks.count && weeks[weekIdx + 1].readyTime <= bar.time {
                weekIdx += 1
            }
            let w = weeks[weekIdx]
            guard bar.time >= w.readyTime && bar.time < w.expiresTime else { continue }

            let loBound = (boundary == .mondayBounds) ? w.low : w.lower1618
            let hiBound = (boundary == .mondayBounds) ? w.high : w.upper1618
            if longSig && bar.low < loBound {
                out.append(V19FanshenMarker(id: "fs-l-\(Int64(bar.time))", time: bar.time, price: bar.low, bullish: true))
            } else if shortSig && bar.high > hiBound {
                out.append(V19FanshenMarker(id: "fs-s-\(Int64(bar.time))", time: bar.time, price: bar.high, bullish: false))
            }
        }
        return out
    }

    // MARK: - 1:1 4H Main Trendline V1.3 Engine (Direct Port of `spike_signal_cloud_v1_9.pine` L228-L438 & L723-L740)

    private static let step4H: Double = 14_400.0

    /// Merges dedicated native 4H history with current chart candles (or aggregates 4H when native 4H hasn't arrived yet).
    private static func resolveConfirmed4HBars(
        chartCandles: [Candle],
        chartPeriod: CandlePeriod,
        nativeH4Candles: [Candle],
        cutoffTime: Double?
    ) -> [Candle] {
        let nowLimit: Double
        if let cutoffTime {
            nowLimit = cutoffTime + 1.0
        } else {
            // Only confirmed (closed) 4H bars participate, matching Pine `barstate.isconfirmed`
            nowLimit = Date().timeIntervalSince1970
        }

        var merged: [Double: Candle] = [:]
        for c in nativeH4Candles where c.time + step4H <= nowLimit {
            merged[c.time] = c
        }

        if chartPeriod == .h4 {
            for c in chartCandles where c.time + step4H <= nowLimit {
                merged[c.time] = c
            }
        } else if chartPeriod.seconds < step4H {
            // Aggregate chart bars into 4H buckets to bridge any gap before/after native 4H fetch
            var buckets: [Double: (o: Double, h: Double, l: Double, c: Double, v: Double, firstT: Double, lastT: Double, count: Int)] = [:]
            for bar in chartCandles where bar.time + chartPeriod.seconds <= nowLimit {
                let bucketStart = floor(bar.time / step4H) * step4H
                if merged[bucketStart] != nil { continue }
                if var cur = buckets[bucketStart] {
                    if bar.time < cur.firstT { cur.o = bar.open; cur.firstT = bar.time }
                    if bar.time >= cur.lastT { cur.c = bar.close; cur.lastT = bar.time }
                    cur.h = max(cur.h, bar.high)
                    cur.l = min(cur.l, bar.low)
                    cur.v += bar.volume
                    cur.count += 1
                    buckets[bucketStart] = cur
                } else {
                    buckets[bucketStart] = (bar.open, bar.high, bar.low, bar.close, bar.volume, bar.time, bar.time, 1)
                }
            }
            let minExpected = max(1, Int(round(step4H / chartPeriod.seconds * 0.75)))
            for (k, v) in buckets where v.count >= minExpected && (k + step4H) <= nowLimit {
                merged[k] = Candle(time: k, open: v.o, high: v.h, low: v.l, close: v.c, volume: v.v)
            }
        }

        return merged.values.sorted { $0.time < $1.time }
    }

    /// Runs the exact V1.3 4H descending resistance (and optional ascending support) trendline engine across ALL confirmed 4H bars,
    /// returning EVERY historical (faded) and active (bright) trendline in chronological order without truncation.
    static func compute4HTrendlines(
        chartCandles: [Candle],
        chartPeriod: CandlePeriod,
        nativeH4Candles: [Candle],
        settings: CloudV19Settings = .default,
        cutoffTime: Double?
    ) -> [V19TrendlineRec] {
        let bars = resolveConfirmed4HBars(
            chartCandles: chartCandles,
            chartPeriod: chartPeriod,
            nativeH4Candles: nativeH4Candles,
            cutoffTime: cutoffTime
        )
        let minRequired = max(30, settings.tlMinSpan + settings.tlSwing * 2)
        guard bars.count >= minRequired else { return [] }

        var result = track4HStream(bars: bars, sign: 1.0, isSupport: false, settings: settings, cutoffTime: cutoffTime)
        if settings.tlShowSupport {
            result.append(contentsOf: track4HStream(bars: bars, sign: -1.0, isSupport: true, settings: settings, cutoffTime: cutoffTime))
        }
        return result
    }

    private static func track4HStream(
        bars: [Candle],
        sign: Double,
        isSupport: Bool,
        settings: CloudV19Settings,
        cutoffTime: Double?
    ) -> [V19TrendlineRec] {
        let tlWindow = 360
        let tlTail = 24
        let tlGuide = settings.tlLeftGuide ? 72 : 0
        let swing = max(1, min(12, settings.tlSwing))
        let minSpan = max(12, min(240, settings.tlMinSpan))
        let gap = max(4, min(60, settings.tlGap))
        let nearAtr = max(0.05, min(2.0, settings.tlNearAtr))
        let maxGap = max(1.0, min(30.0, settings.tlMaxGap))
        let atrLen = 14

        let n = bars.count

        // 1. Exact Wilder RMA ATR(14) matching TradingView `ta.atr(14)`
        var atrArr = Array<Double?>(repeating: nil, count: n)
        var trArr = Array<Double>(repeating: 0, count: n)
        for i in 0..<n {
            let b = bars[i]
            if i == 0 {
                trArr[i] = b.high - b.low
            } else {
                let pc = bars[i - 1].close
                trArr[i] = max(b.high - b.low, max(abs(b.high - pc), abs(b.low - pc)))
            }
        }
        if n >= atrLen {
            var rma = trArr[0..<atrLen].reduce(0, +) / Double(atrLen)
            atrArr[atrLen - 1] = rma
            for i in atrLen..<n {
                rma = (rma * Double(atrLen - 1) + trArr[i]) / Double(atrLen)
                atrArr[i] = rma
            }
        }

        // Signed bar arrays for unified upper-envelope geometry
        var wickArr = Array<Double>(repeating: 0, count: n)
        var bodyArr = Array<Double>(repeating: 0, count: n)
        var closeArr = Array<Double>(repeating: 0, count: n)
        for i in 0..<n {
            let b = bars[i]
            if sign > 0 {
                wickArr[i] = b.high
                bodyArr[i] = max(b.open, b.close)
                closeArr[i] = b.close
            } else {
                wickArr[i] = -b.low
                bodyArr[i] = -min(b.open, b.close)
                closeArr[i] = -b.close
            }
        }

        struct TLPivot {
            let x: Int
            let t: Double
            let y: Double
            let vol: Double
        }

        struct TLCandidate {
            let a: TLPivot
            let b: TLPivot
            var touches: Int
            var fit: Double = 0.0

            func level(at x: Int) -> Double {
                b.y + (b.y - a.y) * Double(x - b.x) / Double(b.x - a.x)
            }

            func outranks(_ other: TLCandidate?) -> Bool {
                guard let other else { return true }
                return touches > other.touches || (touches == other.touches && fit < other.fit)
            }
        }

        func checkClean(_ cand: inout TLCandidate, upTo x: Int) -> Bool {
            var gapSum = 0.0
            var gapN = 0
            for xi in cand.a.x...x {
                guard let a = atrArr[xi] else { return false }
                let limit = cand.level(at: xi)
                let w = wickArr[xi]
                let bd = bodyArr[xi]
                if w > limit + 0.30 * a || bd > limit + 0.10 * a {
                    return false
                }
                if a > 0 {
                    gapSum += max(limit - w, 0.0) / a
                    gapN += 1
                }
            }
            cand.fit = gapN > 0 ? gapSum / Double(gapN) : 0.0
            return cand.fit <= maxGap
        }

        func pickCandidate(pivots: [TLPivot], b: TLPivot, closing: Double, x: Int) -> TLCandidate? {
            var best: TLCandidate? = nil
            let minSpanEff = max(minSpan, 2 * gap)
            guard pivots.count >= 2 else { return nil }
            for idx in 0..<(pivots.count - 1) {
                let a = pivots[idx]
                if b.x - a.x >= minSpanEff && a.y - b.y >= 2.0 * b.vol {
                    var test = TLCandidate(a: a, b: b, touches: 2)
                    var lastTouch = a.x
                    for j in (idx + 1)..<pivots.count {
                        let mid = pivots[j]
                        if mid.x > b.x - gap { break }
                        if mid.x - lastTouch >= gap && abs(mid.y - test.level(at: mid.x)) <= nearAtr * mid.vol {
                            test.touches += 1
                            lastTouch = mid.x
                        }
                    }
                    if test.touches >= 3 && closing <= test.level(at: x) {
                        if checkClean(&test, upTo: x) && test.outranks(best) {
                            best = test
                        }
                    }
                }
            }
            return best
        }

        struct MutableRec {
            let seq: Int
            let startTime: Double
            let aTime: Double
            let aPrice: Double
            let bTime: Double
            let bPrice: Double
            let bornTime: Double
            var endedTime: Double?
            var cutTime: Double?
            var extended: Bool
        }

        var pivots: [TLPivot] = []
        var pending: TLCandidate? = nil
        var due: Int? = nil
        var current: TLCandidate? = nil
        var ended: Int? = nil
        var beyond = 0
        var seq = 0
        var recs: [MutableRec] = []

        for x in 0..<n {
            guard let atrNow = atrArr[x] else { continue }
            let closing = closeArr[x]
            let barTime = bars[x].time

            if let cur = current, ended == nil {
                let value = cur.level(at: x)
                beyond = (closing > value + 0.15 * atrNow) ? (beyond + 1) : 0
                let broken = beyond >= 2
                if broken || x - cur.a.x >= tlWindow {
                    ended = x
                    beyond = 0
                    pending = nil
                    due = nil
                    if !recs.isEmpty {
                        recs[recs.count - 1].endedTime = barTime
                        recs[recs.count - 1].extended = broken
                    }
                }
            }

            if let endX = ended, x == endX + tlWindow {
                if !recs.isEmpty {
                    recs[recs.count - 1].extended = false
                }
            }

            // Pivot confirmation at `c = x - swing` matching `ta.pivothigh(high, swing, swing)` / `-ta.pivotlow(low, swing, swing)`
            if x >= 2 * swing {
                let c = x - swing
                let centerVal = wickArr[c]
                var isPivot = true
                for k in (c - swing)..<c {
                    if wickArr[k] > centerVal { isPivot = false; break }
                }
                if isPivot {
                    for k in (c + 1)...(c + swing) {
                        if wickArr[k] >= centerVal { isPivot = false; break }
                    }
                }
                if isPivot, let pivotAtr = atrArr[c] {
                    let b = TLPivot(x: c, t: bars[c].time, y: centerVal, vol: pivotAtr)
                    while let first = pivots.first, x - first.x > tlWindow {
                        pivots.removeFirst()
                    }
                    let active = (current != nil && ended == nil)
                    let search: Bool
                    if let cur = current, active {
                        search = cur.level(at: x) - closing > 3.0 * atrNow
                    } else if let endX = ended {
                        search = b.x - endX >= gap
                    } else {
                        search = true
                    }
                    if search && pivots.count >= 2 {
                        if let test = pickCandidate(pivots: pivots, b: b, closing: closing, x: x) {
                            let distinct: Bool
                            if let cur = current, active {
                                distinct = (test.a.x > cur.b.x && test.level(at: x) < cur.level(at: x))
                            } else {
                                distinct = true
                            }
                            if distinct && test.outranks(pending) {
                                if pending == nil {
                                    due = x + 2 * swing
                                }
                                pending = test
                            }
                        }
                    }
                    pivots.append(b)
                }
            }

            if var pend = pending, let d = due, x >= d {
                let active = (current != nil && ended == nil)
                let stillRelevant: Bool
                if let cur = current, active {
                    stillRelevant = (cur.level(at: x) - closing > 3.0 * atrNow && pend.level(at: x) < cur.level(at: x))
                } else {
                    stillRelevant = true
                }
                if stillRelevant && x - pend.a.x <= tlWindow && closing <= pend.level(at: x) && checkClean(&pend, upTo: x) {
                    if !recs.isEmpty {
                        recs[recs.count - 1].cutTime = barTime
                        recs[recs.count - 1].extended = false
                    }
                    current = pend
                    let startIdx = max(0, pend.a.x - tlGuide)
                    let startAt = pend.a.t - Double(pend.a.x - startIdx) * step4H
                    seq += 1
                    ended = nil
                    beyond = 0
                    recs.append(MutableRec(
                        seq: seq,
                        startTime: startAt,
                        aTime: pend.a.t,
                        aPrice: sign * pend.a.y,
                        bTime: pend.b.t,
                        bPrice: sign * pend.b.y,
                        bornTime: barTime,
                        endedTime: nil,
                        cutTime: nil,
                        extended: false
                    ))
                }
                pending = nil
                due = nil
            }
        }

        // Convert to immutable display records matching `drawTrendSet` (L723-L740)
        return recs.enumerated().map { idx, r in
            let latest = (idx == recs.count - 1)
            let isLive = latest && (r.endedTime == nil || r.extended)
            var finish: Double
            if let et = r.endedTime {
                finish = et + Double(tlTail) * step4H
            } else if latest || r.cutTime == nil {
                finish = r.bTime
            } else {
                finish = r.cutTime!
            }
            if let cutoffTime {
                finish = min(finish, cutoffTime)
            }
            return V19TrendlineRec(
                seq: r.seq,
                startTime: r.startTime,
                aTime: r.aTime,
                aPrice: r.aPrice,
                bTime: r.bTime,
                bPrice: r.bPrice,
                bornTime: r.bornTime,
                endTime: max(r.startTime + step4H, finish),
                isLive: isLive,
                isSupport: isSupport
            )
        }
    }
}

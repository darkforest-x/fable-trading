import SwiftUI

struct ChartLineItem: Equatable, Identifiable {
    let id: String
    let title: String
    let price: Double
    let color: Color
    var endPrice: Double? = nil
    var startTime: Double? = nil
    var endTime: Double? = nil
    var lineWidth: CGFloat = 1.2
    var dashed: Bool = false
    var dashPattern: [CGFloat]? = nil
    var showLabel: Bool = true
    var fitsScale: Bool = false
    var axisPriceColor: Color? = nil
}

struct MonthZoneSpan: Equatable, Identifiable {
    let month: String
    let startTime: Double
    let readyTime: Double
    var id: String { month }
}

struct IndicatorMASeries: Equatable {
    let kind: String // "sma" | "ema"
    let period: Int
    let label: String
    let color: Color
    /// Aligned 1:1 with candles array; nil means gap/insufficient warmup.
    let values: [Double?]
}

struct CloudBandSegment: Equatable {
    struct Point: Equatable {
        let time: Double
        let ema20: Double
        let ema50: Double
    }
    let bullish: Bool
    let points: [Point]
}

struct ComputedIndicators: Equatable {
    let fingerprint: String
    let averages: [IndicatorMASeries]
    let cloudSegments: [CloudBandSegment]

    static let empty = ComputedIndicators(fingerprint: "", averages: [], cloudSegments: [])

    static func compute(
        candles: [Candle],
        period: CandlePeriod,
        needMA: Bool,
        needCloud: Bool,
        maSettings: DualMASettings = .default
    ) -> ComputedIndicators {
        guard !candles.isEmpty, (needMA || needCloud) else { return .empty }
        let last = candles.last!
        let fp = "\(candles.count)|\(period.rawValue)|\(candles.first!.time)|\(last.time)|\(last.close)|\(needMA)|\(needCloud)|\(maSettings.fingerprint)"

        var maList: [IndicatorMASeries] = []
        if needMA {
            let p1 = max(2, min(500, maSettings.shortPeriod))
            let p2 = max(2, min(500, maSettings.midPeriod))
            let p3 = max(2, min(500, maSettings.longPeriod))
            let specs: [(kind: String, period: Int, label: String, color: Color)] = [
                ("sma", p1, "SMA\(p1)", Color(hex: maSettings.shortHex, opacity: 0.78)),
                ("ema", p1, "EMA\(p1)", Color(hex: maSettings.shortHex, opacity: 0.50)),
                ("sma", p2, "SMA\(p2)", Color(hex: maSettings.midHex, opacity: 0.75)),
                ("ema", p2, "EMA\(p2)", Color(hex: maSettings.midHex, opacity: 0.48)),
                ("sma", p3, "SMA\(p3)", Color(hex: maSettings.longHex, opacity: 0.68)),
                ("ema", p3, "EMA\(p3)", Color(hex: maSettings.longHex, opacity: 0.42)),
            ]
            for spec in specs {
                let series = spec.kind == "sma"
                    ? computeSMA(candles: candles, period: spec.period, step: period.seconds)
                    : computeEMA(candles: candles, period: spec.period, step: period.seconds)
                maList.append(IndicatorMASeries(kind: spec.kind, period: spec.period, label: spec.label, color: spec.color, values: series))
            }
        }

        var cloud: [CloudBandSegment] = []
        if needCloud {
            let e20 = maList.first(where: { $0.kind == "ema" && $0.period == 20 })?.values
                ?? computeEMA(candles: candles, period: 20, step: period.seconds)
            let e50 = computeEMA(candles: candles, period: 50, step: period.seconds)
            cloud = buildCloudSegments(candles: candles, ema20: e20, ema50: e50, step: period.seconds)
        }

        return ComputedIndicators(fingerprint: fp, averages: maList, cloudSegments: cloud)
    }

    static func computeSMA(candles: [Candle], period: Int, step: Double) -> [Double?] {
        guard period > 0 else { return Array(repeating: nil, count: candles.count) }
        var out = Array<Double?>(repeating: nil, count: candles.count)
        var runStart = 0
        var sum = 0.0
        for i in candles.indices {
            if i > 0, abs((candles[i].time - candles[i - 1].time) - step) > 1e-3 {
                runStart = i
                sum = 0
            }
            sum += candles[i].close
            let runLen = i - runStart + 1
            if runLen > period {
                sum -= candles[i - period].close
            }
            if runLen >= period {
                out[i] = sum / Double(period)
            }
        }
        return out
    }

    static func computeEMA(candles: [Candle], period: Int, step: Double) -> [Double?] {
        guard period > 0 else { return Array(repeating: nil, count: candles.count) }
        let k = 2.0 / Double(period + 1)
        var out = Array<Double?>(repeating: nil, count: candles.count)
        var current: Double?
        var prevTime: Double?
        for i in candles.indices {
            let c = candles[i]
            if let pt = prevTime, abs((c.time - pt) - step) > 1e-3 {
                current = nil
            }
            if let cur = current {
                current = cur + (c.close - cur) * k
            } else {
                current = c.close
            }
            out[i] = current
            prevTime = c.time
        }
        return out
    }

    /// Splits EMA20/EMA50 into non-gapped segments, inserting interpolated crossing points
    /// when fast/slow curves intersect (mirrors cloud-signal-chart.js cloudSegments).
    static func buildCloudSegments(candles: [Candle], ema20: [Double?], ema50: [Double?], step: Double) -> [CloudBandSegment] {
        var result: [CloudBandSegment] = []
        var currentPoints: [CloudBandSegment.Point] = []
        var currentBull: Bool?

        func flush() {
            if currentPoints.count > 1, let bull = currentBull {
                result.append(CloudBandSegment(bullish: bull, points: currentPoints))
            }
            currentPoints.removeAll(keepingCapacity: true)
            currentBull = nil
        }

        for i in candles.indices {
            guard let a = ema20[i], let b = ema50[i], a.isFinite, b.isFinite else {
                flush()
                continue
            }
            let pt = CloudBandSegment.Point(time: candles[i].time, ema20: a, ema50: b)
            if let prev = currentPoints.last {
                if abs((pt.time - prev.time) - step) > 1e-3 {
                    flush()
                } else {
                    let prevDiff = prev.ema20 - prev.ema50
                    let nextDiff = pt.ema20 - pt.ema50
                    if prevDiff * nextDiff < 0 {
                        let denom = prevDiff - nextDiff
                        let ratio = denom != 0 ? prevDiff / denom : 0.5
                        let crossTime = prev.time + (pt.time - prev.time) * ratio
                        let crossVal = prev.ema20 + (pt.ema20 - prev.ema20) * ratio
                        let cross = CloudBandSegment.Point(time: crossTime, ema20: crossVal, ema50: crossVal)
                        currentPoints.append(cross)
                        flush()
                        currentPoints.append(cross)
                        currentBull = nextDiff >= 0
                    }
                }
            }
            if currentBull == nil { currentBull = (a >= b) }
            currentPoints.append(pt)
        }
        flush()
        return result
    }
}

enum LevelProjection {
    static func mondayLines(
        payload: MondayLevelsPayload?,
        historicalWeeks: [MondayLevelsPayload],
        showInternal: Bool,
        palette: TerminalPalette,
        cutoffTime: Double? = nil,
        showBounds: Bool = true,
        mondayWicks: [String: MondayWickTimes] = [:]
    ) -> [ChartLineItem] {
        var byWeek: [String: MondayLevelsPayload] = [:]
        for w in historicalWeeks where w.isReady { byWeek[w.week] = w }
        if let current = payload, current.isReady { byWeek[current.week] = current }

        // Strict causal filtering when replaying historical bars: only include weeks whose Monday already closed <= cutoffTime.
        let eligible: [MondayLevelsPayload] = byWeek.values
            .filter { w in
                guard let cutoff = cutoffTime else { return true }
                return (w.endMs / 1000.0) <= cutoff
            }
            .sorted(by: { $0.startMs < $1.startMs })

        let focusWeek = cutoffTime != nil ? eligible.last?.week : (payload?.week ?? eligible.last?.week)

        // Label the last complete range even while a new Monday is still forming.
        let latestWeek = eligible.last?.week
        var lines: [ChartLineItem] = []
        for w in eligible {
            guard let high = w.high, let low = w.low, let upper = w.upper, let lower = w.lower else { continue }
            let isCurrent = (w.week == focusWeek)
            let range = high - low
            guard range > 0 else { continue }
            let baseStart = w.endMs / 1000.0
            let highStart = (w.highMs ?? w.endMs) / 1000.0
            let lowStart = (w.lowMs ?? w.endMs) / 1000.0
            let midStart = max(highStart, lowStart)
            let rawExp = w.expiresMs / 1000.0
            let exp = cutoffTime.map { min(rawExp, $0) } ?? rawExp
            guard exp >= baseStart else { continue }
            let opacity: Double = isCurrent ? 1.0 : 0.36

            lines.append(ChartLineItem(
                id: "wk-\(w.week)-u1618", title: "上 1.618", price: upper,
                color: palette.monday1618Upper.opacity(opacity),
                startTime: min(highStart, exp), endTime: exp, lineWidth: isCurrent ? 1.4 : 0.9, showLabel: false,
                axisPriceColor: w.week == latestWeek ? palette.monday1618Upper : nil
            ))
            if showBounds {
                let wicks = mondayWicks[w.week]
                lines.append(ChartLineItem(
                    id: "wk-\(w.week)-hi", title: "周一高", price: high,
                    color: palette.mondayRange.opacity(opacity),
                    startTime: min(wicks?.high ?? highStart, exp), endTime: exp, lineWidth: isCurrent ? 1.0 : 0.8, showLabel: false,
                    axisPriceColor: w.week == latestWeek ? palette.mondayRange : nil
                ))
                lines.append(ChartLineItem(
                    id: "wk-\(w.week)-lo", title: "周一低", price: low,
                    color: palette.mondayRange.opacity(opacity),
                    startTime: min(wicks?.low ?? lowStart, exp), endTime: exp, lineWidth: isCurrent ? 1.0 : 0.8, showLabel: false,
                    axisPriceColor: w.week == latestWeek ? palette.mondayRange : nil
                ))
            }
            lines.append(ChartLineItem(
                id: "wk-\(w.week)-l1618", title: "下 1.618", price: lower,
                color: palette.monday1618Lower.opacity(opacity),
                startTime: min(lowStart, exp), endTime: exp, lineWidth: isCurrent ? 1.4 : 0.9, showLabel: false,
                axisPriceColor: w.week == latestWeek ? palette.monday1618Lower : nil
            ))

            if showInternal && isCurrent {
                lines.append(ChartLineItem(id: "wk-\(w.week)-u705", title: "上 0.705", price: low + 0.705 * range, color: palette.innerFibUpper.opacity(0.85), startTime: min(midStart, exp), endTime: exp, lineWidth: 1.0, dashed: true))
                lines.append(ChartLineItem(id: "wk-\(w.week)-u618", title: "上 0.618", price: low + 0.618 * range, color: palette.innerFibUpper.opacity(0.85), startTime: min(midStart, exp), endTime: exp, lineWidth: 1.0, dashed: true))
                lines.append(ChartLineItem(id: "wk-\(w.week)-mid", title: "EQ 0.5", price: low + 0.5 * range, color: palette.midpointLine, startTime: min(baseStart, exp), endTime: exp, lineWidth: 1.0, dashed: true))
                lines.append(ChartLineItem(id: "wk-\(w.week)-l618", title: "下 0.618", price: high - 0.618 * range, color: palette.innerFibLower.opacity(0.85), startTime: min(midStart, exp), endTime: exp, lineWidth: 1.0, dashed: true))
                lines.append(ChartLineItem(id: "wk-\(w.week)-l705", title: "下 0.705", price: high - 0.705 * range, color: palette.innerFibLower.opacity(0.85), startTime: min(midStart, exp), endTime: exp, lineWidth: 1.0, dashed: true))
            }
        }
        return lines
    }

    /// Merges authoritative backend month ranges with historical first-complete-week ranges derived directly from loaded candles
    /// so zooming out to 1Y+ on 1D renders every month identically to TradingView `月首周 1.618 V1.5`.
    static func mergedMonthRanges(
        candles: [Candle],
        period: CandlePeriod,
        authoritative: [MonthFirstWeekRange],
        settings: MonthFibSettings = .default,
        cutoffTime: Double? = nil
    ) -> [MonthFirstWeekRange] {
        var byMonth: [String: MonthFirstWeekRange] = [:]

        if !candles.isEmpty {
            let tz = TimeZone(identifier: settings.timezoneId) ?? TimeZone(identifier: "America/New_York") ?? TimeZone(secondsFromGMT: -5 * 3600)!
            var cal = Calendar(identifier: .gregorian)
            cal.timeZone = tz

            let effectiveCutoff = cutoffTime ?? ((candles.last?.time ?? 0) + period.seconds)
            struct Acc {
                let monthKey: String
                let startSec: Double
                let readySec: Double
                let expiresSec: Double
                var hi: Double
                var lo: Double
            }
            var accs: [String: Acc] = [:]

            func monthFirstWeekBounds(year: Int, month: Int) -> (start: Double, ready: Double, expires: Double, key: String)? {
                var c1 = DateComponents()
                c1.year = year; c1.month = month; c1.day = 1; c1.hour = 0; c1.minute = 0; c1.second = 0
                guard let firstOfMonth = cal.date(from: c1) else { return nil }
                let wd = cal.component(.weekday, from: firstOfMonth)
                let addDays = (2 - wd + 7) % 7
                guard let mon = cal.date(byAdding: .day, value: addDays, to: firstOfMonth),
                      let nextMon = cal.date(byAdding: .day, value: 7, to: mon),
                      let nextMonth = cal.date(byAdding: .month, value: 1, to: firstOfMonth) else { return nil }
                let key = String(format: "%04d-%02d", year, month)
                return (mon.timeIntervalSince1970, nextMon.timeIntervalSince1970, nextMonth.timeIntervalSince1970, key)
            }

            var boundsCache: [Int: (start: Double, ready: Double, expires: Double, key: String)] = [:]
            for bar in candles where bar.time < effectiveCutoff {
                let probe = Date(timeIntervalSince1970: period.seconds >= 86_400 ? (bar.time + period.seconds * 0.5) : bar.time)
                let ym = cal.dateComponents([.year, .month], from: probe)
                guard let y = ym.year, let m = ym.month else { continue }
                let ck = y * 100 + m
                let b: (start: Double, ready: Double, expires: Double, key: String)
                if let hit = boundsCache[ck] {
                    b = hit
                } else if let built = monthFirstWeekBounds(year: y, month: m) {
                    boundsCache[ck] = built
                    b = built
                } else {
                    continue
                }
                let barMid = bar.time + period.seconds * 0.5
                guard barMid >= b.start && barMid < b.ready else { continue }
                if var cur = accs[b.key] {
                    cur.hi = max(cur.hi, bar.high)
                    cur.lo = min(cur.lo, bar.low)
                    accs[b.key] = cur
                } else {
                    accs[b.key] = Acc(monthKey: b.key, startSec: b.start, readySec: b.ready, expiresSec: b.expires, hi: bar.high, lo: bar.low)
                }
            }

            for (_, a) in accs where a.readySec <= effectiveCutoff && a.hi > a.lo {
                let span = a.hi - a.lo
                byMonth[a.monthKey] = MonthFirstWeekRange(
                    month: a.monthKey,
                    startMs: a.startSec * 1000.0,
                    readyMs: a.readySec * 1000.0,
                    expiresMs: a.expiresSec * 1000.0,
                    high: a.hi,
                    low: a.lo,
                    upper: a.hi + 0.618 * span,
                    lower: a.lo - 0.618 * span
                )
            }
        }

        // Authoritative backend 1h-precision months override when using default NY timezone
        if settings.timezoneId == "America/New_York" {
            for r in authoritative where r.isValid {
                byMonth[r.month] = r
            }
        }
        return byMonth.values.sorted { $0.startMs < $1.startMs }
    }

    /// 1:1 user's TradingView `月首周 1.618 V1.5` visual style with full custom settings support.
    static func monthLines(
        ranges: [MonthFirstWeekRange],
        palette: TerminalPalette,
        settings: MonthFibSettings = .default,
        cutoffTime: Double? = nil
    ) -> ([ChartLineItem], [MonthZoneSpan]) {
        let valid = ranges
            .filter { r in
                guard r.isValid else { return false }
                if let cutoff = cutoffTime {
                    return (r.readyMs / 1000.0) <= cutoff
                }
                return true
            }
            .sorted { $0.startMs < $1.startMs }
        let focus = valid.last?.month
        var lines: [ChartLineItem] = []
        var zones: [MonthZoneSpan] = []
        let lw = CGFloat(max(0.5, min(3.0, settings.lineWidth)))
        let isDashed = (settings.lineStyle != .solid)
        let pattern = settings.lineStyle.dashPattern.isEmpty ? nil : settings.lineStyle.dashPattern
        let upperCol = Color(hex: settings.upper1618Hex, opacity: 0.80)
        let lowerCol = Color(hex: settings.lower1618Hex, opacity: 0.80)
        let boundCol = Color(hex: settings.boundaryHex, opacity: 0.68)

        for r in valid {
            let startSec = r.startMs / 1000.0
            let readySec = r.readyMs / 1000.0
            if let cutoff = cutoffTime, readySec > cutoff {
                continue
            }
            let exp = cutoffTime.map { min(r.expiresMs / 1000.0, $0) } ?? (r.expiresMs / 1000.0)
            guard exp > startSec else { continue }
            if settings.showFirstWeekShade {
                zones.append(MonthZoneSpan(month: r.month, startTime: startSec, readyTime: min(readySec, exp)))
            }
            let isFocus = (r.month == focus)
            let alpha: Double = isFocus ? 1.0 : max(0.15, min(1.0, settings.historyOpacity))

            lines.append(ChartLineItem(
                id: "mo-\(r.month)-u1618", title: "月首周上 1.618", price: r.upper,
                color: upperCol.opacity(alpha),
                startTime: startSec, endTime: exp, lineWidth: lw, dashed: isDashed, dashPattern: pattern, showLabel: settings.showPriceLabels && isFocus
            ))
            if settings.showFirstWeekBounds {
                lines.append(ChartLineItem(
                    id: "mo-\(r.month)-hi", title: "月首周高", price: r.high,
                    color: boundCol.opacity(alpha),
                    startTime: startSec, endTime: exp, lineWidth: lw, dashed: isDashed, dashPattern: pattern, showLabel: settings.showPriceLabels && isFocus
                ))
                lines.append(ChartLineItem(
                    id: "mo-\(r.month)-lo", title: "月首周低", price: r.low,
                    color: boundCol.opacity(alpha),
                    startTime: startSec, endTime: exp, lineWidth: lw, dashed: isDashed, dashPattern: pattern, showLabel: settings.showPriceLabels && isFocus
                ))
            }
            lines.append(ChartLineItem(
                id: "mo-\(r.month)-l1618", title: "月首周下 1.618", price: r.lower,
                color: lowerCol.opacity(alpha),
                startTime: startSec, endTime: exp, lineWidth: lw, dashed: isDashed, dashPattern: pattern, showLabel: settings.showPriceLabels && isFocus
            ))
        }
        return (lines, zones)
    }
}

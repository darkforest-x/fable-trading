import Foundation
import SwiftUI

/// Shared TradingView Pine v6 mathematical primitives used by native macOS indicators
/// (`MomentumV1Engine`, `StochasticIndicatorsEngine`, `SpikeBurstCoreEngine`, `SpikeBurstV131Engine`).
/// Strictly causal: bar `i` reads only `0...i`.
enum SpikeIndicatorMath {

    // MARK: - Basic Moving Averages

    static func sma(_ values: [Double], length: Int) -> [Double] {
        let n = values.count
        var out = Array(repeating: Double.nan, count: n)
        guard length > 0, n >= length else { return out }
        var sum = 0.0
        var validCount = 0
        for i in 0..<n {
            let v = values[i]
            if v.isFinite {
                sum += v
                validCount += 1
            } else {
                sum = 0
                validCount = 0
                continue
            }
            if validCount > length {
                let drop = values[i - length]
                if drop.isFinite {
                    sum -= drop
                }
                validCount = length
            }
            if validCount == length {
                out[i] = sum / Double(length)
            }
        }
        return out
    }

    /// TradingView `ta.ema`: seeded with SMA of first `length` valid values, then `alpha * x + (1 - alpha) * prev`.
    static func pineEMA(_ values: [Double], length: Int) -> [Double] {
        let n = values.count
        var out = Array(repeating: Double.nan, count: n)
        guard length > 0, n >= length else { return out }
        let alpha = 2.0 / Double(length + 1)
        var seedSum = 0.0
        var seedCount = 0
        var prev = Double.nan
        for i in 0..<n {
            let v = values[i]
            guard v.isFinite else {
                prev = Double.nan
                seedSum = 0
                seedCount = 0
                continue
            }
            if prev.isFinite {
                prev = alpha * v + (1.0 - alpha) * prev
                out[i] = prev
            } else {
                seedSum += v
                seedCount += 1
                if seedCount == length {
                    prev = seedSum / Double(length)
                    out[i] = prev
                }
            }
        }
        return out
    }

    /// TradingView `ta.rma` / Pine `f_smma`: SMA seed on first `length` valid values, then `(prev * (len - 1) + x) / len`.
    static func smma(_ values: [Double], length: Int) -> [Double] {
        let n = values.count
        var out = Array(repeating: Double.nan, count: n)
        guard length > 0, n >= length else { return out }
        let seed = sma(values, length: length)
        var prev = Double.nan
        for i in 0..<n {
            let v = values[i]
            if !prev.isFinite {
                if seed[i].isFinite {
                    prev = seed[i]
                    out[i] = prev
                }
            } else if v.isFinite {
                prev = (prev * Double(length - 1) + v) / Double(length)
                out[i] = prev
            } else {
                out[i] = Double.nan
            }
        }
        return out
    }

    /// TradingView `ta.wma`.
    static func wma(_ values: [Double], length: Int) -> [Double] {
        let n = values.count
        var out = Array(repeating: Double.nan, count: n)
        guard length > 0, n >= length else { return out }
        let denom = Double(length * (length + 1)) * 0.5
        for i in (length - 1)..<n {
            var num = 0.0
            var ok = true
            for k in 0..<length {
                let v = values[i - k]
                if !v.isFinite { ok = false; break }
                num += Double(length - k) * v
            }
            if ok { out[i] = num / denom }
        }
        return out
    }

    /// TradingView `ta.vwma`.
    static func vwma(_ values: [Double], volumes: [Double], length: Int) -> [Double] {
        let n = min(values.count, volumes.count)
        var out = Array(repeating: Double.nan, count: values.count)
        guard length > 0, n >= length else { return out }
        for i in (length - 1)..<n {
            var pvSum = 0.0
            var vSum = 0.0
            var ok = true
            for k in (i - length + 1)...i {
                let p = values[k], vol = volumes[k]
                if !p.isFinite || !vol.isFinite { ok = false; break }
                pvSum += p * vol
                vSum += vol
            }
            if ok && vSum > 0 {
                out[i] = pvSum / vSum
            }
        }
        return out
    }

    // MARK: - Volatility, Extrema & Statistics

    /// TradingView `ta.tr(true)` (handles bar 0 as `high - low`).
    static func trueRange(_ candles: [Candle]) -> [Double] {
        let n = candles.count
        var out = Array(repeating: Double.nan, count: n)
        for i in 0..<n {
            let b = candles[i]
            guard b.high.isFinite, b.low.isFinite, b.close.isFinite else { continue }
            if i == 0 || !candles[i - 1].close.isFinite {
                out[i] = max(0, b.high - b.low)
            } else {
                let pc = candles[i - 1].close
                out[i] = max(b.high - b.low, max(abs(b.high - pc), abs(b.low - pc)))
            }
        }
        return out
    }

    /// TradingView `ta.atr(length)` = `ta.rma(ta.tr(true), length)`.
    static func atr(_ candles: [Candle], length: Int = 14) -> [Double] {
        smma(trueRange(candles), length: length)
    }

    /// TradingView `ta.stdev(source, length, biased)` (default `biased = true` in Pine).
    static func stdev(_ values: [Double], length: Int, biased: Bool = true) -> [Double] {
        let n = values.count
        var out = Array(repeating: Double.nan, count: n)
        guard length > 0, n >= length else { return out }
        let denom = biased ? Double(length) : Double(max(1, length - 1))
        for i in (length - 1)..<n {
            var sum = 0.0
            var ok = true
            for j in (i - length + 1)...i {
                let v = values[j]
                if !v.isFinite { ok = false; break }
                sum += v
            }
            guard ok else { continue }
            let mean = sum / Double(length)
            var sq = 0.0
            for j in (i - length + 1)...i {
                let d = values[j] - mean
                sq += d * d
            }
            out[i] = sqrt(max(0.0, sq / denom))
        }
        return out
    }

    static func rollingHighest(_ values: [Double], length: Int) -> [Double] {
        let n = values.count
        var out = Array(repeating: Double.nan, count: n)
        guard length > 0, n >= length else { return out }
        for i in (length - 1)..<n {
            var mx = -Double.infinity
            var ok = true
            for j in (i - length + 1)...i {
                let v = values[j]
                if !v.isFinite { ok = false; break }
                if v > mx { mx = v }
            }
            if ok { out[i] = mx }
        }
        return out
    }

    static func rollingLowest(_ values: [Double], length: Int) -> [Double] {
        let n = values.count
        var out = Array(repeating: Double.nan, count: n)
        guard length > 0, n >= length else { return out }
        for i in (length - 1)..<n {
            var mn = Double.infinity
            var ok = true
            for j in (i - length + 1)...i {
                let v = values[j]
                if !v.isFinite { ok = false; break }
                if v < mn { mn = v }
            }
            if ok { out[i] = mn }
        }
        return out
    }

    static func rollingSum(_ values: [Double], length: Int) -> [Double] {
        let n = values.count
        var out = Array(repeating: Double.nan, count: n)
        guard length > 0, n >= length else { return out }
        for i in (length - 1)..<n {
            var s = 0.0
            var ok = true
            for j in (i - length + 1)...i {
                let v = values[j]
                if !v.isFinite { ok = false; break }
                s += v
            }
            if ok { out[i] = s }
        }
        return out
    }

    static func median(_ values: [Double]) -> Double {
        guard !values.isEmpty else { return Double.nan }
        let sorted = values.sorted()
        let mid = sorted.count / 2
        if sorted.count % 2 == 1 {
            return sorted[mid]
        }
        return 0.5 * (sorted[mid - 1] + sorted[mid])
    }

    /// TradingView `ta.median(source, length)`.
    static func rollingMedian(_ values: [Double], length: Int) -> [Double] {
        let n = values.count
        var out = Array(repeating: Double.nan, count: n)
        guard length > 0, n >= length else { return out }
        var buf: [Double] = []
        buf.reserveCapacity(length)
        for i in (length - 1)..<n {
            buf.removeAll(keepingCapacity: true)
            var ok = true
            for j in (i - length + 1)...i {
                let v = values[j]
                if !v.isFinite { ok = false; break }
                buf.append(v)
            }
            if ok {
                out[i] = median(buf)
            }
        }
        return out
    }

    /// TradingView `ta.percentile_linear_interpolation(source, length, percentage)`.
    /// Maintains a sorted sliding buffer in O(N * length) with fast binary search/insert (~1ms for 2500 bars, len=500).
    static func rollingPercentileLinearInterpolation(_ values: [Double], length: Int, percentage: Double) -> [Double] {
        let n = values.count
        var out = Array(repeating: Double.nan, count: n)
        guard length > 0, n >= length else { return out }
        let pct = min(100.0, max(0.0, percentage)) / 100.0
        var sorted: [Double] = []
        sorted.reserveCapacity(length + 1)
        var runStart = 0

        @inline(__always)
        func lowerBound(_ arr: [Double], _ target: Double) -> Int {
            var lo = 0, hi = arr.count
            while lo < hi {
                let mid = (lo + hi) >> 1
                if arr[mid] < target { lo = mid + 1 } else { hi = mid }
            }
            return lo
        }

        for i in 0..<n {
            let v = values[i]
            if !v.isFinite {
                sorted.removeAll(keepingCapacity: true)
                runStart = i + 1
                continue
            }
            let insIdx = lowerBound(sorted, v)
            sorted.insert(v, at: insIdx)
            if i - runStart + 1 > length {
                let oldVal = values[i - length]
                let remIdx = lowerBound(sorted, oldVal)
                if remIdx < sorted.count {
                    sorted.remove(at: remIdx)
                }
            }
            if sorted.count == length {
                let pos = pct * Double(length - 1)
                let lo = Int(floor(pos))
                let hi = min(length - 1, lo + 1)
                let frac = pos - Double(lo)
                out[i] = sorted[lo] + (sorted[hi] - sorted[lo]) * frac
            }
        }
        return out
    }

    /// TradingView `ta.stoch(close, high, low, length)`.
    static func stochRaw(candles: [Candle], length: Int) -> [Double] {
        let n = candles.count
        var out = Array(repeating: Double.nan, count: n)
        guard length > 0, n >= length else { return out }
        for i in (length - 1)..<n {
            var hh = -Double.infinity
            var ll = Double.infinity
            var ok = true
            for j in (i - length + 1)...i {
                let b = candles[j]
                if !b.high.isFinite || !b.low.isFinite { ok = false; break }
                if b.high > hh { hh = b.high }
                if b.low < ll { ll = b.low }
            }
            guard ok, candles[i].close.isFinite else { continue }
            let span = hh - ll
            out[i] = span > 1e-12 ? (candles[i].close - ll) / span * 100.0 : 50.0
        }
        return out
    }

    /// TradingView `ta.pivothigh(source, left, right)`.
    /// Output at confirmation bar `i` is `source[i - right]` if it is >= all `left` prior bars and > all `right` later bars.
    static func pivotHigh(_ values: [Double], left: Int, right: Int) -> [Double] {
        let n = values.count
        var out = Array(repeating: Double.nan, count: n)
        guard left >= 1, right >= 1, n > left + right else { return out }
        for i in (left + right)..<n {
            let p = i - right
            let center = values[p]
            guard center.isFinite else { continue }
            var ok = true
            for j in (p - left)..<p {
                let v = values[j]
                if !v.isFinite || v > center { ok = false; break }
            }
            if !ok { continue }
            for j in (p + 1)...i {
                let v = values[j]
                if !v.isFinite || v >= center { ok = false; break }
            }
            if ok { out[i] = center }
        }
        return out
    }

    // MARK: - Shared SPIKE Burst Composites (IMACD + Six MA Rope + Risk/Path)

    struct IMACDSeries {
        let middle: [Double]
        let md: [Double]
        let sb: [Double]
    }

    static func imacd(candles: [Candle], maLen: Int = 34, sigLen: Int = 9) -> IMACDSeries {
        let n = candles.count
        let highs = candles.map(\.high)
        let lows = candles.map(\.low)
        let hlc3 = candles.map { ($0.high + $0.low + $0.close) / 3.0 }
        let smHigh = smma(highs, length: maLen)
        let smLow = smma(lows, length: maLen)
        let ema1 = pineEMA(hlc3, length: maLen)
        let ema2 = pineEMA(ema1, length: maLen)
        var middle = Array(repeating: Double.nan, count: n)
        var md = Array(repeating: Double.nan, count: n)
        for i in 0..<n {
            if ema1[i].isFinite && ema2[i].isFinite {
                let m = 2.0 * ema1[i] - ema2[i]
                middle[i] = m
                if smHigh[i].isFinite && smLow[i].isFinite {
                    md[i] = m > smHigh[i] ? (m - smHigh[i]) : (m < smLow[i] ? (m - smLow[i]) : 0.0)
                }
            }
        }
        let sb = sma(md, length: sigLen)
        return IMACDSeries(middle: middle, md: md, sb: sb)
    }

    struct SixMASeries {
        let s20: [Double]
        let e20: [Double]
        let s60: [Double]
        let e60: [Double]
        let s120: [Double]
        let e120: [Double]
        let ropeHigh: [Double]
        let ropeLow: [Double]
        let flips: [Double]
    }

    static func sixMA(closes: [Double]) -> SixMASeries {
        let n = closes.count
        let s20 = sma(closes, length: 20)
        let e20 = pineEMA(closes, length: 20)
        let s60 = sma(closes, length: 60)
        let e60 = pineEMA(closes, length: 60)
        let s120 = sma(closes, length: 120)
        let e120 = pineEMA(closes, length: 120)

        var ropeHigh = Array(repeating: Double.nan, count: n)
        var ropeLow = Array(repeating: Double.nan, count: n)
        var flips = Array(repeating: 0.0, count: n)

        let arrays = [s20, e20, s60, e60, s120, e120]
        for i in 0..<n {
            let a0 = s20[i], a1 = e20[i], a2 = s60[i], a3 = e60[i], a4 = s120[i], a5 = e120[i]
            if a0.isFinite && a1.isFinite && a2.isFinite && a3.isFinite && a4.isFinite && a5.isFinite {
                ropeHigh[i] = max(a0, max(a1, max(a2, max(a3, max(a4, a5)))))
                ropeLow[i] = min(a0, min(a1, min(a2, min(a3, min(a4, a5)))))
            }
            if i > 0 {
                var f = 0.0
                for p in 0..<5 {
                    for q in (p + 1)..<6 {
                        let d = arrays[p][i] - arrays[q][i]
                        let dp = arrays[p][i - 1] - arrays[q][i - 1]
                        if d.isFinite && dp.isFinite {
                            if (d > 0 && dp <= 0) || (d < 0 && dp >= 0) {
                                f += 1.0
                            }
                        }
                    }
                }
                flips[i] = f
            }
        }
        return SixMASeries(s20: s20, e20: e20, s60: s60, e60: e60, s120: s120, e120: e120, ropeHigh: ropeHigh, ropeLow: ropeLow, flips: flips)
    }

    /// 1:1 Pine `f_risk` from `spike_burst_v1` / `v9` / `v13_1`.
    static func burstRisk(
        side: Int,
        entry: Double,
        extreme: Double,
        atr: Double,
        floorAtr: Double,
        bufferAtr: Double,
        tick: Double
    ) -> (stop: Double, risk: Double, valid: Bool) {
        let known = (side == 1 || side == -1) && entry > 0 && atr.isFinite && atr > 0 && tick > 0 && extreme.isFinite
        guard known else { return (Double.nan, Double.nan, false) }
        let candidate = side == 1
            ? min(extreme - bufferAtr * atr, entry - floorAtr * atr)
            : max(extreme + bufferAtr * atr, entry + floorAtr * atr)
        let stop = side == 1 ? floor(candidate / tick) * tick : ceil(candidate / tick) * tick
        let risk = Double(side) * (entry - stop)
        guard stop > 0 && risk > 0 else { return (Double.nan, Double.nan, false) }
        return (stop, risk, true)
    }

    /// 1:1 Pine `f_path` from `spike_burst_v1` / `v9` / `v13_1`.
    static func burstPath(
        side: Int,
        entry: Double,
        risk: Double,
        priorProtection: Double,
        priorPeak: Double,
        wasArmed: Bool,
        open: Double,
        high: Double,
        low: Double,
        close: Double,
        atr: Double,
        activationR: Double,
        distanceAtr: Double,
        tick: Double
    ) -> (alive: Bool, protection: Double, peakR: Double, currentR: Double, exitPrice: Double, armed: Bool) {
        let stopped = side == 1 ? (low <= priorProtection) : (high >= priorProtection)
        let exitPrice = stopped ? (side == 1 ? min(open, priorProtection) : max(open, priorProtection)) : Double.nan
        let currentR = Double(side) * ((stopped ? exitPrice : close) - entry) / risk
        let peakR = stopped ? priorPeak : max(priorPeak, Double(side) * ((side == 1 ? high : low) - entry) / risk)
        let armed = wasArmed || (!stopped && currentR >= activationR)
        var protection = priorProtection
        if !stopped && armed && atr.isFinite && atr > 0 {
            let raw = close - Double(side) * distanceAtr * atr
            let candidate = side == 1 ? floor(raw / tick) * tick : ceil(raw / tick) * tick
            protection = side == 1 ? max(priorProtection, candidate) : min(priorProtection, candidate)
        }
        return (!stopped, protection, peakR, currentR, exitPrice, armed)
    }

    // MARK: - Formatting, Tick, Symbol & Color Utilities

    static func estimateMintick(candles: [Candle]) -> Double {
        let ref = candles.last?.close ?? 0
        guard ref > 0 else { return 0.01 }
        if ref >= 10_000 { return 0.1 }
        if ref >= 1000 { return 0.01 }
        if ref >= 100 { return 0.01 }
        if ref >= 10 { return 0.001 }
        if ref >= 1 { return 0.0001 }
        if ref >= 0.1 { return 0.00001 }
        if ref >= 0.01 { return 0.000001 }
        if ref >= 0.001 { return 0.0000001 }
        return 0.00000001
    }

    static func baseCurrency(from symbol: String) -> String {
        let upper = symbol.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        if upper.contains("-"), let first = upper.split(separator: "-").first, !first.isEmpty {
            return String(first)
        }
        for suffix in ["USDT.P", "USDC.P", "USDT", "USDC", "USD"] {
            if upper.hasSuffix(suffix) && upper.count > suffix.count {
                return String(upper.dropLast(suffix.count))
            }
        }
        return upper
    }

    static func isValidBar(_ b: Candle) -> Bool {
        b.open.isFinite && b.high.isFinite && b.low.isFinite && b.close.isFinite
            && b.low > 0
            && b.high >= max(b.open, max(b.close, b.low))
            && b.low <= min(b.open, min(b.close, b.high))
    }

    /// 1:1 Pine `dayofweek(time_close, "UTC") == dayofweek.sunday`.
    static func isUtcSunday(epochSeconds: Double) -> Bool {
        guard epochSeconds.isFinite else { return false }
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = TimeZone(secondsFromGMT: 0)!
        return cal.component(.weekday, from: Date(timeIntervalSince1970: epochSeconds)) == 1
    }

    /// 1:1 Pine `color.from_gradient(value, bottom, top, bottomColor, topColor)`.
    static func gradientHex(value: Double, minVal: Double, maxVal: Double, lowHex: UInt32, highHex: UInt32) -> UInt32 {
        let span = maxVal - minVal
        let t = span > 1e-12 ? min(1.0, max(0.0, (value - minVal) / span)) : 0.5
        let r0 = Double((lowHex >> 16) & 0xFF)
        let g0 = Double((lowHex >> 8) & 0xFF)
        let b0 = Double(lowHex & 0xFF)
        let r1 = Double((highHex >> 16) & 0xFF)
        let g1 = Double((highHex >> 8) & 0xFF)
        let b1 = Double(highHex & 0xFF)
        let r = UInt32(max(0, min(255, Int(round(r0 + (r1 - r0) * t)))))
        let g = UInt32(max(0, min(255, Int(round(g0 + (g1 - g0) * t)))))
        let b = UInt32(max(0, min(255, Int(round(b0 + (b1 - b0) * t)))))
        return (r << 16) | (g << 8) | b
    }

    static func shanghaiCompactTime(epochSeconds: Double) -> String {
        guard epochSeconds.isFinite else { return "—" }
        let df = shanghaiShortFormatter
        return df.string(from: Date(timeIntervalSince1970: epochSeconds))
    }

    private static let shanghaiShortFormatter: DateFormatter = {
        let f = DateFormatter()
        f.timeZone = TimeZone(identifier: "Asia/Shanghai") ?? TimeZone(secondsFromGMT: 8 * 3600)!
        f.dateFormat = "MM-dd HH:mm"
        return f
    }()

    /// Aggregates consecutive finer UTC bars (e.g. 1H -> 2H, 1D -> 1W) strictly causally for HTF evaluation.
    static func aggregateBars(_ source: [Candle], targetSeconds: Double) -> [Candle] {
        guard !source.isEmpty, targetSeconds > 0 else { return [] }
        let isWeekly = abs(targetSeconds - 604_800) < 1.0
        var out: [Candle] = []
        var curBucket = -Double.infinity
        var curOpen = 0.0, curHigh = -Double.infinity, curLow = Double.infinity, curClose = 0.0, curVol = 0.0
        var hasCur = false

        @inline(__always)
        func bucketStart(_ t: Double) -> Double {
            if isWeekly {
                // UTC Monday 00:00 (1970-01-05 00:00 UTC = 345600s is Monday)
                let offset = 345_600.0
                return floor((t - offset) / 604_800.0) * 604_800.0 + offset
            }
            return floor(t / targetSeconds) * targetSeconds
        }

        for b in source where b.isValid {
            let bs = bucketStart(b.time)
            if !hasCur || bs != curBucket {
                if hasCur {
                    out.append(Candle(time: curBucket, open: curOpen, high: curHigh, low: curLow, close: curClose, volume: curVol))
                }
                curBucket = bs
                curOpen = b.open
                curHigh = b.high
                curLow = b.low
                curClose = b.close
                curVol = b.volume
                hasCur = true
            } else {
                curHigh = max(curHigh, b.high)
                curLow = min(curLow, b.low)
                curClose = b.close
                curVol += b.volume
            }
        }
        if hasCur {
            out.append(Candle(time: curBucket, open: curOpen, high: curHigh, low: curLow, close: curClose, volume: curVol))
        }
        return out
    }
}

import Foundation

/// Closed-bar context for manual review. None of these measurements arms or triggers a model.
/// Reference: docs/playbook/data.js, M3-A/B, and docs/strategies/playbook-m1/README.md.
struct RadarEvidence: Codable, Equatable {
    // 0 = insufficient data, -1 = slope/side conflict, 1 = aligned, 2 = aligned and widening.
    var fan4 = 0
    var fan1 = 0
    var contacts: Int?
    var flip = false
    var breakVolumePct: Int?
    var returnVolumePct: Int?
    var microBreak = false
    var relativeBP: Int?
    var rangePosition: Int?
    var outsideRun = 0
    var manualOnly: Bool { outsideRun > 1 }

    static func relativeMove(hours: [Candle], btc: [Candle]) -> Int? {
        guard hours.count >= 2, btc.count >= 2 else { return nil }
        let a = hours.suffix(2), b = btc.suffix(2)
        guard a.map(\.time) == b.map(\.time), let a0 = a.first, let b0 = b.first,
              let a1 = a.last, let b1 = b.last, a0.close > 0, b0.close > 0 else { return nil }
        return Int(exactly: ((a1.close / a0.close - b1.close / b0.close) * 10000).rounded())
    }

    /// Number of consecutive outside closes immediately preceding a higher high.
    /// Flag ambiguous consolidation for separate observation, never impose an extension on all M1-D.
    static func outsideCloses(hours: [Candle], ready: Double, high: Double, upper: Double,
                              origin: Double, peak: Double) -> Int {
        guard peak > high, peak < upper else { return 0 }
        let prior = hours.lazy.filter { $0.time >= ready && $0.time < origin }
        let run = prior.reversed().prefix { $0.close > high }
        guard run.count > 1, run.allSatisfy({ $0.high < peak }) else { return 0 }
        return run.count
    }

    private struct Band {
        let fast: [Double?]
        let slow: [Double?]
        let sign: Double

        init(_ bars: [Candle], period: CandlePeriod, long: Bool) {
            fast = ComputedIndicators.computeEMA(candles: bars, period: 20, step: period.seconds)
            slow = ComputedIndicators.computeEMA(candles: bars, period: 50, step: period.seconds)
            sign = long ? 1 : -1
        }

        func fan(_ i: Int) -> Int {
            guard i >= 50, let f = fast[i], let s = slow[i], let a = fast[i-1], let b = slow[i-1] else { return 0 }
            guard (f-s)*sign > 0, (f-a)*sign > 0, (s-b)*sign > 0 else { return -1 }
            return abs(f-s) > abs(a-b) ? 2 : 1
        }
    }

    /// A 2/2 pivot must already be confirmed before the crossing candle opens.
    /// A close through a prior swing is evidence, not a new demand/supply block.
    static func lastBreak(_ bars: [Candle], long: Bool, period: CandlePeriod,
                          before end: Int, after start: Int) -> (index: Int, level: Double)? {
        guard end <= bars.count, start >= 0, end >= start + 6 else { return nil }
        let swings = PlaybookModelV3Engine.precomputeCausalSwings22(bars: bars, periodSeconds: period.seconds)
        var pivot: Double?
        var result: (Int, Double)?
        for i in (start + 5)..<end {
            let p = i - 3
            if long ? swings.isSH[p] : swings.isSL[p] { pivot = long ? bars[p].high : bars[p].low }
            guard let level = pivot else { continue }
            let bar = bars[i]
            guard long ? bar.close > level : bar.close < level else { continue }
            if long ? bar.open <= level : bar.open >= level { result = (i, level) }
            pivot = nil
        }
        return result
    }

    static func cloud(hours: [Candle], four: [Candle], quarters: [Candle], long: Bool,
                      band: (low: Double, high: Double)) -> RadarEvidence {
        let hourly = Band(hours, period: .h1, long: long)
        let i = hours.count - 1
        var evidence = RadarEvidence(fan4: Band(four, period: .h4, long: long).fan(four.count-1),
                                     fan1: hourly.fan(i))
        guard i >= 50 else { return evidence }
        // Only count distinct contacts after a visible breakout in the current trend leg.
        var start = i
        while start > 49, let f = hourly.fast[start-1], let s = hourly.slow[start-1],
              long ? f > s : f < s { start -= 1 }
        guard let impulse = lastBreak(hours, long: long, period: .h1, before: i, after: start) else {
            return evidence
        }
        let k = impulse.index
        let h = hours[i]
        let level = impulse.level
        evidence.flip = level >= band.low && level <= band.high && h.low <= level && h.high >= level &&
            hours[(k+1)...i].allSatisfy { long ? $0.close >= level : $0.close <= level }
        func volumeRatio(_ a: Double, _ b: Double) -> Int? {
            guard a > 0, b > 0 else { return nil }
            return Int(exactly: (a / b * 100).rounded())
        }
        evidence.breakVolumePct = volumeRatio(hours[k].volume, hours[k-1].volume)
        evidence.returnVolumePct = volumeRatio(h.volume, hours[k].volume)
        var count = 0, inside = false, extreme = k
        for j in (k+1)...i {
            guard let f = hourly.fast[j], let s = hourly.slow[j] else { return evidence }
            let touch = hours[j].low <= max(f,s) && hours[j].high >= min(f,s)
            if touch && !inside { count += 1 }
            inside = touch
            if j < i && (long ? hours[j].high > hours[extreme].high : hours[j].low < hours[extreme].low) {
                extreme = j
            }
        }
        evidence.contacts = count
        // The latest hourly band is known only when that hour closes. Require the
        // smaller swing to belong to this pullback, with a subsequent body break.
        guard let q0 = quarters.firstIndex(where: { $0.time >= hours[extreme].time + 3600 }),
              let restart = lastBreak(quarters, long: long, period: .m15, before: quarters.count, after: q0),
              quarters[restart.index].time >= h.time + 3600 else { return evidence }
        evidence.microBreak = true
        return evidence
    }
}

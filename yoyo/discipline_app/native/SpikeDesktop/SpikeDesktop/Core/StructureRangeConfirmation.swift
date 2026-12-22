import Foundation

extension StructureRangeEngine {
    /// One side accepts either independently retested edge. Both sides require alternating turns.
    /// A pivot is observed only at the close of its right flank, never on its wick.
    private struct Candidate {
        let seed: StructureRange
        let lowerInside: Double
        let upperInside: Double
        var seekLow: Bool
        var seenUpperHalf: Bool
        var seenLowerHalf: Bool
        var firstRetestTime: Double?
        // A rejected probe can extend a provisional edge before its independent retest.
        // Do not widen the touch band or change a box after confirmation.
        var outerHigh: Candle?
        var outerLow: Candle?

        init(seed: StructureRange, bars: [Candle], highIndex h: Int, lowIndex l: Int,
             start: Int, last: Int) {
            self.seed = seed
            // Bound each original wick zone by the nearest secondary extreme in the same
            // 2/2 neighborhood. A single long wick must not turn half the box into a valid test.
            let high = bars[h], low = bars[l]
            var lower = min(min(low.open, low.close), seed.midpoint)
            var upper = max(max(high.open, high.close), seed.midpoint)
            for j in max(start, l - flank)...min(last, l + flank) where j != l && bars[j].low > seed.low {
                lower = min(lower, bars[j].low)
            }
            for j in max(start, h - flank)...min(last, h + flank) where j != h && bars[j].high < seed.high {
                upper = max(upper, bars[j].high)
            }
            lowerInside = lower
            upperInside = upper
            seekLow = l < h
            let formation = bars[max(l, h)...last]
            seenUpperHalf = formation.contains { $0.close > seed.midpoint }
            seenLowerHalf = formation.contains { $0.close < seed.midpoint }
        }

        mutating func observe(_ bars: [Candle], at i: Int, step: Double,
                              mode: StructureConfirmationMode) -> StructureRange? {
            let p = i - flank
            let turn = bars[p]
            let close = bars[i].close
            guard turn.time >= seed.readyTime else { return nil }
            let touchedLow = turn.low <= lowerInside
            let touchedHigh = turn.high >= upperInside
            // Departure must be observable before the pivot. A single outside candle
            // cannot prove both the departure and the return, or the order of two touches.
            let crossed = touchedLow ? seenUpperHalf : seenLowerHalf
            seenUpperHalf = seenUpperHalf || turn.close > seed.midpoint
            seenLowerHalf = seenLowerHalf || turn.close < seed.midpoint
            // A turn known at this close can only anchor a subsequent test, never itself.
            let high = touchedHigh ? outerHigh : nil
            let low = touchedLow ? outerLow : nil
            if mode == .singleSide {
                if turn.high > (outerHigh?.high ?? seed.high), turn.low >= seed.low,
                   (p - flank..<p).allSatisfy({ bars[$0].high <= turn.high }),
                   (p + 1...i).allSatisfy({ bars[$0].high < turn.high }) {
                    outerHigh = turn
                }
                if turn.low < (outerLow?.low ?? seed.low), turn.high <= seed.high,
                   (p - flank..<p).allSatisfy({ bars[$0].low >= turn.low }),
                   (p + 1...i).allSatisfy({ bars[$0].low > turn.low }) {
                    outerLow = turn
                }
            }
            guard crossed, close > seed.low, close < seed.high, touchedLow != touchedHigh,
                  mode == .singleSide || touchedLow == seekLow else { return nil }
            if touchedLow {
                guard close > lowerInside,
                      (p - flank..<p).allSatisfy({ bars[$0].low >= turn.low }),
                      (p + 1...i).allSatisfy({ bars[$0].low > turn.low }) else { return nil }
            } else {
                guard close < upperInside,
                      (p - flank..<p).allSatisfy({ bars[$0].high <= turn.high }),
                      (p + 1...i).allSatisfy({ bars[$0].high < turn.high }) else { return nil }
            }
            if mode == .singleSide || firstRetestTime != nil {
                return StructureRange(
                    highTime: high?.time ?? seed.highTime, high: high?.high ?? seed.high,
                    lowTime: low?.time ?? seed.lowTime, low: low?.low ?? seed.low,
                    readyTime: bars[i].time + step,
                    lowRetestTime: touchedLow ? turn.time : firstRetestTime,
                    highRetestTime: touchedHigh ? turn.time : firstRetestTime
                )
            }
            firstRetestTime = turn.time
            seekLow.toggle()
            seenUpperHalf = turn.close > seed.midpoint
            seenLowerHalf = turn.close < seed.midpoint
            return nil
        }
    }

    static func compute(candles: [Candle], period: CandlePeriod, cutoffTime: Double,
                        useLastTest: Bool = true,
                        confirmationMode: StructureConfirmationMode = .bothSides) -> [StructureRange] {
        let seeds = candidates(candles: candles, period: period, cutoffTime: cutoffTime, useLastTest: useLastTest)
        return confirmed(seeds: seeds, candles: candles, period: period, cutoffTime: cutoffTime,
                         confirmationMode: confirmationMode)
    }

    /// Only observed closes may end a range. A wick or a single close outside can still reclaim.
    static func confirmed(seeds: [StructureRange], candles: [Candle], period: CandlePeriod,
                          cutoffTime: Double, confirmationMode: StructureConfirmationMode = .bothSides) -> [StructureRange] {
        guard !seeds.isEmpty else { return [] }
        let step = period.seconds
        var pending: [Candidate] = []
        var result: [StructureRange] = []
        var next = 0
        var start = 0
        for (i, bar) in candles.enumerated() {
            let now = bar.time + step
            guard now <= cutoffTime else { break }
            // A forming tail changes nothing. If later closed data arrives across a hole,
            // stop the old range before that data can contribute a model or a pivot.
            guard bar.isValid, bar.confirmed else { continue }
            if i > start && (!candles[i - 1].confirmed || !candles[i - 1].isValid ||
                             bar.time - candles[i - 1].time != step) {
                pending.removeAll()
                if let last = result.indices.last, result[last].invalidatedAt == nil {
                    result[last].invalidatedAt = bar.time
                }
                start = i
            }
            guard i - start >= 2 * flank else { continue }
            func escaped(_ box: StructureRange) -> Bool {
                let previous = candles[i - 1].close
                return (bar.close > box.high && previous > box.high) ||
                    (bar.close < box.low && previous < box.low)
            }

            if let last = result.indices.last, result[last].invalidatedAt == nil, escaped(result[last]) {
                result[last].invalidatedAt = now
            }
            if result.last?.isActive(at: now) != true {
                pending.removeAll { escaped($0.seed) }
                for j in pending.indices {
                    if let box = pending[j].observe(candles, at: i, step: step, mode: confirmationMode) {
                        result.append(box)
                        pending.removeAll()
                        break
                    }
                }
            }

            // An internal swing cannot replace a still-valid parent or be revived after it ends.
            while next < seeds.count, seeds[next].readyTime <= now {
                let seed = seeds[next]
                next += 1
                guard seed.readyTime == now, result.last?.isActive(at: now) != true,
                      seed.low > 0, seed.high > seed.low, !escaped(seed),
                      min(seed.highTime, seed.lowTime) >= candles[start].time,
                      max(seed.highTime, seed.lowTime) < seed.readyTime else { continue }
                let h = i - Int((bar.time - seed.highTime) / step)
                let l = i - Int((bar.time - seed.lowTime) / step)
                guard h >= start, l >= start, h <= i, l <= i,
                      candles[h].time == seed.highTime, candles[l].time == seed.lowTime else { continue }
                pending.append(Candidate(seed: seed, bars: candles, highIndex: h, lowIndex: l, start: start, last: i))
            }
        }
        return result
    }
}

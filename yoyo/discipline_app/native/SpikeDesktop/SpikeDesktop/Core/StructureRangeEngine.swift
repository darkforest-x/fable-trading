import Foundation

enum StructureConfirmationMode: String, Codable, CaseIterable {
    case singleSide = "one-sided"
    case bothSides = "two-sided" // Preserve the V4.1 pinned-range namespace.

    var label: String { self == .singleSide ? "单边复测" : "双边复测" }
}

/// Chart-only ranges. Neither the Monday anchors nor any alert engine consumes these settings.
struct StructureRangeSettings: Equatable, Codable {
    var confirmationMode: StructureConfirmationMode = .bothSides
    var fixedH1OnLowerPeriods = true
    var useLastTest = true
    var showMidpoint = true
    var showExtensions = true
    var showHistory = true
    var showLabels = true
    var followV3Style = true
    var boundaryHex: UInt32 = 0xF59E0B
    var lineWidth = 1.0
    static let `default` = StructureRangeSettings()

    func rangePeriod(for chart: CandlePeriod) -> CandlePeriod {
        fixedH1OnLowerPeriods && chart.seconds < CandlePeriod.h1.seconds ? .h1 : chart
    }
}

extension StructureRangeSettings {
    // Existing workspaces have chart preferences and pins, but no confirmation mode.
    init(from decoder: Decoder) throws {
        self.init()
        let c = try decoder.container(keyedBy: CodingKeys.self)
        confirmationMode = try c.decodeIfPresent(StructureConfirmationMode.self, forKey: .confirmationMode) ?? .bothSides
        fixedH1OnLowerPeriods = try c.decodeIfPresent(Bool.self, forKey: .fixedH1OnLowerPeriods) ?? fixedH1OnLowerPeriods
        useLastTest = try c.decodeIfPresent(Bool.self, forKey: .useLastTest) ?? useLastTest
        showMidpoint = try c.decodeIfPresent(Bool.self, forKey: .showMidpoint) ?? showMidpoint
        showExtensions = try c.decodeIfPresent(Bool.self, forKey: .showExtensions) ?? showExtensions
        showHistory = try c.decodeIfPresent(Bool.self, forKey: .showHistory) ?? showHistory
        showLabels = try c.decodeIfPresent(Bool.self, forKey: .showLabels) ?? showLabels
        boundaryHex = try c.decodeIfPresent(UInt32.self, forKey: .boundaryHex) ?? boundaryHex
        lineWidth = try c.decodeIfPresent(Double.self, forKey: .lineWidth) ?? lineWidth
        // Adopt the theme on legacy defaults without discarding an explicit color or width.
        followV3Style = try c.decodeIfPresent(Bool.self, forKey: .followV3Style)
            ?? (boundaryHex == Self.default.boundaryHex && lineWidth == Self.default.lineWidth)
    }
}

struct StructureRange: Equatable, Identifiable {
    let highTime: Double
    let high: Double
    let lowTime: Double
    let low: Double
    /// Close when the range becomes observable. Model tracking starts on the next bar.
    let readyTime: Double
    var invalidatedAt: Double? = nil
    var lowRetestTime: Double? = nil
    var highRetestTime: Double? = nil

    func isActive(at time: Double) -> Bool {
        readyTime <= time && (invalidatedAt.map { time < $0 } ?? true)
    }

    var id: String { "\(highTime)/\(lowTime)" }
    var midpoint: Double { low + (high - low) / 2 }
    var upper: Double { high + 0.618 * (high - low) }
    var lower: Double { low - 0.618 * (high - low) }
}

/// A directional impulse, its first material counter-swing and a close away from that swing.
/// All distances use the mean true range at the first extreme, frozen while the leg develops.
enum StructureRangeEngine {
    private static let length = 14
    static let flank = 2

    /// Fill hours not yet present in the native series. A partial bucket or a gap cannot close an hour.
    static func hourlyBars(native: [Candle], chart: [Candle], period: CandlePeriod, cutoff: Double) -> [Candle] {
        let hour = CandlePeriod.h1.seconds
        guard period.seconds < hour else { return [] }
        let count = Int(hour / period.seconds)
        var hours = [Double: Candle]()
        for bar in native where bar.time + hour <= cutoff && bar.confirmed && bar.isValid {
            hours[bar.time] = bar
        }
        for i in chart.indices {
            let first = chart[i]
            guard first.time + hour <= cutoff, i + count <= chart.count else { break }
            guard first.time.truncatingRemainder(dividingBy: hour) == 0, hours[first.time] == nil else { continue }
            let group = chart[i..<(i + count)]
            if group.enumerated().allSatisfy({ offset, bar in
                bar.confirmed && bar.isValid && bar.time == first.time + Double(offset) * period.seconds
            }) {
                hours[first.time] = Candle(time: first.time, open: first.open,
                    high: group.map(\.high).max()!, low: group.map(\.low).min()!,
                    close: chart[i + count - 1].close, volume: group.reduce(0) { $0 + $1.volume })
            }
        }
        return hours.values.sorted { $0.time < $1.time }
    }

    /// Reflect downward reactions so both directions use the same peak and pullback rules.
    private struct Leg {
        let first: Candle
        let fromLow: Bool
        let unit: Double
        var extreme: Candle?
        var pivot: Candle?

        func tip(_ bar: Candle) -> Double { fromLow ? bar.high : -bar.low }
        func shoulder(_ bar: Candle) -> Double {
            fromLow ? max(bar.open, bar.close) : -min(bar.open, bar.close)
        }

        mutating func advance(_ bars: [Candle], at i: Int, useLastTest: Bool, seconds: Double) -> StructureRange? {
            let bar = bars[i]
            if tip(bar) >= (extreme.map(tip) ?? -.infinity) {
                extreme = bar
                pivot = nil
            }
            let p = i - flank
            let turn = bars[p]
            guard turn.time > first.time, let peak = extreme else { return nil }

            // Only allow a later local turn in the same wick zone, never a drifting lower high.
            if turn.time == peak.time || (useLastTest && tip(turn) >= shoulder(peak)) {
                let price = tip(turn)
                if (p - flank..<p).allSatisfy({ tip(bars[$0]) <= price }),
                   (p + 1...i).allSatisfy({ tip(bars[$0]) < price }) {
                    pivot = turn
                }
            }
            guard let pivot,
                  tip(pivot) - (fromLow ? first.low : -first.high) >= 2 * unit,
                  tip(pivot) - (fromLow ? bar.close : -bar.close) >= unit else { return nil }

            let h = fromLow ? pivot : first
            let l = fromLow ? first : pivot
            return StructureRange(highTime: h.time, high: h.high, lowTime: l.time, low: l.low,
                                  readyTime: bar.time + seconds)
        }
    }

    /// The original first-leg detector only proposes prices. Its timestamp cannot start a model.
    static func candidates(candles: [Candle], period: CandlePeriod, cutoffTime: Double,
                        useLastTest: Bool = true) -> [StructureRange] {
        let seconds = period.seconds
        var result: [StructureRange] = []
        var rising: Leg?
        var falling: Leg?
        var start = 0
        for (i, bar) in candles.enumerated() {
            guard bar.isValid, bar.confirmed, bar.time + seconds <= cutoffTime else {
                if bar.time + seconds > cutoffTime { break }
                rising = nil
                falling = nil
                start = i + 1
                continue
            }
            if i > start, bar.time - candles[i - 1].time != seconds {
                rising = nil
                falling = nil
                start = i
            }
            guard i - start >= length else { continue }

            if let leg = rising, bar.low <= leg.first.low { rising = nil }
            if let leg = falling, bar.high >= leg.first.high { falling = nil }
            if let box = rising?.advance(candles, at: i, useLastTest: useLastTest, seconds: seconds) {
                result.append(box)
                rising = nil
            }
            if let box = falling?.advance(candles, at: i, useLastTest: useLastTest, seconds: seconds) {
                result.append(box)
                falling = nil
            }

            // The previous 14 bars define the breakout. Each new extreme must earn its own anchor.
            var priorHigh = -Double.infinity
            var priorLow = Double.infinity
            for j in i - length..<i {
                priorHigh = max(priorHigh, candles[j].high)
                priorLow = min(priorLow, candles[j].low)
            }
            let newLow = bar.low < priorLow
            let newHigh = bar.high > priorHigh
            guard newLow != newHigh else { continue } // No intrabar ordering for an outside bar.
            var sum = 0.0
            for j in i - length + 1...i {
                let previous = candles[j - 1].close
                sum += max(candles[j].high, previous) - min(candles[j].low, previous)
            }
            let unit = sum / Double(length)
            guard unit > 0 else { continue }
            if newLow, rising == nil, priorHigh - bar.low >= 4 * unit {
                rising = Leg(first: bar, fromLow: true, unit: unit)
            }
            if newHigh, falling == nil, bar.high - priorLow >= 4 * unit {
                falling = Leg(first: bar, fromLow: false, unit: unit)
            }
        }
        return result
    }
}

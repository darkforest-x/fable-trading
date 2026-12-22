import Foundation

/// Read-only 30-minute TPO profiles for native chart overlays.
/// Each source bar contributes one touch to every equal-price bin crossed by its high/low range.
struct SpikeTPOProfile: Equatable, Identifiable {
    enum MigrationDirection: String, Equatable {
        case up
        case down
        case overlap
    }

    struct Migration: Equatable {
        let direction: MigrationDirection
        let isForming: Bool
        let previousValueAreaLow: Double
        let previousValueAreaHigh: Double
        let currentValueAreaLow: Double
        let currentValueAreaHigh: Double
        let previousPOC: Double
        let currentPOC: Double

        var valueAreasOverlap: Bool {
            currentValueAreaLow <= previousValueAreaHigh && currentValueAreaHigh >= previousValueAreaLow
        }

        var pocChange: Double { currentPOC - previousPOC }
        var pocChangePercent: Double? {
            guard previousPOC > 0 else { return nil }
            return pocChange / previousPOC * 100
        }
    }

    struct SinglePrintRange: Equatable, Identifiable {
        let lowerBin: Int
        let upperBin: Int

        var id: String { "\(lowerBin)-\(upperBin)" }
    }

    let dayKey: String
    let startTime: Double
    let endTime: Double
    let lowPrice: Double
    let highPrice: Double
    let binCounts: [Int]
    let pocIndex: Int
    let valueAreaBins: ClosedRange<Int>
    let singlePrintRanges: [SinglePrintRange]
    let observedBars: Int
    let expectedBars: Int
    let hasGap: Bool
    let isForming: Bool
    let isComplete: Bool
    let migration: Migration?

    var id: String { dayKey }
    var binWidth: Double { highPrice > lowPrice ? (highPrice - lowPrice) / Double(binCounts.count) : 0 }
    var missingBars: Int { max(0, expectedBars - observedBars) }

    var pocPrice: Double {
        guard binCounts.indices.contains(pocIndex) else { return lowPrice }
        return binCenter(pocIndex)
    }

    var valueAreaLow: Double { binLowerEdge(valueAreaBins.lowerBound) }
    var valueAreaHigh: Double { binUpperEdge(valueAreaBins.upperBound) }
    var valueAreaMidpoint: Double { (valueAreaLow + valueAreaHigh) / 2 }

    func binLowerEdge(_ index: Int) -> Double {
        guard highPrice > lowPrice else { return lowPrice }
        return lowPrice + (highPrice - lowPrice) * Double(index) / Double(binCounts.count)
    }

    func binUpperEdge(_ index: Int) -> Double {
        guard highPrice > lowPrice else { return highPrice }
        return lowPrice + (highPrice - lowPrice) * Double(index + 1) / Double(binCounts.count)
    }

    func binCenter(_ index: Int) -> Double {
        (binLowerEdge(index) + binUpperEdge(index)) / 2
    }
}

enum SpikeTPOProfileEngine {
    static let sourcePeriodSeconds = 30 * 60.0
    static let binCount = 80
    static let valueAreaFraction = 0.70
    static let newYorkTimeZoneID = "America/New_York"

    /// Aggregates exact, contiguous lower-timeframe bars into closed 30-minute bars.
    /// Incomplete buckets are omitted so a missing sub-bar is never interpolated.
    static func aggregateCompleteThirtyMinuteBars(from finerBars: [Candle], sourcePeriod: CandlePeriod) -> [Candle] {
        let sourceSeconds = sourcePeriod.seconds
        guard sourceSeconds > 0, sourceSeconds < sourcePeriodSeconds else { return [] }
        let ratio = sourcePeriodSeconds / sourceSeconds
        let barsPerBlock = Int(ratio.rounded())
        guard barsPerBlock > 0, abs(Double(barsPerBlock) * sourceSeconds - sourcePeriodSeconds) < 0.001 else { return [] }

        var unique: [Double: Candle] = [:]
        for bar in finerBars where bar.isValid && bar.confirmed && isAligned(bar.time, to: sourceSeconds) {
            unique[bar.time] = bar
        }
        let sorted = unique.values.sorted { $0.time < $1.time }
        var buckets: [Double: [Candle]] = [:]
        for bar in sorted {
            let bucket = floor(bar.time / sourcePeriodSeconds) * sourcePeriodSeconds
            buckets[bucket, default: []].append(bar)
        }

        return buckets.keys.sorted().compactMap { bucket in
            guard let source = buckets[bucket], source.count == barsPerBlock,
                  let first = source.first, let last = source.last else { return nil }
            for index in source.indices {
                let expectedTime = bucket + Double(index) * sourceSeconds
                guard abs(source[index].time - expectedTime) < 0.001 else { return nil }
            }
            return Candle(
                time: bucket,
                open: first.open,
                high: source.reduce(first.high) { max($0, $1.high) },
                low: source.reduce(first.low) { min($0, $1.low) },
                close: last.close,
                volume: source.reduce(0) { $0 + $1.volume },
                confirmed: true
            )
        }
    }

    /// Builds profiles only from complete, confirmed 30-minute bars visible at `cutoffTime`.
    /// A nil cutoff means the current wall-clock time. Bars after the cutoff are ignored before
    /// any profile or migration is calculated, so historical replay cannot see future TPOs.
    static func profiles(from sourceBars: [Candle], cutoffTime: Double? = nil) -> [SpikeTPOProfile] {
        let cutoff = cutoffTime ?? Date().timeIntervalSince1970
        guard cutoff.isFinite, cutoff > 0 else { return [] }

        var uniqueBars: [Double: Candle] = [:]
        for bar in sourceBars where bar.isValid && bar.confirmed {
            let end = bar.time + sourcePeriodSeconds
            guard end <= cutoff + 0.001 else { continue }
            guard isAligned(bar.time, to: sourcePeriodSeconds) else { continue }
            uniqueBars[bar.time] = bar
        }
        let bars = uniqueBars.values.sorted { $0.time < $1.time }
        guard !bars.isEmpty else { return [] }

        let calendar = newYorkCalendar()
        var grouped: [String: (start: Date, end: Date, bars: [Candle])] = [:]
        for bar in bars {
            let date = Date(timeIntervalSince1970: bar.time)
            guard let interval = calendar.dateInterval(of: .day, for: date) else { continue }
            let key = dayKey(for: interval.start, calendar: calendar)
            var day = grouped[key] ?? (interval.start, interval.end, [])
            day.bars.append(bar)
            grouped[key] = day
        }

        let orderedDays = grouped.sorted { $0.value.start < $1.value.start }
        var built: [SpikeTPOProfile] = []
        built.reserveCapacity(orderedDays.count)

        for (key, day) in orderedDays {
            let dayStart = day.start.timeIntervalSince1970
            let dayEnd = day.end.timeIntervalSince1970
            let isForming = cutoff < dayEnd
            let elapsedEnd = min(cutoff, dayEnd)
            let elapsedSeconds = max(0, elapsedEnd - dayStart)
            let expectedBars = min(
                Int(((dayEnd - dayStart) / sourcePeriodSeconds).rounded()),
                Int((elapsedSeconds / sourcePeriodSeconds).rounded(.down))
            )
            let dayBars = day.bars.sorted { $0.time < $1.time }
            let hasGap = dayBars.count != expectedBars
            guard let first = dayBars.first else { continue }
            let low = dayBars.reduce(first.low) { min($0, $1.low) }
            let high = dayBars.reduce(first.high) { max($0, $1.high) }
            let counts = binCounts(for: dayBars, low: low, high: high)
            guard let poc = pointOfControl(in: counts),
                  let valueArea = valueArea(in: counts, around: poc) else { continue }
            let isComplete = !isForming && !hasGap && dayBars.count == expectedBars

            let priorComplete = built.last(where: {
                $0.isComplete && abs($0.endTime - dayStart) < 1
            })
            let migration: SpikeTPOProfile.Migration? = {
                guard let priorComplete, !hasGap else { return nil }
                let priorLow = priorComplete.valueAreaLow
                let priorHigh = priorComplete.valueAreaHigh
                let currentLow = edge(low: low, high: high, bin: valueArea.lowerBound, upper: false)
                let currentHigh = edge(low: low, high: high, bin: valueArea.upperBound, upper: true)
                let direction: SpikeTPOProfile.MigrationDirection
                if currentLow > priorHigh {
                    direction = .up
                } else if currentHigh < priorLow {
                    direction = .down
                } else {
                    direction = .overlap
                }
                return .init(
                    direction: direction,
                    isForming: isForming,
                    previousValueAreaLow: priorLow,
                    previousValueAreaHigh: priorHigh,
                    currentValueAreaLow: currentLow,
                    currentValueAreaHigh: currentHigh,
                    previousPOC: priorComplete.pocPrice,
                    currentPOC: priceForBin(poc, low: low, high: high)
                )
            }()

            built.append(SpikeTPOProfile(
                dayKey: key,
                startTime: dayStart,
                endTime: dayEnd,
                lowPrice: low,
                highPrice: high,
                binCounts: counts,
                pocIndex: poc,
                valueAreaBins: valueArea,
                singlePrintRanges: hasGap ? [] : internalSinglePrintRanges(in: counts),
                observedBars: dayBars.count,
                expectedBars: expectedBars,
                hasGap: hasGap,
                isForming: isForming,
                isComplete: isComplete,
                migration: migration
            ))

        }
        return built
    }

    /// Maps each bar's inclusive low/high range into 80 equal-price bins and adds one TPO per bin.
    static func binCounts(for bars: [Candle], low: Double, high: Double) -> [Int] {
        guard low.isFinite, high.isFinite, high > low else {
            var counts = Array(repeating: 0, count: binCount)
            if !bars.isEmpty { counts[(binCount - 1) / 2] = bars.count }
            return counts
        }
        var counts = Array(repeating: 0, count: binCount)
        for bar in bars {
            let lower = binIndex(for: bar.low, low: low, high: high)
            let upper = binIndex(for: bar.high, low: low, high: high)
            guard lower <= upper else { continue }
            for index in lower...upper { counts[index] += 1 }
        }
        return counts
    }

    /// Selects the most active bin, resolving ties toward the profile midpoint and then lower price.
    static func pointOfControl(in counts: [Int]) -> Int? {
        guard !counts.isEmpty, let maximum = counts.max(), maximum > 0 else { return nil }
        let center = Double(counts.count - 1) / 2
        return counts.indices
            .filter { counts[$0] == maximum }
            .min {
                let leftDistance = abs(Double($0) - center)
                let rightDistance = abs(Double($1) - center)
                if abs(leftDistance - rightDistance) > 1e-9 { return leftDistance < rightDistance }
                return $0 < $1
            }
    }

    /// Expands the 70% value area from the POC. Greater adjacent TPO count wins; ties expand upward.
    static func valueArea(in counts: [Int], around poc: Int, fraction: Double = valueAreaFraction) -> ClosedRange<Int>? {
        guard counts.indices.contains(poc), counts[poc] > 0, fraction > 0, fraction <= 1 else { return nil }
        let total = counts.reduce(0, +)
        guard total > 0 else { return nil }
        let target = Int(ceil(Double(total) * fraction))
        var lower = poc
        var upper = poc
        var included = counts[poc]
        while included < target && (lower > counts.startIndex || upper < counts.index(before: counts.endIndex)) {
            let lowerCount = lower > counts.startIndex ? counts[lower - 1] : -1
            let upperCount = upper < counts.index(before: counts.endIndex) ? counts[upper + 1] : -1
            if upperCount >= lowerCount {
                upper += 1
                included += counts[upper]
            } else {
                lower -= 1
                included += counts[lower]
            }
        }
        return lower...upper
    }

    /// Returns only interior runs of single-print bins; extreme low/high tails are excluded.
    static func internalSinglePrintRanges(in counts: [Int]) -> [SpikeTPOProfile.SinglePrintRange] {
        guard counts.count > 2 else { return [] }
        guard let firstRepeated = counts.firstIndex(where: { $0 >= 2 }),
              let lastRepeated = counts.lastIndex(where: { $0 >= 2 }),
              firstRepeated < lastRepeated else { return [] }
        let singleIndices = counts.indices.filter {
            $0 > firstRepeated && $0 < lastRepeated && counts[$0] == 1
        }
        guard !singleIndices.isEmpty else { return [] }
        var runs: [ClosedRange<Int>] = []
        var start = singleIndices[0]
        var end = start
        for index in singleIndices.dropFirst() {
            if index == end + 1 {
                end = index
            } else {
                runs.append(start...end)
                start = index
                end = index
            }
        }
        runs.append(start...end)
        return runs.map { .init(lowerBin: $0.lowerBound, upperBin: $0.upperBound) }
    }

    private static func isAligned(_ time: Double, to period: Double) -> Bool {
        let offset = time.truncatingRemainder(dividingBy: period)
        return min(abs(offset), abs(period - offset)) < 0.001
    }

    private static func binIndex(for price: Double, low: Double, high: Double) -> Int {
        guard price.isFinite, low.isFinite, high.isFinite, high > low else { return (binCount - 1) / 2 }
        let scale = 10_000_000_000.0
        let lowValue = (low * scale).rounded()
        let highValue = (high * scale).rounded()
        let priceValue = (price * scale).rounded()
        let safeIntegerLimit = Double(Int64.max / 4)
        guard lowValue.isFinite, highValue.isFinite, priceValue.isFinite,
              abs(lowValue) < safeIntegerLimit, abs(highValue) < safeIntegerLimit,
              abs(priceValue) < safeIntegerLimit else {
            let ratio = (price - low) / (high - low)
            guard ratio.isFinite else { return (binCount - 1) / 2 }
            if ratio >= 1 { return binCount - 1 }
            if ratio <= 0 { return 0 }
            return max(0, min(binCount - 1, Int(floor(ratio * Double(binCount)))))
        }
        let scaledLow = Int64(lowValue)
        let scaledHigh = Int64(highValue)
        let scaledPrice = Int64(priceValue)
        let range = scaledHigh - scaledLow
        guard range > 0 else { return (binCount - 1) / 2 }
        if scaledPrice >= scaledHigh { return binCount - 1 }
        let offset = max(0, scaledPrice - scaledLow)
        let (numerator, overflow) = offset.multipliedReportingOverflow(by: Int64(binCount))
        guard !overflow else {
            let ratio = Double(offset) / Double(range)
            return max(0, min(binCount - 1, Int(floor(ratio * Double(binCount)))))
        }
        return max(0, min(binCount - 1, Int(numerator / range)))
    }

    private static func priceForBin(_ index: Int, low: Double, high: Double) -> Double {
        guard high > low else { return low }
        let width = (high - low) / Double(binCount)
        return low + (Double(index) + 0.5) * width
    }

    private static func newYorkCalendar() -> Calendar {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: newYorkTimeZoneID) ?? TimeZone(secondsFromGMT: -5 * 3600)!
        return calendar
    }

    private static func dayKey(for start: Date, calendar: Calendar) -> String {
        let parts = calendar.dateComponents([.year, .month, .day], from: start)
        return String(format: "%04d-%02d-%02d", parts.year ?? 0, parts.month ?? 0, parts.day ?? 0)
    }

    private static func edge(low: Double, high: Double, bin: Int, upper: Bool) -> Double {
        guard high > low else { return low }
        let edgeIndex = bin + (upper ? 1 : 0)
        return low + (high - low) * Double(edgeIndex) / Double(binCount)
    }
}

import XCTest
@testable import SpikeDesktop

final class SpikeTPOProfileTests: XCTestCase {
    func testEachThirtyMinuteRangeAddsOneTouchPerEqualPriceBin() throws {
        let start = try dayStart("2026-06-01")
        let bars = dayBars(start: start, count: 48) { index in
            index < 24 ? (100, 120) : (110, 130)
        }

        let profile = try XCTUnwrap(SpikeTPOProfileEngine.profiles(from: bars, cutoffTime: start + 86_400).first)

        XCTAssertEqual(profile.binCounts.count, 80)
        XCTAssertEqual(profile.observedBars, 48)
        XCTAssertEqual(profile.expectedBars, 48)
        XCTAssertTrue(profile.isComplete)
        XCTAssertFalse(profile.hasGap)
        XCTAssertEqual(profile.binCounts[0], 24)
        XCTAssertEqual(profile.binCounts[39], 48)
        XCTAssertEqual(profile.binCounts[79], 24)
    }

    func testPointOfControlTiePrefersMiddleThenLowerPrice() {
        var counts = Array(repeating: 0, count: 80)
        counts[10] = 6
        counts[39] = 7
        counts[40] = 7
        counts[41] = 7

        XCTAssertEqual(SpikeTPOProfileEngine.pointOfControl(in: counts), 39)
    }

    func testValueAreaExpandsFromPOCAndBreaksEqualCountsUpward() {
        let counts = Array(repeating: 48, count: 80)

        XCTAssertEqual(SpikeTPOProfileEngine.valueArea(in: counts, around: 39), 24...79)
    }

    func testExactPriceBoundariesUseLeftClosedBinsAndHighestPriceUsesBin79() {
        let bars = [
            Candle(time: 1, open: 0.30, high: 0.30, low: 0.30, close: 0.30),
            Candle(time: 2, open: 0.37, high: 0.37, low: 0.37, close: 0.37),
        ]

        let counts = SpikeTPOProfileEngine.binCounts(for: bars, low: 0.29, high: 0.37)

        XCTAssertEqual(counts[10], 1)
        XCTAssertEqual(counts[79], 1)
        XCTAssertEqual(counts.reduce(0, +), 2)
    }

    func testExtremeFinitePricesDoNotTrapDuringBinIndexConversion() {
        let price = 1e100
        let bar = Candle(time: 1, open: price, high: price, low: price, close: price)

        let counts = SpikeTPOProfileEngine.binCounts(for: [bar], low: 1, high: price)

        XCTAssertEqual(counts[79], 1)
        XCTAssertEqual(counts.reduce(0, +), 1)
    }

    func testSinglePrintRangesExcludeOnlyExtremeTailRuns() {
        let counts = [1, 3, 1, 1, 2, 1, 0, 1, 3, 1]

        XCTAssertEqual(
            SpikeTPOProfileEngine.internalSinglePrintRanges(in: counts),
            [
                .init(lowerBin: 2, upperBin: 3),
                .init(lowerBin: 5, upperBin: 5),
                .init(lowerBin: 7, upperBin: 7),
            ]
        )
    }

    func testThirtyMinuteAggregationSkipsIncompleteFifteenMinuteBuckets() {
        let start = 1_780_000_200.0
        let complete = (0..<4).map { index in
            Candle(
                time: start + Double(index) * 900,
                open: 10 + Double(index),
                high: 12 + Double(index),
                low: 9 + Double(index),
                close: 11 + Double(index),
                volume: 2,
                confirmed: true
            )
        }

        let aggregated = SpikeTPOProfileEngine.aggregateCompleteThirtyMinuteBars(from: complete, sourcePeriod: .m15)
        let withMissingSubBar = SpikeTPOProfileEngine.aggregateCompleteThirtyMinuteBars(
            from: complete.filter { $0.time != start + 900 },
            sourcePeriod: .m15
        )

        XCTAssertEqual(aggregated.count, 2)
        XCTAssertEqual(aggregated[0].high, 13)
        XCTAssertEqual(aggregated[0].low, 9)
        XCTAssertEqual(aggregated[0].volume, 4)
        XCTAssertEqual(withMissingSubBar.count, 1)
        XCTAssertEqual(withMissingSubBar[0].time, start + 1_800)
    }

    func testNewYorkCalendarHandlesTwentyFiveHourDSTDay() throws {
        let start = try dayStart("2026-11-01")
        let bars = dayBars(start: start, count: 50) { _ in (100, 110) }

        let profile = try XCTUnwrap(SpikeTPOProfileEngine.profiles(from: bars, cutoffTime: start + 25 * 3_600).first)

        XCTAssertEqual(profile.expectedBars, 50)
        XCTAssertEqual(profile.observedBars, 50)
        XCTAssertTrue(profile.isComplete)
    }

    func testReplayCutoffExcludesLaterTPOsAndMarksCurrentDayForming() throws {
        let start = try dayStart("2026-06-01")
        let bars = dayBars(start: start, count: 48) { index in
            index == 47 ? (100, 200) : (100, 101)
        }
        let cutoff = start + 24 * SpikeTPOProfileEngine.sourcePeriodSeconds

        let profile = try XCTUnwrap(SpikeTPOProfileEngine.profiles(from: bars, cutoffTime: cutoff).first)

        XCTAssertEqual(profile.observedBars, 24)
        XCTAssertEqual(profile.expectedBars, 24)
        XCTAssertEqual(profile.highPrice, 101)
        XCTAssertFalse(profile.hasGap)
        XCTAssertTrue(profile.isForming)
        XCTAssertFalse(profile.isComplete)
    }

    func testValueAreaMigrationUsesOnlyConsecutiveNewYorkDaysAndMarksForming() throws {
        let firstDay = try dayStart("2026-06-01")
        let secondDay = try dayStart("2026-06-02")
        let thirdDay = try dayStart("2026-06-03")
        let first = dayBars(start: firstDay, count: 48) { _ in (100, 110) }
        let second = dayBars(start: secondDay, count: 48) { _ in (120, 130) }
        let third = dayBars(start: thirdDay, count: 8) { _ in (140, 150) }
        let bars = first + second + third

        let profiles = SpikeTPOProfileEngine.profiles(from: bars, cutoffTime: thirdDay + 8 * 1_800)

        XCTAssertEqual(profiles.count, 3)
        XCTAssertEqual(profiles[1].migration?.direction, .up)
        XCTAssertFalse(profiles[1].migration?.isForming ?? true)
        XCTAssertEqual(profiles[2].migration?.direction, .up)
        XCTAssertTrue(profiles[2].migration?.isForming ?? false)
        XCTAssertTrue(profiles[2].isForming)
        XCTAssertFalse(profiles[2].migration?.valueAreasOverlap ?? true)
        XCTAssertGreaterThan(profiles[2].migration?.pocChange ?? 0, 0)
        XCTAssertGreaterThan(profiles[2].migration?.pocChangePercent ?? 0, 0)
    }

    func testMigrationDoesNotBridgeAnIncompleteIntermediateDay() throws {
        let firstDay = try dayStart("2026-06-01")
        let secondDay = try dayStart("2026-06-02")
        let thirdDay = try dayStart("2026-06-03")
        let first = dayBars(start: firstDay, count: 48) { _ in (100, 110) }
        let second = dayBars(start: secondDay, count: 48) { _ in (120, 130) }
            .enumerated()
            .filter { $0.offset != 17 }
            .map(\.element)
        let third = dayBars(start: thirdDay, count: 48) { _ in (140, 150) }

        let profiles = SpikeTPOProfileEngine.profiles(from: first + second + third, cutoffTime: thirdDay + 86_400)

        XCTAssertEqual(profiles.count, 3)
        XCTAssertTrue(profiles[1].hasGap)
        XCTAssertNil(profiles[1].migration)
        XCTAssertNil(profiles[2].migration)
    }

    func testMissingThirtyMinuteBarIsReportedAsGapAndCannotCompleteProfile() throws {
        let start = try dayStart("2026-06-01")
        let bars = dayBars(start: start, count: 48) { _ in (100, 110) }
            .enumerated()
            .filter { $0.offset != 17 }
            .map(\.element)

        let profile = try XCTUnwrap(SpikeTPOProfileEngine.profiles(from: bars, cutoffTime: start + 86_400).first)

        XCTAssertEqual(profile.observedBars, 47)
        XCTAssertEqual(profile.expectedBars, 48)
        XCTAssertTrue(profile.hasGap)
        XCTAssertFalse(profile.isComplete)
        XCTAssertNil(profile.migration)
    }

    func testUnconfirmedAndMisalignedBarsAreNotCountedAsClosedThirtyMinuteData() throws {
        let start = try dayStart("2026-06-01")
        var bars = dayBars(start: start, count: 48) { _ in (100, 110) }
        bars[1] = Candle(time: bars[1].time, open: 100, high: 110, low: 100, close: 110, confirmed: false)
        bars[2] = Candle(time: bars[2].time + 60, open: 100, high: 110, low: 100, close: 110)

        let profile = try XCTUnwrap(SpikeTPOProfileEngine.profiles(from: bars, cutoffTime: start + 86_400).first)

        XCTAssertEqual(profile.observedBars, 46)
        XCTAssertTrue(profile.hasGap)
        XCTAssertFalse(profile.isComplete)
    }

    private func dayStart(_ key: String) throws -> Double {
        let parts = key.split(separator: "-").compactMap { Int($0) }
        guard parts.count == 3 else { throw TestDateError.invalidDate }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = try XCTUnwrap(TimeZone(identifier: "America/New_York"))
        var components = DateComponents()
        components.year = parts[0]
        components.month = parts[1]
        components.day = parts[2]
        components.hour = 12
        guard let date = calendar.date(from: components),
              let interval = calendar.dateInterval(of: .day, for: date) else {
            throw TestDateError.invalidDate
        }
        return interval.start.timeIntervalSince1970
    }

    private func dayBars(start: Double, count: Int, range: (Int) -> (Double, Double)) -> [Candle] {
        (0..<count).map { index in
            let (low, high) = range(index)
            return Candle(
                time: start + Double(index) * SpikeTPOProfileEngine.sourcePeriodSeconds,
                open: low,
                high: high,
                low: low,
                close: high,
                confirmed: true
            )
        }
    }

    private enum TestDateError: Error {
        case invalidDate
    }
}

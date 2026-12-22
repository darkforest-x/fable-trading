import SwiftUI
import XCTest
@testable import SpikeDesktop

final class StructureRangeTests: XCTestCase {
    struct Example: Decodable {
        let period: CandlePeriod
        let nativeBar: String
        let timeHigh, high, timeLow, low, ready: Double
        let bars: [[Double]]

        var candles: [Candle] {
            bars.map { Candle(time: $0[0], open: $0[1], high: $0[2], low: $0[3], close: $0[4], volume: $0[5]) }
        }

        var expected: StructureRange {
            StructureRange(highTime: timeHigh, high: high, lowTime: timeLow, low: low, readyTime: ready)
        }
    }

    func examples() throws -> [Example] {
        struct Fixture: Decodable { let cases: [Example] }
        let url = try XCTUnwrap(Bundle(for: Self.self).url(forResource: "StructureETH", withExtension: "json"))
        return try JSONDecoder().decode(Fixture.self, from: Data(contentsOf: url)).cases
    }

    private func retimedHourlyBars(from item: Example) -> [Candle] {
        item.candles.enumerated().map { index, bar in
            Candle(time: 1_699_999_200 + Double(index) * CandlePeriod.h1.seconds,
                   open: bar.open / 1_000, high: bar.high / 1_000,
                   low: bar.low / 1_000, close: bar.close / 1_000,
                   volume: bar.volume, confirmed: bar.confirmed)
        }
    }

    private func quarterHourBars(from hourly: [Candle]) -> [Candle] {
        hourly.flatMap { bar in
            (0..<4).map { part in
                Candle(time: bar.time + Double(part) * CandlePeriod.m15.seconds,
                       open: bar.open, high: bar.high, low: bar.low, close: bar.close,
                       volume: bar.volume / 4, confirmed: bar.confirmed)
            }
        }
    }

    func testOriginalHandDrawnCandidatesAndEveryReplayPrefix() throws {
        let fixtures = try examples()
        XCTAssertEqual(fixtures.map(\.period), [.m5, .m15, .h12])
        for item in fixtures {
            let bars = item.candles
            let step = item.period.seconds
            XCTAssertEqual(item.nativeBar, item.period.nativeBar)
            XCTAssertTrue(bars.allSatisfy { $0.isValid && $0.confirmed })
            XCTAssertTrue(zip(bars, bars.dropFirst()).allSatisfy { $1.time - $0.time == step })
            let ranges = StructureRangeEngine.candidates(candles: bars, period: item.period, cutoffTime: .infinity)
            XCTAssertEqual(ranges.filter { $0.id == item.expected.id }, [item.expected])
            XCTAssertGreaterThan(try XCTUnwrap(ranges.last).readyTime, item.ready)
            for i in bars.indices {
                let time = bars[i].time + step
                let wanted = ranges.filter { $0.readyTime <= time }
                let prefix = StructureRangeEngine.candidates(candles: Array(bars[...i]), period: item.period, cutoffTime: time)
                XCTAssertEqual(prefix, wanted)
                XCTAssertEqual(StructureRangeOverlay.lastReady(in: ranges, at: time), wanted.indices.last)
            }
            XCTAssertEqual(StructureRangeEngine.candidates(candles: bars, period: item.period,
                                                       cutoffTime: item.ready).last, item.expected)
            XCTAssertFalse(StructureRangeEngine.candidates(candles: bars, period: item.period,
                                                       cutoffTime: item.ready - 0.001).contains(item.expected))
            XCTAssertEqual(item.expected.midpoint, (item.high + item.low) / 2, accuracy: 1e-9)
            XCTAssertEqual(item.expected.upper, item.low + (item.high - item.low) * 1.618, accuracy: 1e-9)
            XCTAssertEqual(item.expected.lower, item.high - (item.high - item.low) * 1.618, accuracy: 1e-9)
        }
    }

    func testLastWickTestDiffersFromHighestWick() throws {
        let row = try XCTUnwrap(examples().first)
        let extreme = try XCTUnwrap(StructureRangeEngine.candidates(candles: row.candles, period: .m5,
            cutoffTime: row.ready, useLastTest: false).last)
        XCTAssertEqual(extreme.high, 1393.50)
        XCTAssertEqual(extreme.highTime, row.timeHigh - 4 * 300)
        XCTAssertEqual(extreme.low, row.low)
        XCTAssertEqual(row.high, 1393.45)
    }

    func testMissingOrUnconfirmedCandlesCannotBridgeASetup() throws {
        for item in try examples() {
            var bars = item.candles
            let i = try XCTUnwrap(bars.firstIndex { $0.time + item.period.seconds == item.ready })
            bars[i].confirmed = false
            XCTAssertFalse(StructureRangeEngine.candidates(candles: bars, period: item.period,
                                                       cutoffTime: .infinity).contains(item.expected))
            bars[i].confirmed = true
            bars.remove(at: i - 1)
            XCTAssertFalse(StructureRangeEngine.candidates(candles: bars, period: item.period,
                                                       cutoffTime: .infinity).contains(item.expected))
        }
    }

    // Clock invariance check only. Re-time the same price path without claiming market data for other periods.
    func testRelativeStructureDoesNotUseCalendarOrPeriodSpecificPrices() throws {
        let item = try XCTUnwrap(examples().last)
        let source = item.candles
        let high = try XCTUnwrap(source.firstIndex { $0.time == item.timeHigh })
        let low = try XCTUnwrap(source.firstIndex { $0.time == item.timeLow })
        for period in [CandlePeriod.m1, .m3, .m5, .m15, .h1, .h4, .h8, .h12] {
            let bars = source.enumerated().map { i, b in
                Candle(time: 1_700_000_000 + Double(i) * period.seconds, open: b.open / 1000,
                       high: b.high / 1000, low: b.low / 1000, close: b.close / 1000)
            }
            let result = StructureRangeEngine.candidates(candles: bars, period: period, cutoffTime: .infinity)
            XCTAssertTrue(result.contains { $0.highTime == bars[high].time && $0.lowTime == bars[low].time })
        }
    }

    func testRealETHRequiresTwoRetestsAndNeverBackdatesTheResult() throws {
        for row in try examples() {
            let bars = row.candles
            let ranges = StructureRangeEngine.compute(candles: bars, period: row.period, cutoffTime: .infinity)
            let original = ranges.first { $0.id == row.expected.id }
            switch row.period {
            case .m5:
                // The first leg broke down before a complete return to the upper edge.
                XCTAssertNil(original)
            case .m15:
                let box = try XCTUnwrap(original)
                XCTAssertEqual(box.lowRetestTime, 1_796_786_100)
                XCTAssertEqual(box.highRetestTime, 1_796_799_600)
                XCTAssertEqual(box.readyTime, 1_796_802_300)
                XCTAssertEqual(box.invalidatedAt, 1_796_820_300)
            case .h12:
                let box = try XCTUnwrap(original)
                XCTAssertEqual(box.highRetestTime, 1_787_572_800)
                XCTAssertEqual(box.lowRetestTime, 1_788_307_200)
                XCTAssertEqual(box.readyTime, 1_788_436_800)
                XCTAssertEqual(box.invalidatedAt, 1_789_819_200)
            default:
                XCTFail("Unexpected fixture")
            }
            checkReplayPrefixes(row, ranges: ranges, mode: .bothSides)
        }
    }

    private func checkReplayPrefixes(_ row: Example, ranges: [StructureRange], mode: StructureConfirmationMode) {
        let bars = row.candles
        for i in bars.indices {
            let time = bars[i].time + row.period.seconds
            let expected = ranges.filter { $0.readyTime <= time }.map { range in
                var visible = range
                if let end = range.invalidatedAt, end > time { visible.invalidatedAt = nil }
                return visible
            }
            let prefix = StructureRangeEngine.compute(candles: Array(bars[...i]), period: row.period,
                                                       cutoffTime: time, confirmationMode: mode)
            XCTAssertEqual(prefix, expected)
            XCTAssertEqual(StructureRangeEngine.compute(candles: bars, period: row.period,
                                                         cutoffTime: time, confirmationMode: mode), prefix)
        }
    }

    func testFormingCloseCannotConfirmOrInvalidateAndGapsCannotConnectRetests() throws {
        let item = try XCTUnwrap(examples().first { $0.period == .m15 })
        let bars = item.candles
        func boxes(_ source: [Candle]) -> [StructureRange] {
            StructureRangeEngine.compute(candles: source, period: item.period, cutoffTime: .infinity)
        }
        let range = try XCTUnwrap(boxes(bars).first { $0.id == item.expected.id })
        let end = try XCTUnwrap(range.invalidatedAt)
        for time in [range.readyTime, end] {
            var prefix = bars.filter { $0.time < time }
            let before = boxes(Array(prefix.dropLast()))
            XCTAssertNotEqual(boxes(prefix), before)
            prefix[prefix.count - 1].confirmed = false
            XCTAssertEqual(boxes(prefix), before)
        }
        let lowTest = try XCTUnwrap(range.lowRetestTime)
        let missing = bars.filter { $0.time != lowTest + item.period.seconds }
        XCTAssertFalse(boxes(missing).contains { $0.id == range.id })
    }

    @MainActor
    func testPinnedRangeAcrossReplayPeriodAndWorkspaceRestoration() throws {
        let item = try XCTUnwrap(examples().first { $0.period == .m15 })
        let tab = ChartTabState(symbol: "ETH-USDT-SWAP", period: item.period)
        tab.indicatorSettings.structureRange.fixedH1OnLowerPeriods = false
        tab.overlayConfig.showPlaybookModelsV4 = true
        tab.barReplayActive = true
        tab.barReplaySourceCandles = item.candles
        func seek(_ edge: Double) {
            tab.barReplayCursorTime = edge
            tab.updateStructureRanges(bars: tab.visibleCandles, now: .infinity)
        }
        let ready = 1_796_802_300.0
        let expires = 1_796_820_300.0
        seek(ready)
        let box = try XCTUnwrap(tab.displayedStructureRanges.last)
        XCTAssertEqual(box.id, item.expected.id)
        XCTAssertNil(box.invalidatedAt)
        XCTAssertEqual(tab.activePlaybookSnapshot.liveRadar?.rangeKey, box.id)
        XCTAssertTrue(tab.activePlaybookSnapshot.annotations.isEmpty)
        tab.pinnedStructureID = box.id
        seek(ready - item.period.seconds)
        XCTAssertTrue(tab.displayedStructureRanges.isEmpty)
        XCTAssertNil(tab.activePlaybookSnapshot.liveRadar)
        XCTAssertTrue(tab.activePlaybookSnapshot.annotations.isEmpty)
        seek(expires - item.period.seconds)
        XCTAssertEqual(tab.displayedStructureRanges, [box])
        XCTAssertEqual(tab.activePlaybookSnapshot.liveRadar?.rangeKey, box.id)
        seek(expires)
        let expired = try XCTUnwrap(tab.displayedStructureRanges.last)
        XCTAssertEqual(expired.invalidatedAt, expires)
        XCTAssertTrue(expired.isActive(at: expires - 1))
        XCTAssertFalse(expired.isActive(at: expires))
        XCTAssertNil(tab.activePlaybookSnapshot.liveRadar)
        let history = tab.activePlaybookSnapshot.annotations
        XCTAssertTrue(history.allSatisfy { $0.rangeKey == box.id && $0.originTime >= ready && !$0.isLiveRange })
        seek(item.candles.last!.time + item.period.seconds)
        XCTAssertNil(tab.activePlaybookSnapshot.liveRadar)
        XCTAssertEqual(tab.activePlaybookSnapshot.annotations, history)
        tab.period = .h4
        XCTAssertNil(tab.pinnedStructureID)
        tab.period = item.period
        tab.symbol = "BTC-USDT-SWAP"
        XCTAssertNil(tab.pinnedStructureID)
        tab.symbol = "ETH-USDT-SWAP"
        XCTAssertEqual(tab.pinnedStructureID, box.id)
        let restored = try JSONDecoder().decode(ChartOverlayConfig.self, from: JSONEncoder().encode(tab.overlayConfig))
        XCTAssertEqual(restored, tab.overlayConfig)
        let legacy = try JSONEncoder().encode(ChartOverlayConfig(showMonthFib: false, showMondayFib: false))
        let old = try JSONDecoder().decode(ChartOverlayConfig.self, from: legacy)
        XCTAssertFalse(old.showPlaybookModelsV4 || old.showMondayFib || old.showMonthFib)
        let settings = try JSONDecoder().decode(IndicatorSettings.self, from: Data("{}".utf8))
        XCTAssertEqual(settings.structureRange, .default)
        tab.pinnedStructureID = nil
        XCTAssertNil(tab.activePlaybookSnapshot.liveRadar)
        seek(ready)
        XCTAssertEqual(tab.activePlaybookSnapshot.liveRadar?.rangeKey, box.id)
        tab.overlayConfig.showPlaybookModelsV4 = false
        XCTAssertTrue(tab.displayedStructureRanges.isEmpty)
    }

    @MainActor
    func testCorrectedInteriorBarInvalidatesCachedStructure() throws {
        let item = try XCTUnwrap(examples().first { $0.period == .m15 })
        let tab = ChartTabState(period: item.period)
        tab.indicatorSettings.structureRange.fixedH1OnLowerPeriods = false
        tab.overlayConfig.showPlaybookModelsV4 = true
        var bars = item.candles.filter { $0.time < 1_796_802_300 }
        tab.updateStructureRanges(bars: bars, now: .infinity)
        let original = try XCTUnwrap(tab.structureRanges.last)
        let index = try XCTUnwrap(bars.firstIndex { $0.time == original.lowRetestTime })
        bars[index].confirmed = false
        tab.updateStructureRanges(bars: bars, now: .infinity)
        XCTAssertFalse(tab.structureRanges.contains(original))
        XCTAssertNil(tab.activePlaybookSnapshot.liveRadar)
        bars[index].confirmed = true
        tab.updateStructureRanges(bars: bars, now: .infinity)
        XCTAssertEqual(tab.structureRanges.last, original)
        tab.pinnedStructureID = original.id
        tab.indicatorSettings.structureRange.useLastTest = false
        tab.updateStructureRanges(bars: bars, now: .infinity)
        XCTAssertNil(tab.pinnedStructureID)
        tab.indicatorSettings.structureRange.useLastTest = true
        tab.updateStructureRanges(bars: bars, now: .infinity)
        XCTAssertEqual(tab.pinnedStructureID, original.id)
    }

    func testSingleSideConfirmsEarlierWithoutFutureBars() throws {
        for row in try examples() {
            let bars = row.candles
            let single = StructureRangeEngine.compute(candles: bars, period: row.period, cutoffTime: .infinity,
                                                      confirmationMode: .singleSide)
            let both = StructureRangeEngine.compute(candles: bars, period: row.period, cutoffTime: .infinity,
                                                    confirmationMode: .bothSides)
            XCTAssertEqual(StructureRangeEngine.compute(candles: bars, period: row.period, cutoffTime: .infinity), both)
            checkReplayPrefixes(row, ranges: single, mode: .singleSide)
        }

        let row = try XCTUnwrap(examples().first { $0.period == .m15 })
        let single = try XCTUnwrap(StructureRangeEngine.compute(candles: row.candles, period: row.period,
            cutoffTime: .infinity, confirmationMode: .singleSide).first { $0.id == row.expected.id })
        let both = try XCTUnwrap(StructureRangeEngine.compute(candles: row.candles, period: row.period,
            cutoffTime: .infinity, confirmationMode: .bothSides).first { $0.id == row.expected.id })
        XCTAssertEqual(single.readyTime, 1_796_788_800)
        XCTAssertEqual(both.readyTime, 1_796_802_300)
        XCTAssertNotNil(single.lowRetestTime)
        XCTAssertNil(single.highRetestTime)
        XCTAssertLessThan(single.readyTime, both.readyTime)
    }

    @MainActor
    func testConfirmationModeSeparatesRangesRadarAndPins() throws {
        let row = try XCTUnwrap(examples().first { $0.period == .m15 })
        let tab = ChartTabState(symbol: "ETH-USDT-SWAP", period: row.period)
        tab.indicatorSettings.structureRange.fixedH1OnLowerPeriods = false
        tab.overlayConfig.showPlaybookModelsV4 = true
        let early = 1_796_788_800.0
        let late = 1_796_802_300.0
        func update(_ time: Double) {
            tab.updateStructureRanges(bars: row.candles, now: time)
        }
        func checkRanges(_ time: Double, _ mode: StructureConfirmationMode) {
            let expected = StructureRangeEngine.compute(candles: row.candles, period: row.period,
                                                       cutoffTime: time, confirmationMode: mode)
            XCTAssertEqual(tab.structureRanges, expected)
        }

        XCTAssertEqual(tab.indicatorSettings.structureRange.confirmationMode, .bothSides)
        update(early)
        checkRanges(early, .bothSides)
        XCTAssertFalse(tab.displayedStructureRanges.contains { $0.id == row.expected.id })
        XCTAssertNotEqual(tab.activePlaybookSnapshot.liveRadar?.rangeKey, row.expected.id)

        var changed = tab.indicatorSettings
        changed.structureRange.confirmationMode = .singleSide
        XCTAssertTrue(tab.overlayConfig.consumesChange(from: tab.indicatorSettings, to: changed, period: row.period))
        tab.applyIndicatorSettings(changed)
        update(early)
        checkRanges(early, .singleSide)
        XCTAssertTrue(tab.displayedStructureRanges.contains { $0.id == row.expected.id })
        XCTAssertEqual(tab.activePlaybookSnapshot.liveRadar?.rangeKey, row.expected.id)
        tab.pinnedStructureID = row.expected.id

        tab.indicatorSettings.structureRange.confirmationMode = .bothSides
        XCTAssertNil(tab.pinnedStructureID)
        update(late)
        checkRanges(late, .bothSides)
        XCTAssertEqual(tab.activePlaybookSnapshot.liveRadar?.rangeKey, row.expected.id)
        tab.pinnedStructureID = row.expected.id
        XCTAssertEqual(tab.overlayConfig.structurePins?["two-sided|OKX|ETH-USDT-SWAP|15m|test"], row.expected.id)

        tab.indicatorSettings.structureRange.confirmationMode = .singleSide
        XCTAssertEqual(tab.pinnedStructureID, row.expected.id)
        update(late)
        checkRanges(late, .singleSide)
        XCTAssertEqual(tab.displayedStructureRanges.last?.readyTime, early)
        XCTAssertEqual(tab.activePlaybookSnapshot.liveRadar?.rangeKey, row.expected.id)
        tab.pinnedStructureID = nil

        tab.indicatorSettings.structureRange.confirmationMode = .bothSides
        XCTAssertEqual(tab.pinnedStructureID, row.expected.id)
        update(late)
        checkRanges(late, .bothSides)
        XCTAssertEqual(tab.displayedStructureRanges.last?.readyTime, late)
        XCTAssertEqual(tab.activePlaybookSnapshot.liveRadar?.rangeKey, row.expected.id)
        tab.indicatorSettings.structureRange.confirmationMode = .singleSide
        XCTAssertNil(tab.pinnedStructureID)
    }

    func testV4LatestReferenceUsesV3StrokesAfterInvalidationAndAcrossReplay() throws {
        var box = StructureRange(highTime: 2, high: 1422.55, lowTime: 1, low: 1350.01, readyTime: 3)
        box.invalidatedAt = 4
        let next = StructureRange(highTime: 5, high: 1390, lowTime: 6, low: 1302.47, readyTime: 7)
        var settings = StructureRangeSettings.default
        func levels(_ right: Double, cloudWidth: CGFloat? = 1.5) -> [ChartLineItem] {
            StructureRangeOverlay.lines(ranges: [box, next], left: 0, right: right, settings: settings,
                                        palette: .playbookOcean, cloudWidth: cloudWidth)
        }
        XCTAssertTrue(levels(2).isEmpty)
        XCTAssertEqual(levels(3), levels(6))
        let four = levels(6)
        XCTAssertEqual(four.map(\.price), [box.upper, box.high, box.low, box.lower])
        XCTAssertEqual(four.map(\.startTime), [3, 2, 1, 3])
        XCTAssertTrue(four.allSatisfy { $0.lineWidth == 1.5 && !$0.dashed && !$0.showLabel && $0.endTime == nil })
        let palette = TerminalPalette.playbookOcean
        XCTAssertEqual(four.map(\.axisPriceColor),
                       [palette.v19FibLine, palette.v19ExtremaLine, palette.v19ExtremaLine, palette.v19FibLine])
        XCTAssertEqual(levels(6, cloudWidth: nil).map(\.lineWidth), [1.4, 1, 1, 1.4])
        XCTAssertFalse(box.isActive(at: 6))
        let history = levels(7)
        XCTAssertEqual(history.count, 8)
        XCTAssertTrue(history.prefix(4).allSatisfy { $0.axisPriceColor == nil && $0.endTime == next.readyTime })
        XCTAssertEqual(history.filter { $0.axisPriceColor != nil }.map(\.price), [next.upper, next.high, next.low, next.lower])
        settings.showHistory = false
        XCTAssertEqual(levels(7).count, 4)
        XCTAssertEqual(levels(6), four)
        settings.showExtensions = false
        XCTAssertEqual(levels(6).map(\.price), [box.high, box.low])
        settings.showLabels = false
        XCTAssertTrue(levels(6).allSatisfy { $0.axisPriceColor == nil })
        let oldCustom = try JSONDecoder().decode(StructureRangeSettings.self, from: Data(#"{"lineWidth":2.0}"#.utf8))
        XCTAssertFalse(oldCustom.followV3Style)
        settings = oldCustom
        XCTAssertTrue(levels(6).allSatisfy { $0.lineWidth == 2 })
        XCTAssertTrue(try JSONDecoder().decode(StructureRangeSettings.self, from: Data("{}".utf8)).followV3Style)
    }

    func testLegacyStructureSettingsAndConfirmationModePersistence() throws {
        var settings = IndicatorSettings.default
        settings.structureRange.useLastTest = false
        settings.structureRange.showMidpoint = false
        settings.structureRange.lineWidth = 2.5
        settings.structureRange.boundaryHex = 0x123456
        let encoded = try JSONEncoder().encode(settings)
        var json = try XCTUnwrap(JSONSerialization.jsonObject(with: encoded) as? [String: Any])
        var structure = try XCTUnwrap(json["structureRange"] as? [String: Any])
        XCTAssertNotNil(structure.removeValue(forKey: "confirmationMode"))
        json["structureRange"] = structure
        let legacy = try JSONSerialization.data(withJSONObject: json)
        var restored = try JSONDecoder().decode(IndicatorSettings.self, from: legacy)
        XCTAssertEqual(restored.structureRange, settings.structureRange)
        XCTAssertEqual(restored.structureRange.confirmationMode, .bothSides)

        restored.structureRange.confirmationMode = .singleSide
        let roundTrip = try JSONDecoder().decode(IndicatorSettings.self, from: JSONEncoder().encode(restored))
        XCTAssertEqual(roundTrip.structureRange, restored.structureRange)
        XCTAssertEqual(roundTrip.structureRange.confirmationMode, .singleSide)
    }

    func testFixedHourlyDefaultAndLegacyDecode() throws {
        XCTAssertTrue(StructureRangeSettings.default.fixedH1OnLowerPeriods)
        for period in [CandlePeriod.m1, .m3, .m5, .m15, .m30] {
            XCTAssertEqual(StructureRangeSettings.default.rangePeriod(for: period), .h1)
        }
        for period in [CandlePeriod.h1, .h2, .h4, .h8, .h12, .d1, .w1] {
            XCTAssertEqual(StructureRangeSettings.default.rangePeriod(for: period), period)
        }

        let empty = try JSONDecoder().decode(StructureRangeSettings.self, from: Data("{}".utf8))
        XCTAssertTrue(empty.fixedH1OnLowerPeriods)
        var structureSettings = StructureRangeSettings.default
        structureSettings.fixedH1OnLowerPeriods = false
        XCTAssertFalse(try JSONDecoder().decode(StructureRangeSettings.self,
            from: JSONEncoder().encode(structureSettings)).fixedH1OnLowerPeriods)

        var indicatorSettings = IndicatorSettings.default
        indicatorSettings.structureRange = structureSettings
        var json = try XCTUnwrap(JSONSerialization.jsonObject(with: JSONEncoder().encode(indicatorSettings)) as? [String: Any])
        var structure = try XCTUnwrap(json["structureRange"] as? [String: Any])
        structure.removeValue(forKey: "fixedH1OnLowerPeriods")
        json["structureRange"] = structure
        let legacy = try JSONDecoder().decode(IndicatorSettings.self,
            from: JSONSerialization.data(withJSONObject: json))
        XCTAssertTrue(legacy.structureRange.fixedH1OnLowerPeriods)
    }

    @MainActor
    func testFixedHourlyTransitionReplayBoundaryAndPeriodPins() throws {
        let source = try XCTUnwrap(examples().last)
        let hourly = retimedHourlyBars(from: source)
        let expectedHourly = StructureRangeEngine.compute(candles: hourly, period: .h1, cutoffTime: .infinity)
        let box = try XCTUnwrap(expectedHourly.last)
        let chart = quarterHourBars(from: hourly).map {
            Candle(time: $0.time, open: 1.0, high: 1.001, low: 0.999, close: 1.0)
        }
        var nativeHourly = hourly
        nativeHourly.append(Candle(time: hourly.last!.time + CandlePeriod.h1.seconds,
                                   open: 1.0, high: 99, low: 0.001, close: 1.0, confirmed: false))
        var replayBars = chart
        replayBars.append(Candle(time: chart.last!.time + CandlePeriod.m15.seconds,
                                 open: 1.0, high: 99, low: 0.001, close: 1.0, confirmed: false))

        let tab = ChartTabState(symbol: "ETH-USDT-SWAP", period: .h1)
        tab.overlayConfig.showPlaybookModelsV4 = true
        XCTAssertEqual(tab.structurePeriod, .h1)
        tab.updateStructureRanges(bars: nativeHourly, now: .infinity)
        XCTAssertEqual(tab.structureRanges, expectedHourly)
        tab.pinnedStructureID = box.id

        tab.period = .m15
        XCTAssertEqual(tab.structurePeriod, .h1)
        XCTAssertEqual(tab.pinnedStructureID, box.id)
        tab.updateStructureRanges(bars: replayBars, now: .infinity)
        XCTAssertEqual(tab.structureRanges, expectedHourly)
        XCTAssertEqual(tab.pinnedStructureID, box.id)

        tab.indicatorSettings.structureRange.fixedH1OnLowerPeriods = false
        XCTAssertEqual(tab.structurePeriod, .m15)
        let lowerPin = "lower-period-existing-pin"
        tab.pinnedStructureID = lowerPin
        tab.indicatorSettings.structureRange.fixedH1OnLowerPeriods = true
        XCTAssertEqual(tab.pinnedStructureID, box.id)
        tab.indicatorSettings.structureRange.fixedH1OnLowerPeriods = false
        XCTAssertEqual(tab.pinnedStructureID, lowerPin)
        tab.indicatorSettings.structureRange.fixedH1OnLowerPeriods = true
        XCTAssertEqual(tab.pinnedStructureID, box.id)

        tab.barReplayActive = true
        tab.barReplaySourceCandles = replayBars
        tab.barReplayCursorTime = box.readyTime - 2
        tab.updateStructureRanges(bars: tab.visibleCandles, now: .infinity)
        XCTAssertFalse(tab.structureRanges.contains { $0.id == box.id })
        XCTAssertEqual(tab.structureRanges, StructureRangeEngine.compute(
            candles: hourly, period: .h1, cutoffTime: box.readyTime - CandlePeriod.m15.seconds))

        tab.barReplayCursorTime = box.readyTime
        tab.updateStructureRanges(bars: tab.visibleCandles, now: .infinity)
        XCTAssertTrue(tab.structureRanges.contains { $0.id == box.id })
        XCTAssertEqual(tab.structureRanges, StructureRangeEngine.compute(
            candles: hourly, period: .h1, cutoffTime: box.readyTime))
        XCTAssertEqual(tab.pinnedStructureID, box.id)
    }

    @MainActor
    func testFixedHourlyFallsBackToCompleteAggregatedSmallBars() throws {
        let source = try XCTUnwrap(examples().last)
        let hourly = retimedHourlyBars(from: source)
        let chart = quarterHourBars(from: hourly)
        let tab = ChartTabState(symbol: "ETH-USDT-SWAP", period: .m15)
        tab.overlayConfig.showPlaybookModelsV4 = true
        XCTAssertEqual(tab.structurePeriod, .h1)

        tab.updateStructureRanges(bars: chart, now: .infinity)
        let aggregated = StructureRangeEngine.hourlyBars(native: [], chart: chart, period: .m15, cutoff: .infinity)
        XCTAssertEqual(aggregated, hourly)
        XCTAssertEqual(tab.structureRanges, StructureRangeEngine.compute(
            candles: aggregated, period: .h1, cutoffTime: .infinity))

        var partial = chart
        partial.removeLast()
        let withoutTrailingHour = StructureRangeEngine.hourlyBars(
            native: [], chart: partial, period: .m15, cutoff: .infinity)
        XCTAssertEqual(withoutTrailingHour, Array(hourly.dropLast()))

        var gapped = chart
        let gapIndex = try XCTUnwrap(gapped.firstIndex { $0.time == hourly[10].time + CandlePeriod.m15.seconds })
        gapped.remove(at: gapIndex)
        let withoutGapHour = StructureRangeEngine.hourlyBars(
            native: [], chart: gapped, period: .m15, cutoff: .infinity)
        XCTAssertFalse(withoutGapHour.contains { $0.time == hourly[10].time })
    }
}

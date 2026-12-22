import XCTest
@testable import SpikeDesktop

final class ChartHistoryJumpTests: XCTestCase {
    private func bars(_ count: Int = 300, period: CandlePeriod = .m15) -> [Candle] {
        (0..<count).map { i in
            Candle(time: 1_704_067_200 + Double(i) * period.seconds, open: 100, high: 101, low: 99, close: 100)
        }
    }

    func testDateInputUsesShanghaiAndRejectsInvalidDatesAndClock() {
        XCTAssertEqual(ChartDatePickerMode.parseHistoryDate(day: "2024-01-01", clock: "08:00")?.timeIntervalSince1970,
                       1_704_067_200)
        XCTAssertNotNil(ChartDatePickerMode.parseHistoryDate(day: "2024-02-29", clock: "23:59"))
        for day in ["2023-02-29", "2024-04-31", "2024-13-10", "bad"] {
            XCTAssertNil(ChartDatePickerMode.parseHistoryDate(day: day, clock: "00:00"))
        }
        for time in ["00:60", "24:00", "-1:20", "12:", "12:00:00", ""] {
            XCTAssertNil(ChartDatePickerMode.parseHistoryDate(day: "2024-01-01", clock: time))
        }
    }

    func testOpenInclusiveCloseExclusiveAndGaps() {
        let data = bars(6)
        let time = data[2].time
        let gap = [data[4], data[0], data[3], data[3], data[1]]
        XCTAssertEqual(ChartHistoryWindow.containing(time - 1, in: data, period: .m15), data[1])
        XCTAssertEqual(ChartHistoryWindow.containing(time, in: data, period: .m15), data[2])
        XCTAssertTrue(ChartHistoryWindow.covering(time, in: gap, period: .m15, now: .infinity).isEmpty)
        XCTAssertEqual(ChartHistoryWindow.covering(time - 1, in: gap, period: .m15, now: .infinity), Array(data.prefix(2)))
        XCTAssertEqual(ChartHistoryWindow.covering(data[3].time, in: gap, period: .m15, now: data[5].time),
                       [data[3], data[4]])
    }

    func testEightHourBucketsRequireBothClosedFourHourCandles() {
        var input = bars(4, period: .h4)
        let time = input[1].time + 50
        XCTAssertTrue(ChartHistoryWindow.covering(time, in: input, period: .h8, now: input[2].time - 1).isEmpty)
        XCTAssertEqual(ChartHistoryWindow.covering(time, in: input, period: .h8, now: input[2].time).first?.time, input[0].time)
        input[1].confirmed = false
        XCTAssertTrue(ChartHistoryWindow.covering(time, in: input, period: .h8, now: .infinity).isEmpty)
    }

    @MainActor
    func testDistantJumpCentersContainingCandleWithoutReplayOrLiveWrites() async throws {
        let tab = ChartTabState(period: .m15)
        let data = bars()
        let target = data[150].time + 840
        let ctrl = tab.controller
        ctrl.viewportWidth = 960
        ctrl.spacing = 12
        let ok = await tab.jumpToTime(target) { pair, period, time in
            XCTAssertEqual(pair, tab.symbol)
            XCTAssertEqual(period, .m15)
            XCTAssertEqual(time, target)
            return data
        }
        XCTAssertTrue(ok)
        XCTAssertEqual(tab.visibleCandles, data)
        XCTAssertEqual(ctrl.historyTime, target)
        XCTAssertEqual(ctrl.periodCenterTime, data[150].time)
        XCTAssertEqual(ctrl.spacing, 12)
        let mapper = ChartCoordinateMapper(bars: data, periodSeconds: 900,
            plot: CGRect(x: 0, y: 0, width: 960, height: 500), spacing: ctrl.spacing,
            rightBarPos: 299 + ctrl.rightOffsetBars, priceLow: 90, priceHigh: 110)
        XCTAssertEqual(mapper.x(atTime: data[150].time), 480, accuracy: 0.01)
        XCTAssertNil(tab.barReplayCursorTime)
        XCTAssertNil(tab.barReplayCutoffTime)
        XCTAssertNil(tab.barReplaySourceCandles)
        XCTAssertFalse(tab.barReplayActive)
        XCTAssertTrue(tab.repo.candles.isEmpty)
        XCTAssertNil(tab.repo.livePrice)
        let reused = await tab.jumpToTime(data[210].time) { _, _, _ in XCTFail("Already covered"); return [] }
        XCTAssertTrue(reused)
        XCTAssertEqual(ctrl.periodCenterTime, data[210].time)
        ctrl.jumpToLatestKeepingSpacing()
        XCTAssertNil(ctrl.historyWindow)
        XCTAssertNil(ctrl.historyTime)
        XCTAssertEqual(tab.sourceCandles, tab.repo.candles)
        XCTAssertEqual(ctrl.spacing, 12)
        XCTAssertFalse(ctrl.isScrolledAwayFromLatest())
    }

    @MainActor
    func testMissingFutureAndSupersededRequestsNeverMoveTheChart() async {
        let tab = ChartTabState(period: .m15)
        let data = bars()
        let target = data[100].time
        tab.controller.rightOffsetBars = -80
        let gap = await tab.jumpToTime(target) { _, _, _ in [data[99], data[101]] }
        XCTAssertFalse(gap)
        XCTAssertEqual(tab.controller.rightOffsetBars, -80)
        let future = await tab.jumpToTime(Date().timeIntervalSince1970 + 100) { _, _, _ in XCTFail(); return [] }
        XCTAssertFalse(future)
        let switched = await tab.jumpToTime(target) { _, _, _ in
            tab.setPeriod(.h1)
            return data
        }
        XCTAssertFalse(switched)
        XCTAssertNil(tab.controller.historyWindow)
        tab.barReplayActive = true
        tab.barReplayCursorTime = target
        let blocked = await tab.jumpToTime(target) { _, _, _ in XCTFail(); return [] }
        XCTAssertFalse(blocked)
        XCTAssertEqual(tab.barReplayCursorTime, target)
        XCTAssertTrue(tab.barReplayActive)
    }

    @MainActor
    func testPeriodChangeKeepsTypedMinuteAndReplayStartsOnlyWhenRequested() async throws {
        let tab = ChartTabState(symbol: "HISTORY-TEST", period: .h1)
        let hourly = bars(120, period: .h1)
        let quarterHours = bars(480)
        let target = hourly[45].time + 57 * 60
        let moved = await tab.jumpToTime(target) { _, _, _ in hourly }
        XCTAssertTrue(moved)
        XCTAssertEqual(tab.controller.periodCenterTime, hourly[45].time)
        tab.setPeriod(.m15)
        XCTAssertTrue(tab.controller.restoringHistory)
        XCTAssertNil(tab.controller.historyWindow)
        let saved = try XCTUnwrap(tab.controller.historyTime)
        let restored = await tab.jumpToTime(saved) { _, _, _ in quarterHours }
        XCTAssertTrue(restored)
        XCTAssertFalse(tab.controller.restoringHistory)
        XCTAssertEqual(tab.controller.periodCenterTime, quarterHours[183].time)
        XCTAssertFalse(tab.barReplayActive)
        tab.beginBarReplayPick()
        XCTAssertTrue(tab.barReplayPicking)
        XCTAssertNil(tab.controller.historyWindow)
        XCTAssertEqual(tab.visibleCandles, quarterHours)
    }

    @MainActor
    func testCancelledRequestDoesNotReplaceCurrentChart() async {
        let tab = ChartTabState(period: .m15)
        let data = bars()
        let request = Task {
            await tab.jumpToTime(data[80].time) { _, _, _ in
                withUnsafeCurrentTask { $0?.cancel() }
                return data
            }
        }
        let moved = await request.value
        XCTAssertFalse(moved)
        XCTAssertNil(tab.controller.historyTime)
        XCTAssertNil(tab.controller.historyWindow)
    }

    @MainActor
    func testPanningPastWindowEdgesPreservesTimeAndRejectsMissingJoin() {
        let ctrl = ChartCanvasController()
        let data = bars()
        ctrl.historyWindow = ChartHistoryWindow(bars: Array(data[80..<220]))
        ctrl.rightOffsetBars = -62
        XCTAssertFalse(ctrl.extendHistory(Array(data.prefix(70)), older: true, period: .m15))
        XCTAssertTrue(ctrl.extendHistory(Array(data.prefix(100)), older: true, period: .m15))
        XCTAssertEqual(ctrl.rightOffsetBars, -62)
        XCTAssertTrue(ctrl.extendHistory(Array(data.suffix(120)), older: false, period: .m15))
        XCTAssertEqual(ctrl.historyWindow?.bars, data)
        XCTAssertEqual(ctrl.rightOffsetBars, -142)
        ctrl.applyPreset(.d5, bars: data, period: .m15, plotWidth: 960)
        XCTAssertNil(ctrl.historyWindow)
    }
}

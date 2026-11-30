import XCTest
@testable import SpikeDiscipline

final class ScoredTouchWindowTests: XCTestCase {
    private let symbol = "AAA-USDT-SWAP"

    func testPeriodSourceCursorAndFocusIdentifyActualBarIncludingDailyAndTwelveHourBoundaries() async throws {
        let eventTimes: [CandlePeriod: Double] = [
            .m1: utc("2026-11-03T01:02:00Z"),
            .m5: utc("2026-11-03T01:05:00Z"),
            .m15: utc("2026-11-03T01:15:00Z"),
            .h1: utc("2026-11-03T01:00:00Z"),
            .h4: utc("2026-11-03T00:00:00Z"),
            // 01:00Z belongs to the 12H bucket opening at 16:00Z on the prior UTC date.
            .h12: utc("2026-11-03T01:00:00Z"),
            // Daily fixture uses UTC-midnight opens; matching must use the returned interval.
            .d1: utc("2026-11-03T08:00:00Z"),
        ]

        for period in CandlePeriod.allCases {
            let eventTime = try XCTUnwrap(eventTimes[period])
            let sourcePeriod = period.source
            let sourceOpen = sampleSourceOpen(eventTime, sourcePeriod)
            let targetOpen = period == .h12 ? alignedOpen(eventTime, period.seconds) : sourceOpen
            let pageBars = (-60...60).map { candle(sourceOpen + Double($0) * sourcePeriod.seconds) }
            var requests: [(String, CandlePeriod, Int?)] = []
            let nowMs = (eventTime + 1_000 * sourcePeriod.seconds) * 1000

            let result = try await ScoredTouchWindow.load(touch: touch(eventTime), period: period,
                                                          nowMs: nowMs) { requestedSymbol, requestedPeriod, before in
            requests.append((requestedSymbol, requestedPeriod, before))
            return pageBars
        }

            XCTAssertEqual(result.symbol, symbol, "period \(period.rawValue)")
            XCTAssertEqual(result.period, period)
            XCTAssertEqual(result.focusBarTime, targetOpen, accuracy: 0.001, "period \(period.rawValue)")
            XCTAssertTrue(result.focusRange.contains(targetOpen), "period \(period.rawValue)")
            XCTAssertLessThanOrEqual(result.bars.first?.time ?? .infinity, result.focusRange.lowerBound)
            XCTAssertGreaterThanOrEqual((result.bars.last?.time ?? 0) + period.seconds, result.focusRange.upperBound)
            XCTAssertEqual(result.bars.first(where: { $0.time == targetOpen })?.confirmed, true)
            XCTAssertEqual(requests.count, 1, "period \(period.rawValue)")
            XCTAssertEqual(requests[0].0, symbol)
            XCTAssertEqual(requests[0].1, sourcePeriod, "12H must page 4H and aggregate")
            XCTAssertEqual(requests[0].2, expectedCursor(eventTime, period: period), "period \(period.rawValue)")

            if period == .h12 {
                XCTAssertEqual(result.focusBarTime, utc("2026-11-02T16:00:00Z"), accuracy: 0.001)
                XCTAssertEqual(result.bars.first(where: { $0.time == result.focusBarTime })?.confirmed, true)
            }
            if period == .d1 {
                XCTAssertEqual(result.focusBarTime, utc("2026-11-03T00:00:00Z"), accuracy: 0.001)
            }
        }
    }

    func testExactLeftBoundaryMatchesAndExclusiveRightBoundaryDoesNotSnapToPreviousBar() async throws {
        let start = utc("2026-11-02T12:00:00Z")
        let step = CandlePeriod.m5.seconds
        let nowMs = (start + 1_000 * step) * 1000

        let leftEdge = try await ScoredTouchWindow.load(touch: touch(start), period: .m5,
                                                       nowMs: nowMs) { _, _, _ in [self.candle(start)] }
        XCTAssertEqual(leftEdge.focusBarTime, start, accuracy: 0.001)

        let rightEdge = try await ScoredTouchWindow.load(touch: touch(start + step), period: .m5,
                                                        nowMs: nowMs) { _, _, _ in
            [self.candle(start), self.candle(start + step)]
        }
        XCTAssertEqual(rightEdge.focusBarTime, start + step, accuracy: 0.001)

        do {
            _ = try await ScoredTouchWindow.load(touch: touch(start + step), period: .m5,
                                                 nowMs: nowMs) { _, _, _ in [self.candle(start)] }
            XCTFail("the right edge is exclusive and must not resolve to the previous bar")
        } catch {
            XCTAssertEqual(error as? ScoredTouchWindowError, .missingEventCandle)
        }
    }

    func testRealGapBetweenAdjacentCandlesIsMissingRatherThanNearestMatch() async throws {
        let start = utc("2026-11-02T12:00:00Z")
        let event = start + 2 * CandlePeriod.m5.seconds
        let bars = [candle(start), candle(start + 3 * CandlePeriod.m5.seconds)]

        do {
            _ = try await ScoredTouchWindow.load(touch: touch(event), period: .m5,
                                                 nowMs: (event + 1_000 * 300) * 1000) { _, _, _ in bars }
            XCTFail("an empty interval between real bars must remain a missing event candle")
        } catch {
            XCTAssertEqual(error as? ScoredTouchWindowError, .missingEventCandle)
        }
    }

    func testTwelveHourBucketDoesNotInventMissingFourHourEventSourceBar() async throws {
        let event = utc("2026-11-03T01:00:00Z")
        let bars = [
            candle(utc("2026-11-02T16:00:00Z")),
            candle(utc("2026-11-02T20:00:00Z")),
            candle(utc("2026-11-03T04:00:00Z")),
        ]

        do {
            _ = try await ScoredTouchWindow.load(touch: touch(event), period: .h12,
                                                 nowMs: (event + 1_000 * CandlePeriod.h4.seconds) * 1000) { _, _, _ in bars }
            XCTFail("a 12H aggregate timestamp cannot substitute for the absent 00:00Z source bar")
        } catch {
            XCTAssertEqual(error as? ScoredTouchWindowError, .missingEventCandle)
        }
    }

    func testRecentEventUsesLatestPageAndReportsAnUnconfirmedTarget() async throws {
        let start = utc("2026-11-16T02:00:00Z")
        let event = start + 17
        let forming = (-16...0).map {
            candle(start + Double($0) * CandlePeriod.m1.seconds, confirmed: $0 < 0)
        }
        var requests: [Int?] = []

        let result = try await ScoredTouchWindow.load(touch: touch(event), period: .m1,
                                                      nowMs: (event + 30) * 1000) { _, _, before in
            requests.append(before)
            return forming
        }

        XCTAssertEqual(requests.count, 1)
        XCTAssertNil(requests[0], "the latest endpoint includes a forming real-time candle")
        XCTAssertEqual(result.focusBarTime, start, accuracy: 0.001)
        XCTAssertEqual(result.bars.first(where: { $0.time == start })?.confirmed, false)
    }

    func testRecentLatestPageMissGetsOneTargetedRetryAndMissingTargetIsExplicit() async throws {
        let start = utc("2026-11-16T02:00:00Z")
        let event = start + 17
        let cursor = expectedCursor(event, period: .m1)
        var requests: [Int?] = []
        let recovered = try await ScoredTouchWindow.load(touch: touch(event), period: .m1,
                                                         nowMs: (event + 30) * 1000) { _, _, before in
            requests.append(before)
            return before == nil ? [] : (-16...0).map {
                self.candle(start + Double($0) * CandlePeriod.m1.seconds, confirmed: $0 < 0)
            }
        }
        XCTAssertEqual(requests.count, 2)
        XCTAssertNil(requests[0])
        XCTAssertEqual(requests[1], cursor)
        XCTAssertEqual(recovered.focusBarTime, start, accuracy: 0.001)

        do {
            _ = try await ScoredTouchWindow.load(touch: touch(event), period: .m1,
                                                 nowMs: (event + 30) * 1000) { _, _, _ in [] }
            XCTFail("a just-arrived event with no matching bar must be surfaced")
        } catch {
            XCTAssertEqual(error as? ScoredTouchWindowError, .recentCandleUnavailable)
        }
    }

    func testSparseFirstPageLoadsOneOlderPageAndClampsFocusToCoveredWindow() async throws {
        let start = utc("2026-11-02T12:00:00Z")
        let event = start + 30
        let cursor = expectedCursor(event, period: .m5)
        var requests: [Int?] = []
        let result = try await ScoredTouchWindow.load(touch: touch(event), period: .m5,
                                                      nowMs: (event + 1_000 * 300) * 1000) { _, _, before in
            requests.append(before)
            if before == cursor {
                return (0...16).map { self.candle(start + Double($0) * CandlePeriod.m5.seconds) }
            }
            XCTAssertEqual(before, Int(start))
            return (-16 ..< 0).map { self.candle(start + Double($0) * CandlePeriod.m5.seconds) }
        }

        XCTAssertEqual(requests, [cursor, Int(start)])
        XCTAssertEqual(result.focusBarTime, start, accuracy: 0.001)
        XCTAssertEqual(result.focusRange.lowerBound, start - 16 * CandlePeriod.m5.seconds, accuracy: 0.001)
        XCTAssertEqual(result.focusRange.upperBound, start + 16 * CandlePeriod.m5.seconds, accuracy: 0.001)
        XCTAssertLessThanOrEqual(result.bars.first!.time, result.focusRange.lowerBound)
        XCTAssertGreaterThanOrEqual(result.bars.last!.time + CandlePeriod.m5.seconds, result.focusRange.upperBound)
    }

    func testSelectedTouchSymbolIsThePageIdentityAndFutureEventsFailClosed() async throws {
        let event = utc("2026-11-02T12:00:00Z")
        let cursor = expectedCursor(event, period: .h1)
        var requestedSymbol: String?
        let result = try await ScoredTouchWindow.load(touch: touch(event, symbol: "BBB-USDT-SWAP"), period: .h1,
                                                      nowMs: (event + 1_000 * 3_600) * 1000) { symbol, _, before in
            requestedSymbol = symbol
            XCTAssertEqual(before, cursor)
            return (-16...16).map { self.candle(event + Double($0) * CandlePeriod.h1.seconds) }
        }
        XCTAssertEqual(requestedSymbol, "BBB-USDT-SWAP")
        XCTAssertEqual(result.symbol, requestedSymbol)

        do {
            _ = try await ScoredTouchWindow.load(touch: touch(event + 1), period: .h1,
                                                 nowMs: event * 1000) { _, _, _ in [] }
            XCTFail("future event timestamps must not be projected onto existing bars")
        } catch {
            XCTAssertEqual(error as? ScoredTouchWindowError, .futureEvent)
        }
    }

    private func touch(_ eventTime: Double, symbol: String? = nil) -> ScoredTouch {
        ScoredTouch(id: 42, week: "2026-11-02", symbol: symbol ?? self.symbol, side: .lower,
                    candleMs: eventTime * 1000, score: 0.84)
    }

    private func candle(_ time: Double, confirmed: Bool = true) -> Candle {
        Candle(time: time, open: 100, high: 101, low: 99, close: 100.5, volume: 1, confirmed: confirmed)
    }

    private func utc(_ value: String) -> Double {
        ISO8601DateFormatter().date(from: value)!.timeIntervalSince1970
    }

    private func alignedOpen(_ time: Double, _ step: Double) -> Double {
        floor((time + 8 * 60 * 60) / step) * step - 8 * 60 * 60
    }

    private func sampleSourceOpen(_ time: Double, _ period: CandlePeriod) -> Double {
        if period == .d1 { return floor(time / period.seconds) * period.seconds }
        return alignedOpen(time, period.seconds)
    }

    private func expectedCursor(_ eventTime: Double, period: CandlePeriod) -> Int {
        Int(ceil(eventTime + 16 * period.seconds + period.source.seconds))
    }
}

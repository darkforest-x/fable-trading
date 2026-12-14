import XCTest
@testable import SpikeDesktop

final class MarketRadarTests: XCTestCase {
    private let monday = 1_796_014_800.0

    private func bar(_ time: Double, _ close: Double, confirmed: Bool = true) -> Candle {
        Candle(time: time, open: close, high: close + 0.01, low: close - 0.01,
               close: close, confirmed: confirmed)
    }

    private func observation(_ name: String, stage: PlaybookLiveStage = .msbConfirmed) -> RadarObservation {
        RadarObservation(symbol: name, period: .h1, kind: .m1d, stage: stage, isLong: false,
            score: 76, clouds: [-1,-1,-1,1], level: 91234.56, zoneLow: 91555.25, zoneHigh: 91999.95,
            lastClose: 91666.23, movesBP: [-8,-5,-1,2], time: monday, expires: nil, hasGap: true, hasTrendline: false)
    }

    func testClosedFramesRejectStaleUnconfirmedAndIncompleteWarmup() throws {
        let bars = (0...50).map { bar(monday + Double($0) * 900, 100 + Double($0)) }
        let cut = monday + 50 * 900
        let closed = try XCTUnwrap(MarketRadar.closed(bars.reversed(), .m15, at: cut))
        XCTAssertEqual(closed.count, 50)
        XCTAssertEqual(closed.last?.close, 149)
        XCTAssertEqual(MarketRadar.cloud(closed, .m15), 1)
        XCTAssertNil(MarketRadar.closed(Array(bars.dropLast(2)), .m15, at: cut))
        var broken = bars
        broken[49].confirmed = false
        XCTAssertNil(MarketRadar.closed(broken, .m15, at: cut))
        broken = bars
        broken.remove(at: 4)
        XCTAssertNil(MarketRadar.closed(broken, .m15, at: cut))
    }

    func testHistoricalExpiredAndEndedLegsDoNotBecomeFreshOpportunities() {
        func usable(_ stage: PlaybookLiveStage, _ live: Bool = true, _ expired: Bool = false,
                    _ deadline: Double? = nil, _ projected: Bool = true) -> Bool {
            MarketRadar.useful(stage: stage, live: live, expired: expired,
                               deadline: deadline, projected: projected, at: monday)
        }
        XCTAssertFalse(usable(.invalidated))
        XCTAssertFalse(usable(.watching, false))
        XCTAssertFalse(usable(.msbConfirmed, true, true))
        XCTAssertFalse(usable(.msbConfirmed, true, false, monday))
        XCTAssertFalse(usable(.active, true, false, nil, false))
        XCTAssertTrue(usable(.msbConfirmed, true, false, monday + 1))
        XCTAssertTrue(RadarReview.shortlist([observation("OLD", stage: .active)]).isEmpty)
    }

    func testPriorityKeepsUnrankedSymbolsAndIgnoresStaleWeeklySummaryOnMonday() {
        let setup = WatchlistScreenerPlaybookV3(kind: "M1-D", side: "short", stage: "msb_wait",
                                                score: 60, timeframe: "1H", zoneLow: 1, zoneHigh: 2)
        let a = WatchlistScreenerEntry(cat: "1", rule: nil, c12: 1, c4: 1, c1: 1, tl: nil, mr: nil, pv3: nil)
        let b = WatchlistScreenerEntry(cat: "1", rule: nil, c12: 1, c4: -1, c1: -1, tl: nil, mr: nil, pv3: setup)
        let entries = ["A": a, "B": b, "C": b]
        func ranked(_ building: Bool) -> [String] {
            MarketRadar.ranking(["a", "B", "B", "D"], entries: entries, quotes: ["B": 1.1], building: building)
        }
        XCTAssertEqual(ranked(true), MarketRadar.pinned + ["A", "B", "D"])
        XCTAssertEqual(ranked(false), MarketRadar.pinned + ["B", "A", "D"])
    }

    func testPinnedSymbolsAreAlwaysFirstOnceEvenWithEmptyFiltersOrMissingSummaries() {
        let pins = ["BTC-USDT-SWAP", "ETH-USDT-SWAP"]
        func ranked(_ symbols: [String]) -> [String] {
            MarketRadar.ranking(symbols, entries: [:], quotes: [:], building: false)
        }
        XCTAssertEqual(ranked([]), pins)
        XCTAssertEqual(ranked(["SOL-USDT-SWAP"]), pins + ["SOL-USDT-SWAP"])
        XCTAssertEqual(ranked(["eth-usdt-swap", "A", "a", "btc-usdt-swap"] + pins), pins + ["A"])
    }

    @MainActor
    func testSweepIncludesLastOf281BeforeOneBoundedReview() async {
        let symbols = MarketRadar.pinned + (1...279).map { "TEST-\($0)" }
        let samples = (1...10).map { observation("TEST-\($0)", stage: .watching) }
            + [observation("TEST-279")]
        let session = MarketRadarSession()
        var calls = 0
        await session.scan(symbols, cut: monday, spacing: .zero, inspect: { symbol in
            if symbol == "TEST-230" { return nil }
            return RadarInspection(rows: samples.filter { $0.symbol == symbol }, clouds: [1,1,1,-1])
        }, review: { rows in
            calls += 1
            XCTAssertEqual(session.processed, 281)
            XCTAssertEqual(rows.count, 6)
            XCTAssertEqual(rows.first?.symbol, "TEST-279")
            return [rows[0].id]
        })
        XCTAssertEqual(calls, 1)
        XCTAssertEqual(session.checked, 280)
        XCTAssertEqual(session.unavailable, ["TEST-230"])
        XCTAssertEqual(session.pinnedResults.count, 2)
        XCTAssertEqual(session.rows.count, 11)
        XCTAssertEqual(session.selected.first?.symbol, "TEST-279")
        XCTAssertEqual(session.reviewed.count, 6)
        XCTAssertNil(session.phase)
        session.close()
        XCTAssertTrue(session.rows.isEmpty && session.pinnedResults.isEmpty && session.unavailable.isEmpty)
    }

    @MainActor
    func testNoSignalAndMissingPinAreDistinctAndDoNotInvokeReview() async {
        let session = MarketRadarSession()
        await session.scan(MarketRadar.pinned, cut: monday, spacing: .zero, inspect: { symbol in
            symbol == "BTC-USDT-SWAP" ? RadarInspection(rows: [], clouds: [1,-1,1,1]) : nil
        }, review: { _ in XCTFail("No candidates should leave the app"); return [] })
        XCTAssertEqual(session.checked, 1)
        XCTAssertEqual(session.unavailable, ["ETH-USDT-SWAP"])
        XCTAssertEqual(session.pinnedResults["BTC-USDT-SWAP"]?.clouds, [1,-1,1,1])
        XCTAssertTrue(session.rows.isEmpty)
    }

    func testAnonymousBoundedReviewAndUntrustedAnswerValidation() throws {
        let raw = (0...9).map { observation("PRIVATE-\($0)-USDT-SWAP") }
        let rows = RadarReview.shortlist(raw + raw)
        XCTAssertEqual(rows.count, 6)
        XCTAssertEqual(Set(rows.map(\.symbol)).count, 6)
        let request = try RadarReview.prompt(rows)
        for fragment in ["PRIVATE", "USDT", "91234", "91555", "91666", "91999", "1796014800", "M1-D"] {
            XCTAssertFalse(request.contains(fragment))
        }
        XCTAssertThrowsError(try RadarReview.prompt([]))
        XCTAssertThrowsError(try RadarReview.prompt(raw))
        XCTAssertThrowsError(try RadarReview.prompt([observation("Z", stage: .active)]))
        func read(_ list: String) throws -> [String] {
            try RadarReview.validate(Data("{\"picks\":\(list)}".utf8), rows: rows)
        }
        XCTAssertEqual(try read("[3,1]"), [rows[2].id, rows[0].id])
        XCTAssertEqual(try read("[]"), [])
        for list in ["[0]", "[-1]", "[7]", "[1,1]", "[1,2,3,4]", "[\"BTC\"]", "null"] {
            XCTAssertThrowsError(try read(list))
        }
    }

    func testWeeklyHourUsesNativeM1CPivotAndUserModelToggles() throws {
        let cut = monday + 35 * 3600
        func series(_ period: CandlePeriod, _ count: Int) -> [Candle] {
            let end = floor(cut / period.seconds) * period.seconds
            return (1...count).reversed().map { bar(end - Double($0) * period.seconds, 0.96) }
        }
        var h1 = series(.h1, 125)
        h1[96] = Candle(time: monday + 6*3600, open: 0.96, high: 1.08, low: 0.94, close: 0.96)
        h1[102] = Candle(time: monday + 12*3600, open: 0.96, high: 0.98, low: 0.91, close: 0.96)
        // The chart parity test's two-wave M1-C fixture, including the lower 2/2 pivot.
        let sequence = [(960,970,945,955),(955,968,942,950),(950,975,935,940),(940,942,905,912),
                        (912,922,908,920),(920,928,915,925),(925,935,924,930),(930,931,916,918),
                        (918,920,906,908),(908,910,895,902),(902,945,900,942)]
        for (i, value) in sequence.enumerated() {
            h1[114+i] = Candle(time: monday + Double(24+i)*3600, open: Double(value.0)/1000,
                               high: Double(value.1)/1000, low: Double(value.2)/1000, close: Double(value.3)/1000)
        }
        let frames = [series(.h12, 100), series(.h4, 100), h1, series(.m15, 144)]
        func scan(_ config: IndicatorSettings) throws -> [RadarObservation] {
            try XCTUnwrap(MarketRadar.evaluate(symbol: "SOL-USDT-SWAP", frames: frames,
                btc: [], months: [], settings: config, cut: cut)).rows
        }
        let hit = try XCTUnwrap(try scan(.default).first { $0.kind == .m1c })
        XCTAssertEqual(hit.stage, .msbConfirmed)
        XCTAssertEqual(hit.level ?? 0, 0.935, accuracy: 0.00001)
        XCTAssertEqual(hit.period, .h1)
        var config = IndicatorSettings.default
        config.playbookV3.showM1C = false
        XCTAssertFalse(try scan(config).contains { $0.kind == .m1c })
    }

    func testCloudContactIsNotAModelOrAStructureBreak() throws {
        var hours = (0..<80).map { bar(monday + Double($0)*3600, 100 + Double($0)) }
        let time = monday + 80*3600
        hours.append(Candle(time: time, open: 179, high: 180, low: 163, close: 171))
        XCTAssertNotNil(MarketRadar.cloudRetest(hours, directions: [1,1,1,-1]))
        XCTAssertNil(MarketRadar.cloudRetest(hours, directions: [1,-1,1,-1]))
        hours[80] = bar(time, 181)
        XCTAssertNil(MarketRadar.cloudRetest(hours, directions: [1,1,1,1]))
        let cut = monday + 6*3600
        let frames: [[Candle]] = MarketRadar.periods.map { period in
            let end = floor(cut / period.seconds) * period.seconds
            var data = (0...80).map { bar(end - Double(81-$0)*period.seconds, 100+Double($0)) }
            if period == .h1 {
                data[80] = Candle(time: end-3600, open: 179, high: 180, low: 163, close: 171)
            }
            return data
        }
        let range = MonthFirstWeekRange(month: "2026-11", startMs: (monday-21*86400)*1000,
            readyMs: (monday-14*86400)*1000, expiresMs: (monday+86400)*1000,
            high: 200, low: 80, upper: 274, lower: 6)
        let config = IndicatorSettings.default
        let observed = try XCTUnwrap(MarketRadar.evaluate(symbol: "X", frames: frames,
            btc: [], months: [range], settings: config, cut: cut))
        let watch = try XCTUnwrap(observed.rows.first)
        XCTAssertTrue(watch.cloudOnly)
        XCTAssertEqual(watch.stage, .watching)
        XCTAssertFalse(RadarFeatures(watch, id: 1).confirmed)
        XCTAssertTrue(RadarFeatures(watch, id: 1).cloudOnly)
    }

    @MainActor
    func testReplayCannotStartLiveSnapshot() {
        let store = WorkspaceStore()
        let session = MarketRadarSession()
        let tab = store.activeTab
        let oldSymbol = tab.symbol
        tab.barReplayPicking = true
        session.open(observation("NEVER-SWITCH"), store: store)
        XCTAssertEqual(tab.symbol, oldSymbol)
        session.start(store: store)
        XCTAssertFalse(session.visible)
        XCTAssertNil(session.asOf)
        tab.barReplayPicking = false
        tab.replayLoading = true
        XCTAssertTrue(tab.blocksMarketRadar)
        tab.replayLoading = false
        tab.barReplayActive = true
        XCTAssertTrue(tab.blocksMarketRadar)
        tab.barReplayActive = false
        XCTAssertFalse(tab.blocksMarketRadar)
    }
}

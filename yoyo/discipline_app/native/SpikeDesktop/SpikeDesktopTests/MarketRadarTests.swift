import XCTest
@testable import SpikeDesktop

private actor MarketRadarTestGate {
    private var continuation: CheckedContinuation<Void, Never>?
    private var waiting = false

    func block() async {
        await withCheckedContinuation { continuation in
            self.continuation = continuation
            waiting = true
        }
    }

    func waitUntilBlocked() async {
        while !waiting { await Task.yield() }
    }

    func release() {
        continuation?.resume()
        continuation = nil
    }
}

final class MarketRadarTests: XCTestCase {
    private let monday = 1_796_014_800.0

    private func bar(_ time: Double, _ close: Double, confirmed: Bool = true) -> Candle {
        Candle(time: time, open: close, high: close + 0.01, low: close - 0.01,
               close: close, confirmed: confirmed)
    }

    private func observation(_ name: String, stage: PlaybookLiveStage = .msbConfirmed,
                             lastClose: Double = 91666.23) -> RadarObservation {
        RadarObservation(symbol: name, period: .h1, kind: .m1d, stage: stage, isLong: false,
            score: 76, clouds: [-1,-1,-1,1], level: 91234.56, zoneLow: 91555.25, zoneHigh: 91999.95,
            lastClose: lastClose, movesBP: [-8,-5,-1,2], time: monday, expires: nil, hasGap: true, hasTrendline: false)
    }

    private func temporaryHistoryDirectory() -> URL {
        FileManager.default.temporaryDirectory.appendingPathComponent("MarketRadarTests-\(UUID().uuidString)", isDirectory: true)
    }

    private func isolatedPreferences() throws -> UserDefaults {
        guard let preferences = UserDefaults(suiteName: "MarketRadarHistoryTests.\(UUID().uuidString)") else {
            throw CocoaError(.coderInvalidValue)
        }
        return preferences
    }

    private func historyFrames(cut: Double, base: Double = 100) -> [[Candle]] {
        MarketRadar.periods.map { period in
            let step = period.seconds
            let end = floor(cut / step) * step
            return (0..<64).map { index in
                let close = base + Double(index) * 0.01
                return Candle(time: end - Double(64 - index) * step, open: close,
                              high: close + 0.02, low: close - 0.02, close: close,
                              volume: 100 + Double(index), firstWeek: index == 0)
            }
        }
    }

    private func alignedCut() -> Double {
        floor((monday + 1_000_000) / 43_200) * 43_200
    }

    private func latestClose(_ frames: [[Candle]]) throws -> Double {
        try XCTUnwrap(frames.last?.last?.close)
    }

    private func deepAnswer(for row: RadarObservation) -> RadarDeepReview.Answer {
        let count = RadarDeepReview.rules(for: row).checks.count
        return RadarDeepReview.Answer(frames: ["结构清晰", "边界明确", "等待确认", "暂无触发"],
            checks: (1...count).map { RadarDeepReview.Finding(id: $0, state: .met, fact: "周期依据\($0)") },
            next: "等待后续确认")
    }

    @MainActor
    private func spinUntil(_ predicate: @MainActor () -> Bool, file: StaticString = #filePath,
                           line: UInt = #line) async {
        for _ in 0..<30_000 {
            if predicate() { return }
            await Task.yield()
        }
        XCTAssertTrue(predicate(), "Timed out waiting for the expected session state.", file: file, line: line)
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
        XCTAssertTrue(RadarReview.candidates([observation("OLD", stage: .active)]).isEmpty)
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
    func testSweepIncludesLastOf281BeforeOneFullReview() async {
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
            XCTAssertEqual(rows.count, 11)
            XCTAssertEqual(rows.first?.symbol, "TEST-279")
            return .init(picks: [rows[0].id], watch: rows.dropFirst().map(\.id), deferred: [])
        })
        XCTAssertEqual(calls, 1)
        XCTAssertEqual(session.checked, 280)
        XCTAssertEqual(session.unavailable, ["TEST-230"])
        XCTAssertEqual(session.pinnedResults.count, 2)
        XCTAssertEqual(session.rows.count, 11)
        XCTAssertEqual(session.selected.first?.symbol, "TEST-279")
        XCTAssertEqual(session.reviewed.count, 11)
        XCTAssertNil(session.phase)
        session.close()
        XCTAssertFalse(session.visible)
        XCTAssertEqual(session.rows.count, 11)
        XCTAssertEqual(session.pinnedResults.count, 2)
        XCTAssertEqual(session.unavailable, ["TEST-230"])
    }

    @MainActor
    func testNoSignalAndMissingPinAreDistinctAndDoNotInvokeReview() async {
        let session = MarketRadarSession()
        await session.scan(MarketRadar.pinned, cut: monday, spacing: .zero, inspect: { symbol in
            symbol == "BTC-USDT-SWAP" ? RadarInspection(rows: [], clouds: [1,-1,1,1]) : nil
        }, review: { _ in XCTFail("No candidates should leave the app"); return .init(picks: [], watch: [], deferred: []) })
        XCTAssertEqual(session.checked, 1)
        XCTAssertEqual(session.unavailable, ["ETH-USDT-SWAP"])
        XCTAssertEqual(session.pinnedResults["BTC-USDT-SWAP"]?.clouds, [1,-1,1,1])
        XCTAssertTrue(session.rows.isEmpty)
    }

    func testAll35AndMultipleWavesWithoutSymbolTiebreakOrPrivateFields() throws {
        let raw = (1...35).reversed().map { observation("PRIVATE-\($0)-USDT-SWAP") }
        let rows = RadarReview.candidates(raw + raw)
        XCTAssertEqual(rows, raw)
        XCTAssertFalse(RadarObservation.ranked(observation("A"), observation("Z")))
        XCTAssertFalse(RadarObservation.ranked(observation("Z"), observation("A")))
        var second = raw[0]
        second.sourceID = "PRIVATE-wave-2"
        XCTAssertEqual(RadarReview.candidates(raw + [second]).count, 36)
        let request = try RadarReview.prompt(rows)
        XCTAssertTrue(request.contains("\n35 B-"))
        for fragment in ["PRIVATE", "USDT", "91234", "91555", "91666", "91999", "1796014800", "M1-D"] {
            XCTAssertFalse(request.contains(fragment))
        }
        XCTAssertThrowsError(try RadarReview.prompt([]))
        XCTAssertThrowsError(try RadarReview.prompt(raw + raw))
        XCTAssertThrowsError(try RadarReview.prompt([observation("Z", stage: .active)]))
        func read(_ picks: String, _ order: [Int] = Array(1...35)) throws -> RadarReview.Result {
            try RadarReview.validate(Data("{\"watch\":\(order),\"picks\":\(picks),\"deferIDs\":[]}".utf8), rows: rows)
        }
        XCTAssertEqual(try read("[35,1]", Array(2...34)).picks, [rows[0].id, rows[34].id])
        XCTAssertThrowsError(try read("[1,2,3,4]", Array(5...35)))
        let groups = try RadarReview.validate(Data("{\"picks\":[],\"watch\":[35],\"deferIDs\":\(Array(1...34))}".utf8), rows: rows)
        XCTAssertEqual(groups.watch, [rows[34].id])
        XCTAssertEqual(groups.deferred.count, 34)
        XCTAssertEqual(try read("[]").picks, [])
        for list in ["[0]", "[-1]", "[36]", "[1,1]", "[1,2,3,4]", "[\"BTC\"]", "null"] {
            XCTAssertThrowsError(try read(list))
        }
        for order in [Array(1...34), Array(1...34) + [1], Array(1...34) + [36]] {
            XCTAssertThrowsError(try read("[]", order))
        }
    }

    @MainActor
    func testReviewOrderIsAppliedAndCacheIsIndependentOfArrivalButBoundToIdentitiesAndFeatures() async {
        let session = MarketRadarSession()
        var calls = 0
        let sample = (1...35).map { observation("X-\($0)") }
        func scan(_ rows: [RadarObservation], _ cut: Double) async {
            session.close()
            await session.scan(rows.map(\.symbol), cut: cut, spacing: .zero, inspect: { symbol in
                RadarInspection(rows: rows.filter { $0.symbol == symbol }, clouds: [])
            }, review: { items in
                calls += 1
                XCTAssertEqual(items.count, 35)
                return .init(picks: [], watch: sample.reversed().map(\.id), deferred: [])
            })
        }
        await scan(sample, monday)
        XCTAssertEqual(session.rows.map(\.id), sample.reversed().map(\.id))
        XCTAssertEqual(session.reviewed.count, 35)
        XCTAssertTrue(session.picks.isEmpty)
        XCTAssertEqual(session.tracking.count, 35)
        await scan(sample.reversed(), monday + 1)
        XCTAssertEqual(calls, 1)
        var changed = sample
        changed[0].evidence.relativeBP = 12
        await scan(changed, monday + 2)
        XCTAssertEqual(calls, 2)
        await scan(changed, monday + 900)
        XCTAssertEqual(calls, 3)
        changed[0] = observation("different")
        await scan(changed, monday + 901)
        XCTAssertEqual(calls, 4)
        // A mismatched response never overwrites the preceding complete snapshot.
        XCTAssertEqual(session.reviewed.count, 35)
        XCTAssertEqual(session.tracking.count, 35)
        XCTAssertFalse(session.rows.contains { $0.symbol == "different" })
        XCTAssertEqual(session.asOf?.timeIntervalSince1970, monday + 900)
        XCTAssertNotNil(session.message)
        XCTAssertEqual(session.reviewableCount, 35)
    }

    func testOnlyCausalSwingBreaksAndAlignedBenchmarkAreEvidence() {
        var bars = [100.0,101,104,101,102,103].enumerated().map { bar(monday + Double($0.offset)*900, $0.element) }
        XCTAssertNil(RadarEvidence.lastBreak(bars, long: true, period: .m15, before: 6, after: 0))
        bars.append(Candle(time: monday + 6*900, open: 103, high: 108, low: 102, close: 106))
        let level = RadarEvidence.lastBreak(bars, long: true, period: .m15, before: 7, after: 0)
        XCTAssertEqual(level?.index, 6)
        XCTAssertEqual(level?.level, 104.01)
        XCTAssertNil(RadarEvidence.relativeMove(hours: bars, btc: Array(bars.dropLast())))
        XCTAssertEqual(RadarEvidence.relativeMove(hours: bars, btc: bars), 0)
    }

    func testCloudRequiresAnActualPivotRetestAndLaterClosedInternalBreak() throws {
        let base = (0..<64).map { 100 + Double($0) / 10 }
        let closes = base + [107.0, 106.7, 106.6, 108.5, 112, 111.5, 110]
        let hours = closes.enumerated().map { i, close in
            Candle(time: monday + Double(i)*3600, open: closes[max(i-1, 0)],
                   high: max(close, closes[max(i-1, 0)]) + (i == 68 || i == 64 ? 0.1 : 0.01),
                   low: i == 70 ? 106.8 : min(close, closes[max(i-1, 0)]) - 0.03, close: close, volume: i == 67 ? 200 : 100)
        }
        let four = base.enumerated().map { bar(monday + Double($0.offset-47)*14400, $0.element) }
        let prices = [111.6,111.7,111.8,111.6,110,107,109,110,112]
        var small = prices.enumerated().map { bar(hours[69].time + Double($0.offset)*900, $0.element) }
        small[8] = Candle(time: small[8].time, open: 110, high: 112.5, low: 109.9, close: 112)
        let band = try XCTUnwrap(MarketRadar.cloudRetest(hours, directions: [1,1,1,1]))
        func evidence(_ quarters: [Candle]) -> RadarEvidence {
            RadarEvidence.cloud(hours: hours, four: four, quarters: quarters, long: true, band: band)
        }
        let e = evidence(small)
        XCTAssertEqual(e.fan1, 2)
        XCTAssertEqual(e.fan4, 2)
        XCTAssertEqual(e.contacts, 1)
        XCTAssertEqual(e.returnVolumePct, 50)
        XCTAssertTrue(e.flip)
        XCTAssertTrue(e.microBreak)
        XCTAssertFalse(evidence(Array(small.dropLast())).microBreak)
    }

    func testOutsideConsolidationStaysSeparateAndCannotBePicked() throws {
        let hours = (0..<13).map { bar(monday + Double($0)*3600, 101) }
        func run(_ peak: Double) -> Int {
            RadarEvidence.outsideCloses(hours: hours, ready: monday, high: 100,
                upper: 110, origin: monday+13*3600, peak: peak)
        }
        XCTAssertEqual(run(111), 0)
        XCTAssertEqual(run(101), 0)
        var row = observation("OBS")
        row.evidence.outsideRun = run(105)
        XCTAssertEqual(row.evidence.outsideRun, 13)
        XCTAssertFalse(row.canPrioritize)
        XCTAssertThrowsError(try RadarReview.validate(Data(#"{"watch":[],"deferIDs":[],"picks":[1]}"#.utf8), rows: [row]))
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
        XCTAssertTrue(RadarFeatures(watch).line.hasPrefix("C+"))
        XCTAssertFalse(watch.canPrioritize)
        var candidate = watch
        candidate.evidence = RadarEvidence(fan4: 2, fan1: 2, contacts: 2, flip: true,
                                            returnVolumePct: 65, microBreak: true)
        XCTAssertTrue(candidate.canPrioritize)
        XCTAssertTrue(candidate.cloudOnly)
        candidate.evidence.contacts = 3
        XCTAssertFalse(candidate.canPrioritize)
        candidate.evidence.contacts = 1
        candidate.evidence.microBreak = false
        XCTAssertFalse(candidate.canPrioritize)
        candidate.evidence.microBreak = true
        candidate.evidence.returnVolumePct = nil
        XCTAssertFalse(candidate.canPrioritize)
    }

    @MainActor
    func testManualByDefaultExplicitOptInAndCancelBeforeAnyNetworkWork() throws {
        let suite = "MarketRadarTests." + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let session = MarketRadarSession(preferences: defaults)
        let store = WorkspaceStore()
        XCTAssertFalse(session.autoAnalyze)
        session.toggle(store: store)
        XCTAssertTrue(session.visible)
        XCTAssertNil(session.phase)
        XCTAssertNil(session.asOf)
        session.start(store: store, automatic: true)
        XCTAssertNil(session.phase)
        session.autoAnalyze = true
        XCTAssertNil(session.phase)
        session.toggle(store: store)
        XCTAssertFalse(session.visible)
        let restored = MarketRadarSession(preferences: defaults)
        XCTAssertTrue(restored.autoAnalyze)
        // Keep all actions synchronous on the main actor. Pending requests are
        // cancelled before the first task gets to the snapshot reader.
        restored.toggle(store: store)
        XCTAssertNotNil(restored.phase)
        restored.start(store: store)
        restored.autoAnalyze = false
        XCTAssertNil(restored.phase)
        XCTAssertTrue(restored.visible)
        XCTAssertNotNil(restored.message)
        XCTAssertFalse(MarketRadarSession(preferences: defaults).autoAnalyze)
        restored.toggle(store: store)
        restored.toggle(store: store)
        XCTAssertNil(restored.phase)
        restored.start(store: store)
        XCTAssertNotNil(restored.phase)
        restored.toggle(store: store)
        XCTAssertFalse(restored.visible)
        XCTAssertNil(restored.phase)
        XCTAssertTrue(restored.rows.isEmpty && restored.reviewed.isEmpty)
    }

    @MainActor
    func testSymbolClickPreservesChartPeriodUntilExplicitSourceSelection() {
        let store = WorkspaceStore()
        let radar = MarketRadarSession()
        let tab = store.activeTab
        let symbol = tab.symbol == MarketRadar.pinned[0] ? MarketRadar.pinned[1] : MarketRadar.pinned[0]
        let setup = RadarObservation(symbol: symbol, period: .h12, kind: .m2a, stage: .watching,
            isLong: true, score: nil, clouds: [], level: nil, zoneLow: nil, zoneHigh: nil,
            lastClose: 100, movesBP: [], time: monday, expires: nil, hasGap: false, hasTrendline: true)
        tab.setSymbol(tab.symbol, period: .m15)
        radar.open(setup, store: store)
        XCTAssertEqual(tab.symbol, symbol)
        XCTAssertEqual(tab.period, .m15)
        radar.open(MarketRadar.pinned[0], store: store)
        XCTAssertEqual(tab.period, .m15)
        radar.open(symbol, period: setup.period, store: store)
        XCTAssertEqual(tab.period, .h12)
        tab.barReplayPicking = true
        radar.open(symbol, period: .h1, store: store)
        XCTAssertEqual(tab.period, .h12)
        tab.barReplayPicking = false
        XCTAssertNil(radar.phase)
    }

    func testBatchProgressReadsOnlyCompleteCLIEvents() {
        let progress = RadarReview.Progress()
        progress.ingest(Data("not JSON\n{\"type\":\"thread.started\"}\n{\"type\":\"turn.st".utf8))
        XCTAssertEqual(progress.stage, .startup)
        XCTAssertEqual(progress.stage.deadlineSeconds, 180)
        progress.ingest(Data("arted\"}\n{\"type\":\"item.completed\"}\n".utf8))
        XCTAssertEqual(progress.stage, .awaitingReply)
        XCTAssertEqual(progress.stage.deadlineSeconds, 240)
        progress.ingest(Data("{\"type\":\"turn.completed\"}\n".utf8))
        XCTAssertEqual(progress.stage, .finishing)
        XCTAssertEqual(progress.stage.deadlineSeconds, 240)
    }

    @MainActor
    func testFirstTimeoutPreservesPreviousAndReopenWaitsForManualResume() async throws {
        let suite = "MarketRadarTests." + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let session = MarketRadarSession(preferences: defaults)
        let store = WorkspaceStore()
        let old = observation("PREVIOUS")
        let rows = (1...3).map { observation("NEW-\($0)") }
        await session.scan([old.symbol], cut: monday, spacing: .zero,
            inspect: { _ in RadarInspection(rows: [old], clouds: []) },
            review: { _ in .init(picks: [], watch: [old.id], deferred: []) })
        await session.scan(rows.map(\.symbol), cut: monday + 900, spacing: .zero,
            inspect: { symbol in RadarInspection(rows: rows.filter { $0.symbol == symbol }, clouds: []) },
            review: { _ in throw RadarReview.Timeout(stage: .awaitingReply) })
        XCTAssertEqual(session.reviewed, [old.id])
        XCTAssertTrue(session.message?.contains("240 秒") == true)
        XCTAssertTrue(session.canResume)
        XCTAssertTrue(session.resumeTitle.contains("继续复核 3 项"))
        session.autoAnalyze = true
        session.close()
        session.toggle(store: store)
        XCTAssertNil(session.phase)
        XCTAssertEqual(session.asOf?.timeIntervalSince1970, monday)
        var received = [Int]()
        session.resume(store: store) { group in
            received.append(group.count)
            return .init(picks: [], watch: group.map(\.id), deferred: [])
        }
        for _ in 0..<100 where session.phase != nil { await Task.yield() }
        XCTAssertEqual(received, [2, 1])
        XCTAssertEqual(session.reviewed, Set(rows.map(\.id)))
        XCTAssertEqual(session.asOf?.timeIntervalSince1970, monday + 900)
        XCTAssertFalse(session.canResume)
    }

    @MainActor
    func testRepeatedTimeoutShrinksOnlyOnManualResumeAndStopsAtOne() async {
        let session = MarketRadarSession()
        let rows = (1...3).map { observation("ITEM-\($0)") }
        var sizes = [Int]()
        func stall(_ group: [RadarObservation]) async throws -> RadarReview.Result {
            sizes.append(group.count)
            throw RadarReview.Timeout(stage: .awaitingReply)
        }
        await session.scan(rows.map(\.symbol), cut: monday, spacing: .zero,
            inspect: { symbol in RadarInspection(rows: rows.filter { $0.symbol == symbol }, clouds: []) }, review: stall)
        XCTAssertEqual(sizes, [3])
        XCTAssertTrue(session.message?.contains("等待回复") == true)
        XCTAssertTrue(session.resumeTitle.contains("每批最多 2 项"))
        await session.reviewRemaining(stall)
        XCTAssertEqual(sizes, [3,2])
        await session.reviewRemaining(stall)
        XCTAssertEqual(sizes, [3,2,1])
        XCTAssertEqual(session.pendingCount, 3)
        await session.reviewRemaining { group in
            sizes.append(group.count)
            return .init(picks: [], watch: group.map(\.id), deferred: [])
        }
        XCTAssertEqual(sizes, [3,2,1,1,1,1])
        XCTAssertEqual(session.reviewed, Set(rows.map(\.id)))
        XCTAssertFalse(session.canResume)
    }

    @MainActor
    func testShortLastBatchSplitsAtActualSizeAndKeepsFirst126() async {
        let session = MarketRadarSession()
        let rows = (1...163).map { observation("ROW-\($0)") }
        var attempts = [[String]]()
        func review(_ group: [RadarObservation]) async throws -> RadarReview.Result {
            attempts.append(group.map(\.id))
            if attempts.count == 4 { throw RadarReview.Timeout(stage: .awaitingReply) }
            return .init(picks: [], watch: group.map(\.id), deferred: [])
        }
        await session.scan(rows.map(\.symbol), cut: monday, spacing: .zero,
            inspect: { symbol in RadarInspection(rows: rows.filter { $0.symbol == symbol }, clouds: []) },
            review: review)
        XCTAssertEqual(session.reviewed.count, 126)
        XCTAssertTrue(session.resumeTitle.contains("继续复核 37 项 · 每批最多 19 项"))
        await session.reviewRemaining(review)
        XCTAssertEqual(attempts.map(\.count), [42, 42, 42, 37, 19, 18])
        XCTAssertEqual(attempts[3], attempts[4] + attempts[5])
        XCTAssertEqual(session.reviewed, Set(rows.map(\.id)))
        XCTAssertFalse(session.canResume)
    }

    @MainActor
    func testTimeoutKeepsConfirmedGroupsAndManualResumeOnlySendsOutstandingRows() async {
        let session = MarketRadarSession()
        let sample = (1...163).map { observation("ITEM-\($0)") }
        var attempts = [[String]]()
        func reply(_ rows: [RadarObservation]) -> RadarReview.Result {
            .init(picks: rows.prefix(2).map(\.id), watch: [], deferred: rows.dropFirst(2).map(\.id))
        }
        await session.scan(sample.map(\.symbol), cut: monday, spacing: .zero, inspect: { symbol in
            RadarInspection(rows: sample.filter { $0.symbol == symbol }, clouds: [])
        }, review: { rows in
            attempts.append(rows.map(\.id))
            if attempts.count == 2 { throw RadarReview.Failure.timedOut }
            return reply(rows)
        })
        XCTAssertTrue(session.canResume)
        XCTAssertEqual(session.reviewed, Set(attempts[0]))
        XCTAssertEqual(session.foldedRows[.local]?.count, 121)
        XCTAssertEqual(session.message?.contains("180 秒"), true)
        session.close()
        await session.reviewRemaining { rows in
            attempts.append(rows.map(\.id))
            return reply(rows)
        }
        XCTAssertEqual(attempts.map(\.count), [42,42,21,21,21,21,21,16])
        XCTAssertEqual(attempts[1], attempts[2] + attempts[3])
        XCTAssertEqual(attempts.dropFirst(2).flatMap { $0 }.count, 121)
        XCTAssertEqual(Set(attempts.dropFirst(2).flatMap { $0 }).intersection(attempts[0]).count, 0)
        XCTAssertFalse(session.canResume)
        XCTAssertNil(session.message)
        XCTAssertEqual(session.reviewed, Set(sample.map(\.id)))
        XCTAssertEqual(session.selected.count, 3)
        XCTAssertEqual(session.tracking.count, 11)
        XCTAssertEqual(session.foldedRows[.deferred]?.count, 149)
        XCTAssertNil(session.foldedRows[.local])
    }

    @MainActor
    func testOnlyPicksAreExpandedAndTheFullBatchIsAccountedFor() async {
        let session = MarketRadarSession()
        let pending = (1...157).map { observation("ROW-\($0)", stage: .watching) }
        let history = observation("OLD", stage: .active)
        let sample = pending + [history]
        await session.scan(sample.map(\.symbol), cut: monday, spacing: .zero, inspect: { symbol in
            RadarInspection(rows: sample.filter { $0.symbol == symbol }, clouds: [])
        }, review: { rows in
            XCTAssertLessThanOrEqual(rows.count, RadarReview.batchSize)
            let picks = rows.filter { $0 == pending.last }
            let watch = rows.filter { pending.prefix(14).contains($0) }
            return .init(picks: picks.map(\.id), watch: watch.map(\.id),
                         deferred: rows.filter { !picks.contains($0) && !watch.contains($0) }.map(\.id))
        })
        XCTAssertEqual(session.reviewed.count, 157)
        XCTAssertEqual(session.selected.count, 1)
        XCTAssertEqual(session.foldedRows[.tracking]?.count, 14)
        XCTAssertEqual(session.foldedRows[.deferred]?.count, 142)
        XCTAssertEqual(session.foldedRows[.history], [history])
        XCTAssertNil(session.foldedRows[.local])
        let shown = session.selected + session.foldedRows.values.flatMap { $0 }
        XCTAssertEqual(shown.count, sample.count)
        XCTAssertEqual(Set(shown.map(\.id)), Set(sample.map(\.id)))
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

    @MainActor
    func testHistoryRestoresGroupsPinnedSummaryAndOriginalFramesOnDemand() async throws {
        let root = temporaryHistoryDirectory()
        defer { try? FileManager.default.removeItem(at: root) }
        let session = MarketRadarSession(preferences: try isolatedPreferences(), historyDirectory: root)
        await spinUntil { !session.historyLoading }
        let cut = alignedCut()
        let pickFrames = historyFrames(cut: cut)
        let watchFrames = historyFrames(cut: cut, base: 200)
        let pick = observation("PICK", lastClose: try latestClose(pickFrames))
        let watch = observation("WATCH", stage: .watching, lastClose: try latestClose(watchFrames))

        await session.scan([MarketRadar.pinned[0], pick.symbol, watch.symbol], cut: cut, spacing: .zero,
            inspect: { symbol in
                if symbol == MarketRadar.pinned[0] {
                    return RadarInspection(rows: [], clouds: [1, -1, 1, 1])
                }
                if symbol == pick.symbol { return RadarInspection(rows: [pick], clouds: [1, 1, 1, 1], frames: pickFrames) }
                return RadarInspection(rows: [watch], clouds: [-1, -1, -1, -1], frames: watchFrames)
            }, review: { rows in
                let picks = rows.filter { $0.symbol == "PICK" }.map(\.id)
                let watch = rows.filter { $0.symbol == "WATCH" }.map(\.id)
                XCTAssertEqual(picks.count, 1)
                XCTAssertEqual(watch.count, 1)
                return .init(picks: picks, watch: watch, deferred: [])
            })
        await spinUntil { session.history.count == 1 && !session.historySaving }
        XCTAssertEqual(session.history.count, 1)
        let entry = session.history[0]
        XCTAssertNil(entry.symbol)
        XCTAssertEqual(entry.checked, 3)
        XCTAssertEqual(entry.reviewed, 2)
        XCTAssertEqual(entry.pickCount, 1)
        XCTAssertEqual(entry.picks, ["PICK"])

        let restored = MarketRadarSession(preferences: try isolatedPreferences(), historyDirectory: root)
        await spinUntil { !restored.historyLoading }
        XCTAssertEqual(restored.selectedHistoryID, entry.id)
        XCTAssertEqual(restored.rows.map(\.symbol), ["PICK", "WATCH"])
        XCTAssertEqual(restored.selected.map(\.symbol), ["PICK"])
        XCTAssertEqual(restored.foldedRows[.tracking]?.map(\.symbol), ["WATCH"])
        XCTAssertEqual(restored.pinnedResults[MarketRadar.pinned[0]]?.clouds, [1, -1, 1, 1])
        XCTAssertTrue(restored.detail == nil)

        let savedWatch = try XCTUnwrap(restored.rows.first { $0.symbol == "WATCH" })
        restored.preview(savedWatch, store: WorkspaceStore())
        await spinUntil { restored.detail?.frames.count == MarketRadar.periods.count }
        XCTAssertEqual(restored.detail?.frames, watchFrames)
        XCTAssertEqual(restored.detail?.answer, nil)
    }

    @MainActor
    func testHistoryCanReturnFromOlderBatchAndDeletingCurrentBatchDoesNotResurrect() async throws {
        let root = temporaryHistoryDirectory()
        defer { try? FileManager.default.removeItem(at: root) }
        let session = MarketRadarSession(preferences: try isolatedPreferences(), historyDirectory: root)
        await spinUntil { !session.historyLoading }

        func scan(_ symbol: String, _ cut: Double, expectedHistoryCount: Int) async throws {
            let frames = historyFrames(cut: cut)
            let row = observation(symbol, lastClose: try latestClose(frames))
            await session.scan([symbol], cut: cut, spacing: .zero,
                inspect: { _ in RadarInspection(rows: [row], clouds: [1, 1, 1, 1], frames: frames) },
                review: { rows in .init(picks: Array(rows.prefix(1).map(\.id)), watch: [], deferred: []) })
            await spinUntil { session.history.count >= expectedHistoryCount && !session.historySaving }
        }

        let firstCut = alignedCut()
        try await scan("OLDER", firstCut, expectedHistoryCount: 1)
        let firstID = try XCTUnwrap(session.history.first?.id)
        try await scan("NEWER", firstCut + 900, expectedHistoryCount: 2)
        XCTAssertEqual(session.history.count, 2)
        let latestID = try XCTUnwrap(session.history.first?.id)
        XCTAssertNotEqual(firstID, latestID)

        session.showHistory(firstID)
        await spinUntil { !session.historyLoading && session.selectedHistoryID == firstID }
        XCTAssertEqual(session.rows.map(\.symbol), ["OLDER"])
        session.showLatest()
        XCTAssertEqual(session.selectedHistoryID, latestID)
        XCTAssertEqual(session.rows.map(\.symbol), ["NEWER"])

        session.showHistory(latestID)
        await spinUntil { !session.historyLoading && session.selectedHistoryID == latestID }
        session.deleteHistory(latestID)
        await spinUntil { session.history.count == 1 && session.selectedHistoryID == firstID && !session.historyLoading }
        XCTAssertEqual(session.rows.map(\.symbol), ["OLDER"])
        XCTAssertFalse(FileManager.default.fileExists(atPath: root.appendingPathComponent(latestID.uuidString).path))

        let reopened = MarketRadarSession(preferences: try isolatedPreferences(), historyDirectory: root)
        await spinUntil { !reopened.historyLoading }
        XCTAssertEqual(reopened.history.map(\.id), [firstID])
        XCTAssertEqual(reopened.selectedHistoryID, firstID)
        XCTAssertEqual(reopened.rows.map(\.symbol), ["OLDER"])
    }

    @MainActor
    func testIndependentSingleHistoryRestoresAnswerAndDeletingItClearsSingleCache() async throws {
        let root = temporaryHistoryDirectory()
        defer { try? FileManager.default.removeItem(at: root) }
        let store = WorkspaceStore()
        let session = MarketRadarSession(preferences: try isolatedPreferences(), historyDirectory: root)
        await spinUntil { !session.historyLoading }
        let cut = alignedCut()
        let frames = historyFrames(cut: cut, base: 300)
        let row = observation("SOLO", lastClose: try latestClose(frames))
        let inspection = RadarInspection(rows: [row], clouds: [1, 1, 1, 1], frames: frames)
        var loads = 0
        session.previewSymbol(row.symbol, store: store, now: Date(timeIntervalSince1970: cut), load: { _, _, _ in
            loads += 1
            return inspection
        })
        await spinUntil { session.detail?.image != nil }
        let answer = deepAnswer(for: row)
        session.reviewDetail(store: store, review: { _, _ in answer })
        await spinUntil { session.history.count == 1 && !session.historySaving && session.detail?.answer == answer }
        XCTAssertEqual(loads, 1)
        let entry = try XCTUnwrap(session.history.first)
        XCTAssertEqual(entry.symbol, row.symbol)
        XCTAssertEqual(entry.answerCount, 1)
        XCTAssertEqual(entry.picks, [row.symbol])

        let reopened = MarketRadarSession(preferences: try isolatedPreferences(), historyDirectory: root)
        await spinUntil { !reopened.historyLoading }
        reopened.showHistory(entry.id)
        await spinUntil { !reopened.historyLoading && reopened.detail?.answer == answer }
        XCTAssertEqual(reopened.detail?.frames, frames)
        XCTAssertEqual(reopened.detail?.independent, true)

        session.deleteHistory(entry.id)
        await spinUntil { session.history.isEmpty && !session.historySaving }
        XCTAssertNil(session.detail)
        session.previewSymbol(row.symbol, store: store, now: Date(timeIntervalSince1970: cut), load: { _, _, _ in
            loads += 1
            return inspection
        })
        await spinUntil { loads == 2 && session.detail != nil }
        XCTAssertEqual(loads, 2, "A deleted independent answer must not be recovered from the singles cache.")

        let reopenedAgain = MarketRadarSession(preferences: try isolatedPreferences(), historyDirectory: root)
        await spinUntil { !reopenedAgain.historyLoading }
        XCTAssertTrue(reopenedAgain.history.isEmpty)
    }

    @MainActor
    func testFailedAndCancelledScansLeaveCompletedHistoryUntouched() async throws {
        let root = temporaryHistoryDirectory()
        defer { try? FileManager.default.removeItem(at: root) }
        let session = MarketRadarSession(preferences: try isolatedPreferences(), historyDirectory: root)
        await spinUntil { !session.historyLoading }
        let cut = alignedCut()
        let baselineFrames = historyFrames(cut: cut)
        let baseline = observation("BASE", lastClose: try latestClose(baselineFrames))
        await session.scan([baseline.symbol], cut: cut, spacing: .zero,
            inspect: { _ in RadarInspection(rows: [baseline], clouds: [], frames: baselineFrames) },
            review: { rows in .init(picks: Array(rows.prefix(1).map(\.id)), watch: [], deferred: []) })
        await spinUntil { session.history.count == 1 && !session.historySaving }
        let savedID = try XCTUnwrap(session.history.first?.id)

        let failed = observation("FAILED", stage: .watching)
        await session.scan([failed.symbol], cut: cut + 900, spacing: .zero,
            inspect: { _ in RadarInspection(rows: [failed], clouds: []) },
            review: { _ in throw RadarReview.Timeout(stage: .awaitingReply) })
        XCTAssertEqual(session.history.map(\.id), [savedID])
        XCTAssertEqual(session.asOf, Date(timeIntervalSince1970: cut))
        XCTAssertTrue(session.canResume)

        let gate = MarketRadarTestGate()
        let cancelled = Task { @MainActor in
            await session.scan(["CANCEL"], cut: cut + 1_800, spacing: .zero,
                inspect: { _ in
                    await gate.block()
                    return nil
                }, review: { _ in .init(picks: [], watch: [], deferred: []) })
        }
        await gate.waitUntilBlocked()
        cancelled.cancel()
        await gate.release()
        await cancelled.value
        session.stop()
        XCTAssertEqual(session.history.map(\.id), [savedID])
        XCTAssertEqual(session.asOf, Date(timeIntervalSince1970: cut))
        XCTAssertFalse(session.canResume)
    }

    @MainActor
    func testCorruptHistoryIsReportedAndLeftOnDisk() async throws {
        let root = temporaryHistoryDirectory()
        defer { try? FileManager.default.removeItem(at: root) }
        let session = MarketRadarSession(preferences: try isolatedPreferences(), historyDirectory: root)
        await spinUntil { !session.historyLoading }
        let frames = historyFrames(cut: alignedCut())
        let row = observation("CORRUPT", lastClose: try latestClose(frames))
        await session.scan([row.symbol], cut: alignedCut(), spacing: .zero,
            inspect: { _ in RadarInspection(rows: [row], clouds: [], frames: frames) },
            review: { rows in .init(picks: Array(rows.prefix(1).map(\.id)), watch: [], deferred: []) })
        await spinUntil { session.history.count == 1 && !session.historySaving }
        let id = try XCTUnwrap(session.history.first?.id)
        let snapshotURL = root.appendingPathComponent(id.uuidString).appendingPathComponent("snapshot.json")
        let damaged = Data("broken archive".utf8)
        try damaged.write(to: snapshotURL, options: .atomic)

        let reopened = MarketRadarSession(preferences: try isolatedPreferences(), historyDirectory: root)
        await spinUntil { !reopened.historyLoading }
        XCTAssertEqual(reopened.history.map(\.id), [id])
        XCTAssertNil(reopened.selectedHistoryID)
        XCTAssertNotNil(reopened.historyError)
        reopened.showHistory(id)
        await spinUntil { !reopened.historyLoading }
        XCTAssertEqual(reopened.history.map(\.id), [id])
        XCTAssertEqual(try Data(contentsOf: snapshotURL), damaged)
        XCTAssertNotNil(reopened.historyError)
    }

    @MainActor
    func testHistoryWriteFailureIsVisibleAndDoesNotDiscardSessionRows() async throws {
        let parent = FileManager.default.temporaryDirectory.appendingPathComponent("MarketRadarTestFile-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: parent) }
        try Data("file where directory should be".utf8).write(to: parent)
        let session = MarketRadarSession(preferences: try isolatedPreferences(), historyDirectory: parent)
        await spinUntil { !session.historyLoading }
        let frames = historyFrames(cut: alignedCut())
        let row = observation("WRITE", lastClose: try latestClose(frames))
        await session.scan([row.symbol], cut: alignedCut(), spacing: .zero,
            inspect: { _ in RadarInspection(rows: [row], clouds: [], frames: frames) },
            review: { rows in .init(picks: Array(rows.prefix(1).map(\.id)), watch: [], deferred: []) })
        await spinUntil { !session.historySaving && session.historyError != nil }
        XCTAssertEqual(session.rows.map(\.symbol), [row.symbol])
        XCTAssertTrue(session.history.isEmpty)
        XCTAssertNotNil(session.historyError)
    }

    @MainActor
    func testDefaultTestSessionsDoNotTouchUserHistoryOrShareAnalyzePreference() {
        let first = MarketRadarSession()
        XCTAssertFalse(first.historyLoading)
        XCTAssertFalse(first.autoAnalyze)
        first.autoAnalyze = true
        let second = MarketRadarSession()
        XCTAssertFalse(second.autoAnalyze)
        XCTAssertTrue(second.history.isEmpty)
    }
}

import AppKit
import XCTest
@testable import SpikeDesktop

final class RadarDeepReviewTests: XCTestCase {
    private let cut = 1_796_014_800.0

    private func observation(_ kind: PlaybookModelKind = .m1d) -> RadarObservation {
        RadarObservation(symbol: "SECRET-USDT-SWAP", period: .h1, kind: kind, stage: .watching,
            isLong: kind.isLong ?? false, score: 88, clouds: [-1,-1,1,1], level: 91234.55, zoneLow: 91555.25,
            zoneHigh: 91999.95, lastClose: 91666.23, movesBP: [-7,-4,5,2], time: cut - 3600,
            expires: nil, hasGap: true, hasTrendline: false)
    }

    private func fixture() -> [[Candle]] {
        MarketRadar.periods.map { period in
            let end = floor(cut / period.seconds) * period.seconds
            return (1...80).reversed().map { i in
                let price = 91667.23 - Double(i)
                return Candle(time: end - Double(i)*period.seconds, open: price-1, high: price+1,
                              low: price-2, close: price, volume: 8)
            }
        }
    }

    private func answer(_ ids: [Int] = [4,2,3,1]) -> RadarDeepReview.Answer {
        .init(frames: ["12H", "4H", "1H", "15m"],
              checks: ids.map { .init(id: $0, state: .unknown, fact: "未确认") }, next: "等后续独立回踩")
    }

    func testOnlyDeepReviewAttachesAnonymousSheetAndUsesSelectedRuleFamily() throws {
        let base = URL(fileURLWithPath: "/tmp/mock")
        let args = RadarReview.arguments(model: RadarDeepReview.model, effort: RadarDeepReview.effort,
            schema: base, output: base, image: base.appendingPathComponent("frames.png"))
        XCTAssertTrue(args.contains("gpt-6.3-astra") && args.contains("model_reasoning_effort=\"ultra\""))
        XCTAssertTrue(args.contains("--image") && args.contains("--ephemeral") && args.contains("--ignore-user-config"))
        let light = RadarReview.arguments(model: RadarReview.model, effort: RadarReview.effort, schema: base, output: base, image: nil)
        XCTAssertFalse(light.contains("--image"))
        XCTAssertTrue(light.contains("gpt-6-luna"))
        let prompt = RadarDeepReview.prompt(for: observation())
        XCTAssertTrue(prompt.contains("单列观察") && prompt.contains("1.618"))
        XCTAssertTrue(RadarDeepReview.prompt(for: observation(.m2a)).contains("蓄势极值"))
        XCTAssertTrue(RadarDeepReview.prompt(for: observation(.none)).contains("无 V3 模型"))
        XCTAssertTrue(RadarDeepReview.prompt(for: observation(.m4a)).contains("不推断 SMT"))
        for text in ["SECRET","USDT","91555","91666","91999","91234","1796014800"] {
            XCTAssertFalse(prompt.contains(text))
        }
        _ = try JSONSerialization.jsonObject(with: Data(RadarDeepReview.schema.utf8))
    }

    func testSingleChartCannotConfirmBenchmarkDivergenceOrMarketLeadership() throws {
        let reply = RadarDeepReview.Answer(frames: answer().frames,
            checks: (1...4).map { .init(id: $0, state: .met, fact: "OK") }, next: "Wait")
        let data = try JSONEncoder().encode(reply)
        let a = try RadarDeepReview.validate(data, for: observation(.m4a))
        let b = try RadarDeepReview.validate(data, for: observation(.m4b))
        XCTAssertEqual(a.checks.map(\.state), [.met, .unknown, .met, .met])
        XCTAssertEqual(b.checks.map(\.state), [.unknown, .met, .met, .met])
        XCTAssertNotEqual(RadarDeepReview.rules(for: observation(.m4a)).checks,
                          RadarDeepReview.rules(for: observation(.m4b)).checks)
    }

    func testFullChecklistIsMandatoryAndOverridesAreLocal() throws {
        var row = observation()
        func validate(_ answer: RadarDeepReview.Answer) throws -> RadarDeepReview.Answer {
            try RadarDeepReview.validate(JSONEncoder().encode(answer), for: row)
        }
        XCTAssertThrowsError(try validate(answer([1,1,2,3])))
        XCTAssertThrowsError(try validate(answer([1,2,3])))
        XCTAssertThrowsError(try validate(answer([1,2,3,5])))
        XCTAssertThrowsError(try validate(.init(frames: ["1H"], checks: answer().checks, next: "等")))
        XCTAssertThrowsError(try validate(.init(frames: answer().frames, checks: answer().checks, next: "   ")))
        let valid = try validate(answer())
        XCTAssertEqual(valid.checks.map(\.id), [1,2,3,4])
        row.evidence.outsideRun = 13
        XCTAssertTrue(valid.headline(for: row).contains("单列"))
        XCTAssertTrue(valid.headline(for: observation(.none)).contains("无入场确认"))
        XCTAssertTrue(valid.headline(for: observation(.m2d)).contains("否决"))
    }

    @MainActor
    func testHistoricalResultSurvivesReentryCancellationAndPartialFailure() async throws {
        let suite = "DeepTest." + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let store = WorkspaceStore()
        let radar = MarketRadarSession(preferences: defaults)
        let row = observation()
        radar.toggle(store: store)
        await radar.scan([row.symbol], cut: cut, spacing: .zero, inspect: { _ in
            RadarInspection(rows: [row], clouds: row.clouds)
        }, review: { _ in .init(picks: [row.id], watch: [], deferred: []) })
        let bucket = floor(cut / 900) * 900
        XCTAssertFalse(radar.isHistorical(at: Date(timeIntervalSince1970: bucket + 899)))
        XCTAssertTrue(radar.isHistorical(at: Date(timeIntervalSince1970: bucket + 900)))
        radar.toggle(store: store)
        radar.toggle(store: store)
        XCTAssertTrue(radar.visible)
        XCTAssertNil(radar.phase)
        XCTAssertEqual(radar.selected, [row])
        radar.start(store: store)
        radar.stop()
        XCTAssertEqual(radar.selected, [row])
        XCTAssertEqual(radar.asOf?.timeIntervalSince1970, cut)
        await radar.scan(["UNAVAILABLE"], cut: cut + 1800, spacing: .zero, inspect: { _ in nil },
                         review: { _ in XCTFail("No input"); throw RadarReview.Failure.invalid })
        XCTAssertEqual(radar.selected, [row])
        XCTAssertEqual(radar.asOf?.timeIntervalSince1970, cut)
        await radar.scan(["EMPTY"], cut: cut + 2700, spacing: .zero, inspect: { _ in
            RadarInspection(rows: [], clouds: [])
        }, review: { _ in XCTFail("No input"); throw RadarReview.Failure.invalid })
        XCTAssertTrue(radar.rows.isEmpty)
        XCTAssertEqual(radar.asOf?.timeIntervalSince1970, cut + 2700)
    }

    @MainActor
    func testWatchlistKeepsLogoAndFitsQuotesWhenResized() throws {
        let cell = WatchlistRowCellView(identifier: .init("LogoTest"))
        let colors = NativeWatchlistTableView.NativeColors(from: .resolve(.midnightSlate, systemScheme: .dark))
        for density in AppDensity.allCases {
            cell.configure(symbol: "PEPE-USDT-SWAP", selected: true, hovered: false, canRemove: true,
                           flagColor: .red, price: 0.0000035, diff: nil, changePct: -19.84,
                           colors: colors, density: density, onToggleFlag: {}, onRemove: {})
            for width: CGFloat in [338, 264, 288, 305, 306, 440] {
                cell.setFrameSize(NSSize(width: width, height: density.watchlistRowHeight))
                cell.layoutSubtreeIfNeeded()
                XCTAssertFalse(cell.iconView.isHidden)
                XCTAssertNotNil(cell.iconView.image)
                XCTAssertGreaterThanOrEqual(cell.iconView.frame.width, 18)
                XCTAssertLessThanOrEqual(cell.analysisButton.frame.maxX, cell.iconView.frame.minX)
                let labels = cell.subviews.compactMap { $0 as? NSTextField }.sorted { $0.frame.minX < $1.frame.minX }
                XCTAssertEqual(labels.count, 3)
                let name = try XCTUnwrap(labels.first)
                XCTAssertGreaterThan(name.frame.minX, cell.iconView.frame.maxX)
                XCTAssertTrue(["PEPE", "PEPEUSDT.P"].contains(name.stringValue))
                XCTAssertLessThanOrEqual(name.fittingSize.width, name.frame.width)
                if width == 440 { XCTAssertEqual(name.stringValue, "PEPEUSDT.P") }
                XCTAssertEqual(labels.dropFirst().map(\.stringValue), ["0.0000035", "−19.84%"])
                for (left, right) in zip(labels, labels.dropFirst()) {
                    XCTAssertLessThan(left.frame.maxX, right.frame.minX)
                    XCTAssertLessThanOrEqual(right.fittingSize.width, right.frame.width, right.stringValue)
                }
            }
        }
    }

    @MainActor
    func testWatchlistNameUsesFreeSpaceWithoutMovingTheQuoteEdge() throws {
        let cell = WatchlistRowCellView(identifier: .init("TickerTest"))
        let colors = NativeWatchlistTableView.NativeColors(from: .resolve(.midnightSlate, systemScheme: .dark))
        cell.setFrameSize(NSSize(width: 264, height: 34))
        var edge: CGFloat?
        for (base, price) in [("BTC", 44818.0), ("ETH", 1402.35), ("TRUMP", 0.79390),
                              ("PEPE", 0.0000035), ("JELLYJELLY", 0.0000035), ("1000RATS", 0.0000035)] {
            cell.configure(symbol: base + "-USDT-SWAP", selected: false, hovered: false, canRemove: true,
                           flagColor: nil, price: price, diff: nil, changePct: -13.42, colors: colors,
                           density: .standard, onToggleFlag: {}, onRemove: {})
            cell.layoutSubtreeIfNeeded()
            let labels = cell.subviews.compactMap { $0 as? NSTextField }.sorted { $0.frame.minX < $1.frame.minX }
            let name = try XCTUnwrap(labels.first)
            let quote = try XCTUnwrap(labels.dropFirst().first)
            XCTAssertEqual(name.stringValue, base.count <= 5 ? base + "USDT.P" : base)
            for tick in [price, 7.0, 0.0000035, 100001.0, price] {
                cell.updatePriceOnly(price: tick, diff: nil, changePct: -13.42, colors: colors)
                cell.layoutSubtreeIfNeeded()
                if edge == nil { edge = quote.frame.maxX }
                XCTAssertEqual(quote.frame.maxX, edge)
                XCTAssertGreaterThan(quote.frame.minX, name.frame.maxX)
                XCTAssertTrue([base, base + "USDT.P"].contains(name.stringValue))
                XCTAssertLessThanOrEqual(name.fittingSize.width, name.frame.width, base)
                XCTAssertLessThanOrEqual(quote.fittingSize.width, quote.frame.width, quote.stringValue)
            }
        }
    }

    @MainActor
    func testWatchlistAnalysisTapSurvivesCellReuseWithoutOverlappingFlagOrDelete() {
        let cell = WatchlistRowCellView(identifier: .init("RadarTest"))
        var opened = [String]()
        for (i, symbol) in MarketRadar.pinned.enumerated() {
            cell.frame = NSRect(x: 0, y: 0, width: i == 0 ? 338 : 278, height: 32)
            cell.bindAnalysis(symbol: symbol, enabled: true, dark: true, emphasized: false) { opened.append(symbol) }
            cell.layoutSubtreeIfNeeded()
            XCTAssertFalse(cell.analysisButton.frame.intersects(cell.flagHitArea.frame))
            XCTAssertFalse(cell.analysisButton.frame.intersects(cell.removeButton.frame))
            XCTAssertTrue(cell.analysisButton.frame.width > 0)
            cell.analysisButton.performClick(nil)
        }
        cell.bindAnalysis(symbol: "REPLAY", enabled: false, dark: true, emphasized: false) { XCTFail("Disabled") }
        cell.triggerAnalysis()
        XCTAssertEqual(opened, MarketRadar.pinned)
    }

    @MainActor
    func testDirectReadWithNoCandidateNeverScansOrInventsDirectionAndSendsOnlyAnonymousImage() async throws {
        let session = MarketRadarSession()
        let store = WorkspaceStore()
        let now = Date(timeIntervalSince1970: cut)
        let frames = fixture()
        let original = store.activeTab.symbol
        let mock = RadarInspection(rows: [], clouds: [1,1,1,1], frames: frames)
        var loads = 0
        for symbol in MarketRadar.pinned + ["EXAMPLE-USDT-SWAP"] {
            session.previewSymbol(symbol, store: store, now: now) { name, _, time in
                loads += 1
                XCTAssertEqual(name, symbol)
                XCTAssertEqual(time, self.cut)
                return mock
            }
            for _ in 0..<200 where session.detail?.image == nil { try await Task.sleep(for: .milliseconds(10)) }
            let detail = try XCTUnwrap(session.detail)
            XCTAssertNil(session.phase)
            XCTAssertTrue(session.queue.isEmpty)
            XCTAssertTrue(session.rows.isEmpty)
            XCTAssertTrue(session.visible)
            XCTAssertEqual(detail.item.symbol, symbol)
            XCTAssertTrue(detail.item.overview)
            XCTAssertFalse(detail.item.cloudOnly)
            XCTAssertFalse(detail.item.reviewable)
            XCTAssertTrue(RadarReview.candidates([detail.item]).isEmpty)
            XCTAssertEqual(store.activeTab.symbol, original)
            let prompt = RadarDeepReview.prompt(for: detail.item)
            XCTAssertFalse(prompt.contains("观察空"))
            XCTAssertFalse(prompt.contains(symbol))
            let local = try XCTUnwrap(detail.localImage)
            let anonymous = try XCTUnwrap(detail.image)
            XCTAssertNotEqual(anonymous, local)
            XCTAssertFalse(detail.running)
            let response = answer()
            session.reviewDetail(store: store) { _, png in
                XCTAssertEqual(png, anonymous)
                return response
            }
            for _ in 0..<60 where session.detail?.answer == nil { try await Task.sleep(for: .milliseconds(5)) }
            session.close()
            session.previewSymbol(symbol, store: store, now: now) { _,_,_ in XCTFail("Duplicate fetch"); return nil }
            XCTAssertEqual(session.detail?.answer, response)
            session.dismissDetail()
        }
        XCTAssertEqual(loads, 3)
        session.previewSymbol("MISSING", store: store, now: now) { _,_,_ in nil }
        for _ in 0..<60 where session.loadingError == nil { try await Task.sleep(for: .milliseconds(5)) }
        XCTAssertNotNil(session.loadingError)
        XCTAssertNil(session.detail)
        session.close()
        store.activeTab.barReplayPicking = true
        session.previewSymbol("REPLAY", store: store) { _,_,_ in XCTFail("No live read in replay"); return nil }
        XCTAssertFalse(session.visible)
        XCTAssertNil(session.loadingSymbol)
    }

    func testShanghaiAxesUseOpenLabelsAndIndependentCloseTimes() {
        let cut = ISO8601DateFormatter().date(from: "2026-12-15T12:27:00+08:00")!.timeIntervalSince1970
        let times = MarketRadar.periods.map { period in
            RadarChartSheet.localTime(floor(cut / period.seconds) * period.seconds, day: true)
        }
        XCTAssertEqual(times, ["12/15 08:00", "12/15 12:00", "12/15 12:00", "12/15 12:15"])
    }

    @MainActor
    func testLocalPreviewSingleFlightAndCachedResultRemainBoundToOriginalCut() async throws {
        let radar = MarketRadarSession()
        let store = WorkspaceStore()
        let row = observation()
        let frames = fixture()
        await radar.scan([row.symbol], cut: cut, spacing: .zero, inspect: { _ in
            RadarInspection(rows: [row], clouds: row.clouds, frames: frames)
        }, review: { _ in .init(picks: [], watch: [], deferred: [row.id]) })
        radar.preview(row, store: store)
        for _ in 0..<200 where radar.detail?.image == nil {
            try await Task.sleep(for: .milliseconds(10))
        }
        let image = try XCTUnwrap(radar.detail?.image)
        XCTAssertEqual(radar.detail?.cut.timeIntervalSince1970, cut)
        XCTAssertFalse(radar.detail?.running ?? true)
        var calls = 0
        let response = answer([1,2,3,4])
        for _ in 0..<2 {
            radar.reviewDetail(store: store) { candidate, png in
                calls += 1
                XCTAssertEqual(candidate, row)
                XCTAssertEqual(png, image)
                return response
            }
        }
        for _ in 0..<100 where radar.detail?.answer == nil { try await Task.sleep(for: .milliseconds(5)) }
        XCTAssertEqual(calls, 1)
        XCTAssertTrue(radar.hasAnswer(row))
        radar.close()
        radar.preview(row, store: store)
        XCTAssertEqual(radar.detail?.answer, response)
        radar.reviewDetail(store: store) { _,_ in XCTFail("No repeat charge"); return response }
        XCTAssertTrue(radar.picks.isEmpty)
        radar.dismissDetail()
        let future = frames.map { $0 + [Candle(time: $0.last!.time + 99999, open: 1, high: 2, low: 1, close: 2)] }
        await radar.scan([row.symbol], cut: cut, spacing: .zero, inspect: { _ in
            RadarInspection(rows: [row], clouds: row.clouds, frames: future)
        }, review: { _ in XCTFail("Lightweight results should be reused"); throw RadarReview.Failure.invalid })
        radar.preview(row, store: store)
        XCTAssertNil(radar.detail?.image)
        XCTAssertNotNil(radar.detail?.error)
        XCTAssertFalse(radar.hasAnswer(row))
        radar.reviewDetail(store: store) { _,_ in XCTFail("No incomplete data"); return response }
    }
}

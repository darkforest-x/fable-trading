import XCTest
@testable import SpikeDesktop

final class WeightedFundingTests: XCTestCase {
    private let hour: Double = 1_797_501_600
    private let boss = WeightedFundingQuery(source: .coinBoss, symbol: "BTC-USDT-SWAP", period: .m5)
    private let glass = WeightedFundingQuery(source: .coinGlass, symbol: "ETHUSDT.P", period: .h1)

    func testQueryIsolationAndAuthentication() throws {
        let publicRequest = try boss.request(key: "unused")
        XCTAssertEqual(publicRequest.url?.host, "www.coinboss.com")
        XCTAssertTrue(publicRequest.url!.query!.contains("coin=BTC"))
        XCTAssertTrue(publicRequest.url!.query!.contains("iv=1h"))
        XCTAssertNil(publicRequest.value(forHTTPHeaderField: "CG-API-KEY"))
        XCTAssertThrowsError(try glass.request(key: nil))
        XCTAssertThrowsError(try glass.request(key: "abc\n123"))
        let request = try glass.request(key: "example-test-token")
        XCTAssertEqual(request.url?.host, "open-api-v4.coinglass.com")
        XCTAssertEqual(request.value(forHTTPHeaderField: "CG-API-KEY"), "example-test-token")
        XCTAssertFalse(request.url!.absoluteString.contains("example-test-token"))
        XCTAssertTrue(request.url!.query!.contains("symbol=ETH&interval=1h"))
        XCTAssertThrowsError(try WeightedFundingQuery(source: .coinBoss, symbol: "BTC&x=1", period: .h1).request(key: nil))
    }

    func testWeightedFractionNotAverageAndCoinGlassAlreadyPercent() throws {
        let row = #"{"success":true,"coin":"BTC","data":{"funding":[{"t":1797501600000,"w":-0.00003548,"avg":0.1},{"t":1797505200000,"w":null}]}}"#
        let data = try WeightedFundingHistory.decode(Data(row.utf8), for: boss)
        XCTAssertEqual(data.points.count, 1)
        XCTAssertEqual(try XCTUnwrap(data.points[Int64(hour)]), -0.003548, accuracy: 1e-10)
        let cg = #"{"code":"0","data":[{"time":1797501600000,"open":"0.5","close":"0.003548"},{"time":1797505200000,"close":-0.01}]}"#
        let official = try WeightedFundingHistory.decode(Data(cg.utf8), for: glass)
        XCTAssertEqual(official.points[Int64(hour)], 0.003548)
        XCTAssertEqual(official.points[Int64(hour) + 3600], -0.01)
        XCTAssertNil(official.percent(open: hour, period: .m15, asOf: hour + 900))
        XCTAssertNil(official.percent(open: hour, period: .h1, asOf: hour + 900, replaying: true))
        XCTAssertEqual(official.percent(open: hour, period: .h1, asOf: hour + 3600, replaying: true), 0.003548)
    }

    func testMissingCoverageAndErrorsAreNotRenderedAsZero() {
        let cases = [
            #"{"success":true,"coin":"ETH","data":{"funding":[{"t":1797501600000,"w":0.21}]}}"#,
            #"{"success":true,"coin":"BTC","data":{"funding":[]}}"#,
            #"{"success":false}"#, "unknown"]
        for text in cases {
            XCTAssertThrowsError(try WeightedFundingHistory.decode(Data(text.utf8), for: boss))
        }
        XCTAssertThrowsError(try WeightedFundingHistory.decode(Data(#"{"code":"401"}"#.utf8), for: glass)) {
            XCTAssertEqual($0 as? WeightedFundingError, .denied)
        }
    }

    func testHourlySnapshotsStayCausalAcrossPeriodsAndGaps() {
        let data = WeightedFundingHistory(query: boss, points: [Int64(hour): 1, Int64(hour)+3600: 2,
                                                               Int64(hour)+10800: 3, Int64(hour)+14400: 4])
        XCTAssertNil(data.percent(open: hour, period: .h1, asOf: hour - 1))
        XCTAssertEqual(data.percent(open: hour + 3300, period: .m5, asOf: hour + 3600), 1)
        XCTAssertEqual(data.percent(open: hour, period: .h1, asOf: hour + 3600), 1)
        XCTAssertEqual(data.percent(open: hour, period: .h4, asOf: hour + 3600), 2)
        XCTAssertNil(data.percent(open: hour + 7200, period: .m1, asOf: hour + 14400))
        XCTAssertEqual(data.percent(open: hour, period: .h4, asOf: hour + 14400), 3)
    }

    @MainActor func testReplayAndSessionAreSourceAndSymbolScoped() async throws {
        let replay = WeightedFundingQuery(source: .coinGlass, symbol: "ETH-USDT-SWAP", period: .h1, replayClose: hour)
        XCTAssertGreaterThanOrEqual(try XCTUnwrap(replay.endMilliseconds), Int64(hour * 1000))
        let access = WeightedFundingAccess(environment: [:])
        let feed = WeightedFundingFeed()
        access.use("test-token")
        await feed.follow(replay, access: access) { query, key in
            XCTAssertEqual(key, "test-token")
            return WeightedFundingHistory(query: query, points: [123: 2])
        }
        XCTAssertEqual(feed.history(for: replay)?.points[123], 2)
        XCTAssertNil(feed.history(for: glass))
        XCTAssertNil(feed.history(for: boss))
        await feed.follow(nil, access: access)
        XCTAssertNil(feed.history(for: replay))
        await feed.follow(replay, access: access) { _, _ in
            XCTFail("A recent identical replay page should come from cache")
            throw WeightedFundingError.invalid
        }
        XCTAssertEqual(feed.history(for: replay)?.points[123], 2)
        access.use("")
        let changed = WeightedFundingQuery(source: .coinGlass, symbol: "ETH-USDT-SWAP",
                                           period: .h1, replayClose: hour, credentialVersion: access.version)
        XCTAssertNil(feed.history(for: changed))
    }

    @MainActor func testTabUsesVisibleReplayBarsAndCurrentMarket() throws {
        let access = WeightedFundingAccess(environment: [:])
        let tab = ChartTabState(symbol: "SOL-USDT-SWAP", period: .m5)
        XCTAssertNil(tab.weightedFundingQuery(source: nil, access: access))
        tab.barReplayActive = true
        tab.barReplayPicking = false
        tab.barReplayCursorTime = hour + 300
        tab.barReplaySourceCandles = []
        XCTAssertNil(tab.weightedFundingQuery(source: .coinBoss, access: access))
        tab.barReplaySourceCandles = [hour, hour + 300, hour + 600].map {
            Candle(time: $0, open: 10, high: 12, low: 9, close: 11)
        }
        let cg = try XCTUnwrap(tab.weightedFundingQuery(source: .coinGlass, access: access))
        XCTAssertEqual(cg.coin, "SOL")
        XCTAssertEqual(cg.interval, .m5)
        XCTAssertEqual(cg, WeightedFundingQuery(source: .coinGlass, symbol: tab.symbol, period: .m5,
                                                replayClose: hour + 300))
        let cb = try XCTUnwrap(tab.weightedFundingQuery(source: .coinBoss, access: access))
        XCTAssertEqual(cb.interval, .h1)
        XCTAssertNil(cb.endMilliseconds)
        tab.symbol = "ZEC-USDT-SWAP"
        XCTAssertEqual(tab.weightedFundingQuery(source: .coinBoss, access: access)?.coin, "ZEC")
        access.use("example-test-token")
        XCTAssertEqual(tab.weightedFundingQuery(source: .coinGlass, access: access)?.credentialVersion, 1)
        XCTAssertEqual(tab.weightedFundingQuery(source: .coinBoss, access: access)?.credentialVersion, 0)
    }

    func testPanePersistenceAndIndependenceFromBybit() throws {
        var original = ChartOverlayConfig()
        original.showBybitFunding = true
        let oldData = try JSONEncoder().encode(original)
        XCTAssertFalse(String(decoding: oldData, as: UTF8.self).contains("weightedFunding"))
        var overlay = try JSONDecoder().decode(ChartOverlayConfig.self, from: oldData)
        XCTAssertNil(overlay.activeFundingSource)
        XCTAssertTrue(overlay.activeSubPaneSpecs.isEmpty)
        overlay.showWeightedFunding = true
        XCTAssertEqual(overlay.activeFundingSource, .coinBoss)
        XCTAssertEqual(overlay.activeSubPaneSpecs.map { $0.kind }, [.weightedFunding])
        overlay.weightedFundingSource = .coinGlass
        overlay.subPaneHeights[.weightedFunding] = 168
        let ws = PersistedWorkspace(tabs: [PersistedChartTab(symbol: "BTC-USDT-SWAP", period: "1H",
                                                              overlay: overlay)])
        let encoded = try JSONEncoder().encode(ws)
        var restored = try XCTUnwrap(PersistedWorkspace.decodeTabs(from: encoded).first?.overlay)
        XCTAssertEqual(restored.activeFundingSource, .coinGlass)
        XCTAssertEqual(restored.activeSubPaneSpecs.first?.height, 168)
        restored.hiddenSubPanes.insert(.weightedFunding)
        XCTAssertNil(restored.activeFundingSource)
        restored.disableSubPane(.weightedFunding)
        XCTAssertFalse(restored.showWeightedFunding)
        XCTAssertTrue(restored.activeSubPaneSpecs.isEmpty)
        restored.showWeightedFunding = true
        XCTAssertEqual(restored.activeFundingSource, .coinGlass)
        XCTAssertFalse(restored.hiddenSubPanes.contains(.weightedFunding))
    }

    @MainActor func testNoFallbackOrNetworkWhenOfficialKeyMissingOrDisabled() async {
        let access = WeightedFundingAccess(environment: [:])
        let feed = WeightedFundingFeed()
        await feed.follow(nil, access: access) { _, _ in
            XCTFail("A disabled indicator must never make a request")
            throw WeightedFundingError.invalid
        }
        await feed.follow(glass, access: access)
        XCTAssertEqual(feed.history(for: glass)?.message, WeightedFundingError.missingKey.message)
        XCTAssertNil(feed.history(for: boss))
        XCTAssertTrue(feed.history(for: glass)?.points.isEmpty == true)
    }

    @MainActor func testCancelledResponseCannotRepopulateClosedIndicator() async {
        let feed = WeightedFundingFeed()
        let access = WeightedFundingAccess(environment: [:])
        let started = expectation(description: "started")
        let request = Task {
            await feed.follow(boss, access: access) { query, _ in
                started.fulfill()
                try? await Task.sleep(for: .seconds(5))
                return WeightedFundingHistory(query: query, points: [123: 1])
            }
        }
        await fulfillment(of: [started], timeout: 3)
        request.cancel()
        await feed.follow(nil, access: access)
        await request.value
        XCTAssertNil(feed.history(for: boss))
    }
}

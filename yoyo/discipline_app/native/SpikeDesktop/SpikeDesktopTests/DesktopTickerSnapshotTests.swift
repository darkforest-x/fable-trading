import XCTest
@testable import SpikeDesktop

private actor TickerProbe: DesktopTickerSource {
    let baseline: DesktopTickerSnapshot
    let feed: DesktopQuoteSnapshot?
    let onRead: (@MainActor @Sendable () -> Void)?
    private var localReads = 0
    private var directReads = 0

    init(_ snapshot: DesktopTickerSnapshot, _ feed: DesktopQuoteSnapshot?,
         onRead: (@MainActor @Sendable () -> Void)? = nil) {
        self.baseline = snapshot
        self.feed = feed
        self.onRead = onRead
    }

    func localTickerInputs() async -> (DesktopTickerSnapshot, DesktopQuoteSnapshot)? {
        localReads += 1
        await onRead?()
        return feed.map { (baseline, $0) }
    }

    func fetchOkxSwapTickers() async -> [String: OkxSwapTickerInfo] {
        directReads += 1
        return baseline.directTickers()
    }

    var counts: [Int] { [localReads, directReads] }
}

final class DesktopTickerSnapshotTests: XCTestCase {
    private let symbol = "BTC-USDT-SWAP"
    private lazy var now = Date()
    private var ms: Double { now.timeIntervalSince1970 * 1000 }

    private func basis(at date: Date? = nil) -> DesktopTickerSnapshot {
        DesktopTickerSnapshot(rows: [
            OkxTickerRow(instId: symbol, last: "101", open24h: "100", volCcy24h: "20", ts: String(ms - 20_000)),
            OkxTickerRow(instId: "TESTA-USDT-SWAP", last: "3", open24h: nil, volCcy24h: "0", ts: nil),
            OkxTickerRow(instId: "BTC-USD-SWAP", last: "80", open24h: nil, volCcy24h: nil, ts: nil)
        ], receivedAt: date ?? now)
    }

    private func quote(price: Double = 105, age: Double = 100, stale: Bool = false,
                       symbol: String = "BTC-USDT-SWAP", candleAge: Double = 20_000) -> DesktopQuoteSnapshot.Quote {
        .init(symbol: symbol, price: price, received_ms: ms - age, candle_ms: ms - candleAge, stale: stale)
    }

    private func snapshot(_ rows: [DesktopQuoteSnapshot.Quote]? = nil, connected: Bool = true,
                          streamAge: Double = 50) -> DesktopQuoteSnapshot {
        .init(now_ms: ms, stream: .init(connected: connected, last_message_ms: ms - streamAge),
              items: rows ?? [quote()])
    }

    func testRepriceUsingOriginalOpenAndVolumeWhileKeepingCatalog() throws {
        let baseline = basis()
        let direct = baseline.directTickers()
        XCTAssertEqual(direct.count, 2)
        XCTAssertEqual(direct[symbol]?.turnover24hUsdt, 2020)
        let live = try XCTUnwrap(baseline.merging(snapshot(), at: now))
        XCTAssertEqual(Set(live.keys), Set(direct.keys))
        XCTAssertEqual(live[symbol]?.last, 105)
        XCTAssertEqual(live[symbol]?.turnover24hUsdt, 2100)
        XCTAssertEqual(try XCTUnwrap(live[symbol]?.change24hPct), 5, accuracy: 1e-9)
        XCTAssertEqual(live["TESTA-USDT-SWAP"], direct["TESTA-USDT-SWAP"])
    }

    func testStalePartialAndMalformedSnapshotsFailClosed() {
        let baseline = basis()
        for bad in [snapshot([]), snapshot(connected: false), snapshot(streamAge: 2_501),
                    snapshot([quote(age: 12_001)]), snapshot([quote(stale: true)]),
                    snapshot([quote(age: -800)]), snapshot([quote(candleAge: 90_000)]),
                    snapshot([quote(price: 0)]), snapshot([quote(price: .nan)]),
                    snapshot([quote(), quote()]), snapshot([quote(symbol: "NEW-USDT-SWAP")]),
                    snapshot([quote(symbol: "TESTA-USDT-SWAP")])] {
            XCTAssertNil(baseline.merging(bad, at: now))
        }
        XCTAssertNil(baseline.merging(snapshot(), at: now.addingTimeInterval(3)))
        XCTAssertNil(basis(at: now.addingTimeInterval(-60)).merging(snapshot(), at: now))
        XCTAssertNil(basis(at: now.addingTimeInterval(1)).merging(snapshot(), at: now))
        XCTAssertNotNil(basis(at: now.addingTimeInterval(-59)).merging(snapshot(), at: now))
    }

    func testOlderCandleCannotOverwriteDirectOrLiveChartTick() throws {
        let direct = DesktopTickerSnapshot(rows: [
            OkxTickerRow(instId: symbol, last: "108", open24h: "100", volCcy24h: "20", ts: String(ms - 30))
        ], receivedAt: now)
        let previous = direct.merging(snapshot(), at: now)
        XCTAssertEqual(previous?[symbol]?.last, 108)
        let tick = DesktopChartTick(symbol: symbol, price: 110, receivedMs: ms - 5)
        let newer = try XCTUnwrap(direct.merging(snapshot(), at: now, latestChartTick: tick))
        XCTAssertEqual(newer[symbol]?.last, 110)
        XCTAssertEqual(newer[symbol]?.turnover24hUsdt, 2200)
        XCTAssertEqual(direct.merging(snapshot([quote(age: 1)]), at: now, latestChartTick: tick)?[symbol]?.last, 105)
    }

    func testOnlyClockRaceQualifiesForRereadAndStillCannotBeDisplayed() {
        let race = snapshot([quote(age: -5, stale: true)])
        XCTAssertTrue(race.racedWithUpdate)
        XCTAssertNil(basis().merging(race, at: now.addingTimeInterval(0.05)))
        XCTAssertFalse(snapshot([quote(stale: true)]).racedWithUpdate)
        XCTAssertFalse(snapshot([quote(age: -500, stale: true)]).racedWithUpdate)
        XCTAssertFalse(snapshot([quote(age: -1, stale: true)], connected: false).racedWithUpdate)
        XCTAssertFalse(snapshot().racedWithUpdate)
    }

    @MainActor
    private func makeStore(profile: UserNotificationProfile = .default) -> WorkspaceStore {
        let store = WorkspaceStore()
        store.notificationProfile = profile
        store.localPriceAlerts = []
        store.connectionStatus = .local(latencyMs: 1)
        store.lastTickerFetchAt = now
        store.hasFetchedOkxCategories = true
        return store
    }

    @MainActor
    func testHostUsesLocalAndFallsBackWithoutBlankingWatchlist() async {
        let store = makeStore()
        let live = TickerProbe(basis(), snapshot())
        await store.refreshOkxTickers(using: live)
        let reads = await live.counts
        XCTAssertEqual(reads, [1, 0])
        XCTAssertEqual(store.rawQuotesSnapshot[symbol], 105)
        XCTAssertEqual(store.marketQuotes[symbol], 105)
        XCTAssertNil(store.clientAlertQuotes[symbol])
        for feed in [nil, snapshot(connected: false), snapshot([quote(stale: true)])] {
            let bad = TickerProbe(basis(), feed)
            await store.refreshOkxTickers(using: bad)
            let counts = await bad.counts
            XCTAssertEqual(counts, [1, 1])
            XCTAssertEqual(store.marketQuotes[symbol], 101)
            XCTAssertEqual(store.clientAlertQuotes[symbol], 101)
        }
        let previous = store.lastTickerFetchAt
        let offline = TickerProbe(DesktopTickerSnapshot(rows: [], receivedAt: now), nil)
        await store.refreshOkxTickers(using: offline)
        XCTAssertEqual(store.lastTickerFetchAt, previous)
        XCTAssertNotNil(store.tickerFailure)
        XCTAssertEqual(store.okxTickers[symbol]?.last, 101)
        XCTAssertEqual(store.marketQuotes[symbol], 101)
        await store.refreshOkxTickers(using: live)
        XCTAssertNil(store.tickerFailure)
        XCTAssertEqual(store.okxTickers[symbol]?.last, 105)
    }

    @MainActor
    func testDisplayQuotesDoNotLeakIntoClientAlertsOnHandover() async {
        let store = makeStore()
        let probe = TickerProbe(basis(), snapshot())
        await store.refreshOkxTickers(using: probe)
        store.connectionStatus = .offline("offline")
        XCTAssertTrue(store.usesLocalPriceAlerts)
        XCTAssertEqual(store.marketQuotes[symbol], 105)
        XCTAssertNil(store.clientAlertQuotes[symbol])
        store.recordLiveQuoteTick(symbol: symbol, price: 108)
        XCTAssertEqual(store.clientAlertQuotes[symbol], 108)
        await store.refreshOkxTickers(using: probe)
        XCTAssertEqual(store.clientAlertQuotes[symbol], 101)
        let counts = await probe.counts
        XCTAssertEqual(counts, [1, 1])
    }

    @MainActor
    func testCustomChannelOnHostKeepsDirectSampling() async {
        let store = makeStore(profile: .init(customBarkEnabled: true, barkURL: "https://example.invalid"))
        let probe = TickerProbe(basis(), snapshot())
        await store.refreshOkxTickers(using: probe)
        let reads = await probe.counts
        XCTAssertEqual(reads, [0, 1])
        XCTAssertEqual(store.rawQuotesSnapshot[symbol], 101)
        XCTAssertEqual(store.clientAlertQuotes[symbol], 101)
    }

    @MainActor
    func testClientAlertRouteAndMidFlightChangeUseOriginalDirectPrice() async {
        let store = makeStore()
        let switched = TickerProbe(basis(), snapshot()) { store.connectionStatus = .remote(latencyMs: 40) }
        await store.refreshOkxTickers(using: switched)
        let initial = await switched.counts
        XCTAssertEqual(initial, [1, 1])
        XCTAssertEqual(store.marketQuotes[symbol], 101)
        let remote = TickerProbe(basis(), snapshot())
        await store.refreshOkxTickers(using: remote)
        let reads = await remote.counts
        XCTAssertEqual(reads, [0, 1])
        XCTAssertEqual(store.marketQuotes[symbol], 101)
    }
}

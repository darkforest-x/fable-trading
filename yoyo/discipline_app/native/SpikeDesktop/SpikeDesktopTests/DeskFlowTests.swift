import XCTest
@testable import SpikeDesktop

final class DeskFlowTests: XCTestCase {
    @MainActor
    func testMondayExtensionFilterPrecedesDedupeAndIsIndependentOfOtherLists() {
        let defaults = UserDefaults.standard
        let keys = [WorkspaceStore.weekTouchSideKey, "spike.desktop.signalDedupe.v1", "spike.desktop.signalTimeWindows.v1"]
        let saved = keys.map { ($0, defaults.object(forKey: $0)) }
        defer { for (key, value) in saved { defaults.set(value, forKey: key) } }
        defaults.removeObject(forKey: WorkspaceStore.weekTouchSideKey)
        let store = WorkspaceStore()
        store.workspacePersistenceReady = false
        store.signalSearch = ""
        store.hiddenSignalKeys = []
        store.setTimeWindow(.h24, for: .weekTouch)
        store.dedupeSignalBySymbol[SignalSource.weekTouch.rawValue] = true
        store.sideFilter = .lower
        let now = 1_797_430_000_000.0
        func touch(_ id: String, _ side: String, _ age: Double, _ symbol: String = "BTC-USDT-SWAP") -> TouchReclaimItem {
            .init(eventId: id, symbol: symbol, side: side, level: nil, price: nil, candleMs: now - age,
                  occurredMs: nil, observedMs: nil, score: nil, scoreBasis: nil, reclaims: nil)
        }
        let rows = [touch("l", "lower", 1), touch("u", "upper", 2), touch("u2", "upper", 3),
                    touch("expired", "upper", 86_400_001, "ETH-USDT-SWAP")]
        func week() -> (items: [TouchReclaimItem], counts: [String: Int]) {
            store.filterTouches(rows, source: .weekTouch, nowMs: now)
        }
        XCTAssertEqual(week().items.map(\.eventId), ["l"])
        XCTAssertEqual(week().counts, ["l": 3])
        store.weekTouchSide = .upper
        XCTAssertEqual(week().items.map(\.eventId), ["u"])
        XCTAssertEqual(week().counts, ["u": 2])
        XCTAssertEqual(WorkspaceStore().weekTouchSide, .upper)
        store.weekTouchSide = .lower
        XCTAssertEqual(week().items.map(\.eventId), ["l"])
        XCTAssertTrue(week().counts.isEmpty)
        store.weekTouchSide = .all
        store.dedupeSignalBySymbol[SignalSource.weekTouch.rawValue] = false
        XCTAssertEqual(week().items.map(\.eventId), ["l", "u", "u2"])
        XCTAssertEqual(TouchSideFilter.allCases.map(\.mondayLabel), ["全部", "上 1.618", "下 1.618"])
    }

    @MainActor
    func testSharedContractSearchMatchesDisplayedNamesAndTickerOnlyListings() {
        let store = WorkspaceStore()
        store.workspacePersistenceReady = false
        let btc = "BTC-USDT-SWAP"
        let symbols = [btc, "WBTC-USDT-SWAP", "1000RATS-USDT-SWAP"]
        let row = MondayFibMarketItem(symbol: btc, state: nil, high: nil, low: nil, upper: nil, lower: nil,
                                     price: 43_900, candleMs: nil, touches: nil)
        store.marketItems = [row, row]
        store.watchlistSymbols = symbols
        store.removedWatchlistSymbols = []
        store.activeCustomListId = nil
        store.flaggedOrder = symbols
        store.selectedFlagColorFilter = nil
        for symbol in symbols {
            store.symbolFlags[symbol] = .red
            store.okxTickers[symbol] = .init(symbol: symbol, last: 44_000, turnover24hUsdt: 1e6, change24hPct: 1)
        }
        for query in ["btcusdt.p", "BTCUSDT", "BTC-USDT-SWAP", "BTC/USDT", "  OKX:BTCUSDT.P  ", "BTC/USDT:USDT"] {
            store.signalSearch = query
            XCTAssertEqual(store.rankedMarketItems(query: query).map(\.symbol), [btc], query)
            XCTAssertEqual(store.filteredWatchlist, [btc], query)
            XCTAssertEqual(store.filteredFlaggedSymbols, [btc], query)
        }
        XCTAssertEqual(store.rankedMarketItems(query: "btC").first?.symbol, btc)
        XCTAssertEqual(store.rankedMarketItems(query: "1000ratsusdt.p").first?.symbol, symbols[2])
        XCTAssertEqual(store.rankedMarketItems(query: "").count, 3)
        XCTAssertTrue(store.rankedMarketItems(query: "NOTLISTEDUSDT.P").isEmpty)
        XCTAssertEqual(store.watchlistPrice(for: btc, observingTicks: true), 44_000)
        XCTAssertEqual(store.watchlistPrice(for: btc), 44_000)
        store.rawQuotesSnapshot[btc] = 44_012
        store.marketQuotes[btc] = 44_012
        XCTAssertEqual(store.watchlistPrice(for: btc), 44_012)
        XCTAssertEqual(store.watchlistPrice(for: btc, observingTicks: true), 44_012)
        store.openPriceAlertCreator(symbol: btc, price: nil)
        XCTAssertEqual(store.alertDraft?.targetPrice, 44_012)
        store.openPriceAlertCreator(symbol: "NOQUOTE-USDT-SWAP", price: nil)
        XCTAssertNil(store.alertDraft?.targetPrice)
        XCTAssertNil(store.alertDraft?.referencePrice)
    }

    private func bars(_ period: CandlePeriod, count: Int) -> [Candle] {
        (0..<count).map { i in
            Candle(time: 1_720_310_400 - Double(count - i - 1) * period.seconds, open: 100, high: 102, low: 99, close: 101)
        }
    }

    @MainActor
    func testHistoricalPeriodSwitchSurvivesPreviewAndRoundTrip() throws {
        let controller = ChartCanvasController()
        let hour = bars(.h1, count: 300)
        let quarter = bars(.m15, count: 1200)
        controller.viewportWidth = 960
        controller.spacing = 12
        controller.rightOffsetBars = -80
        controller.yZoom = 1.6
        controller.prepareForPeriodChange(bars: hour, period: .h1)
        let target = hour[179].time
        XCTAssertEqual(controller.periodCenterTime, target)
        let preview = Array(quarter.suffix(70))
        controller.restorePeriodCenter(bars: preview, period: .m15, plotWidth: 960)
        var requests = [Double]()
        for _ in 0..<3 {
            XCTAssertTrue(controller.requestPeriodHistoryIfNeeded(earliest: preview[0].time) { requests.append($0) })
        }
        XCTAssertEqual(requests, [target])
        for (period, data) in [(CandlePeriod.m15, quarter), (.h4, bars(.h4, count: 220)), (.h1, hour)] {
            controller.restorePeriodCenter(bars: data, period: period, plotWidth: 960)
            let mapper = ChartCoordinateMapper(bars: data, periodSeconds: period.seconds,
                plot: CGRect(x: 0, y: 0, width: 960, height: 500), spacing: controller.spacing,
                rightBarPos: CGFloat(data.count - 1) + controller.rightOffsetBars, priceLow: 90, priceHigh: 110)
            XCTAssertEqual(mapper.time(atX: 480), target, accuracy: 0.001)
            XCTAssertEqual(controller.spacing, 12)
            XCTAssertEqual(controller.yZoom, 1.6)
            controller.prepareForPeriodChange(bars: data, period: period)
        }
        controller.jumpToLatestKeepingSpacing()
        XCTAssertNil(controller.periodCenterTime)
        XCTAssertEqual(controller.spacing, 12)
    }

    @MainActor
    func testLiveEdgeStillFollowsMarketAndExplicitFocusWins() {
        let controller = ChartCanvasController()
        controller.spacing = 15
        controller.viewportWidth = 1200
        controller.rightOffsetBars = 16
        controller.prepareForPeriodChange(bars: bars(.h1, count: 300), period: .h1)
        XCTAssertTrue(controller.hasInitializedFit)
        XCTAssertNil(controller.periodCenterTime)
        XCTAssertEqual(controller.rightOffsetBars, 16)
        XCTAssertEqual(controller.spacing, 15)
        controller.rightOffsetBars = -26
        controller.prepareForPeriodChange(bars: bars(.h1, count: 300), period: .h1)
        XCTAssertNotNil(controller.periodCenterTime)
        controller.setFocus(time: 1_720_000_000)
        XCTAssertNil(controller.periodCenterTime)
        XCTAssertTrue(controller.pendingFocus)
        controller.markNeedsResetToLatest()
        XCTAssertFalse(controller.pendingFocus)
        XCTAssertFalse(controller.hasInitializedFit)
    }
}

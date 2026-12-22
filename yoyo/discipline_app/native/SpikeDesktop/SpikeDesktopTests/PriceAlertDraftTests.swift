import XCTest
@testable import SpikeDesktop

final class PriceAlertDraftTests: XCTestCase {
    func testMissingSameSymbolQuoteLeavesTargetEmpty() {
        let reference = PriceAlertDraft.chartReferencePrice(
            for: "XRP-USDT-SWAP",
            chartSymbol: "BTC-USDT-SWAP",
            hasLiveUpdate: true,
            chartLivePrice: 100_100,
            chartCandleClose: 99_900
        )

        let draft = PriceAlertDraft(
            symbol: "XRP-USDT-SWAP",
            targetPrice: PriceAlertDraft.initialTargetPrice(suggestedPrice: nil, referencePrice: reference),
            referencePrice: reference,
            initialMode: .price
        )

        XCTAssertNil(draft.referencePrice)
        XCTAssertNil(draft.targetPrice)
    }

    func testExplicitValidSuggestedPriceWorksWithoutQuote() {
        XCTAssertEqual(
            PriceAlertDraft.initialTargetPrice(suggestedPrice: 0.54321, referencePrice: nil),
            0.54321
        )
        XCTAssertEqual(PriceAlertOverlay.parsePriceInput("0.54321"), 0.54321)
        XCTAssertNil(PriceAlertOverlay.parsePriceInput(""))
        XCTAssertNil(PriceAlertOverlay.parsePriceInput("NaN"))
    }

    func testInitialTargetUsesSameSymbolReferenceWhenNoSuggestedPrice() {
        XCTAssertEqual(
            PriceAlertDraft.initialTargetPrice(suggestedPrice: nil, referencePrice: 12.5),
            12.5
        )
        XCTAssertEqual(
            PriceAlertDraft.initialTargetPrice(suggestedPrice: .nan, referencePrice: 12.5),
            12.5
        )
        XCTAssertNil(PriceAlertDraft.initialTargetPrice(suggestedPrice: .infinity, referencePrice: nil))
    }

    func testChartPriceRequiresMatchingSymbolAndLiveUpdate() {
        let chartPrice = PriceAlertDraft.chartReferencePrice(
            for: "ETH-USDT-SWAP",
            chartSymbol: "eth-usdt-swap",
            hasLiveUpdate: true,
            chartLivePrice: 2_001,
            chartCandleClose: 1_999
        )
        XCTAssertEqual(chartPrice, 2_001)

        let candleFallback = PriceAlertDraft.chartReferencePrice(
            for: "ETH-USDT-SWAP",
            chartSymbol: "ETH-USDT-SWAP",
            hasLiveUpdate: true,
            chartLivePrice: 0,
            chartCandleClose: 1_999
        )
        XCTAssertEqual(candleFallback, 1_999)

        XCTAssertNil(PriceAlertDraft.chartReferencePrice(
            for: "ETH-USDT-SWAP",
            chartSymbol: "BTC-USDT-SWAP",
            hasLiveUpdate: true,
            chartLivePrice: 100_001,
            chartCandleClose: 100_000
        ))
        XCTAssertNil(PriceAlertDraft.chartReferencePrice(
            for: "ETH-USDT-SWAP",
            chartSymbol: "ETH-USDT-SWAP",
            hasLiveUpdate: false,
            chartLivePrice: 2_001,
            chartCandleClose: 1_999
        ))
    }

    @MainActor
    func testStoreReferenceUsesOnlyExactQuoteSymbol() {
        let store = WorkspaceStore()
        store.marketQuotes["BTC-USDT-SWAP"] = 100_000
        store.rawQuotesSnapshot["BTC-USDT-SWAP"] = 100_001
        store.okxTickers["BTC-USDT-SWAP"] = .init(
            symbol: "BTC-USDT-SWAP",
            last: 100_002,
            turnover24hUsdt: 0,
            change24hPct: nil
        )
        store.rawQuotesSnapshot["ETH-USDT-SWAP"] = 2_000
        store.okxTickers["ETH-USDT-SWAP"] = .init(
            symbol: "ETH-USDT-SWAP",
            last: 2_001,
            turnover24hUsdt: 0,
            change24hPct: nil
        )
        store.okxTickers["SOL-USDT-SWAP"] = .init(
            symbol: "SOL-USDT-SWAP",
            last: 150,
            turnover24hUsdt: 0,
            change24hPct: nil
        )

        XCTAssertEqual(store.priceAlertReferencePrice(for: "btc-usdt-swap"), 100_000)
        XCTAssertEqual(store.priceAlertReferencePrice(for: "ETH-USDT-SWAP"), 2_000)
        XCTAssertEqual(store.priceAlertReferencePrice(for: "SOL-USDT-SWAP"), 150)
        XCTAssertNil(store.priceAlertReferencePrice(for: "XRP-USDT-SWAP"))
    }

    func testConditionDraftRetainsConditionModeWithoutPriceData() {
        let draft = PriceAlertDraft(
            symbol: "XRP-USDT-SWAP",
            targetPrice: nil,
            referencePrice: nil,
            initialMode: .condition
        )

        XCTAssertEqual(draft.initialMode, .condition)
        XCTAssertNil(draft.targetPrice)
    }
}

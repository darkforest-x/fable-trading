import AppKit
import SwiftUI
import XCTest
@testable import SpikeDesktop

final class SpikeDesktopTests: XCTestCase {
    func testThemeModeAndPeriodMapping() {
        XCTAssertEqual(ThemeMode.light.colorScheme, .light)
        XCTAssertEqual(ThemeMode.dark.colorScheme, .dark)
        XCTAssertNil(ThemeMode.system.colorScheme)

        XCTAssertEqual(CandlePeriod.h12.nativeBar, "12Hutc")
        XCTAssertEqual(CandlePeriod.d1.nativeBar, "1Dutc")
        XCTAssertEqual(CandlePeriod.h4.nativeBar, "4H")
        XCTAssertEqual(CandlePeriod.m15.seconds, 900)
    }

    func testCandleDecodingConvertsMillisecondsToSeconds() throws {
        let json = """
        {"time": 1792810800000, "open": 2383.88, "high": 2389.67, "low": 2378.51, "close": 2381.64, "volume": 440842.73, "first_week": true}
        """.data(using: .utf8)!
        let c = try JSONDecoder().decode(Candle.self, from: json)
        XCTAssertEqual(c.time, 1792810800.0, accuracy: 0.001)
        XCTAssertTrue(c.isValid)
        XCTAssertTrue(c.firstWeek)
        XCTAssertFalse(c.isBullish)
    }

    func testTouchReclaimsAndAlertFilteringDecoding() throws {
        let touchJSON = """
        {
          "kind": "month_first_week",
          "period": "2026-11",
          "now_ms": 1795400000000,
          "has_more": false,
          "items": [{
            "event_id": "2026-11|ETH-USDT-SWAP|lower",
            "symbol": "ETH-USDT-SWAP",
            "side": "lower",
            "level": 1805.17,
            "price": 1805.17,
            "candle_ms": 1795187760000,
            "reclaims": {
              "1H": {"bar": "1H", "status": "reclaimed", "close": 1820.5},
              "4H": {"bar": "4H", "status": "not_reclaimed", "close": 1790.0}
            }
          }]
        }
        """.data(using: .utf8)!
        let decoded = try JSONDecoder().decode(TouchReclaimsPayload.self, from: touchJSON)
        XCTAssertEqual(decoded.items.count, 1)
        XCTAssertEqual(decoded.items[0].reclaims?["1H"]?.status, "reclaimed")
        XCTAssertFalse(decoded.items[0].isUpper)

        let alertsJSON = """
        {
          "now_ms": 1795400000000,
          "alerts": [
            {"id": 51, "side": "lower", "first_ms": 1000, "last_ms": 2000, "n": 25, "symbols": ["TEST0-USDT-SWAP"], "test": true},
            {"id": 49, "side": "lower", "first_ms": 1000, "last_ms": 2000, "n": 2, "symbols": ["ETH-USDT-SWAP", "SOL-USDT-SWAP"], "test": false}
          ]
        }
        """.data(using: .utf8)!
        let alerts = try JSONDecoder().decode(SpikeAlertsPayload.self, from: alertsJSON)
        let realOnly = alerts.alerts.filter { $0.test != true }
        XCTAssertEqual(realOnly.map(\.id), [49])
    }

    func testCloudCrossingInterpolationAndGapReset() {
        let step = 3600.0
        let bars: [Candle] = [
            Candle(time: 1000, open: 10, high: 12, low: 9, close: 10, volume: 1),
            Candle(time: 1000 + step, open: 10, high: 15, low: 10, close: 15, volume: 1),
            Candle(time: 1000 + 2 * step, open: 15, high: 16, low: 5, close: 5, volume: 1),
            // Gap of 3x step forces segment break
            Candle(time: 1000 + 5 * step, open: 8, high: 9, low: 7, close: 8, volume: 1),
        ]
        let ema20 = [10.0, 14.0, 9.0, 8.0]
        let ema50 = [12.0, 11.0, 12.0, 8.0]
        let segments = ComputedIndicators.buildCloudSegments(candles: bars, ema20: ema20, ema50: ema50, step: step)
        // Cross 1 (bear->bull), Cross 2 (bull->bear), then gap stops segment
        XCTAssertEqual(segments.count, 3)
        XCTAssertEqual(segments.map(\.bullish), [false, true, false])
        // Interpolated intersection between t=1000 (-2 diff) and t=4600 (+3 diff) -> t = 1000 + 0.4 * 3600 = 2440
        XCTAssertEqual(segments[0].points.last?.time ?? 0, 2440.0, accuracy: 0.01)
    }

    func testMagnetSnappingAndCoordinateRoundTrip() {
        let bars = [
            Candle(time: 1_700_000_000, open: 100, high: 110, low: 95, close: 105),
            Candle(time: 1_700_003_600, open: 105, high: 112, low: 102, close: 108),
        ]
        let plot = CGRect(x: 0, y: 0, width: 400, height: 300)
        let mapper = ChartCoordinateMapper(
            bars: bars,
            periodSeconds: 3600,
            plot: plot,
            spacing: 20,
            rightBarPos: 5,
            priceLow: 90,
            priceHigh: 120
        )
        let bar0X = mapper.x(atTime: bars[0].time)
        let bar0HighY = mapper.y(forPrice: bars[0].high)
        let snapped = ChartMagnet.snapPoint(
            cursor: CGPoint(x: bar0X + 3, y: bar0HighY + 4),
            mapper: mapper,
            enabled: true
        )
        XCTAssertEqual(snapped.time, bars[0].time, accuracy: 0.001)
        XCTAssertEqual(snapped.price, 110.0, accuracy: 0.001)
    }

    @MainActor
    func testDrawingJSONExportAndImportRoundTrip() throws {
        let symbol = "TESTUNIT-USDT-SWAP"
        let item = ChartDrawingItem(
            id: "d1",
            type: .trend,
            points: [DrawingPoint(time: 1_700_000_000, price: 2000), DrawingPoint(time: 1_700_003_600, price: 2100)],
            colorHex: 0xF59E0B,
            lineWidth: 2.0,
            lineStyle: .dashed,
            extendRight: true
        )
        DrawingStore.shared.save([item], for: symbol)
        let exported = try DrawingStore.shared.exportJSON(for: symbol)
        let reimported = try DrawingStore.shared.importJSON(exported, for: symbol)
        XCTAssertEqual(reimported, [item])
    }

    func testObliqueTrendlineClippingPreservesExactSlopeWhenOffScreen() {
        let plot = CGRect(x: 0, y: 0, width: 800, height: 500)
        // Anchor A scrolled 8000px off the left edge (typical 4H trendline viewed on 1H chart)
        let p1 = CGPoint(x: -8000, y: -1200)
        let p2 = CGPoint(x: 1200, y: 640)
        let origSlope = (p2.y - p1.y) / (p2.x - p1.x) // 1840 / 9200 = 0.2

        guard let (c1, c2) = ChartLineClipper.clipSegment(p1, p2, to: plot) else {
            XCTFail("Expected visible clipped segment")
            return
        }
        let clippedSlope = (c2.y - c1.y) / (c2.x - c1.x)
        XCTAssertEqual(clippedSlope, origSlope, accuracy: 1e-6)
        // At x = 0, exact interpolated y = -1200 + 0.2 * 8000 = 400
        XCTAssertEqual(c1.x, 0, accuracy: 1e-4)
        XCTAssertEqual(c1.y, 400, accuracy: 1e-4)
        // At y = 500, x = 0 + (500 - 400) / 0.2 = 500
        XCTAssertEqual(c2.x, 500, accuracy: 1e-4)
        XCTAssertEqual(c2.y, 500, accuracy: 1e-4)
    }

    func testLogScaleMappingAndManualDomainLock() {
        let bars = [
            Candle(time: 1000, open: 100, high: 120, low: 90, close: 110),
            Candle(time: 2000, open: 300, high: 420, low: 280, close: 390),
        ]
        let plot = CGRect(x: 0, y: 0, width: 400, height: 400)
        let mapper = ChartCoordinateMapper(
            bars: bars,
            periodSeconds: 1000,
            plot: plot,
            spacing: 20,
            rightBarPos: 4,
            priceLow: 100,
            priceHigh: 400,
            isLogScale: true
        )
        // Geometric midpoint sqrt(100 * 400) = 200 sits exactly at plot.midY (200)
        XCTAssertEqual(mapper.y(forPrice: 200), plot.midY, accuracy: 0.01)
        XCTAssertEqual(mapper.price(forY: mapper.y(forPrice: 250)), 250, accuracy: 0.01)

        // Manual domain stays strictly locked regardless of visibleRange changes while panning
        let locked = ChartPriceDomain(low: 50, high: 500)
        let d1 = ChartScaleCalculator.priceDomain(bars: bars, visibleRange: 0...0, extraPrices: [], autoScale: false, manualDomain: locked, isLogScale: true)
        let d2 = ChartScaleCalculator.priceDomain(bars: bars, visibleRange: 1...1, extraPrices: [], autoScale: false, manualDomain: locked, isLogScale: true)
        XCTAssertEqual(d1.low, 50, accuracy: 1e-6)
        XCTAssertEqual(d1.high, 500, accuracy: 1e-6)
        XCTAssertEqual(d2.low, d1.low, accuracy: 1e-6)
        XCTAssertEqual(d2.high, d1.high, accuracy: 1e-6)
    }

    func testDrawingHitTestAndEventTrendlineIsolation() {
        let bars = [
            Candle(time: 10_000, open: 100, high: 110, low: 95, close: 105),
            Candle(time: 13_600, open: 105, high: 115, low: 100, close: 112),
            Candle(time: 17_200, open: 112, high: 120, low: 108, close: 118),
        ]
        let plot = CGRect(x: 0, y: 0, width: 400, height: 300)
        let mapper = ChartCoordinateMapper(
            bars: bars, periodSeconds: 3600, plot: plot, spacing: 40,
            rightBarPos: 4, priceLow: 90, priceHigh: 130
        )
        let trend = ChartDrawingItem(
            id: "tr1",
            type: .trend,
            points: [DrawingPoint(time: 10_000, price: 100), DrawingPoint(time: 17_200, price: 120)],
            extendRight: true
        )
        let p0 = CGPoint(x: mapper.x(atTime: 10_000), y: mapper.y(forPrice: 100))
        let p1 = CGPoint(x: mapper.x(atTime: 17_200), y: mapper.y(forPrice: 120))
        let mid = CGPoint(x: (p0.x + p1.x) * 0.5, y: (p0.y + p1.y) * 0.5)

        XCTAssertEqual(DrawingHitTest.hitTest(point: p0, drawings: [trend], mapper: mapper), .init(drawingId: "tr1", part: .handle(0)))
        XCTAssertEqual(DrawingHitTest.hitTest(point: p1, drawings: [trend], mapper: mapper), .init(drawingId: "tr1", part: .handle(1)))
        XCTAssertEqual(DrawingHitTest.hitTest(point: mid, drawings: [trend], mapper: mapper), .init(drawingId: "tr1", part: .body))
        XCTAssertNil(DrawingHitTest.hitTest(point: CGPoint(x: 10, y: 10), drawings: [trend], mapper: mapper))
    }

    @MainActor
    func testEventTrendlineNotOverwrittenByBackendTrendline() {
        let tab = ChartTabState(symbol: "ACH-USDT-SWAP", period: .h1)
        let ev = TrendlineSegment(aMs: 1000, aPrice: 0.006, bMs: 2000, bPrice: 0.004, eventCandleMs: 3000, eventKind: "break")
        let live = TrendlineSegment(aMs: 500, aPrice: 0.009, bMs: 1500, bPrice: 0.007)
        tab.eventTrendline = ev
        tab.backendTrendline = live
        XCTAssertEqual(tab.activeTrendline, ev)
        tab.eventTrendline = nil
        XCTAssertEqual(tab.activeTrendline, live)
    }

    func testNewStrategiesAndDynamicMerge() {
        let keys = StrategyTrackInfo.allTracks.map(\.key)
        XCTAssertTrue(keys.contains("live-tl4h-combo"))
        XCTAssertTrue(keys.contains("live-tl4h-l3"))
        XCTAssertEqual(StrategyTrackInfo.defaultReplayPeriod(for: "live-tl4h-combo"), .h1)
        XCTAssertEqual(StrategyTrackInfo.defaultReplayPeriod(for: "live-tl4h-l3"), .h1)
        let merged = StrategyTrackInfo.mergedTracks(extraKeys: ["live-future-x"])
        XCTAssertTrue(merged.contains(where: { $0.key == "live-future-x" }))
    }

    @MainActor
    func testSmartSymbolRankingPrioritizesMajorsAndTurnover() {
        let store = WorkspaceStore()
        store.marketItems = [
            MondayFibMarketItem(symbol: "0G-USDT-SWAP", state: nil, high: nil, low: nil, upper: nil, lower: nil, price: 0.1, candleMs: nil, touches: nil),
            MondayFibMarketItem(symbol: "1INCH-USDT-SWAP", state: nil, high: nil, low: nil, upper: nil, lower: nil, price: 0.2, candleMs: nil, touches: nil),
            MondayFibMarketItem(symbol: "BETH-USDT-SWAP", state: nil, high: nil, low: nil, upper: nil, lower: nil, price: 1800, candleMs: nil, touches: nil),
            MondayFibMarketItem(symbol: "ETH-USDT-SWAP", state: nil, high: nil, low: nil, upper: nil, lower: nil, price: 1750, candleMs: nil, touches: nil),
            MondayFibMarketItem(symbol: "BTC-USDT-SWAP", state: nil, high: nil, low: nil, upper: nil, lower: nil, price: 62000, candleMs: nil, touches: nil),
            MondayFibMarketItem(symbol: "XYZ-USDT-SWAP", state: nil, high: nil, low: nil, upper: nil, lower: nil, price: 5.0, candleMs: nil, touches: nil),
        ]
        store.okxTickers = [
            "XYZ-USDT-SWAP": OkxSwapTickerInfo(symbol: "XYZ-USDT-SWAP", last: 5.0, turnover24hUsdt: 80_000_000, change24hPct: 5.0),
            "0G-USDT-SWAP": OkxSwapTickerInfo(symbol: "0G-USDT-SWAP", last: 0.1, turnover24hUsdt: 500_000, change24hPct: -1.0),
        ]
        let defaultRank = store.rankedMarketItems(query: "").map(\.symbol)
        XCTAssertEqual(defaultRank[0], "BTC-USDT-SWAP")
        XCTAssertEqual(defaultRank[1], "ETH-USDT-SWAP")
        // High-turnover XYZ ranks ahead of low-turnover 0G
        XCTAssertLessThan(defaultRank.firstIndex(of: "XYZ-USDT-SWAP")!, defaultRank.firstIndex(of: "0G-USDT-SWAP")!)

        let searchEth = store.rankedMarketItems(query: "ETH").map(\.symbol)
        XCTAssertEqual(searchEth.first, "ETH-USDT-SWAP")
    }

    func testPositionToolOneClickHandlesAndPriceAlertHitTest() {
        XCTAssertEqual(DrawingToolType.long.requiredPoints, 1)
        XCTAssertEqual(DrawingToolType.short.requiredPoints, 1)
        XCTAssertEqual(DrawingToolType.long.expectedStoredPoints, 3)

        let bars = [
            Candle(time: 10_000, open: 100, high: 110, low: 90, close: 100),
            Candle(time: 13_600, open: 100, high: 112, low: 95, close: 108),
        ]
        let plot = CGRect(x: 0, y: 0, width: 400, height: 300)
        let mapper = ChartCoordinateMapper(
            bars: bars, periodSeconds: 3600, plot: plot, spacing: 20,
            rightBarPos: 12, priceLow: 80, priceHigh: 130
        )
        let pos = ChartDrawingItem(
            id: "pos1",
            type: .long,
            points: [
                DrawingPoint(time: 10_000, price: 100),
                DrawingPoint(time: 10_000 + 3600 * 6, price: 116),
                DrawingPoint(time: 10_000 + 3600 * 6, price: 92),
            ]
        )
        let leftX = mapper.x(atTime: 10_000)
        let rightX = mapper.x(atTime: 10_000 + 3600 * 6)
        let midX = (leftX + rightX) * 0.5
        XCTAssertEqual(DrawingHitTest.hitTest(point: CGPoint(x: midX, y: mapper.y(forPrice: 116)), drawings: [pos], mapper: mapper), .init(drawingId: "pos1", part: .handle(1)))
        XCTAssertEqual(DrawingHitTest.hitTest(point: CGPoint(x: midX, y: mapper.y(forPrice: 92)), drawings: [pos], mapper: mapper), .init(drawingId: "pos1", part: .handle(2)))
        XCTAssertEqual(DrawingHitTest.hitTest(point: CGPoint(x: rightX, y: mapper.y(forPrice: 100)), drawings: [pos], mapper: mapper), .init(drawingId: "pos1", part: .handle(3)))

        let alert = PriceAlertItem(id: 7, symbol: "ETH-USDT-SWAP", targetPrice: 110, direction: "above", note: "测试", status: "active", createdMs: 1000, triggeredMs: nil, triggeredPrice: nil)
        let hitAlert = DrawingHitTest.hitTestPriceAlert(point: CGPoint(x: 200, y: mapper.y(forPrice: 110) + 2), alerts: [alert], mapper: mapper)
        XCTAssertEqual(hitAlert?.id, 7)
    }

    func testTimeAxisSameDayTicksShowHoursInsteadOfRepeatingDate() {
        // 2026-11-22 08:00 BJ -> 2026-11-22 16:00 BJ (same day)
        let t1: Double = 1_795_305_600 // 2026-11-22 00:00 UTC = 08:00 BJ
        let t2: Double = t1 + 8 * 3600  // 2026-11-22 16:00 BJ
        let tick = PriceFormatter.shanghaiAxisTick(epochSeconds: t2, previousEpoch: t1, visibleSpanSeconds: 6 * 86_400)
        XCTAssertEqual(tick.text, "16:00")
        XCTAssertFalse(tick.isMajor)
    }

    @MainActor
    func testDefaultWatchlistAndThousandsPriceFormatting() {
        let savedList = UserDefaults.standard.object(forKey: "spike.desktop.watchlist")
        let savedRemoved = UserDefaults.standard.object(forKey: "spike.desktop.watchlistRemoved")
        UserDefaults.standard.removeObject(forKey: "spike.desktop.watchlist")
        UserDefaults.standard.removeObject(forKey: "spike.desktop.watchlistRemoved")
        defer {
            if let savedList { UserDefaults.standard.set(savedList, forKey: "spike.desktop.watchlist") }
            else { UserDefaults.standard.removeObject(forKey: "spike.desktop.watchlist") }
            if let savedRemoved { UserDefaults.standard.set(savedRemoved, forKey: "spike.desktop.watchlistRemoved") }
            else { UserDefaults.standard.removeObject(forKey: "spike.desktop.watchlistRemoved") }
        }
        let store = WorkspaceStore()
        XCTAssertEqual(store.selectedSource, .watchlist)
        XCTAssertTrue(store.watchlistSymbols.contains("BTC-USDT-SWAP"))
        XCTAssertTrue(store.watchlistSymbols.contains("ETH-USDT-SWAP"))
        XCTAssertEqual(PriceFormatter.format(61353.5), "61,353.5")
        XCTAssertEqual(PriceFormatter.format(1722.43), "1,722.43")
        XCTAssertEqual(PriceFormatter.format(0.00000001), "1.00e-08")
    }

    @MainActor
    func testFocusOnRecentAndHistoricalEventPositionsViewportAccurately() {
        let step = 3600.0
        let bars = (0..<300).map { i in
            Candle(time: 1_700_000_000 + Double(i) * step, open: 100, high: 102, low: 98, close: 101)
        }
        let plotW: CGFloat = 960
        let ctrl = ChartCanvasController()

        // 1. Recent signal (2 bars before latest): MUST anchor cleanly to latest bars, never push latest off-screen!
        let recentTime = bars[297].time
        ctrl.focusOn(time: recentTime, bars: bars, period: .h1, plotWidth: plotW)
        XCTAssertEqual(ctrl.rightOffsetBars, ChartLayoutMetrics.defaultRightPadBars, accuracy: 0.01)
        XCTAssertFalse(ctrl.isScrolledAwayFromLatest())

        // 2. Older historical signal (bar 100 out of 300): target bar MUST sit visibly inside plot (~65% from left)
        let oldTime = bars[100].time
        ctrl.focusOn(time: oldTime, bars: bars, period: .h1, plotWidth: plotW)
        let totalSpan = CGFloat(299)
        let rightBarPos = totalSpan + ctrl.rightOffsetBars
        let mapper = ChartCoordinateMapper(
            bars: bars, periodSeconds: step,
            plot: CGRect(x: 0, y: 0, width: plotW, height: 500),
            spacing: ctrl.spacing, rightBarPos: rightBarPos,
            priceLow: 90, priceHigh: 110
        )
        let oldX = mapper.x(atTime: oldTime)
        XCTAssertGreaterThan(oldX, plotW * 0.45)
        XCTAssertLessThan(oldX, plotW * 0.80)

        // 3. Replay range (entry bar 150, exit bar 170): both entry and exit MUST sit visibly inside plot!
        ctrl.fitReplayRange(entryMs: bars[150].time * 1000, exitMs: bars[170].time * 1000, bars: bars, period: .h1, plotWidth: plotW)
        let replayMapper = ChartCoordinateMapper(
            bars: bars, periodSeconds: step,
            plot: CGRect(x: 0, y: 0, width: plotW, height: 500),
            spacing: ctrl.spacing, rightBarPos: totalSpan + ctrl.rightOffsetBars,
            priceLow: 90, priceHigh: 110
        )
        let entryX = replayMapper.x(atTime: bars[150].time)
        let exitX = replayMapper.x(atTime: bars[170].time)
        XCTAssertGreaterThan(entryX, 0)
        XCTAssertLessThan(exitX, plotW)
    }

    func testPanDirectionAndAutoScale() {
        // Dragging right (deltaX > 0) reveals older history, so rightOffsetBars must decrease.
        let rightDrag = ChartPanMath.pannedOffset(current: 10, deltaX: 50, spacing: 10, barCount: 500, plotWidth: 1000)
        XCTAssertLessThan(rightDrag, 10)
        XCTAssertEqual(rightDrag, 5.0, accuracy: 0.001)

        // Dragging left (deltaX < 0) moves back toward newer bars, increasing rightOffsetBars.
        let leftDrag = ChartPanMath.pannedOffset(current: 5, deltaX: -50, spacing: 10, barCount: 500, plotWidth: 1000)
        XCTAssertGreaterThan(leftDrag, 5)
        XCTAssertEqual(leftDrag, 10.0, accuracy: 0.001)

        // Auto-scale ignores manual yZoom/yShift and fits visible OHLC cleanly.
        let bars = [
            Candle(time: 1000, open: 100, high: 110, low: 90, close: 105),
            Candle(time: 2000, open: 105, high: 120, low: 95, close: 115),
        ]
        let domain = ChartScaleCalculator.priceDomain(
            bars: bars, visibleRange: 0...1, extraPrices: [],
            autoScale: true, yZoom: 3.5, yShift: 2.0
        )
        XCTAssertLessThan(domain.low, 90)
        XCTAssertGreaterThan(domain.high, 120)
        XCTAssertEqual(domain.high - domain.low, 30.0 * 1.22, accuracy: 0.01)
    }

    func testHistoryLoadTriggerFiresAsSoonAsLeftViewportApproachesOldestBar() {
        let step: Double = 12 * 3600
        let t0: Double = 1_750_000_000
        let bars: [Candle] = (0..<240).map { i in
            let t = t0 + Double(i) * step
            return Candle(time: t, open: 100, high: 105, low: 95, close: 102)
        }

        // Case 1: Normal zoom anchored on latest bars (100 visible bars out of 240 -> leftVisiblePos = 149 > 60)
        XCTAssertFalse(ChartHistoryTrigger.shouldLoadMore(
            bars: bars,
            period: .h12,
            spacing: 10.0,
            rightOffsetBars: 10.0,
            plotWidth: 1000.0
        ))

        // Case 2: Zoomed out (spacing = 2.8, visibleBars = 357 > 240 -> empty left margin!) MUST trigger immediately
        XCTAssertTrue(ChartHistoryTrigger.shouldLoadMore(
            bars: bars,
            period: .h12,
            spacing: 2.8,
            rightOffsetBars: 10.0,
            plotWidth: 1000.0
        ))

        // Case 3: Panned left close to oldest bar (leftVisiblePos = 39 <= 60) MUST prefetch before blank appears
        XCTAssertTrue(ChartHistoryTrigger.shouldLoadMore(
            bars: bars,
            period: .h12,
            spacing: 10.0,
            rightOffsetBars: -100.0,
            plotWidth: 1000.0
        ))
    }

    @MainActor
    func testSymbolColorFlagsAndFlushAxisPlusButtonLayout() {
        let store = WorkspaceStore()
        // Save and restore user defaults state around test
        let prevFlags = store.symbolFlags
        let prevOrder = store.flaggedOrder
        defer {
            store.clearFlags(color: nil)
            for sym in prevOrder.reversed() {
                if let c = prevFlags[sym] { store.setFlag(c, for: sym) }
            }
        }

        store.clearFlags(color: nil)
        XCTAssertEqual(store.flagCount(), 0)

        store.setFlag(.red, for: "BTC-USDT-SWAP")
        store.setFlag(.blue, for: "ETH-USDT-SWAP")
        store.setFlag(.red, for: "SOL-USDT-SWAP")
        XCTAssertEqual(store.flagCount(), 3)
        XCTAssertEqual(store.flagCount(for: .red), 2)
        XCTAssertEqual(store.flagCount(for: .blue), 1)

        store.selectedFlagColorFilter = .red
        XCTAssertEqual(store.filteredFlaggedSymbols, ["SOL-USDT-SWAP", "BTC-USDT-SWAP"])
        store.selectedFlagColorFilter = nil
        XCTAssertEqual(store.filteredFlaggedSymbols.count, 3)

        // Toggle removes an existing flag
        store.toggleFlag(for: "BTC-USDT-SWAP")
        XCTAssertNil(store.flagColor(for: "BTC-USDT-SWAP"))
        XCTAssertEqual(store.flagCount(), 2)

        // Flush '+' button sits tightly against the left edge of the 72px price axis
        let metrics = ChartLayoutMetrics(size: CGSize(width: 1200, height: 700))
        XCTAssertEqual(ChartLayoutMetrics.rightAxisWidth, 72)
        let plusRect = ChartAxisPlusButton.rect(forHoverY: 320, metrics: metrics)
        XCTAssertEqual(plusRect.maxX, metrics.priceAxisRect.minX - 1, accuracy: 0.01)
        XCTAssertEqual(plusRect.midY, 320, accuracy: 0.01)
    }

    func testPineScriptEngineEvaluatesBuiltInTemplatesAndReportsErrorsWithLineNumbers() {
        let step: Double = 3600
        let t0: Double = 1_750_000_000
        let bars: [Candle] = (0..<240).map { i in
            let wave = sin(Double(i) * 0.15) * 8.0 + Double(i) * 0.25
            let o = 100.0 + wave
            let c = o + (i % 3 == 0 ? 1.8 : -0.9)
            return Candle(time: t0 + Double(i) * step, open: o, high: max(o, c) + 2.5, low: min(o, c) - 2.5, close: c, volume: 1000 + Double(i) * 10)
        }

        // 1. All 3 built-in templates MUST evaluate cleanly with 0 errors and produce plots/fills/shapes
        for tpl in PineUserScript.builtInTemplates {
            let res = PineScriptEngine.evaluate(script: tpl, candles: bars)
            XCTAssertNil(res.error, "Template \(tpl.name) failed: \(res.error?.message ?? "")")
            XCTAssertFalse(res.plots.isEmpty)
            XCTAssertEqual(res.plots[0].values.count, bars.count)
        }

        // 2. Verify Bollinger Band fill + tuple destructuring `[basis, up, lo] = ta.bb(close, 20, 2.0)`
        let bbScript = PineUserScript(
            id: "test-bb",
            name: "BB Tuple",
            code: """
            //@version=5
            indicator("BB Tuple Test", overlay=true)
            [b, u, l] = ta.bb(close, 20, 2.0)
            pU = plot(u, color=#089981)
            pL = plot(l, color=#F23645)
            fill(pU, pL, color=color.new(#089981, 88))
            """,
            enabled: true,
            updatedAt: Date()
        )
        let bbRes = PineScriptEngine.evaluate(script: bbScript, candles: bars)
        XCTAssertNil(bbRes.error)
        XCTAssertEqual(bbRes.title, "BB Tuple Test")
        XCTAssertEqual(bbRes.plots.count, 2)
        XCTAssertEqual(bbRes.fills.count, 1)
        XCTAssertGreaterThan(bbRes.plots[0].values.last!, bbRes.plots[1].values.last!)

        // 3. Verify unsupported strategy() reports exact line number
        let badScript = PineUserScript(
            id: "test-bad",
            name: "Bad",
            code: "//@version=5\nstrategy(\"NoExec\")\nplot(close)",
            enabled: true,
            updatedAt: Date()
        )
        let badRes = PineScriptEngine.evaluate(script: badScript, candles: bars)
        XCTAssertEqual(badRes.error?.line, 2)

        // 4. Quick period parser matches TradingView shortcuts
        XCTAssertEqual(PeriodQuickParser.parse("15"), .m15)
        XCTAssertEqual(PeriodQuickParser.parse("60"), .h1)
        XCTAssertEqual(PeriodQuickParser.parse("4h"), .h4)
        XCTAssertEqual(PeriodQuickParser.parse("720"), .h12)
        XCTAssertEqual(PeriodQuickParser.parse("1d"), .d1)
        XCTAssertNil(PeriodQuickParser.parse("999"))
    }

    @MainActor
    func testWatchlistHeaderClickSortingCyclesCleanly() {
        let store = WorkspaceStore()
        store.watchlistSymbols = ["BTC-USDT-SWAP", "ETH-USDT-SWAP", "SOL-USDT-SWAP"]
        store.okxTickers = [
            "BTC-USDT-SWAP": OkxSwapTickerInfo(symbol: "BTC-USDT-SWAP", last: 60000, turnover24hUsdt: 1e9, change24hPct: 0.5),
            "ETH-USDT-SWAP": OkxSwapTickerInfo(symbol: "ETH-USDT-SWAP", last: 2000, turnover24hUsdt: 8e8, change24hPct: -2.1),
            "SOL-USDT-SWAP": OkxSwapTickerInfo(symbol: "SOL-USDT-SWAP", last: 80, turnover24hUsdt: 5e8, change24hPct: 4.8),
        ]

        // Click "涨跌%" header: Desc -> Asc -> Custom
        store.cycleWatchlistSort(column: .change)
        XCTAssertEqual(store.watchlistSortMode, .changeDesc)
        XCTAssertEqual(store.filteredWatchlist, ["SOL-USDT-SWAP", "BTC-USDT-SWAP", "ETH-USDT-SWAP"])

        store.cycleWatchlistSort(column: .change)
        XCTAssertEqual(store.watchlistSortMode, .changeAsc)
        XCTAssertEqual(store.filteredWatchlist, ["ETH-USDT-SWAP", "BTC-USDT-SWAP", "SOL-USDT-SWAP"])

        store.cycleWatchlistSort(column: .change)
        XCTAssertEqual(store.watchlistSortMode, .custom)
        XCTAssertEqual(store.filteredWatchlist, ["BTC-USDT-SWAP", "ETH-USDT-SWAP", "SOL-USDT-SWAP"])

        // Click "最新价" header: Desc -> Asc
        store.cycleWatchlistSort(column: .price)
        XCTAssertEqual(store.filteredWatchlist, ["BTC-USDT-SWAP", "ETH-USDT-SWAP", "SOL-USDT-SWAP"])
        store.cycleWatchlistSort(column: .price)
        XCTAssertEqual(store.filteredWatchlist, ["SOL-USDT-SWAP", "ETH-USDT-SWAP", "BTC-USDT-SWAP"])

        // Click "商品" header: Asc -> Desc
        store.cycleWatchlistSort(column: .symbol)
        XCTAssertEqual(store.filteredWatchlist, ["BTC-USDT-SWAP", "ETH-USDT-SWAP", "SOL-USDT-SWAP"])
        store.cycleWatchlistSort(column: .symbol)
        XCTAssertEqual(store.filteredWatchlist, ["SOL-USDT-SWAP", "ETH-USDT-SWAP", "BTC-USDT-SWAP"])
    }

    @MainActor
    func testBarReplayCausalSlicingAndStrategyTrendlineDecoding() throws {
        // 1. Verify Bar Replay strictly slices visibleCandles with zero lookahead
        let tab = ChartTabState(symbol: "BTC-USDT-SWAP", period: .h1)
        let step: Double = 3600
        let t0: Double = 1_750_000_000
        let bars: [Candle] = (0..<120).map { i in
            Candle(time: t0 + Double(i) * step, open: 100 + Double(i), high: 102 + Double(i), low: 99 + Double(i), close: 101 + Double(i), volume: 500)
        }
        let trade = BacktestTradeRow(
            id: 693, symbol: "AAVEUSDT", side: -1,
            entryMs: (t0 + 80 * step) * 1000, exitMs: (t0 + 100 * step) * 1000,
            entryStartMs: nil, pnl: -379.1, returnPct: -3.78, event: nil, entryRules: nil, fills: nil
        )
        let tl = BacktestTrendlineOverlay(
            aMs: (t0 + 10 * step) * 1000, aPrice: 187.7,
            bMs: (t0 + 50 * step) * 1000, bPrice: 140.98,
            stopPrice: 132.93, targetPrice: 91.95, side: -1, tag: "S1",
            entryMs: (t0 + 80 * step) * 1000, exitMs: (t0 + 100 * step) * 1000, endMs: (t0 + 105 * step) * 1000
        )
        tab.replayPayload = StrategyBacktestCandlesPayload(
            track: "live-tl4h-combo", tradeId: 693, symbol: "AAVEUSDT", source: "OKX",
            bar: "1H", candles: bars, weeklyRanges: nil, trendline: tl, backtestTrade: trade, note: nil
        )

        // Trendline overlay projects cleanly into active chart trendline
        XCTAssertEqual(tab.effectiveTrendline?.aPrice, 187.7)
        XCTAssertEqual(tab.effectiveTrendline?.bPrice, 140.98)

        // Fine replay periods allowed for tl4h & spike strategies
        XCTAssertTrue(StrategyTrackInfo.allowedReplayPeriods(for: "live-tl4h-combo").contains(.m5))
        XCTAssertTrue(StrategyTrackInfo.allowedReplayPeriods(for: "live-tl4h-combo").contains(.m15))
        XCTAssertTrue(StrategyTrackInfo.allowedReplayPeriods(for: "spike").contains(.m1))

        // Cut at bar 55 -> visibleCandles strictly has 56 bars and recomputed indicators stay causal
        tab.commitBarReplayCut(at: 55, pineScripts: [])
        XCTAssertEqual(tab.visibleCandles.count, 56)
        XCTAssertEqual(tab.visibleCandles.last?.time, bars[55].time)

        // Step forward by 1 bar -> advances cleanly to 57 bars
        tab.stepBarReplay(by: 1, pineScripts: [])
        XCTAssertEqual(tab.visibleCandles.count, 57)
        XCTAssertEqual(tab.visibleCandles.last?.time, bars[56].time)

        // Jump to end restores all 120 bars
        tab.jumpBarReplayToEnd(pineScripts: [])
        XCTAssertEqual(tab.visibleCandles.count, 120)
    }

    @MainActor
    func testFullOkxWatchlistUniverseAndDigitDiffSplitAndChartGlideCalibration() {
        // 1. TradingView per-digit price diff split
        let d1 = PriceFormatter.diffSplit(previous: "3,637.5", current: "3,637.4")
        XCTAssertEqual(d1.prefix, "3,637.")
        XCTAssertEqual(d1.changed, "4")
        let d2 = PriceFormatter.diffSplit(previous: "1,726.56", current: "1,726.57")
        XCTAssertEqual(d2.prefix, "1,726.5")
        XCTAssertEqual(d2.changed, "7")
        let d3 = PriceFormatter.diffSplit(previous: "99.9", current: "100.0")
        XCTAssertEqual(d3.prefix, "")
        XCTAssertEqual(d3.changed, "100.0")

        // 2. Full OKX USDT.P universe appends all live tickers ordered by 24h turnover
        let savedList = UserDefaults.standard.object(forKey: "spike.desktop.watchlist")
        let savedRemoved = UserDefaults.standard.object(forKey: "spike.desktop.watchlistRemoved")
        defer {
            if let savedList { UserDefaults.standard.set(savedList, forKey: "spike.desktop.watchlist") }
            else { UserDefaults.standard.removeObject(forKey: "spike.desktop.watchlist") }
            if let savedRemoved { UserDefaults.standard.set(savedRemoved, forKey: "spike.desktop.watchlistRemoved") }
            else { UserDefaults.standard.removeObject(forKey: "spike.desktop.watchlistRemoved") }
        }
        let store = WorkspaceStore()
        store.watchlistSymbols = ["BTC-USDT-SWAP"]
        store.removedWatchlistSymbols = []
        store.okxTickers = [
            "BTC-USDT-SWAP": OkxSwapTickerInfo(symbol: "BTC-USDT-SWAP", last: 61_000, turnover24hUsdt: 9e9, change24hPct: 1.0),
            "ZEC-USDT-SWAP": OkxSwapTickerInfo(symbol: "ZEC-USDT-SWAP", last: 790, turnover24hUsdt: 2e7, change24hPct: -0.5),
            "TAO-USDT-SWAP": OkxSwapTickerInfo(symbol: "TAO-USDT-SWAP", last: 190, turnover24hUsdt: 5e8, change24hPct: 2.3),
        ]
        XCTAssertEqual(store.allWatchlistSymbols, ["BTC-USDT-SWAP", "TAO-USDT-SWAP", "ZEC-USDT-SWAP"])
        store.removeFromWatchlist("ZEC-USDT-SWAP")
        XCTAssertEqual(store.allWatchlistSymbols, ["BTC-USDT-SWAP", "TAO-USDT-SWAP"])

        // 3. Silky macOS inertial drag deceleration: gentle micro-drag stops cleanly; brisk fling decelerates smoothly <= 0.62s
        XCTAssertNil(ChartGlide(originOffset: 10, pixelSpeedX: 150, spacing: 10, lower: -500, upper: 50))
        let fast = ChartGlide(originOffset: 10, pixelSpeedX: 1200, spacing: 10, lower: -500, upper: 50)
        XCTAssertNotNil(fast)
        XCTAssertLessThanOrEqual(fast?.duration ?? 1, 0.62)
    }

    @MainActor
    func testBarReplayPreservesViewportAndCausalIndicatorsAndTimeframeSwitch() {
        let tab = ChartTabState(symbol: "BTC-USDT-SWAP", period: .h1)
        let step: Double = 3600
        let t0: Double = 1_750_000_000
        let bars: [Candle] = (0..<120).map { i in
            Candle(time: t0 + Double(i) * step, open: 80_000 + Double(i) * 10, high: 80_100 + Double(i) * 10, low: 79_900 + Double(i) * 10, close: 80_050 + Double(i) * 10, volume: 100)
        }
        tab.barReplaySourceCandles = bars

        // Future 4H trendline formed at bar 90 -> MUST be hidden at bar 50 and revealed once playback passes bar 90
        tab.backendTrendline = TrendlineSegment(
            aMs: (t0 + 60 * step) * 1000, aPrice: 87_000,
            bMs: (t0 + 90 * step) * 1000, bPrice: 84_500,
            knownMs: (t0 + 90 * step) * 1000
        )
        // Future month range starting at bar 85 -> MUST NOT leak at bar 50
        let pastMonth = MonthFirstWeekRange(month: "2026-09", startMs: (t0 + 2 * step) * 1000, readyMs: (t0 + 10 * step) * 1000, expiresMs: (t0 + 200 * step) * 1000, high: 82_000, low: 78_000, upper: 84_472, lower: 75_528)
        let futureMonth = MonthFirstWeekRange(month: "2026-10", startMs: (t0 + 85 * step) * 1000, readyMs: (t0 + 95 * step) * 1000, expiresMs: (t0 + 300 * step) * 1000, high: 86_000, low: 82_000, upper: 88_472, lower: 79_528)
        tab.monthRanges = [pastMonth, futureMonth]

        // Cut at bar 50
        tab.commitBarReplayCut(at: 50, pineScripts: [])
        XCTAssertTrue(tab.barReplayActive)
        XCTAssertNil(tab.effectiveTrendline, "Future trendline must not appear before its B anchor forms")
        XCTAssertEqual(tab.effectiveMonthRanges.map(\.month), ["2026-09"])

        let (mLines, _) = LevelProjection.monthLines(ranges: tab.effectiveMonthRanges, palette: .tvClassic, cutoffTime: tab.barReplayCutoffTime)
        XCTAssertFalse(mLines.isEmpty)
        for line in mLines {
            if let endT = line.endTime, let cutoff = tab.barReplayCutoffTime {
                XCTAssertLessThanOrEqual(endT, cutoff + 1e-6)
            }
        }

        // 2. Viewport preservation: user pans left (-18 bars) and locks spacing/autoScale -> stepping 1 bar must NOT reset layout
        tab.controller.spacing = 14.5
        tab.controller.autoScale = false
        tab.controller.rightOffsetBars = -18.0
        let screenRightBefore = CGFloat((tab.visibleCandles.last!.time - tab.visibleCandles.first!.time) / step) + tab.controller.rightOffsetBars
        tab.stepBarReplay(by: 1, pineScripts: [])
        let screenRightAfter = CGFloat((tab.visibleCandles.last!.time - tab.visibleCandles.first!.time) / step) + tab.controller.rightOffsetBars
        XCTAssertEqual(screenRightAfter, screenRightBefore, accuracy: 1e-5, "Playback step must keep panned screen viewport anchored")
        XCTAssertEqual(tab.controller.spacing, 14.5, accuracy: 1e-5)
        XCTAssertFalse(tab.controller.autoScale)

        // Advance past bar 92 -> trendline is now causally formed and becomes visible
        tab.commitBarReplayCut(at: 92, pineScripts: [])
        XCTAssertNotNil(tab.effectiveTrendline)

        // 3. Switching to a smaller timeframe (15m) during replay MUST keep replay active and preserve cursor clock
        let cursorBefore = tab.barReplayCursorTime
        tab.setPeriod(.m15, pineScripts: [])
        XCTAssertTrue(tab.barReplayActive, "Switching timeframe must NOT exit Bar Replay")
        XCTAssertEqual(tab.period, .m15)
        XCTAssertEqual(tab.barReplayCursorTime, cursorBefore)
    }

    func testSpikeCloudV19EngineAndPineV6DisplayConstants() {
        // 1. Pine v6 `dual_ma_v1_1.pine` using `display.none` and `display.pane` evaluates cleanly with 6 MA plots
        let dualMa = PineUserScript.builtInTemplates.first(where: { $0.id == "tpl-dual-ma-v11" })!
        let step: Double = 3600
        let t0: Double = 1_750_000_000
        let bars: [Candle] = (0..<160).map { i in
            let p = 60_000.0 + sin(Double(i) * 0.15) * 1200.0 + Double(i) * 8.0
            return Candle(time: t0 + Double(i) * step, open: p - 20, high: p + 80, low: p - 90, close: p + 15, volume: 200)
        }
        let res = PineScriptEngine.evaluate(script: dualMa, candles: bars)
        XCTAssertNil(res.error, "dual_ma_v1_1 with display.none / display.pane must run without error")
        XCTAssertEqual(res.plots.count, 6)

        // 2. Complex TradingView server-only v6 script reports clear Chinese built-in guidance instead of 'display.none' error
        let v19Paste = PineUserScript(
            id: "test-v19", name: "SPIKE 云带 V1.9",
            code: "//@version=6\nindicator(\"SPIKE 云带 V1.9\")\ntype Plan\n    int at\nrequest.security(syminfo.tickerid, \"720\", close)",
            enabled: true, updatedAt: Date()
        )
        let v19Err = PineScriptEngine.evaluate(script: v19Paste, candles: bars)
        XCTAssertNotNil(v19Err.error)
        XCTAssertTrue(v19Err.error!.message.contains("SPIKE 云带 V1.9"))

        // 3. Native SpikeCloudV19Engine derives NY Monday weeks & respects strict replay cutoff
        let dailyStep: Double = 86_400
        let d0: Double = 1_788_134_400 // 2026-09-01 00:00 UTC
        let dailyBars: [Candle] = (0..<45).map { i in
            let p = 75_000.0 + Double(i) * 120.0
            return Candle(time: d0 + Double(i) * dailyStep, open: p, high: p + 900, low: p - 800, close: p + 200, volume: 1000)
        }
        let snap = SpikeCloudV19Engine.compute(
            symbol: "BTC-USDT-SWAP", candles: dailyBars, period: .d1,
            backendWeeks: [], backendCloudSignals: [], cutoffTime: nil
        )
        XCTAssertGreaterThanOrEqual(snap.weeks.count, 5, "Should derive NY Monday ranges across full multi-week span")
        let cutoff = d0 + 18 * dailyStep
        let cutSnap = SpikeCloudV19Engine.compute(
            symbol: "BTC-USDT-SWAP", candles: dailyBars, period: .d1,
            backendWeeks: [], backendCloudSignals: [], cutoffTime: cutoff
        )
        for w in cutSnap.weeks {
            XCTAssertLessThanOrEqual(w.readyTime, cutoff)
        }
    }

    @MainActor
    func testTradingViewLeftRailToolsAndStates() throws {
        let favKey = "spike.desktop.favDrawTools"
        let savedFavs = UserDefaults.standard.array(forKey: favKey)
        defer {
            if let savedFavs {
                UserDefaults.standard.set(savedFavs, forKey: favKey)
            } else {
                UserDefaults.standard.removeObject(forKey: favKey)
            }
        }

        // 1. Coordinate mapper + hit-test for new TradingView tools (.vline, .ray, .rect, .text)
        let t0: Double = 1_760_000_000
        let step: Double = 3600
        let bars: [Candle] = (0..<40).map { i in
            let p = 100.0 + Double(i) * 0.5
            return Candle(time: t0 + Double(i) * step, open: p, high: p + 2.0, low: p - 2.0, close: p + 0.5, volume: 100)
        }
        let mapper = ChartCoordinateMapper(
            bars: bars,
            periodSeconds: step,
            plot: CGRect(x: 0, y: 0, width: 600, height: 300),
            spacing: 12,
            rightBarPos: 45,
            priceLow: 90,
            priceHigh: 130
        )

        let vline = ChartDrawingItem(id: "v1", type: .vline, points: [DrawingPoint(time: bars[10].time, price: 110)])
        let ray = ChartDrawingItem(id: "r1", type: .ray, points: [
            DrawingPoint(time: bars[12].time, price: 102),
            DrawingPoint(time: bars[18].time, price: 112),
        ], extendRight: true)
        let rect = ChartDrawingItem(id: "b1", type: .rect, points: [
            DrawingPoint(time: bars[20].time, price: 105),
            DrawingPoint(time: bars[26].time, price: 118),
        ])
        let note = ChartDrawingItem(id: "t1", type: .text, points: [
            DrawingPoint(time: bars[28].time, price: 122),
        ], text: "前高流动性")
        let allItems = [vline, ray, rect, note]

        let hitV = DrawingHitTest.hitTest(point: CGPoint(x: mapper.x(atTime: bars[10].time), y: 150), drawings: allItems, mapper: mapper)
        XCTAssertEqual(hitV?.drawingId, "v1")

        // Ray extends beyond point[1] (bars[24] lies along the ray direction)
        let rayExtY = mapper.y(forPrice: 122.0)
        let hitR = DrawingHitTest.hitTest(point: CGPoint(x: mapper.x(atTime: bars[24].time), y: rayExtY), drawings: [ray], mapper: mapper)
        XCTAssertEqual(hitR?.drawingId, "r1")

        let hitBox = DrawingHitTest.hitTest(
            point: CGPoint(x: mapper.x(atTime: bars[23].time), y: mapper.y(forPrice: 111)),
            drawings: [rect],
            mapper: mapper
        )
        XCTAssertEqual(hitBox?.drawingId, "b1")

        let hitText = DrawingHitTest.hitTest(
            point: CGPoint(x: mapper.x(atTime: bars[28].time) + 12, y: mapper.y(forPrice: 122)),
            drawings: [note],
            mapper: mapper
        )
        XCTAssertEqual(hitText?.drawingId, "t1")

        // 2. Weak vs Strong Magnet snapping distance behavior
        let farCursor = CGPoint(x: mapper.x(atTime: bars[15].time), y: mapper.y(forPrice: 128))
        let weakSnap = ChartMagnet.snapWithInfo(cursor: farCursor, mapper: mapper, enabled: true, threshold: 22)
        let strongSnap = ChartMagnet.snapWithInfo(cursor: farCursor, mapper: mapper, enabled: true, threshold: 10_000)
        XCTAssertFalse(weakSnap.didSnap, "Weak magnet should not snap far away from OHLC")
        XCTAssertTrue(strongSnap.didSnap, "Strong magnet must snap to nearest candle OHLC regardless of vertical distance")

        // 3. JSON export/import round-trip preserves new tool types & text content
        let sym = "__TEST_TV_RAIL__"
        DrawingStore.shared.save(allItems, for: sym)
        let json = try DrawingStore.shared.exportJSON(for: sym)
        let restored = try DrawingStore.shared.importJSON(json, for: sym)
        XCTAssertEqual(restored.count, 4)
        XCTAssertEqual(restored.first(where: { $0.id == "t1" })?.text, "前高流动性")
        DrawingStore.shared.save([], for: sym)

        // 4. WorkspaceStore left-rail grouping, magnet mode, stay-in-drawing, lock & favorites
        let store = WorkspaceStore()
        store.selectDrawingTool(.vline)
        XCTAssertEqual(store.activeDrawingTool, .vline)
        XCTAssertEqual(store.activeTool(for: .trendLines), .vline)
        store.selectDrawingTool(.ray)
        XCTAssertEqual(store.activeTool(for: .trendLines), .ray)

        store.magnetMode = .strong
        XCTAssertTrue(store.magnetEnabled)
        store.magnetMode = .off
        XCTAssertFalse(store.magnetEnabled)

        let hadVlineFav = store.favoriteDrawingTools.contains(.vline)
        store.toggleFavoriteTool(.vline)
        XCTAssertEqual(store.favoriteDrawingTools.contains(.vline), !hadVlineFav)
        store.toggleFavoriteTool(.vline)
        XCTAssertEqual(store.favoriteDrawingTools.contains(.vline), hadVlineFav)
    }

    func testV194HTrendlineHistoryAndCleanMonthFirstWeekAndUltraThinHRay() {
        // 1. Default clean chart config: no background grid, no loud blue key candles, ultra-thin 0.75px horizontal rays
        let cfg = ChartOverlayConfig()
        XCTAssertFalse(cfg.showGrid, "Background grid should be off by default")
        XCTAssertFalse(cfg.showV19KeyCandles, "Blue key candle override should be off by default")
        XCTAssertEqual(ChartDrawingItem.defaultLineWidth(for: .hray), 0.75, accuracy: 1e-6)
        XCTAssertTrue(ChartDrawingItem.widthPresets.contains(0.5))
        XCTAssertTrue(ChartDrawingItem.widthPresets.contains(0.75))

        // 2. Month first-week 1.618 V1.5: zero background zones + 4 solid 1.0px lines (no EQ 0.5 / no inline label)
        let mRange = MonthFirstWeekRange(
            month: "2026-10",
            startMs: 1_791_000_000_000,
            readyMs: 1_791_604_800_000,
            expiresMs: 1_793_500_000_000,
            high: 2600,
            low: 2300,
            upper: 2600 + 0.618 * 300,
            lower: 2300 - 0.618 * 300
        )
        let (mLines, mZones) = LevelProjection.monthLines(ranges: [mRange], palette: .dark, cutoffTime: nil)
        XCTAssertTrue(mZones.isEmpty, "Month first week must have NO background shade")
        XCTAssertEqual(mLines.count, 2, "Month first week renders 1.618 lines only by default (u1618, l1618)")
        XCTAssertTrue(mLines.allSatisfy { !$0.dashed && !$0.showLabel && abs($0.lineWidth - 1.0) < 1e-6 })

        var boundsOnSettings = MonthFibSettings.default
        boundsOnSettings.showFirstWeekBounds = true
        let (mLinesWithBounds, _) = LevelProjection.monthLines(ranges: [mRange], palette: .dark, settings: boundsOnSettings, cutoffTime: nil)
        XCTAssertEqual(mLinesWithBounds.count, 4, "Enabling showFirstWeekBounds renders all 4 lines (u1618, hi, lo, l1618)")

        // 3. 1:1 4H Main Trendline V1.3 engine produces historical faded broken line + active live line
        let step4H: Double = 14_400
        let t0: Double = 1_750_000_000
        var h4Bars: [Candle] = []

        // Helper: linear descending cap with clean 3-touch rebound peaks at bars 25, 65, 110, then breakout at bar 132
        func line1(_ i: Int) -> Double { 3000.0 - Double(i - 25) * 4.5 }
        // Second descending trendline starting from new post-breakout peak at bar 165, touching 205 & 250, staying active through 280
        func line2(_ i: Int) -> Double { 2950.0 - Double(i - 165) * 3.8 }

        for i in 0..<285 {
            let t = t0 + Double(i) * step4H
            let hi: Double
            let lo: Double
            let op: Double
            let cl: Double
            if i < 130 {
                let cap = line1(i)
                let isPeak = (i == 25 || i == 65 || i == 110)
                let dist = isPeak ? 0.0 : (abs(i - 25) <= 3 || abs(i - 65) <= 3 || abs(i - 110) <= 3 ? 28.0 : 85.0)
                hi = cap - dist
                lo = hi - 45.0
                op = hi - 22.0
                cl = hi - 18.0
            } else if i < 160 {
                // Strong breakout above line1 so line1 breaks and becomes a faded historical trendline
                let rally = 2600.0 + Double(i - 130) * 11.5
                hi = rally + 20.0
                lo = rally - 25.0
                op = rally - 10.0
                cl = rally + 12.0
            } else {
                let cap = line2(i)
                let isPeak = (i == 165 || i == 205 || i == 250)
                let dist = isPeak ? 0.0 : (abs(i - 165) <= 3 || abs(i - 205) <= 3 || abs(i - 250) <= 3 ? 26.0 : 78.0)
                hi = cap - dist
                lo = hi - 42.0
                op = hi - 20.0
                cl = hi - 16.0
            }
            h4Bars.append(Candle(time: t, open: op, high: hi, low: lo, close: cl, volume: 1000))
        }

        let lines = SpikeCloudV19Engine.compute4HTrendlines(
            chartCandles: h4Bars,
            chartPeriod: .h4,
            nativeH4Candles: h4Bars,
            cutoffTime: t0 + Double(h4Bars.count + 2) * step4H
        )
        XCTAssertGreaterThanOrEqual(lines.count, 2, "Should retain both historical broken trendline and newer active trendline")
        XCTAssertTrue(lines.first?.isLive == false, "Earlier broken/replaced trendline must be marked historical (faded)")
        XCTAssertTrue(lines.last?.isLive == true, "Latest unbroken trendline must remain live (bright)")

        // Strict causal replay guard: cutting at bar 125 must NOT see the future second trendline
        let earlyLines = SpikeCloudV19Engine.compute4HTrendlines(
            chartCandles: h4Bars,
            chartPeriod: .h4,
            nativeH4Candles: h4Bars,
            cutoffTime: t0 + 125.0 * step4H
        )
        XCTAssertEqual(earlyLines.count, 1)
        XCTAssertTrue(earlyLines[0].isLive)
    }

    func testTradingViewCandlePixelGeometrySymmetry() {
        // Ultra-dense overview (spacing 2.5pt on Retina 2x -> 5px slot): falls back to 1 physical pixel wick
        let ultraDense = CandleGeometryCalculator.dimensions(spacing: 2.5, backingScale: 2.0)
        XCTAssertEqual(ultraDense.wickPx, 1.0)

        // Retina 2x normal/dense view (~230 bars on 1000px -> spacing ~4.3pt): crisp 1.0pt (2 physical px) wick matching TradingView
        let dense = CandleGeometryCalculator.dimensions(spacing: 4.3, backingScale: 2.0)
        XCTAssertEqual(dense.wickPx, 2.0)
        XCTAssertGreaterThanOrEqual(dense.bodyPx, 6.0, "Bodies must be plump (~80% of slot) rather than skinny toothpicks")
        XCTAssertEqual(Int(dense.bodyPx) % 2, Int(dense.wickPx) % 2, "Wick must sit dead-center inside candle body")

        // Standard view (spacing 10pt on Retina 2x): crisp 1.0pt (2px) wick with even body width
        let normal = CandleGeometryCalculator.dimensions(spacing: 10.0, backingScale: 2.0)
        XCTAssertEqual(normal.wickPx, 2.0)
        XCTAssertGreaterThanOrEqual(normal.bodyPx, 14.0)
        XCTAssertEqual(Int(normal.bodyPx) % 2, Int(normal.wickPx) % 2)

        // Zoomed-in view (spacing 16pt on Retina 2x): crisp 2px wick and even body width
        let zoomed = CandleGeometryCalculator.dimensions(spacing: 16.0, backingScale: 2.0)
        XCTAssertEqual(zoomed.wickPx, 2.0)
        XCTAssertEqual(Int(zoomed.bodyPx) % 2, 0)

        // 1x non-Retina display: 1 physical px == 1.0pt
        let nonRetina = CandleGeometryCalculator.dimensions(spacing: 10.0, backingScale: 1.0)
        XCTAssertEqual(nonRetina.wickPx, 1.0)

        // Custom TradingView CandleStyleSettings persistence & contrasting text readability
        let styleKey = "spike.desktop.candleStyle.v1"
        let saved = UserDefaults.standard.data(forKey: styleKey)
        defer {
            if let saved { UserDefaults.standard.set(saved, forKey: styleKey) }
            else { UserDefaults.standard.removeObject(forKey: styleKey) }
        }
        var custom = CandleStyleSettings.default
        custom.colorBasedOnPrevClose = true
        custom.showBorder = true
        custom.bodyUp = CandleColorSwatch(hex: 0xFFEB3B, opacity: 0.85) // bright yellow
        custom.wickDown = CandleColorSwatch(hex: 0x2962FF, opacity: 0.70)
        custom.save()
        let reloaded = CandleStyleSettings.load()
        XCTAssertEqual(reloaded, custom)
        XCTAssertGreaterThan(reloaded.bodyUp.relativeLuminance, 0.64)

        // Chinese TradingView header period labels
        XCTAssertEqual(CandlePeriod.h1.tvLabel, "1小时")
        XCTAssertEqual(CandlePeriod.d1.tvLabel, "1天")
    }

    @MainActor
    func testCustomIndicatorSettingsAndUnlimitedHistoryTrendlinesAndGlassModes() {
        let settingsKey = "spike.desktop.indicatorSettings.v1"
        let glassKey = "spike.desktop.glassMode"
        let savedSettings = UserDefaults.standard.data(forKey: settingsKey)
        let savedGlass = UserDefaults.standard.string(forKey: glassKey)
        defer {
            if let savedSettings { UserDefaults.standard.set(savedSettings, forKey: settingsKey) }
            else { UserDefaults.standard.removeObject(forKey: settingsKey) }
            if let savedGlass { UserDefaults.standard.set(savedGlass, forKey: glassKey) }
            else { UserDefaults.standard.removeObject(forKey: glassKey) }
        }

        // 1. IndicatorSettings JSON persistence & Dual MA custom periods take effect in ComputedIndicators
        var custom = IndicatorSettings.default
        custom.cloudV19.tlMinSpan = 48
        custom.cloudV19.tlGap = 16
        custom.cloudV19.tlShowSupport = true
        custom.cloudV19.tlHistoryOpacity = 0.55
        custom.monthFib.lineStyle = .dashed
        custom.monthFib.showFirstWeekShade = true
        custom.dualMA.shortPeriod = 10
        custom.dualMA.midPeriod = 30
        custom.dualMA.longPeriod = 90
        custom.save()

        let reloaded = IndicatorSettings.load()
        XCTAssertEqual(reloaded, custom)

        let step: Double = 3600
        let t0: Double = 1_750_000_000
        let bars = (0..<120).map { i in
            let p = 2000.0 + Double(i) * 2.0
            return Candle(time: t0 + Double(i) * step, open: p, high: p + 10, low: p - 10, close: p + 4, volume: 100)
        }
        let computed = ComputedIndicators.compute(candles: bars, period: .h1, needMA: true, needCloud: false, maSettings: reloaded.dualMA)
        XCTAssertEqual(computed.averages.map(\.period), [10, 10, 30, 30, 90, 90])

        // 2. MonthFib custom settings control dashed pattern & optional shade
        let mRange = MonthFirstWeekRange(
            month: "2026-10", startMs: 1_791_000_000_000, readyMs: 1_791_604_800_000, expiresMs: 1_793_500_000_000,
            high: 2600, low: 2300, upper: 2785.4, lower: 2114.6
        )
        let (dashedLines, shadedZones) = LevelProjection.monthLines(ranges: [mRange], palette: .dark, settings: reloaded.monthFib, cutoffTime: nil)
        XCTAssertEqual(shadedZones.count, 1)
        XCTAssertTrue(dashedLines.allSatisfy { $0.dashed && $0.dashPattern == [6, 4] })

        // 3. Glass appearance modes provide distinct translucency tiers & solid fallback
        XCTAssertTrue(GlassAppearanceMode.liquid.isTranslucent)
        XCTAssertTrue(GlassAppearanceMode.subtle.isTranslucent)
        XCTAssertFalse(GlassAppearanceMode.solid.isTranslucent)
        XCTAssertLessThan(GlassAppearanceMode.liquid.chromeTintOpacity(dark: true), GlassAppearanceMode.subtle.chromeTintOpacity(dark: true))
        XCTAssertEqual(GlassAppearanceMode.solid.canvasTintOpacity(dark: true), 1.0, accuracy: 1e-6)
    }

    func testLiveLocalMonitorEndpointsDecodeWhenRunning() async throws {
        await MonitorAPI.shared.setPreference(.localOnly)
        let status = await MonitorAPI.shared.probe()
        guard status.isLocal else {
            throw XCTSkip("本地 127.0.0.1:8766 监控服务未运行，跳过实机解码验证")
        }

        let monthTouches: TouchReclaimsPayload = try await MonitorAPI.shared.get(
            "/api/touch-reclaims",
            query: [URLQueryItem(name: "kind", value: "month_first_week"), URLQueryItem(name: "limit", value: "20")]
        )
        XCTAssertEqual(monthTouches.kind, "month_first_week")
        XCTAssertGreaterThan(monthTouches.nowMs, 0)

        let weekTouches: TouchReclaimsPayload = try await MonitorAPI.shared.get(
            "/api/touch-reclaims",
            query: [URLQueryItem(name: "kind", value: "monday"), URLQueryItem(name: "days", value: "5"), URLQueryItem(name: "limit", value: "20")]
        )
        XCTAssertEqual(weekTouches.kind, "monday")
        XCTAssertGreaterThan(weekTouches.nowMs, 0)

        let screener: WatchlistScreenerPayload = try await MonitorAPI.shared.get(
            "/api/watchlist-screener",
            query: [URLQueryItem(name: "days", value: "3")]
        )
        XCTAssertGreaterThan(screener.items.count, 50)
        XCTAssertEqual(screener.items["BTC-USDT-SWAP"]?.cat, "1")

        let mkt: MondayFibSnapshot = try await MonitorAPI.shared.get(
            "/api/monday-fib",
            query: [URLQueryItem(name: "compact", value: "true")]
        )
        XCTAssertGreaterThan(mkt.items.count, 50)

        let candles: MondayCandlesPayload = try await MonitorAPI.shared.get(
            "/api/monday-fib/candles",
            query: [URLQueryItem(name: "symbol", value: "ETH-USDT-SWAP"), URLQueryItem(name: "period", value: "1H"), URLQueryItem(name: "wait_ms", value: "2500")]
        )
        XCTAssertFalse(candles.candles.isEmpty)

        if let earliest = candles.candles.first?.time {
            let history: HistoryCandlesPayload = try await MonitorAPI.shared.get(
                "/api/monday-fib/history",
                query: [
                    URLQueryItem(name: "symbol", value: "ETH-USDT-SWAP"),
                    URLQueryItem(name: "period", value: "1H"),
                    URLQueryItem(name: "before_ms", value: String(Int64(earliest * 1000))),
                ]
            )
            XCTAssertFalse((history.candles ?? []).isEmpty)
        }

        let mLevels: MonthLevelsPayload = try await MonitorAPI.shared.get(
            "/api/month-first-week-1618/levels",
            query: [URLQueryItem(name: "symbol", value: "ETH-USDT-SWAP")]
        )
        XCTAssertEqual(mLevels.symbol, "ETH-USDT-SWAP")

        let wLevels: MondayLevelsPayload = try await MonitorAPI.shared.get(
            "/api/monday-fib/levels",
            query: [URLQueryItem(name: "symbol", value: "ETH-USDT-SWAP")]
        )
        XCTAssertEqual(wLevels.symbol, "ETH-USDT-SWAP")

        let cloud: CloudSignalsPayload = try await MonitorAPI.shared.get(
            "/api/cloud-signals",
            query: [URLQueryItem(name: "limit", value: "10")]
        )
        XCTAssertNotNil(cloud.items)

        let trend: TrendlineBreaksPayload = try await MonitorAPI.shared.get(
            "/api/trendline-breaks",
            query: [URLQueryItem(name: "limit", value: "10")]
        )
        XCTAssertNotNil(trend.items)

        let alerts: SpikeAlertsPayload = try await MonitorAPI.shared.get("/api/spike-alerts")
        XCTAssertNotNil(alerts.alerts)

        let priceAlerts: PriceAlertsPayload = try await MonitorAPI.shared.get("/api/price-alerts")
        XCTAssertNotNil(priceAlerts.items)

        let alertRules: AlertRulesSnapshot = try await MonitorAPI.shared.get("/api/alert-rules")
        XCTAssertEqual(alertRules.rules.count, 12)
        XCTAssertTrue(alertRules.rules.contains(where: { $0.id == "playbook_v3_retest_15m" }))
        XCTAssertTrue(alertRules.rules.contains(where: { $0.id == "order_signal_v3" }))

        let fullHist: FullHistoryStatusPayload = try await MonitorAPI.shared.get("/api/full-history/status")
        XCTAssertGreaterThanOrEqual(fullHist.items.count, 1)

        let tlComboHist: BookletHistoryPayload = try await MonitorAPI.shared.get("/static/strategy-booklet/live-tl4h-combo-history.json")
        XCTAssertFalse(tlComboHist.points.isEmpty)

        let tlL3Hist: BookletHistoryPayload = try await MonitorAPI.shared.get("/static/strategy-booklet/live-tl4h-l3-history.json")
        XCTAssertFalse(tlL3Hist.points.isEmpty)

        let paper: PaperLedgerSnapshot = try await MonitorAPI.shared.get(
            "/api/monday-reclaim-paper",
            query: [URLQueryItem(name: "compact", value: "true")]
        )
        XCTAssertGreaterThan(paper.tracks?.count ?? 0, 5)

        let research: ResearchBookletPayload = try await MonitorAPI.shared.get("/static/strategy-booklet/research.json")
        XCTAssertGreaterThan(research.accounts.count, 5)

        let spikeHist: BookletHistoryPayload = try await MonitorAPI.shared.get("/static/strategy-booklet/spike-history.json")
        XCTAssertFalse(spikeHist.points.isEmpty)
        XCTAssertFalse(spikeHist.yearly.isEmpty)

        let btPage: StrategyBacktestPage = try await MonitorAPI.shared.get(
            "/api/strategy-backtest",
            query: [URLQueryItem(name: "track", value: "spike"), URLQueryItem(name: "limit", value: "5")]
        )
        XCTAssertFalse(btPage.rows.isEmpty)

        if let firstTrade = btPage.rows.first {
            let btCandles: StrategyBacktestCandlesPayload = try await MonitorAPI.shared.get(
                "/api/strategy-backtest/candles",
                query: [
                    URLQueryItem(name: "track", value: "spike"),
                    URLQueryItem(name: "trade", value: String(firstTrade.id)),
                    URLQueryItem(name: "period", value: "15m"),
                ]
            )
            XCTAssertFalse(btCandles.candles.isEmpty)
        }
    }

    /// Regression test covering batch fixes:
    /// 1. Price alert input parser handles thousands commas (`60,340.9`)
    /// 2. Default Fib Retracement matches user's exact 8 enabled levels, left-extension & trendline OFF
    /// 3. V1.9 default `showRLabels == false`, Watchlist circle glyph == `"W"`, notification profile defaults OFF
    /// 4. Custom Watchlist CRUD & persistence without polluting host UserDefaults
    /// 5. V1.9 trade plans run on native 12H (derived from 4H) even on 1D charts AND track peakR past the 6-day box width
    @MainActor
    func testBatchFixesFibCustomListsPriceCleanAndV19Native12HOn1D() {
        // 1. Price alert thousands-comma parsing
        XCTAssertEqual(PriceAlertOverlay.parsePriceInput("60,340.9") ?? 0, 60340.9, accuracy: 1e-6)
        XCTAssertEqual(PriceAlertOverlay.parsePriceInput(" 1,787.96 ") ?? 0, 1787.96, accuracy: 1e-6)
        XCTAssertNil(PriceAlertOverlay.parsePriceInput("0"))
        XCTAssertNil(PriceAlertOverlay.parsePriceInput("-10"))

        // 2. Fib Retracement exact defaults
        let fibDef = FibRetracementSettings.default
        let enabledRatios = fibDef.levels.filter(\.enabled).map(\.ratio)
        XCTAssertEqual(enabledRatios, [0.5, 0.618, 0.705, 0.95, 1.13, 1.27, 1.618, 2.0])
        XCTAssertEqual(fibDef.extendMode, .left)
        XCTAssertFalse(fibDef.showTrendline)
        XCTAssertTrue(fibDef.showPrices)

        // 3. Defaults: R labels OFF, Watchlist glyph "W", personal notification channels OFF
        XCTAssertFalse(CloudV19Settings.default.showRLabels)
        XCTAssertEqual(SignalSource.watchlist.shortGlyph, "W")
        XCTAssertFalse(UserNotificationProfile.default.hasAnyCustomChannel)

        // 4. Custom Watchlist CRUD (isolated with UserDefaults backup/restore)
        let ud = UserDefaults.standard
        let customKey = "spike.desktop.customWatchlists.v1"
        let prevCustom = ud.data(forKey: customKey)
        defer {
            if let prevCustom { ud.set(prevCustom, forKey: customKey) }
            else { ud.removeObject(forKey: customKey) }
        }
        ud.removeObject(forKey: customKey)
        let store = WorkspaceStore()
        store.createCustomWatchlist(name: "核心观察")
        XCTAssertEqual(store.customWatchlists.count, 1)
        let listId = store.customWatchlists[0].id
        XCTAssertEqual(store.activeCustomListId, listId)
        store.addToWatchlist("ETH-USDT-SWAP")
        XCTAssertEqual(store.filteredWatchlist, ["ETH-USDT-SWAP"])
        store.renameCustomWatchlist(id: listId, name: "美股")
        XCTAssertEqual(store.activeCustomWatchlist?.name, "美股")
        store.clearCustomWatchlist(id: listId)
        XCTAssertTrue(store.filteredWatchlist.isEmpty)
        store.deleteCustomWatchlist(id: listId)
        XCTAssertTrue(store.customWatchlists.isEmpty)
        XCTAssertNil(store.activeCustomListId)

        // 5. V1.9 native-12H plan engine on 1D chart + uncapped peakR past 6-day box drawEnd
        // Start from 2026-08-03 00:00 UTC (Monday) and build 90 days of 4H bars in a smooth downtrend so e20 < e50.
        let baseStart: Double = 1_785_715_200 // 2026-08-03T00:00:00Z (Monday)
        let step4H: Double = 14_400
        let total4H = 90 * 6 // 540 4H bars = 180 12H bars
        var h4Bars: [Candle] = []
        h4Bars.reserveCapacity(total4H)

        // Target signal week: week #9 (day 56 -> Monday 2026-09-28; ready Tuesday 2026-09-29 04:00 UTC).
        // Let's keep Monday of week #9 tight around 2400..2440 -> span = 40 -> upper1618 = 2464.72, lower1618 = 2375.28.
        // On Wednesday 12H bar (day 58, 00:00-12:00 UTC), poke high above 2464.72 (e.g. 2475) and close inside (2430)!
        // Then for the first 6 days (day 58.5..64.5) drop steadily to 2300 (~4.4R on 1.5% ETH stop = 36.97),
        // then on day 68..74 crash to 1800 (~17.9R!) without ever touching stop (~2501.69) or flipping EMA20 > EMA50!
        for idx in 0..<total4H {
            let t = baseStart + Double(idx) * step4H
            let day = Double(idx) / 6.0
            let o: Double
            let h: Double
            let l: Double
            let c: Double

            if day < 56.0 {
                // Smooth downtrend from 3000 down to 2440 -> ensures e20 < e50 with wide bearish cloud
                let p = 3000.0 - (day / 56.0) * 560.0
                o = p + 3
                c = p - 3
                h = p + 6
                l = p - 6
            } else if day < 57.5 {
                // NY Monday window: flat tight range [2400, 2440]
                o = 2420; c = 2420; h = 2440; l = 2400
            } else if idx == 58 * 6 + 1 {
                // Wednesday 04:00-08:00 UTC (inside 00:00-12:00 UTC 12H bar): upper-wick poke above 2464.72, close inside
                o = 2435; h = 2476; l = 2425; c = 2430
            } else if day < 58.5 {
                o = 2430; h = 2438; l = 2420; c = 2428
            } else if day < 65.0 {
                // First 6 days after confirmation: modest drop to 2300 (~4.4R), stays well below stop 2501.7
                let frac = (day - 58.5) / 6.5
                let p = 2420.0 - frac * 120.0
                o = p + 2; c = p - 2; h = p + 5; l = p - 5
            } else {
                // Days 65..90 (AFTER the 6-day drawEnd!): crash down to 1800 (~18R!) with zero stop-hit / zero cloud flip
                let frac = min(1.0, (day - 65.0) / 15.0)
                let p = 2300.0 - frac * 500.0
                o = p + 2; c = p - 2; h = p + 5; l = p - 5
            }
            h4Bars.append(Candle(time: t, open: o, high: h, low: l, close: c, volume: 100))
        }

        // Aggregate same bars into 1D chart candles
        var d1Bars: [Candle] = []
        for d in 0..<90 {
            let slice = h4Bars[(d * 6)..<(d * 6 + 6)]
            d1Bars.append(Candle(
                time: slice.first!.time,
                open: slice.first!.open,
                high: slice.map(\.high).max()!,
                low: slice.map(\.low).min()!,
                close: slice.last!.close,
                volume: 600
            ))
        }

        let snap = SpikeCloudV19Engine.compute(
            symbol: "ETH-USDT-SWAP",
            candles: d1Bars,
            period: .d1,
            backendWeeks: [],
            backendCloudSignals: [],
            h4Candles: h4Bars,
            settings: .default,
            cutoffTime: nil
        )

        // Must find the native 12H short signal even when viewing on 1D chart!
        let shortPlan = snap.plans.first(where: { $0.side == -1 && $0.confirmedTime >= baseStart + 57 * 86_400 && $0.confirmedTime <= baseStart + 60 * 86_400 })
        XCTAssertNotNil(shortPlan, "1D chart must still produce native-12H V1.9 trade plan via h4Candles")
        if let p = shortPlan {
            // Horizontal width stays capped at 12 * 12H = 6 days
            XCTAssertEqual(p.drawEndTime - p.confirmedTime, 12.0 * 43_200.0, accuracy: 1.0)
            // Vertical excursion (peakR) MUST continue past the 6-day drawEnd all the way down to 1800 (> 14R)!
            XCTAssertGreaterThan(p.peakR, 14.0, "peakR must NOT be truncated at the 6-day horizontal box drawEnd")
        }
    }

    /// Regression test covering polish & performance batch:
    /// 1. Pending (untriggered) price alerts must NOT produce a red badge; newly triggered alerts DO until marked seen
    /// 2. 24H filter gates all 4 right-side signal monitor lists
    /// 3. Trendline title simplified to "趋势线", glass modes have clearly distinct opacity tiers, Watchlist teal vs candle green separated
    /// 4. ChartGlide.easeTo smoothly interpolates to exact target offset
    @MainActor
    func testPolishBatchAlarmBadge24HFilterGlassTiersAndSmoothGlide() throws {
        let ud = UserDefaults.standard
        let k24 = "spike.desktop.onlyRecent24H"
        let kSeen = "spike.desktop.lastSeenAlertMs"
        let prev24 = ud.object(forKey: k24)
        let prevSeen = ud.object(forKey: kSeen)
        defer {
            if let prev24 { ud.set(prev24, forKey: k24) } else { ud.removeObject(forKey: k24) }
            if let prevSeen { ud.set(prevSeen, forKey: kSeen) } else { ud.removeObject(forKey: kSeen) }
        }
        ud.removeObject(forKey: k24)
        ud.removeObject(forKey: kSeen)

        let store = WorkspaceStore()
        let nowMs = Date().timeIntervalSince1970 * 1000.0

        // 1. Pending price alert must NOT trigger red badge
        let pendingJSON = """
        {"id":101,"symbol":"PEPE-USDT-SWAP","target_price":0.0000044,"direction":"above","note":"","status":"active","created_ms":\(nowMs - 60_000)}
        """.data(using: .utf8)!
        let triggeredJSON = """
        {"id":102,"symbol":"BTC-USDT-SWAP","target_price":62000,"direction":"below","note":"","status":"triggered","created_ms":\(nowMs - 120_000),"triggered_ms":\(nowMs - 10_000),"triggered_price":61980}
        """.data(using: .utf8)!
        let pending = try JSONDecoder().decode(PriceAlertItem.self, from: pendingJSON)
        let triggered = try JSONDecoder().decode(PriceAlertItem.self, from: triggeredJSON)

        store.alertBatches = []
        store.priceAlerts = [pending]
        XCTAssertEqual(store.unreadAlarmCount, 0, "Monitoring/untriggered alert must NOT show red badge")

        store.priceAlerts = [pending, triggered]
        XCTAssertEqual(store.unreadAlarmCount, 1, "Newly triggered alert must show red badge")

        store.markTriggeredAlertsSeen()
        XCTAssertEqual(store.unreadAlarmCount, 0, "Opening alarms panel clears triggered badge")

        // 2. 24H filter across signal feeds
        let recentMs = nowMs - 2 * 3_600_000
        let staleMs = nowMs - 48 * 3_600_000
        let tlRecent = try JSONDecoder().decode(TrendlineBreakItem.self, from: """
        {"event_id":"tl-1","symbol":"ETH-USDT-SWAP","kind":"touch","timeframe":"5m","confirmed_ms":\(recentMs),"candle_ms":\(recentMs),"level":1800,"close":1795,"a_ms":\(recentMs - 86_400_000),"a_price":2000,"b_ms":\(recentMs - 14_400_000),"b_price":1810}
        """.data(using: .utf8)!)
        let tlOld = try JSONDecoder().decode(TrendlineBreakItem.self, from: """
        {"event_id":"tl-2","symbol":"SOL-USDT-SWAP","kind":"break","timeframe":"1H","confirmed_ms":\(staleMs),"candle_ms":\(staleMs),"level":80,"close":81,"a_ms":\(staleMs - 86_400_000),"a_price":90,"b_ms":\(staleMs - 14_400_000),"b_price":81}
        """.data(using: .utf8)!)
        store.trendlineBreaks = [tlRecent, tlOld]
        store.onlyRecent24H = false
        XCTAssertEqual(store.filteredTrendlines.count, 2)
        store.onlyRecent24H = true
        XCTAssertEqual(store.filteredTrendlines.map(\.eventId), ["tl-1"])

        // 3. Trendline concise title, distinct glass tiers, and separated Watchlist vs Candle palette
        XCTAssertEqual(SignalSource.trendlineBreak.title, "趋势线")
        XCTAssertLessThan(GlassAppearanceMode.liquid.chromeTintOpacity(dark: true), GlassAppearanceMode.subtle.chromeTintOpacity(dark: true))
        XCTAssertLessThan(GlassAppearanceMode.subtle.chromeTintOpacity(dark: true), GlassAppearanceMode.solid.chromeTintOpacity(dark: true))
        XCTAssertLessThan(GlassAppearanceMode.liquid.chromeTintOpacity(dark: false), 0.35)
        XCTAssertNotEqual(TerminalPalette.dark.bull, TerminalPalette.dark.candleBull)

        // 4. Smooth target easeTo glide
        let glide = ChartGlide.easeTo(from: -80, to: 10, duration: 0.25)
        XCTAssertNotNil(glide)
        if let g = glide {
            XCTAssertEqual(g.offset(at: g.start), -80, accuracy: 1e-4)
            let mid = g.offset(at: g.start.addingTimeInterval(0.125))
            XCTAssertGreaterThan(mid, -80)
            XCTAssertLessThan(mid, 10)
            XCTAssertEqual(g.offset(at: g.start.addingTimeInterval(0.30)), 10, accuracy: 1e-4)
            XCTAssertTrue(g.isFinished(at: g.start.addingTimeInterval(0.30)))
        }
    }

    /// Regression test verifying shared-client price alert isolation:
    /// Remote friends (non-loopback) store & trigger price alerts purely locally without touching the host's `/api/price-alerts`,
    /// while the owner's local loopback instance stays on server alerts when custom channels are OFF.
    @MainActor
    func testSharedFriendLocalPriceAlertIsolationAndTrigger() async throws {
        let ud = UserDefaults.standard
        let kLocal = "spike.desktop.localPriceAlerts.v1"
        let kSeen = "spike.desktop.lastSeenAlertMs"
        let prevLocal = ud.data(forKey: kLocal)
        let prevSeen = ud.object(forKey: kSeen)
        defer {
            if let prevLocal { ud.set(prevLocal, forKey: kLocal) } else { ud.removeObject(forKey: kLocal) }
            if let prevSeen { ud.set(prevSeen, forKey: kSeen) } else { ud.removeObject(forKey: kSeen) }
        }
        ud.removeObject(forKey: kLocal)
        ud.removeObject(forKey: kSeen)

        let store = WorkspaceStore()
        // Owner's local Mac without custom channels stays on server alerts
        store.connectionStatus = .local(latencyMs: 2)
        store.notificationProfile = .default
        XCTAssertFalse(store.usesLocalPriceAlerts)

        // Friend connecting over remote spikeok.com automatically uses isolated local alerts
        store.connectionStatus = .remote(latencyMs: 45)
        XCTAssertTrue(store.usesLocalPriceAlerts)

        store.marketQuotes["ETH-USDT-SWAP"] = 1750.0
        try await store.createPriceAlert(symbol: "ETH-USDT-SWAP", targetPrice: 1800.0, direction: "above", note: "突破提醒")
        XCTAssertEqual(store.localPriceAlerts.count, 1)
        XCTAssertEqual(store.priceAlerts.count, 1)
        XCTAssertEqual(store.unreadAlarmCount, 0)

        // Price below target -> still active
        store.evaluateAllLocalPriceAlerts(quotes: ["ETH-USDT-SWAP": 1790.0])
        XCTAssertTrue(store.priceAlerts[0].isActive)
        XCTAssertEqual(store.unreadAlarmCount, 0)

        // Price crosses target -> triggers locally and increments unread badge
        store.evaluateAllLocalPriceAlerts(quotes: ["ETH-USDT-SWAP": 1805.0])
        XCTAssertFalse(store.priceAlerts[0].isActive)
        XCTAssertEqual(store.priceAlerts[0].triggeredPrice ?? 0, 1805.0, accuracy: 1e-6)
        XCTAssertEqual(store.unreadAlarmCount, 1)

        // Delete removes locally without network
        await store.deletePriceAlert(id: store.priceAlerts[0].id)
        XCTAssertTrue(store.priceAlerts.isEmpty)
        XCTAssertTrue(store.localPriceAlerts.isEmpty)
    }

    /// Regression test verifying unbounded future-space crosshair grid snapping & full-year intraday hover badge format.
    func testUnboundedFutureCrosshairGridAndFullYearHoverBadge() {
        let t0: Double = 1_795_305_600 // 2026-11-22 00:00 UTC (08:00 BJ)
        let bars = (0..<20).map { i in
            Candle(time: t0 + Double(i) * 3600, open: 100, high: 102, low: 98, close: 101, volume: 10)
        }
        // Leave 15 future empty bar slots on the right edge (rightBarPos = 19 + 15 = 34)
        let mapper = ChartCoordinateMapper(
            bars: bars,
            periodSeconds: 3600,
            plot: CGRect(x: 0, y: 0, width: 600, height: 400),
            spacing: 10,
            rightBarPos: 34,
            priceLow: 90,
            priceHigh: 110
        )
        let latestX = mapper.x(atTime: bars.last!.time)
        // Cursor 80px to the right of the latest candle (8 bars into the future!)
        let futureCursorX = latestX + 80
        let snappedPos = round(mapper.barPos(forX: futureCursorX))
        let snappedTime = mapper.time(atBarPos: snappedPos)
        let snappedX = mapper.x(forBarPos: snappedPos)

        XCTAssertGreaterThan(snappedX, latestX + 70, "Crosshair must move freely into future blank space past latest candle")
        XCTAssertEqual(snappedTime, bars.last!.time + 8 * 3600, accuracy: 1.0)

        let badge = PriceFormatter.shanghaiWeekdayBadge(epochSeconds: snappedTime, period: .h1)
        XCTAssertTrue(badge.contains("2026-"), "Intraday hover time badge should include full year like TradingView: \(badge)")
    }

    func testOrderSignalV3NativePortAndCausalReplay() {
        // 1. Verify exact 5m -> 10m resampling (OKX has no native 10m bar)
        let t0: Double = 1_760_000_400 // aligned to 600s
        let m5Sample = [
            Candle(time: t0, open: 100, high: 105, low: 99, close: 104, volume: 10),
            Candle(time: t0 + 300, open: 104, high: 108, low: 102, close: 107, volume: 25),
            Candle(time: t0 + 600, open: 107, high: 109, low: 101, close: 102, volume: 15),
        ]
        let m10 = OrderSignalV3Engine.resampleCandles(m5Sample, bucketSeconds: 600)
        XCTAssertEqual(m10.count, 2)
        XCTAssertEqual(m10[0].open, 100)
        XCTAssertEqual(m10[0].high, 108)
        XCTAssertEqual(m10[0].low, 99)
        XCTAssertEqual(m10[0].close, 107)
        XCTAssertEqual(m10[0].volume, 35)

        // 2. Run full 450-bar 5m series through OrderSignalV3Engine with 1H auxiliary candles
        var bars: [Candle] = []
        var price = 100.0
        for i in 0..<450 {
            let wave = sin(Double(i) / 18.0) * 3.5 + Double(i) * 0.04
            let next = max(10.0, 100.0 + wave)
            let o = price
            let c = next
            let h = max(o, c) + 0.8
            let l = min(o, c) - 0.8
            let v = 100.0 + (i % 7 == 0 ? 420.0 : 40.0)
            bars.append(Candle(time: t0 + Double(i) * 300, open: o, high: h, low: l, close: c, volume: v))
            price = c
        }
        let h1Bars = OrderSignalV3Engine.resampleCandles(bars, bucketSeconds: 3600)
        let full = OrderSignalV3Engine.compute(
            symbol: "BTC-USDT-SWAP",
            candles: bars,
            period: .m5,
            m5Candles: bars,
            h1Candles: h1Bars,
            settings: .default
        )
        XCTAssertFalse(full.fingerprint.isEmpty)
        XCTAssertNotNil(full.oscBadge)
        XCTAssertFalse(full.srLines.isEmpty, "M12 pivot(20,20) S/R dashed lines should be generated on 450 waving bars")

        // 3. Causal cutoff must never leak future markers, S/R lines, or Osc badges
        let cutoff = bars[260].time
        let cut = OrderSignalV3Engine.compute(
            symbol: "BTC-USDT-SWAP",
            candles: bars,
            period: .m5,
            m5Candles: bars,
            h1Candles: h1Bars,
            settings: .default,
            cutoffTime: cutoff
        )
        XCTAssertTrue(cut.markers.allSatisfy { $0.time <= cutoff })
        XCTAssertTrue(cut.aggLabels.allSatisfy { $0.time <= cutoff })
        XCTAssertTrue(cut.srLines.allSatisfy { $0.endTime <= cutoff })
        if let osc = cut.oscBadge {
            XCTAssertLessThanOrEqual(osc.time, cutoff)
        }

        // 4. Pine editor recognizes the pasted script and directs user to the native built-in indicator
        let stubScript = PineUserScript(
            id: "test-order-v3",
            name: "做单指标",
            code: "//@version=6\nindicator(\"做单指标-正式版本\")\nx = request.security(syminfo.tickerid, \"5\", close)",
            enabled: true,
            updatedAt: Date()
        )
        let evalRes = PineScriptEngine.evaluate(script: stubScript, candles: bars)
        XCTAssertTrue(evalRes.error?.message.contains("做单指标 V3.0") == true)
    }

    @MainActor
    func testMarketAlarmBatchExpandButtonRespondsToClick() throws {
        let ud = UserDefaults.standard
        let kCleared = "spike.desktop.clearedAlertBatchesMs.v1"
        let kDismissed = "spike.desktop.dismissedAlertBatchIds.v1"
        let prevCleared = ud.object(forKey: kCleared)
        let prevDismissed = ud.object(forKey: kDismissed)
        ud.removeObject(forKey: kCleared)
        ud.removeObject(forKey: kDismissed)
        defer {
            if let prevCleared { ud.set(prevCleared, forKey: kCleared) } else { ud.removeObject(forKey: kCleared) }
            if let prevDismissed { ud.set(prevDismissed, forKey: kDismissed) } else { ud.removeObject(forKey: kDismissed) }
        }
        let store = WorkspaceStore()
        store.activeDockTab = .alarms
        store.rightSidebarVisible = true
        store.rightSidebarWidth = 286
        let syms = ["SHAZ","AEHR","ASTS","SOXX","URNM","SIMO","W","USAR","MSTU","MEME"]
            .map { "\($0)-USDT-SWAP" } + (10..<25).map { "T\($0)-USDT-SWAP" }
        let json = try JSONSerialization.data(withJSONObject: [
            "id": 52, "side": "lower", "first_ms": 1795600000000.0, "last_ms": 1795600000000.0,
            "n": 25, "trigger_n": 25, "symbols": syms, "test": false,
        ])
        let batch = try JSONDecoder().decode(SpikeAlertBatch.self, from: json)
        store.alertBatches = [batch]
        store.alertTriggerLogs = []

        let palette = TerminalPalette.resolve(.tvClassic, systemScheme: .dark)
        let win = NSWindow(
            contentRect: NSRect(x: 100, y: 100, width: 360, height: 640),
            styleMask: [.titled, .closable, .resizable, .fullSizeContentView],
            backing: .buffered,
            defer: false
        )
        win.isReleasedWhenClosed = false
        let host = NSHostingView(rootView: SignalSidebar(store: store, palette: palette).frame(width: 360, height: 640))
        host.frame = NSRect(x: 0, y: 0, width: 360, height: 640)
        win.contentView = host
        win.orderBack(nil)
        host.layoutSubtreeIfNeeded()
        win.displayIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.35))

        func collectFocusRings(_ v: NSView, out: inout [NSView]) {
            if "\(type(of: v))".contains("FocusRing") { out.append(v) }
            for s in v.subviews { collectFocusRings(s, out: &out) }
        }
        func waitRings(predicate: ([NSView]) -> [NSView], minCount: Int, timeout: TimeInterval = 2.0) -> [NSView] {
            let deadline = Date().addingTimeInterval(timeout)
            var matched: [NSView] = []
            while Date() < deadline {
                host.layoutSubtreeIfNeeded()
                var all: [NSView] = []
                collectFocusRings(host, out: &all)
                matched = predicate(all)
                if matched.count >= minCount { return matched }
                RunLoop.main.run(until: Date().addingTimeInterval(0.08))
            }
            return matched
        }
        func clickView(_ v: NSView) {
            let r = v.convert(v.bounds, to: nil)
            let pt = NSPoint(x: r.midX, y: r.midY)
            let down = NSEvent.mouseEvent(with: .leftMouseDown, location: pt, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: win.windowNumber, context: nil, eventNumber: 1, clickCount: 1, pressure: 1)!
            let up = NSEvent.mouseEvent(with: .leftMouseUp, location: pt, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime + 0.04, windowNumber: win.windowNumber, context: nil, eventNumber: 2, clickCount: 1, pressure: 0)!
            win.sendEvent(down)
            win.sendEvent(up)
            RunLoop.main.run(until: Date().addingTimeInterval(0.3))
        }

        // Click tab index 2 ("记录") — 3rd top tab button (index 2 in top bar)
        let topRings = waitRings(predicate: { all in
            all.filter { $0.convert($0.bounds, to: nil).midY > 590 }
                .sorted { $0.convert($0.bounds, to: nil).minX < $1.convert($0.bounds, to: nil).minX }
        }, minCount: 3)
        XCTAssertGreaterThanOrEqual(topRings.count, 3, "Expected top alarm tabs, got \(topRings.count)")
        guard topRings.count >= 3 else {
            win.orderOut(nil); win.close(); return
        }
        clickView(topRings[2])

        let filterRings = waitRings(predicate: { all in
            all.filter {
                let y = $0.convert($0.bounds, to: nil).midY
                return y >= 555 && y <= 595 && $0.convert($0.bounds, to: nil).minX < 280
            }.sorted { $0.convert($0.bounds, to: nil).minX < $1.convert($0.bounds, to: nil).minX }
        }, minCount: 4)
        XCTAssertGreaterThanOrEqual(filterRings.count, 4)
        guard filterRings.count >= 4 else {
            win.orderOut(nil); win.close(); return
        }
        clickView(filterRings[3]) // "全市场共振" (index 3 after 全部 / 勾叉 / 做单 V3)

        let scrollRingsBefore = waitRings(predicate: { all in
            all.filter { $0.convert($0.bounds, to: nil).midY < 555 && $0.convert($0.bounds, to: nil).minX < 280 }
                .sorted { a, b in
                    let ra = a.convert(a.bounds, to: nil)
                    let rb = b.convert(b.bounds, to: nil)
                    if abs(ra.midY - rb.midY) > 6 { return ra.midY > rb.midY }
                    return ra.minX < rb.minX
                }
        }, minCount: 11)
        XCTAssertEqual(scrollRingsBefore.count, 11)
        guard let expandBtn = scrollRingsBefore.last, scrollRingsBefore.count == 11 else {
            win.orderOut(nil); win.close(); return
        }
        clickView(expandBtn)

        let scrollRingsAfter = waitRings(predicate: { all in
            all.filter { $0.convert($0.bounds, to: nil).midY < 555 && $0.convert($0.bounds, to: nil).minX < 280 }
                .sorted { a, b in
                    let ra = a.convert(a.bounds, to: nil)
                    let rb = b.convert(b.bounds, to: nil)
                    if abs(ra.midY - rb.midY) > 6 { return ra.midY > rb.midY }
                    return ra.minX < rb.minX
                }
        }, minCount: 26)
        XCTAssertEqual(scrollRingsAfter.count, 26, "Clicking '+15 更多' must expand all 25 symbols + '收起' button")
        guard let collapseBtn = scrollRingsAfter.last, scrollRingsAfter.count == 26 else {
            win.orderOut(nil); win.close(); return
        }

        // Click "收起" (bottom-rightmost button) and verify it collapses back to 11
        clickView(collapseBtn)
        let scrollRingsCollapsed = waitRings(predicate: { all in
            let hits = all.filter { $0.convert($0.bounds, to: nil).midY < 555 && $0.convert($0.bounds, to: nil).minX < 280 }
            return hits.count == 11 ? hits : []
        }, minCount: 11)
        XCTAssertEqual(scrollRingsCollapsed.count, 11, "Clicking '收起' must collapse back to 10 symbols + '+15 更多'")
        win.orderOut(nil)
        win.close()
    }

    @MainActor
    func testPrependCandlesPreservingCutAndFullHistoryPayloads() throws {
        // 1. Prepending older historical bars during Bar Replay must keep cut candle & timestamp exact
        let step = 300.0
        let tMid = 1_700_000_400.0
        let existing = (0..<20).map { i in
            Candle(time: tMid + Double(i) * step, open: 100, high: 101, low: 99, close: 100.5)
        }
        let older = (1...30).reversed().map { i in
            Candle(time: tMid - Double(i) * step, open: 95, high: 96, low: 94, close: 95.5)
        }
        let cutIdx = 7
        let cutCandle = existing[cutIdx]
        let cursorClose = cutCandle.time + step

        let (merged, nextIdx) = ChartTabState.prependCandlesPreservingCut(
            existing: existing,
            older: older,
            cursorCloseTime: cursorClose,
            fallbackIndex: cutIdx,
            periodSeconds: step
        )
        XCTAssertEqual(merged.count, 50)
        XCTAssertEqual(nextIdx, 37)
        XCTAssertEqual(merged[nextIdx].time, cutCandle.time, accuracy: 0.001)

        // 2. Decode FullHistoryStatusPayload & FullHistoryEarliestPayload
        let statusJSON = """
        {
          "now_ms": 1795600000000,
          "ready_count": 1,
          "total_count": 2,
          "selected": {"symbol": "BTC-USDT-SWAP", "status": "ready", "source": "watchlist_top20", "progress_pct": 100.0, "earliest_ms": 1576483500000, "latest_ms": 1795599900000, "total_5m_bars": 620000},
          "items": [
            {"symbol": "BTC-USDT-SWAP", "status": "ready", "source": "watchlist_top20", "progress_pct": 100.0, "earliest_ms": 1576483500000, "latest_ms": 1795599900000, "total_5m_bars": 620000},
            {"symbol": "ETH-USDT-SWAP", "status": "syncing", "source": "watchlist_top20", "progress_pct": 42.5, "earliest_ms": 1580212800000, "latest_ms": 1795599900000, "total_5m_bars": 200000}
          ]
        }
        """.data(using: .utf8)!
        let status = try JSONDecoder().decode(FullHistoryStatusPayload.self, from: statusJSON)
        XCTAssertEqual(status.items.count, 2)
        XCTAssertTrue(status.items[0].isReady)
        XCTAssertTrue(status.items[1].isSyncing)
        XCTAssertEqual(status.selected?.earliestMs ?? 0, 1_576_483_500_000, accuracy: 1.0)
    }

    func testOrderSignalV3AlertModelsDecodeAndFallbackDefaults() throws {
        XCTAssertEqual(AlertRuleItem.fallbackDefaults.count, 13)
        XCTAssertTrue(AlertRuleItem.fallbackDefaults.contains(where: { $0.id == "playbook_v3_retest_15m" }))
        XCTAssertTrue(AlertRuleItem.fallbackDefaults.contains(where: { $0.id == "playbook_msb_1h" }))
        let v3Rule = try XCTUnwrap(AlertRuleItem.fallbackDefaults.first(where: { $0.id == "order_signal_v3" }))
        XCTAssertFalse(v3Rule.enabled)
        XCTAssertEqual(v3Rule.params.timeframes, ["5m", "15m"])
        XCTAssertEqual(v3Rule.params.signals, ["agg_perfect", "spa", "real"])
        XCTAssertEqual(v3Rule.options.signals, ["agg_perfect", "agg", "spa", "real"])
        XCTAssertEqual(v3Rule.options.scopes, ["watchlist"])

        let customJSON = """
        {
          "id": 42,
          "kind": "order_v3",
          "kind_label": "做单指标 V3.0",
          "target_scope": "symbol",
          "symbol": "BTC-USDT-SWAP",
          "timeframes": ["5m", "15m"],
          "signals": ["agg_perfect", "real"],
          "signals_label": "⭐聚(RR≥3) / Real多/空",
          "boundary": "week_1618",
          "boundary_label": "周 1.618 外",
          "direction": "long",
          "direction_label": "仅做多 ✓",
          "min_turnover_musd": 0.0,
          "note": "顺势多",
          "enabled": true,
          "activated_ms": 1764115200000,
          "created_ms": 1764115200000,
          "last_triggered_ms": null,
          "trigger_count": 0
        }
        """.data(using: .utf8)!
        let decoded = try JSONDecoder().decode(CustomConditionAlertItem.self, from: customJSON)
        XCTAssertEqual(decoded.kind, "order_v3")
        XCTAssertEqual(decoded.signals, ["agg_perfect", "real"])
        XCTAssertEqual(decoded.effectiveSignalsLabel, "⭐聚(RR≥3) / Real多/空")

        // Backwards compatibility: legacy JSON without `signals` / `signals_label` still decodes cleanly
        let legacyJSON = """
        {
          "id": 7,
          "kind": "fanshen",
          "kind_label": "1.618 勾叉信号 (✓/×)",
          "target_scope": "all",
          "symbol": "",
          "timeframes": ["1H"],
          "boundary": "week_1618",
          "boundary_label": "周 1.618 外",
          "direction": "both",
          "direction_label": "双向",
          "min_turnover_musd": 5.0,
          "note": "",
          "enabled": true,
          "activated_ms": 1764115200000,
          "created_ms": 1764115200000,
          "last_triggered_ms": null,
          "trigger_count": 0
        }
        """.data(using: .utf8)!
        let legacy = try JSONDecoder().decode(CustomConditionAlertItem.self, from: legacyJSON)
        XCTAssertNil(legacy.signals)
        XCTAssertEqual(legacy.effectiveSignalsLabel, "")

        // Legacy MonthFibSettings JSON without `showFirstWeekBounds` defaults to false (1.618 lines only)
        let legacyMonthJSON = """
        {
          "timezoneId": "America/New_York",
          "upper1618Hex": 13192019,
          "lower1618Hex": 13192019,
          "boundaryHex": 6975614,
          "lineWidth": 1.0,
          "lineStyle": "solid",
          "historyOpacity": 0.82,
          "showFirstWeekShade": false,
          "showPriceLabels": false
        }
        """.data(using: .utf8)!
        let decodedMonth = try JSONDecoder().decode(MonthFibSettings.self, from: legacyMonthJSON)
        XCTAssertFalse(decodedMonth.showFirstWeekBounds)
    }

    @MainActor
    func testAlarmStrategyAccordionAndEnabledOnlyFilterRespondToClick() {
        let store = WorkspaceStore()
        store.rightSidebarVisible = true
        store.activeDockTab = .alarms
        store.alertRules = AlertRuleItem.fallbackDefaults

        let palette = TerminalPalette.resolve(.tvClassic, systemScheme: .light)
        let win = NSWindow(
            contentRect: NSRect(x: 120, y: 120, width: 340, height: 680),
            styleMask: [.titled, .closable, .resizable, .fullSizeContentView],
            backing: .buffered,
            defer: false
        )
        win.isReleasedWhenClosed = false
        let host = NSHostingView(rootView: SignalSidebar(store: store, palette: palette).frame(width: 340, height: 680))
        host.frame = NSRect(x: 0, y: 0, width: 340, height: 680)
        win.contentView = host
        win.orderBack(nil)
        RunLoop.main.run(until: Date().addingTimeInterval(0.3))

        func collectFocusRings(_ v: NSView, out: inout [NSView]) {
            if "\(type(of: v))".contains("FocusRing") { out.append(v) }
            for s in v.subviews { collectFocusRings(s, out: &out) }
        }
        func clickView(_ v: NSView) {
            let r = v.convert(v.bounds, to: nil)
            let pt = NSPoint(x: r.midX, y: r.midY)
            let down = NSEvent.mouseEvent(with: .leftMouseDown, location: pt, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: win.windowNumber, context: nil, eventNumber: 1, clickCount: 1, pressure: 1)!
            let up = NSEvent.mouseEvent(with: .leftMouseUp, location: pt, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime + 0.04, windowNumber: win.windowNumber, context: nil, eventNumber: 2, clickCount: 1, pressure: 0)!
            win.sendEvent(down)
            win.sendEvent(up)
            RunLoop.main.run(until: Date().addingTimeInterval(0.3))
        }

        // 1. Collapsed state should NOT expose the 6 timeframe buttons or 4 signal tier buttons yet
        var rings: [NSView] = []
        collectFocusRings(host, out: &rings)
        let rowButtonsBefore = rings.filter { $0.convert($0.bounds, to: nil).midY < 600 && $0.convert($0.bounds, to: nil).minX < 220 }
            .sorted { $0.convert($0.bounds, to: nil).midY > $1.convert($0.bounds, to: nil).midY }
        XCTAssertGreaterThanOrEqual(rowButtonsBefore.count, 5, "Collapsed strategy rows should render compactly")

        // 2. Click first strategy row ("1.618 勾叉信号") -> accordion expands exposing 6 tf + 3 boundary + 3 dir + 2 scope + 4 turnover buttons
        let beforeTotal = rings.count
        clickView(rowButtonsBefore[0])
        rings.removeAll()
        collectFocusRings(host, out: &rings)
        XCTAssertGreaterThan(rings.count, beforeTotal + 8, "Clicking a strategy row must expand its inline parameter controls")

        // 3. Click again to collapse back cleanly (allow brief settle window for SwiftUI easeOut transition under load)
        let rowButtonsExpanded = rings.filter { $0.convert($0.bounds, to: nil).midY < 600 && $0.convert($0.bounds, to: nil).minX < 220 }
            .sorted { $0.convert($0.bounds, to: nil).midY > $1.convert($0.bounds, to: nil).midY }
        if let firstHeader = rowButtonsExpanded.first {
            clickView(firstHeader)
            for _ in 0..<12 {
                host.layoutSubtreeIfNeeded()
                rings.removeAll()
                collectFocusRings(host, out: &rings)
                if rings.count <= beforeTotal + 2 { break }
                RunLoop.main.run(until: Date().addingTimeInterval(0.1))
            }
            XCTAssertLessThanOrEqual(rings.count, beforeTotal + 2, "Clicking expanded header must collapse parameter controls")
        }

        win.orderOut(nil)
        win.close()
    }

    @MainActor
    func testLocalSignalAlertEngineIsolationPersistenceAndEvaluators() async throws {
        // 1. Standalone/remote Mac mode isolates & persists local alert rules and blocks host-only rules
        let udRulesKey = "spike.desktop.localAlertRules.v1"
        let udLogsKey = "spike.desktop.localTriggerLogs.v1"
        let prevRules = UserDefaults.standard.data(forKey: udRulesKey)
        let prevLogs = UserDefaults.standard.data(forKey: udLogsKey)
        defer {
            if let prevRules { UserDefaults.standard.set(prevRules, forKey: udRulesKey) }
            else { UserDefaults.standard.removeObject(forKey: udRulesKey) }
            if let prevLogs { UserDefaults.standard.set(prevLogs, forKey: udLogsKey) }
            else { UserDefaults.standard.removeObject(forKey: udLogsKey) }
        }
        UserDefaults.standard.removeObject(forKey: udRulesKey)
        UserDefaults.standard.removeObject(forKey: udLogsKey)

        let store = WorkspaceStore()
        store.connectionStatus = .remote(latencyMs: 35)
        XCTAssertTrue(store.usesLocalPriceAlerts)

        await store.updateAlertRule(
            ruleId: "order_signal_v3",
            enabled: true,
            params: AlertRuleParams(timeframes: ["15m"], signals: ["agg_perfect", "real"], scope: "all", direction: "long")
        )
        // Host-only rule toggle must be ignored in local standalone mode
        await store.updateAlertRule(ruleId: "market_spike_25", enabled: true)

        let reloaded = WorkspaceStore()
        let v3Rule = try XCTUnwrap(reloaded.localAlertRules.first(where: { $0.id == "order_signal_v3" }))
        XCTAssertTrue(v3Rule.enabled)
        XCTAssertEqual(v3Rule.params.timeframes, ["15m"])
        XCTAssertEqual(v3Rule.params.signals, ["agg_perfect", "real"])
        XCTAssertEqual(v3Rule.params.scope, "watchlist", "Local standalone mode forces scope to watchlist")
        XCTAssertNotNil(v3Rule.activatedMs)
        let spikeRule = try XCTUnwrap(reloaded.localAlertRules.first(where: { $0.id == "market_spike_25" }))
        XCTAssertFalse(spikeRule.enabled, "Host-only rule must stay disabled in standalone local mode")

        // 2. Local delivery writes local trigger log & increments counters
        let delivery = LocalAlertDelivery(
            eventKey: "v3:BTC-USDT-SWAP:15m:agg:1764115200000:long",
            category: "order_v3",
            ruleId: "order_signal_v3",
            ruleTitle: "做单 V3 · 15m",
            symbol: "BTC-USDT-SWAP",
            timeframe: "15m",
            direction: "long",
            pushTitle: "🟢 BTC · 15m 🔥聚多 16/18 ⭐完美信号",
            pushBody: "方向：做多 · 收盘：95100",
            summary: "🔥聚多 16/18 ⭐完美信号 · 收盘 95100",
            price: 95100,
            level: nil,
            barCloseMs: 1_764_116_100_000,
            matchedCustomIds: []
        )
        store.applyLocalSignalDeliveries([delivery])
        XCTAssertEqual(store.localAlertTriggerLogs.count, 1)
        XCTAssertEqual(store.localAlertTriggerLogs[0].symbol, "BTC-USDT-SWAP")
        XCTAssertEqual(store.localAlertTriggerLogs[0].category, "order_v3")

        // 3. Pure Fanshen Stoch(5,3,3) closed-bar evaluator parity + signal tier matching
        let t0: Double = 1_764_028_800 // NY Tuesday evening (non-weekend)
        let step: Double = 3600
        let bars: [Candle] = (0..<11).map { i in
            Candle(time: t0 + Double(i) * step, open: 92, high: 100, low: 90, close: 90, volume: 100)
        } + [
            Candle(time: t0 + 11 * step, open: 90, high: 100, low: 89, close: 91.5, volume: 100)
        ]
        let fsHit = LocalSignalAlertEngine.evaluateFanshenClosedBar(
            bars: bars, lowerBound: 90.0, upperBound: 120.0, readySec: t0 - 10 * step, expiresSec: t0 + 50 * step
        )
        XCTAssertEqual(fsHit?.side, "long")
        XCTAssertEqual(fsHit?.glyph, "✓")

        XCTAssertTrue(LocalSignalAlertEngine.orderV3SignalMatches("agg_perfect", allowed: ["agg"]))
        XCTAssertFalse(LocalSignalAlertEngine.orderV3SignalMatches("agg", allowed: ["agg_perfect"]))
        XCTAssertEqual(LocalSignalAlertEngine.dedupGroup(forOrderV3Signal: "agg_perfect"), "agg")

        // 4. Complete 15m aggregation from 5m bars
        let m5Bars: [Candle] = (0..<7).map { i in
            Candle(time: t0 + Double(i) * 300, open: 100, high: 101 + Double(i), low: 99, close: 100.5, volume: 10)
        }
        let m15Bars = LocalSignalAlertEngine.aggregateComplete15m(from: m5Bars)
        XCTAssertEqual(m15Bars.count, 2, "7 x 5m bars yield exactly 2 complete 15m bars (drops trailing incomplete 1 bar)")
        XCTAssertEqual(m15Bars[0].high, 103.0)
        XCTAssertEqual(m15Bars[1].high, 106.0)
    }

    @MainActor
    func testAdaptivePollingIntervalsAndCloudRecomputeDedup() {
        // 1. Feed & ticker base sleep delays foreground vs background
        XCTAssertEqual(WorkspaceStore.nextFeedPollDelaySeconds(isAppActive: true), 10.0)
        XCTAssertEqual(WorkspaceStore.nextFeedPollDelaySeconds(isAppActive: false), 30.0)

        XCTAssertEqual(
            WorkspaceStore.nextTickerPollDelaySeconds(isAppActive: true, rightSidebarVisible: true, activeDockTab: .signals, hasActiveLocalPriceAlerts: false),
            2.5
        )
        XCTAssertEqual(
            WorkspaceStore.nextTickerPollDelaySeconds(isAppActive: true, rightSidebarVisible: false, activeDockTab: .signals, hasActiveLocalPriceAlerts: false),
            8.0
        )
        XCTAssertEqual(
            WorkspaceStore.nextTickerPollDelaySeconds(isAppActive: true, rightSidebarVisible: false, activeDockTab: .paper, hasActiveLocalPriceAlerts: true),
            2.5
        )
        XCTAssertEqual(
            WorkspaceStore.nextTickerPollDelaySeconds(isAppActive: false, rightSidebarVisible: true, activeDockTab: .signals, hasActiveLocalPriceAlerts: false),
            25.0
        )
        XCTAssertEqual(
            WorkspaceStore.nextTickerPollDelaySeconds(isAppActive: false, rightSidebarVisible: true, activeDockTab: .signals, hasActiveLocalPriceAlerts: true),
            5.0
        )

        // 2. Per-channel tiered intervals: visible panel gets fast (10s/30s), hidden panels drop to slow (60s/180s)
        XCTAssertEqual(
            WorkspaceStore.pollIntervalSeconds(
                for: .spikeAlerts, isAppActive: true, rightSidebarVisible: false, activeDockTab: .signals,
                selectedSource: .watchlist, anyCloudOverlayEnabled: false, anyPaperTradesOverlayEnabled: false, anyFullHistorySyncingOrReplaying: false
            ),
            10.0
        )
        XCTAssertEqual(
            WorkspaceStore.pollIntervalSeconds(
                for: .paperTracks, isAppActive: true, rightSidebarVisible: true, activeDockTab: .signals,
                selectedSource: .watchlist, anyCloudOverlayEnabled: false, anyPaperTradesOverlayEnabled: false, anyFullHistorySyncingOrReplaying: false
            ),
            10.0,
            "paperTracks stays on fast tier so real-time fullscreen LIVE open alarms trigger within seconds"
        )
        XCTAssertEqual(
            WorkspaceStore.pollIntervalSeconds(
                for: .paperTracks, isAppActive: true, rightSidebarVisible: true, activeDockTab: .paper,
                selectedSource: .watchlist, anyCloudOverlayEnabled: false, anyPaperTradesOverlayEnabled: false, anyFullHistorySyncingOrReplaying: false
            ),
            10.0
        )
        XCTAssertEqual(
            WorkspaceStore.pollIntervalSeconds(
                for: .cloudSignals, isAppActive: true, rightSidebarVisible: false, activeDockTab: .signals,
                selectedSource: .watchlist, anyCloudOverlayEnabled: true, anyPaperTradesOverlayEnabled: false, anyFullHistorySyncingOrReplaying: false
            ),
            10.0
        )
        XCTAssertEqual(
            WorkspaceStore.pollIntervalSeconds(
                for: .monthTouches, isAppActive: false, rightSidebarVisible: true, activeDockTab: .signals,
                selectedSource: .watchlist, anyCloudOverlayEnabled: false, anyPaperTradesOverlayEnabled: false, anyFullHistorySyncingOrReplaying: false
            ),
            180.0
        )
        XCTAssertEqual(
            WorkspaceStore.pollIntervalSeconds(
                for: .fullHistory, isAppActive: true, rightSidebarVisible: true, activeDockTab: .signals,
                selectedSource: .watchlist, anyCloudOverlayEnabled: false, anyPaperTradesOverlayEnabled: false, anyFullHistorySyncingOrReplaying: true
            ),
            12.0
        )
        XCTAssertEqual(
            WorkspaceStore.pollIntervalSeconds(
                for: .fullHistory, isAppActive: true, rightSidebarVisible: true, activeDockTab: .signals,
                selectedSource: .watchlist, anyCloudOverlayEnabled: false, anyPaperTradesOverlayEnabled: false, anyFullHistorySyncingOrReplaying: false
            ),
            60.0
        )

        // 3. On-demand due calculation: after 15s on Watchlist, only fast channels (spikeAlerts/serverAlerts) are due;
        //    switching to monthTouch forces immediate fetch because elapsed (15s) >= 8s.
        let store = WorkspaceStore()
        store.isAppActive = true
        store.rightSidebarVisible = true
        store.activeDockTab = .signals
        store.selectedSource = .watchlist
        store.activeTab.overlayConfig.showCloud = false
        store.activeTab.overlayConfig.showPaperTrades = false
        let t0 = Date(timeIntervalSince1970: 1_764_100_000)
        for ch in MonitorFeedChannel.allCases {
            store.feedLastFetchedAt[ch] = t0
        }
        let t15 = t0.addingTimeInterval(15.0)
        let dueRegular = store.dueFeedChannels(now: t15, useServerAlerts: true, isLocalHost: true)
        XCTAssertEqual(dueRegular, [.spikeAlerts, .serverAlerts, .paperTracks])

        let dueRemote = store.dueFeedChannels(now: t15, useServerAlerts: false, isLocalHost: false)
        XCTAssertEqual(dueRemote, [.spikeAlerts, .paperTracks])

        let dueOnTabSwitch = store.dueFeedChannels(
            now: t15, forceChannels: [.monthTouches], minStaleForForced: 8.0, useServerAlerts: true, isLocalHost: true
        )
        XCTAssertEqual(dueOnTabSwitch, [.monthTouches])

        // If freshly fetched 3s ago, switching tabs skips redundant fetch
        let dueFreshSwitch = store.dueFeedChannels(
            now: t0.addingTimeInterval(3.0), forceChannels: [.monthTouches], minStaleForForced: 8.0, useServerAlerts: true, isLocalHost: true
        )
        XCTAssertTrue(dueFreshSwitch.isEmpty)

        // 4. cloudSignals dedup skips redundant indicator recompute
        let item = CloudSignalItem(
            id: "btc-1", symbol: "BTC-USDT-SWAP", side: 1, timeframe: "12H",
            signalOpenMs: 1_764_000_000_000, confirmedMs: 1_764_043_200_000,
            entry: 95000, confirmationClose: 95100, stop: 93000, target: 99000,
            plannedRr: 2.0, ema20: 94500, ema50: 92000, range: nil
        )
        XCTAssertTrue(store.applyCloudSignalsIfChanged([item]), "First distinct payload should update & recompute")
        XCTAssertFalse(store.applyCloudSignalsIfChanged([item]), "Identical payload must short-circuit and skip recompute")
    }

    @MainActor
    func testThemePresetsAccentTokensAndSolidCanvasGuard() {
        // 1. All 7 visual theme presets + system follow resolve cleanly with expected chrome/canvas polarity
        XCTAssertEqual(ThemeMode.visualPresets.count, 7)
        XCTAssertEqual(ThemeMode(rawValue: "tvClassic"), .tvClassic)
        XCTAssertEqual(ThemeMode(rawValue: "playbookOcean"), .playbookOcean)
        XCTAssertEqual(ThemeMode(rawValue: "midnightSlate"), .midnightSlate)
        XCTAssertEqual(ThemeMode(rawValue: "warmPaper"), .warmPaper)
        XCTAssertEqual(ThemeMode(rawValue: "graphiteAmber"), .graphiteAmber)

        let ocean = TerminalPalette.resolve(.playbookOcean, systemScheme: .light)
        XCTAssertTrue(ocean.darkChrome && ocean.darkCanvas && ocean.usesPlaybookOceanStyle)
        XCTAssertTrue(ocean.withAccent(.emerald).usesPlaybookOceanStyle)

        let midnight = TerminalPalette.resolve(.midnightSlate, systemScheme: .light)
        XCTAssertTrue(midnight.darkChrome && midnight.darkCanvas && !midnight.usesPlaybookOceanStyle)

        let paper = TerminalPalette.resolve(.warmPaper, systemScheme: .dark)
        XCTAssertFalse(paper.darkChrome || paper.darkCanvas)

        let graphite = TerminalPalette.resolve(.graphiteAmber, systemScheme: .light)
        XCTAssertTrue(graphite.darkChrome && graphite.darkCanvas)

        let sysDark = TerminalPalette.resolve(.system, systemScheme: .dark)
        let sysLight = TerminalPalette.resolve(.system, systemScheme: .light)
        XCTAssertTrue(sysDark.darkCanvas)
        XCTAssertFalse(sysLight.darkCanvas)

        // 2. 5 Accent presets & 3-tier concentric radius hierarchy
        XCTAssertEqual(AccentPreset.allCases.count, 5)
        XCTAssertGreaterThan(AppRadius.panel, AppRadius.card)
        XCTAssertGreaterThan(AppRadius.card, AppRadius.pill)
        for preset in AccentPreset.allCases {
            let p = TerminalPalette.resolve(.midnightSlate, systemScheme: .dark, accent: preset)
            XCTAssertTrue(p.darkCanvas)
            XCTAssertFalse(preset.hexLabel.isEmpty)
        }

        // 3. Solid-Canvas Guard keeps chrome translucent while forcing chart canvas 100% opaque
        let guardedCanvasOpacity = GlassPanelModifier.effectiveTintOpacity(
            mode: .liquid, isDark: true, isModal: false, useCanvasTint: true, solidCanvasGuard: true
        )
        let guardedChromeOpacity = GlassPanelModifier.effectiveTintOpacity(
            mode: .liquid, isDark: true, isModal: false, useCanvasTint: false, solidCanvasGuard: true
        )
        let unguardedCanvasOpacity = GlassPanelModifier.effectiveTintOpacity(
            mode: .liquid, isDark: true, isModal: false, useCanvasTint: true, solidCanvasGuard: false
        )
        XCTAssertEqual(guardedCanvasOpacity, 1.0, accuracy: 1e-6)
        XCTAssertLessThan(guardedChromeOpacity, 0.35)
        XCTAssertLessThan(unguardedCanvasOpacity, 0.65)

        // 4. WorkspaceStore appearance state + reset defaults + AppearancePopover smoke render
        let prevTheme = UserDefaults.standard.string(forKey: "spike.desktop.theme")
        let prevAccent = UserDefaults.standard.string(forKey: "spike.desktop.accentPreset")
        let prevGlass = UserDefaults.standard.string(forKey: "spike.desktop.glassMode")
        let prevGuard = UserDefaults.standard.object(forKey: "spike.desktop.solidCanvasGuard")
        defer {
            if let prevTheme { UserDefaults.standard.set(prevTheme, forKey: "spike.desktop.theme") } else { UserDefaults.standard.removeObject(forKey: "spike.desktop.theme") }
            if let prevAccent { UserDefaults.standard.set(prevAccent, forKey: "spike.desktop.accentPreset") } else { UserDefaults.standard.removeObject(forKey: "spike.desktop.accentPreset") }
            if let prevGlass { UserDefaults.standard.set(prevGlass, forKey: "spike.desktop.glassMode") } else { UserDefaults.standard.removeObject(forKey: "spike.desktop.glassMode") }
            if let prevGuard { UserDefaults.standard.set(prevGuard, forKey: "spike.desktop.solidCanvasGuard") } else { UserDefaults.standard.removeObject(forKey: "spike.desktop.solidCanvasGuard") }
        }

        let store = WorkspaceStore()
        store.glassMode = .liquid
        store.solidCanvasGuard = true
        XCTAssertEqual(store.effectiveCanvasGlassMode, .solid)
        store.solidCanvasGuard = false
        XCTAssertEqual(store.effectiveCanvasGlassMode, .liquid)

        store.themeMode = .midnightSlate
        store.accentPreset = .emerald
        let host = NSHostingView(rootView: AppearancePopover(store: store, palette: midnight) {})
        host.frame = NSRect(x: 0, y: 0, width: 316, height: 480)
        host.layoutSubtreeIfNeeded()
        XCTAssertGreaterThan(host.fittingSize.height, 200)

        store.resetAppearanceToDefaults()
        XCTAssertEqual(store.themeMode, .tvClassic)
        XCTAssertEqual(store.accentPreset, .tvBlue)
        XCTAssertEqual(store.glassMode, .liquid)
        XCTAssertTrue(store.solidCanvasGuard)
    }

    @MainActor
    func testNativeWatchlistTablePerformanceCacheAndLocal6RulesWithoutHostLabels() throws {
        // 1. Local standalone engine supports all 6 core technical & level rules + 4H trendline custom conditions
        for ruleId in ["order_signal_v3", "fanshen_markers", "cloud_12h_reclaim", "tl4h_break_1h", "tl4h_touch", "month_1618_reclaim"] {
            XCTAssertTrue(LocalSignalAlertEngine.isLocallySupported(ruleId: ruleId), "Expected local support for \(ruleId)")
        }
        XCTAssertTrue(LocalSignalAlertEngine.isLocallySupported(customKind: "tl4h_break"))
        XCTAssertTrue(LocalSignalAlertEngine.isLocallySupported(customKind: "tl4h_touch"))

        // 2. Pure causal Month 1.618 Reclaim evaluator
        let t0: Double = 1_764_000_000
        let reclaimLongBar = Candle(time: t0, open: 101, high: 102, low: 98.5, close: 100.8, volume: 500)
        let mLong = LocalSignalAlertEngine.evaluateMonth1618ReclaimClosedBar(
            h1Bars: [reclaimLongBar], lower1618: 100.0, upper1618: 120.0, readySec: t0 - 3600, expiresSec: t0 + 86400
        )
        XCTAssertEqual(mLong?.side, "long")
        let reclaimShortBar = Candle(time: t0, open: 119, high: 121.5, low: 118, close: 119.4, volume: 500)
        let mShort = LocalSignalAlertEngine.evaluateMonth1618ReclaimClosedBar(
            h1Bars: [reclaimShortBar], lower1618: 100.0, upper1618: 120.0, readySec: t0 - 3600, expiresSec: t0 + 86400
        )
        XCTAssertEqual(mShort?.side, "short")

        // 3. Non-blocking cachedRoundedIcon returns immediate 20x20pt image for both known and unknown coins
        let btcImg = CoinIconProvider.shared.cachedRoundedIcon(for: "BTC-USDT-SWAP")
        let unknownImg = CoinIconProvider.shared.cachedRoundedIcon(for: "ZZZZZZ-USDT-SWAP")
        XCTAssertEqual(btcImg.size.width, 20, accuracy: 0.5)
        XCTAssertEqual(unknownImg.size.width, 20, accuracy: 0.5)

        // 4. Watchlist order caching isolates 10Hz WebSocket single-symbol ticks from batch re-sorting
        let store = WorkspaceStore()
        var tickers: [String: OkxSwapTickerInfo] = [:]
        var syms: [String] = []
        for i in 0..<250 {
            let sym = "COIN\(i)-USDT-SWAP"
            syms.append(sym)
            tickers[sym] = OkxSwapTickerInfo(symbol: sym, last: Double(1000 - i), turnover24hUsdt: Double(10_000_000 - i * 1000), change24hPct: Double(i % 10) - 4.0)
        }
        store.watchlistSymbols = syms
        store.okxTickers = tickers
        store.watchlistSortMode = .priceDesc

        let orderBefore = store.filteredWatchlist
        XCTAssertEqual(orderBefore.count, 250)
        XCTAssertEqual(orderBefore.first, "COIN0-USDT-SWAP")

        let batchVersionBefore = store.marketBatchVersion
        var tickedSymbols: [String] = []
        store.onLiveQuoteTick = { tickedSymbols.append($0) }
        store.recordLiveQuoteTick(symbol: "COIN249-USDT-SWAP", price: 99999.0)
        XCTAssertEqual(store.marketBatchVersion, batchVersionBefore, "Single live tick must NOT increment marketBatchVersion")
        XCTAssertEqual(tickedSymbols, ["COIN249-USDT-SWAP"])
        XCTAssertEqual(store.filteredWatchlist.first, "COIN0-USDT-SWAP", "Single live tick must NOT churn cached sort order during scroll")

        // 5. Native AppKit NSTableView mounts with fixed 34pt row height & on-demand right-click menu
        let palette = TerminalPalette.resolve(.midnightSlate, systemScheme: .dark)
        let host = NSHostingView(rootView: NativeWatchlistTableView(
            store: store,
            symbols: orderBefore,
            selectedSymbol: "COIN0-USDT-SWAP",
            isFlaggedList: false,
            canDragReorder: false,
            canRemoveRow: true,
            palette: palette,
            paletteSignature: "midnight-tvBlue-true-liquid",
            quoteBatchToken: store.marketBatchVersion,
            flagToken: store.flagRevision
        ).frame(width: 286, height: 600))
        host.frame = NSRect(x: 0, y: 0, width: 286, height: 600)
        host.layoutSubtreeIfNeeded()

        func findTableView(_ v: NSView) -> WatchlistAppKitTableView? {
            if let tv = v as? WatchlistAppKitTableView { return tv }
            for sub in v.subviews {
                if let hit = findTableView(sub) { return hit }
            }
            return nil
        }
        let tv = try XCTUnwrap(findTableView(host), "Native WatchlistAppKitTableView should be mounted")
        XCTAssertEqual(tv.numberOfRows, 250)
        XCTAssertEqual(tv.rowHeight, 34, accuracy: 0.1)
        XCTAssertFalse(tv.usesAutomaticRowHeights)
        let menu = tv.coordinator?.buildContextMenu(forRow: 0)
        XCTAssertNotNil(menu)
        XCTAssertGreaterThanOrEqual(menu?.items.count ?? 0, 8)
    }

    @MainActor
    func testPaperFundedFilterTrendlineSplitAndGlobalSpikeAlarmEngine() throws {
        // 1. PaperPositionItem.isFunded filters out taken=0 / notional=0 shadow rows matching web frontend
        let paperJSON = """
        [
          {"id":1,"symbol":"WCT-USDT-SWAP","side":-1,"entry":0.031,"taken":1,"notional":520.15,"pnl":15.63,"note":null},
          {"id":2,"symbol":"PARTI-USDT-SWAP","side":-1,"entry":0.041,"taken":0,"notional":0.0,"pnl":0.0,"note":"order_0"},
          {"id":3,"symbol":"OLD-USDT-SWAP","side":1,"entry":1.25,"pnl":4.2}
        ]
        """.data(using: .utf8)!
        let decodedPositions = try JSONDecoder().decode([PaperPositionItem].self, from: paperJSON)
        XCTAssertEqual(decodedPositions.count, 3)
        XCTAssertTrue(decodedPositions[0].isFunded)
        XCTAssertFalse(decodedPositions[1].isFunded, "Shadow order_0 row with taken=0 must NOT appear in funded closed trades")
        XCTAssertTrue(decodedPositions[2].isFunded, "Legacy rows omitting taken/notional stay funded")

        // 2. Trendline list cleanly separates breakOnly vs touchOnly
        let store = WorkspaceStore()
        let nowMs = Date().timeIntervalSince1970 * 1000.0
        let tlJSON = """
        [
          {"event_id":"b1","symbol":"BTC-USDT-SWAP","kind":"break","timeframe":"1H","confirmed_ms":\(nowMs - 60000),"candle_ms":\(nowMs - 3600000),"level":60000,"close":60500,"high":60600,"a_ms":\(nowMs - 86400000),"a_price":62000,"b_ms":\(nowMs - 43200000),"b_price":61000},
          {"event_id":"t1","symbol":"ETH-USDT-SWAP","kind":"touch","timeframe":"5m","confirmed_ms":\(nowMs - 30000),"candle_ms":\(nowMs - 300000),"level":2500,"close":2490,"high":2501,"a_ms":\(nowMs - 86400000),"a_price":2600,"b_ms":\(nowMs - 43200000),"b_price":2550},
          {"event_id":"t2","symbol":"SOL-USDT-SWAP","kind":"touch","timeframe":"1H","confirmed_ms":\(nowMs - 15000),"candle_ms":\(nowMs - 3600000),"level":160,"close":159,"high":160.2,"a_ms":\(nowMs - 86400000),"a_price":170,"b_ms":\(nowMs - 43200000),"b_price":165}
        ]
        """.data(using: .utf8)!
        store.trendlineBreaks = try JSONDecoder().decode([TrendlineBreakItem].self, from: tlJSON)
        store.onlyRecent24H = false
        store.trendKindFilter = .all
        XCTAssertEqual(store.filteredTrendlines.count, 3)
        store.trendKindFilter = .breakOnly
        XCTAssertEqual(store.filteredTrendlines.map(\.eventId), ["b1"])
        store.trendKindFilter = .touchOnly
        XCTAssertEqual(Set(store.filteredTrendlines.map(\.eventId)), Set(["t1", "t2"]))

        // 3. Global spike resonance SSE packet decoding (bool/int test flag, live touches, depth, 6h expiry, audio WAV)
        let pktJSON = """
        {
          "version": 7,
          "now_ms": \(nowMs),
          "active": [
            {
              "id": 88,
              "side": "lower",
              "first_ms": \(nowMs - 120000),
              "last_ms": \(nowMs - 60000),
              "created_ms": \(nowMs - 60000),
              "n": 27,
              "trigger_n": 25,
              "symbols": ["BTC-USDT-SWAP", "SOL-USDT-SWAP"],
              "trigger_symbols": ["BTC-USDT-SWAP"],
              "ack_ms": null,
              "test": 0,
              "live": {
                "window_end_ms": \(nowMs + 29 * 60000),
                "touches": [
                  {"symbol":"BTC-USDT-SWAP","level":60000,"touch_price":59700,"price":59400,"observed_ms":\(nowMs - 60000),"candle_ms":\(nowMs - 60000)},
                  {"symbol":"SOL-USDT-SWAP","level":150,"touch_price":149.5,"price":151.5,"observed_ms":\(nowMs - 10000),"candle_ms":\(nowMs - 30000)}
                ],
                "reference": {
                  "BTC-USDT-SWAP": {"at": 60000, "now": 59400},
                  "ETH-USDT-SWAP": {"at": 2500, "now": 2450}
                },
                "paper": [{"track": "live-allin3", "opened": 2}]
              }
            },
            {
              "id": 77,
              "side": "upper",
              "first_ms": \(nowMs - 8 * 3600 * 1000),
              "last_ms": \(nowMs - 8 * 3600 * 1000),
              "created_ms": \(nowMs - 8 * 3600 * 1000),
              "n": 25,
              "symbols": ["ETH-USDT-SWAP"],
              "ack_ms": null,
              "test": 1
            }
          ]
        }
        """.data(using: .utf8)!
        let pkt = try JSONDecoder().decode(GlobalSpikeStreamPacket.self, from: pktJSON)
        let ctrl = GlobalSpikeAlarmController()
        ctrl.soundEnabled = false
        ctrl.applyPacket(pkt)

        // Alert #77 is older than 6h activeExpiryMs -> pruned automatically; #88 remains active
        XCTAssertEqual(ctrl.activeAlerts.map(\.id), [88])
        XCTAssertTrue(ctrl.shouldPresentOverlay)
        let alert = try XCTUnwrap(ctrl.selectedAlert)
        XCTAssertFalse(alert.isTest)

        let facts = GlobalSpikeDeskFacts.compute(for: alert)
        XCTAssertEqual(facts.totalCount, 27)
        XCTAssertEqual(facts.laterCount, 2)
        XCTAssertEqual(facts.outsideCount, 1) // BTC is 1.0% outside (59400 < 60000); SOL reclaimed inside (151.5 > 150)
        XCTAssertEqual(facts.btcMovePct ?? 0, -1.0, accuracy: 0.01)
        XCTAssertEqual(facts.ethMovePct ?? 0, -2.0, accuracy: 0.01)
        XCTAssertEqual(facts.paperOpenedTotal, 2)

        // Minimize -> restore flow
        ctrl.minimize()
        XCTAssertFalse(ctrl.shouldPresentOverlay)
        XCTAssertTrue(ctrl.shouldShowMinimizedPill)
        ctrl.restore()
        XCTAssertTrue(ctrl.shouldPresentOverlay)

        // Pure in-memory dual-tone WAV header validation
        let wav = GlobalSpikeAlarmSiren.buildDualToneLoopWAV()
        XCTAssertGreaterThan(wav.count, 100_000)
        XCTAssertEqual(String(data: wav.prefix(4), encoding: .ascii), "RIFF")
        XCTAssertEqual(String(data: wav.subdata(in: 8..<12), encoding: .ascii), "WAVE")
    }

    func testCloudV19NewSettingsDefaultsAndBackwardCompatibleDecoding() throws {
        XCTAssertEqual(CloudV19Settings.default.planTimeframe, .h12)
        XCTAssertTrue(CloudV19Settings.default.lock12HCloudDirection)
        XCTAssertFalse(CloudV19Settings.default.distinguishPreConfirmZone)

        // Legacy persisted JSON without planTimeframe / lock12HCloudDirection / distinguishPreConfirmZone must decode cleanly
        let legacyJSON = """
        {
          "btcEthStopPct": 2.0,
          "otherStopPct": 4.0,
          "planOpacity": 0.31,
          "showRLabels": true
        }
        """.data(using: .utf8)!
        let decoded = try JSONDecoder().decode(CloudV19Settings.self, from: legacyJSON)
        XCTAssertEqual(decoded.btcEthStopPct, 2.0, accuracy: 1e-6)
        XCTAssertEqual(decoded.otherStopPct, 4.0, accuracy: 1e-6)
        XCTAssertEqual(decoded.planOpacity, 0.31, accuracy: 1e-6)
        XCTAssertTrue(decoded.showRLabels)
        XCTAssertEqual(decoded.planTimeframe, .h12)
        XCTAssertTrue(decoded.lock12HCloudDirection)
        XCTAssertFalse(decoded.distinguishPreConfirmZone)
    }

    func testCloudV19PreConfirmCloseAndFirstBarInclusiveEnd() throws {
        // Construct 60 contiguous UTC 12H bars in an uptrend (EMA20 > EMA50), followed by a NY Monday range and a Tuesday long wick-reclaim key bar that immediately stops out on the very next 12H bar.
        let step12H: Double = 43_200.0
        // Pick an exact UTC 12H aligned Tuesday start after a known NY Monday (2026-10-26 is NY Monday -> ready 2026-10-27 04:00 UTC; first UTC 12H >= ready is 2026-10-27 12:00 UTC)
        let monBounds = SpikeCloudV19Engine.nyMondayBounds(for: 1_793_016_000) // 2026-10-26 12:00 UTC
        let keyOpen = ceil(monBounds.ready / step12H) * step12H
        let firstBarStart = keyOpen - 55.0 * step12H

        var bars: [Candle] = []
        for i in 0..<55 {
            let t = firstBarStart + Double(i) * step12H
            let px = 100.0 + Double(i) * 0.5 // steady uptrend -> EMA20 > EMA50
            bars.append(Candle(time: t, open: px - 0.1, high: px + 0.3, low: px - 0.3, close: px, volume: 100))
        }
        // Backend NY Monday range: high=130, low=125 -> span=5 -> lower1618=121.91, upper1618=133.09
        let weekPayload = MondayLevelsPayload(
            symbol: "TEST-USDT-SWAP",
            timezone: "America/New_York",
            week: monBounds.key,
            startMs: monBounds.start * 1000.0,
            endMs: monBounds.ready * 1000.0,
            expiresMs: monBounds.expires * 1000.0,
            state: "ready",
            high: 130.0,
            low: 125.0,
            highMs: nil,
            lowMs: nil,
            upper: 133.09,
            lower: 121.91,
            displayPrevious: false,
            currentWeek: monBounds.key
        )
        // Key 12H bar: dips below lower1618 (121.91) and closes back inside at 128.0
        bars.append(Candle(time: keyOpen, open: 127.0, high: 129.0, low: 120.5, close: 128.0, volume: 200))
        // Immediately next 12H bar: crashes through 3% stop (121.91 * 0.97 = 118.2527) intrabar!
        let nextOpen = keyOpen + step12H
        bars.append(Candle(time: nextOpen, open: 127.8, high: 128.2, low: 115.0, close: 116.0, volume: 300))

        let snap = SpikeCloudV19Engine.compute(
            symbol: "TEST-USDT-SWAP",
            candles: bars,
            period: .h12,
            backendWeeks: [weekPayload],
            backendCloudSignals: [],
            settings: .default,
            cutoffTime: nil
        )
        XCTAssertEqual(snap.plans.count, 1)
        let plan = try XCTUnwrap(snap.plans.first)
        XCTAssertEqual(plan.side, 1)
        XCTAssertEqual(plan.entry, 121.91, accuracy: 1e-4)
        XCTAssertEqual(plan.confirmClose ?? 0, 128.0, accuracy: 1e-6)
        XCTAssertTrue(plan.ended)
        // Default V1.9 behavior: zero width on first-bar exit
        XCTAssertEqual(plan.drawEndTime, plan.confirmedTime, accuracy: 1e-3)
        // Optional switch behavior: preserves 1x 12H bar width covering the stop-out bar
        XCTAssertEqual(plan.inclusiveDrawEndTime, plan.confirmedTime + step12H, accuracy: 1e-3)
    }

    func testCloudV19PlanTimeframeSwitch15m1H4HWeeklyFirstAndNo12HLeak() throws {
        // Build 70 contiguous 1H bars in uptrend, triggering TWO 1H wick-reclaim bars in the same week;
        // verify 1H mode takes strictly the FIRST per week, sets 1H drawEnd (12*1H), and never leaks a backend 12H signal.
        let step1H: Double = 3_600.0
        let monBounds = SpikeCloudV19Engine.nyMondayBounds(for: 1_793_016_000)
        let key1Open = ceil(monBounds.ready / step1H) * step1H
        let start = key1Open - 60.0 * step1H

        var h1Bars: [Candle] = []
        for i in 0..<60 {
            let t = start + Double(i) * step1H
            let px = 100.0 + Double(i) * 0.4
            h1Bars.append(Candle(time: t, open: px - 0.1, high: px + 0.2, low: px - 0.2, close: px, volume: 10))
        }
        let weekPayload = MondayLevelsPayload(
            symbol: "TEST-USDT-SWAP",
            timezone: "America/New_York",
            week: monBounds.key,
            startMs: monBounds.start * 1000.0,
            endMs: monBounds.ready * 1000.0,
            expiresMs: monBounds.expires * 1000.0,
            state: "ready",
            high: 126.0,
            low: 122.0,
            highMs: nil,
            lowMs: nil,
            upper: 128.472,
            lower: 119.528,
            displayPrevious: false,
            currentWeek: monBounds.key
        )
        // Two qualifying 1H reclaim bars in the same week
        h1Bars.append(Candle(time: key1Open, open: 123.0, high: 124.0, low: 118.9, close: 123.5, volume: 20))
        h1Bars.append(Candle(time: key1Open + step1H, open: 123.5, high: 125.0, low: 119.0, close: 124.0, volume: 20))
        h1Bars.append(Candle(time: key1Open + 2 * step1H, open: 124.0, high: 126.0, low: 123.2, close: 125.5, volume: 20))

        // Inject a synthetic backend 12H signal that must NOT appear when planTimeframe == .h1
        let fakeBackend12H = CloudSignalItem(
            id: "fake-12h",
            symbol: "TEST-USDT-SWAP",
            side: -1,
            timeframe: "12H",
            signalOpenMs: (key1Open + 5 * step1H) * 1000.0,
            confirmedMs: (key1Open + 17 * step1H) * 1000.0,
            entry: 128.472,
            confirmationClose: 127.0,
            stop: 132.326,
            target: 119.528,
            plannedRr: 2.3,
            ema20: 120,
            ema50: 122,
            range: nil
        )

        var settings = CloudV19Settings.default
        settings.planTimeframe = .h1
        settings.lock12HCloudDirection = false

        let snap = SpikeCloudV19Engine.compute(
            symbol: "TEST-USDT-SWAP",
            candles: h1Bars,
            period: .h1,
            backendWeeks: [weekPayload],
            backendCloudSignals: [fakeBackend12H],
            h1Candles: h1Bars,
            settings: settings,
            cutoffTime: nil
        )
        XCTAssertEqual(snap.plans.count, 1)
        let plan = try XCTUnwrap(snap.plans.first)
        XCTAssertEqual(plan.keyBarTime, key1Open, accuracy: 1e-3)
        XCTAssertEqual(plan.confirmedTime, key1Open + step1H, accuracy: 1e-3)
        XCTAssertEqual(plan.confirmClose ?? 0, 123.5, accuracy: 1e-6)
        XCTAssertFalse(plan.id.contains("fake-12h"))
    }

    func testCloudV19Lock12HCloudDirectionWith4HEarlyConfirm() throws {
        // Reproduces the ETH 2026-11-05 phenomenon:
        // Long 12H downtrend (12H EMA20 < EMA50), followed by a brief 4H rebound that flips 4H EMA20 > EMA50 green
        // while 12H cloud stays red. A 4H bar then wicks above upper 1.618 and closes back inside.
        // - lock12HCloudDirection = false (pure 4H): filtered out because 4H cloud flipped green!
        // - lock12HCloudDirection = true (12H cloud + 4H confirm): triggers early short at 4H close and uses 12H cloud exit & 12x12H box cap.
        let step4H: Double = 14_400.0
        let step12H: Double = 43_200.0
        let monBounds = SpikeCloudV19Engine.nyMondayBounds(for: 1_793_016_000)
        // Align key 4H bar to the FIRST 4H bar of a UTC 12H bucket after NY Tuesday readyTime (confirms 8h earlier than 12H close!)
        let bucket12 = ceil(monBounds.ready / step12H) * step12H
        let key4HOpen = bucket12 // 00:00 or 12:00 UTC; closes at +4H
        let totalWarmup4H = 60 * 3 // 60 full UTC 12H bars = 180 4H bars
        let start = key4HOpen - Double(totalWarmup4H) * step4H

        var h4Bars: [Candle] = []
        for i in 0..<totalWarmup4H {
            let t = start + Double(i) * step4H
            let px: Double
            if i < totalWarmup4H - 30 {
                // 50 12H bars (150 4H bars) of steady downtrend: 3200 -> 2200
                px = 3200.0 - Double(i) * (1000.0 / Double(totalWarmup4H - 30))
            } else {
                // Final 30 4H bars (10 12H bars): rebound 2200 -> 2420 (flips fast 4H EMA20 > EMA50 green,
                // while slow 12H EMA20 stays well below 12H EMA50 red)
                let k = i - (totalWarmup4H - 30)
                px = min(2420.0, 2200.0 + Double(k) * 12.0)
            }
            h4Bars.append(Candle(time: t, open: px - 2, high: px + 4, low: px - 4, close: px, volume: 100))
        }

        // NY Monday range: high=2400, low=2360 -> span=40 -> upper1618=2424.72, lower1618=2335.28
        let weekPayload = MondayLevelsPayload(
            symbol: "ETH-USDT-SWAP",
            timezone: "America/New_York",
            week: monBounds.key,
            startMs: monBounds.start * 1000.0,
            endMs: monBounds.ready * 1000.0,
            expiresMs: monBounds.expires * 1000.0,
            state: "ready",
            high: 2400.0,
            low: 2360.0,
            highMs: nil,
            lowMs: nil,
            upper: 2424.72,
            lower: 2335.28,
            displayPrevious: false,
            currentWeek: monBounds.key
        )

        // Key 4H bar at key4HOpen: wicks above upper1618 (2424.72) to 2455 and closes back inside at 2390!
        h4Bars.append(Candle(time: key4HOpen, open: 2418, high: 2455, low: 2385, close: 2390, volume: 200))
        // Follow-through drop on next 2 4H bars (stays well below 1.5% stop 2461.09 and well below 12H cloud cross)
        h4Bars.append(Candle(time: key4HOpen + step4H, open: 2390, high: 2395, low: 2300, close: 2310, volume: 220))
        h4Bars.append(Candle(time: key4HOpen + 2 * step4H, open: 2310, high: 2320, low: 2200, close: 2210, volume: 240))

        // 1. Pure 4H mode (lock12HCloudDirection = false) misses the short because 4H cloud flipped green during the rebound
        var pure4HSettings = CloudV19Settings.default
        pure4HSettings.planTimeframe = .h4
        pure4HSettings.lock12HCloudDirection = false
        let pureSnap = SpikeCloudV19Engine.compute(
            symbol: "ETH-USDT-SWAP",
            candles: h4Bars,
            period: .h4,
            backendWeeks: [weekPayload],
            backendCloudSignals: [],
            h4Candles: h4Bars,
            settings: pure4HSettings,
            cutoffTime: nil
        )
        XCTAssertTrue(pureSnap.plans.isEmpty, "Pure 4H cloud flipped green on rebound and must filter out the short")

        // 2. Locked 12H cloud + 4H early confirm (lock12HCloudDirection = true) catches the short at 4H close!
        var lockedSettings = CloudV19Settings.default
        lockedSettings.planTimeframe = .h4
        lockedSettings.lock12HCloudDirection = true
        let lockedSnap = SpikeCloudV19Engine.compute(
            symbol: "ETH-USDT-SWAP",
            candles: h4Bars,
            period: .h4,
            backendWeeks: [weekPayload],
            backendCloudSignals: [],
            h4Candles: h4Bars,
            settings: lockedSettings,
            cutoffTime: nil
        )
        XCTAssertEqual(lockedSnap.plans.count, 1)
        let plan = try XCTUnwrap(lockedSnap.plans.first)
        XCTAssertEqual(plan.side, -1)
        XCTAssertEqual(plan.keyBarTime, key4HOpen, accuracy: 1e-3)
        XCTAssertEqual(plan.confirmedTime, key4HOpen + step4H, accuracy: 1e-3)
        XCTAssertEqual(plan.confirmClose ?? 0, 2390.0, accuracy: 1e-6)
        XCTAssertFalse(plan.ended, "Short must remain open under 12H cloud exit semantics")
        XCTAssertGreaterThan(plan.peakR, 5.0, "Follow-through drop to 2200 should record >5R excursion")
    }

    @MainActor
    func testSignalListDismissAndRestorePersistence() {
        let store = WorkspaceStore()
        let savedHidden = store.hiddenSignalKeys
        defer {
            store.hiddenSignalKeys = savedHidden
            UserDefaults.standard.set(Array(savedHidden), forKey: "spike.desktop.hiddenSignals.v1")
        }
        store.hiddenSignalKeys = []
        store.onlyRecent24H = false
        store.sideFilter = .all
        store.signalSearch = ""

        let cloudA = CloudSignalItem(
            id: "unit-cloud-a", symbol: "PIPPIN-USDT-SWAP", side: 1, timeframe: "12H",
            signalOpenMs: 1_795_910_400_000, confirmedMs: 1_795_953_600_000,
            entry: 0.0155, confirmationClose: 0.01558, stop: 0.01503, target: 0.02032,
            plannedRr: 10.39, ema20: 0.016, ema50: 0.015, range: nil
        )
        let cloudB = CloudSignalItem(
            id: "unit-cloud-b", symbol: "PARTI-USDT-SWAP", side: -1, timeframe: "12H",
            signalOpenMs: 1_795_910_400_000, confirmedMs: 1_795_953_600_000,
            entry: 0.0413, confirmationClose: 0.0411, stop: 0.0425, target: 0.036,
            plannedRr: 3.75, ema20: 0.040, ema50: 0.041, range: nil
        )
        store.cloudSignals = [cloudA, cloudB]
        XCTAssertEqual(store.filteredCloudSignals.count, 2)

        store.dismissSignal(source: .cloud12H, id: cloudA.id, symbol: cloudA.symbol)
        XCTAssertEqual(store.filteredCloudSignals.map(\.id), [cloudB.id])
        XCTAssertEqual(store.hiddenSignalCount(for: .cloud12H), 1)
        XCTAssertEqual(store.hiddenSignalCount(for: .weekTouch), 0)

        store.restoreHiddenSignals(for: .cloud12H)
        XCTAssertEqual(store.filteredCloudSignals.count, 2)
        XCTAssertEqual(store.hiddenSignalCount(for: .cloud12H), 0)
    }

    @MainActor
    func testLivePaperOpenAlarmAggregationAndNoStartupSpam() throws {
        let ctrl = GlobalSpikeAlarmController()
        ctrl.soundEnabled = false
        let nowMs = Date().timeIntervalSince1970 * 1000.0

        func makePos(id: Int, sym: String, side: Int, fillMs: Double, taken: Int = 1, notional: Double = 500) -> PaperPositionItem {
            PaperPositionItem(
                id: id, symbol: sym, side: side, entry: 0.04137, target: 0.03898, backstop: 0.04964,
                bePrice: nil, beFromMs: nil, fillMs: fillMs, exitPrice: nil, exitMs: nil,
                stage: "open", taken: taken, notional: notional, pnl: nil, netBp: nil,
                score: 0.705, reason: nil, note: nil
            )
        }

        // 1. First seed with existing historical live position must NOT pop fullscreen alarm
        let seedTracks: [String: PaperTrackSnapshot] = [
            "live-wick6x3mid": PaperTrackSnapshot(
                rule: nil, equity: 1165, startEquity: 1000,
                open: [], closed: [makePos(id: 100, sym: "ROBO-USDT-SWAP", side: -1, fillMs: nowMs - 3_600_000)]
            ),
        ]
        ctrl.ingestPaperTracks(seedTracks, nowMs: nowMs)
        XCTAssertTrue(ctrl.liveOpenAlerts.isEmpty)
        XCTAssertFalse(ctrl.shouldPresentOverlay)

        // 2. New multi-track live open on PARTI arrives (2 funded live tracks + 1 unfunded skipped + 1 non-live track)
        let freshFill = nowMs - 15_000
        let updatedTracks: [String: PaperTrackSnapshot] = [
            "live-wick6x3mid": PaperTrackSnapshot(
                rule: nil, equity: 1165, startEquity: 1000,
                open: [makePos(id: 201, sym: "PARTI-USDT-SWAP", side: -1, fillMs: freshFill)],
                closed: [makePos(id: 100, sym: "ROBO-USDT-SWAP", side: -1, fillMs: nowMs - 3_600_000)]
            ),
            "live-allin3": PaperTrackSnapshot(
                rule: nil, equity: 1200, startEquity: 1000,
                open: [makePos(id: 202, sym: "PARTI-USDT-SWAP", side: -1, fillMs: freshFill + 2000)],
                closed: []
            ),
            "live-wick3x3far": PaperTrackSnapshot(
                rule: nil, equity: 1000, startEquity: 1000,
                open: [makePos(id: 203, sym: "PARTI-USDT-SWAP", side: -1, fillMs: freshFill, taken: 0, notional: 0)],
                closed: []
            ),
            "spike": PaperTrackSnapshot(
                rule: nil, equity: 1500, startEquity: 1000,
                open: [makePos(id: 204, sym: "DOGE-USDT-SWAP", side: 1, fillMs: freshFill)],
                closed: []
            ),
        ]
        ctrl.ingestPaperTracks(updatedTracks, nowMs: nowMs)
        XCTAssertEqual(ctrl.liveOpenAlerts.count, 1, "Same-symbol multi-track live opens should merge into one fullscreen alarm")
        XCTAssertTrue(ctrl.shouldPresentOverlay)
        let alert = try XCTUnwrap(ctrl.liveOpenAlerts.first)
        XCTAssertEqual(alert.symbol, "PARTI-USDT-SWAP")
        XCTAssertEqual(alert.side, -1)
        XCTAssertEqual(alert.trackCount, 2, "Only funded live-* tracks should be included")
        XCTAssertEqual(Set(alert.tracks.map(\.trackName)), Set(["live-allin3", "live-wick6x3mid"]))

        // 3. Minimize & acknowledge clears cleanly
        ctrl.minimize()
        XCTAssertFalse(ctrl.shouldPresentOverlay)
        XCTAssertTrue(ctrl.shouldShowMinimizedPill)
        ctrl.acknowledgeLiveOpen(id: alert.id)
        XCTAssertFalse(ctrl.hasAnyActiveAlert)
        XCTAssertFalse(ctrl.shouldShowMinimizedPill)
    }

    func testPaperSnapshotSortingAndCloudForwardProjectionAndPaperReplayDecoding() throws {
        // 1. PaperTrackSnapshot prioritizes `fundedClosed` over shadow-polluted `closed` and sorts newest-first
        let posOld = PaperPositionItem(
            id: 1, symbol: "MARA-USDT-SWAP", side: -1, entry: 7.4, target: 7.0,
            backstop: nil, bePrice: nil, beFromMs: nil, fillMs: 1_794_300_000_000,
            exitPrice: 7.38, exitMs: 1_794_326_460_000, stage: "closed",
            taken: 1, notional: 500, pnl: 3.47, netBp: 69, score: 0.59, reason: "target", note: nil
        )
        let posMid = PaperPositionItem(
            id: 2, symbol: "PDD-USDT-SWAP", side: -1, entry: 83.0, target: 81.0,
            backstop: nil, bePrice: nil, beFromMs: nil, fillMs: 1_795_090_000_000,
            exitPrice: 82.21, exitMs: 1_795_093_200_000, stage: "closed",
            taken: 1, notional: 500, pnl: 3.08, netBp: 61, score: 0.75, reason: "target", note: nil
        )
        let posNew = PaperPositionItem(
            id: 3, symbol: "PARTI-USDT-SWAP", side: -1, entry: 0.0413, target: 0.0365,
            backstop: nil, bePrice: nil, beFromMs: nil, fillMs: 1_795_880_000_000,
            exitPrice: 0.0389, exitMs: 1_795_881_180_000, stage: "closed",
            taken: 1, notional: 500, pnl: 27.69, netBp: 553, score: 0.70, reason: "target", note: nil
        )
        let shadow = PaperPositionItem(
            id: 4, symbol: "SHADOW-USDT-SWAP", side: 1, entry: 1.0, target: 1.1,
            backstop: nil, bePrice: nil, beFromMs: nil, fillMs: 1_795_900_000_000,
            exitPrice: 1.01, exitMs: 1_795_901_000_000, stage: "closed",
            taken: 0, notional: 0, pnl: 0, netBp: 0, score: 0.2, reason: "shadow", note: nil
        )
        let snap = PaperTrackSnapshot(
            rule: "live-wick6x3mid",
            equity: 1015.44,
            startEquity: 1000,
            open: [],
            closed: [shadow],
            fundedClosed: [posOld, posNew, posMid],
            stats: PaperTrackStats(takenClosed: 3, wins: 3, meanNetBp: 227)
        )
        XCTAssertEqual(snap.sortedFundedClosed.map(\.id), [3, 2, 1], "Funded closed trades must strictly sort newest exit first, never by score")

        // 2. CloudForwardPayload converts open + closed trades into live-cloud-v17 PaperTrackSnapshot
        let cloudJson = """
        {
          "account": {"start_equity": 1000.0, "equity": 1012.5, "realized_pnl": -10.0},
          "recent_trades": [
            {"symbol":"PIPPIN-USDT-SWAP","side":1,"status":"open","entry_ms":1795954127100,"entry_price":0.01563,"stop_price":0.01503,"initial_notional_usdt":159.82,"remaining_qty":10225.0,"realized_pnl":-0.08,"mark_price":0.01600},
            {"symbol":"KITE-USDT-SWAP","side":1,"status":"closed","entry_ms":1795651727934,"entry_price":0.1427,"stop_price":0.1284,"initial_notional_usdt":146.77,"remaining_qty":0.0,"realized_pnl":-14.79,"exit_ms":1796007600000,"exit_price":0.12845,"exit_reason":"stop"}
          ]
        }
        """.data(using: .utf8)!
        let cloudFwd = try JSONDecoder().decode(CloudForwardPayload.self, from: cloudJson)
        let cloudSnap = cloudFwd.asPaperTrackSnapshot()
        XCTAssertEqual(cloudSnap.sortedOpen.count, 1)
        XCTAssertEqual(cloudSnap.sortedOpen.first?.symbol, "PIPPIN-USDT-SWAP")
        XCTAssertEqual(cloudSnap.sortedFundedClosed.count, 1)
        XCTAssertEqual(cloudSnap.sortedFundedClosed.first?.symbol, "KITE-USDT-SWAP")

        // 3. BacktestTradeRow decodes forward paper origin/status & allows multi-period replay
        let rowJson = """
        {
          "id": 1000000026, "symbol": "PIPPINUSDT", "swap_symbol": "PIPPIN-USDT-SWAP",
          "side": 1, "entry_ms": 1795954127100, "exit_ms": 1796014800000,
          "pnl": 3.70, "return_pct": 2.31, "origin": "paper", "status": "open", "source": "OKX"
        }
        """.data(using: .utf8)!
        let row = try JSONDecoder().decode(BacktestTradeRow.self, from: rowJson)
        XCTAssertTrue(row.isPaper)
        XCTAssertTrue(row.isOpenPaper)
        XCTAssertEqual(row.swapSymbol, "PIPPIN-USDT-SWAP")
        XCTAssertTrue(StrategyTrackInfo.allowedReplayPeriods(for: "live-cloud-v17", isPaper: true).contains(.m15))
    }

    @MainActor
    func testWatchlistScreenerFilteringTrendlineSinkSignalDedupeAndAlertClear() async throws {
        let ud = UserDefaults.standard
        let keys = [
            "spike.desktop.watchlistFilter.v1",
            "spike.desktop.signalTimeWindows.v1",
            "spike.desktop.signalDedupe.v1",
            "spike.desktop.hideStocksInSignals.v1",
            "spike.desktop.clearedAlertBatchesMs.v1",
            "spike.desktop.dismissedAlertBatchIds.v1",
        ]
        let saved = Dictionary(uniqueKeysWithValues: keys.map { ($0, ud.object(forKey: $0)) })
        defer {
            for (k, v) in saved {
                if let v { ud.set(v, forKey: k) } else { ud.removeObject(forKey: k) }
            }
        }
        for k in keys { ud.removeObject(forKey: k) }

        let store = WorkspaceStore()
        let nowMs = Date().timeIntervalSince1970 * 1000.0
        let dayMs = 86_400_000.0

        store.watchlistSymbols = ["BTC-USDT-SWAP", "AAPL-USDT-SWAP", "XAU-USDT-SWAP", "SOL-USDT-SWAP", "ETH-USDT-SWAP"]
        store.removedWatchlistSymbols = []
        store.rawQuotesSnapshot = [
            "BTC-USDT-SWAP": 65_000,
            "AAPL-USDT-SWAP": 220,
            "XAU-USDT-SWAP": 3_600,
            "SOL-USDT-SWAP": 145,
            "ETH-USDT-SWAP": 1_800,
        ]
        store.okxTickers = [
            "BTC-USDT-SWAP": OkxSwapTickerInfo(symbol: "BTC-USDT-SWAP", last: 65_000, turnover24hUsdt: 1e9, change24hPct: 2.0),
            "AAPL-USDT-SWAP": OkxSwapTickerInfo(symbol: "AAPL-USDT-SWAP", last: 220, turnover24hUsdt: 5e8, change24hPct: -0.5),
            "XAU-USDT-SWAP": OkxSwapTickerInfo(symbol: "XAU-USDT-SWAP", last: 3_600, turnover24hUsdt: 4e8, change24hPct: 0.2),
            "SOL-USDT-SWAP": OkxSwapTickerInfo(symbol: "SOL-USDT-SWAP", last: 145, turnover24hUsdt: 3e8, change24hPct: 4.5),
            "ETH-USDT-SWAP": OkxSwapTickerInfo(symbol: "ETH-USDT-SWAP", last: 1_800, turnover24hUsdt: 8e8, change24hPct: -1.2),
        ]

        // Horizontal trendlines at y=60000 for BTC (price 65000 -> ABOVE +8.33%) and y=150 for SOL (price 145 -> BELOW -3.33%)
        let screenerJSON = """
        {
          "schema": "watchlist_screener.v1",
          "now_ms": \(nowMs),
          "days": 3,
          "items": {
            "BTC-USDT-SWAP": {
              "cat": "1", "rule": "normal", "c12": 1, "c4": -1, "c1": 1,
              "tl": {"a_ms": \(nowMs - 10 * dayMs), "a_price": 60000, "b_ms": \(nowMs - dayMs), "b_price": 60000, "broken": true},
              "mr": [{"s": "l", "t": \(nowMs - 1.5 * dayMs), "r1": -1, "r4": 1, "r12": 1}]
            },
            "AAPL-USDT-SWAP": {
              "cat": "3", "rule": "normal", "c12": 1, "c4": 1, "c1": 1
            },
            "XAU-USDT-SWAP": {
              "cat": "4", "rule": "normal", "c12": -1, "c4": -1, "c1": -1
            },
            "SOL-USDT-SWAP": {
              "cat": "1", "rule": "normal", "c12": -1, "c4": 1, "c1": 1,
              "tl": {"a_ms": \(nowMs - 10 * dayMs), "a_price": 150, "b_ms": \(nowMs - dayMs), "b_price": 150, "broken": false},
              "mr": [{"s": "u", "t": \(nowMs - 0.5 * dayMs), "r1": 1, "r4": -1, "r12": -1}]
            },
            "ETH-USDT-SWAP": {
              "cat": "1", "rule": "normal", "c12": 1, "c4": 1, "c1": -1
            }
          }
        }
        """.data(using: .utf8)!
        let decodedScreener = try JSONDecoder().decode(WatchlistScreenerPayload.self, from: screenerJSON)
        store.screenerItems = decodedScreener.items

        // 1. Hide US stocks keeps crypto + commodities (XAU), drops AAPL
        store.watchlistFilter.marketScope = .hideStocks
        XCTAssertFalse(store.filteredWatchlist.contains("AAPL-USDT-SWAP"))
        XCTAssertTrue(store.filteredWatchlist.contains("XAU-USDT-SWAP"))
        XCTAssertTrue(store.filteredWatchlist.contains("BTC-USDT-SWAP"))

        // Crypto-only also excludes XAU
        store.watchlistFilter.marketScope = .cryptoOnly
        XCTAssertFalse(store.filteredWatchlist.contains("XAU-USDT-SWAP"))
        store.watchlistFilter.reset()

        // 2. Cloud 12H bull vs 4H bull vs 1H bear
        store.watchlistFilter.cloudTimeframe = .h12
        store.watchlistFilter.cloudDirection = .bull
        XCTAssertEqual(Set(store.filteredWatchlist), Set(["BTC-USDT-SWAP", "AAPL-USDT-SWAP", "ETH-USDT-SWAP"]))
        store.watchlistFilter.cloudTimeframe = .h4
        store.watchlistFilter.cloudDirection = .bull
        XCTAssertEqual(Set(store.filteredWatchlist), Set(["AAPL-USDT-SWAP", "SOL-USDT-SWAP", "ETH-USDT-SWAP"]))
        store.watchlistFilter.reset()

        // 3. Trendline above/below + sink symbols without trendline to bottom
        store.watchlistFilter.trendlinePosition = .above
        XCTAssertEqual(store.filteredWatchlist, ["BTC-USDT-SWAP"])
        store.watchlistFilter.trendlinePosition = .below
        XCTAssertEqual(store.filteredWatchlist, ["SOL-USDT-SWAP"])
        store.watchlistFilter.trendlinePosition = .any
        store.watchlistFilter.sinkNoTrendline = true
        let sunk = store.filteredWatchlist
        XCTAssertEqual(Set(sunk.prefix(2)), Set(["BTC-USDT-SWAP", "SOL-USDT-SWAP"]), "Symbols with live trendlines must sort ahead of symbols without trendlines")
        store.watchlistFilter.reset()

        // 4. Recent 1-3d Monday 1.618 reclaim (default 12H, supports 4H / 1H)
        store.watchlistFilter.mondayReclaim = .reclaimed
        store.watchlistFilter.mondayReclaimDays = 3
        store.watchlistFilter.mondayReclaimTf = .h12
        XCTAssertEqual(store.filteredWatchlist, ["BTC-USDT-SWAP"])
        store.watchlistFilter.mondayReclaimDays = 1
        XCTAssertTrue(store.filteredWatchlist.isEmpty, "1.5d old BTC reclaim must not match 1D window")
        store.watchlistFilter.mondayReclaimTf = .h1
        XCTAssertEqual(store.filteredWatchlist, ["SOL-USDT-SWAP"])
        store.watchlistFilter.reset()

        // 5. Rolling 5-day cap on Monday touches + same-symbol dedupe on trendlines
        store.setTimeWindow(.all, for: .weekTouch)
        XCTAssertEqual(store.timeWindow(for: .weekTouch), .d5, "Monday touches must cap rolling window at 5 days")
        let wkRecent = try JSONDecoder().decode(TouchReclaimItem.self, from: """
        {"event_id":"2026-11-23|BTC-USDT-SWAP|lower","symbol":"BTC-USDT-SWAP","side":"lower","level":60000,"price":59900,"candle_ms":\(nowMs - 2 * dayMs)}
        """.data(using: .utf8)!)
        let wkExpired = try JSONDecoder().decode(TouchReclaimItem.self, from: """
        {"event_id":"2026-11-16|ETH-USDT-SWAP|upper","symbol":"ETH-USDT-SWAP","side":"upper","level":2000,"price":2010,"candle_ms":\(nowMs - 6 * dayMs)}
        """.data(using: .utf8)!)
        store.weekTouches = [wkRecent, wkExpired]
        XCTAssertEqual(store.filteredWeekTouches.map(\.symbol), ["BTC-USDT-SWAP"])

        let tl1 = try JSONDecoder().decode(TrendlineBreakItem.self, from: """
        {"event_id":"e1","symbol":"BONK-USDT-SWAP","kind":"touch","timeframe":"5m","confirmed_ms":\(nowMs - 7200_000),"candle_ms":\(nowMs - 7500_000),"level":0.01,"close":0.009,"a_ms":\(nowMs - dayMs),"a_price":0.02,"b_ms":\(nowMs - 43200_000),"b_price":0.015}
        """.data(using: .utf8)!)
        let tl2 = try JSONDecoder().decode(TrendlineBreakItem.self, from: """
        {"event_id":"e2","symbol":"BONK-USDT-SWAP","kind":"break","timeframe":"1H","confirmed_ms":\(nowMs - 3600_000),"candle_ms":\(nowMs - 7200_000),"level":0.01,"close":0.011,"a_ms":\(nowMs - dayMs),"a_price":0.02,"b_ms":\(nowMs - 43200_000),"b_price":0.015}
        """.data(using: .utf8)!)
        store.trendlineBreaks = [tl1, tl2]
        let deduped = store.computeFilteredTrendlines()
        XCTAssertEqual(deduped.items.map(\.eventId), ["e2"], "Default trendline dedupe keeps only newest event per coin")
        XCTAssertEqual(deduped.counts["e2"], 2)

        // 6. Local alert history clear empties logs & hides stale resonance batches
        store.connectionStatus = .offline("test")
        store.localAlertTriggerLogs = [
            AlertTriggerLogItem(id: "l1", category: "fanshen", ruleId: "fanshen_markers", ruleTitle: "勾叉", symbol: "BTC-USDT-SWAP", timeframe: "1H", direction: "long", summary: "old", price: 60000, level: 59000, eventMs: nowMs - 30 * 3_600_000),
            AlertTriggerLogItem(id: "l2", category: "order_v3", ruleId: "order_signal_v3", ruleTitle: "V3", symbol: "ETH-USDT-SWAP", timeframe: "15m", direction: "short", summary: "new", price: 1800, level: 1810, eventMs: nowMs - 2 * 3_600_000),
        ]
        store.alertTriggerLogs = store.localAlertTriggerLogs
        await store.clearAlertTriggerHistory(category: "all", keepHours: 24)
        XCTAssertEqual(store.alertTriggerLogs.map(\.id), ["l2"])
        await store.clearAlertTriggerHistory(category: "all")
        XCTAssertTrue(store.alertTriggerLogs.isEmpty)
    }

    @MainActor
    func testCandleRepositoryGapDetectionAndDiskCacheHealing() throws {
        let t0: Double = 1_795_500_000 // arbitrary aligned timestamp
        let step = CandlePeriod.m15.seconds
        func makeRun(start: Double, count: Int, basePrice: Double = 70.0) -> [Candle] {
            (0..<count).map { i in
                let p = basePrice + Double(i) * 0.05
                return Candle(time: start + Double(i) * step, open: p, high: p + 0.5, low: p - 0.5, close: p + 0.1, volume: 100)
            }
        }

        // 1. Reproduce exact SOL 15m 272-bar (3-day) gap between stale prefix and recent 300 bars
        let stalePrefix = makeRun(start: t0, count: 40, basePrice: 72.0)
        let recentStart = stalePrefix.last!.time + Double(273) * step // 272 missing bars in between
        let recentTail = makeRun(start: recentStart, count: 60, basePrice: 70.5)
        let gapped = stalePrefix + recentTail

        let gaps = CandleRepository.internalGaps(in: gapped, period: .m15)
        XCTAssertEqual(gaps.count, 1)
        XCTAssertEqual(gaps[0].leftTime, stalePrefix.last!.time)
        XCTAssertEqual(gaps[0].rightTime, recentTail.first!.time)
        XCTAssertEqual(gaps[0].missingBars, 272)

        // Contiguous series reports zero gaps
        XCTAssertTrue(CandleRepository.internalGaps(in: recentTail, period: .m15).isEmpty)

        // 2. trailingContiguousSlice strips stale pre-gap bars cleanly
        let tailOnly = CandleRepository.trailingContiguousSlice(from: gapped, period: .m15)
        XCTAssertEqual(tailOnly.count, recentTail.count)
        XCTAssertEqual(tailOnly.first?.time, recentTail.first?.time)
        XCTAssertTrue(CandleRepository.internalGaps(in: tailOnly, period: .m15).isEmpty)

        // 3. mergeFreshSnapshot drops disconnected stale cache instead of stitching a hole
        let (mergedDropped, didDrop) = CandleRepository.mergeFreshSnapshot(
            existing: stalePrefix,
            incoming: recentTail,
            period: .m15
        )
        XCTAssertTrue(didDrop)
        XCTAssertEqual(mergedDropped.count, recentTail.count)
        XCTAssertTrue(CandleRepository.internalGaps(in: mergedDropped, period: .m15).isEmpty)

        // Overlapping/contiguous snapshot preserves full history and updates overlapping tail
        let overlapStart = stalePrefix[30].time
        let overlapIncoming = makeRun(start: overlapStart, count: 35, basePrice: 80.0)
        let (mergedJoined, didDropOverlap) = CandleRepository.mergeFreshSnapshot(
            existing: stalePrefix,
            incoming: overlapIncoming,
            period: .m15
        )
        XCTAssertFalse(didDropOverlap)
        XCTAssertEqual(mergedJoined.count, 65) // 30 old + 35 overlapping/new
        XCTAssertTrue(CandleRepository.internalGaps(in: mergedJoined, period: .m15).isEmpty)
        XCTAssertEqual(mergedJoined[30].open, 80.0, accuracy: 1e-6, "Incoming snapshot must overwrite overlapping bars")

        // 4. End-to-end disk cache self-healing & anti-poisoning on an isolated temp directory
        let tmpDir = FileManager.default.temporaryDirectory
            .appendingPathComponent("spike-candle-cache-test-\(UUID().uuidString)", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: tmpDir) }
        try FileManager.default.createDirectory(at: tmpDir, withIntermediateDirectories: true)

        let repo = CandleRepository(cacheDir: tmpDir)
        let legacyFile = tmpDir.appendingPathComponent("SOL-USDT-SWAP_15m.json")
        let poisonedData = try JSONEncoder().encode(gapped)
        try poisonedData.write(to: legacyFile, options: .atomic)

        // Reading poisoned legacy cache returns contiguous tail AND heals file on disk
        let healed = repo.readDiskCache(symbol: "SOL-USDT-SWAP", period: .m15)
        XCTAssertEqual(healed?.count, recentTail.count)
        XCTAssertTrue(CandleRepository.internalGaps(in: healed ?? [], period: .m15).isEmpty)

        let rewrittenData = try Data(contentsOf: legacyFile)
        let rewrittenRows = try JSONDecoder().decode([Candle].self, from: rewrittenData)
        XCTAssertEqual(rewrittenRows.count, recentTail.count, "Legacy poisoned disk cache must be healed in place")

        // writeDiskCache never persists an array with internal gaps
        repo.writeDiskCache(gapped, symbol: "BTC-USDT-SWAP", period: .m15)
        let btcRead = repo.readDiskCache(symbol: "BTC-USDT-SWAP", period: .m15)
        XCTAssertEqual(btcRead?.count, recentTail.count)
        XCTAssertTrue(CandleRepository.internalGaps(in: btcRead ?? [], period: .m15).isEmpty)
    }

    func testCloudV19MondayBoundsToggleAndBackwardCompatibleDecoding() throws {
        // Legacy JSON missing `showMondayBounds` and `markerBoundary` must default cleanly
        let legacyJson = Data(#"{"mondayLineWidth":1.5}"#.utf8)
        let decodedLegacy = try JSONDecoder().decode(CloudV19Settings.self, from: legacyJson)
        XCTAssertTrue(decodedLegacy.showMondayBounds)
        XCTAssertEqual(decodedLegacy.markerBoundary, .mondayBounds)
        XCTAssertEqual(decodedLegacy.mondayLineWidth, 1.5, accuracy: 1e-6)

        // Round-trip false & fib1618 persists cleanly
        var custom = CloudV19Settings.default
        custom.showMondayBounds = false
        custom.markerBoundary = .fib1618
        let encoded = try JSONEncoder().encode(custom)
        let decoded = try JSONDecoder().decode(CloudV19Settings.self, from: encoded)
        XCTAssertFalse(decoded.showMondayBounds)
        XCTAssertEqual(decoded.markerBoundary, .fib1618)
        XCTAssertNotEqual(CloudV19Settings.default.fingerprint, decoded.fingerprint)

        // LevelProjection.mondayLines hides hi/lo while keeping u1618/l1618 when showBounds == false
        let wk = MondayLevelsPayload(
            symbol: "ETH-USDT-SWAP",
            timezone: "America/New_York",
            week: "2026-11-30",
            startMs: 1_795_996_800_000,
            endMs: 1_796_083_200_000,
            expiresMs: 1_796_601_600_000,
            state: "ready",
            high: 3500,
            low: 3300,
            highMs: 1_796_040_000_000,
            lowMs: 1_796_010_000_000,
            upper: 3623.6,
            lower: 3176.4,
            displayPrevious: false,
            currentWeek: "2026-11-30"
        )
        let pal = TerminalPalette.resolve(.tvClassic, systemScheme: .dark)
        let withBounds = LevelProjection.mondayLines(payload: wk, historicalWeeks: [], showInternal: false, palette: pal, showBounds: true)
        let fibOnly = LevelProjection.mondayLines(payload: wk, historicalWeeks: [], showInternal: false, palette: pal, showBounds: false)

        XCTAssertEqual(Set(withBounds.map(\.id)), ["wk-2026-11-30-u1618", "wk-2026-11-30-hi", "wk-2026-11-30-lo", "wk-2026-11-30-l1618"])
        XCTAssertEqual(Set(fibOnly.map(\.id)), ["wk-2026-11-30-u1618", "wk-2026-11-30-l1618"])

        // Verify Fanshen marker boundary gating: a bar below Monday low (3300) but above lower 1.618 (3176.4)
        // triggers a green checkmark in default `.mondayBounds` mode, and is filtered out in `.fib1618` mode.
        // NY Monday 2026-11-30 ends at 1_796_083_200 (Tue 2026-12-01 00:00 NY = 05:00 UTC).
        let baseT: Double = 1_796_083_200
        let closes: [Double] = [3400, 3390, 3380, 3360, 3340, 3310, 3280, 3260, 3255, 3250, 3248, 3252, 3262, 3275]
        let bars: [Candle] = closes.enumerated().map { idx, c in
            Candle(time: baseT + Double(idx) * 3600, open: c + 5, high: c + 12, low: c - 8, close: c, volume: 100)
        }
        var monSettings = CloudV19Settings.default
        monSettings.markerBoundary = .mondayBounds
        var fibSettings = CloudV19Settings.default
        fibSettings.markerBoundary = .fib1618

        let snapMon = SpikeCloudV19Engine.compute(
            symbol: "ETH-USDT-SWAP", candles: bars, period: .h1,
            backendWeeks: [wk], backendCloudSignals: [],
            settings: monSettings, cutoffTime: nil
        )
        let snapFib = SpikeCloudV19Engine.compute(
            symbol: "ETH-USDT-SWAP", candles: bars, period: .h1,
            backendWeeks: [wk], backendCloudSignals: [],
            settings: fibSettings, cutoffTime: nil
        )
        XCTAssertTrue(snapMon.markers.contains(where: { $0.bullish }), "Default mondayBounds mode must emit bullish checkmark below Monday low")
        XCTAssertTrue(snapFib.markers.isEmpty, "fib1618 mode must suppress checkmarks that stay above lower 1.618")
    }

    func testPlaybookModelEngineHistoricalAndLiveCausalStages() {
        // Build a synthetic completed NY week (Mon [59400, 64600], Mid 62000) showing clean M1-C sweep -> MSB -> retest -> Mid
        let monStart: Double = 1_795_406_400 // arbitrary aligned Monday
        let ready: Double = monStart + 24 * 3600
        let expires: Double = monStart + 168 * 3600
        let histWk = V19WeekRange(
            weekKey: "2026-11-23", startTime: monStart, readyTime: ready,
            expiresTime: expires, high: 64600, low: 59400
        )

        var bars: [Candle] = []
        // 24h Monday range
        for h in 0..<24 {
            let p = 60500.0 + Double(h % 4) * 800.0
            bars.append(Candle(time: monStart + Double(h) * 3600, open: p, high: h == 12 ? 64600 : p + 400, low: h == 2 ? 59400 : p - 400, close: p + 100, volume: 100))
        }
        // Tue-Sun: drop below MonL to 57200 -> reclaim -> break origin 60600 -> retest 59800 -> hit Mid 62200
        let path: [(Double, Double, Double)] = [
            (60200, 60600, 59800), (60100, 60500, 59600), (59600, 59800, 58800),
            (58800, 59000, 57800), (57800, 58300, 57200), (58100, 59200, 58000),
            (59200, 59900, 59000), (59800, 60400, 59600), (60300, 61400, 60200),
            (61100, 61300, 60400), (60500, 60800, 59800), (60200, 61200, 60100),
            (61100, 62200, 61000), (61800, 62000, 61200), (61400, 61600, 60900),
        ]
        for h in 0..<144 {
            let (c, hi, lo) = h < path.count ? path[h] : (60800.0, 61000.0, 60600.0)
            bars.append(Candle(time: ready + Double(h) * 3600, open: c, high: hi, low: lo, close: c, volume: 100))
        }
        // Add a live week right after so histWk is completed and liveWk is in progress
        let liveStart = expires
        let liveReady = liveStart + 24 * 3600
        let liveExpires = liveStart + 168 * 3600
        let liveWk = V19WeekRange(
            weekKey: "2026-11-30", startTime: liveStart, readyTime: liveReady,
            expiresTime: liveExpires, high: 60600, low: 57800
        )
        for h in 0..<24 {
            bars.append(Candle(time: liveStart + Double(h) * 3600, open: 59200, high: h == 10 ? 60600 : 59800, low: h == 2 ? 57800 : 58600, close: 59500, volume: 100))
        }
        // Live Stage 1: just swept MonH to 61500, has NOT broken origin low 60000 yet -> must be .watching!
        bars.append(Candle(time: liveReady + 0 * 3600, open: 60100, high: 60500, low: 60000, close: 60400, volume: 100))
        bars.append(Candle(time: liveReady + 1 * 3600, open: 60400, high: 61500, low: 60350, close: 61200, volume: 100))

        let snapWatch = PlaybookModelEngine.compute(
            symbol: "BTC-USDT-SWAP", h1Candles: bars, weeks: [histWk, liveWk], isLastH1BarLive: false
        )
        let histAnn = snapWatch.annotations.first(where: { $0.weekKey == "2026-11-23" })
        XCTAssertNotNil(histAnn)
        XCTAssertEqual(histAnn?.kind, .m1c)
        XCTAssertTrue(histAnn?.isDemandZone == true)
        XCTAssertTrue(histAnn?.showMidLine == true)

        XCTAssertEqual(snapWatch.liveRadar?.kind, .m1d)
        XCTAssertEqual(snapWatch.liveRadar?.stage, .watching)
        XCTAssertNotNil(snapWatch.liveRadar?.warningNote)

        // Live Stage 2: next closed 1H bar breaks below origin low 60000 -> upgrades causally to .msbConfirmed!
        bars.append(Candle(time: liveReady + 2 * 3600, open: 61200, high: 61250, low: 59500, close: 59700, volume: 100))
        let snapMsb = PlaybookModelEngine.compute(
            symbol: "BTC-USDT-SWAP", h1Candles: bars, weeks: [histWk, liveWk], isLastH1BarLive: false
        )
        XCTAssertEqual(snapMsb.liveRadar?.kind, .m1d)
        XCTAssertEqual(snapMsb.liveRadar?.stage, .msbConfirmed)

        // Live Stage 3: retest into Supply & drop below MonL -> .active!
        bars.append(Candle(time: liveReady + 3 * 3600, open: 59700, high: 60700, low: 59600, close: 60100, volume: 100))
        bars.append(Candle(time: liveReady + 4 * 3600, open: 60100, high: 60150, low: 55800, close: 56000, volume: 100))
        let snapActive = PlaybookModelEngine.compute(
            symbol: "BTC-USDT-SWAP", h1Candles: bars, weeks: [histWk, liveWk], isLastH1BarLive: false
        )
        XCTAssertEqual(snapActive.liveRadar?.kind, .m1d)
        XCTAssertEqual(snapActive.liveRadar?.stage, .active)
        XCTAssertNotNil(snapActive.liveRadar?.warningNote, "Below -1.618 cascade must show anti-knife-catching warning")
    }

    func testPlaybookModelEnginePhase2M2M4AndFreshMSBAlert() {
        let monStart: Double = 1_795_406_400
        let ready: Double = monStart + 24 * 3600
        let expires: Double = monStart + 168 * 3600

        // --- 1) M2-A (4H Resistance Trendline Break -> Retest -> Micro-MSB) + Edge-Trigger Dedup + M2-D Trap ---
        let wkM2 = V19WeekRange(
            weekKey: "2026-11-30", startTime: monStart, readyTime: ready,
            expiresTime: expires, high: 118, low: 95
        )
        // Downward 4H resistance trendline: 112 at monStart-24h -> 104 at ready+8h (~104.5 around ready+2h)
        let tlRes = V19TrendlineRec(
            seq: 1,
            startTime: monStart - 24 * 3600,
            aTime: monStart - 24 * 3600, aPrice: 112.0,
            bTime: ready + 8 * 3600, bPrice: 104.0,
            bornTime: monStart + 12 * 3600,
            endTime: expires,
            isLive: true,
            isSupport: false
        )

        var m2Bars: [Candle] = []
        // Pre-Monday warmup + Monday range (staying below trendline and inside [95, 118])
        for h in -20..<24 {
            let t = monStart + Double(h) * 3600
            let c = 102.0
            m2Bars.append(Candle(time: t, open: c, high: h == 4 ? 115.0 : 103.5, low: h == 10 ? 96.0 : 100.5, close: c, volume: 100))
        }
        // Tue h=0: still below trendline (~105.1)
        m2Bars.append(Candle(time: ready + 0 * 3600, open: 102.0, high: 104.2, low: 101.5, close: 103.8, volume: 100))
        // Tue h=1: first 1H close ABOVE trendline (~105.0) -> postHigh = 107.2, must be .m2a .watching (no chasing!)
        m2Bars.append(Candle(time: ready + 1 * 3600, open: 103.8, high: 107.2, low: 103.6, close: 106.4, volume: 120))
        let snapM2Watch = PlaybookModelEngine.compute(
            symbol: "SOL-USDT-SWAP", h1Candles: m2Bars, weeks: [wkM2], trendlines: [tlRes], isLastH1BarLive: false
        )
        XCTAssertEqual(snapM2Watch.liveRadar?.kind, .m2a)
        XCTAssertEqual(snapM2Watch.liveRadar?.stage, .watching)
        XCTAssertNil(
            PlaybookModelEngine.evaluateFreshMSBClosedBar(symbol: "SOL-USDT-SWAP", h1ClosedBars: m2Bars, weeks: [wkM2], trendlines: [tlRes]),
            "First breakout bar before retest & Micro-MSB must NOT fire MSB desktop alert"
        )

        // Branch check: M2-D Fakeout (closes back below trendline & breakout bar low 103.6)
        var m2FakeBars = m2Bars
        m2FakeBars.append(Candle(time: ready + 2 * 3600, open: 106.4, high: 106.8, low: 101.5, close: 102.0, volume: 150))
        let snapM2Trap = PlaybookModelEngine.compute(
            symbol: "SOL-USDT-SWAP", h1Candles: m2FakeBars, weeks: [wkM2], trendlines: [tlRes], isLastH1BarLive: false
        )
        XCTAssertEqual(snapM2Trap.liveRadar?.kind, .m2d)
        XCTAssertEqual(snapM2Trap.liveRadar?.stage, .trap)
        XCTAssertNil(
            PlaybookModelEngine.evaluateFreshMSBClosedBar(symbol: "SOL-USDT-SWAP", h1ClosedBars: m2FakeBars, weeks: [wkM2], trendlines: [tlRes]),
            "M2-D trap must NOT fire a bullish MSB alert"
        )

        // Continue valid M2-A: Tue h=2 retests near trendline (~104.8) and holds above it -> still .watching (waiting Micro-MSB)
        m2Bars.append(Candle(time: ready + 2 * 3600, open: 106.4, high: 106.5, low: 104.9, close: 105.6, volume: 110))
        let snapM2Retest = PlaybookModelEngine.compute(
            symbol: "SOL-USDT-SWAP", h1Candles: m2Bars, weeks: [wkM2], trendlines: [tlRes], isLastH1BarLive: false
        )
        XCTAssertEqual(snapM2Retest.liveRadar?.kind, .m2a)
        XCTAssertEqual(snapM2Retest.liveRadar?.stage, .watching)
        XCTAssertNil(
            PlaybookModelEngine.evaluateFreshMSBClosedBar(symbol: "SOL-USDT-SWAP", h1ClosedBars: m2Bars, weeks: [wkM2], trendlines: [tlRes])
        )

        // Tue h=3: breaks above postHigh (107.2) -> upgrades to .active AND fires fresh MSB alert ONCE!
        m2Bars.append(Candle(time: ready + 3 * 3600, open: 105.6, high: 109.5, low: 105.4, close: 108.8, volume: 200))
        let snapM2Active = PlaybookModelEngine.compute(
            symbol: "SOL-USDT-SWAP", h1Candles: m2Bars, weeks: [wkM2], trendlines: [tlRes], isLastH1BarLive: false
        )
        XCTAssertEqual(snapM2Active.liveRadar?.kind, .m2a)
        XCTAssertEqual(snapM2Active.liveRadar?.stage, .active)
        let freshHit = PlaybookModelEngine.evaluateFreshMSBClosedBar(
            symbol: "SOL-USDT-SWAP", h1ClosedBars: m2Bars, weeks: [wkM2], trendlines: [tlRes]
        )
        XCTAssertNotNil(freshHit)
        XCTAssertEqual(freshHit?.kind, .m2a)
        XCTAssertEqual(freshHit?.isLong, true)

        // Tue h=4: continuation bar while already active -> must NOT fire again!
        m2Bars.append(Candle(time: ready + 4 * 3600, open: 108.8, high: 111.0, low: 108.2, close: 110.5, volume: 180))
        XCTAssertNil(
            PlaybookModelEngine.evaluateFreshMSBClosedBar(symbol: "SOL-USDT-SWAP", h1ClosedBars: m2Bars, weeks: [wkM2], trendlines: [tlRes]),
            "Already-active M2-A must NOT re-trigger on subsequent bars"
        )

        // --- 2) M4-A Panic Flush + SMT Higher Low vs BTC (ETH holds HL while BTC makes LL) ---
        let wkEth = V19WeekRange(
            weekKey: "2026-11-30", startTime: monStart, readyTime: ready,
            expiresTime: expires, high: 3300, low: 3050
        )
        var ethBars: [Candle] = []
        var btcBars: [Candle] = []
        for h in -24..<24 {
            let t = monStart + Double(h) * 3600
            ethBars.append(Candle(time: t, open: 3180, high: 3250, low: 3100, close: 3180, volume: 100))
            btcBars.append(Candle(time: t, open: 90000, high: 91000, low: 89000, close: 90000, volume: 100))
        }
        // Tue panic flush (>8% drop below MonL 3050)
        let ethFlushSeq: [(Double, Double, Double)] = [
            (3100, 3160, 3060), // h0
            (2960, 3100, 2940), // h1
            (2880, 2970, 2850), // h2: flush low = 2850 (>12% below 3250)
            (2940, 2960, 2870), // h3: bounce peak = 2960 (>2850*1.018=2901.3)
            (2910, 2945, 2900), // h4: pullback
            (2915, 2930, 2890), // h5: ETH Higher Low = 2890 (> 2850) while BTC makes Lower Low!
        ]
        let btcFlushSeq: [(Double, Double, Double)] = [
            (89000, 90000, 88200),
            (85500, 89000, 85000),
            (83200, 85600, 82500), // h2: BTC flush low = 82500
            (84500, 85000, 83000), // h3: bounce
            (83600, 84600, 83200), // h4
            (82200, 83600, 81600), // h5: BTC Lower Low = 81600 (< 82500) -> Bullish SMT!
        ]
        for h in 0..<ethFlushSeq.count {
            let t = ready + Double(h) * 3600
            let e = ethFlushSeq[h]
            let b = btcFlushSeq[h]
            ethBars.append(Candle(time: t, open: e.0, high: e.1, low: e.2, close: e.0, volume: 200))
            btcBars.append(Candle(time: t, open: b.0, high: b.1, low: b.2, close: b.0, volume: 200))
        }
        let snapSmtWatch = PlaybookModelEngine.compute(
            symbol: "ETH-USDT-SWAP", h1Candles: ethBars, weeks: [wkEth], btcH1Candles: btcBars, isLastH1BarLive: false
        )
        XCTAssertEqual(snapSmtWatch.liveRadar?.kind, .m4a)
        XCTAssertEqual(snapSmtWatch.liveRadar?.stage, .watching)
        XCTAssertTrue(snapSmtWatch.liveRadar?.badgeText.contains("SMT") == true)

        // h6: ETH closes above bounce peak 2960 -> M4-A SMT active + fresh MSB alert fires!
        ethBars.append(Candle(time: ready + 6 * 3600, open: 2915, high: 3010, low: 2910, close: 2995, volume: 300))
        btcBars.append(Candle(time: ready + 6 * 3600, open: 82200, high: 83000, low: 81800, close: 82600, volume: 220))
        let snapSmtActive = PlaybookModelEngine.compute(
            symbol: "ETH-USDT-SWAP", h1Candles: ethBars, weeks: [wkEth], btcH1Candles: btcBars, isLastH1BarLive: false
        )
        XCTAssertEqual(snapSmtActive.liveRadar?.kind, .m4a)
        XCTAssertEqual(snapSmtActive.liveRadar?.stage, .active)
        XCTAssertTrue(snapSmtActive.liveRadar?.badgeText.contains("SMT") == true)
        let smtHit = PlaybookModelEngine.evaluateFreshMSBClosedBar(
            symbol: "ETH-USDT-SWAP", h1ClosedBars: ethBars, weeks: [wkEth], btcH1ClosedBars: btcBars
        )
        XCTAssertEqual(smtHit?.kind, .m4a)
        XCTAssertEqual(smtHit?.isLong, true)

        // --- 3) M4-B Leader First to Reclaim 1H Cloud while BTC remains under Red Cloud ---
        let wkSol = V19WeekRange(
            weekKey: "2026-11-30", startTime: monStart, readyTime: ready,
            expiresTime: expires, high: 220, low: 200
        )
        var solBars: [Candle] = []
        var btcBearBars: [Candle] = []
        for h in -30..<24 {
            let t = monStart + Double(h) * 3600
            // Gradual downtrend so EMA20 < EMA50 (red cloud) on both before reclaim
            let sP = 218.0 - Double(h + 30) * 0.25
            let bP = 92000.0 - Double(h + 30) * 80.0
            solBars.append(Candle(time: t, open: sP, high: sP + 1.5, low: sP - 1.5, close: sP, volume: 100))
            btcBearBars.append(Candle(time: t, open: bP, high: bP + 300, low: bP - 300, close: bP, volume: 100))
        }
        // Tue panic flush on both, then SOL V-reclaims above 1H EMA20/50 while BTC stays deep under red cloud
        let solSeq: [(Double, Double, Double)] = [
            (196, 202, 195), // h0
            (184, 196, 182), // h1: flush low = 182 (< MonL 200, >11% drop)
            (183, 184.5, 182.2), // h2: tight base (< 1.8% bounce from 182 so NOT M4-A)
            (183.5, 184.8, 182.4), // h3: tight base
            (215, 217, 183.5), // h4: explosive V-reclaim straight above 1H EMA20 & EMA50!
        ]
        let btcBearSeq: [(Double, Double, Double)] = [
            (86000, 87500, 85500),
            (82000, 86000, 81500),
            (82200, 83000, 81600),
            (81900, 82600, 81400),
            (82100, 82800, 81700), // still deep below BTC red cloud (~86k-88k)
        ]
        for h in 0..<solSeq.count {
            let t = ready + Double(h) * 3600
            let s = solSeq[h]
            let b = btcBearSeq[h]
            solBars.append(Candle(time: t, open: s.0, high: s.1, low: s.2, close: s.0, volume: 250))
            btcBearBars.append(Candle(time: t, open: b.0, high: b.1, low: b.2, close: b.0, volume: 250))
        }
        let snapM4B = PlaybookModelEngine.compute(
            symbol: "SOL-USDT-SWAP", h1Candles: solBars, weeks: [wkSol], btcH1Candles: btcBearBars, isLastH1BarLive: false
        )
        XCTAssertEqual(snapM4B.liveRadar?.kind, .m4b)
        XCTAssertEqual(snapM4B.liveRadar?.stage, .active)
        XCTAssertEqual(snapM4B.liveRadar?.isLong, true)
        let m4bHit = PlaybookModelEngine.evaluateFreshMSBClosedBar(
            symbol: "SOL-USDT-SWAP", h1ClosedBars: solBars, weeks: [wkSol], btcH1ClosedBars: btcBearBars
        )
        XCTAssertEqual(m4bHit?.kind, .m4b)
        XCTAssertTrue(LocalSignalAlertEngine.isLocallySupported(ruleId: "playbook_msb_1h"))
        XCTAssertTrue(AlertRuleItem.fallbackDefaults.contains(where: { $0.id == "playbook_msb_1h" }))
    }

    func testPlaybookModelV3SwingMSBDynamicUpdateMultiTimeframeFilterAndTwoStageAlert() throws {
        // --- 0) Version Isolation: V1.0 (M1/M3 only) vs V2.0 (M1-M4) vs V3.0 (independent engine) ---
        let monStart: Double = 1_796_014_800 // 2026-11-30 05:00 UTC (NY Mon 00:00)
        let ready: Double = monStart + 24 * 3600
        let expires: Double = monStart + 7 * 24 * 3600

        // 1) Dynamic 2/2 Swing Pivot MSB Update (eliminates GAS 0.9677 lockup) + Outer Demand + PreFVG + Zero History/Live Jump
        let wkGas = V19WeekRange(
            weekKey: "2026-11-30", startTime: monStart, readyTime: ready,
            expiresTime: expires, high: 1.08, low: 0.91
        )
        var bars: [Candle] = []
        // Monday 24h range bars inside [0.91, 1.08]
        for h in -12..<24 {
            let t = monStart + Double(h) * 3600
            let hi = (h == 6) ? 1.08 : 0.98
            let lo = (h == 12) ? 0.91 : 0.94
            bars.append(Candle(time: t, open: 0.96, high: hi, low: lo, close: 0.96, volume: 100))
        }
        // Tue sequence:
        // h0, h1: stay inside [0.91, 1.08] -> arms M1-C (not Tuesday inertia)
        // h2: high 0.975 (far high swing)
        // h3: sweep #1 below MonL 0.91 -> low 0.905
        // h4..h8: bounce forming clean 2/2 Swing High at h6 (high = 0.935) + bearish pre-sweep FVG (high[h8] < low[h6])
        // h9: sweep #2 DEEPER low = 0.895 (< 0.905) -> MUST dynamically lower MSB from 0.975 down to 0.935!
        // h10: strong reclaim closing at 0.942 (> 0.935 and > MonL 0.91, < Mid 0.995) -> confirms M1-C!
        let seq: [(o: Double, h: Double, l: Double, c: Double)] = [
            (0.960, 0.970, 0.945, 0.955), // h0 (inside 1)
            (0.955, 0.968, 0.942, 0.950), // h1 (inside 2 -> armed!)
            (0.950, 0.975, 0.935, 0.940), // h2 (old high)
            (0.940, 0.942, 0.905, 0.912), // h3 (sweep #1)
            (0.912, 0.922, 0.908, 0.920), // h4 (p-2)
            (0.920, 0.928, 0.915, 0.925), // h5 (p-1)
            (0.925, 0.935, 0.924, 0.930), // h6 (2/2 Swing High = 0.935!)
            (0.930, 0.931, 0.916, 0.918), // h7 (p+1)
            (0.918, 0.920, 0.906, 0.908), // h8 (p+2 -> confirms h6 swing high AND bearish FVG: high 0.920 < low[h6] 0.924!)
            (0.908, 0.910, 0.895, 0.902), // h9 (sweep #2 deeper low = 0.895 -> dynamically updates MSB to 0.935!)
            (0.902, 0.945, 0.900, 0.942), // h10 (reclaims MonL 0.91 & breaks 0.935 MSB, below Mid 0.995!)
        ]
        for (idx, b) in seq.enumerated() {
            bars.append(Candle(time: ready + Double(idx) * 3600, open: b.o, high: b.h, low: b.l, close: b.c, volume: 200))
        }

        let snapLive = PlaybookModelV3Engine.compute(
            symbol: "SOL-USDT-SWAP",
            chartPeriod: .h1,
            evalCandles: bars,
            evalPeriod: .h1,
            weeks: [wkGas],
            settings: .default,
            isLastEvalBarLive: false
        )
        let annLive = try XCTUnwrap(snapLive.annotations.first(where: { $0.kind == .m1c }))
        XCTAssertEqual(annLive.msbSource, "swing22")
        XCTAssertEqual(annLive.msbPrice ?? 0, 0.935, accuracy: 1e-6, "MSB must dynamically update to latest 2/2 Swing High (0.935), not lock at old 0.975")
        XCTAssertEqual(annLive.zoneLow ?? 0, 0.895, accuracy: 1e-6, "Full Demand must span sweep low 0.895 up to MSB 0.935")
        XCTAssertEqual(annLive.zoneHigh ?? 0, 0.935, accuracy: 1e-6)
        // 30% deep retest price = 0.910 - 0.30 * (0.910 - 0.895) = 0.9055
        XCTAssertEqual(annLive.deepRetestPrice ?? 0, 0.9055, accuracy: 1e-6)
        XCTAssertTrue(annLive.hasPreSweepFVG, "Must detect pre-sweep bearish FVG magnet")
        XCTAssertTrue(annLive.isTop20Major, "SOL-USDT-SWAP must carry Top20 badge")
        XCTAssertEqual(snapLive.liveRadar?.kind, .m1c)
        XCTAssertEqual(snapLive.liveRadar?.stage, .msbConfirmed)

        // Check zero history/live jump: append bars into NEXT week so `wkGas` becomes historical!
        var barsNextWk = bars
        for h in 11..<160 {
            let t = ready + Double(h) * 3600
            barsNextWk.append(Candle(time: t, open: 0.945, high: 0.960, low: 0.935, close: 0.950, volume: 150))
        }
        let snapHist = PlaybookModelV3Engine.compute(
            symbol: "SOL-USDT-SWAP",
            chartPeriod: .h1,
            evalCandles: barsNextWk,
            evalPeriod: .h1,
            weeks: [wkGas],
            settings: .default,
            isLastEvalBarLive: false
        )
        let annHist = try XCTUnwrap(snapHist.annotations.first(where: { $0.kind == .m1c }))
        XCTAssertEqual(annHist.originPrice, annLive.originPrice, accuracy: 1e-9)
        XCTAssertEqual(annHist.msbPrice ?? 0, annLive.msbPrice ?? -1, accuracy: 1e-9, "History vs live transition must have zero MSB jump")
        XCTAssertEqual(annHist.zoneLow ?? 0, annLive.zoneLow ?? -1, accuracy: 1e-9)
        XCTAssertEqual(annHist.zoneHigh ?? 0, annLive.zoneHigh ?? -1, accuracy: 1e-9)

        // 2) Per-model filter isolation: hide M1-C -> M1-C disappears cleanly
        var onlyM1DSettings = PlaybookV3Settings.default
        onlyM1DSettings.showM1C = false
        let snapFiltered = PlaybookModelV3Engine.compute(
            symbol: "SOL-USDT-SWAP",
            chartPeriod: .h1,
            evalCandles: bars,
            evalPeriod: .h1,
            weeks: [wkGas],
            settings: onlyM1DSettings,
            isLastEvalBarLive: false
        )
        XCTAssertFalse(snapFiltered.annotations.contains(where: { $0.kind == .m1c }))

        // 3) Tuesday inertia exclusion: price opens directly above MonH on Tue bar 0 without >=2 inside bars or 25% pullback
        let wkInertia = V19WeekRange(
            weekKey: "2026-11-30", startTime: monStart, readyTime: ready,
            expiresTime: expires, high: 100.0, low: 90.0
        )
        var inertiaBars: [Candle] = []
        for h in -10..<24 {
            inertiaBars.append(Candle(time: monStart + Double(h) * 3600, open: 95, high: h == 5 ? 100 : 98, low: h == 10 ? 90 : 94, close: 99, volume: 100))
        }
        // Tue h0..h3: straight above MonH 100 then drops below MonH without ever arming first!
        inertiaBars.append(Candle(time: ready + 0 * 3600, open: 100.2, high: 103.0, low: 99.5, close: 102.5, volume: 100))
        inertiaBars.append(Candle(time: ready + 1 * 3600, open: 102.5, high: 104.0, low: 100.5, close: 101.0, volume: 100))
        inertiaBars.append(Candle(time: ready + 2 * 3600, open: 101.0, high: 101.2, low: 98.0, close: 98.5, volume: 100))
        let snapInertia = PlaybookModelV3Engine.compute(
            symbol: "ETH-USDT-SWAP", chartPeriod: .h1, evalCandles: inertiaBars, evalPeriod: .h1,
            weeks: [wkInertia], settings: .default, isLastEvalBarLive: false
        )
        XCTAssertFalse(snapInertia.annotations.contains(where: { $0.kind == .m1d }), "Tuesday inertia gap above MonH must NOT trigger M1-D before arming")

        // 4) Multi-timeframe Mother Range Routing: 15m/1H/2H/4H -> weeklyMonday, 12H/1D/1W -> monthlyFirstWeek
        XCTAssertEqual(PlaybookModelV3Engine.rangeScope(for: .m15), .weeklyMonday)
        XCTAssertEqual(PlaybookModelV3Engine.rangeScope(for: .h1), .weeklyMonday)
        XCTAssertEqual(PlaybookModelV3Engine.rangeScope(for: .h2), .weeklyMonday)
        XCTAssertEqual(PlaybookModelV3Engine.rangeScope(for: .h4), .weeklyMonday)
        XCTAssertEqual(PlaybookModelV3Engine.rangeScope(for: .h12), .monthlyFirstWeek)
        XCTAssertEqual(PlaybookModelV3Engine.rangeScope(for: .d1), .monthlyFirstWeek)
        XCTAssertEqual(PlaybookModelV3Engine.rangeScope(for: .w1), .monthlyFirstWeek)

        let moStart: Double = 1_793_491_200 // 2026-11-01 00:00 UTC
        let moReady: Double = moStart + 7 * 86_400
        let moExp: Double = moStart + 30 * 86_400
        let moRange = MonthFirstWeekRange(
            month: "2026-11", startMs: moStart * 1000, readyMs: moReady * 1000, expiresMs: moExp * 1000,
            high: 100_000, low: 90_000, upper: 106_180, lower: 83_820
        )
        var d1Bars: [Candle] = []
        for d in -5..<7 {
            d1Bars.append(Candle(time: moStart + Double(d) * 86_400, open: 95_000, high: 99_500, low: 91_000, close: 95_000, volume: 500))
        }
        let d1Seq: [(Double, Double, Double, Double)] = [
            (95_000, 97_000, 93_000, 95_500), // d0 inside 1
            (95_500, 97_500, 93_500, 96_000), // d1 inside 2 -> armed
            (96_000, 98_000, 94_000, 97_000), // d2
            (97_000, 99_000, 96_000, 98_500), // d3 (p-1)
            (98_500, 99_500, 95_000, 96_000), // d4 (2/2 Swing Low = 95_000)
            (96_000, 99_200, 96_500, 99_000), // d5 (p+1)
            (99_000, 101_000, 98_000, 100_500), // d6 (p+2 -> confirms d4 Swing Low = 95_000 AND sweeps MonthW1H 100k!)
            (100_500, 102_000, 99_500, 101_200), // d7 (deeper sweep high = 102k)
            (101_200, 101_500, 96_000, 96_500), // d8 (closes below 100k? Wait, MSB is 95k -> not yet)
            (96_500, 97_000, 94_000, 95_200), // d9 (still above 95k)
            (95_200, 95_600, 94_500, 95_100), // d10
        ]
        // Make d4 Swing Low = 96_500 so d8 close 95_800 (> Mid 95_000) breaks it cleanly!
        var d1Clean = d1Bars
        let d1Seq2: [(Double, Double, Double, Double)] = [
            (96_000, 98_000, 95_500, 97_000), // d0 inside 1
            (97_000, 98_500, 96_500, 97_500), // d1 inside 2 -> armed
            (97_500, 99_000, 97_200, 98_000), // d2 (p-2)
            (98_000, 98_500, 97_000, 97_600), // d3 (p-1)
            (97_600, 98_200, 96_400, 97_800), // d4 (2/2 Swing Low = 96_400!)
            (97_800, 99_200, 97_100, 98_800), // d5 (p+1)
            (98_800, 99_800, 97_500, 99_600), // d6 (p+2 -> confirms d4 = 96_400)
            (99_600, 102_500, 99_400, 101_200), // d7 sweeps MonthW1H 100k -> sweepHigh 102_500
            (101_200, 101_500, 95_600, 95_800), // d8 closes 95_800 (< 100k & < 96_400 MSB & > Mid 95_000!)
        ]
        _ = d1Seq
        for (idx, b) in d1Seq2.enumerated() {
            d1Clean.append(Candle(time: moReady + Double(idx) * 86_400, open: b.0, high: b.1, low: b.2, close: b.3, volume: 500))
        }
        let snapD1 = PlaybookModelV3Engine.compute(
            symbol: "BTC-USDT-SWAP", chartPeriod: .d1, evalCandles: d1Clean, evalPeriod: .d1,
            weeks: [], monthRanges: [moRange], settings: .default, isLastEvalBarLive: false
        )
        XCTAssertEqual(snapD1.rangeScope, .monthlyFirstWeek)
        let annD1 = try XCTUnwrap(snapD1.annotations.first(where: { $0.kind == .m1d }))
        XCTAssertEqual(annD1.rangeScope, .monthlyFirstWeek)
        XCTAssertEqual(annD1.zoneLow ?? 0, 98_500, accuracy: 1e-6, "V1-exact crisp Supply box caps depth at 15% of range span below MonH")
        XCTAssertEqual(annD1.zoneHigh ?? 0, 102_500, accuracy: 1e-6)

        // 5) Two-Stage Retest Alert Pure Evaluators (Stage-1 1H Forecast + Stage-2 15m >=30% Deep Rejection + Invalidation)
        let forecast = try XCTUnwrap(PlaybookModelV3Engine.evaluateFreshMSBForecast1H(
            symbol: "SOL-USDT-SWAP", h1ClosedBars: bars, weeks: [wkGas], settings: .default
        ))
        XCTAssertEqual(forecast.kind, .m1c)
        XCTAssertEqual(forecast.deepRetestPrice, 0.9055, accuracy: 1e-6)
        XCTAssertTrue(forecast.hasPreSweepFVG)
        XCTAssertTrue(forecast.isTop20Major)

        // Next 1H continuation bar must NOT re-fire Stage-1 Forecast!
        var barsNextH1 = bars
        barsNextH1.append(Candle(time: ready + 11 * 3600, open: 0.942, high: 0.950, low: 0.935, close: 0.948, volume: 180))
        XCTAssertNil(PlaybookModelV3Engine.evaluateFreshMSBForecast1H(
            symbol: "SOL-USDT-SWAP", h1ClosedBars: barsNextH1, weeks: [wkGas], settings: .default
        ))

        let pending = PlaybookV3PendingRetest(
            id: "SOL:1:M1-C", symbol: forecast.symbol, weekKey: forecast.weekKey, kindRaw: "M1-C", isLong: true,
            confirmBarOpenSec: forecast.confirmBarOpenSec, confirmCloseSec: forecast.confirmCloseSec,
            confirmClosePrice: forecast.confirmClosePrice, sweepExtreme: forecast.sweepExtreme,
            stopPrice: forecast.stopPrice, monH: forecast.monH, monL: forecast.monL,
            midPrice: forecast.midPrice, oppTarget: forecast.oppTarget, msbPrice: forecast.msbPrice,
            deepRetestPrice: forecast.deepRetestPrice, retestExpiresSec: forecast.retestExpiresSec,
            rangeExpiresSec: forecast.rangeExpiresSec, hasPreSweepFVG: true, has4HTrendlineConfluence: false,
            isTop20Major: true, factorTags: ["Top20", "PreFVG"], sameWeekResonanceCount: 4
        )
        let cClose = forecast.confirmCloseSec

        // 5a) Shallow dip into outer zone (0.908 > 0.9055 deep threshold) must stay .waiting(touchedDeep: false)
        let m15Shallow = [
            Candle(time: cClose, open: 0.940, high: 0.942, low: 0.908, close: 0.916, volume: 50),
        ]
        XCTAssertEqual(
            PlaybookModelV3Engine.evaluatePendingDeepRetest15m(pending: pending, m15ClosedBars: m15Shallow, nowSec: cClose + 1800),
            .waiting(touchedDeep: false)
        )

        // 5b) Deep dip (low 0.903 <= 0.9055) + bullish 15m body close (0.915 > open 0.906 & > MonL 0.910) -> .triggered!
        let m15DeepTrig = [
            Candle(time: cClose, open: 0.940, high: 0.941, low: 0.906, close: 0.906, volume: 50),
            Candle(time: cClose + 900, open: 0.906, high: 0.918, low: 0.903, close: 0.915, volume: 80),
        ]
        if case .triggered(_, _, let closePx, let extPx) = PlaybookModelV3Engine.evaluatePendingDeepRetest15m(
            pending: pending, m15ClosedBars: m15DeepTrig, nowSec: cClose + 1800
        ) {
            XCTAssertEqual(closePx, 0.915, accuracy: 1e-6)
            XCTAssertEqual(extPx, 0.903, accuracy: 1e-6)
        } else {
            XCTFail("Expected Stage-2 15m >=30% deep rejection trigger")
        }

        // 5c) Mid touched before deep retest -> auto invalidated!
        let m15HitMid = [
            Candle(time: cClose, open: 0.942, high: 0.996, low: 0.940, close: 0.992, volume: 80),
        ]
        if case .invalidated(let reason) = PlaybookModelV3Engine.evaluatePendingDeepRetest15m(
            pending: pending, m15ClosedBars: m15HitMid, nowSec: cClose + 1800
        ) {
            XCTAssertTrue(reason.contains("Mid"))
        } else {
            XCTFail("Expected automatic invalidation when Mid is reached before retest")
        }

        // 5d) Past 12h expiry -> auto invalidated!
        if case .invalidated = PlaybookModelV3Engine.evaluatePendingDeepRetest15m(
            pending: pending, m15ClosedBars: m15Shallow, nowSec: forecast.retestExpiresSec + 60
        ) {
            // PASS
        } else {
            XCTFail("Expected automatic expiration after 12h window")
        }

        // 6) Verify V1.0 Legacy isolation: excludes M2-A/M4-A cleanly
        let v1Snap = PlaybookModelEngine.computeV1Legacy(
            symbol: "SOL-USDT-SWAP", h1Candles: bars, weeks: [wkGas], isLastH1BarLive: false
        )
        XCTAssertTrue(v1Snap.annotations.allSatisfy { $0.kind == .m1c || $0.kind == .m1d || $0.kind == .m3a || $0.kind == .m3b })
        XCTAssertTrue(LocalSignalAlertEngine.isLocallySupported(ruleId: "playbook_v3_retest_15m"))
    }

    func testPlaybookV3FiveChartFixesZeroToleranceMultiWave1618AndM4Coexistence() throws {
        let monStart: Double = 1_793_077_200 // NY Mon 00:00
        let ready: Double = monStart + 24 * 3600
        let expires: Double = monStart + 7 * 24 * 3600

        // --- A) Chart 4 fix: BTC touches 79,500 (+60 above MonL 79,440) -> ZERO-TOLERANCE must NOT trigger M1-C ---
        let wkBtc = V19WeekRange(
            weekKey: "2026-10-26", startTime: monStart, readyTime: ready,
            expiresTime: expires, high: 80_820, low: 79_440
        ) // span = 1380, mid = 80_130, +1.618 = 79_440 + 1.618 * 1380 = 81_672.84
        var btcNearBars: [Candle] = []
        for h in -8..<24 {
            btcNearBars.append(Candle(time: monStart + Double(h) * 3600, open: 80_000, high: 80_820, low: 79_440, close: 80_000, volume: 100))
        }
        let nearSeq: [(Double, Double, Double, Double)] = [
            (79_900, 80_100, 79_700, 79_850),
            (79_850, 80_050, 79_650, 79_800),
            (79_800, 80_000, 79_500, 79_950), // low 79,500 is STILL ABOVE MonL 79,440!
            (79_950, 80_450, 79_900, 80_400),
        ]
        for (i, b) in nearSeq.enumerated() {
            btcNearBars.append(Candle(time: ready + Double(i) * 3600, open: b.0, high: b.1, low: b.2, close: b.3, volume: 120))
        }
        let snapNear = PlaybookModelV3Engine.compute(
            symbol: "BTC-USDT-SWAP", chartPeriod: .h1, evalCandles: btcNearBars, evalPeriod: .h1,
            weeks: [wkBtc], settings: .default, isLastEvalBarLive: false
        )
        XCTAssertFalse(snapNear.annotations.contains(where: { $0.kind == .m1c }), "Touching 79,500 above MonL 79,440 must NEVER trigger M1-C")

        // --- B) Chart 5 fix: 15m two consecutive +1.618 sweeps -> BOTH M1-D emitted with outer Supply anchored at [+1.618, sweepHigh] ---
        let p16 = wkBtc.upper1618 // 81_672.84
        var m15Bars: [Candle] = []
        let step15: Double = 900
        for idx in -16..<96 {
            m15Bars.append(Candle(time: monStart + Double(idx) * step15, open: 80_000, high: 80_820, low: 79_440, close: 80_000, volume: 50))
        }
        // Wave 1: inside bars -> climb -> 2/2 Swing Low at 81_200 -> sweep +1.618 to 81_850 -> break 81_200 closing 81_050 (> Mid 80_130) -> reach Mid 80_000
        // Wave 2: rally back -> new 2/2 Swing Low at 81_300 -> sweep +1.618 to 82_050 -> break 81_300 closing 81_100 (> Mid 80_130)!
        let m15Seq: [(Double, Double, Double, Double)] = [
            (80_100, 80_400, 79_900, 80_200), // 0 inside 1
            (80_200, 81_400, 80_000, 81_350), // 1 inside 2 -> armed & climbs above MonH
            (81_350, 81_500, 81_280, 81_400), // 2 (p-2: low 81_280 > 81_200)
            (81_400, 81_550, 81_300, 81_350), // 3 (p-1: low 81_300 > 81_200)
            (81_350, 81_450, 81_200, 81_380), // 4 (True 2/2 Swing Low = 81_200!)
            (81_380, 81_600, 81_320, 81_550), // 5 (p+1)
            (81_550, 81_650, 81_400, 81_600), // 6 (p+2 confirms Swing Low 81_200)
            (81_600, 81_850, 81_580, 81_700), // 7 Wave 1 sweep > +1.618 (81_672.84) -> sweepHigh = 81_850!
            (81_700, 81_720, 81_000, 81_050), // 8 Wave 1 confirmed! close 81_050 < +1.618 & < 81_200 & > Mid 80_130
            (81_050, 81_100, 80_000, 80_050), // 9 Reaches Mid 80_130 -> completes Wave 1!
            (80_050, 81_400, 80_020, 81_380), // 10 climbs back up
            (81_380, 81_480, 81_350, 81_400), // 11 (p-2: low 81_350 > 81_300)
            (81_400, 81_550, 81_360, 81_420), // 12 (p-1: low 81_360 > 81_300)
            (81_420, 81_500, 81_300, 81_440), // 13 (True 2/2 Swing Low = 81_300!)
            (81_440, 81_620, 81_380, 81_580), // 14 (p+1)
            (81_580, 81_650, 81_420, 81_620), // 15 (p+2 confirms Swing Low 81_300)
            (81_620, 82_050, 81_600, 81_800), // 16 Wave 2 sweep > +1.618 -> sweepHigh = 82_050!
            (81_800, 81_820, 81_050, 81_100), // 17 Wave 2 confirmed! close 81_100 < +1.618 & < 81_300 & > Mid!
        ]
        for (i, b) in m15Seq.enumerated() {
            m15Bars.append(Candle(time: ready + Double(i) * step15, open: b.0, high: b.1, low: b.2, close: b.3, volume: 80))
        }
        let snap15 = PlaybookModelV3Engine.compute(
            symbol: "BTC-USDT-SWAP", chartPeriod: .m15, evalCandles: m15Bars, evalPeriod: .m15,
            weeks: [wkBtc], settings: .default, isLastEvalBarLive: false
        )
        let m1dWaves = snap15.annotations.filter { $0.kind == .m1d }
        XCTAssertEqual(m1dWaves.count, 2, "Both 10/28 and 10/30 +1.618 sweeps must be drawn without locking out wave 2")
        if m1dWaves.count == 2 {
            let v1Floor = p16 - wkBtc.span * 0.15
            XCTAssertEqual(m1dWaves[0].zoneLow ?? 0, max(81_200, v1Floor), accuracy: 1e-2, "Wave 1 V1-crisp Supply capped at +1.618 - 15% span")
            XCTAssertEqual(m1dWaves[0].zoneHigh ?? 0, 81_850, accuracy: 1e-4)
            XCTAssertEqual(m1dWaves[1].zoneLow ?? 0, max(81_300, v1Floor), accuracy: 1e-2, "Wave 2 V1-crisp Supply capped at +1.618 - 15% span")
            XCTAssertEqual(m1dWaves[1].zoneHigh ?? 0, 82_050, accuracy: 1e-4)
        }

        // --- C) Charts 1/2/3 fix: M1-D NEVER erased by later M4-A, AND failed dead-cat M4-A spike is rejected! ---
        let wkEth = V19WeekRange(
            weekKey: "2026-12-01", startTime: monStart, readyTime: ready,
            expiresTime: expires, high: 1710, low: 1560
        ) // mid = 1635
        var ethBars: [Candle] = []
        for h in -12..<24 {
            ethBars.append(Candle(time: monStart + Double(h) * 3600, open: 1650, high: h == 4 ? 1710 : 1680, low: h == 10 ? 1560 : 1620, close: 1660, volume: 100))
        }
        let ethSeq: [(Double, Double, Double, Double)] = [
            // Tue: arm -> 2/2 Swing Low at 1689 -> sweep MonH to 1726 -> break 1689 closing 1680 (> Mid 1635) -> M1-D confirmed!
            (1660, 1695, 1655, 1685), // 0 inside 1
            (1685, 1705, 1680, 1700), // 1 inside 2 -> armed
            (1700, 1706, 1694, 1696), // 2 (p-2)
            (1696, 1704, 1692, 1695), // 3 (p-1)
            (1695, 1700, 1689, 1697), // 4 (2/2 Swing Low = 1689)
            (1697, 1708, 1693, 1704), // 5 (p+1)
            (1704, 1709, 1695, 1707), // 6 (p+2 confirms Swing Low 1689)
            (1707, 1726, 1702, 1715), // 7 Sweep MonH -> 1726!
            (1715, 1718, 1675, 1680), // 8 Confirm M1-D! (close 1680 < 1710 & < 1689 & > Mid 1635)
            // Waterfall flush down to 1478 (>14% drop)
            (1680, 1685, 1600, 1605), // 9
            (1605, 1610, 1520, 1525), // 10
            (1525, 1530, 1478, 1510), // 11 Flush low = 1478!
            // Chart 2 dead-cat bounce spike (NOT a valid 2/2 Swing High + collapses back below MSB!)
            (1510, 1620, 1508, 1615), // 12 single spike
            (1615, 1622, 1553, 1580), // 13 pullback
            (1580, 1660, 1575, 1630), // 14 fake spike above 1620
            (1630, 1635, 1565, 1574), // 15 collapses back below 1620 to 1574 -> MUST NOT trigger false M4-A!
        ]
        for (i, b) in ethSeq.enumerated() {
            ethBars.append(Candle(time: ready + Double(i) * 3600, open: b.0, high: b.1, low: b.2, close: b.3, volume: 200))
        }
        let snapChart2 = PlaybookModelV3Engine.compute(
            symbol: "ETH-USDT-SWAP", chartPeriod: .h1, evalCandles: ethBars, evalPeriod: .h1,
            weeks: [wkEth], settings: .default, isLastEvalBarLive: false
        )
        XCTAssertTrue(snapChart2.annotations.contains(where: { $0.kind == .m1d }), "Chart 2: M1-D must remain visible")
        XCTAssertFalse(snapChart2.annotations.contains(where: { $0.kind == .m4a }), "Chart 2: collapsed dead-cat spike must NOT trigger false M4-A")

        // Now append a deeper flush to 1242 + TRUE 2/2 Swing High bounce (1341) + >=30% HL (1271) + clean sustained MSB break (1385)!
        var ethBottom = ethBars
        let bottomSeq: [(Double, Double, Double, Double)] = [
            (1574, 1578, 1400, 1410), // 16
            (1410, 1420, 1242, 1265), // 17 True flush low = 1242
            (1265, 1300, 1260, 1295), // 18 (p-2)
            (1295, 1325, 1290, 1318), // 19 (p-1)
            (1318, 1341, 1310, 1332), // 20 (True 2/2 Swing High = 1341!)
            (1332, 1335, 1295, 1300), // 21 (p+1)
            (1300, 1308, 1271, 1285), // 22 (p+2 confirms 1341 AND prints HL = 1271 <= 1341 - 0.30*(1341-1242) = 1311.3!)
            (1285, 1355, 1282, 1348), // 23 Breaks 1341 MSB!
            (1348, 1395, 1345, 1385), // 24 Sustained above 1341 -> valid M4-A!
        ]
        for (offset, b) in bottomSeq.enumerated() {
            ethBottom.append(Candle(time: ready + Double(16 + offset) * 3600, open: b.0, high: b.1, low: b.2, close: b.3, volume: 250))
        }
        let snapChart1 = PlaybookModelV3Engine.compute(
            symbol: "ETH-USDT-SWAP", chartPeriod: .h1, evalCandles: ethBottom, evalPeriod: .h1,
            weeks: [wkEth], settings: .default, isLastEvalBarLive: false
        )
        XCTAssertTrue(snapChart1.annotations.contains(where: { $0.kind == .m1d }), "Chart 1: earlier M1-D must NOT be erased when M4-A forms at week bottom")
        XCTAssertTrue(snapChart1.annotations.contains(where: { $0.kind == .m4a }), "Chart 1: valid bottom 2/2 Swing M4-A should coexist cleanly with M1-D")
    }

    func testPlaybookV3DualTierRetestScoringSingleBarArmingAndNoWatchingBox() throws {
        let monStart: Double = 1_796_014_800 // NY Mon 00:00
        let ready: Double = monStart + 24 * 3600
        let expires: Double = monStart + 7 * 24 * 3600

        // 1) BTC 12/02-12/03 white-arrow scenario:
        //    - Only ONE Tuesday 1H bar closes cleanly inside MonH (60,650) before rallying to 61,500 -> single-bar arming MUST catch 61.5k on 1H!
        //    - Post-MSB pullback wicks into outer Supply to 60,780 (~15.3% depth < 30% line 60,905) and rejects cleanly below MonH at 60,500
        //    - MUST trigger valid active edge rejection (NEVER marked cancelled!) and record retestExtremePrice = 60,780!
        let wkBtc = V19WeekRange(
            weekKey: "2026-11-30", startTime: monStart, readyTime: ready,
            expiresTime: expires, high: 60_650, low: 58_200
        ) // span=2450, mid=59_425, 30% deep line for 61_500 = 60_650 + 0.30*850 = 60_905
        var h1Bars: [Candle] = []
        for h in -8..<24 {
            h1Bars.append(Candle(time: monStart + Double(h) * 3600, open: 59_500, high: h == 4 ? 60_650 : 60_200, low: h == 12 ? 58_200 : 58_800, close: 60_100, volume: 100))
        }
        let h1Seq: [(Double, Double, Double, Double)] = [
            (60_100, 60_450, 60_050, 60_400), // 0: ONLY ONE bar strictly inside MonH (< 60,650), low > MonH - 15% span -> arms immediately via insideBars >= 1!
            (60_400, 60_950, 60_350, 60_850), // 1: rallies above MonH
            (60_850, 61_050, 60_400, 60_500), // 2 (p-2)
            (60_500, 60_800, 60_350, 60_450), // 3 (p-1)
            (60_450, 60_750, 60_200, 60_600), // 4 (True 2/2 Swing Low = 60,200)
            (60_600, 60_950, 60_450, 60_900), // 5 (p+1)
            (60_900, 61_150, 60_820, 61_100), // 6 (p+2 confirms Swing Low 60,200; bullish FVG: low[6] 60_820 > high[4] 60_750!)
            (61_100, 61_500, 60_950, 61_200), // 7: sweeps MonH to 61,500!
            (61_200, 61_250, 59_800, 59_900), // 8: confirms M1-D! (close 59,900 < MonH 60,650 & < MSB 60,200 & > Mid 59,425)
            // Post-MSB 1H bars: pullback touches outer Supply at 60,780 (15.3% < 30% line 60,905) and rejects cleanly at 60,500
            (59_900, 60_200, 59_750, 60_100), // 9
            (60_100, 60_780, 60_050, 60_500), // 10: white-arrow outer-edge wick 60,780 -> bearish close? wait open 60,100 < close 60,500 -> bullish bar, next bar rejects!
            (60_500, 60_760, 60_150, 60_250), // 11: bearish rejection close 60,250 < open 60,500 & < MonH 60,650 & > Mid 59,425!
            (60_250, 60_300, 55_800, 56_000), // 12: follow-through crash!
        ]
        for (i, b) in h1Seq.enumerated() {
            h1Bars.append(Candle(time: ready + Double(i) * 3600, open: b.0, high: b.1, low: b.2, close: b.3, volume: 200))
        }
        let snapWhiteArrow = PlaybookModelV3Engine.compute(
            symbol: "BTC-USDT-SWAP", chartPeriod: .h1, evalCandles: h1Bars, evalPeriod: .h1,
            weeks: [wkBtc], settings: .default, isLastEvalBarLive: false
        )
        let annBtc = try XCTUnwrap(snapWhiteArrow.annotations.first(where: { $0.kind == .m1d }))
        XCTAssertEqual(annBtc.originPrice, 61_500, accuracy: 1e-4, "1H single-bar arming must catch 61.5k top identically to 30m")
        XCTAssertEqual(annBtc.stage, .active, "White-arrow outer-Supply rejection (<30% depth) must trigger .active, NOT invalidated")
        XCTAssertFalse(annBtc.retestExpiredOrInvalidated, "White-arrow rejection must NOT be flagged expired/invalidated")
        XCTAssertFalse(annBtc.isDeepRejectConfirmed, "15.3% outer retest must be flagged as outer-edge rejection, distinct from >=30% deep rejection")
        XCTAssertEqual(annBtc.retestExtremePrice ?? 0, 60_780, accuracy: 1e-4, "Must preserve exact pullback wick extreme (60,780) for canvas pin marker")
        XCTAssertEqual(annBtc.entryPrice ?? 0, 60_250, accuracy: 1e-4)
        XCTAssertTrue(annBtc.entryLabel?.hasPrefix("Retest ") == true, "Minimalist English entry pill expected, got \(annBtc.entryLabel ?? "nil")")
        XCTAssertTrue(annBtc.originLabel.hasPrefix("M1-D ["), "Origin pill must clearly display model prefix and score badge")
        XCTAssertFalse(annBtc.originLabel.contains("扫破"), "Origin pill must be concise English without verbose Chinese tail")
        let qsBtc = try XCTUnwrap(annBtc.qualityScore)
        XCTAssertTrue(qsBtc.reasons.contains("Retest +8"))
        XCTAssertTrue(qsBtc.reasons.contains("Top20 +15"))
        XCTAssertTrue(qsBtc.reasons.contains("PreFVG +15"))
        XCTAssertGreaterThanOrEqual(qsBtc.score, 85, "Top20 + PreFVG + fast <=6h + edge reject should achieve S-tier score (93)")

        // 2) Watching state (swept -1.618 during waterfall crash, BEFORE breaking 2/2 Swing High MSB) must NEVER draw a giant Demand box!
        let snapWatching = PlaybookModelV3Engine.compute(
            symbol: "BTC-USDT-SWAP", chartPeriod: .h1, evalCandles: h1Bars, evalPeriod: .h1,
            weeks: [wkBtc], settings: .default, isLastEvalBarLive: false
        )
        if let watchM1C = snapWatching.annotations.first(where: { $0.kind == .m1c && $0.stage == .watching }) {
            XCTAssertNil(watchM1C.zoneLow, "Unconfirmed .watching M1-C must NOT draw a giant Demand box")
            XCTAssertNil(watchM1C.zoneHigh, "Unconfirmed .watching M1-C must NOT draw a giant Demand box")
            XCTAssertNil(watchM1C.deepRetestPrice, "Unconfirmed .watching M1-C must NOT draw a 30% line before MSB breaks")
            XCTAssertNil(watchM1C.zoneLabel)
        } else {
            XCTFail("Expected live watching M1-C after 55.8k flush below -1.618 (56,685.9)")
        }

        // 3) Multi-factor quality score tier verification (S / A / B / C)
        let sTier = PlaybookModelV3Engine.computeQualityScore(
            isTop20: true, hasPreSweepFVG: true, has4HTrendline: true, swept1618: false,
            isDeepReject: true, isEdgeReject: false, retestDelaySec: 2 * 3600, sameWeekResonance: 8
        )
        XCTAssertEqual(sTier.score, 100)
        XCTAssertEqual(sTier.grade, "S")

        let aTier = PlaybookModelV3Engine.computeQualityScore(
            isTop20: true, hasPreSweepFVG: false, has4HTrendline: false, swept1618: true,
            isDeepReject: true, isEdgeReject: false, retestDelaySec: 9 * 3600, sameWeekResonance: nil
        )
        XCTAssertEqual(aTier.score, 80)
        XCTAssertEqual(aTier.grade, "A")

        let cTier = PlaybookModelV3Engine.computeQualityScore(
            isTop20: false, hasPreSweepFVG: false, has4HTrendline: false, swept1618: false,
            isDeepReject: false, isEdgeReject: true, retestDelaySec: 10 * 3600, sameWeekResonance: 2
        )
        XCTAssertEqual(cTier.score, 48)
        XCTAssertEqual(cTier.grade, "C")
    }

    func testPlaybookV3CrashGuardCLHighMSBOTE0618Near11SwingM1ABScoreFilterAndSchemeBTouch() throws {
        // 1) Regression guard for the exact 10x SIGTRAP crash: `latestConfirmedSwing` with minimal/short window (fbLo == fbHi)
        let crashStart: Double = 1_796_014_800 // 2026-11-30 05:00 UTC
        let crashReady: Double = crashStart + 24 * 3600
        let crashExp: Double = crashStart + 7 * 86_400
        let wkShort = V19WeekRange(
            weekKey: "2026-11-30", startTime: crashStart, readyTime: crashReady,
            expiresTime: crashExp, high: 100, low: 90
        )
        // Only 2 bars after ready where bar 0 arms inside and bar 1 immediately sweeps MonH -> fallback window has fbLo == fbHi
        var shortBars: [Candle] = []
        for i in 0..<24 {
            shortBars.append(Candle(time: crashStart + Double(i) * 3600, open: 95, high: 98, low: 92, close: 95, volume: 100))
        }
        shortBars.append(Candle(time: crashReady, open: 95, high: 99, low: 94, close: 98, volume: 100))
        shortBars.append(Candle(time: crashReady + 3600, open: 98, high: 102, low: 97, close: 99, volume: 100))
        let snapNoCrash = PlaybookModelV3Engine.compute(
            symbol: "BTC-USDT-SWAP", chartPeriod: .h1, evalCandles: shortBars, evalPeriod: .h1,
            weeks: [wkShort], settings: .default, isLastEvalBarLive: false
        )
        XCTAssertNotNil(snapNoCrash.fingerprint, "Minimal post-ready window must never crash on Range lowerBound > upperBound")

        // 2) CLUSDT High-MSB (> +1.618) + stale >21d m15Candles lower-bound fallback
        let clWk = V19WeekRange(
            weekKey: "2026-11-30", startTime: crashStart, readyTime: crashReady,
            expiresTime: crashExp, high: 84.50, low: 81.23
        )
        var clBars: [Candle] = []
        for i in 0..<24 {
            clBars.append(Candle(time: crashStart + Double(i) * 3600, open: 82.8, high: 84.0, low: 81.5, close: 83.0, volume: 100))
        }
        let clSeq: [(Double, Double, Double, Double)] = [
            (83.0, 84.2, 82.5, 84.0),  // 0 inside
            (84.0, 85.8, 83.8, 85.5),  // 1
            (85.5, 87.2, 87.00, 87.1), // 2 (p-2: low 87.00 > 86.88)
            (87.1, 87.3, 86.95, 87.1), // 3 (p-1: low 86.95 > 86.88)
            (87.1, 87.4, 86.88, 87.2), // 4 (True 2/2 Swing Low = 86.88 > +1.618 86.52!)
            (87.2, 87.8, 87.05, 87.6), // 5 (p+1: low 87.05 > 86.88)
            (87.6, 88.21, 87.30, 87.9),// 6 (p+2 confirms Swing Low 86.88 & peaks at 88.21)
            (87.9, 88.0, 85.60, 85.80),// 7 (confirms M1-D below MSB 86.88 & +1.618 86.52)
            (85.80, 86.20, 85.30, 85.90), // 8
            (85.90, 87.79, 85.85, 86.62), // 9: deep retest to 87.79 (75% depth), closes at 86.62 < MSB 86.88
            (86.62, 87.60, 86.30, 86.55), // 10: bearish close 86.55 < open 86.62 & < reclaimLine 86.88!
            (86.55, 86.60, 82.00, 82.50), // 11: follow-through drop
        ]
        for (i, b) in clSeq.enumerated() {
            clBars.append(Candle(time: crashReady + Double(i) * 3600, open: b.0, high: b.1, low: b.2, close: b.3, volume: 100))
        }
        // Provide ONLY recent m15 bars 30 days later (simulating historical >21d window where m15 has no coverage!)
        let staleM15 = [Candle(time: crashReady + 30 * 86_400, open: 80, high: 81, low: 79, close: 80, volume: 10)]
        let snapCL = PlaybookModelV3Engine.compute(
            symbol: "CL-USDT-SWAP", chartPeriod: .h1, evalCandles: clBars, evalPeriod: .h1,
            m15Candles: staleM15, weeks: [clWk], settings: .default, isLastEvalBarLive: false
        )
        let annCL = try XCTUnwrap(snapCL.annotations.first(where: { !$0.isLong }))
        XCTAssertEqual(annCL.stage, .active, "High-MSB CLUSDT must NOT expire when closing below reclaimLine = max(+1.618, MSB) and m15 lacks coverage")
        XCTAssertFalse(annCL.retestExpiredOrInvalidated)
        XCTAssertTrue(annCL.isDeepRejectConfirmed)
        XCTAssertEqual(annCL.retestExtremePrice ?? 0, 87.79, accuracy: 1e-4)

        // 3) ETH Figure-1 Full Supply Box + Pullback Rejection (covers MSB 1689 -> Sweep 1726, no longer narrow 15-dollar sliver!)
        let ethWk = V19WeekRange(
            weekKey: "2026-11-30", startTime: crashStart, readyTime: crashReady,
            expiresTime: crashExp, high: 1711.0, low: 1581.0
        )
        var ethBars: [Candle] = []
        for i in 0..<24 {
            ethBars.append(Candle(time: crashStart + Double(i) * 3600, open: 1650, high: 1680, low: 1620, close: 1660, volume: 100))
        }
        let ethSeq: [(Double, Double, Double, Double)] = [
            (1660, 1690, 1655, 1685), // 0 inside
            (1685, 1702, 1680, 1698), // 1 (p-2)
            (1698, 1705, 1692, 1695), // 2 (p-1)
            (1695, 1703, 1689, 1700), // 3 (2/2 Swing Low = 1689)
            (1700, 1709, 1694, 1706), // 4 (p+1)
            (1706, 1726, 1702, 1718), // 5 (p+2 confirms MSB 1689 & sweeps MonH 1711 -> 1726)
            (1718, 1720, 1680, 1682), // 6 (confirms M1-D: close 1682 < MSB 1689)
            (1682, 1685, 1644, 1662), // 7 (dips past Mid 1646 to 1644 -> MUST NOT invalidate before opp MonL 1581!)
            (1662, 1675, 1660, 1672), // 8
            (1672, 1702, 1666, 1668), // 9: wicks into full Supply [1689, 1726] at 1702 and closes bearish 1668 < 1672!
            (1668, 1670, 1560, 1570), // 10: crashes through MonL
        ]
        for (i, b) in ethSeq.enumerated() {
            ethBars.append(Candle(time: crashReady + Double(i) * 3600, open: b.0, high: b.1, low: b.2, close: b.3, volume: 100))
        }
        let snapOTE = PlaybookModelV3Engine.compute(
            symbol: "ETH-USDT-SWAP", chartPeriod: .h1, evalCandles: ethBars, evalPeriod: .h1,
            weeks: [ethWk], settings: .default, isLastEvalBarLive: false
        )
        let annOTE = try XCTUnwrap(snapOTE.annotations.first(where: { !$0.isLong }))
        XCTAssertEqual(annOTE.stage, .active, "Dip past Mid + pullback into V1-crisp Supply [1691.5, 1726] must trigger .active (got origin=\(annOTE.originPrice) msb=\(annOTE.msbPrice ?? -1) note=\(annOTE.retestStatusNote ?? "nil"))")
        XCTAssertEqual(annOTE.zoneLow ?? 0, 1691.5, accuracy: 1e-4, "V1-crisp Supply box caps cleanly at MonH - 15% span (1691.5)")
        XCTAssertEqual(annOTE.zoneHigh ?? 0, 1726.0, accuracy: 1e-4)
        XCTAssertEqual(annOTE.retestExtremePrice ?? 0, 1702.0, accuracy: 1e-4)
        // Live week extends smoothly to projEndTime (~14h past nowTime), matching V1 live week behavior
        XCTAssertLessThanOrEqual((annOTE.zoneEndTime ?? 0) - (annOTE.entryTime ?? 0), 16.0 * 3600.0 + 1.0)

        // 4) ETH Figure-3 Near 1/1 Pre-Sweep Swing High Priority (only 1 bar on right before flushing low)
        let nearWk = V19WeekRange(
            weekKey: "2026-09-14", startTime: crashStart, readyTime: crashReady,
            expiresTime: crashExp, high: 2600, low: 2400
        )
        var nearBars: [Candle] = []
        for i in 0..<24 {
            nearBars.append(Candle(time: crashStart + Double(i) * 3600, open: 2500, high: 2550, low: 2450, close: 2480, volume: 100))
        }
        let nearSeq: [(Double, Double, Double, Double)] = [
            (2480, 2495, 2460, 2470), // 0 inside
            (2470, 2489, 2455, 2465), // 1 (earlier higher 2/2 Swing High = 2489)
            (2465, 2475, 2430, 2435), // 2
            (2435, 2445, 2415, 2420), // 3
            (2420, 2455, 2418, 2440), // 4 (near 1/1 pre-sweep Swing High = 2455! Left high 2445 < 2455, right high 2442 < 2455)
            (2440, 2442, 2356, 2370), // 5 (sweeps MonL 2400 -> 2356! Confirms bar 4 as causal 1/1 pivot!)
            (2370, 2468, 2368, 2462), // 6 (closes 2462 > near MSB 2455, STILL BELOW old 2489!)
            (2462, 2465, 2398, 2425), // 7 (retests Demand & closes bullish inside)
        ]
        for (i, b) in nearSeq.enumerated() {
            nearBars.append(Candle(time: crashReady + Double(i) * 3600, open: b.0, high: b.1, low: b.2, close: b.3, volume: 100))
        }
        let snapNear = PlaybookModelV3Engine.compute(
            symbol: "ETH-USDT-SWAP", chartPeriod: .h1, evalCandles: nearBars, evalPeriod: .h1,
            weeks: [nearWk], settings: .default, isLastEvalBarLive: false
        )
        let annNear = try XCTUnwrap(snapNear.annotations.first(where: { $0.isLong }))
        XCTAssertEqual(annNear.msbPrice ?? 0, 2455.0, accuracy: 1e-4, "Must select near 1/1 launch-origin swing high (2455) instead of distant 2489")

        // 5) minDisplayScore filter & M1-A / M1-B kind visibility toggles
        var hiScoreSettings = PlaybookV3Settings.default
        hiScoreSettings.minDisplayScore = 95
        let snapFiltered = PlaybookModelV3Engine.compute(
            symbol: "CL-USDT-SWAP", chartPeriod: .h1, evalCandles: clBars, evalPeriod: .h1,
            m15Candles: staleM15, weeks: [clWk], settings: hiScoreSettings, isLastEvalBarLive: false
        )
        XCTAssertTrue(snapFiltered.annotations.isEmpty, "minDisplayScore = 95 must filter out lower-scoring annotations")
        XCTAssertEqual(PlaybookModelKind.m1a.rawValue, "M1-A")
        XCTAssertEqual(PlaybookModelKind.m1b.rawValue, "M1-B")

        // 6) 2H / 1W periods & Scheme B evaluatePendingZoneTouch intrabar trigger
        XCTAssertEqual(CandlePeriod.h2.rawValue, "2H")
        XCTAssertEqual(CandlePeriod.h2.seconds, 7200)
        XCTAssertEqual(CandlePeriod.w1.rawValue, "1W")
        XCTAssertEqual(CandlePeriod.w1.seconds, 604_800)

        let pendingShort = PlaybookV3PendingRetest(
            id: "ETH:1:M1-D", symbol: "ETH-USDT-SWAP", weekKey: "2026-11-30", kindRaw: "M1-D", isLong: false,
            confirmBarOpenSec: crashReady, confirmCloseSec: crashReady + 3600, confirmClosePrice: 96,
            sweepExtreme: 104, stopPrice: 104.2, monH: 100, monL: 90, midPrice: 95, oppTarget: 90,
            msbPrice: 97, deepRetestPrice: 101.2, retestExpiresSec: crashReady + 25 * 3600, rangeExpiresSec: crashExp,
            hasPreSweepFVG: true, has4HTrendlineConfluence: false, isTop20Major: true,
            factorTags: ["Top20", "PreFVG"], sameWeekResonanceCount: 5
        )
        if case .waiting = PlaybookModelV3Engine.evaluatePendingZoneTouch(pending: pendingShort, currentPrice: 96.2, nowSec: crashReady + 4000) {
            // ok
        } else {
            XCTFail("Price 96.2 below full Supply low (MSB 97.0) must remain waiting")
        }
        if case .touched(let px, let isDeep) = PlaybookModelV3Engine.evaluatePendingZoneTouch(pending: pendingShort, currentPrice: 98.5, nowSec: crashReady + 4100) {
            XCTAssertEqual(px, 98.5, accuracy: 1e-6)
            XCTAssertFalse(isDeep, "98.5 inside [MSB 97, MonH 100] must trigger outer Supply touch immediately")
        } else {
            XCTFail("Intrabar price 98.5 touching full Supply [97, 104] must trigger Scheme B immediately")
        }
        if case .touched(let px, let isDeep) = PlaybookModelV3Engine.evaluatePendingZoneTouch(pending: pendingShort, currentPrice: 101.5, nowSec: crashReady + 4200) {
            XCTAssertEqual(px, 101.5, accuracy: 1e-6)
            XCTAssertTrue(isDeep, "101.5 >= deepRetestPrice 101.2 must flag isDeep")
        } else {
            XCTFail("Intrabar price 101.5 touching deep Supply must trigger Scheme B immediately")
        }
        if case .waiting = PlaybookModelV3Engine.evaluatePendingZoneTouch(pending: pendingShort, currentPrice: 94.8, nowSec: crashReady + 4250) {
            // Mid touch must NOT invalidate before opposite boundary MonL (90)
        } else {
            XCTFail("Price 94.8 touching Mid (95) must remain waiting until opposite boundary MonL (90)")
        }
        if case .invalidated = PlaybookModelV3Engine.evaluatePendingZoneTouch(pending: pendingShort, currentPrice: 89.5, nowSec: crashReady + 4300) {
            // ok
        } else {
            XCTFail("Price reaching opposite boundary MonL 90 before touch must invalidate pending zone")
        }
    }

    func testPlaybookV3RealWorldETH1028SFPAndPEPE1111NeverFalseCancelled() throws {
        let baseStart: Double = 1_793_077_200 // NY Mon 00:00
        let ready: Double = baseStart + 24 * 3600
        let expires: Double = baseStart + 7 * 86_400

        // 1) Real-world ETH 10/28-10/29 SFP Wick Retest (Fig 3):
        //    Sweep peak = 2387.28; post-MSB retest bar wicks to 2391.16 (+0.16% SFP above 2387.28)
        //    and closes strongly bearish at 2359.96 -> MUST trigger .active (Deep 2391), NOT Stopped!
        let wkEth1028 = V19WeekRange(
            weekKey: "2026-10-26", startTime: baseStart, readyTime: ready,
            expiresTime: expires, high: 2368.0, low: 2290.0
        ) // +1.618 = 2368 + 0.618*78 = 2416.2 -> MonH sweep; Supply = [MSB 2350, 2387.28]
        var eth1028: [Candle] = []
        for i in 0..<24 {
            eth1028.append(Candle(time: baseStart + Double(i) * 3600, open: 2330, high: 2355, low: 2305, close: 2335, volume: 100))
        }
        let eth1028Seq: [(Double, Double, Double, Double)] = [
            (2345.80, 2358.68, 2340.00, 2354.44), // 0 inside
            (2354.44, 2367.00, 2352.58, 2356.13), // 1
            (2356.14, 2367.00, 2354.71, 2359.68), // 2
            (2359.68, 2359.81, 2351.09, 2354.59), // 3
            (2354.59, 2356.28, 2351.13, 2351.14), // 4
            (2351.13, 2357.10, 2350.02, 2350.98), // 5 (2/2 Swing Low = 2350.02)
            (2350.98, 2360.49, 2350.98, 2360.21), // 6
            (2360.21, 2387.28, 2360.12, 2371.18), // 7 (sweeps MonH 2368 -> 2387.28!)
            (2371.19, 2372.77, 2365.01, 2372.60), // 8
            (2372.59, 2374.42, 2367.13, 2367.88), // 9
            (2367.88, 2367.88, 2358.00, 2360.55), // 10
            (2360.55, 2361.50, 2334.00, 2338.84), // 11 (breaks MSB 2350.02 -> confirms M1-D!)
            (2338.84, 2345.89, 2321.31, 2335.28), // 12 (dips past Mid 2329 to 2321.31 -> MUST NOT invalidate!)
            (2335.28, 2340.85, 2325.34, 2332.46), // 13
            (2332.46, 2339.87, 2329.70, 2334.00), // 14
            (2333.99, 2340.78, 2325.67, 2334.51), // 15
            (2334.50, 2347.63, 2330.09, 2343.97), // 16
            (2343.98, 2368.66, 2338.25, 2353.95), // 17 (retests Supply)
            (2353.95, 2370.97, 2352.00, 2370.56), // 18
            (2370.57, 2391.16, 2347.00, 2359.96), // 19 (SFP wick 2391.16 +0.16% above 2387.28, closes bearish 2359.96!)
            (2359.96, 2361.48, 2292.25, 2311.11), // 20 (follow-through drop)
        ]
        for (i, b) in eth1028Seq.enumerated() {
            eth1028.append(Candle(time: ready + Double(i) * 3600, open: b.0, high: b.1, low: b.2, close: b.3, volume: 100))
        }
        // Add one closed bar past `expires` so `wkEth1028` is evaluated as a completed historical week
        eth1028.append(Candle(time: expires + 3600, open: 2300, high: 2310, low: 2295, close: 2305, volume: 100))
        var hideExpired = PlaybookV3Settings.default
        hideExpired.showHistoryExpiredZones = false
        let snap1028 = PlaybookModelV3Engine.compute(
            symbol: "ETH-USDT-SWAP", chartPeriod: .h1, evalCandles: eth1028, evalPeriod: .h1,
            weeks: [wkEth1028], settings: hideExpired, isLastEvalBarLive: false
        )
        let ann1028 = try XCTUnwrap(snap1028.annotations.first(where: { !$0.isLong }), "ETH 10/28 SFP must stay visible even when showHistoryExpiredZones=false")
        XCTAssertEqual(ann1028.stage, .active, "SFP +0.16% wick + bearish close must trigger .active, NOT Stopped")
        XCTAssertTrue(ann1028.isDeepRejectConfirmed)
        XCTAssertEqual(ann1028.retestExtremePrice ?? 0, 2391.16, accuracy: 1e-4)
        // Completed historical week Supply box must close compactly +6 bars after entry (1:1 V1 width)
        XCTAssertLessThanOrEqual((ann1028.zoneEndTime ?? 0) - (ann1028.entryTime ?? 0), 6.0 * 3600.0 + 1.0)

        // 2) Real-world PEPE 11/10-11/11 (-35% crash, Fig 4):
        //    Post-confirm bar grazes Mid by 0.09% (0.00000516 vs Mid 0.000005165), then rallies into Supply & dumps!
        let wkPepe = V19WeekRange(
            weekKey: "2026-11-09", startTime: baseStart, readyTime: ready,
            expiresTime: expires, high: 0.00000539, low: 0.00000494
        )
        var pepeBars: [Candle] = []
        for i in 0..<24 {
            pepeBars.append(Candle(time: baseStart + Double(i) * 3600, open: 0.00000512, high: 0.00000530, low: 0.00000500, close: 0.00000514, volume: 100))
        }
        let pepeSeq: [(Double, Double, Double, Double)] = [
            (0.00000528, 0.00000534, 0.00000526, 0.00000530), // 0 inside
            (0.00000530, 0.00000537, 0.00000528, 0.00000534), // 1
            (0.00000534, 0.00000538, 0.00000532, 0.00000536), // 2
            (0.00000536, 0.00000536, 0.00000525, 0.00000530), // 3
            (0.00000530, 0.00000532, 0.00000525, 0.00000528), // 4 (Swing Low = 0.00000525)
            (0.00000528, 0.00000532, 0.00000526, 0.00000531), // 5
            (0.00000530, 0.00000540, 0.00000520, 0.00000532), // 6 (sweeps MonH 0.00000539)
            (0.00000532, 0.00000560, 0.00000531, 0.00000556), // 7
            (0.00000556, 0.00000562, 0.00000520, 0.00000525), // 8 (sweep peak 0.00000562)
            (0.00000525, 0.00000530, 0.00000509, 0.00000518), // 9 (confirms M1-D below MSB)
            (0.00000518, 0.00000531, 0.00000516, 0.00000527), // 10 (low 516 grazes Mid 516.5 -> MUST NOT invalidate!)
            (0.00000527, 0.00000537, 0.00000523, 0.00000533), // 11 (retests Supply)
            (0.00000533, 0.00000533, 0.00000523, 0.00000525), // 12 (bearish rejection)
            (0.00000525, 0.00000552, 0.00000523, 0.00000538), // 13
            (0.00000538, 0.00000538, 0.00000370, 0.00000380), // 14 (-35% crash)
        ]
        for (i, b) in pepeSeq.enumerated() {
            pepeBars.append(Candle(time: ready + Double(i) * 3600, open: b.0, high: b.1, low: b.2, close: b.3, volume: 100))
        }
        let snapPepe = PlaybookModelV3Engine.compute(
            symbol: "PEPE-USDT-SWAP", chartPeriod: .h1, evalCandles: pepeBars, evalPeriod: .h1,
            weeks: [wkPepe], settings: hideExpired, isLastEvalBarLive: false
        )
        let annPepe = try XCTUnwrap(snapPepe.annotations.first(where: { !$0.isLong }), "PEPE 11/11 M1-D must NOT be wiped by Mid graze when showHistoryExpiredZones=false")
        XCTAssertEqual(annPepe.stage, .active)
        XCTAssertFalse(annPepe.msbLabel?.contains("0.0000 ") == true, "PEPE price label must show significant decimals instead of 0.0000, got \(annPepe.msbLabel ?? "nil")")
        XCTAssertTrue(annPepe.msbLabel?.contains("0.000005") == true, "Expected micro-cap precision, got \(annPepe.msbLabel ?? "nil")")
    }

    func testPlaybookV3M1BStructuralClassificationRetestPeakUpgradeLiveOutcomeTerminationAndWatchlistModelFilter() throws {
        let baseStart: Double = 1_796_014_800
        let ready: Double = baseStart + 24 * 3600
        let expires: Double = baseStart + 7 * 86_400

        // 1) M1-B Structural Classification (Fig 2 & Fig 3 BTC 08/25-08/28):
        //    Even when 1H cloud turns green during the rally above MonH, dipping into lower half (< Mid)
        //    WITHOUT breaking MonL leaves untapped downside liquidity -> MUST classify as `.m1b`, NOT `.m1d`!
        let wkB = V19WeekRange(
            weekKey: "2026-08-24", startTime: baseStart, readyTime: ready,
            expiresTime: expires, high: 81_266.0, low: 76_650.0
        ) // Mid = 78_958
        var barsB: [Candle] = []
        for i in 0..<24 {
            barsB.append(Candle(time: baseStart + Double(i) * 3600, open: 78_000, high: 79_500, low: 77_200, close: 78_500, volume: 100))
        }
        let seqB: [(Double, Double, Double, Double)] = [
            (78_500, 78_800, 77_554, 77_900), // dips into lower half (< Mid 78_958) while holding above MonL 76_650!
            (77_900, 79_400, 77_800, 79_200),
            (79_200, 80_400, 79_000, 80_100),
            (80_100, 80_800, 79_900, 80_300),
            (80_300, 80_500, 79_706, 80_100), // 2/2 Swing Low = 79_706
            (80_100, 80_676, 80_000, 80_544),
            (80_544, 81_520, 80_407, 80_476), // sweeps MonH 81_266 (NOT +1.618 84_119) -> green cloud on 1H!
            (80_476, 80_476, 79_400, 79_500), // breaks MSB 79_706 -> confirms M1-B!
        ]
        for (i, b) in seqB.enumerated() {
            barsB.append(Candle(time: ready + Double(i) * 3600, open: b.0, high: b.1, low: b.2, close: b.3, volume: 100))
        }
        var onlyM1B = PlaybookV3Settings.default
        onlyM1B.showM1A = false; onlyM1B.showM1C = false; onlyM1B.showM1D = false
        onlyM1B.showM2A = false; onlyM1B.showM2D = false; onlyM1B.showM3A = false; onlyM1B.showM3B = false
        onlyM1B.showM4A = false; onlyM1B.showM4B = false
        let snapM1B = PlaybookModelV3Engine.compute(
            symbol: "BTC-USDT-SWAP", chartPeriod: .h1, evalCandles: barsB, evalPeriod: .h1,
            weeks: [wkB], settings: onlyM1B, isLastEvalBarLive: false
        )
        let annB = try XCTUnwrap(snapM1B.annotations.first(where: { $0.kind == .m1b }), "Untapped lower-half liquidity before MonH sweep MUST classify as M1-B")
        XCTAssertEqual(annB.kind, .m1b)
        // Radar HUD must be Chinese
        let radarB = try XCTUnwrap(snapM1B.liveRadar)
        XCTAssertTrue(radarB.headline.contains("供应区") || radarB.headline.contains("MSB"), "Radar HUD must use Chinese: \(radarB.headline)")

        // 2) Fig 5 BTC 12/02-12/06 Regression:
        //    - Retest upgrades from early lower graze (60,274) to higher Supply peak wick (60,728.6) before breaking Mid!
        //    - Supply box closes cleanly +6h past entry even on live week (never stretches 5 days across week)!
        //    - Red dashed outcome line terminates cleanly at 41,000 extreme once bounced >=20% to 46,100!
        let wkBtc5 = V19WeekRange(
            weekKey: "2026-11-30", startTime: baseStart, readyTime: ready,
            expiresTime: expires, high: 60_650.0, low: 58_200.0
        ) // Mid = 59_425, V1 Supply low = 60_650 - 0.15*2450 = 60_282.5 -> MSB 60_200 -> zoneLow = 60_282.5
        var btc5: [Candle] = []
        for i in 0..<24 {
            btc5.append(Candle(time: baseStart + Double(i) * 3600, open: 59_500, high: 60_500, low: 58_500, close: 60_100, volume: 100))
        }
        let seq5: [(Double, Double, Double, Double)] = [
            (60_100, 60_500, 60_050, 60_400), // 0 inside
            (60_400, 60_600, 60_350, 60_500), // 1
            (60_500, 60_620, 60_200, 60_550), // 2 (2/2 Swing Low = 60_200)
            (60_550, 60_900, 60_450, 60_850), // 3
            (60_850, 61_485, 60_800, 61_200), // 4 (sweeps MonH -> 61_485)
            (61_200, 61_200, 59_603, 59_838), // 5 (confirms M1-D below MSB 60_200 & > Mid 59_425)
            (59_838, 60_360, 59_750, 60_120), // 6 (early shallow graze 60_360 >= zoneLow 60_282.5)
            (60_120, 60_340, 59_773, 59_894), // 7 (small bearish close -> early retest candidate at 60_360, STILL > Mid!)
            (59_894, 60_728.6, 59_850, 60_063), // 8 (true higher Supply wick 60_728.6!)
            (60_063, 60_063, 59_615, 59_686), // 9 (bearish close -> MUST upgrade Retest anchor to 60_728.6!)
            (59_686, 59_700, 41_000, 41_500), // 10 (waterfall crash to 41,000!)
            (41_500, 46_400, 41_400, 46_100), // 11 (bounces +12% to 46,100 -> >20% retracement off 41,000 extreme!)
        ]
        for (i, b) in seq5.enumerated() {
            btc5.append(Candle(time: ready + Double(i) * 3600, open: b.0, high: b.1, low: b.2, close: b.3, volume: 100))
        }
        let snap5 = PlaybookModelV3Engine.compute(
            symbol: "BTC-USDT-SWAP", chartPeriod: .h1, evalCandles: btc5, evalPeriod: .h1,
            weeks: [wkBtc5], settings: .default, isLastEvalBarLive: false
        )
        let ann5 = try XCTUnwrap(snap5.annotations.first(where: { !$0.isLong }))
        XCTAssertEqual(ann5.retestExtremePrice ?? 0, 60_728.6, accuracy: 1e-3, "Must upgrade Retest anchor from early 60,360 graze to true Supply wick peak 60,728.6")
        XCTAssertEqual(ann5.targetPrice ?? 0, 41_000.0, accuracy: 1e-3, "Red dashed leg must terminate at 41,000 bottom once bounced >=20% to 46,100")
        XCTAssertFalse(ann5.isProjectedTarget, "Terminated extreme target must not remain projected to live 46.1k")
        XCTAssertLessThanOrEqual((ann5.zoneEndTime ?? 0) - (ann5.entryTime ?? 0), 6.0 * 3600.0 + 1.0, "Triggered Supply box must close +6 bars after entry, never drag across week")

        // 3) WatchlistFilterState Playbook V3.0 model + stage + score filtering & backward-compatible decode
        let legacyJSON = Data(#"{"marketScope":"hideStocks","cloudTimeframe":"12H","cloudDirection":"bull","trendlinePosition":"any","sinkNoTrendline":false,"mondayReclaim":"any","mondayReclaimDays":3,"mondayReclaimTf":"12H"}"#.utf8)
        let decodedLegacy = try JSONDecoder().decode(WatchlistFilterState.self, from: legacyJSON)
        XCTAssertEqual(decodedLegacy.marketScope, .hideStocks)
        XCTAssertEqual(decodedLegacy.playbookModel, .any)
        XCTAssertEqual(decodedLegacy.playbookStage, .any)
        XCTAssertEqual(decodedLegacy.playbookMinScore, 0)

        var f = WatchlistFilterState()
        f.playbookModel = .m1c
        f.playbookStage = .watching
        f.playbookMinScore = 60
        XCTAssertTrue(f.isPlaybookActive)
        XCTAssertEqual(f.activeCount, 1)
    }

    func testPlaybookV3CrossLanguageGoldenFixtureParity() throws {
        // Shared JSON golden fixture consumed identically by Python `test_playbook_v3_alerts.py` and Swift `PlaybookModelV3Engine`!
        struct GoldenBar: Decodable {
            let time: Double
            let open: Double
            let high: Double
            let low: Double
            let close: Double
            let volume: Double
        }
        struct GoldenTL: Decodable {
            let a_ms: Double
            let a_price: Double
            let b_ms: Double
            let b_price: Double
            let broken: Bool
        }
        struct GoldenExpected: Decodable {
            let kind: String
            let side: String
            let msb_price: Double
            let zone_low: Double
            let zone_high: Double
            let has_tl4h: Bool
        }
        struct GoldenCase: Decodable {
            let name: String
            let symbol: String
            let week_key: String
            let start_ms: Double
            let ready_ms: Double
            let expires_ms: Double
            let mon_high: Double
            let mon_low: Double
            let upper_1618: Double
            let lower_1618: Double
            let now_ms: Double
            let tl_info: GoldenTL?
            let bars: [GoldenBar]
            let expected: GoldenExpected
        }

        // Resolve repo root relative to this test file (`yoyo/discipline_app/native/SpikeDesktop/SpikeDesktopTests/SpikeDesktopTests.swift`)
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { root.deleteLastPathComponent() }
        let fixtureURL = root.appendingPathComponent("tests/fixtures/playbook_v3_golden_cases.json")
        let data = try Data(contentsOf: fixtureURL)
        let cases = try JSONDecoder().decode([GoldenCase].self, from: data)
        XCTAssertGreaterThanOrEqual(cases.count, 5)

        for c in cases {
            let candles = c.bars.map {
                Candle(time: $0.time / 1000.0, open: $0.open, high: $0.high, low: $0.low, close: $0.close, volume: $0.volume)
            }
            let wk = V19WeekRange(
                weekKey: c.week_key,
                startTime: c.start_ms / 1000.0,
                readyTime: c.ready_ms / 1000.0,
                expiresTime: c.expires_ms / 1000.0,
                high: c.mon_high,
                low: c.mon_low
            )
            var tls: [V19TrendlineRec] = []
            if let tl = c.tl_info {
                tls.append(V19TrendlineRec(
                    seq: 1,
                    startTime: tl.a_ms / 1000.0,
                    aTime: tl.a_ms / 1000.0,
                    aPrice: tl.a_price,
                    bTime: tl.b_ms / 1000.0,
                    bPrice: tl.b_price,
                    bornTime: tl.b_ms / 1000.0,
                    endTime: c.expires_ms / 1000.0,
                    isLive: !tl.broken,
                    isSupport: false
                ))
            }
            let snap = PlaybookModelV3Engine.compute(
                symbol: c.symbol,
                chartPeriod: .h1,
                evalCandles: candles,
                evalPeriod: .h1,
                weeks: [wk],
                trendlines: tls,
                settings: .default,
                isLastEvalBarLive: false
            )
            let ann = try XCTUnwrap(
                snap.annotations.first(where: { $0.kind.rawValue == c.expected.kind }),
                "Golden parity case '\(c.name)' missing expected \(c.expected.kind); got \(snap.annotations.map(\.kind.rawValue))"
            )
            XCTAssertEqual(ann.isLong, c.expected.side == "long", "Case \(c.name) side mismatch")
            XCTAssertEqual(ann.msbPrice ?? 0, c.expected.msb_price, accuracy: 1e-4, "Case \(c.name) msbPrice mismatch")
            XCTAssertEqual(ann.zoneLow ?? 0, c.expected.zone_low, accuracy: 1e-4, "Case \(c.name) zoneLow mismatch")
            XCTAssertEqual(ann.zoneHigh ?? 0, c.expected.zone_high, accuracy: 1e-4, "Case \(c.name) zoneHigh mismatch")
            XCTAssertEqual(ann.has4HTrendlineConfluence, c.expected.has_tl4h, "Case \(c.name) has4HTrendlineConfluence mismatch")
        }
    }

    @MainActor
    func testPlaybookV3WatchlistZoneSortM4M2FilterTradePlanAnd90DayStats() throws {
        // 1) Screener pv3 rich JSON decoding + Watchlist zone-nearest & score sorting + M4-A/M2-A/M2-D filter
        let json = Data("""
        {
          "k": "M1-D", "s": "short", "st": "msb_wait", "sc": 90, "tf": "1H",
          "zl": 100.0, "zh": 102.0, "msb": 99.0, "tl": 1, "btc": 1, "res": 8
        }
        """.utf8)
        let pv3Rich = try JSONDecoder().decode(WatchlistScreenerPlaybookV3.self, from: json)
        XCTAssertEqual(pv3Rich.zoneLow, 100.0)
        XCTAssertEqual(pv3Rich.zoneHigh, 102.0)
        XCTAssertEqual(pv3Rich.msbPrice, 99.0)
        XCTAssertTrue(pv3Rich.isTL4HConfluence)
        XCTAssertTrue(pv3Rich.isBTCAligned)
        XCTAssertEqual(pv3Rich.resonance, 8)

        let store = WorkspaceStore()
        store.screenerItems = [
            "INZONE-USDT-SWAP": WatchlistScreenerEntry(cat: "1", rule: "normal", c12: -1, c4: -1, c1: -1, tl: nil, mr: nil,
                pv3: WatchlistScreenerPlaybookV3(kind: "M1-D", side: "short", stage: "triggered", score: 85, timeframe: "1H", zoneLow: 100, zoneHigh: 102, msbPrice: 98, hasTL4H: 1)),
            "NEAR-USDT-SWAP": WatchlistScreenerEntry(cat: "1", rule: "normal", c12: 1, c4: 1, c1: 1, tl: nil, mr: nil,
                pv3: WatchlistScreenerPlaybookV3(kind: "M4-A", side: "long", stage: "triggered", score: 75, timeframe: "1H", zoneLow: 98, zoneHigh: 99.5, msbPrice: 101)),
            "FAR-USDT-SWAP": WatchlistScreenerEntry(cat: "1", rule: "normal", c12: 1, c4: 1, c1: 1, tl: nil, mr: nil,
                pv3: WatchlistScreenerPlaybookV3(kind: "M2-A", side: "long", stage: "msb_wait", score: 92, timeframe: "1H", zoneLow: 90, zoneHigh: 92, msbPrice: 95)),
            "WATCH-USDT-SWAP": WatchlistScreenerEntry(cat: "1", rule: "normal", c12: -1, c4: -1, c1: -1, tl: nil, mr: nil,
                pv3: WatchlistScreenerPlaybookV3(kind: "M2-D", side: "short", stage: "watching", score: 65, timeframe: "1H", msbPrice: 99.8)),
            "NONE-USDT-SWAP": WatchlistScreenerEntry(cat: "1", rule: "normal", c12: 0, c4: 0, c1: 0, tl: nil, mr: nil, pv3: nil),
        ]
        store.rawQuotesSnapshot = [
            "INZONE-USDT-SWAP": 101.0, // inside [100, 102] -> 0.0%
            "NEAR-USDT-SWAP": 100.0,   // 0.5% above 99.5
            "FAR-USDT-SWAP": 100.0,    // 8.0% above 92
            "WATCH-USDT-SWAP": 100.0,  // tier 1 watching
            "NONE-USDT-SWAP": 100.0,   // no model -> sink to bottom
        ]
        let baseList = ["NONE-USDT-SWAP", "WATCH-USDT-SWAP", "FAR-USDT-SWAP", "NEAR-USDT-SWAP", "INZONE-USDT-SWAP"]

        store.watchlistSortMode = .playbookZoneNearest
        XCTAssertEqual(
            store.applyWatchlistSort(baseList),
            ["INZONE-USDT-SWAP", "NEAR-USDT-SWAP", "FAR-USDT-SWAP", "WATCH-USDT-SWAP", "NONE-USDT-SWAP"]
        )

        store.watchlistSortMode = .playbookScoreDesc
        XCTAssertEqual(
            store.applyWatchlistSort(baseList),
            ["FAR-USDT-SWAP", "INZONE-USDT-SWAP", "NEAR-USDT-SWAP", "WATCH-USDT-SWAP", "NONE-USDT-SWAP"]
        )

        var fM4 = WatchlistFilterState(); fM4.playbookModel = .m4a
        XCTAssertTrue(store.matchesWatchlistFilter("NEAR-USDT-SWAP", filter: fM4))
        XCTAssertFalse(store.matchesWatchlistFilter("INZONE-USDT-SWAP", filter: fM4))

        var fM2A = WatchlistFilterState(); fM2A.playbookModel = .m2a
        XCTAssertTrue(store.matchesWatchlistFilter("FAR-USDT-SWAP", filter: fM2A))

        var fM2D = WatchlistFilterState(); fM2D.playbookModel = .m2d
        XCTAssertTrue(store.matchesWatchlistFilter("WATCH-USDT-SWAP", filter: fM2D))

        // 2) Live radar tradePlan geometry & RR + 90-day multi-week M1 historyStats
        let weekSec = 7.0 * 86_400.0
        let wk1Start: Double = 1_793_595_600.0 // 3 weeks prior
        var weeks: [V19WeekRange] = []
        var bars: [Candle] = []
        for wIdx in 0..<3 {
            let st = wk1Start + Double(wIdx) * weekSec
            let rd = st + 24.0 * 3600.0
            let ex = st + weekSec
            weeks.append(V19WeekRange(weekKey: "2026-W\(wIdx + 1)", startTime: st, readyTime: rd, expiresTime: ex, high: 110.0, low: 100.0))
            for h in 0..<24 {
                bars.append(Candle(time: st + Double(h) * 3600.0, open: 105, high: 109, low: 101, close: 105, volume: 100))
            }
            // Confirmed M1-D sweep + MSB break + retest + dump to 98 (hits both Mid 105 and Opp 100!)
            let seq: [(Double, Double, Double, Double)] = [
                (106.0, 108.0, 105.0, 107.0),
                (107.0, 109.0, 106.0, 108.0),
                (108.0, 109.5, 107.5, 109.0),
                (109.0, 109.8, 107.0, 108.5), // 2/2 Swing Low = 107.0
                (108.5, 109.5, 107.8, 109.2),
                (109.2, 109.9, 108.2, 109.5),
                (109.5, 112.5, 109.0, 110.0), // sweeps MonH
                (110.0, 110.2, 106.2, 106.5), // breaks MSB 107.0 (> Mid 105)
                (106.5, 110.8, 106.0, 108.5), // retests Supply & closes bearish/below bound
                (108.5, 108.8, 106.2, 106.4), // confirms bearish retest
                (106.4, 106.5, 98.0, 99.0),   // hits both Mid (105) and Opp (100)!
            ]
            for (j, b) in seq.enumerated() {
                bars.append(Candle(time: rd + Double(j) * 3600.0, open: b.0, high: b.1, low: b.2, close: b.3, volume: 100))
            }
        }
        let snapHist = PlaybookModelV3Engine.compute(
            symbol: "BTC-USDT-SWAP", chartPeriod: .h1, evalCandles: bars, evalPeriod: .h1,
            weeks: weeks, settings: .default, isLastEvalBarLive: false
        )
        let stats = try XCTUnwrap(snapHist.historyStats, "2+ completed historical M1 triggers must compute 90-day historyStats")
        XCTAssertEqual(stats.sampleCount, 2)
        XCTAssertEqual(stats.hitMidCount, 2)
        XCTAssertEqual(stats.hitOppCount, 2)
        XCTAssertTrue(stats.summaryText.contains("达Mid 100%") && stats.summaryText.contains("达对侧 100%"))

        let liveRadar = try XCTUnwrap(snapHist.liveRadar)
        let plan = try XCTUnwrap(liveRadar.tradePlan, "Active live M1-D radar must provide a geometrically valid tradePlan")
        XCTAssertFalse(plan.isLong)
        XCTAssertGreaterThan(plan.slPrice, plan.entryPrice)
        XCTAssertLessThan(plan.tpPrice, plan.entryPrice)
        XCTAssertGreaterThan(plan.rrRatio, 0.5)
    }
}

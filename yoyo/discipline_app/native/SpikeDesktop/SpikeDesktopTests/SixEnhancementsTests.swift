import XCTest
@testable import SpikeDesktop

final class SixEnhancementsTests: XCTestCase {

    private func makeBar(
        time: Double,
        open: Double,
        high: Double,
        low: Double,
        close: Double,
        volume: Double = 100,
        confirmed: Bool = true
    ) -> Candle {
        Candle(time: time, open: open, high: high, low: low, close: close, volume: volume, confirmed: confirmed)
    }

    // MARK: - 1. Settings Persistence & Forward-Compatible Decoding

    func testSettingsPersistenceMergesMissingNewFields() throws {
        var custom = IndicatorSettings.default
        custom.stochastic.periodK = 14
        custom.stochastic.periodD = 5
        custom.dualMA.shortPeriod = 30

        let raw = try JSONEncoder().encode(custom)
        var obj = try XCTUnwrap(JSONSerialization.jsonObject(with: raw) as? [String: Any])
        // Simulate an older saved blob missing fields in both top-level and nested structs.
        obj.removeValue(forKey: "fanshenV1")
        if var stoch = obj["stochastic"] as? [String: Any] {
            stoch.removeValue(forKey: "upperBand")
            stoch.removeValue(forKey: "lineWidth")
            obj["stochastic"] = stoch
        }
        let legacyData = try JSONSerialization.data(withJSONObject: obj)

        let decoded = try XCTUnwrap(SettingsPersistence.decodeMerged(IndicatorSettings.self, from: legacyData, defaultValue: .default))
        XCTAssertEqual(decoded.stochastic.periodK, 14)
        XCTAssertEqual(decoded.stochastic.periodD, 5)
        XCTAssertEqual(decoded.stochastic.upperBand, StochasticSettings.default.upperBand)
        XCTAssertEqual(decoded.stochastic.lineWidth, StochasticSettings.default.lineWidth)
        XCTAssertEqual(decoded.dualMA.shortPeriod, 30)
        XCTAssertEqual(decoded.fanshenV1, .default)
    }

    func testSettingsPersistenceIsolatesCorruptedSubStruct() throws {
        var custom = IndicatorSettings.default
        custom.dualMA.shortPeriod = 55
        custom.stochastic.periodK = 21

        let raw = try JSONEncoder().encode(custom)
        var obj = try XCTUnwrap(JSONSerialization.jsonObject(with: raw) as? [String: Any])
        // Corrupt one sub-struct with an invalid enum value.
        obj["momentumV1"] = ["maType": "NON_EXISTENT_MA_ENUM"]
        let badData = try JSONSerialization.data(withJSONObject: obj)

        let decoded = try XCTUnwrap(SettingsPersistence.decodeMerged(IndicatorSettings.self, from: badData, defaultValue: .default))
        XCTAssertEqual(decoded.dualMA.shortPeriod, 55, "Healthy sub-struct must survive corruption in sibling")
        XCTAssertEqual(decoded.stochastic.periodK, 21, "Healthy sub-struct must survive corruption in sibling")
        XCTAssertEqual(decoded.momentumV1, .default, "Only the corrupted sub-struct should reset")
    }

    func testFibSettingsBackwardCompatibilityDecodesOteDefaultOn() throws {
        // Legacy FibRetracementSettings JSON without showOteZone / oteColorHex
        let legacyJson = """
        {
          "showTrendline": true,
          "extendMode": "right",
          "lineWidth": 1.2,
          "lineStyle": "dashed",
          "showPrices": false,
          "levels": [
            {"id": "l-705", "ratio": 0.705, "enabled": true, "colorHex": 9803937}
          ]
        }
        """
        let data = try XCTUnwrap(legacyJson.data(using: .utf8))
        let decoded = try JSONDecoder().decode(FibRetracementSettings.self, from: data)
        XCTAssertTrue(decoded.showTrendline)
        XCTAssertEqual(decoded.extendMode, .right)
        XCTAssertEqual(decoded.lineStyle, .dashed)
        XCTAssertFalse(decoded.showPrices)
        XCTAssertTrue(decoded.showOteZone, "Legacy fib drawings should auto-enable OTE zone by default")
        XCTAssertEqual(decoded.oteColorHex, 0xF59E0B)
    }

    func testWorkspaceTabsDecodeSurvivesMissingOverlayFields() throws {
        var ov = ChartOverlayConfig()
        ov.showCloud = false
        ov.showBybitFunding = true
        ov.subPaneHeights[.bybitFunding] = 160

        let ws = PersistedWorkspace(
            tabs: [
                PersistedChartTab(symbol: "ETH-USDT-SWAP", period: CandlePeriod.h8.rawValue, overlay: ov),
                PersistedChartTab(symbol: "SOL-USDT-SWAP", period: CandlePeriod.h4.rawValue, overlay: ChartOverlayConfig()),
            ],
            activeIndex: 1,
            magnetMode: MagnetMode.strong.rawValue,
            stayInDrawingMode: true,
            rightSidebarVisible: false
        )
        let data = try JSONEncoder().encode(ws)
        let decodedTabs = PersistedWorkspace.decodeTabs(from: data)
        XCTAssertEqual(decodedTabs.count, 2)
        XCTAssertEqual(decodedTabs[0].symbol, "ETH-USDT-SWAP")
        XCTAssertEqual(decodedTabs[0].period, "8H")
        XCTAssertFalse(decodedTabs[0].overlay.showCloud)
        XCTAssertTrue(decodedTabs[0].overlay.showBybitFunding)
        XCTAssertEqual(decodedTabs[0].overlay.subPaneHeights[.bybitFunding], 160)
    }

    // MARK: - 2. 8H Period Aggregation

    func testEightHourPeriodAggregationBoundaries() {
        let h4: Double = 14_400
        let day0: Double = 1_767_571_200 // 2026-01-05 00:00:00 UTC (divisible by 28_800)

        let raw4h: [Candle] = [
            // Leading partial bucket (04:00) -> dropped
            makeBar(time: day0 + 1 * h4, open: 90, high: 95, low: 88, close: 92, volume: 10),
            // Complete bucket [08:00, 16:00): 08:00 + 12:00
            makeBar(time: day0 + 2 * h4, open: 100, high: 112, low: 98, close: 108, volume: 50),
            makeBar(time: day0 + 3 * h4, open: 108, high: 115, low: 104, close: 110, volume: 70),
            // Complete bucket [16:00, 24:00): 16:00 + 20:00 (second bar unconfirmed)
            makeBar(time: day0 + 4 * h4, open: 110, high: 120, low: 109, close: 118, volume: 40),
            makeBar(time: day0 + 5 * h4, open: 118, high: 125, low: 111, close: 114, volume: 60, confirmed: false),
            // Trailing single-bar bucket [24:00, 32:00): only 00:00 present -> forming
            makeBar(time: day0 + 6 * h4, open: 114, high: 119, low: 112, close: 117, volume: 25, confirmed: true),
        ]

        let agg = CandleAggregator.aggregate(raw4h, into: .h8)
        XCTAssertEqual(agg.count, 3)

        // Bucket 0: 08:00 UTC
        XCTAssertEqual(agg[0].time, day0 + 2 * h4)
        XCTAssertEqual(agg[0].open, 100)
        XCTAssertEqual(agg[0].high, 115)
        XCTAssertEqual(agg[0].low, 98)
        XCTAssertEqual(agg[0].close, 110)
        XCTAssertEqual(agg[0].volume, 120)
        XCTAssertTrue(agg[0].confirmed)

        // Bucket 1: 16:00 UTC (contains unconfirmed bar -> unconfirmed)
        XCTAssertEqual(agg[1].time, day0 + 4 * h4)
        XCTAssertEqual(agg[1].open, 110)
        XCTAssertEqual(agg[1].high, 125)
        XCTAssertEqual(agg[1].low, 109)
        XCTAssertEqual(agg[1].close, 114)
        XCTAssertEqual(agg[1].volume, 100)
        XCTAssertFalse(agg[1].confirmed)

        // Bucket 2: trailing incomplete 1/2 bar -> kept as forming
        XCTAssertEqual(agg[2].time, day0 + 6 * h4)
        XCTAssertEqual(agg[2].open, 114)
        XCTAssertEqual(agg[2].close, 117)
        XCTAssertFalse(agg[2].confirmed)

        // Native period is identity
        XCTAssertEqual(CandleAggregator.aggregate(raw4h, into: .h4).count, raw4h.count)
    }

    func testQuickPeriodParserSupports8H() {
        XCTAssertEqual(PeriodQuickParser.parse("8h"), .h8)
        XCTAssertEqual(PeriodQuickParser.parse("8H"), .h8)
        XCTAssertEqual(PeriodQuickParser.parse("480"), .h8)
    }

    // MARK: - 3. M2-A Demand Zone Extension

    func testM2ADemandZoneExtendsUntilCloseBreakOrExpiry() {
        let step: Double = 3600
        let t0: Double = 1_767_571_200
        let zoneLow = 100.0
        let expires = t0 + 100 * step

        // Bars 0..5: bar 2 wicks below 100 but closes at 101 (does NOT break); bar 4 closes at 99.5 (breaks!)
        let barsWithBreak: [Candle] = [
            makeBar(time: t0 + 0 * step, open: 102, high: 105, low: 101, close: 104), // confirmIdx = 0
            makeBar(time: t0 + 1 * step, open: 104, high: 108, low: 103, close: 107),
            makeBar(time: t0 + 2 * step, open: 107, high: 107, low: 99.0, close: 101.0), // wick only
            makeBar(time: t0 + 3 * step, open: 101, high: 103, low: 100.2, close: 102.0),
            makeBar(time: t0 + 4 * step, open: 102, high: 102, low: 98.5, close: 99.5), // close break!
            makeBar(time: t0 + 5 * step, open: 99.5, high: 101, low: 97, close: 98),
        ]
        let brokenEnd = PlaybookModelV3Engine.m2aDemandZoneEndTime(
            bars: barsWithBreak, confirmIdx: 0, rangeEndIdx: 5,
            zoneLow: zoneLow, step: step, expiresTime: expires,
            isLiveRange: false, projEndTime: t0 + 17 * step
        )
        XCTAssertEqual(brokenEnd, t0 + 4 * step, "Should stop exactly at the bar that closes below zoneLow")

        // Unbroken historical range extends all the way to expiresTime
        let unbrokenBars = Array(barsWithBreak.prefix(4))
        let histEnd = PlaybookModelV3Engine.m2aDemandZoneEndTime(
            bars: unbrokenBars, confirmIdx: 0, rangeEndIdx: 3,
            zoneLow: zoneLow, step: step, expiresTime: expires,
            isLiveRange: false, projEndTime: t0 + 15 * step
        )
        XCTAssertEqual(histEnd, expires, "Unbroken historical M2-A Demand zone should extend to range expiry")

        // Unbroken live range extends to projEndTime (capped by expiresTime)
        let liveEnd = PlaybookModelV3Engine.m2aDemandZoneEndTime(
            bars: unbrokenBars, confirmIdx: 0, rangeEndIdx: 3,
            zoneLow: zoneLow, step: step, expiresTime: expires,
            isLiveRange: true, projEndTime: t0 + 15 * step
        )
        XCTAssertEqual(liveEnd, t0 + 15 * step)
    }

    // MARK: - 4. Global Bar Replay (Preserve Timestamp on Symbol Switch)

    @MainActor
    func testFreeReplayPreservesCursorAcrossSymbolSwitch() {
        let step: Double = 3600
        let t0: Double = 1_767_571_200
        let btcBars = (0..<20).map { i in
            makeBar(time: t0 + Double(i) * step, open: 100, high: 105, low: 99, close: 103)
        }

        let tab = ChartTabState(symbol: "BTC-USDT-SWAP", period: .h1)
        tab.barReplaySourceCandles = btcBars
        tab.barReplayActive = true
        tab.barReplayPicking = false
        tab.barReplaySpeed = 5.0
        tab.commitBarReplayCut(at: 10, pineScripts: [])
        let expectedCursor = t0 + 11.0 * step
        XCTAssertEqual(tab.barReplayCursorTime, expectedCursor)
        XCTAssertEqual(tab.visibleCandles.count, 11)

        // Switch symbol during replay: replay must remain active with identical cursor & speed,
        // and must NOT flash any stale/future candles while loading.
        tab.setSymbol("ETH-USDT-SWAP")
        XCTAssertEqual(tab.symbol, "ETH-USDT-SWAP")
        XCTAssertTrue(tab.barReplayActive)
        XCTAssertFalse(tab.barReplayPicking)
        XCTAssertEqual(tab.barReplayCursorTime, expectedCursor)
        XCTAssertEqual(tab.barReplaySpeed, 5.0)
        XCTAssertTrue(tab.visibleCandles.isEmpty, "Must not leak old or live bars before new symbol slice arrives")

        // Even if bars only start AFTER cursor (symbol wasn't listed yet), visibleCandles stays empty.
        let futureOnlyBars = (0..<5).map { i in
            makeBar(time: expectedCursor + Double(i + 1) * step, open: 10, high: 11, low: 9, close: 10.5)
        }
        tab.barReplayLoading = false
        tab.barReplaySourceCandles = futureOnlyBars
        XCTAssertTrue(tab.visibleCandles.isEmpty, "Unlisted symbol at replay time must never leak future bars")

        // Clean up background fetch task spawned by setSymbol
        tab.exitBarReplay(pineScripts: [])
    }

    // MARK: - 5. Bybit BTCUSD Funding Rate Alignment & Replay Cutoff

    func testBybitFundingAlignmentAndReplayCutoff() {
        let h4: Double = 14_400
        let t0: Double = 1_767_571_200 // 00:00 UTC

        let records: [BybitFundingRecord] = [
            BybitFundingRecord(time: t0 + 2 * h4, ratePct: 0.0100),  // 08:00 UTC
            BybitFundingRecord(time: t0 + 4 * h4, ratePct: -0.0043), // 16:00 UTC
            BybitFundingRecord(time: t0 + 6 * h4, ratePct: 0.0080),  // next day 00:00 UTC (future under cutoff)
        ]

        let candles: [Candle] = [
            makeBar(time: t0 + 0 * h4, open: 1, high: 2, low: 1, close: 1.5, confirmed: true),  // closes 04:00 (< 08:00 -> NaN)
            makeBar(time: t0 + 1 * h4, open: 1, high: 2, low: 1, close: 1.5, confirmed: true),  // closes 08:00 -> 0.0100
            makeBar(time: t0 + 2 * h4, open: 1, high: 2, low: 1, close: 1.5, confirmed: true),  // closes 12:00 -> 0.0100
            makeBar(time: t0 + 3 * h4, open: 1, high: 2, low: 1, close: 1.5, confirmed: true),  // closes 16:00 -> -0.0043
            makeBar(time: t0 + 4 * h4, open: 1, high: 2, low: 1, close: 1.5, confirmed: false), // forming live -> predicted
        ]

        // Live alignment: rightmost unconfirmed bar uses predicted rate
        let live = BybitFundingAligner.align(
            candles: candles,
            period: .h4,
            records: records,
            predictedRatePct: 0.0084,
            cutoffTime: nil
        )
        XCTAssertTrue(live.values[0].isNaN)
        XCTAssertEqual(live.values[1], 0.0100, accuracy: 1e-9)
        XCTAssertEqual(live.values[2], 0.0100, accuracy: 1e-9)
        XCTAssertEqual(live.values[3], -0.0043, accuracy: 1e-9)
        XCTAssertEqual(live.values[4], 0.0084, accuracy: 1e-9)
        XCTAssertTrue(live.lastIsPredicted)

        // Replay alignment cut off at 12:00 UTC (t0 + 3 * h4): ignores 16:00 settlement & predicted rate
        let replay = BybitFundingAligner.align(
            candles: Array(candles.prefix(3)),
            period: .h4,
            records: records,
            predictedRatePct: 0.0084,
            cutoffTime: t0 + 3 * h4
        )
        XCTAssertTrue(replay.values[0].isNaN)
        XCTAssertEqual(replay.values[1], 0.0100, accuracy: 1e-9)
        XCTAssertEqual(replay.values[2], 0.0100, accuracy: 1e-9)
        XCTAssertFalse(replay.lastIsPredicted)
    }
}

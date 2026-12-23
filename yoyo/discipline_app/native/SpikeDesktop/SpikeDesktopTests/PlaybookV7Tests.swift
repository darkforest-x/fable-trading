import AppKit
import SwiftUI
import XCTest
@testable import SpikeDesktop

final class PlaybookV7Tests: XCTestCase {

    // MARK: - 1. Config Compatibility & All-in-One Mutual Exclusion

    func testLegacyWorkspaceDecodesWithV7DisabledAndPreservesPreferences() throws {
        // Simulate a legacy saved workspace JSON that has no `v7Enabled` or `playbookV7` keys.
        var baseline = ChartOverlayConfig()
        baseline.showCloud = true
        baseline.showMondayFib = true
        baseline.showTrendline = true
        baseline.isPlaybookV3Active = true
        let encoded = try JSONEncoder().encode(baseline)
        var raw = try XCTUnwrap(JSONSerialization.jsonObject(with: encoded) as? [String: Any])
        raw.removeValue(forKey: "v7Enabled")
        let legacyData = try JSONSerialization.data(withJSONObject: raw)

        let cfg = try JSONDecoder().decode(ChartOverlayConfig.self, from: legacyData)
        XCTAssertFalse(cfg.showPlaybookModelsV7)
        XCTAssertTrue(cfg.isPlaybookV3Active)
        XCTAssertTrue(cfg.showCloud)

        let legacySettingsJSON = #"{"cloudV19":{}}"#
        let settings = try JSONDecoder().decode(IndicatorSettings.self, from: Data(legacySettingsJSON.utf8))
        XCTAssertEqual(settings.playbookV7, .default)
        XCTAssertEqual(settings.playbookV7.rangeAlgorithm, .swingBox)
        XCTAssertFalse(settings.playbookV7.fixedH1OnLowerPeriods)
        XCTAssertEqual(settings.playbookV7.rangePeriod(for: .m5), .m5)
        XCTAssertTrue(settings.playbookV7.curatedEdgeOnly)
        XCTAssertFalse(settings.playbookV7.showExperimentalStretchMR)
        XCTAssertFalse(settings.playbookV7.isEnabled(.stretchMR))
        XCTAssertTrue(settings.playbookV7.showRiskRewardRuler)
        XCTAssertTrue(settings.playbookV7.showHTFLevelsOnLTF)
        XCTAssertTrue(settings.playbookV7.showTrendlines4H)
        XCTAssertFalse(settings.playbookV7.showSupportTrendlines4H)
        XCTAssertEqual(PlaybookV7ModelKind.selectableCases.count, 17)
    }

    func testV7AllInOneLegendCollapsesLegacyStudiesAndRestoresOnExit() {
        var cfg = ChartOverlayConfig()
        cfg.showCloud = true
        cfg.showMondayFib = true
        cfg.showTrendline = true
        cfg.showMonthFib = true
        cfg.showPlaybookModelsV4 = true

        cfg.showPlaybookModelsV7 = true
        XCTAssertTrue(cfg.showPlaybookModelsV7)
        XCTAssertFalse(cfg.showPlaybookModelsV6)
        XCTAssertFalse(cfg.showPlaybookModelsV4)
        XCTAssertFalse(cfg.isPlaybookV3Active)
        // Legacy underlying toggles stay untouched so turning V7 off restores them intact.
        XCTAssertTrue(cfg.showCloud)
        XCTAssertTrue(cfg.showMondayFib)
        XCTAssertTrue(cfg.showTrendline)

        // All-in-one legend exposes only the single V7 study row (no fragmented range/cloud/monday rows).
        let studies = cfg.legendStudies(inStrategyReplay: false)
        XCTAssertEqual(studies, [.playbookV7])

        // Strategy replay disables V7 cleanly.
        XCTAssertFalse(cfg.isV7Active(inStrategyReplay: true))
        XCTAssertFalse(cfg.legendStudies(inStrategyReplay: true).contains(.playbookV7))

        // Switching back to V4 clears V7 and restores legacy legend cleanly.
        cfg.showPlaybookModelsV4 = true
        XCTAssertFalse(cfg.showPlaybookModelsV7)
        XCTAssertTrue(cfg.showPlaybookModelsV4)
        XCTAssertTrue(cfg.legendStudies(inStrategyReplay: false).contains(.structureRange))
        XCTAssertTrue(cfg.legendStudies(inStrategyReplay: false).contains(.cloudV19))
    }

    // MARK: - 2. Strict Causality & Zero-Lookahead Range Verification

    func testV7RangeCausalityZeroLookaheadOnRealETH() throws {
        let bars = try loadRealETHHourlyBars()
        XCTAssertGreaterThan(bars.count, 100)

        let fullCutoff = bars.last!.time + CandlePeriod.h1.seconds
        let fullRanges = PlaybookV7RangeEngine.compute(
            candles: bars, period: .h1, cutoffTime: fullCutoff, settings: .default
        )
        let confirmedFull = fullRanges.filter { $0.phase != .provisional }
        XCTAssertFalse(confirmedFull.isEmpty, "Real ETH fixture should yield confirmed V7 ranges")

        // Verify prefix causality: truncating future bars never mutates already-confirmed ranges' geometry or readyTime.
        let sampleCheckpoints = [bars.count / 3, bars.count / 2, (bars.count * 3) / 4]
        for idx in sampleCheckpoints {
            let cut = bars[idx].time + CandlePeriod.h1.seconds
            let prefix = PlaybookV7RangeEngine.compute(
                candles: bars, period: .h1, cutoffTime: cut, settings: .default
            )
            let prefixConfirmed = prefix.filter { $0.phase != .provisional }
            for box in prefixConfirmed {
                XCTAssertLessThanOrEqual(box.readyTime, cut + 1.0)
                if let inv = box.invalidatedAt {
                    XCTAssertLessThanOrEqual(inv, cut + 1.0)
                }
                let match = confirmedFull.first { $0.id == box.id && $0.readyTime == box.readyTime }
                XCTAssertNotNil(match, "Confirmed range \(box.id) at prefix \(idx) must persist identically in full history")
                XCTAssertEqual(match?.high ?? 0, box.high, accuracy: 1e-9)
                XCTAssertEqual(match?.low ?? 0, box.low, accuracy: 1e-9)
                XCTAssertEqual(match?.bodyHigh ?? 0, box.bodyHigh, accuracy: 1e-9)
                XCTAssertEqual(match?.bodyLow ?? 0, box.bodyLow, accuracy: 1e-9)
                XCTAssertEqual(match?.tier, box.tier)
            }
        }
    }

    // MARK: - 3. Fast Rejection Confirmation + Confirmation-Bar Sweep Preservation

    func testFastRejectConfirmsImmediatelyAndPreservesInitialTopSweepForM1D() throws {
        let step = CandlePeriod.h1.seconds
        let baseTime: Double = 1_760_000_000
        var bars: [Candle] = []

        func append(_ o: Double, _ h: Double, _ l: Double, _ c: Double) {
            let t = baseTime + Double(bars.count) * step
            bars.append(Candle(time: t, open: o, high: h, low: l, close: c, volume: 1000, confirmed: true))
        }

        // 15 calm warmup bars around 100..102 (ATR ~ 2)
        for k in 0..<15 {
            let mid = 100.5 + (k % 2 == 0 ? 0.4 : -0.4)
            append(mid - 0.5, mid + 1.0, mid - 1.0, mid + 0.5)
        }
        // Sharp rally breaking 14-bar high by >= 4*ATR (high = 112)
        append(101.0, 112.0, 100.8, 111.2)
        // Two pullback transition bars strictly ABOVE the upcoming 2/2 pivot low (104.0)
        append(111.2, 111.5, 108.5, 109.2)
        append(109.2, 109.6, 106.5, 107.0)
        append(107.0, 107.5, 104.0, 104.8) // genuine 2/2 swing low pivot (left 2 lows: 108.5, 106.5)
        append(104.8, 108.5, 104.6, 107.8) // right flank 1 (valid OHLC: low <= open)
        append(107.8, 109.2, 106.2, 108.8) // right flank 2 -> seed closes ready here (104..112, mid 108)
        // Dip below midpoint so upper retest has seenLowerHalf
        append(108.8, 109.0, 106.5, 107.0)
        // Fast rejection bar: sweeps ABOVE 112.0 to 113.4, then closes strong bearish back at 109.5 inside box!
        let sweepBarIdx = bars.count
        append(111.5, 113.4, 109.0, 109.5)
        // Immediately next bar breaks down below 106.5 (MSB) -> confirms M1 short right away!
        append(109.5, 109.8, 105.2, 105.6)
        append(105.6, 108.0, 104.5, 105.0)

        var settings = PlaybookV7Settings.default
        settings.rangeAlgorithm = .impulse
        settings.curatedEdgeOnly = false
        settings.minMainSpanAtr = 2.0
        settings.minMainBars = 5
        settings.enableFastRejectConfirm = true
        settings.preserveConfirmationSweep = true

        let cutoff = bars.last!.time + step
        let ranges = PlaybookV7RangeEngine.compute(candles: bars, period: .h1, cutoffTime: cutoff, settings: settings)
        let box = try XCTUnwrap(ranges.first { $0.phase != .provisional }, "Fast single-bar rejection should confirm range immediately")
        XCTAssertTrue(box.fastConfirmed)
        XCTAssertEqual(box.readyTime, bars[sweepBarIdx].time + step, accuracy: 1.0)
        XCTAssertNotNil(box.initialSweep, "Confirmation sweep above seed.high must be preserved")
        XCTAssertEqual(box.initialSweep?.isLong, false)
        XCTAssertEqual(box.initialSweep?.sweepPrice ?? 0, 113.4, accuracy: 0.01)

        // Feed into V7 Model Engine: must catch M1-B or M1-D from the preserved confirmation sweep!
        let snap = PlaybookV7ModelEngine.compute(
            symbol: "ETH-USDT-SWAP", period: .h1, candles: bars, ranges: ranges,
            settings: settings, cutoffTime: cutoff
        )
        let shortM1 = snap.annotations.first { $0.kind == .m1d || $0.kind == .m1b }
        XCTAssertNotNil(shortM1, "Preserved top sweep should immediately feed M1 short detection")
        XCTAssertEqual(shortM1?.originPrice ?? 0, 113.4, accuracy: 0.01)
    }

    // MARK: - 4. Main vs Sub Tier Classification & Symmetric ±1.618 Recovery

    func testNarrowBoxIsClassifiedAsSubAndMainRangeSupportsUpper1618Recovery() throws {
        let step = CandlePeriod.h1.seconds
        let baseTime: Double = 1_760_100_000
        var bars: [Candle] = []
        func append(_ o: Double, _ h: Double, _ l: Double, _ c: Double) {
            bars.append(Candle(time: baseTime + Double(bars.count) * step, open: o, high: h, low: l, close: c, volume: 1000, confirmed: true))
        }

        // High volatility warmup (ATR ~ 4)
        for k in 0..<15 {
            let m = 100.0 + (k % 2 == 0 ? 1.0 : -1.0)
            append(m - 1.5, m + 2.0, m - 2.0, m + 1.5)
        }
        // Breakout to 122, pull back with clean 2/2 swing low at 110 (span = 12)
        append(101.0, 122.0, 100.5, 120.5)
        append(120.5, 121.0, 115.0, 116.0)
        append(116.0, 116.5, 112.5, 113.5)
        append(113.5, 114.0, 110.0, 111.0) // genuine 2/2 pivot low (left 2 lows: 115, 112.5)
        append(111.0, 116.0, 111.0, 115.5) // right flank 1
        append(115.5, 118.0, 114.0, 117.0) // right flank 2 -> seed ready (110..122, mid 116)
        append(117.0, 117.2, 113.5, 114.5) // below mid 116
        append(121.5, 122.5, 118.0, 118.5) // fast reject confirmation -> narrow vs high threshold -> Sub

        var subSettings = PlaybookV7Settings.default
        subSettings.rangeAlgorithm = .impulse
        subSettings.minMainSpanAtr = 4.0
        subSettings.minMainBars = 12
        // With showSubRanges = false (default), narrow sub ranges are suppressed.
        let rangesFiltered = PlaybookV7RangeEngine.compute(
            candles: bars, period: .h1, cutoffTime: bars.last!.time + step, settings: subSettings
        )
        XCTAssertTrue(rangesFiltered.filter { $0.phase != .provisional }.isEmpty, "Narrow sub range should be suppressed by default")

        // When explicitly enabled, it is classified as .sub.
        subSettings.showSubRanges = true
        let rangesSub = PlaybookV7RangeEngine.compute(
            candles: bars, period: .h1, cutoffTime: bars.last!.time + step, settings: subSettings
        )
        let subBox = try XCTUnwrap(rangesSub.first { $0.phase != .provisional })
        XCTAssertEqual(subBox.tier, .sub)

        // Now treat as Main range, break UP past 122, sweep +1.618 (122 + 0.618*12 = 129.416), and verify symmetric M1-D recovery!
        append(118.5, 125.0, 118.2, 124.5) // breakout close 1
        append(124.5, 128.0, 124.0, 127.5) // breakout close 2 -> range invalidated upward
        append(127.5, 131.0, 127.2, 130.5) // sweeps +1.618 (129.416) with strong bull momentum -> quietWatch!

        var mainSettings = PlaybookV7Settings.default
        mainSettings.rangeAlgorithm = .impulse
        mainSettings.minMainSpanAtr = 1.5
        mainSettings.minMainBars = 4
        let cutoffWatch = bars.last!.time + step
        let rangesMain = PlaybookV7RangeEngine.compute(candles: bars, period: .h1, cutoffTime: cutoffWatch, settings: mainSettings)
        let mainBox = try XCTUnwrap(rangesMain.first { $0.phase == .broken })
        XCTAssertEqual(mainBox.tier, .main)

        let snapWatch = PlaybookV7ModelEngine.compute(
            symbol: "ETH-USDT-SWAP", period: .h1, candles: bars, ranges: rangesMain,
            settings: mainSettings, cutoffTime: cutoffWatch
        )
        let recWatch = snapWatch.annotations.first { $0.isRecovery && $0.kind == .m1d }
        XCTAssertNotNil(recWatch, "Broken Main range sweeping +1.618 should seed symmetric M1-D recovery")
        XCTAssertEqual(recWatch?.stage, .quietWatch, "Before rejection structure appears, recovery stays quietWatch")
    }

    // MARK: - 5. M3 Zero Retrospective Filtering & Hold-vs-Reclaim Invalidation

    func testM3ShowsWeakHistoricalBreakoutWithoutHindsightFilterAndInvalidatesOnReclaim() {
        let step = CandlePeriod.h1.seconds
        let baseTime: Double = 1_760_200_000
        var bars: [Candle] = []
        func append(_ o: Double, _ h: Double, _ l: Double, _ c: Double) {
            bars.append(Candle(time: baseTime + Double(bars.count) * step, open: o, high: h, low: l, close: c, volume: 1000, confirmed: true))
        }

        // Steady uptrend so EMA20 >= EMA50
        for k in 0..<25 {
            let p = 100.0 + Double(k) * 0.4
            append(p - 0.3, p + 0.6, p - 0.6, p + 0.4)
        }
        let boxStart = bars[15].time
        let boxReady = bars[24].time + step
        let box = PlaybookV7Range(
            highTime: bars[20].time, high: 111.0,
            lowTime: boxStart, low: 105.0,
            bodyHigh: 110.5, bodyLow: 105.5,
            seedReadyTime: boxReady, readyTime: boxReady,
            invalidatedAt: nil, highRetestTime: nil, lowRetestTime: nil,
            fastConfirmed: true, tier: .main, phase: .confirmed,
            formationBars: 10, atrUnit: 1.2, initialSweep: nil
        )
        // Bar 25: strong displacement breakout above 111.0 + 0.35*1.2 = 111.42 (close = 112.5, near high)
        append(110.6, 112.6, 110.5, 112.5)
        // Bar 26: fails immediately and closes BACK inside neckline 111.0 (only +0.1% move -> < 4% old filter!)
        append(112.5, 112.6, 110.0, 110.4)
        // Bar 27: closes lower
        append(110.4, 110.8, 108.5, 109.0)

        var closedBox = box
        closedBox.invalidatedAt = bars.last!.time + step
        closedBox.phase = .broken

        var researchSettings = PlaybookV7Settings.default
        researchSettings.curatedEdgeOnly = false
        let snap = PlaybookV7ModelEngine.compute(
            symbol: "ETH-USDT-SWAP", period: .h1, candles: bars, ranges: [closedBox],
            settings: researchSettings, cutoffTime: bars.last!.time + step
        )
        let m3a = snap.annotations.first { $0.kind == .m3a }
        XCTAssertNotNil(m3a, "Historical failed M3-A must be visible (no retrospective 4% survivorship filter)")
        XCTAssertTrue(m3a?.isInvalidated == true, "Closing back inside neckline must invalidate M3-A immediately")
        XCTAssertEqual(m3a?.stage, .invalidated)
        XCTAssertEqual(m3a?.triggerTime, bars[25].time, "Trigger time must sit on the actual breakout close bar")
    }

    // MARK: - 6. Symmetric M2-C Support Break & Structure x Monday Resonance

    func testSymmetricM2CSupportBreakAndMondayResonanceScoring() {
        let step = CandlePeriod.h1.seconds
        let baseTime: Double = 1_760_300_000
        var bars: [Candle] = []
        func append(_ o: Double, _ h: Double, _ l: Double, _ c: Double) {
            bars.append(Candle(time: baseTime + Double(bars.count) * step, open: o, high: h, low: l, close: c, volume: 1000, confirmed: true))
        }
        for k in 0..<20 {
            let p = 100.0 + Double(k) * 0.2
            append(p - 0.2, p + 0.5, p - 0.5, p + 0.2)
        }
        let readyT = bars[15].time + step
        let box = PlaybookV7Range(
            highTime: bars[14].time, high: 106.0,
            lowTime: bars[6].time, low: 98.0,
            bodyHigh: 105.5, bodyLow: 98.5,
            seedReadyTime: readyT, readyTime: readyT,
            invalidatedAt: nil, highRetestTime: nil, lowRetestTime: nil,
            fastConfirmed: false, tier: .main, phase: .confirmed,
            formationBars: 10, atrUnit: 1.0, initialSweep: nil
        )
        // Ascending 4H support trendline sitting around 103.5
        let supTL = V19TrendlineRec(
            seq: 1, startTime: bars[5].time, aTime: bars[5].time, aPrice: 103.5,
            bTime: bars[15].time, bPrice: 103.5, bornTime: bars[15].time,
            endTime: bars[19].time + 20 * step, isLive: true, isSupport: true
        )
        // Break below support TL 103.5 -> retest 103.4 -> break post low
        append(103.6, 103.8, 102.0, 102.2) // break
        append(102.2, 103.4, 102.1, 102.8) // retest support TL from below
        append(102.8, 103.0, 100.5, 100.8) // micro-MSB break down -> M2-C!

        // NY Monday anchor matching 103.5 to test Structure x Monday resonance bonus
        let matchingWeek = V19WeekRange(
            weekKey: "2026-W42", startTime: baseTime, readyTime: baseTime,
            expiresTime: bars.last!.time + 10 * step, high: 103.5, low: 97.0
        )

        var m2Settings = PlaybookV7Settings.default
        m2Settings.curatedEdgeOnly = false
        let snapNoMacro = PlaybookV7ModelEngine.compute(
            symbol: "ETH-USDT-SWAP", period: .h1, candles: bars, ranges: [box],
            weeks: [], trendlines: [supTL], settings: m2Settings, cutoffTime: bars.last!.time + step
        )
        let snapWithMacro = PlaybookV7ModelEngine.compute(
            symbol: "ETH-USDT-SWAP", period: .h1, candles: bars, ranges: [box],
            weeks: [matchingWeek], trendlines: [supTL], settings: m2Settings, cutoffTime: bars.last!.time + step
        )
        let m2cPlain = snapNoMacro.annotations.first { $0.kind == .m2c }
        let m2cRes = snapWithMacro.annotations.first { $0.kind == .m2c }
        XCTAssertNotNil(m2cPlain, "V7 must detect symmetric support trendline breakdown M2-C")
        XCTAssertNotNil(m2cRes)
        XCTAssertGreaterThan(m2cRes!.score.environment, m2cPlain!.score.environment, "Monday resonance must boost environment score")
        XCTAssertTrue(m2cRes!.score.tags.contains("周一共振"))
    }

    // MARK: - 6b. M1 SlowOut Penalty, 15m Early MSB, & Symmetric M4-C Blowoff Short

    func testM1SlowOutsideAcceptance15mEarlyMSBAndM4CBlowoffShort() {
        let step = CandlePeriod.h1.seconds
        let baseTime: Double = 1_760_400_000
        var bars: [Candle] = []
        func append(_ o: Double, _ h: Double, _ l: Double, _ c: Double) {
            bars.append(Candle(time: baseTime + Double(bars.count) * step, open: o, high: h, low: l, close: c, volume: 1000, confirmed: true))
        }
        // Calm range baseline 100..108
        for k in 0..<18 {
            let p = 104.0 + (k % 2 == 0 ? 1.5 : -1.5)
            append(p - 0.5, p + 1.0, p - 1.0, p + 0.5)
        }
        let readyT = bars[14].time + step
        let box = PlaybookV7Range(
            highTime: bars[10].time, high: 108.0,
            lowTime: bars[6].time, low: 100.0,
            bodyHigh: 107.5, bodyLow: 100.5,
            seedReadyTime: readyT, readyTime: readyT,
            invalidatedAt: nil, highRetestTime: nil, lowRetestTime: nil,
            fastConfirmed: true, tier: .main, phase: .confirmed,
            formationBars: 10, atrUnit: 1.5, initialSweep: nil
        )
        // Bar 18..23: spends 6 consecutive closes ABOVE 108 (slow outside acceptance > maxFastSweepOutsideBars=4)
        append(105.0, 111.5, 104.8, 110.2)
        append(110.2, 111.0, 108.8, 109.5)
        append(109.5, 111.2, 109.0, 110.0)
        append(110.0, 112.0, 109.2, 110.8)
        append(110.8, 111.8, 109.5, 110.4)
        append(110.4, 111.2, 108.5, 109.2)
        // Bar 24: finally reclaims inside 108 and breaks below MSB
        append(109.2, 109.4, 103.5, 104.2)

        var settings = PlaybookV7Settings.default
        settings.curatedEdgeOnly = false
        settings.maxFastSweepOutsideBars = 4
        let snapSlow = PlaybookV7ModelEngine.compute(
            symbol: "ETH-USDT-SWAP", period: .h1, candles: bars, ranges: [box],
            settings: settings, cutoffTime: bars.last!.time + step
        )
        let slowM1 = snapSlow.annotations.first { $0.kind == .m1b || $0.kind == .m1d }
        XCTAssertNotNil(slowM1, "Slow outside consolidation reclaim should still be tracked")
        XCTAssertTrue(slowM1?.isSlowOut == true, "6 outside closes > threshold 4 must flag SlowOut")
        XCTAssertTrue(slowM1?.score.tags.contains("SlowOut") == true)

        // Symmetric M4-C (blowoff surge > threshold -> 2/2 bounce low with clean left flanks -> >=30% LH -> breakdown MSB)
        var m4Bars: [Candle] = []
        func app4(_ o: Double, _ h: Double, _ l: Double, _ c: Double) {
            m4Bars.append(Candle(time: baseTime + Double(m4Bars.count) * step, open: o, high: h, low: l, close: c, volume: 1000, confirmed: true))
        }
        for _ in 0..<18 { app4(100.0, 100.8, 99.4, 100.2) }
        let m4Box = PlaybookV7Range(
            highTime: m4Bars[10].time, high: 104.0,
            lowTime: m4Bars[5].time, low: 98.0,
            bodyHigh: 103.5, bodyLow: 98.5,
            seedReadyTime: m4Bars[14].time + step, readyTime: m4Bars[14].time + step,
            invalidatedAt: nil, highRetestTime: nil, lowRetestTime: nil,
            fastConfirmed: true, tier: .main, phase: .confirmed,
            formationBars: 10, atrUnit: 1.4, initialSweep: nil
        )
        // Parabolic blowoff surge +16% to 116.0 (idx 18)
        app4(100.2, 116.0, 100.0, 115.0)
        // Two pullback bars strictly ABOVE upcoming 2/2 swing low 107.0
        app4(115.0, 115.4, 111.5, 112.0) // idx 19
        app4(112.0, 112.5, 109.5, 110.2) // idx 20
        app4(110.2, 110.6, 107.0, 108.0) // idx 21 -> genuine 2/2 pivot low (left 2 lows: 111.5, 109.5)
        app4(108.0, 111.5, 107.8, 111.0) // idx 22 -> right flank 1
        app4(111.0, 113.5, 110.0, 112.8) // idx 23 -> right flank 2 confirms 2/2 pivot low & sets LH 113.5 >= 30% retrace
        app4(112.8, 113.0, 109.0, 109.5) // idx 24
        app4(109.5, 109.8, 105.0, 105.5) // idx 25 -> closes < 107.0 -> M4-C confirmed!

        let snapM4C = PlaybookV7ModelEngine.compute(
            symbol: "ETH-USDT-SWAP", period: .h1, candles: m4Bars, ranges: [m4Box],
            settings: settings, cutoffTime: m4Bars.last!.time + step
        )
        let m4c = snapM4C.annotations.first { $0.kind == .m4c }
        XCTAssertNotNil(m4c, "V7 must detect symmetric blowoff climax M4-C short")
        XCTAssertEqual(m4c?.isLong, false)
    }

    func testSingleBarWindowWithBtcBenchmarkDoesNotCrash() {
        // Reproduces real-world crash when a non-BTC symbol with BTC benchmark has a 1-bar window (r0 == r1).
        let step = CandlePeriod.h1.seconds
        let baseTime: Double = 1_760_500_000
        var ethBars: [Candle] = []
        var btcBars: [Candle] = []
        for k in 0..<20 {
            let t = baseTime + Double(k) * step
            ethBars.append(Candle(time: t, open: 1500, high: 1510, low: 1490, close: 1505, volume: 1000, confirmed: true))
            btcBars.append(Candle(time: t, open: 45000, high: 45200, low: 44800, close: 45100, volume: 1000, confirmed: true))
        }
        let lastBar = ethBars.last!
        let oneBarBox = PlaybookV7Range(
            highTime: ethBars[10].time, high: 1515,
            lowTime: ethBars[5].time, low: 1485,
            bodyHigh: 1510, bodyLow: 1490,
            seedReadyTime: lastBar.time, readyTime: lastBar.time,
            invalidatedAt: lastBar.time + step, highRetestTime: nil, lowRetestTime: nil,
            fastConfirmed: true, tier: .main, phase: .broken,
            formationBars: 10, atrUnit: 15, initialSweep: nil
        )
        let snap = PlaybookV7ModelEngine.compute(
            symbol: "ETH-USDT-SWAP", period: .h1, candles: ethBars, ranges: [oneBarBox],
            btcH1Candles: btcBars, settings: .default, cutoffTime: lastBar.time + step
        )
        XCTAssertFalse(snap.fingerprint.isEmpty)
    }

    func testM4BDoesNotTriggerWithoutPriorFlushAndLabelsOmitUnvalidatedScore() {
        let step = CandlePeriod.h1.seconds
        let baseTime: Double = 1_760_600_000
        var ethBars: [Candle] = []
        var btcBars: [Candle] = []
        for k in 0..<25 {
            let t = baseTime + Double(k) * step
            // Mild sideways ETH inside box (no flush below box.low = 1480), BTC mildly bearish
            let ethC = k < 22 ? 1500.0 : 1506.0
            ethBars.append(Candle(time: t, open: ethC - 1, high: ethC + 3, low: ethC - 3, close: ethC, volume: 1000, confirmed: true))
            let btcC = 46000.0 - Double(k) * 40.0
            btcBars.append(Candle(time: t, open: btcC + 20, high: btcC + 50, low: btcC - 50, close: btcC, volume: 1000, confirmed: true))
        }
        let box = PlaybookV7Range(
            highTime: ethBars[10].time, high: 1520,
            lowTime: ethBars[5].time, low: 1480,
            bodyHigh: 1515, bodyLow: 1485,
            seedReadyTime: ethBars[14].time + step, readyTime: ethBars[14].time + step,
            invalidatedAt: nil, highRetestTime: nil, lowRetestTime: nil,
            fastConfirmed: true, tier: .main, phase: .confirmed,
            formationBars: 10, atrUnit: 6, initialSweep: nil
        )
        var m4bSettings = PlaybookV7Settings.default
        m4bSettings.curatedEdgeOnly = false
        let snap = PlaybookV7ModelEngine.compute(
            symbol: "ETH-USDT-SWAP", period: .h1, candles: ethBars, ranges: [box],
            btcH1Candles: btcBars, settings: m4bSettings, cutoffTime: ethBars.last!.time + step
        )
        XCTAssertFalse(snap.annotations.contains { $0.kind == .m4b }, "M4-B must not fire without prior volatility flush below range low")
        for ann in snap.annotations {
            XCTAssertFalse(ann.originLabel.contains("["), "Chart pill must not display unvalidated numeric score")
        }
    }

    func testCrossFamilyDeduplicationMergesM2IntoM1AndSuppressesRedundantM3() {
        let step = CandlePeriod.h1.seconds
        let t0: Double = 1_760_700_000
        let emptyScore = PlaybookV7Score.make(geometry: 0, environment: 0, reasons: [], tags: [])

        func makeAnn(kind: PlaybookV7ModelKind, isLong: Bool, originOffset: Int, triggerOffset: Int) -> PlaybookV7Annotation {
            PlaybookV7Annotation(
                rangeKey: "r1", rangeTier: .main, isLiveRange: false,
                kind: kind, isLong: isLong, stage: .confirmed,
                badgeText: kind.rawValue,
                originTime: t0 + Double(originOffset) * step, originPrice: 1410,
                originLabel: kind.rawValue,
                triggerTime: t0 + Double(triggerOffset) * step, triggerPrice: 1385,
                triggerLabel: kind.rawValue,
                msbStartTime: nil, msbEndTime: nil, msbPrice: nil, msbLabel: nil,
                msbDashed: false, is15mMSB: false,
                zoneStartTime: nil, zoneEndTime: nil, zoneLow: nil, zoneHigh: nil, zoneLabel: nil, isDemandZone: isLong,
                preSweepFVG: nil, displacementFVG: nil,
                retestTime: nil, retestPrice: nil, retestLabel: nil,
                targetTime: nil, targetPrice: nil, targetLabel: nil,
                movePct: 0.0, outsideCloseCount: 1, isSlowOut: false, isRecovery: false,
                isInvalidated: false, statusNote: "", score: emptyScore
            )
        }

        let m1b = makeAnn(kind: .m1b, isLong: false, originOffset: 10, triggerOffset: 12)
        let m2d = makeAnn(kind: .m2d, isLong: false, originOffset: 9, triggerOffset: 11)
        let m3b = makeAnn(kind: .m3b, isLong: false, originOffset: 14, triggerOffset: 18)
        let m1c = makeAnn(kind: .m1c, isLong: true, originOffset: 19, triggerOffset: 22)

        let deduped = PlaybookV7ModelEngine.deduplicateCrossFamily([m3b, m2d, m1b, m1c], step: step)
        XCTAssertEqual(deduped.count, 2, "M2-D folds into M1-B+TL and redundant M3-B is suppressed, while opposite-direction M1-C stays")
        XCTAssertEqual(deduped[0].kind, .m1b)
        XCTAssertEqual(deduped[0].originLabel, "M1-B+TL")
        XCTAssertTrue(deduped[0].score.tags.contains("TL4H"))
        XCTAssertEqual(deduped[1].kind, .m1c)
    }

    func testRangeEngineRejectsWeakFastBounceAndBreaksOnThreeOutsideCloses() throws {
        let step = CandlePeriod.h1.seconds
        let baseTime: Double = 1_760_800_000
        var bars: [Candle] = []
        func append(_ o: Double, _ h: Double, _ l: Double, _ c: Double) {
            bars.append(Candle(time: baseTime + Double(bars.count) * step, open: o, high: h, low: l, close: c, volume: 1000, confirmed: true))
        }

        // Calm warmup around 100 (ATR ~ 2)
        for k in 0..<15 {
            let m = 100.5 + (k % 2 == 0 ? 0.4 : -0.4)
            append(m - 0.5, m + 1.0, m - 1.0, m + 0.5)
        }
        // Breakout rally to 114, then clean 2/2 swing low at 104 (span = 10, ~10%)
        append(101.0, 114.0, 100.8, 113.0)
        append(113.0, 113.2, 109.5, 110.2)
        append(110.2, 110.5, 107.0, 107.8)
        append(107.8, 108.2, 104.0, 105.0) // 2/2 low pivot
        append(105.0, 109.5, 104.8, 108.8) // right flank 1
        append(108.8, 110.2, 106.5, 109.6) // right flank 2 -> seed ready (104..114, mid 109)
        append(109.6, 109.8, 107.0, 107.5) // below mid

        // Weak dead-cat rejection near high 114: closes at 113.2 (only 8% of span < 22% threshold) -> must NOT fast-confirm!
        append(113.5, 114.4, 112.9, 113.2)
        var s = PlaybookV7Settings.default
        s.rangeAlgorithm = .impulse
        s.minMainSpanAtr = 2.0
        s.minMainBars = 5
        let afterWeak = PlaybookV7RangeEngine.compute(
            candles: bars, period: .h1, cutoffTime: bars.last!.time + step, settings: s
        ).filter { $0.phase != .provisional }
        XCTAssertTrue(afterWeak.isEmpty, "Weak 8% dead-cat rejection must not fast-confirm a range")

        // Now deliver a decisive rejection closing at 110.6 (34% of span >= 22%) -> confirms main range!
        append(113.2, 114.2, 110.2, 110.6)
        let afterStrong = PlaybookV7RangeEngine.compute(
            candles: bars, period: .h1, cutoffTime: bars.last!.time + step, settings: s
        ).filter { $0.phase != .provisional }
        let confirmedBox = try XCTUnwrap(afterStrong.first)
        XCTAssertTrue(confirmedBox.fastConfirmed)
        XCTAssertNil(confirmedBox.invalidatedAt)

        // Now drift outside 104 with 3 consecutive shallow closes (each only 0.25 below 104, < 0.35*ATR) -> 3rd close must break!
        append(105.0, 105.2, 103.6, 103.75)
        append(103.75, 104.0, 103.5, 103.70)
        let afterTwo = PlaybookV7RangeEngine.compute(
            candles: bars, period: .h1, cutoffTime: bars.last!.time + step, settings: s
        ).filter { $0.phase != .provisional }
        XCTAssertNil(afterTwo.first?.invalidatedAt, "Two shallow closes should still allow reclaim")

        let thirdBreakBarIdx = bars.count
        append(103.70, 103.9, 103.4, 103.65)
        let afterThree = PlaybookV7RangeEngine.compute(
            candles: bars, period: .h1, cutoffTime: bars.last!.time + step, settings: s
        ).filter { $0.phase != .provisional }
        XCTAssertEqual(afterThree.first?.invalidatedAt ?? 0, bars[thirdBreakBarIdx].time + step, accuracy: 1.0,
                       "Three consecutive outside closes must invalidate range immediately")
    }

    func testSwingBox5mDetectsHorizontalRangeWithoutViolentSpikeAndStaysCausal() throws {
        // Synthesize a clean horizontal 5m consolidation (no 4xATR spike needed):
        // mild drift -> SH1 ~ 102.0 -> SL1 ~ 100.0 (2% box) -> SH2 ~ 101.9 -> pullback inside box
        let step = CandlePeriod.m5.seconds
        let baseTime: Double = 1_760_900_000
        var bars: [Candle] = []
        func append(_ o: Double, _ h: Double, _ l: Double, _ c: Double) {
            bars.append(Candle(time: baseTime + Double(bars.count) * step, open: o, high: h, low: l, close: c, volume: 500, confirmed: true))
        }

        // 22 calm warmup bars around 101.0 (5m ATR ~ 0.35)
        for k in 0..<22 {
            let m = 101.0 + (k % 2 == 0 ? 0.12 : -0.12)
            append(m - 0.08, m + 0.18, m - 0.18, m + 0.08)
        }
        // Build SH1 at ~102.0 (with 4-bar flanks on both sides)
        let wave1: [(Double, Double, Double, Double)] = [
            (101.1, 101.4, 101.0, 101.3),
            (101.3, 101.6, 101.2, 101.5),
            (101.5, 101.8, 101.4, 101.7),
            (101.7, 102.05, 101.6, 101.9), // SH1
            (101.9, 101.95, 101.5, 101.6),
            (101.6, 101.7, 101.2, 101.3),
            (101.3, 101.4, 100.8, 100.9),
            (100.9, 101.0, 100.4, 100.5),
            (100.5, 100.6, 100.0, 100.2),  // SL1 (low=100.0)
            (100.2, 100.55, 100.15, 100.45),
            (100.45, 100.80, 100.35, 100.70),
            (100.70, 101.05, 100.55, 100.95),
            (100.95, 101.35, 100.85, 101.25),
            (101.25, 101.70, 101.15, 101.60),
            (101.60, 101.98, 101.55, 101.85), // SH2 aligned with SH1 (within 22% tol, spanBars = 17 >= 16)
            (101.85, 101.90, 101.5, 101.55),
            (101.55, 101.65, 101.25, 101.35),
            (101.35, 101.45, 101.05, 101.15),
            (101.15, 101.25, 100.95, 101.10) // 4th right flank confirms SH2 & closes >= 20% below 102.05
        ]
        for (o, h, l, c) in wave1 { append(o, h, l, c) }
        // Continue oscillating cleanly inside box
        for k in 0..<8 {
            let m = 101.0 + (k % 2 == 0 ? 0.25 : -0.25)
            append(m - 0.1, m + 0.2, m - 0.2, m + 0.1)
        }

        let fullCutoff = bars.last!.time + step
        let full = PlaybookV7RangeEngine.compute(candles: bars, period: .m5, cutoffTime: fullCutoff, settings: .default)
        let confirmed = full.filter { $0.phase != .provisional }
        let box = try XCTUnwrap(confirmed.first, "SwingBox must detect clean 5m horizontal box without needing a 4xATR spike")
        XCTAssertEqual(box.high, 102.05, accuracy: 0.01)
        XCTAssertEqual(box.low, 100.0, accuracy: 0.01)
        XCTAssertEqual(box.tier, .main)

        // Strict prefix causality check on 5m SwingBox
        let earlyCutoff = box.readyTime
        let prefix = PlaybookV7RangeEngine.compute(candles: bars, period: .m5, cutoffTime: earlyCutoff, settings: .default)
            .filter { $0.phase != .provisional }
        XCTAssertEqual(prefix.count, 1)
        XCTAssertEqual(prefix[0].high, box.high, accuracy: 1e-9)
        XCTAssertEqual(prefix[0].low, box.low, accuracy: 1e-9)
        XCTAssertEqual(prefix[0].readyTime, box.readyTime, accuracy: 1e-9)
    }

    func testCuratedTL4HL3RequiresBtc4hGreenCloudAndEmits2R3RRuler() throws {
        let step = CandlePeriod.h1.seconds
        let baseTime: Double = 1_760_000_000 - (1_760_000_000.truncatingRemainder(dividingBy: 14400))
        var ethBars: [Candle] = []
        var btcBullBars: [Candle] = []
        var btcBearBars: [Candle] = []

        // 80 1H bars (= 20 4H bars): ETH trends mildly up (green cloud), BTC bull vs BTC bear
        for k in 0..<80 {
            let t = baseTime + Double(k) * step
            let p = k < 78 ? (1400.0 + Double(k) * 0.6) : (k == 78 ? 1446.0 : 1468.0)
            ethBars.append(Candle(time: t, open: p - 3, high: p + 5, low: p - 6, close: p, volume: 1000, confirmed: true))
            let bpBull = 40000.0 + Double(k) * 120.0
            btcBullBars.append(Candle(time: t, open: bpBull - 50, high: bpBull + 100, low: bpBull - 100, close: bpBull, volume: 1000, confirmed: true))
            let bpBear = 50000.0 - Double(k) * 120.0
            btcBearBars.append(Candle(time: t, open: bpBear + 50, high: bpBear + 100, low: bpBear - 100, close: bpBear, volume: 1000, confirmed: true))
        }
        // Descending 4H resistance line sitting at 1455 on bar 78 and 1454 on bar 79 (no active structure box!)
        let resTL = V19TrendlineRec(
            seq: 1, startTime: ethBars[20].time, aTime: ethBars[20].time, aPrice: 1513.0,
            bTime: ethBars[60].time, bPrice: 1473.0, bornTime: ethBars[60].time,
            endTime: ethBars[79].time + 24 * step, isLive: true, isSupport: false
        )
        let cutoff = ethBars.last!.time + step

        // With BTC 4H RED cloud: must NOT fire TL4H-L3
        let snapBear = PlaybookV7ModelEngine.compute(
            symbol: "ETH-USDT-SWAP", period: .h1, candles: ethBars, ranges: [],
            trendlines: [resTL], btcH1Candles: btcBearBars, settings: .default, cutoffTime: cutoff
        )
        XCTAssertFalse(snapBear.annotations.contains { $0.kind == .tl4hBreak }, "TL4H-L3 must not fire when BTC 4H cloud is bearish")

        // With BTC 4H GREEN cloud: must fire box-free TL4H-L3 with exact SL / 2R / 3R ruler
        let snapBull = PlaybookV7ModelEngine.compute(
            symbol: "ETH-USDT-SWAP", period: .h1, candles: ethBars, ranges: [],
            trendlines: [resTL], btcH1Candles: btcBullBars, settings: .default, cutoffTime: cutoff
        )
        let tlAnn = try XCTUnwrap(snapBull.annotations.first { $0.kind == .tl4hBreak })
        XCTAssertTrue(tlAnn.isValidatedEdge)
        let entry = try XCTUnwrap(tlAnn.entryPrice)
        let sl = try XCTUnwrap(tlAnn.stopLossPrice)
        let t2 = try XCTUnwrap(tlAnn.target2RPrice)
        let t3 = try XCTUnwrap(tlAnn.target3RPrice)
        XCTAssertGreaterThan(entry, sl)
        XCTAssertEqual(t2, entry + 2.0 * (entry - sl), accuracy: 1e-6)
        XCTAssertEqual(t3, entry + 3.0 * (entry - sl), accuracy: 1e-6)
    }

    func testCuratedHTFSniper5mRespects1HCloudAndEmits2R3RRuler() throws {
        let h1Step = CandlePeriod.h1.seconds
        let m5Step = CandlePeriod.m5.seconds
        let baseTime: Double = 1_761_000_000 - (1_761_000_000.truncatingRemainder(dividingBy: h1Step))

        // 60 closed 1H bars in steady uptrend (1H green cloud: EMA20 > EMA50)
        var h1Bars: [Candle] = []
        for k in 0..<60 {
            let p = 1450.0 + Double(k) * 1.0
            h1Bars.append(Candle(time: baseTime + Double(k) * h1Step, open: p - 2, high: p + 4, low: p - 4, close: p, volume: 2000, confirmed: true))
        }
        let activeH1Box = PlaybookV7Range(
            highTime: h1Bars[50].time, high: 1550.0,
            lowTime: h1Bars[40].time, low: 1500.0,
            bodyHigh: 1545.0, bodyLow: 1505.0,
            seedReadyTime: h1Bars[52].time + h1Step, readyTime: h1Bars[52].time + h1Step,
            invalidatedAt: nil, highRetestTime: nil, lowRetestTime: nil,
            fastConfirmed: false, tier: .main, phase: .confirmed,
            formationBars: 14, atrUnit: 8.0, initialSweep: nil
        )

        // Build 30+ 5m bars starting right after h1Bars[58] closes (so h1Ptr >= 58, 1H green cloud & 1H box active)
        let m5Start = h1Bars[59].time
        var m5Bars: [Candle] = []
        func add5(_ o: Double, _ h: Double, _ l: Double, _ c: Double) {
            m5Bars.append(Candle(time: m5Start + Double(m5Bars.count) * m5Step, open: o, high: h, low: l, close: c, volume: 200, confirmed: true))
        }
        for _ in 0..<24 { add5(1506, 1508, 1504, 1506) }
        // Create clean 2/2 5m swing high at 1509.0 (index 14)
        add5(1506, 1507.5, 1505.5, 1507)
        add5(1507, 1508.2, 1506.0, 1507.8)
        add5(1507.8, 1509.0, 1506.5, 1507.5) // SH = 1509.0
        add5(1507.5, 1507.8, 1504.0, 1504.5)
        add5(1504.5, 1505.0, 1501.0, 1501.8) // confirms SH at 1509.0
        // Bar 17: sweeps below 1H box low (1500.0) down to 1495.5, recovers close at 1500.5
        add5(1501.8, 1502.0, 1495.5, 1500.5)
        // Bar 18: strong bullish reclaim breaking above 5m MSB 1509.0 (close 1510.5, risk ~ 1% >= 0.30%)
        add5(1500.5, 1511.5, 1500.2, 1510.5)
        // Follow-through bars
        add5(1510.5, 1525.0, 1510.0, 1523.0)

        let snap = PlaybookV7ModelEngine.compute(
            symbol: "ETH-USDT-SWAP", period: .m5, candles: m5Bars, ranges: [],
            h1Candles: h1Bars, htfRanges: [activeH1Box], settings: .default,
            cutoffTime: m5Bars.last!.time + m5Step
        )
        let sniper = try XCTUnwrap(snap.annotations.first { $0.kind == .htfSniper }, "HTF-Sniper must trigger on 5m sweep-MSB at active 1H support with 1H green cloud")
        XCTAssertTrue(sniper.isLong)
        XCTAssertTrue(sniper.isValidatedEdge)
        XCTAssertGreaterThanOrEqual(sniper.riskPct ?? 0, 0.30)
        let entry = try XCTUnwrap(sniper.entryPrice)
        let sl = try XCTUnwrap(sniper.stopLossPrice)
        XCTAssertEqual(try XCTUnwrap(sniper.target2RPrice), entry + 2.0 * (entry - sl), accuracy: 1e-6)
        XCTAssertEqual(try XCTUnwrap(sniper.target3RPrice), entry + 3.0 * (entry - sl), accuracy: 1e-6)
    }

    @MainActor
    func testRealETH2025July09TL4HL3AppearsWithLongHorizonBtcH4() throws {
        let repoRoot = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
        let ethURL = repoRoot.appendingPathComponent("data/kline_fetched/okx_ETH_USDT_SWAP_1H_9699.csv")
        let btcURL = repoRoot.appendingPathComponent("data/kline_fetched/okx_BTC_USDT_SWAP_1H_9699.csv")
        guard FileManager.default.fileExists(atPath: ethURL.path),
              FileManager.default.fileExists(atPath: btcURL.path) else { return }

        func loadSlice(_ url: URL, from startT: Double, to endT: Double) throws -> [Candle] {
            let text = try String(contentsOf: url, encoding: .utf8)
            var out: [Candle] = []
            for (idx, rawLine) in text.split(whereSeparator: \.isNewline).enumerated() where idx > 0 {
                let cols = rawLine.split(separator: ",")
                guard cols.count >= 6, let rawT = Double(cols[0]),
                      let o = Double(cols[1]), let h = Double(cols[2]),
                      let l = Double(cols[3]), let c = Double(cols[4]),
                      let v = Double(cols[5]) else { continue }
                let t = rawT > 1e12 ? rawT / 1000.0 : rawT
                if t >= startT && t <= endT {
                    out.append(Candle(time: t, open: o, high: h, low: l, close: c, volume: v, confirmed: true))
                }
            }
            return out.sorted { $0.time < $1.time }
        }

        // 2025-05-30 -> 2025-07-14 UTC (covers exact 2025-07-09 breakout with full 4H trendline + BTC 4H EMA50 warmup)
        let startT: Double = 1_748_563_200
        let endT: Double = 1_752_451_200
        let ethH1 = try loadSlice(ethURL, from: startT, to: endT)
        let btcH1 = try loadSlice(btcURL, from: startT, to: endT)
        guard ethH1.count > 200, btcH1.count > 200 else { return }

        // Build native 4H candles for BTC & ETH strictly causally
        func build4H(_ h1: [Candle]) -> [Candle] {
            var buckets: [Int64: [Candle]] = [:]
            for c in h1 {
                let bk = Int64(floor(c.time / 14400.0)) * 14400
                buckets[bk, default: []].append(c)
            }
            return buckets.keys.sorted().compactMap { bk in
                guard let g = buckets[bk], g.count == 4 else { return nil }
                return Candle(
                    time: Double(bk), open: g.first!.open,
                    high: g.map(\.high).max()!, low: g.map(\.low).min()!,
                    close: g.last!.close, volume: g.reduce(0) { $0 + $1.volume }, confirmed: true
                )
            }
        }
        let btcH4 = build4H(btcH1)
        let ethH4 = build4H(ethH1)

        let store = WorkspaceStore()
        store.workspacePersistenceReady = false
        store.rightSidebarVisible = false
        store.indicatorSettings.playbookV7 = .default
        let tab = ChartTabState(symbol: "ETH-USDT-SWAP", period: .h1)
        store.tabs = [tab]
        store.activeTabId = tab.id
        tab.barReplaySourceCandles = ethH1
        tab.h4TrendCandles = ethH4
        tab.btcBenchmarkH4 = btcH4
        tab.overlayConfig.showPlaybookModelsV7 = true
        tab.overlayConfig.playbookHudCollapsed = false
        tab.overlayConfig.indicatorsExpanded = true
        tab.controller.hasInitializedFit = true
        tab.controller.spacing = 6.8

        let cutoff = ethH1.last!.time + 3600.0
        let next = ComputedIndicators.compute(
            candles: ethH1, period: .h1, needMA: false, needCloud: true, maSettings: store.indicatorSettings.dualMA
        )
        tab.indicators = next
        tab.cloudV19 = SpikeCloudV19Engine.compute(
            symbol: tab.symbol, candles: ethH1, period: .h1,
            backendWeeks: [], backendCloudSignals: [], cutoffTime: cutoff
        )
        tab.updatePlaybookV7(
            bars: ethH1, now: cutoff, v19: tab.cloudV19,
            monthRanges: [], cloudSegments: next.cloudSegments
        )

        // Verify TL4H-L3 fires around 2025-07-09 (1751932800..1752192000) with valid SL / 2R / 3R ruler
        let jul09 = tab.playbookModelsV7.annotations.filter {
            $0.kind == .tl4hBreak && ($0.triggerTime ?? 0) >= 1_751_932_800 && ($0.triggerTime ?? 0) <= 1_752_192_000
        }
        XCTAssertFalse(jul09.isEmpty, "ETH 2025-07-09 must fire curated TL4H-L3 with long-horizon BTC 4H green cloud; got \(tab.playbookModelsV7.annotations.map { "\($0.kind.rawValue)@\($0.triggerTime ?? 0)" })")

        // Render native chart screenshot for visual verification
        let frame = NSRect(x: 0, y: 0, width: 1470, height: 827)
        let host = NSHostingView(rootView: MainTerminalView(store: store)
            .environment(\.colorScheme, .dark).frame(width: frame.width, height: frame.height))
        let window = NSWindow(contentRect: frame, styleMask: [.borderless], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        defer { window.close() }
        window.contentView = host
        host.frame = frame
        host.layoutSubtreeIfNeeded()
        window.displayIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.35))
        let bitmap = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: frame))
        host.cacheDisplay(in: frame, to: bitmap)
        let png = try XCTUnwrap(bitmap.representation(using: .png, properties: [:]))
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        let outDir = root.appendingPathComponent("build/V7Review")
        try FileManager.default.createDirectory(at: outDir, withIntermediateDirectories: true)
        try png.write(to: outDir.appendingPathComponent("SPIKE-V7-ETH-20250709.png"))
    }

    func testStretchMRDetectsOversoldLongAndBearResonanceShortWith1R2RRuler() throws {
        let step = CandlePeriod.h1.seconds
        let baseTime: Double = 1_762_000_000 - (1_762_000_000.truncatingRemainder(dividingBy: 14400))

        // 1) Panic oversold drop (> 3.0 * ATR below EMA20 & RSI < 25) followed by bullish reversal close
        var longBars: [Candle] = []
        for k in 0..<58 {
            let t = baseTime + Double(k) * step
            let p = 100.0 + (k % 2 == 0 ? 0.15 : -0.15)
            longBars.append(Candle(time: t, open: p - 0.1, high: p + 0.35, low: p - 0.35, close: p, volume: 1000, confirmed: true))
        }
        // 6 accelerating red bars so RSI drops well below 25 and close drops > 3*ATR below EMA20
        let crashCloses = [98.9, 97.6, 96.2, 94.7, 93.1, 91.5]
        for (idx, cl) in crashCloses.enumerated() {
            let t = baseTime + Double(58 + idx) * step
            let prevC = longBars.last!.close
            longBars.append(Candle(time: t, open: prevC, high: prevC + 0.15, low: cl - 0.25, close: cl, volume: 2500, confirmed: true))
        }
        // Reversal confirmation bar (bullish close > open & close > prev close)
        let revT = baseTime + Double(longBars.count) * step
        longBars.append(Candle(time: revT, open: 91.6, high: 93.3, low: 91.2, close: 93.0, volume: 3000, confirmed: true))
        // Follow-through bar
        let folT = baseTime + Double(longBars.count) * step
        longBars.append(Candle(time: folT, open: 93.0, high: 96.5, low: 92.8, close: 96.0, volume: 2600, confirmed: true))

        // Default settings must NOT fire experimental Stretch-MR (disabled by default after day-cluster audit)
        let snapDefaultOff = PlaybookV7ModelEngine.compute(
            symbol: "SOL-USDT-SWAP", period: .h1, candles: longBars, ranges: [],
            settings: .default, cutoffTime: longBars.last!.time + step
        )
        XCTAssertFalse(snapDefaultOff.annotations.contains { $0.kind == .stretchMR },
                       "Stretch-MR must stay disabled by default unless explicitly opted in")

        // When explicitly enabled, Stretch-MR Long fires with SL >= 1.5% and |24h| <= 20%
        var expSettings = PlaybookV7Settings.default
        expSettings.showExperimentalStretchMR = true
        let snapLong = PlaybookV7ModelEngine.compute(
            symbol: "SOL-USDT-SWAP", period: .h1, candles: longBars, ranges: [],
            settings: expSettings, cutoffTime: longBars.last!.time + step
        )
        let mrLong = try XCTUnwrap(snapLong.annotations.first { $0.kind == .stretchMR && $0.isLong },
                                   "Opted-in Stretch-MR Long must fire with SL >= 1.5% and |24h| <= 20%")
        XCTAssertTrue(mrLong.isValidatedEdge)
        let lEntry = try XCTUnwrap(mrLong.entryPrice)
        let lSL = try XCTUnwrap(mrLong.stopLossPrice)
        let l1R = try XCTUnwrap(mrLong.target1RPrice)
        let l2R = try XCTUnwrap(mrLong.target2RPrice)
        XCTAssertNil(mrLong.target3RPrice)
        XCTAssertEqual(l1R, lEntry + (lEntry - lSL), accuracy: 1e-6)
        XCTAssertEqual(l2R, lEntry + 2.0 * (lEntry - lSL), accuracy: 1e-6)

        // 2) Euphoric overbought spike (> 3.5 * ATR above EMA20 & RSI > 78) + bearish bar + BTC 4H red cloud
        var shortBars: [Candle] = []
        var btcBearH4: [Candle] = []
        for k in 0..<58 {
            let t = baseTime + Double(k) * step
            let p = 100.0 + (k % 2 == 0 ? 0.15 : -0.15)
            shortBars.append(Candle(time: t, open: p - 0.1, high: p + 0.35, low: p - 0.35, close: p, volume: 1000, confirmed: true))
        }
        let pumpCloses = [101.2, 102.6, 104.2, 106.0, 108.0, 110.3]
        for (idx, cl) in pumpCloses.enumerated() {
            let t = baseTime + Double(58 + idx) * step
            let prevC = shortBars.last!.close
            shortBars.append(Candle(time: t, open: prevC, high: cl + 0.3, low: prevC - 0.1, close: cl, volume: 2500, confirmed: true))
        }
        let sRevT = baseTime + Double(shortBars.count) * step
        shortBars.append(Candle(time: sRevT, open: 110.1, high: 110.6, low: 108.0, close: 108.3, volume: 3000, confirmed: true))
        for k in 0..<40 {
            let bt = baseTime - Double(20 * 14400) + Double(k) * 14400.0
            let bp = 95000.0 - Double(k) * 400.0
            btcBearH4.append(Candle(time: bt, open: bp + 100, high: bp + 200, low: bp - 200, close: bp, volume: 5000, confirmed: true))
        }

        let snapShort = PlaybookV7ModelEngine.compute(
            symbol: "AVAX-USDT-SWAP", period: .h1, candles: shortBars, ranges: [],
            btcH4Candles: btcBearH4, settings: expSettings, cutoffTime: shortBars.last!.time + step
        )
        let mrShort = try XCTUnwrap(snapShort.annotations.first { $0.kind == .stretchMR && !$0.isLong },
                                    "Stretch-MR Short must fire on extreme overbought fade")
        XCTAssertTrue(mrShort.isValidatedEdge)
        XCTAssertTrue(mrShort.badgeText.contains("熊市"), "Must tag bear-regime resonance when BTC 4H cloud is red; got \(mrShort.badgeText)")
        XCTAssertTrue(mrShort.score.tags.contains("BTC4H红云共振"))
        let sEntry = try XCTUnwrap(mrShort.entryPrice)
        let sSL = try XCTUnwrap(mrShort.stopLossPrice)
        XCTAssertEqual(try XCTUnwrap(mrShort.target1RPrice), sEntry - (sSL - sEntry), accuracy: 1e-6)
        XCTAssertEqual(try XCTUnwrap(mrShort.target2RPrice), sEntry - 2.0 * (sSL - sEntry), accuracy: 1e-6)
    }

    func testV7MarketScannerUniverseSelectionAndHitRanking() {
        let tickers: [String: OkxSwapTickerInfo] = [
            "BTC-USDT-SWAP": OkxSwapTickerInfo(symbol: "BTC-USDT-SWAP", last: 90000, turnover24hUsdt: 5_000_000_000, change24hPct: 1.5),
            "ETH-USDT-SWAP": OkxSwapTickerInfo(symbol: "ETH-USDT-SWAP", last: 3000, turnover24hUsdt: 2_000_000_000, change24hPct: 2.1),
            "SOL-USDT-SWAP": OkxSwapTickerInfo(symbol: "SOL-USDT-SWAP", last: 150, turnover24hUsdt: 900_000_000, change24hPct: -3.4),
            "USDC-USDT-SWAP": OkxSwapTickerInfo(symbol: "USDC-USDT-SWAP", last: 1.0, turnover24hUsdt: 3_000_000_000, change24hPct: 0.0),
            "AAPL-USDT-SWAP": OkxSwapTickerInfo(symbol: "AAPL-USDT-SWAP", last: 220, turnover24hUsdt: 1_500_000_000, change24hPct: 0.5),
            "PEPE-USDT-SWAP": OkxSwapTickerInfo(symbol: "PEPE-USDT-SWAP", last: 0.00001, turnover24hUsdt: 120_000_000, change24hPct: 8.0),
        ]
        let universe = PlaybookV7MarketScanner.selectUniverse(
            tickers: tickers,
            stockSymbols: ["AAPL-USDT-SWAP"],
            flaggedSymbols: ["PEPE-USDT-SWAP", "AAPL-USDT-SWAP"],
            maxCount: 3
        )
        // Flagged pure-crypto symbol PEPE comes first, followed by top-turnover pure-crypto BTC & ETH (USDC & AAPL excluded).
        XCTAssertEqual(universe, ["PEPE-USDT-SWAP", "BTC-USDT-SWAP", "ETH-USDT-SWAP"])

        // The most recent event is first, regardless of lifecycle state.
        let now = Date().timeIntervalSince1970
        let hWatch = PlaybookV7ScanHit(
            id: "w1", symbol: "BTC-USDT-SWAP", period: .h1, kind: .m1c, isLong: true, stage: .watching,
            status: .watching, statusLabel: "待破 MSB",
            badgeText: "M1-C 监控中", eventTime: now, entryPrice: nil, stopLossPrice: nil,
            target1RPrice: nil, target2RPrice: nil, target3RPrice: nil, riskPct: nil,
            lastPrice: 90000, change24hPct: 1.5, turnover24hUsdt: 5_000_000_000,
            summaryNote: "待破 MSB", tags: []
        )
        let hStopped = PlaybookV7ScanHit(
            id: "s1", symbol: "ETH-USDT-SWAP", period: .h1, kind: .tl4hBreak, isLong: true, stage: .active,
            status: .stoppedOut, statusLabel: "已止损",
            badgeText: "TL4H-L3 多", eventTime: now - 3600, entryPrice: 3000, stopLossPrice: 2920,
            target1RPrice: nil, target2RPrice: 3160, target3RPrice: 3240, riskPct: 2.67,
            lastPrice: 2900, change24hPct: -2.1, turnover24hUsdt: 2_000_000_000,
            summaryNote: "SL -2.7% · 2R 3160 · 3R 3240", tags: []
        )
        let hFresh = PlaybookV7ScanHit(
            id: "f1", symbol: "SOL-USDT-SWAP", period: .h1, kind: .tl4hBreak, isLong: true, stage: .active,
            status: .freshEntry, statusLabel: "可入场",
            badgeText: "TL4H-L3 多", eventTime: now - 600, entryPrice: 150, stopLossPrice: 146.5,
            target1RPrice: nil, target2RPrice: 157.0, target3RPrice: 160.5, riskPct: 2.33,
            lastPrice: 150.5, change24hPct: 2.4, turnover24hUsdt: 900_000_000,
            summaryNote: "SL -2.3% · 2R 157.0 · 3R 160.5", tags: []
        )
        let sorted = PlaybookV7MarketScanner.sortHits([hStopped, hWatch, hFresh])
        XCTAssertEqual(sorted.map(\.id), ["w1", "f1", "s1"])
        XCTAssertTrue(hStopped.isFinished)
        XCTAssertFalse(hFresh.isFinished)

        // Verify post-trigger SL-first lifecycle tracker catches "hit 1R then stopped out" accurately
        let trigT = now - 4 * 3600.0
        let sampleAnn = PlaybookV7Annotation(
            rangeKey: "k", rangeTier: .main, isLiveRange: true, kind: .tl4hBreak, isLong: true, stage: .active,
            badgeText: "TL4H-L3 多", originTime: trigT, originPrice: 98, originLabel: "TL4H-L3 多",
            triggerTime: trigT, triggerPrice: 100, triggerLabel: "TL4H-L3 多",
            msbStartTime: nil, msbEndTime: nil, msbPrice: nil, msbLabel: nil, msbDashed: false, is15mMSB: false,
            zoneStartTime: nil, zoneEndTime: nil, zoneLow: nil, zoneHigh: nil, zoneLabel: nil, isDemandZone: true,
            preSweepFVG: nil, displacementFVG: nil, retestTime: nil, retestPrice: nil, retestLabel: nil,
            targetTime: nil, targetPrice: nil, targetLabel: nil, movePct: 0,
            outsideCloseCount: 0, isSlowOut: false, isRecovery: false, isInvalidated: false, statusNote: nil,
            score: PlaybookV7Score.make(geometry: 0, environment: 0, reasons: [], tags: []),
            entryPrice: 100.0, stopLossPrice: 98.0, target1RPrice: 102.0, target2RPrice: 104.0, target3RPrice: 106.0,
            isValidatedEdge: true
        )
        let barsHit1ThenSL = [
            Candle(time: trigT, open: 99, high: 100.5, low: 98.5, close: 100, volume: 100, confirmed: true),
            Candle(time: trigT + 3600, open: 100, high: 102.6, low: 99.8, close: 101.8, volume: 100, confirmed: true), // > 1R
            Candle(time: trigT + 7200, open: 101.8, high: 102.0, low: 97.5, close: 97.9, volume: 100, confirmed: true), // hits SL
        ]
        let lc1 = PlaybookV7MarketScanner.evaluateLifecycleStatus(ann: sampleAnn, evalBars: barsHit1ThenSL, livePrice: 98.2, period: .h1, nowSec: now)
        XCTAssertEqual(lc1.status, .stoppedOut)
        XCTAssertEqual(lc1.label, "先达1R·已损")

        let barsFresh = [
            Candle(time: trigT, open: 99, high: 100.5, low: 98.5, close: 100, volume: 100, confirmed: true),
            Candle(time: trigT + 3600, open: 100, high: 101.0, low: 99.2, close: 100.6, volume: 100, confirmed: true),
        ]
        let lc2 = PlaybookV7MarketScanner.evaluateLifecycleStatus(ann: sampleAnn, evalBars: barsFresh, livePrice: 100.7, period: .h1, nowSec: trigT + 2 * 3600)
        XCTAssertEqual(lc2.status, .freshEntry)

        // Verify cross-symbol Beta crowding notice fires at >= 3 active same-direction hits in same 4H block
        let c1 = hFresh
        let c2 = PlaybookV7ScanHit(
            id: "f2", symbol: "BTC-USDT-SWAP", period: .h1, kind: .tl4hBreak, isLong: true, stage: .active,
            status: .freshEntry, statusLabel: "可入场", badgeText: "TL4H-L3 多", eventTime: now - 500,
            entryPrice: 90000, stopLossPrice: 88000, target1RPrice: nil, target2RPrice: 94000, target3RPrice: 96000,
            riskPct: 2.2, lastPrice: 90200, change24hPct: 1.5, turnover24hUsdt: 5_000_000_000, summaryNote: "", tags: []
        )
        let c3 = PlaybookV7ScanHit(
            id: "f3", symbol: "AVAX-USDT-SWAP", period: .h1, kind: .tl4hBreak, isLong: true, stage: .active,
            status: .running, statusLabel: "运行中 +0.9R", badgeText: "TL4H-L3 多", eventTime: now - 400,
            entryPrice: 24, stopLossPrice: 23.4, target1RPrice: nil, target2RPrice: 25.2, target3RPrice: 25.8,
            riskPct: 2.5, lastPrice: 24.5, change24hPct: 3.0, turnover24hUsdt: 200_000_000, summaryNote: "", tags: []
        )
        XCTAssertNotNil(PlaybookV7MarketScanner.crowdingWarning(for: [c1, c2, c3]))
    }

    private func sniperHit(_ name: String, close: Double, status: PlaybookV7HitStatus) -> PlaybookV7ScanHit {
        let labels: [PlaybookV7HitStatus: String] = [
            .watching: "待破 MSB", .stoppedOut: "先达1R·已损", .hitTarget: "已达 3R",
            .running: "已过1R (+0.0R)", .freshEntry: "可入场"
        ]
        return PlaybookV7ScanHit(
            id: name, symbol: name + "-USDT-SWAP", period: .m5, kind: .htfSniper, isLong: false,
            stage: status == .watching ? .watching : .active, status: status,
            statusLabel: labels[status] ?? "", badgeText: "狙击空·MonH", eventTime: close - 300,
            entryPrice: 100, stopLossPrice: 101, target1RPrice: 99, target2RPrice: 98, target3RPrice: 97,
            riskPct: 1, lastPrice: 99.5, change24hPct: -1.2, turnover24hUsdt: 100_000,
            summaryNote: "SL -1.0% · 2R 98.00 · 3R 97.00", tags: []
        )
    }

    func testV7CloseClockAndConfirmedCandleRetry() async {
        let close = 1_798_002_000.0
        XCTAssertEqual(PlaybookV7ScanClock.nextClose(after: close - 0.1), close)
        XCTAssertEqual(PlaybookV7ScanClock.nextClose(after: close), close + 300)
        XCTAssertEqual(PlaybookV7ScanClock.nextClose(after: close + 47), close + 300)
        XCTAssertEqual(PlaybookV7ScanClock.nextClose(after: close + 973), close + 1200)
        let pending = Candle(time: close - 300, open: 10, high: 11, low: 9, close: 10, confirmed: false)
        let previous = Candle(time: close - 600, open: 10, high: 11, low: 9, close: 10)
        let missing = await PlaybookV7MarketScanner.confirmedRadarBars(
            period: .m5, closingAt: close, fetch: { [previous, pending] }, retryDelay: .zero
        )
        XCTAssertNil(missing)
        actor Source {
            var count = 0
            func fetch(_ bar: Candle) -> [Candle] {
                count += 1
                var b = bar
                b.confirmed = count > 1
                return [b]
            }
        }
        let source = Source()
        let ready = await PlaybookV7MarketScanner.confirmedRadarBars(
            period: .m5, closingAt: close, fetch: { await source.fetch(pending) }, retryDelay: .zero
        )
        XCTAssertEqual(ready?.first?.confirmed, true)
        let calls = await source.count
        XCTAssertEqual(calls, 2)
        let hourlySource = Source()
        let hourly = Candle(time: close - 3600, open: 10, high: 11, low: 9, close: 10, confirmed: false)
        let h1 = await PlaybookV7MarketScanner.confirmedRadarBars(
            period: .h1, closingAt: close, fetch: { await hourlySource.fetch(hourly) }, retryDelay: .zero
        )
        XCTAssertEqual(h1?.first?.confirmed, true)
        let hourlyCalls = await hourlySource.count
        XCTAssertEqual(hourlyCalls, 2)
    }

    func testV7FirstDiscoverySurvivesRefreshRestartAndArchiving() throws {
        let close = 1_798_002_000.0
        let fresh = sniperHit("XLM", close: close, status: .freshEntry)
        let older = sniperHit("DATA", close: close - 300, status: .hitTarget)
        let stopped = sniperHit("XLM", close: close, status: .stoppedOut)
        let watch = sniperHit("XRP", close: close, status: .watching)
        let legacy = sniperHit("OLD", close: close - 600, status: .running)
        let manual = sniperHit("DOGE", close: close, status: .running)
        let symbols = Set([fresh, older, watch, legacy, manual].map(\.symbol))
        func merge(_ old: [PlaybookV7ScanHit], _ new: [PlaybookV7ScanHit], _ now: Double, _ scheduled: Double?) -> [PlaybookV7ScanHit] {
            PlaybookV7MarketScanner.mergeHistoricalHits(
                existing: old, fresh: new, scannedSymbols: symbols, mode: .sniper5m,
                nowSec: now, scheduledClose: scheduled
            )
        }
        let initial = merge([legacy], [older, fresh, watch, legacy], close + 8.25, close)
        XCTAssertEqual(initial.first { $0.id == "XLM" }?.triggerCloseTime, close)
        XCTAssertEqual(initial.first { $0.id == "XLM" }?.discovery, .live)
        XCTAssertEqual(initial.first { $0.id == "DATA" }?.discovery, .backfill)
        XCTAssertNil(initial.first { $0.id == "XRP" }?.triggerCloseTime)
        XCTAssertNil(initial.first { $0.id == "XRP" }?.discovery)
        XCTAssertNil(initial.first { $0.id == "OLD" }?.firstSeenAt)
        XCTAssertEqual(merge([], [fresh], close + 300, close).first?.discovery, .backfill)
        XCTAssertEqual(merge([], [fresh], close - 1, close).first?.discovery, .backfill)
        let updated = merge(initial, [stopped, manual, older, legacy], close + 70, nil)
        XCTAssertEqual(updated.map(\.id), ["DOGE", "XLM", "DATA", "OLD"])
        XCTAssertEqual(updated.first?.discovery, .backfill)
        XCTAssertEqual(updated[1].status, .stoppedOut)
        XCTAssertEqual(updated[1].firstSeenAt, close + 8.25)
        XCTAssertEqual(updated[1].discovery, .live)
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { PlaybookV7RadarHistoryStore.clear(at: file) }
        PlaybookV7RadarHistoryStore.save(.init(hitsByMode: ["5m": updated.reversed()]), to: file)
        let reloaded = PlaybookV7RadarHistoryStore.load(from: file, nowSec: close + 75)
        XCTAssertEqual(reloaded.hitsByMode["5m"], updated)
        let resumed = merge(try XCTUnwrap(reloaded.hitsByMode["5m"]), [manual, legacy], close + 95, close)
        XCTAssertEqual(resumed.first?.discovery, .backfill)
        XCTAssertNil(resumed.last?.firstSeenAt)
        XCTAssertNil(resumed.last?.discovery)
        let archived = merge(resumed, [], close + 86_400, nil)
        XCTAssertEqual(archived.first?.status, .archived)
        XCTAssertEqual(archived.first?.firstSeenAt, close + 70)
        XCTAssertEqual(archived.first?.discovery, .backfill)
    }

    @MainActor
    func testV7StartupRequiresKnownCryptoCategories() {
        let store = WorkspaceStore()
        store.workspacePersistenceReady = false
        XCTAssertFalse(store.v7HasCryptoCategory("META-USDT-SWAP"))
        store.okxInstrumentCategories = ["META-USDT-SWAP": "3", "NG-USDT-SWAP": "4", "BTC-USDT-SWAP": "1"]
        XCTAssertFalse(store.v7HasCryptoCategory("META-USDT-SWAP"))
        XCTAssertFalse(store.v7HasCryptoCategory("NG-USDT-SWAP"))
        XCTAssertTrue(store.v7HasCryptoCategory("btc-usdt-swap"))
    }

    @MainActor
    func testV7SwitchingModesDoesNotCancelCloseSweep() {
        let store = WorkspaceStore()
        store.workspacePersistenceReady = false
        let close = 1_798_002_000.0
        store.refreshV7MarketScan(mode: .sniper5m, scheduledClose: close)
        store.refreshV7MarketScan(mode: .swing1H)
        store.v7ScanMode = .swing1H
        XCTAssertEqual(store.v7ScanningMode, .swing1H)
        store.v7ScanMode = .sniper5m
        XCTAssertEqual(store.v7ScanningMode, .sniper5m)
        store.clearV7RadarHistory()
        XCTAssertFalse(store.v7Scanning)
        XCTAssertTrue(store.v7HitsByMode.isEmpty)
    }

    @MainActor
    func testV7SniperSidebarChronologicalDiscoveryLabels() throws {
        let close = 1_798_002_000.0
        let store = WorkspaceStore()
        store.workspacePersistenceReady = false
        store.v7ScanMode = .sniper5m
        store.v7LastScannedAt[.sniper5m] = Date()
        store.v7LastUniverseCount[.sniper5m] = 100
        let legacy = sniperHit("ETH", close: close - 900, status: .hitTarget)
        let hits = [
            sniperHit("DATA", close: close - 600, status: .hitTarget),
            sniperHit("TRUMP", close: close - 300, status: .stoppedOut),
            sniperHit("XLM", close: close, status: .running)
        ]
        store.v7HitsByMode[.sniper5m] = PlaybookV7MarketScanner.mergeHistoricalHits(
            existing: [legacy], fresh: hits, scannedSymbols: Set(hits.map(\.symbol)), mode: .sniper5m,
            nowSec: close + 9, scheduledClose: close
        )
        XCTAssertEqual(store.filteredV7ScanHits.map(\.id), ["XLM", "TRUMP", "DATA", "ETH"])
        store.v7ShowFinishedHits = false
        XCTAssertEqual(store.filteredV7ScanHits.map(\.id), ["XLM"])
        store.v7ShowFinishedHits = true
        let frame = NSRect(x: 0, y: 0, width: 264, height: 560)
        let host = NSHostingView(rootView: PlaybookV7RadarPanel(store: store, palette: .dark)
            .background(TerminalPalette.dark.sidebarBg)
            .environment(\.colorScheme, .dark).frame(width: frame.width, height: frame.height))
        let window = NSWindow(contentRect: frame, styleMask: [.borderless], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        defer { window.close() }
        window.contentView = host
        host.frame = frame
        host.layoutSubtreeIfNeeded()
        window.displayIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.2))
        let bitmap = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: frame))
        host.cacheDisplay(in: frame, to: bitmap)
        let png = try XCTUnwrap(bitmap.representation(using: .png, properties: [:]))
        XCTAssertGreaterThan(png.count, 5_000)
        let image = XCTAttachment(data: png, uniformTypeIdentifier: "public.png")
        image.name = "V7-Sniper-264"
        image.lifetime = .keepAlways
        add(image)
    }

    func testV7RadarHistoryMergeAndDiskPersistence() throws {
        let now = Date().timeIntervalSince1970
        let makeHit: (String, String, PlaybookV7HitStatus, String, Double) -> PlaybookV7ScanHit = { id, sym, st, lbl, t in
            PlaybookV7ScanHit(
                id: id, symbol: sym, period: .h1, kind: .tl4hBreak, isLong: true,
                stage: st == .watching ? .watching : .active,
                status: st, statusLabel: lbl, badgeText: "TL4H-L3 多", eventTime: t,
                entryPrice: 100, stopLossPrice: 97, target1RPrice: nil, target2RPrice: 106, target3RPrice: 109,
                riskPct: 3.0, lastPrice: 101, change24hPct: 1.2, turnover24hUsdt: 500_000_000,
                summaryNote: "SL -3.0% · 2R 106", tags: []
            )
        }

        let oldFresh = makeHit("h-update", "SOL-USDT-SWAP", .freshEntry, "可入场", now - 3600)
        let oldStaleWatch = makeHit("h-watch-drop", "ETH-USDT-SWAP", .watching, "待破 MSB", now - 1800)
        let oldFinished3d = makeHit("h-keep-3d", "BTC-USDT-SWAP", .hitTarget, "已达 2R", now - 3.0 * 86_400)
        let oldRunning4d = makeHit("h-archive-4d", "AVAX-USDT-SWAP", .running, "运行中 +0.5R", now - 4.0 * 86_400)
        let oldExpired8d = makeHit("h-drop-8d", "DOGE-USDT-SWAP", .stoppedOut, "已止损", now - 8.0 * 86_400)

        let freshUpdated = makeHit("h-update", "SOL-USDT-SWAP", .stoppedOut, "已止损", now - 3600)
        let freshNew = makeHit("h-new", "LINK-USDT-SWAP", .freshEntry, "可入场", now - 600)

        let merged = PlaybookV7MarketScanner.mergeHistoricalHits(
            existing: [oldFresh, oldStaleWatch, oldFinished3d, oldRunning4d, oldExpired8d],
            fresh: [freshUpdated, freshNew],
            scannedSymbols: ["SOL-USDT-SWAP", "ETH-USDT-SWAP", "LINK-USDT-SWAP"],
            mode: .swing1H,
            nowSec: now
        )
        let byId = Dictionary(uniqueKeysWithValues: merged.map { ($0.id, $0) })
        // Updated status overwrites older record of same ID
        XCTAssertEqual(byId["h-update"]?.status, .stoppedOut)
        // Fresh hit added
        XCTAssertEqual(byId["h-new"]?.status, .freshEntry)
        // Rescanned symbol no longer watching -> pruned
        XCTAssertNil(byId["h-watch-drop"])
        // 3-day-old finished record preserved inside 7-day retention
        XCTAssertEqual(byId["h-keep-3d"]?.status, .hitTarget)
        // 4-day-old active hit past 72h 1H lookback honestly archived into finished drawer
        XCTAssertEqual(byId["h-archive-4d"]?.status, .archived)
        XCTAssertTrue(byId["h-archive-4d"]?.isFinished ?? false)
        // 8-day-old record pruned by 7-day retention window
        XCTAssertNil(byId["h-drop-8d"])

        // Verify disk round-trip and retention pruning on load
        let tmpURL = FileManager.default.temporaryDirectory
            .appendingPathComponent("spike_v7_radar_test_\(UUID().uuidString).json")
        defer { PlaybookV7RadarHistoryStore.clear(at: tmpURL) }

        let payload = PlaybookV7PersistedRadarHistory(
            hitsByMode: [PlaybookV7ScanMode.swing1H.rawValue: [freshNew, oldFinished3d, oldExpired8d]],
            lastScannedAt: [PlaybookV7ScanMode.swing1H.rawValue: now],
            lastUniverseCount: [PlaybookV7ScanMode.swing1H.rawValue: 60]
        )
        PlaybookV7RadarHistoryStore.save(payload, to: tmpURL)
        let loaded = PlaybookV7RadarHistoryStore.load(from: tmpURL, nowSec: now)
        let loadedIds = Set((loaded.hitsByMode[PlaybookV7ScanMode.swing1H.rawValue] ?? []).map(\.id))
        XCTAssertEqual(loadedIds, ["h-new", "h-keep-3d"])
        XCTAssertEqual(loaded.lastUniverseCount[PlaybookV7ScanMode.swing1H.rawValue], 60)

        PlaybookV7RadarHistoryStore.clear(at: tmpURL)
        XCTAssertFalse(FileManager.default.fileExists(atPath: tmpURL.path))
    }

    @MainActor
    func testNativeRenderV7RadarSidebarAndStretchMRRuler() throws {
        let step = CandlePeriod.h1.seconds
        let now = Date().timeIntervalSince1970
        let alignedEnd = floor(now / step) * step
        var bars: [Candle] = []
        for k in 0..<72 {
            let t = alignedEnd - Double(80 - k) * step
            let p = 156.0 + sin(Double(k) * 0.25) * 1.4
            bars.append(Candle(time: t, open: p - 0.35, high: p + 0.65, low: p - 0.65, close: p, volume: 1200, confirmed: true))
        }
        let drop = [153.5, 151.0, 148.2, 145.5, 142.8, 140.4]
        for (idx, cl) in drop.enumerated() {
            let t = alignedEnd - Double(8 - idx) * step
            let prev = bars.last!.close
            bars.append(Candle(time: t, open: prev, high: prev + 0.3, low: cl - 0.45, close: cl, volume: 3200, confirmed: true))
        }
        bars.append(Candle(time: alignedEnd - 2 * step, open: 140.6, high: 144.2, low: 140.0, close: 143.6, volume: 4100, confirmed: true))
        bars.append(Candle(time: alignedEnd - 1 * step, open: 143.6, high: 148.8, low: 143.2, close: 148.2, volume: 3800, confirmed: true))

        let store = WorkspaceStore()
        store.workspacePersistenceReady = false
        store.rightSidebarVisible = true
        store.rightSidebarWidth = 288
        store.activeDockTab = .signals
        store.v7ScanLimit = .top60
        store.v7HitsByMode = [:]
        store.v7LastScannedAt[.swing1H] = Date()
        store.v7LastUniverseCount[.swing1H] = 60
        store.v7ScanMode = .swing1H
        store.v7ShowFinishedHits = true
        store.indicatorSettings.playbookV7.showExperimentalStretchMR = true
        store.v7HitsByMode[.swing1H] = [
            PlaybookV7ScanHit(
                id: "sol-mr", symbol: "SOL-USDT-SWAP", period: .h1, kind: .stretchMR, isLong: true, stage: .active,
                status: .freshEntry, statusLabel: "可入场",
                badgeText: "Stretch-MR 多", eventTime: alignedEnd - 2 * step, entryPrice: 143.6, stopLossPrice: 139.5,
                target1RPrice: 147.7, target2RPrice: 151.8, target3RPrice: nil, riskPct: 2.86,
                lastPrice: 148.2, change24hPct: -4.85, turnover24hUsdt: 920_000_000,
                summaryNote: "SL -2.9% · 1R保本 147.70 · 2R 151.80", tags: ["EMA20<-3ATR", "RSI<25"]
            ),
            PlaybookV7ScanHit(
                id: "eth-tl", symbol: "ETH-USDT-SWAP", period: .h1, kind: .tl4hBreak, isLong: true, stage: .active,
                status: .running, statusLabel: "运行中 +0.9R",
                badgeText: "TL4H-L3 多", eventTime: alignedEnd - 300, entryPrice: 2684.5, stopLossPrice: 2620.0,
                target1RPrice: nil, target2RPrice: 2813.5, target3RPrice: 2878.0, riskPct: 2.40,
                lastPrice: 2684.5, change24hPct: 2.14, turnover24hUsdt: 2_200_000_000,
                summaryNote: "SL -2.4% · 2R 2813.50 · 3R 2878.00", tags: ["TL4H首破", "BTC4H绿云"]
            ),
            PlaybookV7ScanHit(
                id: "doge-w", symbol: "DOGE-USDT-SWAP", period: .h1, kind: .m1c, isLong: true, stage: .watching,
                status: .watching, statusLabel: "待破 MSB",
                badgeText: "M1-C 监控中", eventTime: alignedEnd - 1800, entryPrice: nil, stopLossPrice: nil,
                target1RPrice: nil, target2RPrice: nil, target3RPrice: nil, riskPct: nil,
                lastPrice: 0.1684, change24hPct: 0.82, turnover24hUsdt: 480_000_000,
                summaryNote: "待破 MSB 0.1712 · 防守 0.1631", tags: []
            ),
            PlaybookV7ScanHit(
                id: "ondo-sl", symbol: "ONDO-USDT-SWAP", period: .h1, kind: .stretchMR, isLong: true, stage: .active,
                status: .stoppedOut, statusLabel: "先达1R·已损",
                badgeText: "Stretch-MR 多", eventTime: alignedEnd - 10 * step, entryPrice: 0.1536, stopLossPrice: 0.1500,
                target1RPrice: 0.1572, target2RPrice: 0.1608, target3RPrice: nil, riskPct: 2.34,
                lastPrice: 0.1510, change24hPct: -20.02, turnover24hUsdt: 180_000_000,
                summaryNote: "SL -2.3% · 1R保本 0.1572 · 2R 0.1608", tags: []
            ),
        ]
        store.selectedSource = .v7Scanner
        store.v7SelectedHitId = "sol-mr"

        let tab = ChartTabState(symbol: "SOL-USDT-SWAP", period: .h1)
        tab.indicatorSettings = store.indicatorSettings
        store.tabs = [tab]
        store.activeTabId = tab.id
        tab.barReplaySourceCandles = bars
        tab.overlayConfig.showPlaybookModelsV7 = true
        tab.overlayConfig.playbookHudCollapsed = false
        tab.overlayConfig.indicatorsExpanded = true
        tab.controller.hasInitializedFit = true
        tab.controller.spacing = 9.5

        let cutoff = bars.last!.time + step
        let next = ComputedIndicators.compute(
            candles: bars, period: .h1, needMA: false, needCloud: true, maSettings: store.indicatorSettings.dualMA
        )
        tab.indicators = next
        tab.cloudV19 = SpikeCloudV19Engine.compute(
            symbol: tab.symbol, candles: bars, period: .h1,
            backendWeeks: [], backendCloudSignals: [], cutoffTime: cutoff
        )
        tab.updatePlaybookV7(
            bars: bars, now: cutoff, v19: tab.cloudV19,
            monthRanges: [], cloudSegments: next.cloudSegments
        )
        XCTAssertTrue(tab.playbookModelsV7.annotations.contains { $0.kind == .stretchMR && $0.target1RPrice != nil })

        let frame = NSRect(x: 0, y: 0, width: 1470, height: 827)
        let host = NSHostingView(rootView: MainTerminalView(store: store)
            .environment(\.colorScheme, .dark).frame(width: frame.width, height: frame.height))
        let window = NSWindow(contentRect: frame, styleMask: [.borderless], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        defer { window.close() }
        window.contentView = host
        host.frame = frame
        host.layoutSubtreeIfNeeded()
        window.displayIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.35))

        let bitmap = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: frame))
        host.cacheDisplay(in: frame, to: bitmap)
        let png = try XCTUnwrap(bitmap.representation(using: .png, properties: [:]))
        XCTAssertGreaterThan(png.count, 20_000)

        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        let outDir = root.appendingPathComponent("build/V7Review")
        try FileManager.default.createDirectory(at: outDir, withIntermediateDirectories: true)
        try png.write(to: outDir.appendingPathComponent("SPIKE-V7-RadarAndStretchMR.png"))
    }

    @MainActor
    func testNativeV7RenderOnRealETH5mIfCached() throws {
        let cacheURL = URL(fileURLWithPath: NSHomeDirectory())
            .appendingPathComponent("Library/Caches/com.spike.desktop/candles/ETH-USDT-SWAP_5m.json")
        guard FileManager.default.fileExists(atPath: cacheURL.path) else { return }
        let data = try Data(contentsOf: cacheURL)
        struct WrappedCache: Decodable { let candles: [Candle]? }
        let m5Bars: [Candle]
        if let direct = try? JSONDecoder().decode([Candle].self, from: data) {
            m5Bars = direct.sorted { $0.time < $1.time }
        } else if let wrapped = try? JSONDecoder().decode(WrappedCache.self, from: data), let list = wrapped.candles {
            m5Bars = list.sorted { $0.time < $1.time }
        } else {
            return
        }
        guard m5Bars.count > 200 else { return }

        let store = WorkspaceStore()
        store.workspacePersistenceReady = false
        store.rightSidebarVisible = false
        store.indicatorSettings.playbookV7 = .default
        store.indicatorSettings.playbookV7 = .default
        let tab = ChartTabState(symbol: "ETH-USDT-SWAP", period: .m5)
        store.tabs = [tab]
        store.activeTabId = tab.id
        tab.barReplaySourceCandles = m5Bars
        tab.overlayConfig.showPlaybookModelsV7 = true
        tab.overlayConfig.playbookHudCollapsed = false
        tab.overlayConfig.indicatorsExpanded = true
        tab.controller.hasInitializedFit = true
        tab.controller.spacing = 4.2

        let cutoff = (m5Bars.last?.time ?? 0) + CandlePeriod.m5.seconds
        let next = ComputedIndicators.compute(
            candles: m5Bars, period: .m5, needMA: false, needCloud: true, maSettings: store.indicatorSettings.dualMA
        )
        tab.indicators = next
        tab.cloudV19 = SpikeCloudV19Engine.compute(
            symbol: tab.symbol, candles: m5Bars, period: .m5,
            backendWeeks: [], backendCloudSignals: [], cutoffTime: cutoff
        )
        tab.updatePlaybookV7(
            bars: m5Bars, now: cutoff, v19: tab.cloudV19,
            monthRanges: [], cloudSegments: next.cloudSegments
        )

        let confirmedM5 = tab.playbookModelsV7.ranges.filter { $0.phase != .provisional }
        XCTAssertGreaterThanOrEqual(confirmedM5.count, 5, "Real 8-day ETH 5m cache should yield clean SwingBox ranges")

        let frame = NSRect(x: 0, y: 0, width: 1470, height: 827)
        let host = NSHostingView(rootView: MainTerminalView(store: store)
            .environment(\.colorScheme, .dark).frame(width: frame.width, height: frame.height))
        let window = NSWindow(contentRect: frame, styleMask: [.borderless], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        defer { window.close() }
        window.contentView = host
        host.frame = frame
        host.layoutSubtreeIfNeeded()
        window.displayIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.35))

        let bitmap = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: frame))
        host.cacheDisplay(in: frame, to: bitmap)
        let png = try XCTUnwrap(bitmap.representation(using: .png, properties: [:]))
        XCTAssertGreaterThan(png.count, 15_000)

        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        let outDir = root.appendingPathComponent("build/V7Review")
        try FileManager.default.createDirectory(at: outDir, withIntermediateDirectories: true)
        try png.write(to: outDir.appendingPathComponent("SPIKE-V7-ETH-5m.png"))
    }

    // MARK: - 7. Real ETH Native Terminal Render Verification (V7 All-in-One)

    @MainActor
    func testNativeV7AllInOneRenderOnRealETH() throws {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        let v6ReviewH1 = root.appendingPathComponent("build/V6Review/ETH-1H-range.json")
        let v6ReviewM15 = root.appendingPathComponent("build/V6Review/ETH-15m-range.json")
        let v6ReviewBTCH1 = root.appendingPathComponent("build/V6Review/BTC-1H-models.json")
        let h1Bars = try loadRealETHHourlyBars()
        let m15Bars: [Candle] = FileManager.default.fileExists(atPath: v6ReviewM15.path)
            ? (try JSONDecoder().decode([Candle].self, from: Data(contentsOf: v6ReviewM15)))
            : []
        let btcH1Bars: [Candle] = FileManager.default.fileExists(atPath: v6ReviewBTCH1.path)
            ? (try JSONDecoder().decode([Candle].self, from: Data(contentsOf: v6ReviewBTCH1)))
            : []

        let store = WorkspaceStore()
        store.workspacePersistenceReady = false
        store.rightSidebarVisible = false
        store.indicatorSettings.playbookV7 = .default
        let tab = ChartTabState(symbol: "ETH-USDT-SWAP", period: .h1)
        store.tabs = [tab]
        store.activeTabId = tab.id
        tab.barReplaySourceCandles = h1Bars
        if !m15Bars.isEmpty {
            tab.auxCloudM15Candles = m15Bars
        }
        if !btcH1Bars.isEmpty {
            tab.btcBenchmarkH1 = btcH1Bars
        }
        tab.overlayConfig.showPlaybookModelsV7 = true
        tab.overlayConfig.playbookHudCollapsed = false
        tab.overlayConfig.indicatorsExpanded = true
        tab.controller.hasInitializedFit = true
        tab.controller.spacing = 6.5

        let cutoff = (h1Bars.last?.time ?? 0) + CandlePeriod.h1.seconds
        let next = ComputedIndicators.compute(
            candles: h1Bars, period: .h1, needMA: false, needCloud: true, maSettings: store.indicatorSettings.dualMA
        )
        tab.indicators = next
        tab.cloudV19 = SpikeCloudV19Engine.compute(
            symbol: tab.symbol, candles: h1Bars, period: .h1,
            backendWeeks: [], backendCloudSignals: [], cutoffTime: cutoff
        )
        tab.updatePlaybookV7(
            bars: h1Bars, now: cutoff, v19: tab.cloudV19,
            monthRanges: [], cloudSegments: next.cloudSegments
        )

        XCTAssertFalse(tab.playbookModelsV7.ranges.isEmpty, "V7 should detect structure ranges on real ETH 1H")
        XCTAssertNotNil(tab.playbookModelsV7.liveRadar, "V7 should emit a live radar HUD payload")
        XCTAssertEqual(tab.overlayConfig.legendStudies(inStrategyReplay: false), [.playbookV7])

        // Render full native MainTerminalView and verify crisp PNG generation
        let frame = NSRect(x: 0, y: 0, width: 1470, height: 827)
        let host = NSHostingView(rootView: MainTerminalView(store: store)
            .environment(\.colorScheme, .dark).frame(width: frame.width, height: frame.height))
        let window = NSWindow(contentRect: frame, styleMask: [.borderless], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        defer { window.close() }
        window.contentView = host
        host.frame = frame
        host.layoutSubtreeIfNeeded()
        window.displayIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.35))

        let bitmap = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: frame))
        host.cacheDisplay(in: frame, to: bitmap)
        let png = try XCTUnwrap(bitmap.representation(using: .png, properties: [:]))
        XCTAssertGreaterThan(png.count, 15_000)

        let outDir = root.appendingPathComponent("build/V7Review")
        try FileManager.default.createDirectory(at: outDir, withIntermediateDirectories: true)
        let outPath = outDir.appendingPathComponent(FileManager.default.fileExists(atPath: v6ReviewH1.path) ? "SPIKE-V7-ETH-1H.png" : "SPIKE-V7-ETH-FALLBACK.png")
        try png.write(to: outPath)
    }

    private func loadRealETHHourlyBars() throws -> [Candle] {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        let reviewH1 = root.appendingPathComponent("build/V6Review/ETH-1H-range.json")
        if FileManager.default.fileExists(atPath: reviewH1.path) {
            return try JSONDecoder().decode([Candle].self, from: Data(contentsOf: reviewH1))
        }
        // Fallback to bundled StructureETH.json dictionary format
        struct BundledExample: Decodable { let candles: [Candle] }
        struct BundledFixture: Decodable { let cases: [BundledExample] }
        let url = URL(fileURLWithPath: #filePath).deletingLastPathComponent().appendingPathComponent("StructureETH.json")
        let doc = try JSONDecoder().decode(BundledFixture.self, from: Data(contentsOf: url))
        return try XCTUnwrap(doc.cases.first?.candles)
    }
}

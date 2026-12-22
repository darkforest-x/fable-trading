import CoreGraphics
import XCTest
@testable import SpikeDesktop

final class SixIndicatorsTests: XCTestCase {

    func testAppDensityProfilesExposeRequestedValues() {
        XCTAssertEqual(AppDensity.compact.primaryFontSize, 12)
        XCTAssertEqual(AppDensity.standard.primaryFontSize, 13)
        XCTAssertEqual(AppDensity.comfortable.primaryFontSize, 14)

        XCTAssertEqual(AppDensity.compact.watchlistRowHeight, 28)
        XCTAssertEqual(AppDensity.standard.watchlistRowHeight, 34)
        XCTAssertEqual(AppDensity.comfortable.watchlistRowHeight, 40)

        XCTAssertEqual(AppDensity.compact.toolbarHeight, 34)
        XCTAssertEqual(AppDensity.standard.toolbarHeight, 40)
        XCTAssertEqual(AppDensity.comfortable.toolbarHeight, 46)

        XCTAssertEqual(AppDensity.compact.chartAnnotationFontSize, 10)
        XCTAssertEqual(AppDensity.standard.chartAnnotationFontSize, 11)
        XCTAssertEqual(AppDensity.comfortable.chartAnnotationFontSize, 12)
        XCTAssertEqual(AppDensity.compact.annotationFontSize(for: 11), 10)
        XCTAssertEqual(AppDensity.standard.annotationFontSize(for: 11), 11)
        XCTAssertEqual(AppDensity.comfortable.annotationFontSize(for: 11), 12)
        XCTAssertEqual(AppDensity.resolve(rawValue: "unknown"), .standard)
        XCTAssertEqual(AppDensity.resolve(rawValue: nil), .standard)
    }

    // MARK: - Synthetic Candle Builders

    private func makeBar(
        time: Double,
        open: Double,
        high: Double,
        low: Double,
        close: Double,
        volume: Double = 1000
    ) -> Candle {
        Candle(
            time: time,
            open: open,
            high: max(high, max(open, close)),
            low: min(low, min(open, close)),
            close: close,
            volume: volume
        )
    }

    /// Builds a clean consolidation + explosive bullish breakout series suited for SPIKE Burst V1 / V9 / V13.1 tests.
    /// Starts on UTC Monday 2026-01-05 00:00:00 (1767571200) so bars stay on weekdays unless shifted.
    private func makeBurstScenarioCandles(
        period: CandlePeriod = .m15,
        startEpoch: Double = 1_767_571_200, // 2026-01-05 00:00:00 UTC (Monday)
        quietBars: Int = 420,
        breakoutVolume: Double = 5500,
        postBars: Int = 40
    ) -> [Candle] {
        var bars: [Candle] = []
        let step = period.seconds
        var t = startEpoch
        let basePrice = 100.0

        // 1. Long calm oscillation around 100 so all 6 MAs coil tightly and BB200 compresses
        for i in 0..<quietBars {
            let phase = Double(i) * 0.45
            let drift = sin(phase) * 0.22 + cos(phase * 0.37) * 0.12
            let open = basePrice + drift * 0.6
            let close = basePrice + drift
            let high = max(open, close) + 0.16
            let low = min(open, close) - 0.16
            let vol = 950.0 + Double(i % 5) * 20.0
            bars.append(makeBar(time: t, open: open, high: high, low: low, close: close, volume: vol))
            t += step
        }

        // 2. Explosive bullish breakout bars (strong body > 80%, close near high, high relative volume)
        var prevClose = bars.last!.close
        for j in 0..<6 {
            let open = prevClose
            let gain = (j == 0 ? 1.8 : 1.4)
            let close = open + gain
            let low = open - 0.08
            let high = close + 0.06
            let vol = (j == 0 ? breakoutVolume : 3800.0)
            bars.append(makeBar(time: t, open: open, high: high, low: low, close: close, volume: vol))
            prevClose = close
            t += step
        }

        // 3. Continuation to > 3R then pullback to trigger trailing stop
        for j in 0..<postBars {
            let open = prevClose
            let close: Double
            let high: Double
            let low: Double
            if j < 18 {
                close = open + 0.75
                high = close + 0.20
                low = open - 0.10
            } else {
                close = open - 1.10
                high = open + 0.10
                low = close - 0.25
            }
            bars.append(makeBar(time: t, open: open, high: high, low: low, close: close, volume: 1800))
            prevClose = close
            t += step
        }
        return bars
    }

    // MARK: - 1. Shared Math Primitives

    func testMathPrimitivesPrecision() {
        let vals = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]

        // SMA(3)
        let s = SpikeIndicatorMath.sma(vals, length: 3)
        XCTAssertTrue(s[0].isNaN && s[1].isNaN)
        XCTAssertEqual(s[2], 2.0, accuracy: 1e-12)
        XCTAssertEqual(s[3], 3.0, accuracy: 1e-12)
        XCTAssertEqual(s[5], 5.0, accuracy: 1e-12)

        // Pine EMA(3): seed = SMA(1,2,3)=2, alpha=0.5 -> [na, na, 2, 3, 4, 5]
        let e = SpikeIndicatorMath.pineEMA(vals, length: 3)
        XCTAssertTrue(e[1].isNaN)
        XCTAssertEqual(e[2], 2.0, accuracy: 1e-12)
        XCTAssertEqual(e[3], 3.0, accuracy: 1e-12)
        XCTAssertEqual(e[4], 4.0, accuracy: 1e-12)

        // SMMA/RMA(3): seed=2, then (2*2+4)/3=2.6666667
        let r = SpikeIndicatorMath.smma(vals, length: 3)
        XCTAssertEqual(r[2], 2.0, accuracy: 1e-12)
        XCTAssertEqual(r[3], 8.0 / 3.0, accuracy: 1e-12)

        // WMA(3): (1*1 + 2*2 + 3*3)/6 = 14/6
        let w = SpikeIndicatorMath.wma(vals, length: 3)
        XCTAssertEqual(w[2], 14.0 / 6.0, accuracy: 1e-12)

        // VWMA(3) with unequal volumes
        let vols = [10.0, 20.0, 70.0, 10.0, 10.0, 10.0]
        let vw = SpikeIndicatorMath.vwma(vals, volumes: vols, length: 3)
        let expectedVW = (1.0 * 10.0 + 2.0 * 20.0 + 3.0 * 70.0) / 100.0
        XCTAssertEqual(vw[2], expectedVW, accuracy: 1e-12)

        // Biased stdev(3) of [1, 2, 3] = sqrt(2/3)
        let sd = SpikeIndicatorMath.stdev(vals, length: 3, biased: true)
        XCTAssertEqual(sd[2], sqrt(2.0 / 3.0), accuracy: 1e-12)

        // Percentile linear interpolation (Pine exact): [10, 20, 30, 40, 50], p=25 -> index 1.0 = 20
        let pct = SpikeIndicatorMath.rollingPercentileLinearInterpolation([30, 10, 50, 20, 40], length: 5, percentage: 25)
        XCTAssertEqual(pct[4], 20.0, accuracy: 1e-12)

        // Pivot high (left=2, right=2): peak 15 at index 2 confirmed at index 4
        let piv = SpikeIndicatorMath.pivotHigh([10, 12, 15, 13, 11, 10], left: 2, right: 2)
        XCTAssertTrue(piv[3].isNaN)
        XCTAssertEqual(piv[4], 15.0, accuracy: 1e-12)
        XCTAssertTrue(piv[5].isNaN)

        // Burst risk & trailing path
        let riskOut = SpikeIndicatorMath.burstRisk(side: 1, entry: 100.0, extreme: 97.0, atr: 1.0, floorAtr: 2.0, bufferAtr: 0.2, tick: 0.01)
        XCTAssertTrue(riskOut.valid)
        XCTAssertEqual(riskOut.stop, 96.80, accuracy: 1e-9)
        XCTAssertEqual(riskOut.risk, 3.20, accuracy: 1e-9)

        let pathArm = SpikeIndicatorMath.burstPath(
            side: 1, entry: 100.0, risk: 3.2, priorProtection: 96.8, priorPeak: 0.0, wasArmed: false,
            open: 105.0, high: 108.0, low: 104.0, close: 107.0, atr: 1.0, activationR: 2.0, distanceAtr: 4.0, tick: 0.01
        )
        XCTAssertTrue(pathArm.alive)
        XCTAssertTrue(pathArm.armed) // (107 - 100)/3.2 = 2.1875R >= 2.0R
        XCTAssertEqual(pathArm.protection, 103.0, accuracy: 1e-9) // max(96.8, 107 - 4*1)

        let pathStop = SpikeIndicatorMath.burstPath(
            side: 1, entry: 100.0, risk: 3.2, priorProtection: 103.0, priorPeak: pathArm.peakR, wasArmed: true,
            open: 104.0, high: 104.2, low: 102.5, close: 102.8, atr: 1.0, activationR: 2.0, distanceAtr: 4.0, tick: 0.01
        )
        XCTAssertFalse(pathStop.alive)
        XCTAssertEqual(pathStop.exitPrice, 103.0, accuracy: 1e-9)

        // Base currency, UTC Sunday & color gradient
        XCTAssertEqual(SpikeIndicatorMath.baseCurrency(from: "BTC-USDT-SWAP"), "BTC")
        XCTAssertEqual(SpikeIndicatorMath.baseCurrency(from: "usdc-usdt-swap"), "USDC")
        XCTAssertEqual(SpikeIndicatorMath.baseCurrency(from: "ETHUSDT.P"), "ETH")

        // 2026-01-04 12:00:00 UTC is Sunday (1767528000); 2026-01-05 12:00:00 UTC is Monday (1767614400)
        XCTAssertTrue(SpikeIndicatorMath.isUtcSunday(epochSeconds: 1_767_528_000))
        XCTAssertFalse(SpikeIndicatorMath.isUtcSunday(epochSeconds: 1_767_614_400))

        XCTAssertEqual(SpikeIndicatorMath.gradientHex(value: -100, minVal: -100, maxVal: 100, lowHex: 0xDB1414, highHex: 0x1A90DF), 0xDB1414)
        XCTAssertEqual(SpikeIndicatorMath.gradientHex(value: 100, minVal: -100, maxVal: 100, lowHex: 0xDB1414, highHex: 0x1A90DF), 0x1A90DF)

        // Bar aggregation: 4 x 1H -> 2 x 2H, 14 x 1D -> 2 x 1W
        let monday0 = 1_767_571_200.0 // 2026-01-05 00:00 UTC (Monday)
        let h1Bars = (0..<4).map { i in
            makeBar(time: monday0 + Double(i) * 3600, open: 100 + Double(i), high: 105 + Double(i), low: 95 + Double(i), close: 101 + Double(i), volume: 100)
        }
        let h2Bars = SpikeIndicatorMath.aggregateBars(h1Bars, targetSeconds: 7200)
        XCTAssertEqual(h2Bars.count, 2)
        XCTAssertEqual(h2Bars[0].open, 100.0)
        XCTAssertEqual(h2Bars[0].high, 106.0)
        XCTAssertEqual(h2Bars[0].low, 95.0)
        XCTAssertEqual(h2Bars[0].close, 102.0)
        XCTAssertEqual(h2Bars[0].volume, 200.0)

        let d1Bars = (0..<14).map { i in
            makeBar(time: monday0 + Double(i) * 86_400, open: 100, high: 110 + Double(i), low: 90, close: 105, volume: 10)
        }
        let w1Bars = SpikeIndicatorMath.aggregateBars(d1Bars, targetSeconds: 604_800)
        XCTAssertEqual(w1Bars.count, 2)
        XCTAssertEqual(w1Bars[0].high, 116.0)
        XCTAssertEqual(w1Bars[1].high, 123.0)
    }

    // MARK: - 2. Stochastic (内置随机指数 14/1/3)

    func testStochasticEnginePrecisionAndCausality() {
        var bars: [Candle] = []
        let t0 = 1_767_571_200.0
        for i in 0..<40 {
            let p = 100.0 + sin(Double(i) * 0.35) * 10.0
            bars.append(makeBar(time: t0 + Double(i) * 900, open: p - 0.5, high: p + 1.5, low: p - 1.5, close: p + 0.5))
        }

        let full = StochasticEngine.compute(candles: bars, period: .m15, settings: .default)
        XCTAssertEqual(full.times.count, 40)
        XCTAssertTrue(full.k[12].isNaN)
        XCTAssertTrue(full.k[13].isFinite)
        XCTAssertTrue(full.d[14].isNaN)
        XCTAssertTrue(full.d[15].isFinite)

        // Manual check for bar 13: (close - minLow(0..13)) / (maxHigh(0..13) - minLow(0..13)) * 100
        let hh = bars[0...13].map(\.high).max()!
        let ll = bars[0...13].map(\.low).min()!
        let expectedK13 = (bars[13].close - ll) / (hh - ll) * 100.0
        XCTAssertEqual(full.k[13], expectedK13, accuracy: 1e-10)
        XCTAssertEqual(full.d[15], (full.k[13] + full.k[14] + full.k[15]) / 3.0, accuracy: 1e-10)

        // Bar Replay strict causality: cutting at bar 25 yields identical values on bars 0..<25
        let cut = StochasticEngine.compute(candles: bars, period: .m15, settings: .default, cutoffTime: bars[25].time)
        XCTAssertEqual(cut.times.count, 25)
        for i in 0..<25 {
            if full.k[i].isNaN {
                XCTAssertTrue(cut.k[i].isNaN)
            } else {
                XCTAssertEqual(cut.k[i], full.k[i], accuracy: 1e-12)
            }
        }
    }

    // MARK: - 3. 翻身版本 V1-2025-07-06

    func testFanshenV1SignalsAndWilliamsVixFix() {
        var bars: [Candle] = []
        let t0 = 1_767_571_200.0
        // Smooth wave with sharp crash (high WVF) + deep oversold rebound + overbought reversal
        let closes: [Double] = [
            100, 100.2, 100.4, 100.1, 100.3, 100.5, 100.2, 100.0, 100.4, 100.6,
            100.5, 100.3, 100.1, 100.2, 100.4, 100.5, 100.3, 100.1, 100.2, 100.0,
            99.8, 99.5, 99.2, 98.5, 97.0, 95.0, 92.0, 88.0, 84.0, 81.0, // sharp selloff -> oversold & panic WVF
            80.5, 81.2, 83.0, 85.5, 88.0, 91.0, 94.0, 97.0, 100.0, 103.0,
            106.0, 109.0, 112.0, 114.5, 116.0, 117.0, 117.5, 116.5, 114.0, 111.0, // overbought roll over
            108.0, 105.0, 102.0, 100.0, 99.0, 99.5, 100.5, 101.0, 100.8, 100.2,
            100.0, 99.5, 98.0, 95.5, 92.0, 89.0, 86.0, 84.0, 83.5, 85.0,
            87.5, 90.0, 93.0, 96.0, 99.0, 102.0, 105.0, 108.0, 110.0, 111.0,
            110.2, 108.0, 105.0, 102.0
        ]
        for (i, c) in closes.enumerated() {
            let prev = i > 0 ? closes[i - 1] : c
            let lo = min(prev, c) - (i == 29 || i == 68 ? 3.5 : 0.4)
            let hi = max(prev, c) + 0.4
            bars.append(makeBar(time: t0 + Double(i) * 900, open: prev, high: hi, low: lo, close: c))
        }

        let snap = FanshenV1Engine.compute(candles: bars, period: .m15, settings: .default)
        XCTAssertEqual(snap.times.count, bars.count)

        // Verify WVF formula at bar 29: ((highest(close, 22) - low) / highest(close, 22)) * 100
        let hc22 = bars[8...29].map(\.close).max()!
        let expectedWvf29 = ((hc22 - bars[29].low) / hc22) * 100.0
        XCTAssertEqual(snap.wvf[29], expectedWvf29, accuracy: 1e-10)
        XCTAssertTrue(snap.wvfGreen.contains(true), "Sharp selloff should trigger green Williams Vix Fix panic bars")

        // Verify both oversold (<20) golden cross long & overbought (>80) death cross short occur
        XCTAssertTrue(snap.signals.contains(where: { $0.isLong }), "Expected oversold golden cross long signal")
        XCTAssertTrue(snap.signals.contains(where: { !$0.isLong }), "Expected overbought death cross short signal")

        // Verify causality
        let cutIdx = 50
        let cutSnap = FanshenV1Engine.compute(candles: bars, period: .m15, settings: .default, cutoffTime: bars[cutIdx].time)
        XCTAssertEqual(cutSnap.signals, snap.signals.filter { $0.barIndex < cutIdx })
    }

    // MARK: - 4. 动能指标 1.0

    func testMomentumV1AllMATypesDiamondsLevelsAndAlerts() {
        var bars: [Candle] = []
        let t0 = 1_767_571_200.0
        // 110 steady bars (>98 warmup for SMA50 + highest50) + 12 surging bars (+100 -> 动能↑) + 16 pullback bars (diamond + upper S/R) + 12 breakout bars (>10 bars later breaks S/R)
        for i in 0..<150 {
            let p: Double
            if i < 110 {
                p = 100.0 + sin(Double(i) * 0.25) * 0.5
            } else if i < 122 {
                p = 100.0 + Double(i - 109) * 2.5
            } else if i < 138 {
                p = 130.0 - Double(i - 121) * 0.9
            } else {
                p = 115.6 + Double(i - 137) * 2.8
            }
            bars.append(makeBar(time: t0 + Double(i) * 900, open: p - 0.3, high: p + 0.8, low: p - 0.8, close: p, volume: 1000 + Double(i * 10)))
        }

        // All 5 MA types compute cleanly & stay within [-100, 100]
        for maType in MomentumMAType.allCases {
            var s = MomentumV1Settings.default
            s.maType = maType
            let snap = MomentumV1Engine.compute(candles: bars, period: .m15, settings: s)
            XCTAssertEqual(snap.osc.count, bars.count)
            for v in snap.osc where v.isFinite {
                XCTAssertGreaterThanOrEqual(v, -100.0001)
                XCTAssertLessThanOrEqual(v, 100.0001)
            }
        }

        let snap = MomentumV1Engine.compute(candles: bars, period: .m15, settings: .default)
        XCTAssertNotNil(snap.latestOsc)
        XCTAssertNotNil(snap.latestColorHex)
        XCTAssertTrue(snap.diamonds.contains(where: { $0.isUpper }), "Reversal from +100 should emit upper red diamond")
        XCTAssertTrue(snap.alertTags.contains(where: { $0.isUp }), "Sustained >=90 osc should emit 动能↑ alert tag")
        XCTAssertTrue(snap.upperLevel.contains(where: \.isFinite), "Upper resistance level should be established after +100 turn")
        // Verify breakout >10 bars after upper level creation breaks the resistance line back to NaN
        XCTAssertTrue(snap.upperLevel.last?.isNaN == true, "Upper resistance line should break after price exceeds it >10 bars later")
    }

    // MARK: - 5. SPIKE 强劲爆发 V1

    func testSpikeBurstV1QuietZoneBurstAndLiveBarGuard() {
        let bars = makeBurstScenarioCandles(period: .m15, quietBars: 420, breakoutVolume: 6200, postBars: 40)
        var settings = SpikeBurstV1Settings.default
        settings.direction = .long

        let snap = SpikeBurstV1Engine.compute(candles: bars, period: .m15, settings: settings, isLastBarLive: false)
        XCTAssertEqual(snap.times.count, bars.count)
        XCTAssertFalse(snap.zones.isEmpty, "Tight near-zero oscillation should qualify at least one quiet zone box")
        XCTAssertTrue(snap.subPane.quietZeroLine.contains(where: \.isFinite), "Sub-pane quiet zero highlight should activate")

        let hasBurstMarker = snap.subPane.markers.contains(where: { $0.isBullish })
        XCTAssertTrue(hasBurstMarker, "Explosive breakout after quiet zone should trigger bullish burst signal")
        XCTAssertTrue(snap.visibleProtection.contains(where: \.isFinite), "Active trend should draw protection stop line")
        XCTAssertTrue(snap.visibleProtectionArmed.contains(true), "Sustained >2R advance should arm 4ATR trailing protection")

        // Verify live-bar causality guard: last unclosed bar holds prior closed IMACD values
        let liveSnap = SpikeBurstV1Engine.compute(candles: bars, period: .m15, settings: settings, isLastBarLive: true)
        let lastIdx = bars.count - 1
        XCTAssertEqual(liveSnap.subPane.md[lastIdx], liveSnap.subPane.md[lastIdx - 1], accuracy: 1e-12)
        XCTAssertEqual(liveSnap.subPane.sb[lastIdx], liveSnap.subPane.sb[lastIdx - 1], accuracy: 1e-12)
    }

    // MARK: - 6. SPIKE V9 · 标的量能时段过滤

    func testSpikeBurstV9HardFiltersAndRRBoxes() {
        let weekdayBars = makeBurstScenarioCandles(
            period: .m15,
            startEpoch: 1_767_571_200, // Monday 00:00 UTC -> bar 420 is Friday ~09:00 UTC
            quietBars: 420,
            breakoutVolume: 5000,
            postBars: 40
        )

        var settings = SpikeBurstV9Settings.default
        settings.useBbFilter = false // isolate V9 bundle & core gate
        settings.useOverheatFilter = false

        // 1. Normal asset (BTC) on weekday with normal RV passes
        let btcSnap = SpikeBurstV9Engine.compute(symbol: "BTC-USDT-SWAP", candles: weekdayBars, period: .m15, settings: settings)
        XCTAssertFalse(btcSnap.triangles.isEmpty, "BTC weekday breakout should produce V9 signal triangle")
        XCTAssertFalse(btcSnap.rrGroups.isEmpty, "BTC V9 signal should generate RR box group")

        // 2. USDC base asset must be rejected by V9 bundle
        let usdcCore = SpikeBurstV9Engine.evaluateCore(
            symbol: "USDC-USDT-SWAP", candles: weekdayBars, period: .m15,
            useBbFilter: false, bbLength: 200, bbMult: 2.0, useOverheatFilter: false
        )
        XCTAssertFalse(usdcCore.confirmedLong.contains(true), "USDC must be blocked by V9 asset filter")
        XCTAssertTrue(usdcCore.lastV9Reasons.contains("USDC"))

        // 3. Extreme RV > 50 must be rejected on that spike bar
        let megaVolBars = makeBurstScenarioCandles(
            period: .m15,
            startEpoch: 1_767_571_200,
            quietBars: 420,
            breakoutVolume: 80_000, // RV ~ 80x > 50
            postBars: 40
        )
        let megaCore = SpikeBurstV9Engine.evaluateCore(
            symbol: "BTC-USDT-SWAP", candles: megaVolBars, period: .m15,
            useBbFilter: false, bbLength: 200, bbMult: 2.0, useOverheatFilter: false
        )
        XCTAssertTrue(megaCore.rv[420] > 50.0)
        XCTAssertFalse(megaCore.v9BundleAllowed[420], "RV > 50 bar must fail V9 volume cap")

        // 4. UTC Sunday close must fail V9 calendar filter
        // Start on Wednesday 2026-01-07 00:00 UTC (1767744000): 420 x 15m = 105h = 4d 9h -> Sunday 2026-01-11 09:00 UTC
        let sundayBars = makeBurstScenarioCandles(
            period: .m15,
            startEpoch: 1_767_744_000,
            quietBars: 420,
            breakoutVolume: 5000,
            postBars: 40
        )
        let sunCore = SpikeBurstV9Engine.evaluateCore(
            symbol: "BTC-USDT-SWAP", candles: sundayBars, period: .m15,
            useBbFilter: false, bbLength: 200, bbMult: 2.0, useOverheatFilter: false
        )
        XCTAssertTrue(SpikeIndicatorMath.isUtcSunday(epochSeconds: sundayBars[420].time + 900))
        XCTAssertFalse(sunCore.v9BundleAllowed[420], "UTC Sunday close must fail V9 calendar filter")
    }

    // MARK: - 7. SPIKE V13.1 · 回踩再突破

    func testSpikeBurstV131HtfFiltersTrailAtrTrendlinesAndCausality() {
        let start = 1_767_571_200.0 // 2026-01-05 00:00 UTC (Monday)

        // 1. Verify 1H (2ATR) vs 15m (4ATR) trailing label in V13.1 Retest mode
        let h1Bars = makeBurstScenarioCandles(period: .h1, startEpoch: start, quietBars: 220, breakoutVolume: 5000, postBars: 20)
        let snap1H = SpikeBurstV131Engine.compute(symbol: "BTC-USDT-SWAP", candles: h1Bars, period: .h1, settings: .default)
        XCTAssertTrue(snap1H.subPane.panelRows.contains(where: { $0.value.contains("2ATR (1h)") }), "1H V13.1 must display 2ATR trailing")

        let m15Bars = makeBurstScenarioCandles(period: .m15, startEpoch: start, quietBars: 220, breakoutVolume: 5000, postBars: 20)
        let snap15m = SpikeBurstV131Engine.compute(symbol: "BTC-USDT-SWAP", candles: m15Bars, period: .m15, settings: .default)
        XCTAssertTrue(snap15m.subPane.panelRows.contains(where: { $0.value.contains("4ATR") }), "15m V13.1 must display 4ATR trailing")

        // 2. Verify confirmed 1H SMA60 filter on 15m chart (strictly causal: no leak of unclosed 1H)
        let h1Start = start - 80 * 3600.0
        let auxH1: [Candle] = (0..<140).map { i in
            let p = 100.0 + Double(i) * 0.5
            return makeBar(time: h1Start + Double(i) * 3600.0, open: p, high: p + 0.5, low: p - 0.5, close: p, volume: 2000)
        }
        var legacySettings = SpikeBurstV131Settings.default
        legacySettings.mode = .legacy
        legacySettings.useH1Sma60 = true
        legacySettings.showH1Sma60 = true

        let aux = V131AuxCandles(h1: auxH1)
        let snapWithH1 = SpikeBurstV131Engine.compute(
            symbol: "BTC-USDT-SWAP",
            candles: m15Bars,
            period: .m15,
            aux: aux,
            settings: legacySettings
        )
        XCTAssertEqual(snapWithH1.htfFilterTitle, "1h SMA60")
        XCTAssertEqual(snapWithH1.htfFilterLine.count, m15Bars.count)
        XCTAssertTrue(snapWithH1.htfFilterLine.first?.isFinite == true, "With 80 prior 1H bars, first 15m bar should already have confirmed 1H SMA60")

        // Verify strict causal value at bar 0 (t = start): latest completed 1H bar is index 79 (open = start - 3600, close = start)
        // Average of auxH1[20...79].close = avg(110.0 ... 139.5) = 124.75
        XCTAssertEqual(snapWithH1.htfFilterLine[0], 124.75, accuracy: 1e-9)
        // Bar 1 (t = start + 900) is inside hour 80 (not closed yet), so 1H SMA60 must remain 124.75!
        XCTAssertEqual(snapWithH1.htfFilterLine[1], 124.75, accuracy: 1e-9)
        // Bar 4 (t = start + 3600) has hour 80 completed -> avg(auxH1[21...80].close) = 125.25
        XCTAssertEqual(snapWithH1.htfFilterLine[4], 125.25, accuracy: 1e-9)

        // 3. Verify confirmed 15m EMA120 on 5m chart
        let m15Start = start - 1250 * 900.0
        let auxM15: [Candle] = (0..<1270).map { i in
            let p = 50.0 + Double(i) * 0.01
            return makeBar(time: m15Start + Double(i) * 900.0, open: p, high: p + 0.1, low: p - 0.1, close: p, volume: 500)
        }
        let m5Bars: [Candle] = (0..<40).map { i in
            makeBar(time: start + Double(i) * 300.0, open: 65.0, high: 65.2, low: 64.8, close: 65.1, volume: 300)
        }
        let snap5m = SpikeBurstV131Engine.compute(
            symbol: "BTC-USDT-SWAP",
            candles: m5Bars,
            period: .m5,
            aux: V131AuxCandles(m15: auxM15),
            settings: legacySettings
        )
        XCTAssertEqual(snap5m.htfFilterTitle, "15m EMA120")
        XCTAssertTrue(snap5m.htfFilterLine.first?.isFinite == true, "With >1200 prior 15m bars, first 5m bar must have confirmed 15m EMA120")
        XCTAssertTrue(snap5m.htfFilterLine.last?.isFinite == true, "With >1200 consecutive 15m bars, 15m EMA120 must be ready")
        // Causal step check: 3 consecutive 5m bars inside the same 15m slot share identical confirmed 15m EMA120
        XCTAssertEqual(snap5m.htfFilterLine[0], snap5m.htfFilterLine[1], accuracy: 1e-12)
        XCTAssertEqual(snap5m.htfFilterLine[1], snap5m.htfFilterLine[2], accuracy: 1e-12)
        XCTAssertGreaterThan(snap5m.htfFilterLine[3], snap5m.htfFilterLine[2])

        // 4. Verify V10/V12 3-point descending trendline detection + breakout & V12.6 Pin Bar coloring
        var tlBars: [Candle] = []
        var t = start
        // Build 3 clean descending peaks at indices 20 (120), 60 (112), 100 (104) lying strictly on y = 120 - 0.2*(x-20)
        // followed by a strong breakout above line at index 116..125, plus a clean lower pin bar at index 130.
        for i in 0..<140 {
            let lineY = 120.0 - 0.2 * Double(i - 20)
            let mid: Double
            let hi: Double
            let lo: Double
            let op: Double
            let cl: Double
            if i == 20 || i == 60 || i == 100 {
                mid = lineY - 1.5
                op = mid - 0.3; cl = mid + 0.3; hi = lineY; lo = mid - 1.0
            } else if i < 115 {
                let dA = abs(i - 20), dB = abs(i - 60), dC = abs(i - 100)
                let dist = min(dA, min(dB, dC))
                let dip = min(5.0, Double(dist) * 0.45)
                mid = lineY - 1.5 - dip
                op = mid - 0.2; cl = mid + 0.2; hi = mid + 0.5; lo = mid - 0.5
            } else if i == 130 {
                // Clean lower pin bar: range=4.0, body=0.4 (10%<=30%), lower wick=3.2 (80%>=60%), upper wick=0.4 (10%<=20%)
                op = 114.0; cl = 114.4; hi = 114.8; lo = 110.8
            } else {
                // Strong breakout well above lineY (~101 -> 114)
                let up = 104.0 + Double(i - 114) * 0.8
                op = up - 0.4; cl = up + 0.4; hi = up + 0.6; lo = up - 0.6
            }
            tlBars.append(makeBar(time: t, open: op, high: hi, low: lo, close: cl, volume: 1200))
            t += 900
        }
        var tlSettings = SpikeBurstV131Settings.default
        tlSettings.mode = .legacy
        tlSettings.leftBars = 5
        tlSettings.rightBars = 4
        tlSettings.minGap = 15
        tlSettings.minSpan = 40
        tlSettings.sourceMode = .chartOnly
        tlSettings.useH1Sma60 = false
        tlSettings.paintPin = true

        let tlSnap = SpikeBurstV131Engine.compute(symbol: "BTC-USDT-SWAP", candles: tlBars, period: .m15, settings: tlSettings)
        XCTAssertFalse(tlSnap.trendlines.isEmpty, "3 collinear descending peaks + breakout should produce V10/V13.1 trendline")
        XCTAssertEqual(tlSnap.barColors[130], tlSettings.lowerPinHex, "Clean lower pin bar must receive V12.6 lowerPinHex coloring")

        // 5. Verify Bar Replay strict causality
        let cutIdx = 120
        let cutSnap = SpikeBurstV131Engine.compute(
            symbol: "BTC-USDT-SWAP",
            candles: m15Bars,
            period: .m15,
            aux: aux,
            settings: legacySettings,
            cutoffTime: m15Bars[cutIdx].time
        )
        XCTAssertEqual(cutSnap.times.count, cutIdx)
        for i in 0..<cutIdx {
            if snapWithH1.subPane.md[i].isNaN {
                XCTAssertTrue(cutSnap.subPane.md[i].isNaN)
            } else {
                XCTAssertEqual(cutSnap.subPane.md[i], snapWithH1.subPane.md[i], accuracy: 1e-12)
            }
            XCTAssertEqual(cutSnap.htfFilterLine[i], snapWithH1.htfFilterLine[i], accuracy: 1e-12)
        }
    }

    // MARK: - 8. Multi-Sub-Pane Layout & Backward-Compatible Settings

    func testIndicatorSettingsBackwardCompatibleDecoding() throws {
        // Legacy persisted JSON before the 6 new indicators existed
        let legacyJSON = """
        {
          "dualMA": {
            "shortPeriod": 15,
            "midPeriod": 55,
            "longPeriod": 110,
            "shortHex": 9741240,
            "midHex": 2712319,
            "longHex": 11031927,
            "lineWidth": 1.5
          }
        }
        """.data(using: .utf8)!

        let decoded = try JSONDecoder().decode(IndicatorSettings.self, from: legacyJSON)
        XCTAssertEqual(decoded.dualMA.shortPeriod, 15)
        XCTAssertEqual(decoded.momentumV1, .default)
        XCTAssertEqual(decoded.spikeBurstV1, .default)
        XCTAssertEqual(decoded.spikeBurstV9, .default)
        XCTAssertEqual(decoded.spikeBurstV131, .default)
        XCTAssertEqual(decoded.fanshenV1, .default)
        XCTAssertEqual(decoded.stochastic, .default)
    }

    func testMultiSubPaneLayoutAndOverlaySpecs() {
        var cfg = ChartOverlayConfig()
        XCTAssertTrue(cfg.activeSubPaneSpecs.isEmpty)

        cfg.showSpikeBurstV131 = true
        cfg.showFanshenV1 = true
        cfg.showStochastic = true
        XCTAssertEqual(cfg.activeSubPaneSpecs.map(\.kind), [.spikeBurstV131, .fanshenV1, .stochastic])

        // Eye-toggle keeps pane slot visible (so user can unhide) while recording hidden state
        cfg.hiddenSubPanes.insert(.fanshenV1)
        XCTAssertEqual(cfg.activeSubPaneSpecs.map(\.kind), [.spikeBurstV131, .fanshenV1, .stochastic])
        XCTAssertTrue(cfg.hiddenSubPanes.contains(.fanshenV1))

        // Closing sub-pane disables toggle, removes slot, and clears hidden state
        cfg.disableSubPane(.fanshenV1)
        XCTAssertEqual(cfg.activeSubPaneSpecs.map(\.kind), [.spikeBurstV131, .stochastic])
        XCTAssertFalse(cfg.hiddenSubPanes.contains(.fanshenV1))

        // Custom height resize is respected
        cfg.subPaneHeights[.stochastic] = 180
        let specs = cfg.activeSubPaneSpecs
        XCTAssertEqual(specs.last?.height, 180)

        let metrics = ChartLayoutMetrics(size: CGSize(width: 1200, height: 800), subPaneSpecs: specs)
        XCTAssertEqual(metrics.subPanes.count, 2)
        XCTAssertGreaterThanOrEqual(metrics.plotRect.height, 260)
        XCTAssertEqual(metrics.subPanes[0].plotRect.minY, metrics.plotRect.maxY, accuracy: 0.5)
        XCTAssertEqual(metrics.subPanes[1].plotRect.minY, metrics.subPanes[0].plotRect.maxY, accuracy: 0.5)
        XCTAssertEqual(metrics.timeAxisRect.minY, metrics.subPanes[1].plotRect.maxY, accuracy: 0.5)

        // Divider hit-testing & sub-pane containment
        let divPt = CGPoint(x: 300, y: metrics.subPanes[0].dividerY)
        XCTAssertEqual(metrics.hitTestDivider(at: divPt), .spikeBurstV131)
        let insideStoch = CGPoint(x: 300, y: metrics.subPanes[1].plotRect.midY)
        XCTAssertEqual(metrics.subPane(containing: insideStoch)?.kind, .stochastic)
        XCTAssertNil(metrics.subPane(containing: CGPoint(x: 300, y: metrics.plotRect.midY)))

        // Extreme stack of all sub-panes in a short window must still protect main chart height
        let allPanes = ChartSubPaneKind.allCases.map { (kind: $0, height: $0.defaultHeight) }
        let tightMetrics = ChartLayoutMetrics(size: CGSize(width: 900, height: 500), subPaneSpecs: allPanes)
        XCTAssertEqual(tightMetrics.subPanes.count, ChartSubPaneKind.allCases.count)
        XCTAssertGreaterThanOrEqual(tightMetrics.plotRect.height, 120)
        XCTAssertEqual(tightMetrics.allPlotsRect.maxY, tightMetrics.timeAxisRect.minY, accuracy: 0.5)
    }
}

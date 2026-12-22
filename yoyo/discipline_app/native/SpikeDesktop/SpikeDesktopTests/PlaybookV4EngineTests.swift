import XCTest
@testable import SpikeDesktop

final class PlaybookV4EngineTests: XCTestCase {
    private struct Example {
        let candles: [Candle]
        let range: StructureRange
        let expires: Double
        let cutoff: Double
    }

    // Synthetic path adapted from the existing V3 M1-C regression test.
    // The values describe test geometry and do not represent trades or market results.
    private func syntheticM1C() -> Example {
        let start = 1_796_014_800.0
        let ready = start + 24 * 3600
        var bars: [Candle] = []
        for hour in -12..<24 {
            let high, low, close: Double
            switch hour {
            case 6: (high, low, close) = (1.08, 0.94, 0.96)
            case 12: (high, low, close) = (0.98, 0.906, 0.96)
            case 16: (high, low, close) = (1.07, 0.95, 1.01)
            case 17...20: (high, low, close) = (0.98, 0.94, 0.945)
            case 21: (high, low, close) = (0.97, 0.907, 0.96)
            default: (high, low, close) = (0.98, 0.94, 0.96)
            }
            bars.append(Candle(time: start + Double(hour) * 3600, open: 0.96,
                               high: high, low: low, close: close))
        }
        let path: [(Double, Double, Double, Double)] = [
            (0.960, 0.970, 0.945, 0.955),
            (0.955, 0.968, 0.942, 0.950),
            (0.950, 0.975, 0.935, 0.940),
            (0.940, 0.942, 0.905, 0.912),
            (0.912, 0.922, 0.908, 0.920),
            (0.920, 0.928, 0.915, 0.925),
            (0.925, 0.935, 0.924, 0.930),
            (0.930, 0.931, 0.916, 0.918),
            (0.918, 0.920, 0.906, 0.908),
            (0.908, 0.910, 0.895, 0.902),
            (0.902, 0.945, 0.900, 0.942)
        ]
        for (i, bar) in path.enumerated() {
            bars.append(Candle(time: ready + Double(i) * 3600, open: bar.0,
                               high: bar.1, low: bar.2, close: bar.3))
        }
        let range = StructureRange(highTime: start + 6 * 3600, high: 1.08,
                                   lowTime: start + 12 * 3600, low: 0.906, readyTime: ready,
                                   lowRetestTime: start + 21 * 3600, highRetestTime: start + 16 * 3600)
        return Example(candles: bars, range: range, expires: start + 7 * 86400,
                       cutoff: ready + Double(path.count) * 3600)
    }

    private func v4(_ example: Example, candles: [Candle]? = nil,
                    ranges: [StructureRange]? = nil, settings: PlaybookV3Settings = .default,
                    cutoff: Double? = nil) -> PlaybookModelV3Snapshot {
        PlaybookModelV4Engine.compute(symbol: "SOL-USDT-SWAP", period: .h1,
                                     candles: candles ?? example.candles,
                                     ranges: ranges ?? [example.range], settings: settings,
                                     cutoffTime: cutoff ?? example.cutoff)
    }

    private func syntheticM15ForFreshMSB(_ example: Example) -> [Candle] {
        var result: [Candle] = []
        for bar in example.candles {
            let hour = Int((bar.time - example.range.readyTime) / CandlePeriod.h1.seconds)
            let parts: [(Double, Double, Double, Double)]
            switch hour {
            case 8:
                parts = [
                    (0.918, 0.919, 0.916, 0.918),
                    (0.918, 0.920, 0.914, 0.917),
                    (0.917, 0.918, 0.912, 0.915),
                    (0.915, 0.917, 0.906, 0.908)
                ]
            case 9:
                parts = [
                    (0.908, 0.910, 0.900, 0.905),
                    (0.905, 0.908, 0.895, 0.902),
                    (0.902, 0.904, 0.899, 0.901),
                    (0.901, 0.903, 0.898, 0.902)
                ]
            case 10:
                parts = [
                    (0.902, 0.930, 0.900, 0.925),
                    (0.925, 0.935, 0.920, 0.930),
                    (0.930, 0.940, 0.925, 0.938),
                    (0.938, 0.945, 0.930, 0.942)
                ]
            default:
                parts = Array(repeating: (bar.open, bar.high, bar.low, bar.close), count: 4)
            }
            for (index, part) in parts.enumerated() {
                result.append(Candle(time: bar.time + Double(index) * CandlePeriod.m15.seconds,
                                     open: part.0, high: part.1, low: part.2, close: part.3,
                                     confirmed: bar.confirmed))
            }
        }
        return result
    }

    func testSameOHLCProducesV3ModelScoreAndRadar() throws {
        let example = syntheticM1C()
        let range = example.range
        let seed = StructureRange(highTime: range.highTime, high: range.high, lowTime: range.lowTime,
                                  low: range.low, readyTime: range.lowTime + 3 * CandlePeriod.h1.seconds)
        let confirmed = StructureRangeEngine.confirmed(seeds: [seed], candles: example.candles,
                                                       period: .h1, cutoffTime: example.cutoff)
        XCTAssertEqual(confirmed, [range])
        var reversed = range
        reversed.highRetestTime = range.lowRetestTime
        reversed.lowRetestTime = range.highRetestTime
        XCTAssertNil(v4(example, ranges: [reversed]).liveRadar)
        XCTAssertTrue(v4(example, ranges: [reversed]).annotations.isEmpty)
        let week = V19WeekRange(weekKey: "synthetic", startTime: range.highTime - 6 * 3600,
                                readyTime: range.readyTime, expiresTime: example.expires,
                                high: range.high, low: range.low)
        let v3 = PlaybookModelV3Engine.compute(
            symbol: "SOL-USDT-SWAP", chartPeriod: .h1, evalCandles: example.candles,
            evalPeriod: .h1, weeks: [week], isLastEvalBarLive: false, cutoffTime: example.cutoff
        )
        let reference = try XCTUnwrap(v3.annotations.first { $0.kind == .m1c })
        let result = v4(example)
        let model = try XCTUnwrap(result.annotations.first { $0.kind == .m1c })
        XCTAssertEqual(result.rangeScope, .structure)
        XCTAssertEqual(result.timeframeLabel, CandlePeriod.h1.label)
        XCTAssertEqual(model.rangeScope, .structure)
        XCTAssertEqual(model.rangeKey, range.id)
        XCTAssertEqual(model.stage, reference.stage)
        XCTAssertEqual(model.isLong, reference.isLong)
        XCTAssertEqual(model.originTime, reference.originTime)
        XCTAssertEqual(model.originPrice, reference.originPrice, accuracy: 1e-9)
        XCTAssertEqual(model.msbPrice, reference.msbPrice)
        XCTAssertEqual(model.msbSource, reference.msbSource)
        XCTAssertEqual(model.zoneLow, reference.zoneLow)
        XCTAssertEqual(model.zoneHigh, reference.zoneHigh)
        XCTAssertEqual(try XCTUnwrap(model.qualityScore), try XCTUnwrap(reference.qualityScore))
        let radar = try XCTUnwrap(result.liveRadar)
        XCTAssertEqual(radar.rangeKey, range.id)
        XCTAssertEqual(radar.rangeScope, .structure)
        XCTAssertEqual(radar.kind, .m1c)
        XCTAssertEqual(radar.stage, v3.liveRadar?.stage)
        XCTAssertEqual(radar.qualityScore, v3.liveRadar?.qualityScore)
        XCTAssertFalse(radar.warningNote?.contains("即报") ?? false)
        var forming = example.candles
        forming[forming.count - 1].confirmed = false
        XCTAssertEqual(v4(example, candles: forming), v4(example, candles: Array(forming.dropLast())))
    }

    func testFixedHourlyRangeUsesFreshLowerTimeframeMSB() throws {
        let example = syntheticM1C()
        let lowerBars = syntheticM15ForFreshMSB(example)
        let hourly = try XCTUnwrap(v4(example).annotations.first { $0.kind == .m1c })
        let lower = PlaybookModelV4Engine.compute(
            symbol: "SOL-USDT-SWAP", period: .m15, candles: lowerBars, ranges: [example.range],
            settings: .default, cutoffTime: example.cutoff, rangePeriod: .h1
        )
        let model = try XCTUnwrap(lower.annotations.first { $0.kind == .m1c })
        XCTAssertEqual(lower.rangeScope, .structure)
        XCTAssertEqual(lower.timeframeLabel, CandlePeriod.m15.label)
        XCTAssertEqual(model.rangeKey, example.range.id)
        XCTAssertEqual(try XCTUnwrap(model.msbPrice), 0.920, accuracy: 1e-9)
        XCTAssertNotEqual(model.msbPrice, hourly.msbPrice)
    }

    func testSingleSideActivatesOnlyOnTheConfirmedRetestAndUsesTheSharedModels() throws {
        let example = syntheticM1C()
        let box = example.range
        let step = CandlePeriod.h1.seconds
        let seed = StructureRange(highTime: box.highTime, high: box.high, lowTime: box.lowTime,
                                  low: box.low, readyTime: box.lowTime + 3 * step)
        let single = try XCTUnwrap(StructureRangeEngine.confirmed(seeds: [seed], candles: example.candles,
            period: .h1, cutoffTime: example.cutoff, confirmationMode: .singleSide).first)
        XCTAssertEqual(single.readyTime, try XCTUnwrap(box.highRetestTime) + 3 * step)
        XCTAssertNil(single.lowRetestTime)
        func snapshot(_ range: StructureRange, at cutoff: Double) -> PlaybookModelV3Snapshot {
            PlaybookModelV4Engine.compute(symbol: "SOL-USDT-SWAP", period: .h1, candles: example.candles,
                ranges: [range], cutoffTime: cutoff, confirmationMode: .singleSide)
        }
        XCTAssertNil(snapshot(seed, at: example.cutoff).liveRadar)
        XCTAssertNil(snapshot(box, at: example.cutoff).liveRadar)
        XCTAssertNil(v4(example, ranges: [single]).liveRadar)
        XCTAssertNil(snapshot(single, at: single.readyTime - 1).liveRadar)
        let ready = snapshot(single, at: single.readyTime)
        XCTAssertEqual(ready.liveRadar?.rangeKey, single.id)
        XCTAssertEqual(ready.liveRadar?.stage, .flat)
        XCTAssertTrue(ready.annotations.isEmpty)
        let later = snapshot(single, at: example.cutoff)
        let model = try XCTUnwrap(later.annotations.first { $0.kind == .m1c })
        XCTAssertEqual(model.rangeKey, single.id)
        XCTAssertGreaterThanOrEqual(model.originTime, single.readyTime)
        XCTAssertNotNil(model.qualityScore)
    }

    func testCutoffAndModelAndScoreFilters() throws {
        let example = syntheticM1C()
        let beforeConfirm = example.cutoff - 60
        let prefix = Array(example.candles.dropLast())
        let replay = v4(example, cutoff: beforeConfirm)
        let prefixReplay = v4(example, candles: prefix, cutoff: beforeConfirm)
        XCTAssertEqual(replay.annotations, prefixReplay.annotations)
        XCTAssertEqual(replay.liveRadar, prefixReplay.liveRadar)
        XCTAssertFalse(replay.annotations.contains { $0.kind == .m1c && $0.stage == .msbConfirmed })
        let confirmed = try XCTUnwrap(v4(example).annotations.first { $0.kind == .m1c })
        var settings = PlaybookV3Settings.default
        settings.showM1C = false
        XCTAssertFalse(v4(example, settings: settings).annotations.contains { $0.kind == .m1c })
        settings = .default
        settings.minDisplayScore = try XCTUnwrap(confirmed.qualityScore).score + 1
        XCTAssertFalse(v4(example, settings: settings).annotations.contains { $0.kind == .m1c })
        let notReady = v4(example, cutoff: example.range.readyTime - 60)
        XCTAssertTrue(notReady.annotations.isEmpty)
    }

    func testNewRangeChangesLiveRadarWhileSingleRangeRemainsPinned() throws {
        let example = syntheticM1C()
        let ready = example.cutoff + 10 * 3600
        let second = StructureRange(highTime: example.cutoff - 11 * 3600, high: 0.970,
                                    lowTime: example.cutoff - 2 * 3600, low: 0.895, readyTime: ready,
                                    lowRetestTime: ready - 3 * 3600, highRetestTime: ready - 7 * 3600)
        var bars = example.candles
        for i in 0..<10 {
            bars.append(Candle(time: example.cutoff + Double(i) * 3600, open: 0.945,
                               high: i == 3 ? 0.970 : 0.955, low: i == 7 ? 0.895 : 0.935, close: 0.950))
        }
        for i in 0..<3 {
            bars.append(Candle(time: ready + Double(i) * 3600, open: 0.945,
                               high: 0.955, low: 0.935, close: 0.950))
        }
        let cutoff = ready + 3 * 3600
        let switched = v4(example, candles: bars, ranges: [example.range, second], cutoff: cutoff)
        let pinned = v4(example, candles: bars, ranges: [example.range], cutoff: cutoff)
        XCTAssertEqual(switched.liveRadar?.rangeKey, second.id)
        XCTAssertEqual(pinned.liveRadar?.rangeKey, example.range.id)
        XCTAssertTrue(switched.annotations.contains { $0.rangeKey == example.range.id && $0.kind == .m1c })
        XCTAssertTrue(switched.annotations.allSatisfy { $0.rangeScope == .structure })
    }

    func testRealStructureFixtureUsesMainChartPeriodAndReadyTime() throws {
        struct Fixture: Decodable { let cases: [Row] }
        struct Row: Decodable {
            let period: CandlePeriod
            let timeHigh, high, timeLow, low, ready: Double
            let bars: [[Double]]
        }
        let url = try XCTUnwrap(Bundle(for: Self.self).url(forResource: "StructureETH", withExtension: "json"))
        let rows = try JSONDecoder().decode(Fixture.self, from: Data(contentsOf: url)).cases
        for row in rows {
            let bars = row.bars.map {
                Candle(time: $0[0], open: $0[1], high: $0[2], low: $0[3], close: $0[4], volume: $0[5])
            }
            let range = StructureRange(highTime: row.timeHigh, high: row.high, lowTime: row.timeLow,
                                       low: row.low, readyTime: row.ready)
            let before = PlaybookModelV4Engine.compute(symbol: "ETH-USDT-SWAP", period: row.period,
                                                       candles: bars, ranges: [range], cutoffTime: row.ready - 60)
            XCTAssertTrue(before.annotations.isEmpty, row.period.rawValue)
            let proposal = PlaybookModelV4Engine.compute(symbol: "ETH-USDT-SWAP", period: row.period,
                candles: bars, ranges: [range], cutoffTime: .infinity)
            XCTAssertTrue(proposal.annotations.isEmpty)
            XCTAssertNil(proposal.liveRadar)
            let boxes = StructureRangeEngine.compute(candles: bars, period: row.period, cutoffTime: .infinity)
            for box in boxes {
                let snapshot = PlaybookModelV4Engine.compute(symbol: "ETH-USDT-SWAP", period: row.period,
                    candles: bars, ranges: boxes, cutoffTime: box.readyTime)
                XCTAssertEqual(snapshot.rangeScope, .structure)
                XCTAssertEqual(snapshot.timeframeLabel, row.period.label)
                XCTAssertEqual(snapshot.liveRadar?.rangeKey, box.id)
                XCTAssertFalse(snapshot.annotations.contains { $0.rangeKey == box.id })
                if let end = box.invalidatedAt {
                    let expired = PlaybookModelV4Engine.compute(symbol: "ETH-USDT-SWAP", period: row.period,
                        candles: bars, ranges: [box], cutoffTime: end)
                    XCTAssertNil(expired.liveRadar)
                }
            }
        }
    }

    func testV4LegendAndRestoredSettingsAreIndependentOfV3() throws {
        var config = ChartOverlayConfig()
        XCTAssertTrue(config.isPlaybookV3Active)
        config.toggleLegendStudy(.structureRange)
        XCTAssertTrue(config.showPlaybookModelsV4)
        XCTAssertEqual(ChartLegendStudy.structureRange.settingsTarget, .playbookV4)
        XCTAssertFalse(config.isPlaybookV3Active || config.highlightsMonday)
        XCTAssertFalse(config.showsMonthLevels || config.showsMondayLevels)
        let data = try JSONEncoder().encode(config)
        var restored = try JSONDecoder().decode(ChartOverlayConfig.self, from: data)
        XCTAssertTrue(restored.showPlaybookModelsV4)
        restored.toggleLegendStudy(.playbookV3)
        XCTAssertFalse(restored.showPlaybookModelsV4)
        XCTAssertTrue(restored.isPlaybookV3Active && restored.highlightsMonday)
        XCTAssertTrue(!restored.showsMonthLevels && restored.showsMondayLevels)

        var settings = IndicatorSettings.default
        settings.playbookV4.showM2A = false
        settings.playbookV4.minDisplayScore = 85
        let saved = try JSONDecoder().decode(IndicatorSettings.self, from: JSONEncoder().encode(settings))
        XCTAssertEqual(saved.playbookV3, .default)
        XCTAssertEqual(saved.playbookV4, settings.playbookV4)
        let old = try JSONDecoder().decode(IndicatorSettings.self, from: Data(#"{"playbookV3":{"minDisplayScore":60}}"#.utf8))
        XCTAssertEqual(old.playbookV4.minDisplayScore, 60)
    }

    // Closed OKX ETH-USDT-SWAP 1H candles ending 2026-12-17 11:00 UTC+8.
    private func ethSweep() -> [Candle] {
        let ohlc: [(Double, Double, Double, Double)] = [
            (1461.25, 1463.86, 1452.31, 1455.64), (1455.63, 1459.16, 1446.48, 1452.14),
            (1452.14, 1455.0, 1447.22, 1449.9), (1449.89, 1459.43, 1443.96, 1452.02),
            (1452.02, 1461.47, 1449.28, 1453.21), (1453.21, 1474.24, 1452.55, 1458.23),
            (1458.22, 1465.0, 1436.16, 1447.9), (1447.9, 1449.0, 1434.57, 1436.97),
            (1436.98, 1449.0, 1433.15, 1446.23), (1446.24, 1448.79, 1442.91, 1446.88),
            (1446.89, 1449.65, 1431.0, 1431.93), (1431.94, 1432.07, 1413.32, 1424.14),
            (1424.14, 1425.9, 1365.0, 1374.89), (1374.88, 1388.32, 1366.2, 1383.81),
            (1383.81, 1391.26, 1381.19, 1389.49), (1389.48, 1393.4, 1385.36, 1388.65),
            (1388.65, 1393.5, 1380.87, 1381.34), (1381.35, 1386.12, 1376.53, 1380.49),
            (1380.49, 1382.65, 1368.14, 1379.17), (1379.17, 1382.68, 1371.22, 1374.45),
            (1374.45, 1375.0, 1352.0, 1356.16), (1356.17, 1371.31, 1356.01, 1364.32),
            (1364.33, 1376.39, 1350.01, 1368.13), (1368.14, 1376.2, 1366.39, 1373.68),
            (1373.67, 1389.99, 1372.6, 1386.15), (1386.14, 1391.7, 1381.6, 1386.29),
            (1386.28, 1411.68, 1386.28, 1401.33), (1401.34, 1406.09, 1392.65, 1397.74),
            (1397.74, 1399.66, 1382.15, 1389.65), (1389.64, 1392.24, 1370.38, 1384.53),
            (1384.53, 1393.7, 1378.2, 1384.22), (1384.21, 1395.6, 1382.82, 1391.21),
            (1391.21, 1422.55, 1390.95, 1402.67), (1402.67, 1417.32, 1402.07, 1407.68),
            (1407.68, 1411.2, 1401.7, 1403.41), (1403.41, 1407.36, 1397.22, 1398.86),
            (1398.87, 1406.72, 1392.51, 1402.59), (1402.6, 1403.51, 1377.35, 1380.53),
            (1380.53, 1394.32, 1375.01, 1388.76), (1388.76, 1393.85, 1382.37, 1389.89),
            (1389.88, 1402.99, 1383.5, 1397.83), (1397.84, 1403.78, 1395.02, 1402.38),
            (1402.38, 1411.68, 1402.37, 1409.6), (1409.6, 1414.24, 1403.65, 1405.02),
            (1405.02, 1406.44, 1389.08, 1392.26), (1392.26, 1397.91, 1382.0, 1394.86),
            (1394.86, 1394.86, 1377.47, 1378.44), (1378.44, 1380.31, 1350.64, 1368.37),
            (1368.37, 1374.66, 1363.02, 1367.17), (1367.16, 1381.45, 1365.63, 1375.27),
            (1375.28, 1381.2, 1366.18, 1376.01), (1376.01, 1379.49, 1365.11, 1369.42),
            (1369.43, 1371.37, 1332.56, 1337.8), (1337.81, 1338.37, 1308.76, 1314.45),
            (1314.47, 1321.4, 1302.47, 1312.16), (1312.15, 1324.99, 1310.45, 1314.93),
            (1314.93, 1348.87, 1313.0, 1341.4), (1341.4, 1353.56, 1340.05, 1351.25),
            (1351.25, 1357.29, 1348.76, 1353.36), (1353.36, 1356.25, 1347.3, 1350.19),
            (1350.2, 1361.99, 1349.28, 1354.79), (1354.79, 1360.28, 1352.02, 1359.82),
            (1359.83, 1377.25, 1355.03, 1369.54), (1369.55, 1397.97, 1368.32, 1392.5),
            (1392.49, 1394.9, 1387.48, 1390.98),
        ]
        return ohlc.enumerated().map { i, bar in
            Candle(time: 1797242400.0 + Double(i) * 3600, open: bar.0, high: bar.1, low: bar.2, close: bar.3)
        }
    }

    func testETHLowerExtensionSurvivesBreakWithoutRevivingTheBox() throws {
        let bars = ethSweep()
        let midnight = 1_797_436_800.0
        let end = midnight + 11 * 3600
        let boxes = StructureRangeEngine.compute(candles: bars, period: .h1, cutoffTime: end,
                                                 confirmationMode: .singleSide)
        let box = try XCTUnwrap(boxes.last)
        XCTAssertEqual(box.high, 1422.55)
        XCTAssertEqual(box.highTime, midnight - 22 * 3600)
        XCTAssertEqual(box.highRetestTime, midnight - 11 * 3600)
        XCTAssertEqual(box.low, 1350.01)
        XCTAssertEqual(box.lower, 1305.18028, accuracy: 0.000001)
        XCTAssertEqual(box.invalidatedAt, midnight)
        XCTAssertFalse(box.isActive(at: end))
        func snapshot(_ source: [Candle], through time: Double, settings: PlaybookV3Settings = .default) -> PlaybookModelV3Snapshot {
            PlaybookModelV4Engine.compute(symbol: "ETH-USDT-SWAP", period: .h1, candles: source,
                ranges: boxes, settings: settings, cutoffTime: time, confirmationMode: .singleSide)
        }
        for i in bars.indices where bars[i].time >= box.readyTime {
            let cutoff = bars[i].time + 3600
            let prefix = Array(bars[...i])
            let visible = StructureRangeEngine.compute(candles: prefix, period: .h1, cutoffTime: cutoff,
                                                        confirmationMode: .singleSide)
            XCTAssertEqual(visible.last?.id, box.id)
            let replay = PlaybookModelV4Engine.compute(symbol: "ETH-USDT-SWAP", period: .h1, candles: prefix,
                ranges: visible, cutoffTime: cutoff, confirmationMode: .singleSide)
            XCTAssertEqual(replay, snapshot(bars, through: cutoff))
            if cutoff <= midnight {
                XCTAssertFalse(replay.annotations.contains(where: \.isRecovery))
            } else if cutoff < midnight + 10 * 3600 {
                XCTAssertEqual(replay.liveRadar?.kind, .m1c)
                XCTAssertEqual(replay.liveRadar?.stage, .watching)
                XCTAssertNil(replay.liveRadar?.tradePlan)
            }
        }
        let result = snapshot(bars, through: end)
        let leg = try XCTUnwrap(result.annotations.first(where: \.isRecovery))
        XCTAssertEqual(result.annotations.filter { $0.kind == .m1c }.count, 1)
        XCTAssertTrue(result.annotations.contains { $0.kind == .m3b && !$0.isLiveRange })
        XCTAssertEqual(leg.originPrice, 1302.47)
        XCTAssertEqual(leg.originTime, midnight)
        XCTAssertEqual(leg.msbPrice, 1381.45)
        XCTAssertEqual(leg.msbConfirmedTime, midnight + 10 * 3600)
        XCTAssertEqual(leg.zoneHigh, box.low)
        XCTAssertEqual(leg.zoneLow, leg.originPrice)
        XCTAssertEqual(leg.fvgLow, 1338.37)
        XCTAssertEqual(leg.fvgHigh, 1365.11)
        XCTAssertEqual(leg.retestStatusNote, "PastMid")
        XCTAssertNil(leg.entryTime)
        XCTAssertNil(leg.targetPrice)
        XCTAssertNil(result.liveRadar)
        XCTAssertEqual(result.recoveryEnds[box.id], leg.msbConfirmedTime)
        var settings = PlaybookV3Settings.default
        settings.showM1C = false
        XCTAssertFalse(snapshot(bars, through: end, settings: settings).annotations.contains(where: \.isRecovery))
        settings = .default
        settings.minDisplayScore = 95
        XCTAssertFalse(snapshot(bars, through: end, settings: settings).annotations.contains(where: \.isRecovery))
        let i = try XCTUnwrap(bars.firstIndex { $0.time == midnight })
        var forming = bars
        forming[i].confirmed = false
        for incomplete in [forming, bars.filter({ $0.time != midnight - 3600 }), bars.filter({ $0.time != midnight + 3600 })] {
            XCTAssertFalse(snapshot(incomplete, through: end).annotations.contains(where: \.isRecovery))
        }
        var shallow = bars
        shallow[i] = Candle(time: midnight, open: bars[i].open, high: bars[i].high, low: 1306, close: bars[i].close)
        XCTAssertFalse(snapshot(shallow, through: end).annotations.contains(where: \.isRecovery))
    }

    func testETHFiveMinuteRecoveryNeedsIndependentBullishRetest() throws {
        // OKX ETH-USDT-SWAP, 2026-12-16 22:00 through 03:55 UTC+8, open times.
        let ohlc: [(Double, Double, Double, Double)] = [
            (1369.43, 1371.37, 1368.0, 1368.25), (1368.25, 1368.25, 1365.39, 1365.81),
            (1365.81, 1367.5, 1364.14, 1365.61), (1365.61, 1367.09, 1360.3, 1362.23),
            (1362.24, 1362.74, 1341.64, 1346.93), (1346.93, 1349.72, 1332.56, 1341.74),
            (1341.75, 1350.9, 1339.72, 1348.38), (1348.37, 1348.52, 1337.47, 1343.16),
            (1343.16, 1346.3, 1339.93, 1341.12), (1341.12, 1346.0, 1337.76, 1337.82),
            (1337.81, 1342.2, 1336.39, 1338.59), (1338.59, 1339.12, 1333.0, 1337.8),
            (1337.81, 1338.37, 1327.04, 1331.22), (1331.22, 1335.47, 1329.22, 1331.78),
            (1331.78, 1334.81, 1325.6, 1332.51), (1332.51, 1333.72, 1323.27, 1325.56),
            (1325.56, 1327.49, 1321.03, 1321.76), (1321.76, 1325.14, 1316.15, 1320.74),
            (1320.74, 1321.89, 1314.32, 1317.28), (1317.27, 1317.44, 1311.17, 1312.77),
            (1312.76, 1318.37, 1308.76, 1317.78), (1317.78, 1323.42, 1317.78, 1322.62),
            (1322.63, 1323.5, 1315.5, 1315.69), (1315.68, 1316.31, 1311.33, 1314.45),
            (1314.47, 1317.44, 1310.33, 1314.61), (1314.61, 1316.28, 1313.04, 1313.52),
            (1313.51, 1318.22, 1312.54, 1316.34), (1316.34, 1318.31, 1312.75, 1317.07),
            (1317.07, 1321.4, 1316.47, 1316.95), (1316.95, 1316.95, 1302.47, 1308.53),
            (1308.54, 1310.75, 1305.16, 1307.04), (1307.03, 1309.0, 1303.7, 1308.04),
            (1308.04, 1313.41, 1306.43, 1311.85), (1311.85, 1314.99, 1308.72, 1313.55),
            (1313.55, 1314.99, 1310.76, 1311.79), (1311.79, 1312.74, 1308.73, 1312.16),
            (1312.15, 1317.5, 1310.9, 1315.28), (1315.28, 1316.4, 1310.45, 1315.58),
            (1315.57, 1318.4, 1315.27, 1316.45), (1316.45, 1316.45, 1313.0, 1315.13),
            (1315.13, 1316.79, 1314.65, 1315.01), (1315.01, 1316.99, 1314.03, 1315.08),
            (1315.09, 1316.35, 1311.95, 1312.24), (1312.25, 1315.41, 1311.36, 1315.1),
            (1315.1, 1319.47, 1312.5, 1319.47), (1319.46, 1324.99, 1319.0, 1319.19),
            (1319.19, 1319.19, 1315.07, 1316.46), (1316.45, 1316.68, 1313.69, 1314.93),
            (1314.93, 1315.64, 1313.0, 1315.64), (1315.63, 1317.11, 1313.7, 1315.31),
            (1315.31, 1319.09, 1315.23, 1315.71), (1315.7, 1316.9, 1313.53, 1316.42),
            (1316.42, 1320.61, 1316.29, 1318.44), (1318.43, 1322.91, 1318.43, 1320.64),
            (1320.64, 1322.17, 1319.64, 1321.37), (1321.36, 1327.14, 1320.73, 1326.75),
            (1326.76, 1327.49, 1324.18, 1326.67), (1326.67, 1335.97, 1326.31, 1335.76),
            (1335.76, 1348.87, 1334.87, 1340.53), (1340.52, 1342.3, 1338.45, 1341.4),
            (1341.4, 1344.3, 1340.05, 1341.81), (1341.8, 1345.78, 1341.62, 1345.39),
            (1345.39, 1347.57, 1342.12, 1345.39), (1345.4, 1345.68, 1341.04, 1342.43),
            (1342.42, 1346.0, 1340.68, 1343.79), (1343.78, 1346.44, 1343.53, 1344.68),
            (1344.67, 1346.48, 1343.94, 1345.78), (1345.77, 1346.82, 1342.58, 1346.64),
            (1346.65, 1347.65, 1345.0, 1346.18), (1346.18, 1353.56, 1345.64, 1350.12),
            (1350.11, 1352.22, 1348.13, 1348.97), (1348.96, 1351.7, 1348.77, 1351.25),
        ]
        let midnight = 1_797_436_800.0
        let bars = ohlc.enumerated().map { i, bar in
            Candle(time: midnight - 7200 + Double(i) * 300, open: bar.0, high: bar.1, low: bar.2, close: bar.3)
        }
        let boxes = StructureRangeEngine.compute(candles: ethSweep(), period: .h1,
            cutoffTime: midnight + 14400, confirmationMode: .singleSide)
        func leg(_ minute: Double) -> PlaybookV3Annotation? {
            PlaybookModelV4Engine.compute(symbol: "ETH-USDT-SWAP", period: .m5, candles: bars,
                ranges: boxes, cutoffTime: midnight + minute * 60, confirmationMode: .singleSide,
                rangePeriod: .h1).annotations.first(where: \.isRecovery)
        }
        XCTAssertNil(leg(29))
        XCTAssertEqual(leg(30)?.stage, .watching)
        XCTAssertEqual(leg(225)?.stage, .watching)
        for minute in [230.0, 235, 239] {
            let waiting = try XCTUnwrap(leg(minute))
            XCTAssertEqual(waiting.stage, .msbConfirmed)
            XCTAssertNil(waiting.entryTime)
            XCTAssertNil(waiting.targetPrice)
        }
        let entry = try XCTUnwrap(leg(240))
        XCTAssertEqual(entry.kind, .m1c)
        XCTAssertEqual(entry.stage, .active)
        XCTAssertEqual(entry.zoneLow, 1302.47)
        XCTAssertEqual(entry.zoneHigh, 1350.01)
        XCTAssertEqual(entry.msbPrice, 1321.4)
        XCTAssertEqual(entry.msbConfirmedTime, midnight + 230 * 60)
        XCTAssertEqual(entry.entryTime, midnight + 235 * 60)
        XCTAssertEqual(entry.entryPrice, 1351.25)
    }

    func testMondayPriceUsesOrdinaryPaletteOnlyWithV4() throws {
        let monday = try XCTUnwrap(ISO8601DateFormatter().date(from: "2026-12-14T15:00:00Z"))
        let bar = Candle(time: monday.timeIntervalSince1970, open: 10, high: 13, low: 9, close: 12)
        var config = ChartOverlayConfig()
        let original = CandleAppearance.ocean.priceBadge(bar: bar, previousClose: nil, period: .h1,
            style: .default, cloud: .default, highlightsMonday: config.highlightsMonday)
        XCTAssertEqual(original.fill, OceanCandle.mondayUp.body)
        config.showPlaybookModelsV4 = true
        let structural = CandleAppearance.ocean.priceBadge(bar: bar, previousClose: nil, period: .h1,
            style: .default, cloud: .default, highlightsMonday: config.highlightsMonday)
        XCTAssertEqual(structural.fill, OceanCandle.up.body)
    }
}

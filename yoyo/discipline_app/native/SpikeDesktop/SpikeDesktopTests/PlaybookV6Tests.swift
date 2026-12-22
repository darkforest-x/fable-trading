import AppKit
import SwiftUI
import XCTest
@testable import SpikeDesktop

final class PlaybookV6Tests: XCTestCase {
    @MainActor
    func testNativeV6ChartAndVersionStrip() throws {
        let store = WorkspaceStore()
        store.workspacePersistenceReady = false
        store.rightSidebarVisible = false
        let tab = ChartTabState(symbol: "ETH-USDT-SWAP", period: .m15)
        store.tabs = [tab]
        store.activeTabId = tab.id
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("build/V6Review")
        let output = try reviewOutputDirectory()
        let fixture = root.appendingPathComponent("ETH-15m-quotes.json")
        let hasFixture = FileManager.default.fileExists(atPath: fixture.path)
        if hasFixture {
            tab.barReplaySourceCandles = try JSONDecoder().decode([Candle].self, from: Data(contentsOf: fixture))
        } else {
            let quote = try XCTUnwrap(PlaybookModelV6Engine.bySymbol[tab.symbol]?.first { $0.price == 1378.62 })
            tab.barReplaySourceCandles = [.init(time: floor(quote.time / 900) * 900,
                                                open: 1377, high: 1380, low: 1376, close: 1379)]
        }
        tab.overlayConfig.indicatorsExpanded = false
        tab.overlayConfig.showPlaybookModelsV4 = true
        XCTAssertTrue(tab.activePlaybookSnapshot == tab.playbookModelsV4)
        tab.overlayConfig.showPlaybookModelsV6 = true
        tab.overlayConfig.v6Receipts = true
        let radar = try XCTUnwrap(tab.activePlaybookSnapshot.liveRadar)
        XCTAssertTrue(radar.riskTargetDetail.contains("笔模拟出资"))
        let data = try capture(store)
        if hasFixture { try data.write(to: output.appendingPathComponent("SPIKE-V6-ETH.png")) }
        tab.overlayConfig.isPlaybookV3Active = true
        XCTAssertTrue(tab.activePlaybookSnapshot == tab.playbookModelsV3)
    }

    @MainActor
    private func capture(_ store: WorkspaceStore) throws -> Data {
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
        RunLoop.main.run(until: Date().addingTimeInterval(0.3))
        let bitmap = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: frame))
        host.cacheDisplay(in: frame, to: bitmap)
        let data = try XCTUnwrap(bitmap.representation(using: .png, properties: [:]))
        XCTAssertGreaterThan(data.count, 10000)
        return data
    }

    private func reviewOutputDirectory() throws -> URL {
        let directory = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("build/V6Review/colors")
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        return directory
    }

    @MainActor
    func testETHStructureWithOtherIndicatorsHidden() throws {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("build/V6Review")
        let output = try reviewOutputDirectory()
        for (period, name) in [(CandlePeriod.h1, "1H"), (.m15, "15m")] {
            let fixture = root.appendingPathComponent("ETH-\(name)-range.json")
            guard FileManager.default.fileExists(atPath: fixture.path) else { throw XCTSkip("Local ETH history unavailable") }
            let store = WorkspaceStore()
            store.workspacePersistenceReady = false
            store.rightSidebarVisible = false
            let tab = ChartTabState(symbol: "ETH-USDT-SWAP", period: period)
            store.tabs = [tab]
            store.activeTabId = tab.id
            tab.barReplaySourceCandles = try JSONDecoder().decode([Candle].self, from: Data(contentsOf: fixture))
            tab.applyIndicatorSettings(store.indicatorSettings)
            tab.controller.hasInitializedFit = true
            tab.controller.spacing = period == .h1 ? 6 : 1.5
            tab.cloudV19 = SpikeCloudV19Engine.compute(
                symbol: tab.symbol, candles: tab.visibleCandles, period: period,
                backendWeeks: [], backendCloudSignals: [], cutoffTime: nil)
            let week = try XCTUnwrap(tab.cloudV19.weeks.last)
            XCTAssertEqual(week.high, 1489.94, accuracy: 0.001)
            XCTAssertEqual(week.low, 1365, accuracy: 0.001)
            tab.overlayConfig.showMonthFib = false
            tab.overlayConfig.showCloud = false
            tab.overlayConfig.showTrendline = false
            tab.overlayConfig.showMondayFib = false
            tab.overlayConfig.playbookHudCollapsed = true
            tab.overlayConfig.showPlaybookModelsV4 = true
            tab.updateStructureRanges(bars: tab.visibleCandles, now: .infinity)
            let expected = tab.displayedStructureRanges
            let box = try XCTUnwrap(expected.last)
            print("RANGE", name, expected.count, box)
            if period == .h1 { try capture(store).write(to: output.appendingPathComponent("SPIKE-V4-1H.png")) }
            tab.overlayConfig.showPlaybookModelsV6 = true
            tab.updateStructureRanges(bars: tab.visibleCandles, now: .infinity)
            XCTAssertEqual(tab.displayedStructureRanges, expected)
            XCTAssertFalse(tab.overlayConfig.showsMondayLevels || tab.overlayConfig.showsMonthLevels)
            try capture(store).write(to: output.appendingPathComponent("SPIKE-V6-\(name).png"))
            if period == .m15 {
                tab.controller.spacing = 10
                try capture(store).write(to: output.appendingPathComponent("SPIKE-V6-15m-detail.png"))
            }
            tab.pinnedStructureID = box.id
            tab.barReplayActive = true
            for time in [box.readyTime - period.seconds, box.readyTime, box.invalidatedAt ?? box.readyTime] {
                tab.barReplayCursorTime = time
                tab.updateStructureRanges(bars: tab.visibleCandles, now: time)
                XCTAssertEqual(tab.displayedStructureRanges.map(\.id), time < box.readyTime ? [] : [box.id])
                if time == box.readyTime {
                    XCTAssertNil(tab.displayedStructureRanges.last?.invalidatedAt)
                    tab.cloudV19 = SpikeCloudV19Engine.compute(
                        symbol: tab.symbol, candles: tab.visibleCandles, period: period,
                        backendWeeks: [], backendCloudSignals: [], cutoffTime: time)
                    try capture(store).write(to: output.appendingPathComponent("SPIKE-V6-\(name)-confirmed.png"))
                }
            }
            tab.pinnedStructureID = nil
            tab.overlayConfig.isPlaybookV3Active = true
            XCTAssertTrue(tab.displayedStructureRanges.isEmpty)
        }
    }

    func testV6UsesOneNativeSourceAndKeepsArchivedQuotesOptIn() throws {
        var cfg = ChartOverlayConfig()
        cfg.showCloud = false
        cfg.showMonthFib = true
        cfg.showMondayFib = true
        XCTAssertFalse(cfg.showsStructureRange(inStrategyReplay: false))
        cfg.showPlaybookModelsV4 = true
        XCTAssertTrue(cfg.showsStructureRange(inStrategyReplay: true))
        cfg.showPlaybookModelsV6 = true
        XCTAssertTrue(cfg.showsStructureRange(inStrategyReplay: false))
        XCTAssertFalse(cfg.showsStructureRange(inStrategyReplay: true))
        XCTAssertEqual(cfg.v6SettingsTarget, .playbookV4)
        XCTAssertFalse(cfg.showsReceipts(inStrategyReplay: false))
        XCTAssertFalse(cfg.showsMonthLevels || cfg.showsMondayLevels || cfg.highlightsMonday)
        XCTAssertEqual(cfg.legendStudies(inStrategyReplay: false).first, .playbookV6)
        cfg.v6Calendar = true
        cfg.v6Receipts = true
        cfg = try JSONDecoder().decode(ChartOverlayConfig.self, from: JSONEncoder().encode(cfg))
        XCTAssertFalse(cfg.showsStructureRange(inStrategyReplay: false))
        XCTAssertEqual(cfg.v6SettingsTarget, .playbookV3)
        XCTAssertTrue(!cfg.showsMonthLevels && cfg.showsMondayLevels && cfg.highlightsMonday)
        XCTAssertTrue(cfg.showsReceipts(inStrategyReplay: false))
        XCTAssertFalse(cfg.showsReceipts(inStrategyReplay: true))
        cfg.showPlaybookModelsV4 = true
        XCTAssertFalse(cfg.showsReceipts(inStrategyReplay: false))
        XCTAssertTrue(cfg.showsStructureRange(inStrategyReplay: true))
        cfg.isPlaybookV3Active = true
        XCTAssertTrue(!cfg.showsMonthLevels && cfg.showsMondayLevels && !cfg.showCloud)
    }

    func testV6MondayDisplayIsIndependentAndCalendarUsesV3Preferences() throws {
        var config = ChartOverlayConfig()
        XCTAssertFalse(V6MondayDisplayPreference.isActive(config: config, preferenceEnabled: false))
        config.showPlaybookModelsV6 = true
        XCTAssertFalse(V6MondayDisplayPreference.isActive(config: config, preferenceEnabled: false))
        XCTAssertFalse(V6MondayDisplayPreference.highlightsMonday(config: config, preferenceEnabled: false))
        XCTAssertFalse(V6MondayDisplayPreference.showsMondayLevels(config: config, preferenceEnabled: false))
        XCTAssertTrue(V6MondayDisplayPreference.highlightsMonday(config: config, preferenceEnabled: true))
        XCTAssertTrue(V6MondayDisplayPreference.showsMondayLevels(config: config, preferenceEnabled: true))
        config.showCloud = false
        XCTAssertTrue(V6MondayDisplayPreference.isActive(config: config, preferenceEnabled: true))

        config.v6Calendar = true
        XCTAssertFalse(V6MondayDisplayPreference.isActive(config: config, preferenceEnabled: true))
        XCTAssertTrue(V6MondayDisplayPreference.showsMondayLevels(config: config, preferenceEnabled: false))
        config.showMondayFib = false
        XCTAssertFalse(V6MondayDisplayPreference.showsMondayLevels(config: config, preferenceEnabled: true))
        XCTAssertTrue(V6MondayDisplayPreference.highlightsMonday(config: config, preferenceEnabled: false))

        config.v6Calendar = false
        XCTAssertTrue(V6MondayDisplayPreference.showsMondayLevels(config: config, preferenceEnabled: true))
        XCTAssertFalse(V6MondayDisplayPreference.isActive(config: config, preferenceEnabled: true, isStrategyReplay: true))

        var customConfig = ChartOverlayConfig()
        customConfig.showCloud = false
        customConfig.showPlaybookModelsV6 = true
        var customStyle = CandleStyleSettings.tvClassic
        customStyle.bodyUp.hex = 0x2A7B64
        let customAppearance = CandleAppearance.resolve(style: customStyle, config: customConfig,
                                                        palette: .playbookOcean, isStrategyReplay: false)
        XCTAssertEqual(customAppearance, .custom)
        let monday = try XCTUnwrap(ISO8601DateFormatter().date(from: "2026-12-14T15:00:00Z")).timeIntervalSince1970
        let customBar = Candle(time: monday, open: 10, high: 14, low: 9, close: 13)
        let customBadge = customAppearance.priceBadge(bar: customBar, previousClose: nil, period: .h1,
                                                      style: customStyle, cloud: .default, highlightsMonday: true)
        XCTAssertEqual(customBadge.fill, customStyle.bodyUp.opaqueColor)
        let tinted = V6MondayDisplayPreference.tinted(customStyle, color: 0x1C6A52)
        XCTAssertEqual(tinted.bodyUp.hex, 0x1C6A52)
        XCTAssertEqual(tinted.wickDown.hex, 0x1C6A52)
        XCTAssertEqual(tinted.bodyUp.opacity, customStyle.bodyUp.opacity)
        XCTAssertEqual(customStyle.bodyUp.hex, 0x2A7B64)

        let week = V19WeekRange(weekKey: "2026-12-14", startTime: 0, readyTime: 1_000,
                                expiresTime: 2_000, high: 110, low: 100)
        XCTAssertTrue(V6MondayLevelProjection.lines(weeks: [week], cutoffTime: 999,
                                                    palette: .playbookOcean, mondayWicks: [:]).isEmpty)
        let lines = V6MondayLevelProjection.lines(
            weeks: [week], cutoffTime: 1_500, palette: .playbookOcean,
            mondayWicks: [week.weekKey: MondayWickTimes(high: 1_100, low: 1_200)]
        )
        XCTAssertEqual(Set(lines.map(\.title)), Set(["上 1.618", "下 1.618", "区间高", "区间低"]))
        XCTAssertEqual(lines.first(where: { $0.title == "上 1.618" })?.price ?? 0, 116.18, accuracy: 0.000_001)
        XCTAssertEqual(lines.first(where: { $0.title == "下 1.618" })?.price ?? 0, 93.82, accuracy: 0.000_001)
        XCTAssertTrue(lines.allSatisfy { $0.endTime == 1_500 })
    }

    @MainActor
    func testBTCNativeModelsAndRangeRendering() throws {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("build/V6Review")
        let output = try reviewOutputDirectory()
        let defaults = UserDefaults.standard
        let previousMondayPreference = defaults.object(forKey: V6MondayDisplayPreference.storageKey)
        defer {
            if let previousMondayPreference {
                defaults.set(previousMondayPreference, forKey: V6MondayDisplayPreference.storageKey)
            } else {
                defaults.removeObject(forKey: V6MondayDisplayPreference.storageKey)
            }
        }
        defaults.set(false, forKey: V6MondayDisplayPreference.storageKey)
        func history(_ name: String) throws -> [Candle] {
            let url = root.appendingPathComponent("BTC-\(name)-models.json")
            guard FileManager.default.fileExists(atPath: url.path) else { throw XCTSkip("Local BTC history unavailable") }
            return try JSONDecoder().decode([Candle].self, from: Data(contentsOf: url))
        }
        let hours = try history("1H"), quarters = try history("15m")
        let store = WorkspaceStore()
        store.workspacePersistenceReady = false
        store.rightSidebarVisible = false
        let tab = ChartTabState(symbol: "BTC-USDT-SWAP", period: .h1)
        store.tabs = [tab]
        store.activeTabId = tab.id
        tab.applyIndicatorSettings(store.indicatorSettings)
        tab.barReplaySourceCandles = hours
        tab.controller.hasInitializedFit = true
        tab.controller.spacing = 5
        tab.controller.rightOffsetBars = 66
        tab.auxCloudM15Candles = quarters
        tab.btcBenchmarkH1 = hours
        tab.overlayConfig.showMonthFib = false
        tab.overlayConfig.showCloud = false
        tab.overlayConfig.showTrendline = false
        tab.overlayConfig.showMondayFib = false
        tab.overlayConfig.playbookHudCollapsed = true
        let end = try XCTUnwrap(hours.last).time + 3600
        tab.cloudV19 = SpikeCloudV19Engine.compute(symbol: tab.symbol, candles: hours, period: .h1,
            backendWeeks: [], backendCloudSignals: [], h1Candles: hours, m15Candles: quarters, cutoffTime: end)
        tab.playbookModelsV3 = PlaybookModelV3Engine.compute(symbol: tab.symbol, chartPeriod: .h1,
            evalCandles: hours, evalPeriod: .h1, m15Candles: quarters, weeks: tab.cloudV19.weeks,
            trendlines: tab.cloudV19.trendlines, btcH1Candles: hours, settings: store.indicatorSettings.playbookV3,
            isLastEvalBarLive: false, cutoffTime: end)
        tab.overlayConfig.showPlaybookModelsV4 = true
        tab.updateStructureRanges(bars: hours, now: end, trendlines: tab.cloudV19.trendlines)
        let expected = tab.displayedStructureRanges
        let box = try XCTUnwrap(expected.last)
        print("MODELS BOX", box)
        for source in [tab.playbookModelsV4, tab.playbookModelsV3] {
            print("MODELS SOURCE", source.rangeScope, source.annotations.count,
                  source.liveRadar?.badgeText ?? "none",
                  source.annotations.filter { $0.originTime > end - 8 * 86400 }.map { ($0.kind.rawValue, $0.stage.rawValue, $0.originTime) })
        }
        try capture(store).write(to: output.appendingPathComponent("SPIKE-BTC-V4.png"))
        tab.overlayConfig.showPlaybookModelsV6 = true
        tab.updateStructureRanges(bars: hours, now: end, trendlines: tab.cloudV19.trendlines)
        XCTAssertEqual(tab.displayedStructureRanges, expected)
        let view = tab.chartPlaybookSnapshot
        let settings = store.indicatorSettings
        if settings.structureRange.confirmationMode == .singleSide && settings.structureRange.useLastTest &&
            settings.playbookV4.showM3B && settings.playbookV4.minDisplayScore <= 60 && end == 1797782400 {
            XCTAssertEqual(box.high, 46150.0, accuracy: 0.01)
            XCTAssertEqual(box.low, 43651.9, accuracy: 0.01)
            let signal = try XCTUnwrap(view.annotations.first { $0.kind == .m3b && $0.originTime == 1797422400 })
            XCTAssertEqual(signal.qualityScore?.score, 60)
        }
        XCTAssertEqual(view.annotations, tab.playbookModelsV4.annotations)
        XCTAssertEqual(view.rangeScope, .structure)
        XCTAssertNil(view.liveRadar?.tradePlan)
        print("MODELS V6", view.annotations.count, view.liveRadar?.badgeText ?? "none")
        XCTAssertFalse(V6MondayLevelProjection.lines(weeks: tab.cloudV19.weeks, cutoffTime: end,
                                                     palette: .playbookOcean,
                                                     mondayWicks: tab.cloudV19.mondayWicks).isEmpty)
        try capture(store).write(to: output.appendingPathComponent("SPIKE-BTC-V6-monday-off.png"))
        defaults.set(true, forKey: V6MondayDisplayPreference.storageKey)
        try capture(store).write(to: output.appendingPathComponent("SPIKE-BTC-V6-monday-on.png"))
        let previousInk = defaults.object(forKey: RangeExtensionInk.storageKey)
        defer { defaults.set(previousInk, forKey: RangeExtensionInk.storageKey) }
        tab.overlayConfig.showCloud = true
        defaults.set(false, forKey: RangeExtensionInk.storageKey)
        try capture(store).write(to: output.appendingPathComponent("BTC-cloud-theme.png"))
        defaults.set(true, forKey: RangeExtensionInk.storageKey)
        try capture(store).write(to: output.appendingPathComponent("BTC-cloud-unified.png"))
        XCTAssertEqual(tab.displayedStructureRanges, expected)
        XCTAssertEqual(tab.chartPlaybookSnapshot, view)
        tab.overlayConfig.showCloud = false
        tab.overlayConfig.v6Calendar = true
        XCTAssertEqual(tab.chartPlaybookSnapshot.annotations, tab.playbookModelsV3.annotations)
        XCTAssertEqual(tab.chartPlaybookSnapshot.liveRadar?.kind, tab.playbookModelsV3.liveRadar?.kind)
        XCTAssertNil(tab.chartPlaybookSnapshot.liveRadar?.tradePlan)
        XCTAssertFalse(V6MondayDisplayPreference.isActive(config: tab.overlayConfig,
                                                          preferenceEnabled: defaults.bool(forKey: V6MondayDisplayPreference.storageKey)))
        try capture(store).write(to: output.appendingPathComponent("SPIKE-BTC-V6-calendar.png"))
        tab.overlayConfig.v6Calendar = false
        XCTAssertEqual(tab.chartPlaybookSnapshot, view)
    }

    func testCanRestoreEachVersionAndHideOnlyResearch() throws {
        var cfg = ChartOverlayConfig()
        cfg.structurePins = ["existing": "range"]
        let original = try JSONEncoder().encode(cfg)
        XCTAssertFalse(String(decoding: original, as: UTF8.self).contains("researchEnabled"))
        cfg = try JSONDecoder().decode(ChartOverlayConfig.self, from: original)
        XCTAssertTrue(cfg.isPlaybookV3Active)
        cfg.showPlaybookModelsV4 = true
        XCTAssertFalse(cfg.showPlaybookModelsV6)
        cfg.showPlaybookModelsV6 = true
        XCTAssertFalse(cfg.showPlaybookModelsV4 || cfg.isPlaybookV3Active)
        XCTAssertTrue(cfg.needsCalendarRadar && cfg.needsStructureRadar)
        let studies = cfg.legendStudies(inStrategyReplay: false)
        XCTAssertTrue(studies.contains(.playbookV6))
        XCTAssertFalse(studies.contains(.playbookV3) || studies.contains(.structureRange))
        XCTAssertFalse(cfg.legendStudies(inStrategyReplay: true).contains(.playbookV6))
        cfg = try JSONDecoder().decode(ChartOverlayConfig.self, from: JSONEncoder().encode(cfg))
        XCTAssertTrue(cfg.showPlaybookModelsV6)
        cfg.toggleLegendStudy(.playbookV6)
        XCTAssertFalse(cfg.showPlaybookModelsV6 || cfg.needsCalendarRadar || cfg.needsStructureRadar)
        cfg.toggleLegendStudy(.playbookV6)
        cfg.isPlaybookV3Active = true
        XCTAssertFalse(cfg.showPlaybookModelsV6 || cfg.showPlaybookModelsV4)
        cfg.showPlaybookModelsV6 = true
        cfg.showPlaybookModelsV4 = true
        XCTAssertFalse(cfg.showPlaybookModelsV6 || cfg.isPlaybookV3Active)
        XCTAssertEqual(cfg.structurePins, ["existing": "range"])
    }

    func testBundleAndAllQuoteBoundaries() throws {
        let book = try XCTUnwrap(PlaybookModelV6Engine.archive)
        XCTAssertEqual(book.orders.count, 410)
        XCTAssertEqual(book.orders.filter(\.funded).count, 122)
        XCTAssertEqual(PlaybookModelV6Engine.bySymbol.count, 26)
        for t in book.orders {
            let bar = Candle(time: t.time - 300, open: t.price, high: t.price, low: t.price, close: t.price)
            let at = PlaybookModelV6Engine.marks(symbol: t.symbol, period: .m5, bars: [bar], cutoff: t.time)
            XCTAssertTrue(at.contains { $0.quote == t && $0.bar == 0 })
            XCTAssertTrue(PlaybookModelV6Engine.marks(symbol: t.symbol, period: .m5, bars: [bar], cutoff: t.time - 1).isEmpty)
        }
    }

    func testETHQuoteWaitsForReplayBarCloseAndDoesNotLeakAcrossSymbolsOrGaps() throws {
        let symbol = "ETH-USDT-SWAP"
        let order = try XCTUnwrap(PlaybookModelV6Engine.bySymbol[symbol]?.first {
            $0.model == "M2-A" && $0.price == 1378.62 && $0.funded
        })
        let start = floor(order.time / 900) * 900
        func marks(_ time: Double, _ confirmed: Bool, _ cutoff: Double, _ pair: String) -> [PlaybookModelV6Engine.Mark] {
            let bar = Candle(time: time, open: 1377, high: 1380, low: 1376, close: 1379, confirmed: confirmed)
            return PlaybookModelV6Engine.marks(symbol: pair, period: .m15, bars: [bar], cutoff: cutoff)
        }
        XCTAssertTrue(marks(start, true, order.time, symbol).isEmpty)
        XCTAssertTrue(marks(start, false, start + 900, symbol).isEmpty)
        XCTAssertTrue(marks(start - 900, true, start + 900, symbol).isEmpty)
        XCTAssertTrue(marks(start, true, start + 900, "BTC-USDT-SWAP").isEmpty)
        XCTAssertEqual(marks(start, true, start + 900, symbol).map(\.quote), [order])
    }

    func testWatchNeverExposesAnOrderOrFutureHistory() throws {
        let input = PlaybookV3LiveRadar(
            rangeKey: "test", rangeScope: .structure, timeframeLabel: "15m", kind: .m3a,
            stage: .active, badgeText: "test", headline: "", triggerDetail: "", riskTargetDetail: "",
            warningNote: nil, factorTags: [], retestRemainingSec: nil, isLong: true,
            tradePlan: .init(isLong: true, kind: .m3a, entryTime: 0, entryPrice: 1, tpPrice: 3,
                             tpMidPrice: 2, slPrice: 0.9, note: "test"))
        let native = PlaybookModelV3Snapshot(fingerprint: "test", rangeScope: .structure, timeframeLabel: "15m",
                                            annotations: [], liveRadar: input)
        let chart = PlaybookModelV6Engine.chart(native)
        XCTAssertEqual(chart.liveRadar?.kind, .m3a)
        XCTAssertEqual(chart.liveRadar?.stage, .active)
        XCTAssertNil(chart.liveRadar?.tradePlan)
        XCTAssertNotNil(native.liveRadar?.tradePlan)
        let bar = Candle(time: 900, open: 1, high: 2, low: 1, close: 2)
        func snapshot(_ cutoff: Double) -> PlaybookModelV3Snapshot {
            PlaybookModelV6Engine.preview(calendar: input, structure: nil, symbol: "ETH-USDT-SWAP",
                                          period: .m15, bars: [bar], cutoff: cutoff)
        }
        XCTAssertFalse(try XCTUnwrap(snapshot(1799).liveRadar).headline.contains("M3-A"))
        let result = snapshot(1800)
        XCTAssertTrue(try XCTUnwrap(result.liveRadar).headline.contains("M3-A"))
        XCTAssertNil(result.liveRadar?.tradePlan)
        XCTAssertNil(result.historyStats)
        XCTAssertTrue(result.annotations.isEmpty)
    }
}

import XCTest
@testable import SpikeDesktop

final class ChartIndicatorLegendTests: XCTestCase {
    func testEyeKeepsRowAndRemoveDropsItUntilReenabled() {
        for study in ChartLegendStudy.allCases {
            var cfg = ChartOverlayConfig()
            cfg[keyPath: study.visibility] = true
            cfg.toggleLegendStudy(study)
            XCTAssertFalse(cfg[keyPath: study.visibility], study.rawValue)
            XCTAssertTrue(cfg.legendStudies(inStrategyReplay: false).contains(study), study.rawValue)
            cfg.toggleLegendStudy(study)
            XCTAssertTrue(cfg[keyPath: study.visibility], study.rawValue)
            cfg.removeLegendStudy(study)
            XCTAssertFalse(cfg[keyPath: study.visibility], study.rawValue)
            XCTAssertFalse(cfg.legendStudies(inStrategyReplay: false).contains(study), study.rawValue)
            cfg[keyPath: study.visibility] = true
            XCTAssertEqual(cfg.legendStudies(inStrategyReplay: false).filter { $0 == study }.count, 1)
        }
    }

    func testRemovedHiddenRowsStayRemovedAfterWorkspaceRestore() throws {
        var cfg = ChartOverlayConfig(showMonthFib: false, showMondayFib: false, showCloud: false, showTrendline: false)
        let old = try JSONEncoder().encode(cfg)
        XCTAssertNil(try JSONDecoder().decode(ChartOverlayConfig.self, from: old).legendState)
        cfg.toggleLegendStudy(.playbookV3)
        for row in cfg.legendStudies(inStrategyReplay: false) { cfg.removeLegendStudy(row) }
        let tab = PersistedChartTab(symbol: "ETH-USDT-SWAP", period: "15m", overlay: cfg)
        let data = try JSONEncoder().encode(tab)
        let restored = try JSONDecoder().decode(PersistedChartTab.self, from: data)
        XCTAssertTrue(restored.overlay.legendStudies(inStrategyReplay: false).isEmpty)
        XCTAssertEqual(restored, tab)
    }

    func testCloudGroupPreservesPartialSelectionAcrossHideAndRemove() {
        var cfg = ChartOverlayConfig(showMondayFib: false, showCloud: true, showTrendline: true)
        cfg.toggleLegendStudy(.cloudV19)
        XCTAssertFalse(cfg.showCloud || cfg.showTrendline || cfg.showMondayFib)
        cfg.toggleLegendStudy(.cloudV19)
        XCTAssertTrue(cfg.showCloud && cfg.showTrendline)
        XCTAssertFalse(cfg.showMondayFib)
        cfg.toggleLegendStudy(.cloudV19)
        cfg.removeLegendStudy(.cloudV19)
        cfg.setCloudBandFromMenu(true)
        XCTAssertTrue(cfg.legendStudies(inStrategyReplay: false).contains(.cloudV19))
        XCTAssertTrue(cfg.showCloud && cfg.showTrendline)
        XCTAssertFalse(cfg.showMondayFib)
    }

    func testModelVisibilityRespectsReplayAndVersionSelection() {
        var cfg = ChartOverlayConfig()
        XCTAssertFalse(cfg.legendStudies(inStrategyReplay: true).contains(.playbookV3))
        cfg.showPlaybookModelsV4 = true
        XCTAssertFalse(cfg.legendStudies(inStrategyReplay: false).contains(.playbookV3))
        XCTAssertTrue(cfg.legendStudies(inStrategyReplay: false).contains(.structureRange))
        XCTAssertEqual(ChartLegendStudy.structureRange.settingsTarget, .playbookV4)
        cfg.removeLegendStudy(.structureRange)
        cfg.isPlaybookV3Active = true
        XCTAssertFalse(cfg.legendStudies(inStrategyReplay: false).contains(.structureRange))
        XCTAssertTrue(cfg.legendStudies(inStrategyReplay: false).contains(.playbookV3))
    }
}

import SwiftUI
import XCTest
@testable import SpikeDesktop

final class CandleAppearanceTests: XCTestCase {
    func testDefaultOceanStyleDoesNotDependOnThemeOrCloudVisibility() {
        for theme in ThemeMode.visualPresets + [.system] {
            for scheme in [ColorScheme.light, .dark] {
                let palette = TerminalPalette.resolve(theme, systemScheme: scheme, accent: .emerald)
                for showCloud in [true, false] {
                    for usePalette in [true, false] {
                        var config = ChartOverlayConfig()
                        config.showCloud = showCloud
                        config.useV19CandlePalette = usePalette
                        for replay in [true, false] {
                            let mode = CandleAppearance.resolve(style: .default, config: config,
                                                                palette: palette, isStrategyReplay: replay)
                            XCTAssertEqual(mode, .ocean)
                            XCTAssertEqual(mode.keyColor(in: palette), TerminalPalette.playbookOcean.v19CandleKey)
                        }
                    }
                }
            }
        }
        XCTAssertEqual(OceanCandle.up.body, Color(hex: 0x6F99B5))
        XCTAssertEqual(OceanCandle.down.body, Color(hex: 0x273748))
        XCTAssertEqual(OceanCandle.mondayUp.body, Color(hex: 0x2CA67A))
        XCTAssertEqual(OceanCandle.mondayDown.body, Color(hex: 0x1C6A52))
    }

    func testUnlockPreservesLegacyPaletteAndCustomTemplates() {
        var config = ChartOverlayConfig()
        var style = CandleStyleSettings.default
        style.pinOceanCandles = false
        XCTAssertEqual(CandleAppearance.resolve(style: style, config: config, palette: .playbookOcean,
                                               isStrategyReplay: false), .ocean)
        let classic = TerminalPalette.resolve(.tvClassic, systemScheme: .dark)
        XCTAssertEqual(CandleAppearance.resolve(style: style, config: config, palette: classic,
                                               isStrategyReplay: false), .cloud)
        XCTAssertEqual(CandleAppearance.resolve(style: style, config: config, palette: classic,
                                               isStrategyReplay: true), .custom)
        config.useV19CandlePalette = false
        for template in [CandleStyleSettings.tvClassic, .tvTealRed, .monochromePro, .hollowClassic] {
            XCTAssertEqual(CandleAppearance.resolve(style: template, config: config, palette: classic,
                                                   isStrategyReplay: false), .custom)
        }
    }

    func testMigrationAndUnpinningKeepManualSwatches() throws {
        var style = CandleStyleSettings.hollowClassic
        style.bodyDown.hex = 0xAB1357
        let data = try JSONEncoder().encode(style)
        var legacy = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        legacy["pinOceanCandles"] = nil
        let stored = try JSONSerialization.data(withJSONObject: legacy)
        var restored = try XCTUnwrap(SettingsPersistence.decodeMerged(CandleStyleSettings.self, from: stored, defaultValue: .default))
        XCTAssertTrue(restored.pinOceanCandles)
        restored.pinOceanCandles = false
        XCTAssertEqual(restored, style)
        XCTAssertEqual(try JSONDecoder().decode(CandleStyleSettings.self, from: JSONEncoder().encode(restored)), style)
    }

    func testPriceAxisFollowsOceanEvenWithContraryManualPreviousClose() throws {
        let monday = try XCTUnwrap(ISO8601DateFormatter().date(from: "2026-12-14T15:00:00Z")).timeIntervalSince1970
        var style = CandleStyleSettings.default
        style.colorBasedOnPrevClose = true
        func badge(_ time: Double, close: Double) -> Color {
            let bar = Candle(time: time, open: 10, high: 14, low: 4, close: close, volume: 1, confirmed: false)
            return CandleAppearance.ocean.priceBadge(bar: bar, previousClose: 14, period: .h1,
                                                     style: style, cloud: .default).fill
        }
        XCTAssertEqual(badge(monday, close: 9), OceanCandle.mondayUp.body)
        XCTAssertEqual(badge(monday + 86_400, close: 12), OceanCandle.up.body)
        XCTAssertEqual(badge(monday + 86_400, close: 8), Color(hex: 0x33485E))
    }
}

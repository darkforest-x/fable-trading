import SwiftUI

/// Chart colors are independent of the workspace chrome. Unpinning restores the
/// original per-tab indicator palette or the user's custom candle swatches.
enum CandleAppearance: Equatable {
    case ocean, cloud, custom

    static func resolve(style: CandleStyleSettings, config: ChartOverlayConfig,
                        palette: TerminalPalette, isStrategyReplay: Bool) -> Self {
        if style.pinOceanCandles { return .ocean }
        guard !isStrategyReplay, config.showCloud, config.useV19CandlePalette else { return .custom }
        return palette.usesPlaybookOceanStyle ? .ocean : .cloud
    }

    func keyColor(in palette: TerminalPalette) -> Color {
        self == .ocean ? TerminalPalette.playbookOcean.v19CandleKey : palette.v19CandleKey
    }

    func priceBadge(bar: Candle, previousClose: Double?, period: CandlePeriod,
                    style: CandleStyleSettings, cloud: CloudV19Settings, highlightsMonday: Bool = true) -> (fill: Color, text: Color) {
        if self == .custom {
            let up = style.colorBasedOnPrevClose ? previousClose.map { bar.close >= $0 } ?? bar.isBullish : bar.isBullish
            let swatch = up ? style.bodyUp : style.bodyDown
            return (swatch.opaqueColor, swatch.contrastingTextColor)
        }
        if highlightsMonday && SpikeCloudV19Engine.isNyMonday(epochSeconds: bar.time, periodSeconds: period.seconds) {
            return (self == .ocean ? OceanCandle.mondayUp.body : Color(hex: cloud.mondayCandleHex),
                    Color(hex: 0x0B1215))
        }
        if self == .ocean {
            return (bar.isBullish ? OceanCandle.up.body : Color(hex: 0x33485E), Color(hex: 0xF0F7FC))
        }
        return (Color(hex: cloud.ordinaryCandleHex), .white)
    }
}

enum V6MondayDisplayPreference {
    static let storageKey = "spike.desktop.v6.mondayDisplayEnabled"

    // Preserve wick, opacity and hollow-body preferences without changing any saved swatches.
    static func tinted(_ original: CandleStyleSettings, color: UInt32) -> CandleStyleSettings {
        var style = original
        style.bodyUp.hex = color
        style.bodyDown.hex = color
        style.wickUp.hex = color
        style.wickDown.hex = color
        style.borderUp.hex = color
        style.borderDown.hex = color
        return style
    }

    static func isActive(config: ChartOverlayConfig, preferenceEnabled: Bool,
                         isStrategyReplay: Bool = false) -> Bool {
        preferenceEnabled && config.showPlaybookModelsV6 && !config.v6Calendar && !isStrategyReplay
    }

    static func highlightsMonday(config: ChartOverlayConfig, preferenceEnabled: Bool,
                                 isStrategyReplay: Bool = false) -> Bool {
        config.highlightsMonday || isActive(config: config, preferenceEnabled: preferenceEnabled,
                                            isStrategyReplay: isStrategyReplay)
    }

    static func showsMondayLevels(config: ChartOverlayConfig, preferenceEnabled: Bool,
                                  isStrategyReplay: Bool = false) -> Bool {
        config.showsMondayLevels || isActive(config: config, preferenceEnabled: preferenceEnabled,
                                             isStrategyReplay: isStrategyReplay)
    }
}

/// Body, wick and border colors shared by the chart and both preview surfaces.
struct OceanCandle {
    let body: Color
    let edge: Color

    static let up = Self(body: Color(hex: 0x6F99B5), edge: Color(hex: 0x8AB3CD))
    static let down = Self(body: Color(hex: 0x273748), edge: Color(hex: 0x53687D))
    static let mondayUp = Self(body: Color(hex: 0x2CA67A), edge: Color(hex: 0x3EC292))
    static let mondayDown = Self(body: Color(hex: 0x1C6A52), edge: Color(hex: 0x2A8467))
}

extension DesktopCandleCanvas {
    var candleAppearance: CandleAppearance {
        .resolve(style: candleStyle, config: config.wrappedValue, palette: palette,
                 isStrategyReplay: replayPayload != nil)
    }

    var candleKeyWindows: [V19KeyWindow] {
        let options = config.wrappedValue
        guard options.showV19KeyCandles, options.showCloud, options.useV19CandlePalette,
              replayPayload == nil else { return [] }
        return cloudV19.keyCandleWindows
    }

    var showsV6MondayOverlay: Bool {
        V6MondayDisplayPreference.isActive(config: config.wrappedValue,
                                           preferenceEnabled: v6MondayDisplayPreference,
                                           isStrategyReplay: replayPayload != nil)
    }

    var showsV7MondayOverlay: Bool {
        isV7CanvasActive && indicatorSettings.playbookV7.highlightMondayCandles
    }

    var tintsCustomMondayCandles: Bool {
        showsV6MondayOverlay || showsV7MondayOverlay
    }

    var highlightsMondayCandles: Bool {
        if isV7CanvasActive {
            return indicatorSettings.playbookV7.highlightMondayCandles
        }
        return V6MondayDisplayPreference.highlightsMonday(config: config.wrappedValue,
                                                          preferenceEnabled: v6MondayDisplayPreference,
                                                          isStrategyReplay: replayPayload != nil)
    }

    func priceBadge(at index: Int) -> (fill: Color, text: Color) {
        let bars = activeBars
        let style = tintsCustomMondayCandles && candleAppearance == .custom &&
            SpikeCloudV19Engine.isNyMonday(epochSeconds: bars[index].time, periodSeconds: activePeriod.seconds)
            ? V6MondayDisplayPreference.tinted(candleStyle, color: indicatorSettings.cloudV19.mondayCandleHex)
            : candleStyle
        return candleAppearance.priceBadge(bar: bars[index], previousClose: index > 0 ? bars[index - 1].close : nil,
                                           period: activePeriod, style: style, cloud: indicatorSettings.cloudV19,
                                           highlightsMonday: highlightsMondayCandles)
    }
}

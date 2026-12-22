import SwiftUI

enum ThemeMode: String, CaseIterable, Codable, Identifiable {
    /// 1:1 TradingView macOS default from user's reference: dark obsidian chrome + pure white crisp chart canvas.
    case tvClassic
    /// Playbook Ocean Slate (#0D1721 deep ocean canvas + #080F16 chrome + calm ice-blue / Monday-emerald candles).
    case playbookOcean
    /// Eye-friendly TradingView Midnight Slate (#131722 canvas + #1B1F2B chrome) for long night sessions.
    case midnightSlate
    /// True OLED dark (#060709 pure-black canvas + #0D0E12 chrome).
    case dark
    /// Warm paper light (#F7F5F0 soft paper canvas + #EFECE5 chrome) for comfortable daytime glare reduction.
    case warmPaper
    /// Graphite warm dark terminal (#141517 canvas + #1C1D20 chrome).
    case graphiteAmber
    /// Crisp pure light (#FFFFFF canvas + #EAEDF3 chrome).
    case light
    /// Follows macOS appearance (maps dark -> midnightSlate, light -> light).
    case system

    var id: String { rawValue }

    /// The explicit visual preset cards displayed in the Appearance Popover grid.
    static let visualPresets: [ThemeMode] = [
        .tvClassic, .playbookOcean, .midnightSlate,
        .dark, .warmPaper, .graphiteAmber,
        .light,
    ]

    var label: String {
        switch self {
        case .tvClassic: return "TV 经典"
        case .playbookOcean: return "深海冰蓝"
        case .midnightSlate: return "午夜海蓝"
        case .dark: return "纯黑 OLED"
        case .warmPaper: return "暖纸浅色"
        case .graphiteAmber: return "彭博炭灰"
        case .light: return "全浅色"
        case .system: return "跟随系统"
        }
    }

    var colorScheme: ColorScheme? {
        switch self {
        case .tvClassic, .playbookOcean, .midnightSlate, .dark, .graphiteAmber: return .dark
        case .light, .warmPaper: return .light
        case .system: return nil
        }
    }

    /// Miniature preview colors for the visual theme picker cards.
    var previewChromeHex: UInt32 {
        switch self {
        case .tvClassic: return 0x0E0F13
        case .playbookOcean: return 0x080F16
        case .midnightSlate: return 0x1B1F2B
        case .dark: return 0x0D0E12
        case .warmPaper: return 0xEFECE5
        case .graphiteAmber: return 0x1C1D20
        case .light: return 0xEAEDF3
        case .system: return 0x1B1F2B
        }
    }

    var previewCanvasHex: UInt32 {
        switch self {
        case .tvClassic: return 0xFFFFFF
        case .playbookOcean: return 0x0D1721
        case .midnightSlate: return 0x131722
        case .dark: return 0x060709
        case .warmPaper: return 0xF7F5F0
        case .graphiteAmber: return 0x141517
        case .light: return 0xFFFFFF
        case .system: return 0x131722
        }
    }

    var previewAccentDotHex: UInt32? {
        switch self {
        case .graphiteAmber: return 0xF59E0B
        case .playbookOcean: return 0x74B6D6
        default: return nil
        }
    }
}

/// Shared density profile for native terminal controls, chart annotations, and external readers.
enum AppDensity: String, CaseIterable, Codable, Identifiable {
    case compact
    case standard
    case comfortable

    static let storageKey = "spike.desktop.density"
    static let defaultValue = AppDensity.standard

    static var current: AppDensity {
        resolve(rawValue: UserDefaults.standard.string(forKey: storageKey))
    }

    static func resolve(rawValue: String?) -> AppDensity {
        guard let rawValue else { return defaultValue }
        return AppDensity(rawValue: rawValue) ?? defaultValue
    }

    var id: String { rawValue }

    var label: String {
        switch self {
        case .compact: return "紧凑"
        case .standard: return "标准"
        case .comfortable: return "舒适"
        }
    }

    var primaryFontSize: CGFloat {
        switch self {
        case .compact: return 12
        case .standard: return 13
        case .comfortable: return 14
        }
    }

    var watchlistRowHeight: CGFloat {
        switch self {
        case .compact: return 28
        case .standard: return 34
        case .comfortable: return 40
        }
    }

    var toolbarHeight: CGFloat {
        switch self {
        case .compact: return 34
        case .standard: return 40
        case .comfortable: return 46
        }
    }

    /// Main annotation size is 10/11/12pt; nearby label styles keep their relative hierarchy.
    var chartAnnotationFontSize: CGFloat {
        switch self {
        case .compact: return 10
        case .standard: return 11
        case .comfortable: return 12
        }
    }

    func annotationFontSize(for baseSize: CGFloat) -> CGFloat {
        baseSize + chartAnnotationFontSize - AppDensity.standard.chartAnnotationFontSize
    }
}

private struct AppDensityEnvironmentKey: EnvironmentKey {
    static let defaultValue = AppDensity.defaultValue
}

extension EnvironmentValues {
    var appDensity: AppDensity {
        get { self[AppDensityEnvironmentKey.self] }
        set { self[AppDensityEnvironmentKey.self] = newValue }
    }
}

/// 5 curated primary accent presets selectable from the Appearance Popover.
enum AccentPreset: String, CaseIterable, Codable, Identifiable {
    case tvBlue
    case emerald
    case amber
    case indigo
    case slate

    var id: String { rawValue }

    var label: String {
        switch self {
        case .tvBlue: return "经典蓝"
        case .emerald: return "翡翠绿"
        case .amber: return "琥珀金"
        case .indigo: return "靛紫"
        case .slate: return "极简石墨"
        }
    }

    func hex(dark: Bool) -> UInt32 {
        switch self {
        case .tvBlue: return 0x2962FF
        case .emerald: return dark ? 0x10B981 : 0x059669
        case .amber: return dark ? 0xF59E0B : 0xD97706
        case .indigo: return dark ? 0x7C3AED : 0x6D28D9
        case .slate: return dark ? 0x94A3B8 : 0x475569
        }
    }

    var swatchHex: UInt32 {
        switch self {
        case .tvBlue: return 0x2962FF
        case .emerald: return 0x10B981
        case .amber: return 0xF59E0B
        case .indigo: return 0x7C3AED
        case .slate: return 0x94A3B8
        }
    }

    var hexLabel: String {
        String(format: "#%06X", swatchHex)
    }

    func color(dark: Bool) -> Color {
        Color(hex: hex(dark: dark))
    }

    func softColor(dark: Bool) -> Color {
        Color(hex: hex(dark: dark), opacity: dark ? 0.20 : 0.13)
    }
}

/// High-contrast palettes calibrated to TradingView macOS, SPIKE V1.9, and S+A semantic tokens.
struct TerminalPalette {
    let darkChrome: Bool
    let darkCanvas: Bool

    let gutterBg: Color
    let titlebarBg: Color
    let tabActiveBg: Color
    let chromeBg: Color
    let sidebarBg: Color
    let canvasBg: Color
    let hairline: Color
    let canvasHairline: Color
    let gridLine: Color

    let textPrimary: Color
    let textSecondary: Color
    let textMuted: Color
    let canvasTextPrimary: Color
    let canvasTextSecondary: Color
    let canvasTextMuted: Color
    /// TradingView crosshair axis pill background (#2A2E39 on dark OLED, #131722 on light).
    let crosshairBadgeBg: Color
    let crosshairBadgeFg: Color

    let accent: Color
    let accentSoft: Color
    /// Monochrome TradingView active control tokens (no loud blue chrome).
    let controlActiveBg: Color
    let controlActiveFg: Color
    let solidActiveBg: Color
    let solidActiveFg: Color
    let rowSelectedBg: Color
    let rowHoverBg: Color

    let bull: Color
    let bullSoft: Color
    let bear: Color
    let bearSoft: Color
    /// Dedicated crisp candlestick colors (user's TV chart green #4CAF50 / red #E53935), separate from Watchlist teal-green UI accents.
    let candleBull: Color
    let candleBear: Color
    let warn: Color

    // Built-in indicators calibrated 1:1 to `spike_signal_cloud_v1_9.pine` & `month_first_week_1618_v1_5.pine`
    let monthZoneFill: Color
    let month1618: Color
    let monthBoundary: Color
    let monday1618Upper: Color
    let monday1618Lower: Color
    let mondayRange: Color
    let midpointLine: Color
    let innerFibUpper: Color
    let innerFibLower: Color
    let cloudBull: Color
    let cloudBear: Color
    let cloudBorderBull: Color
    let cloudBorderBear: Color
    let trendlineColor: Color

    // SPIKE Cloud V1.9 exact tokens
    let v19CandleOrdinary: Color
    let v19CandleMonday: Color
    let v19CandleKey: Color
    let v19ProfitFill: Color
    let v19LossFill: Color
    let v19RInk: Color
    let v19FibLine: Color
    let v19ExtremaLine: Color
    var usesPlaybookOceanStyle: Bool = false

    // MARK: - S+A Semantic Surface & Status Tokens (replaces scattered hardcoded Color(red:/hex:))

    var cardElevatedBg: Color {
        darkChrome ? tabActiveBg.opacity(0.92) : rowSelectedBg.opacity(0.75)
    }

    var controlTrackBg: Color {
        darkChrome ? Color.white.opacity(0.065) : Color.black.opacity(0.05)
    }

    var controlSurfaceBg: Color {
        darkChrome ? Color.white.opacity(0.05) : Color.white
    }

    var subtleHoverBg: Color {
        darkChrome ? Color.white.opacity(0.08) : Color.black.opacity(0.045)
    }

    var statusSuccess: Color { bull }
    var statusWarn: Color { warn }
    var statusDanger: Color { bear }
    var statusInfo: Color { accent }

    /// Semantic Order Signal V3.0 tier colors calibrated for both dark & light chrome readability.
    func orderV3TierColor(_ key: String) -> Color {
        switch key {
        case "agg_perfect": return darkChrome ? Color(hex: 0xFBBF24) : Color(hex: 0xB45309)
        case "agg": return darkChrome ? Color(hex: 0xFB923C) : Color(hex: 0xC2410C)
        case "spa": return darkChrome ? Color(hex: 0x2DD4BF) : Color(hex: 0x0F766E)
        case "real": return darkChrome ? Color(hex: 0xFB7185) : Color(hex: 0xBE123C)
        default: return accent
        }
    }

    func withAccent(_ preset: AccentPreset) -> TerminalPalette {
        let a = preset.color(dark: darkChrome)
        let aSoft = preset.softColor(dark: darkChrome)
        return TerminalPalette(
            darkChrome: darkChrome,
            darkCanvas: darkCanvas,
            gutterBg: gutterBg,
            titlebarBg: titlebarBg,
            tabActiveBg: tabActiveBg,
            chromeBg: chromeBg,
            sidebarBg: sidebarBg,
            canvasBg: canvasBg,
            hairline: hairline,
            canvasHairline: canvasHairline,
            gridLine: gridLine,
            textPrimary: textPrimary,
            textSecondary: textSecondary,
            textMuted: textMuted,
            canvasTextPrimary: canvasTextPrimary,
            canvasTextSecondary: canvasTextSecondary,
            canvasTextMuted: canvasTextMuted,
            crosshairBadgeBg: crosshairBadgeBg,
            crosshairBadgeFg: crosshairBadgeFg,
            accent: a,
            accentSoft: aSoft,
            controlActiveBg: controlActiveBg,
            controlActiveFg: controlActiveFg,
            solidActiveBg: solidActiveBg,
            solidActiveFg: solidActiveFg,
            rowSelectedBg: rowSelectedBg,
            rowHoverBg: rowHoverBg,
            bull: bull,
            bullSoft: bullSoft,
            bear: bear,
            bearSoft: bearSoft,
            candleBull: candleBull,
            candleBear: candleBear,
            warn: warn,
            monthZoneFill: monthZoneFill,
            month1618: month1618,
            monthBoundary: monthBoundary,
            monday1618Upper: monday1618Upper,
            monday1618Lower: monday1618Lower,
            mondayRange: mondayRange,
            midpointLine: midpointLine,
            innerFibUpper: innerFibUpper,
            innerFibLower: innerFibLower,
            cloudBull: cloudBull,
            cloudBear: cloudBear,
            cloudBorderBull: cloudBorderBull,
            cloudBorderBear: cloudBorderBear,
            trendlineColor: trendlineColor,
            v19CandleOrdinary: v19CandleOrdinary,
            v19CandleMonday: v19CandleMonday,
            v19CandleKey: v19CandleKey,
            v19ProfitFill: v19ProfitFill,
            v19LossFill: v19LossFill,
            v19RInk: v19RInk,
            v19FibLine: v19FibLine,
            v19ExtremaLine: v19ExtremaLine,
            usesPlaybookOceanStyle: usesPlaybookOceanStyle
        )
    }

    static func resolve(_ mode: ThemeMode, systemScheme: ColorScheme, accent: AccentPreset = .tvBlue) -> TerminalPalette {
        let base: TerminalPalette
        switch mode {
        case .tvClassic: base = .tvClassic
        case .playbookOcean: base = .playbookOcean
        case .midnightSlate: base = .midnightSlate
        case .dark: base = .dark
        case .warmPaper: base = .warmPaper
        case .graphiteAmber: base = .graphiteAmber
        case .light: base = .light
        case .system: base = systemScheme == .dark ? .midnightSlate : .light
        }
        return accent == .tvBlue ? base : base.withAccent(accent)
    }

    /// Playbook Ocean Slate (#0D1721 deep ocean canvas + #080F16 chrome + calm ice-blue & Monday-emerald candles).
    static let playbookOcean = TerminalPalette(
        darkChrome: true,
        darkCanvas: true,
        gutterBg: Color(hex: 0x080F16),
        titlebarBg: Color(hex: 0x080F16),
        tabActiveBg: Color(hex: 0x162534),
        chromeBg: Color(hex: 0x0B141E),
        sidebarBg: Color(hex: 0x0B141E),
        canvasBg: Color(hex: 0x0D1721),
        hairline: Color(hex: 0x1C2C3B),
        canvasHairline: Color(hex: 0x1C2C3B),
        gridLine: Color(hex: 0x142230),
        textPrimary: Color(hex: 0xE6EFF7),
        textSecondary: Color(hex: 0x9BB2C7),
        textMuted: Color(hex: 0x677E93),
        canvasTextPrimary: Color(hex: 0xE6EFF7),
        canvasTextSecondary: Color(hex: 0x8BA3B8),
        canvasTextMuted: Color(hex: 0x62788D),
        crosshairBadgeBg: Color(hex: 0x1F3244),
        crosshairBadgeFg: Color(hex: 0xE6EFF7),
        accent: Color(hex: 0x74B6D6),
        accentSoft: Color(hex: 0x74B6D6, opacity: 0.18),
        controlActiveBg: Color(hex: 0x1B2D3E),
        controlActiveFg: Color(hex: 0xE6EFF7),
        solidActiveBg: Color(hex: 0xE6EFF7),
        solidActiveFg: Color(hex: 0x080F16),
        rowSelectedBg: Color(hex: 0x142332),
        rowHoverBg: Color(hex: 0x111E2B),
        bull: Color(hex: 0x34C796),
        bullSoft: Color(hex: 0x34C796, opacity: 0.16),
        bear: Color(hex: 0xE05A6D),
        bearSoft: Color(hex: 0xE05A6D, opacity: 0.16),
        candleBull: Color(hex: 0x6F99B5),
        candleBear: Color(hex: 0x273748),
        warn: Color(hex: 0xE08963),
        monthZoneFill: Color.clear,
        month1618: Color(hex: 0xE08963, opacity: 0.78),
        monthBoundary: Color(hex: 0x62869D, opacity: 0.68),
        monday1618Upper: Color(hex: 0x4E788E),
        monday1618Lower: Color(hex: 0x4E788E),
        mondayRange: Color(hex: 0x62869D),
        midpointLine: Color(hex: 0x465D71),
        innerFibUpper: Color(hex: 0x74B6D6),
        innerFibLower: Color(hex: 0x5E9BB8),
        cloudBull: Color(hex: 0x34C796, opacity: 0.13),
        cloudBear: Color(hex: 0xE05A6D, opacity: 0.14),
        cloudBorderBull: Color(hex: 0x34C796, opacity: 0.22),
        cloudBorderBear: Color(hex: 0xE05A6D, opacity: 0.22),
        trendlineColor: Color(hex: 0x74B6D6),
        v19CandleOrdinary: Color(hex: 0x6F99B5),
        v19CandleMonday: Color(hex: 0x2CA67A),
        v19CandleKey: Color(hex: 0x74B6D6),
        v19ProfitFill: Color(hex: 0x34C796, opacity: 0.20),
        v19LossFill: Color(hex: 0xE05A6D, opacity: 0.22),
        v19RInk: Color(hex: 0x34C796),
        v19FibLine: Color(hex: 0x4E788E),
        v19ExtremaLine: Color(hex: 0x62869D),
        usesPlaybookOceanStyle: true
    )

    /// 1:1 reference TradingView macOS look: pure obsidian #000000 gutters + #0E1015 chrome panels + crisp #FFFFFF canvas.
    static let tvClassic = TerminalPalette(
        darkChrome: true,
        darkCanvas: false,
        gutterBg: Color(hex: 0x000000),
        titlebarBg: Color(hex: 0x000000),
        tabActiveBg: Color(hex: 0x1A1C22),
        chromeBg: Color(hex: 0x0E0F13),
        sidebarBg: Color(hex: 0x0E0F13),
        canvasBg: Color(hex: 0xFFFFFF),
        hairline: Color(hex: 0x22242C),
        canvasHairline: Color(hex: 0xE6E9F0),
        gridLine: Color(hex: 0xF3F5F9),
        textPrimary: Color(hex: 0xD1D4DC),
        textSecondary: Color(hex: 0x868993),
        textMuted: Color(hex: 0x5D606B),
        canvasTextPrimary: Color(hex: 0x131722),
        canvasTextSecondary: Color(hex: 0x5D606B),
        canvasTextMuted: Color(hex: 0x787B86),
        crosshairBadgeBg: Color(hex: 0x131722),
        crosshairBadgeFg: Color(hex: 0xFFFFFF),
        accent: Color(hex: 0x2962FF),
        accentSoft: Color(hex: 0x2962FF, opacity: 0.20),
        controlActiveBg: Color(hex: 0x24262E),
        controlActiveFg: Color(hex: 0xFFFFFF),
        solidActiveBg: Color(hex: 0xFFFFFF),
        solidActiveFg: Color(hex: 0x09090B),
        rowSelectedBg: Color(hex: 0x1A1C23),
        rowHoverBg: Color(hex: 0x15171C),
        bull: Color(hex: 0x22AB94),
        bullSoft: Color(hex: 0x22AB94, opacity: 0.18),
        bear: Color(hex: 0xF23645),
        bearSoft: Color(hex: 0xF23645, opacity: 0.18),
        candleBull: Color(hex: 0x4CAF50),
        candleBear: Color(hex: 0xE53935),
        warn: Color(hex: 0xF59E0B),
        monthZoneFill: Color.clear,
        month1618: Color(hex: 0xC93248, opacity: 0.78),
        monthBoundary: Color(hex: 0x8E94A0, opacity: 0.72),
        monday1618Upper: Color(hex: 0xC93248),
        monday1618Lower: Color(hex: 0x087F69),
        mondayRange: Color(hex: 0x9399A2),
        midpointLine: Color(hex: 0x787B86),
        innerFibUpper: Color(hex: 0x408DDD),
        innerFibLower: Color(hex: 0x8A6CBD),
        cloudBull: Color(hex: 0x37A989, opacity: 0.20),
        cloudBear: Color(hex: 0xD16A81, opacity: 0.18),
        cloudBorderBull: Color(hex: 0x37A989, opacity: 0.22),
        cloudBorderBear: Color(hex: 0xD16A81, opacity: 0.20),
        trendlineColor: Color(hex: 0x2B2F36),
        v19CandleOrdinary: Color(hex: 0x8B9099),
        v19CandleMonday: Color(hex: 0x30D158),
        v19CandleKey: Color(hex: 0x0A84FF),
        v19ProfitFill: Color(hex: 0x10B981, opacity: 0.23),
        v19LossFill: Color(hex: 0xF43F5E, opacity: 0.27),
        v19RInk: Color(hex: 0x009B6B),
        v19FibLine: Color(hex: 0x17191D),
        v19ExtremaLine: Color(hex: 0x9399A2)
    )

    /// Eye-friendly TradingView Midnight Slate (#131722 canvas + #1B1F2B chrome + #0B0E14 outer shell).
    static let midnightSlate = TerminalPalette(
        darkChrome: true,
        darkCanvas: true,
        gutterBg: Color(hex: 0x0B0E14),
        titlebarBg: Color(hex: 0x0B0E14),
        tabActiveBg: Color(hex: 0x252B3B),
        chromeBg: Color(hex: 0x171B26),
        sidebarBg: Color(hex: 0x171B26),
        canvasBg: Color(hex: 0x131722),
        hairline: Color(hex: 0x2A3042),
        canvasHairline: Color(hex: 0x23293A),
        gridLine: Color(hex: 0x1C2130),
        textPrimary: Color(hex: 0xE2E8F0),
        textSecondary: Color(hex: 0x94A3B8),
        textMuted: Color(hex: 0x64748B),
        canvasTextPrimary: Color(hex: 0xE2E8F0),
        canvasTextSecondary: Color(hex: 0x9AA5B8),
        canvasTextMuted: Color(hex: 0x677286),
        crosshairBadgeBg: Color(hex: 0x363C4E),
        crosshairBadgeFg: Color(hex: 0xF8FAFC),
        accent: Color(hex: 0x2962FF),
        accentSoft: Color(hex: 0x2962FF, opacity: 0.20),
        controlActiveBg: Color(hex: 0x2A3142),
        controlActiveFg: Color(hex: 0xFFFFFF),
        solidActiveBg: Color(hex: 0xF1F5F9),
        solidActiveFg: Color(hex: 0x0B0E14),
        rowSelectedBg: Color(hex: 0x202636),
        rowHoverBg: Color(hex: 0x1C2230),
        bull: Color(hex: 0x10B981),
        bullSoft: Color(hex: 0x10B981, opacity: 0.18),
        bear: Color(hex: 0xEF4444),
        bearSoft: Color(hex: 0xEF4444, opacity: 0.18),
        candleBull: Color(hex: 0x26A69A),
        candleBear: Color(hex: 0xEF5350),
        warn: Color(hex: 0xF59E0B),
        monthZoneFill: Color.clear,
        month1618: Color(hex: 0xE05A66, opacity: 0.80),
        monthBoundary: Color(hex: 0x7A8599, opacity: 0.65),
        monday1618Upper: Color(hex: 0xF23645),
        monday1618Lower: Color(hex: 0x10B981),
        mondayRange: Color(hex: 0x94A3B8),
        midpointLine: Color(hex: 0x8E97A8),
        innerFibUpper: Color(hex: 0x60A5FA),
        innerFibLower: Color(hex: 0xA78BFA),
        cloudBull: Color(hex: 0x2DB88F, opacity: 0.24),
        cloudBear: Color(hex: 0xD2647C, opacity: 0.23),
        cloudBorderBull: Color(hex: 0x2DB88F, opacity: 0.28),
        cloudBorderBear: Color(hex: 0xD2647C, opacity: 0.26),
        trendlineColor: Color(hex: 0x7DD3FC),
        v19CandleOrdinary: Color(hex: 0x94A3B8),
        v19CandleMonday: Color(hex: 0x34D399),
        v19CandleKey: Color(hex: 0x38BDF8),
        v19ProfitFill: Color(hex: 0x10B981, opacity: 0.26),
        v19LossFill: Color(hex: 0xF43F5E, opacity: 0.28),
        v19RInk: Color(hex: 0x34D399),
        v19FibLine: Color(hex: 0xCBD5E1),
        v19ExtremaLine: Color(hex: 0x94A3B8)
    )

    /// Warm eye-comfort paper light palette (#F7F5F0 soft warm canvas + #EFECE5 chrome).
    static let warmPaper = TerminalPalette(
        darkChrome: false,
        darkCanvas: false,
        gutterBg: Color(hex: 0xE6E2D8),
        titlebarBg: Color(hex: 0xEBE7DE),
        tabActiveBg: Color(hex: 0xFBF9F5),
        chromeBg: Color(hex: 0xF3F0E9),
        sidebarBg: Color(hex: 0xF3F0E9),
        canvasBg: Color(hex: 0xF7F5F0),
        hairline: Color(hex: 0xDDD8CC),
        canvasHairline: Color(hex: 0xE3DEC4),
        gridLine: Color(hex: 0xECE8DE),
        textPrimary: Color(hex: 0x1F2328),
        textSecondary: Color(hex: 0x57534E),
        textMuted: Color(hex: 0x78716C),
        canvasTextPrimary: Color(hex: 0x1C1917),
        canvasTextSecondary: Color(hex: 0x57534E),
        canvasTextMuted: Color(hex: 0x78716C),
        crosshairBadgeBg: Color(hex: 0x292524),
        crosshairBadgeFg: Color(hex: 0xFAF9F6),
        accent: Color(hex: 0x2962FF),
        accentSoft: Color(hex: 0x2962FF, opacity: 0.12),
        controlActiveBg: Color(hex: 0xE5E0D5),
        controlActiveFg: Color(hex: 0x1C1917),
        solidActiveBg: Color(hex: 0x1C1917),
        solidActiveFg: Color(hex: 0xFAF9F6),
        rowSelectedBg: Color(hex: 0xE9E4D9),
        rowHoverBg: Color(hex: 0xEFECE3),
        bull: Color(hex: 0x0F766E),
        bullSoft: Color(hex: 0x0F766E, opacity: 0.12),
        bear: Color(hex: 0xDC2626),
        bearSoft: Color(hex: 0xDC2626, opacity: 0.12),
        candleBull: Color(hex: 0x2E7D32),
        candleBear: Color(hex: 0xC62828),
        warn: Color(hex: 0xB45309),
        monthZoneFill: Color.clear,
        month1618: Color(hex: 0xBE123C, opacity: 0.78),
        monthBoundary: Color(hex: 0x8A8378, opacity: 0.72),
        monday1618Upper: Color(hex: 0xBE123C),
        monday1618Lower: Color(hex: 0x0F766E),
        mondayRange: Color(hex: 0x8A8378),
        midpointLine: Color(hex: 0x78716C),
        innerFibUpper: Color(hex: 0x2563EB),
        innerFibLower: Color(hex: 0x7C3AED),
        cloudBull: Color(hex: 0x0F766E, opacity: 0.17),
        cloudBear: Color(hex: 0xBE123C, opacity: 0.15),
        cloudBorderBull: Color(hex: 0x0F766E, opacity: 0.24),
        cloudBorderBear: Color(hex: 0xBE123C, opacity: 0.22),
        trendlineColor: Color(hex: 0x292524),
        v19CandleOrdinary: Color(hex: 0x8C857B),
        v19CandleMonday: Color(hex: 0x16A34A),
        v19CandleKey: Color(hex: 0x0284C7),
        v19ProfitFill: Color(hex: 0x059669, opacity: 0.20),
        v19LossFill: Color(hex: 0xE11D48, opacity: 0.22),
        v19RInk: Color(hex: 0x047857),
        v19FibLine: Color(hex: 0x292524),
        v19ExtremaLine: Color(hex: 0x8A8378)
    )

    /// Graphite warm dark pro terminal (#141517 canvas + #1C1D20 chrome + subtle warm amber accents).
    static let graphiteAmber = TerminalPalette(
        darkChrome: true,
        darkCanvas: true,
        gutterBg: Color(hex: 0x0C0C0E),
        titlebarBg: Color(hex: 0x0C0C0E),
        tabActiveBg: Color(hex: 0x27282D),
        chromeBg: Color(hex: 0x1B1C20),
        sidebarBg: Color(hex: 0x1B1C20),
        canvasBg: Color(hex: 0x141517),
        hairline: Color(hex: 0x2E2F34),
        canvasHairline: Color(hex: 0x25262B),
        gridLine: Color(hex: 0x1C1D21),
        textPrimary: Color(hex: 0xE7E5E4),
        textSecondary: Color(hex: 0xA8A29E),
        textMuted: Color(hex: 0x78716C),
        canvasTextPrimary: Color(hex: 0xE7E5E4),
        canvasTextSecondary: Color(hex: 0xA8A29E),
        canvasTextMuted: Color(hex: 0x78716C),
        crosshairBadgeBg: Color(hex: 0x33343A),
        crosshairBadgeFg: Color(hex: 0xFAFAF9),
        accent: Color(hex: 0xF59E0B),
        accentSoft: Color(hex: 0xF59E0B, opacity: 0.20),
        controlActiveBg: Color(hex: 0x2B2C31),
        controlActiveFg: Color(hex: 0xFFFFFF),
        solidActiveBg: Color(hex: 0xF59E0B),
        solidActiveFg: Color(hex: 0x111113),
        rowSelectedBg: Color(hex: 0x24252A),
        rowHoverBg: Color(hex: 0x202126),
        bull: Color(hex: 0x22C55E),
        bullSoft: Color(hex: 0x22C55E, opacity: 0.18),
        bear: Color(hex: 0xEF4444),
        bearSoft: Color(hex: 0xEF4444, opacity: 0.18),
        candleBull: Color(hex: 0x22C55E),
        candleBear: Color(hex: 0xEF4444),
        warn: Color(hex: 0xFBBF24),
        monthZoneFill: Color.clear,
        month1618: Color(hex: 0xF59E0B, opacity: 0.80),
        monthBoundary: Color(hex: 0x78716C, opacity: 0.70),
        monday1618Upper: Color(hex: 0xF87171),
        monday1618Lower: Color(hex: 0x34D399),
        mondayRange: Color(hex: 0xA8A29E),
        midpointLine: Color(hex: 0x9C9690),
        innerFibUpper: Color(hex: 0xFBBF24),
        innerFibLower: Color(hex: 0xFB923C),
        cloudBull: Color(hex: 0x22C55E, opacity: 0.20),
        cloudBear: Color(hex: 0xEF4444, opacity: 0.20),
        cloudBorderBull: Color(hex: 0x22C55E, opacity: 0.26),
        cloudBorderBear: Color(hex: 0xEF4444, opacity: 0.26),
        trendlineColor: Color(hex: 0xFCD34D),
        v19CandleOrdinary: Color(hex: 0x9CA3AF),
        v19CandleMonday: Color(hex: 0x4ADE80),
        v19CandleKey: Color(hex: 0xFBBF24),
        v19ProfitFill: Color(hex: 0x22C55E, opacity: 0.24),
        v19LossFill: Color(hex: 0xEF4444, opacity: 0.26),
        v19RInk: Color(hex: 0x4ADE80),
        v19FibLine: Color(hex: 0xD6D3D1),
        v19ExtremaLine: Color(hex: 0xA8A29E)
    )

    static let light = TerminalPalette(
        darkChrome: false,
        darkCanvas: false,
        gutterBg: Color(hex: 0xE2E6EE),
        titlebarBg: Color(hex: 0xEAEDF3),
        tabActiveBg: Color(hex: 0xFFFFFF),
        chromeBg: Color(hex: 0xFFFFFF),
        sidebarBg: Color(hex: 0xFFFFFF),
        canvasBg: Color(hex: 0xFFFFFF),
        hairline: Color(hex: 0xE2E6EE),
        canvasHairline: Color(hex: 0xE6E9F0),
        gridLine: Color(hex: 0xF3F5F9),
        textPrimary: Color(hex: 0x131722),
        textSecondary: Color(hex: 0x50535E),
        textMuted: Color(hex: 0x787B86),
        canvasTextPrimary: Color(hex: 0x131722),
        canvasTextSecondary: Color(hex: 0x5D606B),
        canvasTextMuted: Color(hex: 0x787B86),
        crosshairBadgeBg: Color(hex: 0x131722),
        crosshairBadgeFg: Color(hex: 0xFFFFFF),
        accent: Color(hex: 0x2962FF),
        accentSoft: Color(hex: 0xEBF4FF),
        controlActiveBg: Color(hex: 0xE8ECF2),
        controlActiveFg: Color(hex: 0x131722),
        solidActiveBg: Color(hex: 0x131722),
        solidActiveFg: Color(hex: 0xFFFFFF),
        rowSelectedBg: Color(hex: 0xEFF2F7),
        rowHoverBg: Color(hex: 0xF5F7FA),
        bull: Color(hex: 0x089981),
        bullSoft: Color(hex: 0xECFDF5),
        bear: Color(hex: 0xF23645),
        bearSoft: Color(hex: 0xFFF1F2),
        candleBull: Color(hex: 0x4CAF50),
        candleBear: Color(hex: 0xE53935),
        warn: Color(hex: 0xD97706),
        monthZoneFill: Color.clear,
        month1618: Color(hex: 0xC93248, opacity: 0.78),
        monthBoundary: Color(hex: 0x8E94A0, opacity: 0.72),
        monday1618Upper: Color(hex: 0xC93248),
        monday1618Lower: Color(hex: 0x087F69),
        mondayRange: Color(hex: 0x9399A2),
        midpointLine: Color(hex: 0x787B86),
        innerFibUpper: Color(hex: 0x408DDD),
        innerFibLower: Color(hex: 0x8A6CBD),
        cloudBull: Color(hex: 0x37A989, opacity: 0.20),
        cloudBear: Color(hex: 0xD16A81, opacity: 0.18),
        cloudBorderBull: Color(hex: 0x37A989, opacity: 0.22),
        cloudBorderBear: Color(hex: 0xD16A81, opacity: 0.20),
        trendlineColor: Color(hex: 0x2B2F36),
        v19CandleOrdinary: Color(hex: 0x8B9099),
        v19CandleMonday: Color(hex: 0x30D158),
        v19CandleKey: Color(hex: 0x0A84FF),
        v19ProfitFill: Color(hex: 0x10B981, opacity: 0.23),
        v19LossFill: Color(hex: 0xF43F5E, opacity: 0.27),
        v19RInk: Color(hex: 0x009B6B),
        v19FibLine: Color(hex: 0x17191D),
        v19ExtremaLine: Color(hex: 0x9399A2)
    )

    /// True OLED dark mode (#000000 gutters + #060709 deep pure-black canvas, aligned 1:1 to TradingView macOS Dark).
    static let dark = TerminalPalette(
        darkChrome: true,
        darkCanvas: true,
        gutterBg: Color(hex: 0x000000),
        titlebarBg: Color(hex: 0x000000),
        tabActiveBg: Color(hex: 0x1A1C22),
        chromeBg: Color(hex: 0x0D0E12),
        sidebarBg: Color(hex: 0x0D0E12),
        canvasBg: Color(hex: 0x060709),
        hairline: Color(hex: 0x22242C),
        canvasHairline: Color(hex: 0x1B1E26),
        gridLine: Color(hex: 0x12141B),
        textPrimary: Color(hex: 0xD1D4DC),
        textSecondary: Color(hex: 0x868993),
        textMuted: Color(hex: 0x5D606B),
        canvasTextPrimary: Color(hex: 0xD1D4DC),
        canvasTextSecondary: Color(hex: 0x9598A1),
        canvasTextMuted: Color(hex: 0x626672),
        crosshairBadgeBg: Color(hex: 0x2A2E39),
        crosshairBadgeFg: Color(hex: 0xF0F3FA),
        accent: Color(hex: 0x2962FF),
        accentSoft: Color(hex: 0x2962FF, opacity: 0.18),
        controlActiveBg: Color(hex: 0x22242C),
        controlActiveFg: Color(hex: 0xFFFFFF),
        solidActiveBg: Color(hex: 0xFFFFFF),
        solidActiveFg: Color(hex: 0x000000),
        rowSelectedBg: Color(hex: 0x181A22),
        rowHoverBg: Color(hex: 0x14161C),
        bull: Color(hex: 0x22AB94),
        bullSoft: Color(hex: 0x22AB94, opacity: 0.18),
        bear: Color(hex: 0xF23645),
        bearSoft: Color(hex: 0xF23645, opacity: 0.18),
        candleBull: Color(hex: 0x4CAF50),
        candleBear: Color(hex: 0xE53935),
        warn: Color(hex: 0xF59E0B),
        monthZoneFill: Color.clear,
        month1618: Color(hex: 0xC94B53, opacity: 0.78),
        monthBoundary: Color(hex: 0x6A707E, opacity: 0.65),
        monday1618Upper: Color(hex: 0xF23645),
        monday1618Lower: Color(hex: 0x089981),
        mondayRange: Color(hex: 0x9399A2),
        midpointLine: Color(hex: 0x8E929B),
        innerFibUpper: Color(hex: 0x60A5FA),
        innerFibLower: Color(hex: 0xA78BFA),
        cloudBull: Color(hex: 0x2DB88F, opacity: 0.24),
        cloudBear: Color(hex: 0xD2647C, opacity: 0.23),
        cloudBorderBull: Color(hex: 0x2DB88F, opacity: 0.25),
        cloudBorderBear: Color(hex: 0xD2647C, opacity: 0.24),
        trendlineColor: Color(hex: 0x92DCE5),
        v19CandleOrdinary: Color(hex: 0x8B9099),
        v19CandleMonday: Color(hex: 0x30D158),
        v19CandleKey: Color(hex: 0x0A84FF),
        v19ProfitFill: Color(hex: 0x10B981, opacity: 0.28),
        v19LossFill: Color(hex: 0xF43F5E, opacity: 0.30),
        v19RInk: Color(hex: 0x23E6AD),
        v19FibLine: Color(hex: 0xD1D4DC),
        v19ExtremaLine: Color(hex: 0x9399A2)
    )

    /// 1:1 `dual_ma_v1_1.pine` (black / blue / purple SMA+EMA thin line palette).
    static let maColors: [(kind: String, period: Int, label: String, color: Color)] = [
        ("sma", 20, "SMA20", Color(hex: 0x131722, opacity: 0.62)),
        ("ema", 20, "EMA20", Color(hex: 0x131722, opacity: 0.42)),
        ("sma", 60, "SMA60", Color(hex: 0x2962FF, opacity: 0.60)),
        ("ema", 60, "EMA60", Color(hex: 0x2962FF, opacity: 0.40)),
        ("sma", 120, "SMA120", Color(hex: 0x9C27B0, opacity: 0.52)),
        ("ema", 120, "EMA120", Color(hex: 0x9C27B0, opacity: 0.34)),
    ]
}

extension Color {
    init(hex: UInt32, opacity: Double = 1) {
        self.init(
            red: Double((hex >> 16) & 0xFF) / 255.0,
            green: Double((hex >> 8) & 0xFF) / 255.0,
            blue: Double(hex & 0xFF) / 255.0,
            opacity: opacity
        )
    }
}

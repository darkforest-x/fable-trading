import Foundation
import SwiftUI

/// Global window & panel translucent glass material intensity.
enum GlassAppearanceMode: String, CaseIterable, Codable, Identifiable {
    case liquid
    case subtle
    case solid

    var id: String { rawValue }

    var label: String {
        switch self {
        case .liquid: return "通透玻璃"
        case .subtle: return "轻度磨砂"
        case .solid: return "纯色模式"
        }
    }

    var isTranslucent: Bool { self != .solid }

    /// Chrome panel tint opacity (top bar, left rail, right watchlist sidebar, status bar).
    /// Calibrated so `.liquid` looks genuinely airy & glassy, `.subtle` feels softly frosted, and `.solid` is 100% opaque.
    func chromeTintOpacity(dark: Bool) -> Double {
        switch self {
        case .liquid: return dark ? 0.22 : 0.28
        case .subtle: return dark ? 0.54 : 0.62
        case .solid: return 1.0
        }
    }

    /// Chart canvas tint opacity: lets wallpaper colors softly breathe through in `.liquid` while keeping candles razor-sharp.
    func canvasTintOpacity(dark: Bool) -> Double {
        switch self {
        case .liquid: return dark ? 0.48 : 0.54
        case .subtle: return dark ? 0.74 : 0.78
        case .solid: return 1.0
        }
    }

    /// Outer gutter opacity between floating glass panels.
    func gutterOpacity(dark: Bool) -> Double {
        switch self {
        case .liquid: return dark ? 0.06 : 0.04
        case .subtle: return dark ? 0.34 : 0.20
        case .solid: return 1.0
        }
    }
}

/// Which indicator settings sheet is currently open.
enum IndicatorSettingsTarget: String, Identifiable, Equatable {
    case cloudV19
    case monthFib
    case dualMA
    case orderSignalV3

    var id: String { rawValue }

    var title: String {
        switch self {
        case .cloudV19: return "SPIKE 云带 V1.9"
        case .monthFib: return "月首周 1.618 V1.5"
        case .dualMA: return "双均线 V1.1"
        case .orderSignalV3: return "做单指标 V3.0 (1:1 正式版)"
        }
    }
}

/// Signal confirmation timeframe for `SPIKE 云带 V1.9` reference boxes (default 12H).
enum CloudPlanTimeframe: String, CaseIterable, Codable, Identifiable {
    case m15 = "15m"
    case h1 = "1H"
    case h4 = "4H"
    case h12 = "12H"

    var id: String { rawValue }
    var label: String { rawValue }

    var seconds: Double {
        switch self {
        case .m15: return 900
        case .h1: return 3_600
        case .h4: return 14_400
        case .h12: return 43_200
        }
    }

    var candlePeriod: CandlePeriod {
        switch self {
        case .m15: return .m15
        case .h1: return .h1
        case .h4: return .h4
        case .h12: return .h12
        }
    }
}

/// Customizable inputs & visual styles for `SPIKE 云带 V1.9` (1:1 TradingView indicator settings).
struct CloudV19Settings: Codable, Equatable {
    // Inputs
    var planTimeframe: CloudPlanTimeframe = .h12
    /// When `planTimeframe` is faster than 12H (`15m`/`1H`/`4H`), lock EMA20/50 direction & cloud-flip exits
    /// to UTC 12H while confirming wick-reclaim early on `planTimeframe`. At default `12H`, both modes are identical.
    var lock12HCloudDirection: Bool = true
    var btcEthStopPct: Double = 1.5
    var otherStopPct: Double = 3.0
    var tlShowSupport: Bool = false
    var tlLeftGuide: Bool = true
    var tlSwing: Int = 3
    var tlMinSpan: Int = 72
    var tlGap: Int = 24
    var tlNearAtr: Double = 0.65
    var tlMaxGap: Double = 5.0

    // Styles
    var cloudBullHex: UInt32 = 0x2DB88F
    var cloudBearHex: UInt32 = 0xD2647C
    var cloudOpacity: Double = 0.22
    var profitFillHex: UInt32 = 0x10B981
    var lossFillHex: UInt32 = 0xF43F5E
    var planOpacity: Double = 0.26
    /// Optional visual switch (OFF by default): shade the retrospective pre-confirmation zone
    /// (`1.618 -> confirmed bar close`) darker and keep first-bar exited plans visible (1x plan bar width).
    var distinguishPreConfirmZone: Bool = false
    var showRLabels: Bool = false
    var mondayCandleHex: UInt32 = 0x30D158
    var ordinaryCandleHex: UInt32 = 0x8B9099
    var tlResistanceDarkHex: UInt32 = 0x92DCE5
    var tlResistanceLightHex: UInt32 = 0x2B2F36
    var tlSupportHex: UInt32 = 0xEAAE67
    var tlLineWidth: Double = 1.05
    var tlHistoryOpacity: Double = 0.34
    var mondayLineWidth: Double = 1.0

    static let `default` = CloudV19Settings()

    enum CodingKeys: String, CodingKey {
        case planTimeframe, lock12HCloudDirection, btcEthStopPct, otherStopPct
        case tlShowSupport, tlLeftGuide, tlSwing, tlMinSpan, tlGap, tlNearAtr, tlMaxGap
        case cloudBullHex, cloudBearHex, cloudOpacity, profitFillHex, lossFillHex, planOpacity
        case distinguishPreConfirmZone, showRLabels
        case mondayCandleHex, ordinaryCandleHex, tlResistanceDarkHex, tlResistanceLightHex
        case tlSupportHex, tlLineWidth, tlHistoryOpacity, mondayLineWidth
    }

    init(
        planTimeframe: CloudPlanTimeframe = .h12,
        lock12HCloudDirection: Bool = true,
        btcEthStopPct: Double = 1.5,
        otherStopPct: Double = 3.0,
        tlShowSupport: Bool = false,
        tlLeftGuide: Bool = true,
        tlSwing: Int = 3,
        tlMinSpan: Int = 72,
        tlGap: Int = 24,
        tlNearAtr: Double = 0.65,
        tlMaxGap: Double = 5.0,
        cloudBullHex: UInt32 = 0x2DB88F,
        cloudBearHex: UInt32 = 0xD2647C,
        cloudOpacity: Double = 0.22,
        profitFillHex: UInt32 = 0x10B981,
        lossFillHex: UInt32 = 0xF43F5E,
        planOpacity: Double = 0.26,
        distinguishPreConfirmZone: Bool = false,
        showRLabels: Bool = false,
        mondayCandleHex: UInt32 = 0x30D158,
        ordinaryCandleHex: UInt32 = 0x8B9099,
        tlResistanceDarkHex: UInt32 = 0x92DCE5,
        tlResistanceLightHex: UInt32 = 0x2B2F36,
        tlSupportHex: UInt32 = 0xEAAE67,
        tlLineWidth: Double = 1.05,
        tlHistoryOpacity: Double = 0.34,
        mondayLineWidth: Double = 1.0
    ) {
        self.planTimeframe = planTimeframe
        self.lock12HCloudDirection = lock12HCloudDirection
        self.btcEthStopPct = btcEthStopPct
        self.otherStopPct = otherStopPct
        self.tlShowSupport = tlShowSupport
        self.tlLeftGuide = tlLeftGuide
        self.tlSwing = tlSwing
        self.tlMinSpan = tlMinSpan
        self.tlGap = tlGap
        self.tlNearAtr = tlNearAtr
        self.tlMaxGap = tlMaxGap
        self.cloudBullHex = cloudBullHex
        self.cloudBearHex = cloudBearHex
        self.cloudOpacity = cloudOpacity
        self.profitFillHex = profitFillHex
        self.lossFillHex = lossFillHex
        self.planOpacity = planOpacity
        self.distinguishPreConfirmZone = distinguishPreConfirmZone
        self.showRLabels = showRLabels
        self.mondayCandleHex = mondayCandleHex
        self.ordinaryCandleHex = ordinaryCandleHex
        self.tlResistanceDarkHex = tlResistanceDarkHex
        self.tlResistanceLightHex = tlResistanceLightHex
        self.tlSupportHex = tlSupportHex
        self.tlLineWidth = tlLineWidth
        self.tlHistoryOpacity = tlHistoryOpacity
        self.mondayLineWidth = mondayLineWidth
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        planTimeframe = try c.decodeIfPresent(CloudPlanTimeframe.self, forKey: .planTimeframe) ?? .h12
        lock12HCloudDirection = try c.decodeIfPresent(Bool.self, forKey: .lock12HCloudDirection) ?? true
        btcEthStopPct = try c.decodeIfPresent(Double.self, forKey: .btcEthStopPct) ?? 1.5
        otherStopPct = try c.decodeIfPresent(Double.self, forKey: .otherStopPct) ?? 3.0
        tlShowSupport = try c.decodeIfPresent(Bool.self, forKey: .tlShowSupport) ?? false
        tlLeftGuide = try c.decodeIfPresent(Bool.self, forKey: .tlLeftGuide) ?? true
        tlSwing = try c.decodeIfPresent(Int.self, forKey: .tlSwing) ?? 3
        tlMinSpan = try c.decodeIfPresent(Int.self, forKey: .tlMinSpan) ?? 72
        tlGap = try c.decodeIfPresent(Int.self, forKey: .tlGap) ?? 24
        tlNearAtr = try c.decodeIfPresent(Double.self, forKey: .tlNearAtr) ?? 0.65
        tlMaxGap = try c.decodeIfPresent(Double.self, forKey: .tlMaxGap) ?? 5.0
        cloudBullHex = try c.decodeIfPresent(UInt32.self, forKey: .cloudBullHex) ?? 0x2DB88F
        cloudBearHex = try c.decodeIfPresent(UInt32.self, forKey: .cloudBearHex) ?? 0xD2647C
        cloudOpacity = try c.decodeIfPresent(Double.self, forKey: .cloudOpacity) ?? 0.22
        profitFillHex = try c.decodeIfPresent(UInt32.self, forKey: .profitFillHex) ?? 0x10B981
        lossFillHex = try c.decodeIfPresent(UInt32.self, forKey: .lossFillHex) ?? 0xF43F5E
        planOpacity = try c.decodeIfPresent(Double.self, forKey: .planOpacity) ?? 0.26
        distinguishPreConfirmZone = try c.decodeIfPresent(Bool.self, forKey: .distinguishPreConfirmZone) ?? false
        showRLabels = try c.decodeIfPresent(Bool.self, forKey: .showRLabels) ?? false
        mondayCandleHex = try c.decodeIfPresent(UInt32.self, forKey: .mondayCandleHex) ?? 0x30D158
        ordinaryCandleHex = try c.decodeIfPresent(UInt32.self, forKey: .ordinaryCandleHex) ?? 0x8B9099
        tlResistanceDarkHex = try c.decodeIfPresent(UInt32.self, forKey: .tlResistanceDarkHex) ?? 0x92DCE5
        tlResistanceLightHex = try c.decodeIfPresent(UInt32.self, forKey: .tlResistanceLightHex) ?? 0x2B2F36
        tlSupportHex = try c.decodeIfPresent(UInt32.self, forKey: .tlSupportHex) ?? 0xEAAE67
        tlLineWidth = try c.decodeIfPresent(Double.self, forKey: .tlLineWidth) ?? 1.05
        tlHistoryOpacity = try c.decodeIfPresent(Double.self, forKey: .tlHistoryOpacity) ?? 0.34
        mondayLineWidth = try c.decodeIfPresent(Double.self, forKey: .mondayLineWidth) ?? 1.0
    }

    var fingerprint: String {
        "\(planTimeframe.rawValue)|\(lock12HCloudDirection)|\(btcEthStopPct)|\(otherStopPct)|\(tlShowSupport)|\(tlLeftGuide)|\(tlSwing)|\(tlMinSpan)|\(tlGap)|\(tlNearAtr)|\(tlMaxGap)"
    }
}

/// Customizable inputs & visual styles for `月首周 1.618 V1.5`.
struct MonthFibSettings: Codable, Equatable {
    // Inputs
    var timezoneId: String = "America/New_York"

    // Styles
    var upper1618Hex: UInt32 = 0xC94B53
    var lower1618Hex: UInt32 = 0xC94B53
    var boundaryHex: UInt32 = 0x6A707E
    var showFirstWeekBounds: Bool = false
    var lineWidth: Double = 1.0
    var lineStyle: DrawingLineStyle = .solid
    var historyOpacity: Double = 0.82
    var showFirstWeekShade: Bool = false
    var showPriceLabels: Bool = false

    static let `default` = MonthFibSettings()

    enum CodingKeys: String, CodingKey {
        case timezoneId, upper1618Hex, lower1618Hex, boundaryHex, showFirstWeekBounds
        case lineWidth, lineStyle, historyOpacity, showFirstWeekShade, showPriceLabels
    }

    init(
        timezoneId: String = "America/New_York",
        upper1618Hex: UInt32 = 0xC94B53,
        lower1618Hex: UInt32 = 0xC94B53,
        boundaryHex: UInt32 = 0x6A707E,
        showFirstWeekBounds: Bool = false,
        lineWidth: Double = 1.0,
        lineStyle: DrawingLineStyle = .solid,
        historyOpacity: Double = 0.82,
        showFirstWeekShade: Bool = false,
        showPriceLabels: Bool = false
    ) {
        self.timezoneId = timezoneId
        self.upper1618Hex = upper1618Hex
        self.lower1618Hex = lower1618Hex
        self.boundaryHex = boundaryHex
        self.showFirstWeekBounds = showFirstWeekBounds
        self.lineWidth = lineWidth
        self.lineStyle = lineStyle
        self.historyOpacity = historyOpacity
        self.showFirstWeekShade = showFirstWeekShade
        self.showPriceLabels = showPriceLabels
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        timezoneId = try c.decodeIfPresent(String.self, forKey: .timezoneId) ?? "America/New_York"
        upper1618Hex = try c.decodeIfPresent(UInt32.self, forKey: .upper1618Hex) ?? 0xC94B53
        lower1618Hex = try c.decodeIfPresent(UInt32.self, forKey: .lower1618Hex) ?? 0xC94B53
        boundaryHex = try c.decodeIfPresent(UInt32.self, forKey: .boundaryHex) ?? 0x6A707E
        showFirstWeekBounds = try c.decodeIfPresent(Bool.self, forKey: .showFirstWeekBounds) ?? false
        lineWidth = try c.decodeIfPresent(Double.self, forKey: .lineWidth) ?? 1.0
        lineStyle = try c.decodeIfPresent(DrawingLineStyle.self, forKey: .lineStyle) ?? .solid
        historyOpacity = try c.decodeIfPresent(Double.self, forKey: .historyOpacity) ?? 0.82
        showFirstWeekShade = try c.decodeIfPresent(Bool.self, forKey: .showFirstWeekShade) ?? false
        showPriceLabels = try c.decodeIfPresent(Bool.self, forKey: .showPriceLabels) ?? false
    }

    static let supportedTimezones: [(id: String, label: String)] = [
        ("America/New_York", "纽约时间 (America/New_York)"),
        ("UTC", "世界协调时 (UTC)"),
        ("Asia/Shanghai", "北京时间 (Asia/Shanghai)"),
    ]
}

/// Customizable inputs & visual styles for `双均线 V1.1`.
struct DualMASettings: Codable, Equatable {
    // Inputs
    var shortPeriod: Int = 20
    var midPeriod: Int = 60
    var longPeriod: Int = 120

    // Styles
    var shortHex: UInt32 = 0x94A3B8
    var midHex: UInt32 = 0x2962FF
    var longHex: UInt32 = 0xA855F7
    var lineWidth: Double = 1.15

    static let `default` = DualMASettings()

    var fingerprint: String {
        "\(shortPeriod)|\(midPeriod)|\(longPeriod)|\(shortHex)|\(midHex)|\(longHex)|\(lineWidth)"
    }
}

/// Customizable inputs & styles for native `做单指标-正式版本 V3.0` (1:1 Pine v6 port).
struct OrderSignalV3Settings: Codable, Equatable {
    /// Opposite-side ultra-short filter lookback hours (12 or 24, matching Pine input).
    var ultraShortFilterHours: Int = 24
    /// Show M12 pivot(20, 20) support/resistance dashed lines.
    var showSRLines: Bool = true
    /// Show right-side Osc momentum percentage badge.
    var showOscBadge: Bool = true
    /// Multi-period (D/W/M) VWAP standard deviation multiplier for aggregated 🔥 signals.
    var vwapMult: Double = 1.28

    static let `default` = OrderSignalV3Settings()

    var fingerprint: String {
        "\(ultraShortFilterHours)|\(showSRLines)|\(showOscBadge)|\(vwapMult)"
    }
}

/// Persisted bundle of all built-in indicator inputs & styles.
struct IndicatorSettings: Codable, Equatable {
    var cloudV19: CloudV19Settings = .default
    var monthFib: MonthFibSettings = .default
    var dualMA: DualMASettings = .default
    var orderSignalV3: OrderSignalV3Settings = .default

    static let `default` = IndicatorSettings()

    enum CodingKeys: String, CodingKey {
        case cloudV19, monthFib, dualMA, orderSignalV3
    }

    init(
        cloudV19: CloudV19Settings = .default,
        monthFib: MonthFibSettings = .default,
        dualMA: DualMASettings = .default,
        orderSignalV3: OrderSignalV3Settings = .default
    ) {
        self.cloudV19 = cloudV19
        self.monthFib = monthFib
        self.dualMA = dualMA
        self.orderSignalV3 = orderSignalV3
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        cloudV19 = try c.decodeIfPresent(CloudV19Settings.self, forKey: .cloudV19) ?? .default
        monthFib = try c.decodeIfPresent(MonthFibSettings.self, forKey: .monthFib) ?? .default
        dualMA = try c.decodeIfPresent(DualMASettings.self, forKey: .dualMA) ?? .default
        orderSignalV3 = try c.decodeIfPresent(OrderSignalV3Settings.self, forKey: .orderSignalV3) ?? .default
    }

    private static let storageKey = "spike.desktop.indicatorSettings.v1"
    private static let hideRDefaultMigratedKey = "spike.desktop.indicatorSettings.hideRDefault.v1"

    static func load() -> IndicatorSettings {
        guard let data = UserDefaults.standard.data(forKey: storageKey),
              var decoded = try? JSONDecoder().decode(IndicatorSettings.self, from: data) else {
            return .default
        }
        // One-time default alignment: hide R labels by default unless user re-enables afterwards.
        if !UserDefaults.standard.bool(forKey: hideRDefaultMigratedKey) {
            decoded.cloudV19.showRLabels = false
            UserDefaults.standard.set(true, forKey: hideRDefaultMigratedKey)
            decoded.save()
        }
        return decoded
    }

    func save() {
        if let data = try? JSONEncoder().encode(self) {
            UserDefaults.standard.set(data, forKey: Self.storageKey)
        }
    }
}

// MARK: - 1:1 TradingView Custom Candlestick Style Settings

struct CandleColorSwatch: Codable, Equatable {
    var hex: UInt32
    var opacity: Double = 1.0

    var swiftUIColor: Color {
        Color(hex: hex, opacity: min(1.0, max(0.0, opacity)))
    }

    var opaqueColor: Color {
        Color(hex: hex, opacity: 1.0)
    }

    /// Relative luminance (0..1) so text overlaid on price-axis tags stays legible even for light yellow/white custom colors.
    var relativeLuminance: Double {
        let r = Double((hex >> 16) & 0xFF) / 255.0
        let g = Double((hex >> 8) & 0xFF) / 255.0
        let b = Double(hex & 0xFF) / 255.0
        return 0.299 * r + 0.587 * g + 0.114 * b
    }

    var contrastingTextColor: Color {
        relativeLuminance > 0.64 ? Color(hex: 0x0B1215) : .white
    }

    var hexString: String {
        String(format: "#%06X", hex & 0xFFFFFF)
    }
}

struct CandleStyleSettings: Codable, Equatable {
    /// TradingView "K线颜色基于前一收盘价" (`colorBarsOnPreviousClose`)
    var colorBasedOnPrevClose: Bool = false

    var showBody: Bool = true
    var bodyUp: CandleColorSwatch = CandleColorSwatch(hex: 0x4CAF50, opacity: 1.0)
    var bodyDown: CandleColorSwatch = CandleColorSwatch(hex: 0xEF384A, opacity: 1.0)

    var showBorder: Bool = false
    var borderUp: CandleColorSwatch = CandleColorSwatch(hex: 0x4CAF50, opacity: 1.0)
    var borderDown: CandleColorSwatch = CandleColorSwatch(hex: 0xEF384A, opacity: 1.0)

    var showWick: Bool = true
    var wickUp: CandleColorSwatch = CandleColorSwatch(hex: 0x4CAF50, opacity: 1.0)
    var wickDown: CandleColorSwatch = CandleColorSwatch(hex: 0xEF384A, opacity: 1.0)

    static let `default` = CandleStyleSettings()

    static let tvTealRed = CandleStyleSettings(
        colorBasedOnPrevClose: false,
        showBody: true,
        bodyUp: CandleColorSwatch(hex: 0x089981, opacity: 1.0),
        bodyDown: CandleColorSwatch(hex: 0xF23645, opacity: 1.0),
        showBorder: true,
        borderUp: CandleColorSwatch(hex: 0x089981, opacity: 1.0),
        borderDown: CandleColorSwatch(hex: 0xF23645, opacity: 1.0),
        showWick: true,
        wickUp: CandleColorSwatch(hex: 0x089981, opacity: 1.0),
        wickDown: CandleColorSwatch(hex: 0xF23645, opacity: 1.0)
    )

    static let hollowClassic = CandleStyleSettings(
        colorBasedOnPrevClose: false,
        showBody: true,
        bodyUp: CandleColorSwatch(hex: 0x4CAF50, opacity: 0.0),
        bodyDown: CandleColorSwatch(hex: 0xEF384A, opacity: 1.0),
        showBorder: true,
        borderUp: CandleColorSwatch(hex: 0x4CAF50, opacity: 1.0),
        borderDown: CandleColorSwatch(hex: 0xEF384A, opacity: 1.0),
        showWick: true,
        wickUp: CandleColorSwatch(hex: 0x4CAF50, opacity: 1.0),
        wickDown: CandleColorSwatch(hex: 0xEF384A, opacity: 1.0)
    )

    static let monochromePro = CandleStyleSettings(
        colorBasedOnPrevClose: false,
        showBody: true,
        bodyUp: CandleColorSwatch(hex: 0xD1D4DC, opacity: 1.0),
        bodyDown: CandleColorSwatch(hex: 0x2962FF, opacity: 1.0),
        showBorder: true,
        borderUp: CandleColorSwatch(hex: 0x787B86, opacity: 1.0),
        borderDown: CandleColorSwatch(hex: 0x2962FF, opacity: 1.0),
        showWick: true,
        wickUp: CandleColorSwatch(hex: 0x787B86, opacity: 1.0),
        wickDown: CandleColorSwatch(hex: 0x2962FF, opacity: 1.0)
    )

    private static let storageKey = "spike.desktop.candleStyle.v1"

    static func load() -> CandleStyleSettings {
        guard let data = UserDefaults.standard.data(forKey: storageKey),
              let decoded = try? JSONDecoder().decode(CandleStyleSettings.self, from: data) else {
            return .default
        }
        return decoded
    }

    func save() {
        if let data = try? JSONEncoder().encode(self) {
            UserDefaults.standard.set(data, forKey: Self.storageKey)
        }
    }
}

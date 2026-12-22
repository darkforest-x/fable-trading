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
    case playbookV3
    case playbookV4
    case playbookV7
    case dualMA
    case momentumV1
    case spikeBurstV1
    case spikeBurstV9
    case spikeBurstV131
    case fanshenV1
    case stochastic

    var id: String { rawValue }

    var title: String {
        switch self {
        case .cloudV19: return "SPIKE 云带 V1.9"
        case .playbookV3: return "SPIKE 模型标注 V3.0"
        case .playbookV4: return "SPIKE 模型标注 V4.2 · 结构区间"
        case .playbookV7: return "SPIKE V7.0 · 全合一区间与模型"
        case .dualMA: return "双均线 V1.1"
        case .momentumV1: return "动能指标 1.0"
        case .spikeBurstV1: return "SPIKE 强劲爆发 V1"
        case .spikeBurstV9: return "SPIKE V9 · 标的量能时段过滤"
        case .spikeBurstV131: return "SPIKE V13.1 · 回踩再突破"
        case .fanshenV1: return "翻身版本 V1-2025-07-06"
        case .stochastic: return "随机指数 (Stochastic)"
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

/// Which weekly boundary gates `SPIKE 云带 V1.9` Stoch(5,3,3) ✓ / × markers.
enum V19MarkerBoundary: String, CaseIterable, Identifiable, Codable {
    case mondayBounds = "monday_bounds"
    case fib1618 = "fib_1618"

    var id: String { rawValue }

    var label: String {
        switch self {
        case .mondayBounds: return "周一高低点"
        case .fib1618: return "1.618"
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
    var showMondayBounds: Bool = true
    var markerBoundary: V19MarkerBoundary = .mondayBounds

    static let `default` = CloudV19Settings()

    enum CodingKeys: String, CodingKey {
        case planTimeframe, lock12HCloudDirection, btcEthStopPct, otherStopPct
        case tlShowSupport, tlLeftGuide, tlSwing, tlMinSpan, tlGap, tlNearAtr, tlMaxGap
        case cloudBullHex, cloudBearHex, cloudOpacity, profitFillHex, lossFillHex, planOpacity
        case distinguishPreConfirmZone, showRLabels
        case mondayCandleHex, ordinaryCandleHex, tlResistanceDarkHex, tlResistanceLightHex
        case tlSupportHex, tlLineWidth, tlHistoryOpacity, mondayLineWidth, showMondayBounds, markerBoundary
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
        mondayLineWidth: Double = 1.0,
        showMondayBounds: Bool = true,
        markerBoundary: V19MarkerBoundary = .mondayBounds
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
        self.showMondayBounds = showMondayBounds
        self.markerBoundary = markerBoundary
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
        showMondayBounds = try c.decodeIfPresent(Bool.self, forKey: .showMondayBounds) ?? true
        markerBoundary = try c.decodeIfPresent(V19MarkerBoundary.self, forKey: .markerBoundary) ?? .mondayBounds
    }

    var fingerprint: String {
        "\(planTimeframe.rawValue)|\(lock12HCloudDirection)|\(btcEthStopPct)|\(otherStopPct)|\(tlShowSupport)|\(tlLeftGuide)|\(tlSwing)|\(tlMinSpan)|\(tlGap)|\(tlNearAtr)|\(tlMaxGap)|\(markerBoundary.rawValue)"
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

// MARK: - 动能指标 1.0 (`source_momentum_v1.pine`)

enum MomentumMAType: String, CaseIterable, Codable, Identifiable {
    case sma = "SMA"
    case ema = "EMA"
    case rma = "SMMA (RMA)"
    case wma = "WMA"
    case vwma = "VWMA"

    var id: String { rawValue }
    var label: String { rawValue }
}

struct MomentumV1Settings: Codable, Equatable {
    // Inputs
    var maType: MomentumMAType = .sma
    var maLength: Int = 50
    var useOscAlert: Bool = true
    var alertOscBars: Int = 6
    var alertOscCount: Int = 3
    var alertOscThreshold: Double = 90.0
    var oscAlertMinBars: Int = 1

    // Styles
    var colUpHex: UInt32 = 0x1A90DF   // color.rgb(26, 144, 223)
    var colDnHex: UInt32 = 0xDB1414   // color.rgb(219, 20, 20)
    var showMA: Bool = true
    var colorCandles: Bool = true
    var showDiamonds: Bool = true
    var showLevels: Bool = true
    var showOscLabel: Bool = true
    var showGaugeTable: Bool = true

    static let `default` = MomentumV1Settings()

    var fingerprint: String {
        "\(maType.rawValue)|\(maLength)|\(useOscAlert)|\(alertOscBars)|\(alertOscCount)|\(alertOscThreshold)|\(oscAlertMinBars)|\(colUpHex)|\(colDnHex)"
    }
}

// MARK: - SPIKE 强劲爆发 V1 (`spike_burst_v1.pine`)

enum BurstDirectionMode: String, CaseIterable, Codable, Identifiable {
    case long = "多头"
    case both = "双向"
    case short = "空头"

    var id: String { rawValue }
    var label: String { rawValue }
}

struct SpikeBurstV1Settings: Codable, Equatable {
    // 01 · 蓄势资格
    var maLen: Int = 34
    var sigLen: Int = 9
    var minQuiet: Int = 12
    var nearAtr: Double = 0.10
    var denseLen: Int = 12
    var denseWidth: Double = 3.0
    var denseCrosses: Int = 2
    var opportunity: Int = 6

    // 02 · 强劲爆发
    var direction: BurstDirectionMode = .long
    var minVolume: Double = 4.0
    var minExpansion: Double = 3.0
    var minBody: Double = 0.55
    var minEnd: Double = 0.75

    // 03 · 宽止损与趋势保护
    var stopLen: Int = 5
    var stopBuffer: Double = 0.2
    var riskFloor: Double = 2.0
    var armR: Double = 2.0
    var trailAtr: Double = 4.0

    // 04 · 显示
    var showMas: Bool = true
    var showZone: Bool = true
    var showRisk: Bool = true
    var showPanel: Bool = true
    var showMilestones: Bool = true
    var colorSignalBars: Bool = true
    var keepZones: Int = 8

    static let `default` = SpikeBurstV1Settings()

    var fingerprint: String {
        "\(maLen)|\(sigLen)|\(minQuiet)|\(nearAtr)|\(denseLen)|\(denseWidth)|\(denseCrosses)|\(opportunity)|\(direction.rawValue)|\(minVolume)|\(minExpansion)|\(minBody)|\(minEnd)|\(stopLen)|\(stopBuffer)|\(riskFloor)|\(armR)|\(trailAtr)|\(keepZones)"
    }
}

// MARK: - SPIKE V9 · 标的量能时段过滤 (`spike_burst_v9.pine`)

struct SpikeBurstV9Settings: Codable, Equatable {
    // 01 · 显示
    var showMas: Bool = true
    var showLabels: Bool = true
    var showRisk: Bool = true
    var showPanel: Bool = true
    var showMilestones: Bool = true
    var showExitLabels: Bool = false
    var colorSignalBars: Bool = true
    var signalColorHex: UInt32 = 0xFFFFFF

    // 02 · BB 压缩通道
    var useBbFilter: Bool = true
    var showBb: Bool = true
    var bbLength: Int = 200
    var bbMult: Double = 2.0
    var bbOnlyCompressed: Bool = false
    var bbShowBasis: Bool = false
    var bbChannelHex: UInt32 = 0x7D8490
    var bbCompressionHex: UInt32 = 0xAD7B29

    // 03 · V8 噪音过滤
    var useOverheatFilter: Bool = true

    // 05 · 趋势盈亏框
    var rrShow: Bool = true
    var rrKeep: Int = 60
    var rrAhead: Int = 12

    static let `default` = SpikeBurstV9Settings()

    var fingerprint: String {
        "\(useBbFilter)|\(bbLength)|\(bbMult)|\(useOverheatFilter)|\(rrShow)|\(rrKeep)|\(rrAhead)|\(showExitLabels)|\(showMilestones)"
    }
}

// MARK: - SPIKE V13.1 · 回踩再突破 (`spike_burst_v13_1.pine`)

enum V131SignalMode: String, CaseIterable, Codable, Identifiable {
    case retest = "回踩确认"
    case legacy = "原版参考"

    var id: String { rawValue }
    var label: String { rawValue }
}

enum V131ArmSource: String, CaseIterable, Codable, Identifiable {
    case normal = "普通多空"
    case joint = "联合多头"

    var id: String { rawValue }
    var label: String { rawValue }
}

enum V131PeakMode: String, CaseIterable, Codable, Identifiable {
    case dual = "双轨"
    case fullWick = "完整影线"
    case cappedWick = "削尖影线"
    case bodyTop = "实体上沿"

    var id: String { rawValue }
    var label: String { rawValue }
}

enum V131SourceMode: String, CaseIterable, Codable, Identifiable {
    case both = "本周期+上级周期"
    case htfOnly = "仅上级周期"
    case chartOnly = "仅本周期"

    var id: String { rawValue }
    var label: String { rawValue }
}

enum V131PairRule: String, CaseIterable, Codable, Identifiable {
    case insideBox = "多头框内"
    case windowV104 = "V10.4 窗口"

    var id: String { rawValue }
    var label: String { rawValue }
}

struct SpikeBurstV131Settings: Codable, Equatable {
    // 00 · V13.0 回踩入场
    var mode: V131SignalMode = .retest
    var armSource: V131ArmSource = .normal
    var showBaseMarks: Bool = false
    var showLevels: Bool = true
    var showRetestRisk: Bool = true

    // 01 · 显示 & V12.6
    var minimalMode: Bool = false
    var autoContrast: Bool = true
    var paintBreak: Bool = true
    var breakBars: Int = 3
    var customBreakColor: Bool = false
    var breakColorHex: UInt32 = 0xE6A23C
    var paintPin: Bool = true
    var lowerPinHex: UInt32 = 0x009688
    var upperPinHex: UInt32 = 0xD65A8A
    var pinPriority: Bool = false
    var onlyJoint: Bool = false
    var showMas: Bool = true
    var showLabels: Bool = true
    var showRisk: Bool = true
    var showPanel: Bool = true
    var showMilestones: Bool = true
    var showExitLabels: Bool = false
    var signalColorHex: UInt32 = 0xFFFFFF

    // 02 · BB 压缩通道 (V12+ default bbOnlyCompressed = true)
    var useBbFilter: Bool = true
    var showBb: Bool = true
    var bbLength: Int = 200
    var bbMult: Double = 2.0
    var bbOnlyCompressed: Bool = true
    var bbShowBasis: Bool = false

    // 03 · V8 & 上级均线方向过滤
    var useOverheatFilter: Bool = true
    var useH1Sma60: Bool = true
    var showH1Sma60: Bool = true
    var useM15Ema120: Bool = true
    var showM15Ema120: Bool = true

    // 04 · 自动下降线 / V12 局部回踩
    var v10Enabled: Bool = true
    var lookback: Int = 600
    var life: Int = 600
    var leftBars: Int = 12
    var rightBars: Int = 8
    var minGap: Int = 24
    var minSpan: Int = 72
    var localEnabled: Bool = true
    var reboundAtB: Bool = true
    var localLeft: Int = 2
    var localRight: Int = 2
    var localMinGap: Int = 4
    var pullbackAtr: Double = 2.0
    var dropAtr: Double = 1.0
    var touchAtr: Double = 0.35
    var peakMode: V131PeakMode = .dual
    var wickCap: Double = 0.60
    var bodyTol: Double = 0.15
    var wickTol: Double = 0.35
    var maxNeedles: Int = 2
    var needleMax: Double = 3.0
    var logScaleLines: Bool = false
    var breakConfirmBars: Int = 2
    var breakBufferAtr: Double = 0.20

    // 04B/04C/04D · 联合与上级周期
    var localTidy: Bool = true
    var regionKeep: Int = 3
    var regionGap: Int = 2
    var historyFadeOpacity: Double = 0.26  // 1 - 74/100
    var jointFadeOpacity: Double = 0.60    // 1 - 40/100
    var pairWindow: Int = 6
    var showActiveLine: Bool = true
    var showBreak: Bool = true
    var compactBreaks: Bool = true
    var showJoint: Bool = true
    var keepStopped: Bool = true
    var showABC: Bool = true
    var localLineHex: UInt32 = 0xFFFFFF
    var htfLineHex: UInt32 = 0x9DB7FF
    var breakLabelHex: UInt32 = 0x4679C9
    var jointLabelHex: UInt32 = 0xAD7B29
    var lineWidth: Double = 1.0
    var jointLineWidth: Double = 2.0
    var lineAhead: Int = 24
    var jointKeep: Int = 40
    var sourceMode: V131SourceMode = .both
    var autoHtf: Bool = true
    var manualHtfPeriod: CandlePeriod = .h1
    var showHtfLine: Bool = true
    var showHtfBreak: Bool = true
    var extendBars: Int = 0
    var abcKeep: Int = 8
    var pairRule: V131PairRule = .insideBox
    var holdPair: Bool = true
    var addOnBreak: Bool = true
    var earlyExit: Bool = false
    var earlyExitBars: Int = 6
    var showAllDiagLines: Bool = false

    // 04E · V12.8 两次加仓提示
    var v128Enabled: Bool = true

    // 05 · 趋势盈亏框
    var rrShow: Bool = true
    var rrKeep: Int = 60
    var rrAhead: Int = 12

    static let `default` = SpikeBurstV131Settings()

    var fingerprint: String {
        "\(mode.rawValue)|\(armSource.rawValue)|\(showBaseMarks)|\(minimalMode)|\(onlyJoint)|\(useBbFilter)|\(bbLength)|\(bbMult)|\(useOverheatFilter)|\(useH1Sma60)|\(useM15Ema120)|\(v10Enabled)|\(lookback)|\(life)|\(leftBars)|\(rightBars)|\(minGap)|\(minSpan)|\(localEnabled)|\(reboundAtB)|\(localLeft)|\(localRight)|\(localMinGap)|\(pullbackAtr)|\(dropAtr)|\(touchAtr)|\(peakMode.rawValue)|\(wickCap)|\(bodyTol)|\(wickTol)|\(maxNeedles)|\(needleMax)|\(logScaleLines)|\(breakConfirmBars)|\(breakBufferAtr)|\(localTidy)|\(regionKeep)|\(regionGap)|\(pairWindow)|\(compactBreaks)|\(jointKeep)|\(sourceMode.rawValue)|\(autoHtf)|\(manualHtfPeriod.rawValue)|\(extendBars)|\(abcKeep)|\(pairRule.rawValue)|\(holdPair)|\(earlyExit)|\(earlyExitBars)|\(v128Enabled)|\(paintBreak)|\(breakBars)|\(paintPin)|\(pinPriority)|\(rrShow)|\(rrKeep)|\(rrAhead)"
    }
}

// MARK: - 翻身版本 V1-2025-07-06 (`owner_fanshen_v1_20250706.pine`)

struct FanshenV1Settings: Codable, Equatable {
    // Stochastic
    var periodK: Int = 5
    var smoothK: Int = 3
    var periodD: Int = 3

    // Williams Vix Fix
    var pd: Int = 22
    var bbl: Int = 20
    var mult: Double = 2.0
    var lb: Int = 50
    var ph: Double = 0.85
    var pl: Double = 1.01
    var showHighRange: Bool = false
    var showStdDevLine: Bool = false

    // Styles
    var kColorHex: UInt32 = 0x2962FF
    var dColorHex: UInt32 = 0xFF6D00
    var wvfLimeHex: UInt32 = 0x00E676
    var wvfGrayHex: UInt32 = 0x787B86
    var showMainOverlayChecks: Bool = false // Optional mirror ✓/× on main chart (default OFF for pure V1-2025-07-06)

    static let `default` = FanshenV1Settings()

    var fingerprint: String {
        "\(periodK)|\(smoothK)|\(periodD)|\(pd)|\(bbl)|\(mult)|\(lb)|\(ph)|\(pl)|\(showHighRange)|\(showStdDevLine)"
    }
}

// MARK: - 随机指数 (TradingView Built-in Stochastic)

struct StochasticSettings: Codable, Equatable {
    var periodK: Int = 14
    var smoothK: Int = 1
    var periodD: Int = 3
    var upperBand: Double = 80.0
    var lowerBand: Double = 20.0

    var kColorHex: UInt32 = 0x2962FF
    var dColorHex: UInt32 = 0xFF6D00
    var bandFillHex: UInt32 = 0x2196F3
    var lineWidth: Double = 1.4

    static let `default` = StochasticSettings()

    var fingerprint: String {
        "\(periodK)|\(smoothK)|\(periodD)|\(upperBand)|\(lowerBand)"
    }
}

// MARK: - SPIKE 模型标注 V3.0 (真 2/2 Swing MSB + 外侧供需区 + 15m 深踩拒收 + 多周期母区间)

struct PlaybookV3Settings: Codable, Equatable {
    // Per-model independent display toggles (Full M1-A/B/C/D + M2/M3/M4)
    var showM1A: Bool = true
    var showM1B: Bool = true
    var showM1C: Bool = true
    var showM1D: Bool = true
    var showM2A: Bool = true
    var showM2D: Bool = true
    var showM3A: Bool = true
    var showM3B: Bool = true
    var showM4A: Bool = true
    var showM4B: Bool = true

    // Parameters
    var deepRetestRatio: Double = 0.30     // 30% outer deviation depth inside Supply/Demand
    var retestWindowHours: Int = 36        // 36h valid retest/OTE window after MSB confirm
    var minDisplayScore: Int = 0           // 0...95 score threshold to filter chart annotations

    // Visual toggles (V1-inspired ultra-clean defaults)
    var showDeepRetestLine: Bool = false
    var showPreSweepFVG: Bool = true
    var showFactorBadges: Bool = true
    var showRetestCountdown: Bool = true
    var showHistoryExpiredZones: Bool = true

    static let `default` = PlaybookV3Settings()

    enum CodingKeys: String, CodingKey {
        case showM1A, showM1B, showM1C, showM1D, showM2A, showM2D, showM3A, showM3B, showM4A, showM4B
        case deepRetestRatio, retestWindowHours, minDisplayScore
        case showDeepRetestLine, showPreSweepFVG, showFactorBadges, showRetestCountdown, showHistoryExpiredZones
    }

    init(
        showM1A: Bool = true,
        showM1B: Bool = true,
        showM1C: Bool = true,
        showM1D: Bool = true,
        showM2A: Bool = true,
        showM2D: Bool = true,
        showM3A: Bool = true,
        showM3B: Bool = true,
        showM4A: Bool = true,
        showM4B: Bool = true,
        deepRetestRatio: Double = 0.30,
        retestWindowHours: Int = 36,
        minDisplayScore: Int = 0,
        showDeepRetestLine: Bool = false,
        showPreSweepFVG: Bool = true,
        showFactorBadges: Bool = true,
        showRetestCountdown: Bool = true,
        showHistoryExpiredZones: Bool = true
    ) {
        self.showM1A = showM1A
        self.showM1B = showM1B
        self.showM1C = showM1C
        self.showM1D = showM1D
        self.showM2A = showM2A
        self.showM2D = showM2D
        self.showM3A = showM3A
        self.showM3B = showM3B
        self.showM4A = showM4A
        self.showM4B = showM4B
        self.deepRetestRatio = deepRetestRatio
        self.retestWindowHours = retestWindowHours
        self.minDisplayScore = minDisplayScore
        self.showDeepRetestLine = showDeepRetestLine
        self.showPreSweepFVG = showPreSweepFVG
        self.showFactorBadges = showFactorBadges
        self.showRetestCountdown = showRetestCountdown
        self.showHistoryExpiredZones = showHistoryExpiredZones
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        showM1A = try c.decodeIfPresent(Bool.self, forKey: .showM1A) ?? true
        showM1B = try c.decodeIfPresent(Bool.self, forKey: .showM1B) ?? true
        showM1C = try c.decodeIfPresent(Bool.self, forKey: .showM1C) ?? true
        showM1D = try c.decodeIfPresent(Bool.self, forKey: .showM1D) ?? true
        showM2A = try c.decodeIfPresent(Bool.self, forKey: .showM2A) ?? true
        showM2D = try c.decodeIfPresent(Bool.self, forKey: .showM2D) ?? true
        showM3A = try c.decodeIfPresent(Bool.self, forKey: .showM3A) ?? true
        showM3B = try c.decodeIfPresent(Bool.self, forKey: .showM3B) ?? true
        showM4A = try c.decodeIfPresent(Bool.self, forKey: .showM4A) ?? true
        showM4B = try c.decodeIfPresent(Bool.self, forKey: .showM4B) ?? true
        deepRetestRatio = try c.decodeIfPresent(Double.self, forKey: .deepRetestRatio) ?? 0.30
        retestWindowHours = try c.decodeIfPresent(Int.self, forKey: .retestWindowHours) ?? 36
        minDisplayScore = try c.decodeIfPresent(Int.self, forKey: .minDisplayScore) ?? 0
        showDeepRetestLine = try c.decodeIfPresent(Bool.self, forKey: .showDeepRetestLine) ?? false
        showPreSweepFVG = try c.decodeIfPresent(Bool.self, forKey: .showPreSweepFVG) ?? true
        showFactorBadges = try c.decodeIfPresent(Bool.self, forKey: .showFactorBadges) ?? true
        showRetestCountdown = try c.decodeIfPresent(Bool.self, forKey: .showRetestCountdown) ?? true
        showHistoryExpiredZones = try c.decodeIfPresent(Bool.self, forKey: .showHistoryExpiredZones) ?? true
    }

    func isEnabled(_ kind: PlaybookModelKind) -> Bool {
        switch kind {
        case .m1a: return showM1A
        case .m1b: return showM1B
        case .m1c: return showM1C
        case .m1d: return showM1D
        case .m2a: return showM2A
        case .m2d: return showM2D
        case .m3a: return showM3A
        case .m3b: return showM3B
        case .m4a: return showM4A
        case .m4b: return showM4B
        case .none: return false
        }
    }

    mutating func setEnabled(_ kind: PlaybookModelKind, _ value: Bool) {
        switch kind {
        case .m1a: showM1A = value
        case .m1b: showM1B = value
        case .m1c: showM1C = value
        case .m1d: showM1D = value
        case .m2a: showM2A = value
        case .m2d: showM2D = value
        case .m3a: showM3A = value
        case .m3b: showM3B = value
        case .m4a: showM4A = value
        case .m4b: showM4B = value
        case .none: break
        }
    }

    mutating func enableAllModels() {
        showM1A = true; showM1B = true
        showM1C = true; showM1D = true
        showM2A = true; showM2D = true
        showM3A = true; showM3B = true
        showM4A = true; showM4B = true
    }

    mutating func enableOnlyM1() {
        showM1A = true; showM1B = true
        showM1C = true; showM1D = true
        showM2A = false; showM2D = false
        showM3A = false; showM3B = false
        showM4A = false; showM4B = false
    }

    var enabledModelList: [PlaybookModelKind] {
        let all: [PlaybookModelKind] = [.m1a, .m1b, .m1c, .m1d, .m2a, .m2d, .m3a, .m3b, .m4a, .m4b]
        return all.filter { isEnabled($0) }
    }

    var enabledModelSummary: String {
        let list = enabledModelList
        if list.count == 10 { return "M1–M4" }
        if list.isEmpty { return "None" }
        if list == [.m1a, .m1b, .m1c, .m1d] { return "M1" }
        if list.count <= 3 { return list.map(\.rawValue).joined(separator: "/") }
        return "\(list.count) Models"
    }

    var fingerprint: String {
        "\(showM1A ? 1 : 0)\(showM1B ? 1 : 0)\(showM1C ? 1 : 0)\(showM1D ? 1 : 0)\(showM2A ? 1 : 0)\(showM2D ? 1 : 0)\(showM3A ? 1 : 0)\(showM3B ? 1 : 0)\(showM4A ? 1 : 0)\(showM4B ? 1 : 0)|\(Int((deepRetestRatio * 100).rounded()))|\(retestWindowHours)|\(minDisplayScore)|\(showDeepRetestLine ? 1 : 0)|\(showPreSweepFVG ? 1 : 0)|\(showHistoryExpiredZones ? 1 : 0)"
    }
}

/// Persisted bundle of all built-in indicator inputs & styles.
struct IndicatorSettings: Codable, Equatable {
    var cloudV19: CloudV19Settings = .default
    var playbookV3: PlaybookV3Settings = .default
    var playbookV4: PlaybookV3Settings = .default
    var playbookV7: PlaybookV7Settings = .default
    var monthFib: MonthFibSettings = .default
    var structureRange: StructureRangeSettings = .default
    var dualMA: DualMASettings = .default
    var orderSignalV3: OrderSignalV3Settings = .default
    var momentumV1: MomentumV1Settings = .default
    var spikeBurstV1: SpikeBurstV1Settings = .default
    var spikeBurstV9: SpikeBurstV9Settings = .default
    var spikeBurstV131: SpikeBurstV131Settings = .default
    var fanshenV1: FanshenV1Settings = .default
    var stochastic: StochasticSettings = .default

    static let `default` = IndicatorSettings()

    enum CodingKeys: String, CodingKey {
        case cloudV19, playbookV3, playbookV4, playbookV7, monthFib, structureRange, dualMA, orderSignalV3
        case momentumV1, spikeBurstV1, spikeBurstV9, spikeBurstV131, fanshenV1, stochastic
    }

    init(
        cloudV19: CloudV19Settings = .default,
        playbookV3: PlaybookV3Settings = .default,
        playbookV4: PlaybookV3Settings = .default,
        playbookV7: PlaybookV7Settings = .default,
        monthFib: MonthFibSettings = .default,
        structureRange: StructureRangeSettings = .default,
        dualMA: DualMASettings = .default,
        orderSignalV3: OrderSignalV3Settings = .default,
        momentumV1: MomentumV1Settings = .default,
        spikeBurstV1: SpikeBurstV1Settings = .default,
        spikeBurstV9: SpikeBurstV9Settings = .default,
        spikeBurstV131: SpikeBurstV131Settings = .default,
        fanshenV1: FanshenV1Settings = .default,
        stochastic: StochasticSettings = .default
    ) {
        self.cloudV19 = cloudV19
        self.playbookV3 = playbookV3
        self.playbookV4 = playbookV4
        self.playbookV7 = playbookV7
        self.monthFib = monthFib
        self.structureRange = structureRange
        self.dualMA = dualMA
        self.orderSignalV3 = orderSignalV3
        self.momentumV1 = momentumV1
        self.spikeBurstV1 = spikeBurstV1
        self.spikeBurstV9 = spikeBurstV9
        self.spikeBurstV131 = spikeBurstV131
        self.fanshenV1 = fanshenV1
        self.stochastic = stochastic
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        cloudV19 = try c.decodeIfPresent(CloudV19Settings.self, forKey: .cloudV19) ?? .default
        playbookV3 = try c.decodeIfPresent(PlaybookV3Settings.self, forKey: .playbookV3) ?? .default
        playbookV4 = try c.decodeIfPresent(PlaybookV3Settings.self, forKey: .playbookV4) ?? playbookV3
        playbookV7 = try c.decodeIfPresent(PlaybookV7Settings.self, forKey: .playbookV7) ?? .default
        structureRange = try c.decodeIfPresent(StructureRangeSettings.self, forKey: .structureRange) ?? .default
        monthFib = try c.decodeIfPresent(MonthFibSettings.self, forKey: .monthFib) ?? .default
        dualMA = try c.decodeIfPresent(DualMASettings.self, forKey: .dualMA) ?? .default
        orderSignalV3 = try c.decodeIfPresent(OrderSignalV3Settings.self, forKey: .orderSignalV3) ?? .default
        momentumV1 = try c.decodeIfPresent(MomentumV1Settings.self, forKey: .momentumV1) ?? .default
        spikeBurstV1 = try c.decodeIfPresent(SpikeBurstV1Settings.self, forKey: .spikeBurstV1) ?? .default
        spikeBurstV9 = try c.decodeIfPresent(SpikeBurstV9Settings.self, forKey: .spikeBurstV9) ?? .default
        spikeBurstV131 = try c.decodeIfPresent(SpikeBurstV131Settings.self, forKey: .spikeBurstV131) ?? .default
        fanshenV1 = try c.decodeIfPresent(FanshenV1Settings.self, forKey: .fanshenV1) ?? .default
        stochastic = try c.decodeIfPresent(StochasticSettings.self, forKey: .stochastic) ?? .default
    }

    private static let storageKey = "spike.desktop.indicatorSettings.v1"
    private static let hideRDefaultMigratedKey = "spike.desktop.indicatorSettings.hideRDefault.v1"
    private static let playbookV3RetestV2MigratedKey = "spike.desktop.indicatorSettings.playbookV3RetestV2.v1"

    static func load() -> IndicatorSettings {
        guard let data = UserDefaults.standard.data(forKey: storageKey),
              var decoded = SettingsPersistence.decodeMerged(IndicatorSettings.self, from: data, defaultValue: .default) else {
            return .default
        }
        var dirty = false
        // One-time default alignment: hide R labels by default unless user re-enables afterwards.
        if !UserDefaults.standard.bool(forKey: hideRDefaultMigratedKey) {
            decoded.cloudV19.showRLabels = false
            UserDefaults.standard.set(true, forKey: hideRDefaultMigratedKey)
            dirty = true
        }
        // One-time V3.0 default alignment: widen legacy 12h/24h window to 36h and hide 30% dashed line for V1 clean look.
        if !UserDefaults.standard.bool(forKey: playbookV3RetestV2MigratedKey) {
            if decoded.playbookV3.retestWindowHours < 36 {
                decoded.playbookV3.retestWindowHours = 36
            }
            decoded.playbookV3.showDeepRetestLine = false
            UserDefaults.standard.set(true, forKey: playbookV3RetestV2MigratedKey)
            dirty = true
        }
        if dirty { decoded.save() }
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
    // Leave the manual palette intact while the shared ocean style is pinned.
    var pinOceanCandles: Bool = true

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

    static let tvClassic = CandleStyleSettings(pinOceanCandles: false)
    static let tvTealRed = CandleStyleSettings(
        pinOceanCandles: false,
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
        pinOceanCandles: false,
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
        pinOceanCandles: false,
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
        SettingsPersistence.load(CandleStyleSettings.self, key: storageKey, defaultValue: .default)
    }

    func save() {
        if let data = try? JSONEncoder().encode(self) {
            UserDefaults.standard.set(data, forKey: Self.storageKey)
        }
    }
}

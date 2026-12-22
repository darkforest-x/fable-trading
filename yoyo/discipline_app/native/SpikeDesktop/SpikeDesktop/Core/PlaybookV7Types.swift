import Foundation

// MARK: - SPIKE V7.0 All-in-One Types, Settings & Snapshots

enum PlaybookV7RangeTier: String, Codable, Equatable {
    case main = "Main"
    case sub = "Sub"

    var label: String { self == .main ? "主区间" : "子区间" }
}

enum PlaybookV7RangePhase: String, Codable, Equatable {
    case provisional = "Provisional"
    case confirmed = "Confirmed"
    case broken = "Broken"

    var label: String {
        switch self {
        case .provisional: return "试探中"
        case .confirmed: return "有效"
        case .broken: return "已失效"
        }
    }
}

/// Preserves a boundary sweep that happened during the confirmation bar itself
/// so M1 never misses the first reversal leg right at confirmation.
struct PlaybookV7InitialSweep: Codable, Equatable {
    let isLong: Bool
    let sweepTime: Double
    let sweepPrice: Double
    let swept1618: Bool
}

/// Strictly causal V7 structure range with Wick + Body dual boundaries,
/// Main/Sub scale classification, and Provisional -> Confirmed -> Broken lifecycle.
struct PlaybookV7Range: Codable, Equatable, Identifiable {
    let highTime: Double
    let high: Double
    let lowTime: Double
    let low: Double
    let bodyHigh: Double
    let bodyLow: Double
    let seedReadyTime: Double
    /// Close timestamp when the range became confirmed (equals seedReadyTime while provisional).
    let readyTime: Double
    var invalidatedAt: Double?
    var highRetestTime: Double?
    var lowRetestTime: Double?
    let fastConfirmed: Bool
    let tier: PlaybookV7RangeTier
    var phase: PlaybookV7RangePhase
    let formationBars: Int
    let atrUnit: Double
    let initialSweep: PlaybookV7InitialSweep?

    var id: String { "\(Int64(highTime))/\(Int64(lowTime))" }
    var span: Double { high - low }
    var midpoint: Double { low + span * 0.5 }
    var upper1618: Double { high + 0.618 * span }
    var lower1618: Double { low - 0.618 * span }

    func isActive(at time: Double) -> Bool {
        phase != .provisional && readyTime <= time && (invalidatedAt.map { time < $0 } ?? true)
    }

    func isVisible(at time: Double) -> Bool {
        seedReadyTime <= time
    }
}

/// Full long/short symmetric M1-M4 taxonomy isolated from legacy V1-V6 enums.
enum PlaybookV7ModelKind: String, Codable, Equatable, CaseIterable {
    case m1a = "M1-A"
    case m1b = "M1-B"
    case m1c = "M1-C"
    case m1d = "M1-D"
    case m2a = "M2-A"
    case m2b = "M2-B"
    case m2c = "M2-C"
    case m2d = "M2-D"
    case m3a = "M3-A"
    case m3b = "M3-B"
    case m4a = "M4-A"
    case m4b = "M4-B"
    case m4c = "M4-C"
    case m4d = "M4-D"
    case tl4hBreak = "TL4H-L3"
    case htfSniper = "HTF-Sniper"
    case stretchMR = "Stretch-MR"
    case none = "NONE"

    static var selectableCases: [PlaybookV7ModelKind] {
        allCases.filter { $0 != .none }
    }

    static var legacyModelCases: [PlaybookV7ModelKind] {
        selectableCases.filter { $0 != .tl4hBreak && $0 != .htfSniper && $0 != .stretchMR }
    }

    var isLong: Bool? {
        switch self {
        case .m1a, .m1c, .m2a, .m2b, .m3a, .m4a, .m4b, .tl4hBreak: return true
        case .m1b, .m1d, .m2c, .m2d, .m3b, .m4c, .m4d: return false
        case .htfSniper, .stretchMR, .none: return nil
        }
    }

    var family: String {
        switch self {
        case .m1a, .m1b, .m1c, .m1d: return "M1"
        case .m2a, .m2b, .m2c, .m2d: return "M2"
        case .m3a, .m3b: return "M3"
        case .m4a, .m4b, .m4c, .m4d: return "M4"
        case .tl4hBreak: return "TL4H"
        case .htfSniper: return "HTF"
        case .stretchMR: return "MR"
        case .none: return "NONE"
        }
    }

    var shortTitle: String {
        switch self {
        case .m1a: return "M1-A 多头中继扫低"
        case .m1b: return "M1-B 空头中继扫高"
        case .m1c: return "M1-C 底部反转扫低"
        case .m1d: return "M1-D 顶部反转扫高"
        case .m2a: return "M2-A 破阻力线多"
        case .m2b: return "M2-B 假破支撑线多"
        case .m2c: return "M2-C 破支撑线空"
        case .m2d: return "M2-D 假破阻力线空"
        case .m3a: return "M3-A 顺云位移多"
        case .m3b: return "M3-B 顺云位移空"
        case .m4a: return "M4-A 急跌二探多"
        case .m4b: return "M4-B 抢跑站云多"
        case .m4c: return "M4-C 急拉二探空"
        case .m4d: return "M4-D 抢跑破云空"
        case .tl4hBreak: return "TL4H-L3 破4H压力线+BTC4H绿云多"
        case .htfSniper: return "HTF-Sniper 大锚关键位+顺1H云带狙击"
        case .stretchMR: return "Stretch-MR 1H极端偏离均值回归"
        case .none: return "观望"
        }
    }
}

enum PlaybookV7Stage: String, Codable, Equatable {
    case quietWatch = "极值观察"
    case watching = "监控中"
    case confirmed = "确认待回踩"
    case active = "触发运行"
    case trap = "假破陷阱"
    case invalidated = "已失效"
    case flat = "区间运行"
}

enum PlaybookV7FVGKind: String, Codable, Equatable {
    case preSweep = "Pre-FVG"
    case displacement = "Disp-FVG"
}

struct PlaybookV7FVGBox: Codable, Equatable {
    let kind: PlaybookV7FVGKind
    let isBullish: Bool
    let startTime: Double
    let endTime: Double
    let low: Double
    let high: Double
}

struct PlaybookV7Score: Codable, Equatable {
    let geometry: Int      // 0...60
    let environment: Int   // 0...40
    let total: Int         // 0...100
    let grade: String      // "S" | "A" | "B" | "C"
    let reasons: [String]
    let tags: [String]

    var shortBadge: String { "\(grade)·\(total)" }
    var splitBadge: String { "G\(geometry)+E\(environment)" }

    static func make(geometry: Int, environment: Int, reasons: [String], tags: [String]) -> PlaybookV7Score {
        let g = min(60, max(0, geometry))
        let e = min(40, max(0, environment))
        let total = min(100, max(0, g + e))
        let grade: String
        if total >= 85 { grade = "S" }
        else if total >= 70 { grade = "A" }
        else if total >= 55 { grade = "B" }
        else { grade = "C" }
        return PlaybookV7Score(geometry: g, environment: e, total: total, grade: grade, reasons: reasons, tags: tags)
    }
}

struct PlaybookV7Annotation: Codable, Equatable, Identifiable {
    let rangeKey: String
    let rangeTier: PlaybookV7RangeTier
    let isLiveRange: Bool
    let kind: PlaybookV7ModelKind
    let isLong: Bool
    let stage: PlaybookV7Stage
    let badgeText: String

    // Defense / sweep extreme anchor (never confused with the confirmation trigger bar)
    let originTime: Double
    let originPrice: Double
    let originLabel: String

    // Causal confirmation trigger bar (MSB close / Break close / Trap close)
    let triggerTime: Double?
    let triggerPrice: Double?
    let triggerLabel: String?

    // Horizontal MSB / Neckline segment
    let msbStartTime: Double?
    let msbEndTime: Double?
    let msbPrice: Double?
    let msbLabel: String?
    let msbDashed: Bool
    let is15mMSB: Bool

    // Price-action Order Block / Supply-Demand zone
    let zoneStartTime: Double?
    let zoneEndTime: Double?
    let zoneLow: Double?
    let zoneHigh: Double?
    let zoneLabel: String?
    let isDemandZone: Bool

    // Separated Pre-Sweep (magnet) and Displacement (retest) FVGs
    let preSweepFVG: PlaybookV7FVGBox?
    let displacementFVG: PlaybookV7FVGBox?

    // Retest / Hold trigger point
    let retestTime: Double?
    let retestPrice: Double?
    let retestLabel: String?

    // Causal post-trigger outcome (always shown transparently, no retrospective filtering)
    let targetTime: Double?
    let targetPrice: Double?
    let targetLabel: String?
    let movePct: Double

    // Context flags
    let outsideCloseCount: Int
    let isSlowOut: Bool
    let isRecovery: Bool
    let isInvalidated: Bool
    let statusNote: String?
    let score: PlaybookV7Score

    // Empirically validated setup risk/reward ruler (strictly causal entry, structural SL, optional 1R BE, 2R & 3R targets)
    var entryPrice: Double? = nil
    var stopLossPrice: Double? = nil
    var target1RPrice: Double? = nil
    var target2RPrice: Double? = nil
    var target3RPrice: Double? = nil
    var isValidatedEdge: Bool = false

    var riskPct: Double? {
        guard let e = entryPrice, let s = stopLossPrice, e > 0 else { return nil }
        return abs(e - s) / e * 100.0
    }

    var id: String {
        "\(rangeKey)-\(kind.rawValue)-\(Int64(originTime))-\(Int64(triggerTime ?? originTime))"
    }
}

struct PlaybookV7LiveRadar: Equatable {
    let rangeKey: String
    let timeframeLabel: String
    let rangeSummary: String
    let resonanceSummary: String
    let kind: PlaybookV7ModelKind
    let stage: PlaybookV7Stage
    let badgeText: String
    let headline: String
    let triggerDetail: String
    let riskTargetDetail: String
    let warningNote: String?
    let score: PlaybookV7Score?
    let isLong: Bool?
}

struct PlaybookV7Snapshot: Equatable {
    let fingerprint: String
    let timeframeLabel: String
    let ranges: [PlaybookV7Range]
    let htfRanges: [PlaybookV7Range]
    let annotations: [PlaybookV7Annotation]
    let trendlines: [V19TrendlineRec]
    let weeks: [V19WeekRange]
    let mondayWicks: [String: MondayWickTimes]
    let cloudSegments: [CloudBandSegment]
    let liveRadar: PlaybookV7LiveRadar?

    static let empty = PlaybookV7Snapshot(
        fingerprint: "",
        timeframeLabel: "1H",
        ranges: [],
        htfRanges: [],
        annotations: [],
        trendlines: [],
        weeks: [],
        mondayWicks: [:],
        cloudSegments: [],
        liveRadar: nil
    )
}

/// Structure range construction algorithm for SPIKE V7.0.
enum PlaybookV7RangeAlgorithm: String, Codable, CaseIterable {
    case swingBox = "swing_box"
    case impulse = "impulse"

    var label: String {
        switch self {
        case .swingBox: return "水平摆点箱体"
        case .impulse: return "经典脉冲确认"
        }
    }
}

/// Unified single-indicator settings bundle for SPIKE V7.0.
struct PlaybookV7Settings: Codable, Equatable {
    // Range parameters
    var rangeAlgorithm: PlaybookV7RangeAlgorithm = .swingBox
    var confirmationMode: StructureConfirmationMode = .singleSide
    var fixedH1OnLowerPeriods: Bool = false
    var enableFastRejectConfirm: Bool = true
    var preserveConfirmationSweep: Bool = true
    var minMainSpanAtr: Double = 2.8
    var minMainBars: Int = 8
    var minMainSpanPct: Double = 1.5
    var showProvisionalRange: Bool = true
    var showSubRanges: Bool = false
    var enableSymmetricRecovery: Bool = true

    // Model parameters
    var curatedEdgeOnly: Bool = true
    var showExperimentalStretchMR: Bool = false
    var showRiskRewardRuler: Bool = true
    var showHTFLevelsOnLTF: Bool = true
    var enabledModels: [String: Bool] = Dictionary(
        uniqueKeysWithValues: PlaybookV7ModelKind.selectableCases.map { ($0.rawValue, true) }
    )
    var use15mEarlyMSB: Bool = true
    var maxFastSweepOutsideBars: Int = 4
    var retestWindowHours: Int = 36
    var minDisplayScore: Int = 0

    // Built-in all-in-one visual layers
    var showCloudBand: Bool = true
    var showMondayReference: Bool = true
    var showMondayExtensions: Bool = false
    var highlightMondayCandles: Bool = true
    var showTrendlines4H: Bool = true
    var showSupportTrendlines4H: Bool = false
    var showRangeFill: Bool = true
    var showBodyBounds: Bool = false
    var showExtensions: Bool = true
    var showMidpoint: Bool = true
    var showHistoryRanges: Bool = true
    var showPreSweepFVG: Bool = true
    var showDisplacementFVG: Bool = true
    var showHistoryZones: Bool = false
    var showInvalidatedModels: Bool = true

    static let `default` = PlaybookV7Settings()

    func isEnabled(_ kind: PlaybookV7ModelKind) -> Bool {
        guard kind != .none else { return false }
        if kind == .stretchMR && !showExperimentalStretchMR { return false }
        return enabledModels[kind.rawValue] ?? true
    }

    mutating func setEnabled(_ kind: PlaybookV7ModelKind, _ enabled: Bool) {
        guard kind != .none else { return }
        enabledModels[kind.rawValue] = enabled
    }

    mutating func setFamily(_ family: String, _ enabled: Bool) {
        for kind in PlaybookV7ModelKind.selectableCases where kind.family == family {
            enabledModels[kind.rawValue] = enabled
        }
    }

    func rangePeriod(for chart: CandlePeriod) -> CandlePeriod {
        fixedH1OnLowerPeriods && chart.seconds < CandlePeriod.h1.seconds ? .h1 : chart
    }

    var enabledSummary: String {
        if curatedEdgeOnly { return "实证精选" }
        let active = PlaybookV7ModelKind.selectableCases.filter { isEnabled($0) }
        if active.count == PlaybookV7ModelKind.selectableCases.count { return "M1–M4 全模型" }
        if active.isEmpty { return "仅区间" }
        let families = ["TL4H", "MR", "HTF", "M1", "M2", "M3", "M4"].filter { fam in
            PlaybookV7ModelKind.selectableCases.contains { $0.family == fam && isEnabled($0) }
        }
        return families.joined(separator: "/")
    }

    var fingerprint: String {
        let bits = PlaybookV7ModelKind.selectableCases.map { isEnabled($0) ? "1" : "0" }.joined()
        return [
            rangeAlgorithm.rawValue,
            confirmationMode.rawValue,
            fixedH1OnLowerPeriods ? "1" : "0",
            enableFastRejectConfirm ? "1" : "0",
            preserveConfirmationSweep ? "1" : "0",
            String(format: "%.2f", minMainSpanAtr),
            "\(minMainBars)",
            String(format: "%.2f", minMainSpanPct),
            showProvisionalRange ? "1" : "0",
            showSubRanges ? "1" : "0",
            enableSymmetricRecovery ? "1" : "0",
            curatedEdgeOnly ? "1" : "0",
            showExperimentalStretchMR ? "1" : "0",
            showRiskRewardRuler ? "1" : "0",
            showHTFLevelsOnLTF ? "1" : "0",
            bits,
            use15mEarlyMSB ? "1" : "0",
            "\(maxFastSweepOutsideBars)",
            "\(retestWindowHours)",
            "\(minDisplayScore)",
            showCloudBand ? "1" : "0",
            showMondayReference ? "1" : "0",
            showMondayExtensions ? "1" : "0",
            highlightMondayCandles ? "1" : "0",
            showTrendlines4H ? "1" : "0",
            showSupportTrendlines4H ? "1" : "0",
            showRangeFill ? "1" : "0",
            showBodyBounds ? "1" : "0",
            showExtensions ? "1" : "0",
            showMidpoint ? "1" : "0",
            showHistoryRanges ? "1" : "0",
            showPreSweepFVG ? "1" : "0",
            showDisplacementFVG ? "1" : "0",
            showHistoryZones ? "1" : "0",
            showInvalidatedModels ? "1" : "0"
        ].joined(separator: "|")
    }

    enum CodingKeys: String, CodingKey {
        case rangeAlgorithm, confirmationMode, fixedH1OnLowerPeriods, enableFastRejectConfirm, preserveConfirmationSweep
        case minMainSpanAtr, minMainBars, minMainSpanPct, showProvisionalRange, showSubRanges, enableSymmetricRecovery
        case enabledModels, curatedEdgeOnly, showExperimentalStretchMR, showRiskRewardRuler, showHTFLevelsOnLTF, use15mEarlyMSB, maxFastSweepOutsideBars, retestWindowHours, minDisplayScore
        case showCloudBand, showMondayReference, showMondayExtensions, highlightMondayCandles, showTrendlines4H, showSupportTrendlines4H
        case showRangeFill, showBodyBounds, showExtensions, showMidpoint, showHistoryRanges
        case showPreSweepFVG, showDisplacementFVG, showHistoryZones, showInvalidatedModels
    }

    init() {}

    init(from decoder: Decoder) throws {
        self.init()
        let c = try decoder.container(keyedBy: CodingKeys.self)
        rangeAlgorithm = try c.decodeIfPresent(PlaybookV7RangeAlgorithm.self, forKey: .rangeAlgorithm) ?? rangeAlgorithm
        confirmationMode = try c.decodeIfPresent(StructureConfirmationMode.self, forKey: .confirmationMode) ?? confirmationMode
        fixedH1OnLowerPeriods = try c.decodeIfPresent(Bool.self, forKey: .fixedH1OnLowerPeriods) ?? fixedH1OnLowerPeriods
        enableFastRejectConfirm = try c.decodeIfPresent(Bool.self, forKey: .enableFastRejectConfirm) ?? enableFastRejectConfirm
        preserveConfirmationSweep = try c.decodeIfPresent(Bool.self, forKey: .preserveConfirmationSweep) ?? preserveConfirmationSweep
        minMainSpanAtr = try c.decodeIfPresent(Double.self, forKey: .minMainSpanAtr) ?? minMainSpanAtr
        minMainBars = try c.decodeIfPresent(Int.self, forKey: .minMainBars) ?? minMainBars
        minMainSpanPct = try c.decodeIfPresent(Double.self, forKey: .minMainSpanPct) ?? minMainSpanPct
        showProvisionalRange = try c.decodeIfPresent(Bool.self, forKey: .showProvisionalRange) ?? showProvisionalRange
        showSubRanges = try c.decodeIfPresent(Bool.self, forKey: .showSubRanges) ?? showSubRanges
        enableSymmetricRecovery = try c.decodeIfPresent(Bool.self, forKey: .enableSymmetricRecovery) ?? enableSymmetricRecovery
        curatedEdgeOnly = try c.decodeIfPresent(Bool.self, forKey: .curatedEdgeOnly) ?? curatedEdgeOnly
        showExperimentalStretchMR = try c.decodeIfPresent(Bool.self, forKey: .showExperimentalStretchMR) ?? showExperimentalStretchMR
        showRiskRewardRuler = try c.decodeIfPresent(Bool.self, forKey: .showRiskRewardRuler) ?? showRiskRewardRuler
        showHTFLevelsOnLTF = try c.decodeIfPresent(Bool.self, forKey: .showHTFLevelsOnLTF) ?? showHTFLevelsOnLTF
        if let decoded = try c.decodeIfPresent([String: Bool].self, forKey: .enabledModels) {
            for (k, v) in decoded { enabledModels[k] = v }
        }
        use15mEarlyMSB = try c.decodeIfPresent(Bool.self, forKey: .use15mEarlyMSB) ?? use15mEarlyMSB
        maxFastSweepOutsideBars = try c.decodeIfPresent(Int.self, forKey: .maxFastSweepOutsideBars) ?? maxFastSweepOutsideBars
        retestWindowHours = try c.decodeIfPresent(Int.self, forKey: .retestWindowHours) ?? retestWindowHours
        minDisplayScore = try c.decodeIfPresent(Int.self, forKey: .minDisplayScore) ?? minDisplayScore
        showCloudBand = try c.decodeIfPresent(Bool.self, forKey: .showCloudBand) ?? showCloudBand
        showMondayReference = try c.decodeIfPresent(Bool.self, forKey: .showMondayReference) ?? showMondayReference
        showMondayExtensions = try c.decodeIfPresent(Bool.self, forKey: .showMondayExtensions) ?? showMondayExtensions
        highlightMondayCandles = try c.decodeIfPresent(Bool.self, forKey: .highlightMondayCandles) ?? highlightMondayCandles
        showTrendlines4H = try c.decodeIfPresent(Bool.self, forKey: .showTrendlines4H) ?? showTrendlines4H
        showSupportTrendlines4H = try c.decodeIfPresent(Bool.self, forKey: .showSupportTrendlines4H) ?? showSupportTrendlines4H
        showRangeFill = try c.decodeIfPresent(Bool.self, forKey: .showRangeFill) ?? showRangeFill
        showBodyBounds = try c.decodeIfPresent(Bool.self, forKey: .showBodyBounds) ?? showBodyBounds
        showExtensions = try c.decodeIfPresent(Bool.self, forKey: .showExtensions) ?? showExtensions
        showMidpoint = try c.decodeIfPresent(Bool.self, forKey: .showMidpoint) ?? showMidpoint
        showHistoryRanges = try c.decodeIfPresent(Bool.self, forKey: .showHistoryRanges) ?? showHistoryRanges
        showPreSweepFVG = try c.decodeIfPresent(Bool.self, forKey: .showPreSweepFVG) ?? showPreSweepFVG
        showDisplacementFVG = try c.decodeIfPresent(Bool.self, forKey: .showDisplacementFVG) ?? showDisplacementFVG
        showHistoryZones = try c.decodeIfPresent(Bool.self, forKey: .showHistoryZones) ?? showHistoryZones
        showInvalidatedModels = try c.decodeIfPresent(Bool.self, forKey: .showInvalidatedModels) ?? showInvalidatedModels
    }
}

import SwiftUI

/// Visibility controls drawing. Membership controls whether an inactive study still has a row.
enum ChartLegendStudy: String, CaseIterable {
    case playbookV7, structureRange, playbookV6, cloudV19, playbookV3
    case dualMA, momentumV1

    var visibility: WritableKeyPath<ChartOverlayConfig, Bool> {
        switch self {
        case .playbookV7: return \.showPlaybookModelsV7
        case .structureRange: return \.showPlaybookModelsV4
        case .cloudV19: return \.cloudGroupVisible
        case .playbookV3: return \.isPlaybookV3Active
        case .playbookV6: return \.showPlaybookModelsV6
        case .dualMA: return \.showAverages
        case .momentumV1: return \.showMomentumV1
        }
    }

    var settingsTarget: IndicatorSettingsTarget? {
        self == .structureRange ? .playbookV4 : IndicatorSettingsTarget(rawValue: rawValue)
    }
}

struct ChartLegendState: Codable, Equatable {
    enum Inactive: String, Codable { case hidden, removed }
    var studies: [String: Inactive] = [:]
    var scripts: [String: Inactive] = [:]
    var cloud: CloudParts?

    struct CloudParts: Codable, Equatable {
        let band: Bool
        let monday: Bool
        let trendline: Bool
    }
}

extension ChartOverlayConfig {
    fileprivate var cloudGroupVisible: Bool {
        get { showCloud || showMondayFib || showTrendline }
        set {
            if newValue {
                showCloud = legendState?.cloud?.band ?? true
                showMondayFib = legendState?.cloud?.monday ?? true
                showTrendline = legendState?.cloud?.trendline ?? true
                legendState?.cloud = nil
            } else {
                if cloudGroupVisible {
                    legendState?.cloud = .init(band: showCloud, monday: showMondayFib, trendline: showTrendline)
                }
                showCloud = false
                showMondayFib = false
                showTrendline = false
            }
        }
    }

    mutating func setCloudBandFromMenu(_ enabled: Bool) {
        if enabled && !cloudGroupVisible && legendState?.cloud != nil {
            cloudGroupVisible = true
        }
        showCloud = enabled
    }

    func legendStudies(inStrategyReplay replay: Bool) -> [ChartLegendStudy] {
        ChartLegendStudy.allCases.filter { study in
            if showPlaybookModelsV7 && !replay {
                switch study {
                case .playbookV7: return true
                case .structureRange, .playbookV6, .cloudV19, .playbookV3:
                    return false
                default: break
                }
            }
            if study == .playbookV7 && (replay || showPlaybookModelsV6 || showPlaybookModelsV4 || isPlaybookV3Active) {
                return false
            }
            if showPlaybookModelsV6 && (study == .structureRange || study == .playbookV3) { return false }
            if usesStructureChart && study == .playbookV3 { return false }
            if study == .playbookV6 && (showPlaybookModelsV4 || isPlaybookV3Active) { return false }
            switch study {
            case .playbookV3, .playbookV6:
                if replay { return false }
            default: break
            }
            // Turning a study back on from the indicators menu always restores its row.
            if self[keyPath: study.visibility] { return true }
            if let state = legendState?.studies[study.rawValue] { return state == .hidden }
            switch study {
            case .structureRange, .cloudV19: return true
            case .playbookV3: return true
            default: return false
            }
        }
    }

    mutating func toggleLegendStudy(_ study: ChartLegendStudy) {
        let visible = self[keyPath: study.visibility]
        if legendState == nil { legendState = .init() }
        legendState?.studies[study.rawValue] = visible ? .hidden : nil
        self[keyPath: study.visibility] = !visible
    }

    mutating func removeLegendStudy(_ study: ChartLegendStudy) {
        if legendState == nil { legendState = .init() }
        legendState?.studies[study.rawValue] = .removed
        self[keyPath: study.visibility] = false
    }
}

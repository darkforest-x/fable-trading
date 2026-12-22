import Foundation

// MARK: - Shared Playbook Model Taxonomy (Used by V3.0 / V6.0 / MarketRadar)

enum PlaybookModelKind: String, Codable, Equatable {
    case m1a = "M1-A"
    case m1b = "M1-B"
    case m1c = "M1-C"
    case m1d = "M1-D"
    case m2a = "M2-A"
    case m2d = "M2-D"
    case m3a = "M3-A"
    case m3b = "M3-B"
    case m4a = "M4-A"
    case m4b = "M4-B"
    case none = "NONE"

    var shortTitle: String {
        switch self {
        case .m1a: return "M1-A 多头中继扫低"
        case .m1b: return "M1-B 空头中继扫高"
        case .m1c: return "M1-C 底部反转扫低"
        case .m1d: return "M1-D 顶部反转扫高"
        case .m2a: return "M2-A 破线蓄势多"
        case .m2d: return "M2-D 假破线空"
        case .m3a: return "M3-A 绿云多"
        case .m3b: return "M3-B 红云空"
        case .m4a: return "M4-A SMT二探多"
        case .m4b: return "M4-B 抢跑站云多"
        case .none: return "观望"
        }
    }

    var isLong: Bool? {
        switch self {
        case .m1a, .m1c, .m2a, .m3a, .m4a, .m4b: return true
        case .m1b, .m1d, .m2d, .m3b: return false
        case .none: return nil
        }
    }
}

enum PlaybookLiveStage: String, Codable, Equatable {
    case mondayBuilding = "周一建区间"
    case watching = "酝酿观察"
    case msbConfirmed = "MSB成立·待回踩"
    case active = "触发运行中"
    case trap = "假突破警示"
    case invalidated = "失效切换"
    case flat = "区间震荡"
}

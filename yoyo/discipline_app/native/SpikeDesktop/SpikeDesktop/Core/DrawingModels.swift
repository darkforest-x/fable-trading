import Foundation

enum MagnetMode: String, CaseIterable, Codable, Identifiable {
    case off
    case weak
    case strong

    var id: String { rawValue }

    var title: String {
        switch self {
        case .off: return "关闭磁铁"
        case .weak: return "弱磁铁模式"
        case .strong: return "强磁铁模式"
        }
    }

    var isEnabled: Bool { self != .off }
}

/// 1:1 TradingView left-rail grouped tool families.
enum DrawingToolGroup: String, CaseIterable, Identifiable {
    case cursor
    case trendLines
    case fib
    case projection
    case shapes
    case annotation

    var id: String { rawValue }

    var title: String {
        switch self {
        case .cursor: return "指针"
        case .trendLines: return "趋势线工具"
        case .fib: return "斐波那契工具"
        case .projection: return "预测与测量"
        case .shapes: return "几何图形"
        case .annotation: return "文字标注"
        }
    }

    var tools: [DrawingToolType] {
        switch self {
        case .cursor: return [.select]
        case .trendLines: return [.trend, .ray, .hline, .hray, .vline, .channel]
        case .fib: return [.fib]
        case .projection: return [.long, .short]
        case .shapes: return [.rect]
        case .annotation: return [.text]
        }
    }

    var defaultTool: DrawingToolType {
        tools.first ?? .select
    }
}

enum DrawingToolType: String, CaseIterable, Codable, Identifiable {
    case select
    case trend
    case ray
    case hray
    case hline
    case vline
    case channel
    case fib
    case long
    case short
    case rect
    case text
    case measure
    case zoomIn

    var id: String { rawValue }

    var title: String {
        switch self {
        case .select: return "十字光标"
        case .trend: return "趋势线"
        case .ray: return "射线"
        case .hray: return "水平射线"
        case .hline: return "水平线"
        case .vline: return "垂直线"
        case .channel: return "平行通道"
        case .fib: return "斐波那契回撤"
        case .long: return "多头仓位"
        case .short: return "空头仓位"
        case .rect: return "矩形区域"
        case .text: return "文本标注"
        case .measure: return "测量"
        case .zoomIn: return "放大"
        }
    }

    var shortcutHint: String? {
        switch self {
        case .trend: return "⌥T"
        case .hline: return "⌥H"
        case .hray: return "⌥J"
        case .vline: return "⌥V"
        case .fib: return "⌥F"
        case .measure: return "Shift+拖"
        default: return nil
        }
    }

    var systemIcon: String {
        switch self {
        case .select: return "plus"
        case .trend: return "line.diagonal"
        case .ray: return "arrow.up.right"
        case .hray: return "arrow.right"
        case .hline: return "minus"
        case .vline: return "line.vertical"
        case .channel: return "line.3.horizontal"
        case .fib: return "text.alignleft"
        case .long: return "arrow.up.right.square"
        case .short: return "arrow.down.right.square"
        case .rect: return "rectangle"
        case .text: return "textformat"
        case .measure: return "ruler"
        case .zoomIn: return "plus.magnifyingglass"
        }
    }

    var group: DrawingToolGroup? {
        for g in DrawingToolGroup.allCases {
            if g.tools.contains(self) { return g }
        }
        return nil
    }

    var requiredPoints: Int {
        switch self {
        case .select: return 0
        case .hray, .hline, .vline, .long, .short, .text: return 1
        case .trend, .ray, .fib, .rect, .measure, .zoomIn: return 2
        case .channel: return 3
        }
    }

    var expectedStoredPoints: Int {
        switch self {
        case .select, .zoomIn: return 0
        case .hray, .hline, .vline, .text: return 1
        case .trend, .ray, .fib, .rect, .measure: return 2
        case .channel, .long, .short: return 3
        }
    }
}

enum DrawingLineStyle: String, Codable, CaseIterable, Identifiable {
    case solid
    case dashed
    case dotted

    var id: String { rawValue }

    var label: String {
        switch self {
        case .solid: return "实线"
        case .dashed: return "虚线"
        case .dotted: return "点线"
        }
    }

    var dashPattern: [CGFloat] {
        switch self {
        case .solid: return []
        case .dashed: return [6, 4]
        case .dotted: return [2, 3]
        }
    }
}

struct DrawingPoint: Codable, Equatable {
    var time: Double   // UTC epoch seconds
    var price: Double
}

enum FibExtendMode: String, Codable, CaseIterable, Identifiable {
    case none
    case left
    case right
    case both

    var id: String { rawValue }

    var label: String {
        switch self {
        case .none: return "不延伸"
        case .left: return "左侧延长线"
        case .right: return "右侧延长线"
        case .both: return "双向延长线"
        }
    }
}

struct FibLevelSpec: Codable, Equatable, Identifiable {
    var id: String
    var ratio: Double
    var enabled: Bool
    var colorHex: UInt32

    var formattedRatio: String {
        if abs(ratio - ratio.rounded()) < 1e-6 {
            return String(format: "%.0f", ratio)
        }
        let s = String(format: "%.4f", ratio)
        var trimmed = s
        while trimmed.hasSuffix("0") { trimmed.removeLast() }
        if trimmed.hasSuffix(".") { trimmed.removeLast() }
        return trimmed
    }
}

/// 1:1 TradingView Fibonacci Retracement style & custom level checklist (defaults match user's exact TradingView template).
struct FibRetracementSettings: Codable, Equatable {
    var showTrendline: Bool = false
    var extendMode: FibExtendMode = .left
    var lineWidth: Double = 0.85
    var lineStyle: DrawingLineStyle = .solid
    var showPrices: Bool = true
    var showOteZone: Bool = true
    var oteColorHex: UInt32 = 0xF59E0B
    var levels: [FibLevelSpec] = FibRetracementSettings.defaultLevels

    init(
        showTrendline: Bool = false,
        extendMode: FibExtendMode = .left,
        lineWidth: Double = 0.85,
        lineStyle: DrawingLineStyle = .solid,
        showPrices: Bool = true,
        showOteZone: Bool = true,
        oteColorHex: UInt32 = 0xF59E0B,
        levels: [FibLevelSpec] = FibRetracementSettings.defaultLevels
    ) {
        self.showTrendline = showTrendline
        self.extendMode = extendMode
        self.lineWidth = lineWidth
        self.lineStyle = lineStyle
        self.showPrices = showPrices
        self.showOteZone = showOteZone
        self.oteColorHex = oteColorHex
        self.levels = levels
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        showTrendline = try c.decodeIfPresent(Bool.self, forKey: .showTrendline) ?? false
        extendMode = try c.decodeIfPresent(FibExtendMode.self, forKey: .extendMode) ?? .left
        lineWidth = try c.decodeIfPresent(Double.self, forKey: .lineWidth) ?? 0.85
        lineStyle = try c.decodeIfPresent(DrawingLineStyle.self, forKey: .lineStyle) ?? .solid
        showPrices = try c.decodeIfPresent(Bool.self, forKey: .showPrices) ?? true
        showOteZone = try c.decodeIfPresent(Bool.self, forKey: .showOteZone) ?? true
        oteColorHex = try c.decodeIfPresent(UInt32.self, forKey: .oteColorHex) ?? 0xF59E0B
        levels = try c.decodeIfPresent([FibLevelSpec].self, forKey: .levels) ?? Self.defaultLevels
    }

    static let defaultGray: UInt32 = 0x9598A1

    /// Matches user's exact checked TradingView levels (`0.5, 0.618, 0.705, 0.95, 1.13, 1.27, 1.618, 2`) plus full optional set.
    static let defaultLevels: [FibLevelSpec] = [
        FibLevelSpec(id: "l-0", ratio: 0.0, enabled: false, colorHex: defaultGray),
        FibLevelSpec(id: "l-236", ratio: 0.236, enabled: false, colorHex: defaultGray),
        FibLevelSpec(id: "l-382", ratio: 0.382, enabled: false, colorHex: defaultGray),
        FibLevelSpec(id: "l-500", ratio: 0.5, enabled: true, colorHex: defaultGray),
        FibLevelSpec(id: "l-618", ratio: 0.618, enabled: true, colorHex: defaultGray),
        FibLevelSpec(id: "l-660", ratio: 0.66, enabled: false, colorHex: defaultGray),
        FibLevelSpec(id: "l-705", ratio: 0.705, enabled: true, colorHex: defaultGray),
        FibLevelSpec(id: "l-750", ratio: 0.75, enabled: false, colorHex: defaultGray),
        FibLevelSpec(id: "l-786", ratio: 0.786, enabled: false, colorHex: defaultGray),
        FibLevelSpec(id: "l-950", ratio: 0.95, enabled: true, colorHex: defaultGray),
        FibLevelSpec(id: "l-1000", ratio: 1.0, enabled: false, colorHex: defaultGray),
        FibLevelSpec(id: "l-1130", ratio: 1.13, enabled: true, colorHex: defaultGray),
        FibLevelSpec(id: "l-1270", ratio: 1.27, enabled: true, colorHex: defaultGray),
        FibLevelSpec(id: "l-1414", ratio: 1.414, enabled: false, colorHex: defaultGray),
        FibLevelSpec(id: "l-1618", ratio: 1.618, enabled: true, colorHex: defaultGray),
        FibLevelSpec(id: "l-1705", ratio: 1.705, enabled: false, colorHex: defaultGray),
        FibLevelSpec(id: "l-2000", ratio: 2.0, enabled: true, colorHex: defaultGray),
        FibLevelSpec(id: "l-2272", ratio: 2.272, enabled: false, colorHex: defaultGray),
        FibLevelSpec(id: "l-2414", ratio: 2.414, enabled: false, colorHex: defaultGray),
        FibLevelSpec(id: "l-2618", ratio: 2.618, enabled: false, colorHex: defaultGray),
        FibLevelSpec(id: "l-3618", ratio: 3.618, enabled: false, colorHex: defaultGray),
        FibLevelSpec(id: "l-4000", ratio: 4.0, enabled: false, colorHex: defaultGray),
    ]

    static let `default` = FibRetracementSettings()
    private static let storageKey = "spike.desktop.fibSettings.v1"

    static func load() -> FibRetracementSettings {
        SettingsPersistence.load(FibRetracementSettings.self, key: storageKey, defaultValue: .default)
    }

    func save() {
        if let data = try? JSONEncoder().encode(self) {
            UserDefaults.standard.set(data, forKey: Self.storageKey)
        }
    }
}

struct ChartDrawingItem: Codable, Equatable, Identifiable {
    let id: String
    let type: DrawingToolType
    var points: [DrawingPoint]
    var colorHex: UInt32? = nil
    var lineWidth: Double? = nil
    var lineStyle: DrawingLineStyle? = nil
    var extendRight: Bool? = nil
    var text: String? = nil
    var fibSettings: FibRetracementSettings? = nil

    static let colorPresets: [(name: String, hex: UInt32)] = [
        ("蓝", 0x2962FF),
        ("黑", 0x131722),
        ("橙", 0xF59E0B),
        ("绿", 0x089981),
        ("红", 0xF23645),
        ("紫", 0xA855F7),
    ]

    static let widthPresets: [Double] = [0.5, 0.75, 1.0, 1.5, 2.0, 3.0]

    static func defaultLineWidth(for type: DrawingToolType) -> Double {
        switch type {
        case .hray, .hline, .vline:
            return 0.75
        default:
            return 1.0
        }
    }

    static let fibRatios: [(ratio: Double, label: String, hex: UInt32)] = [
        (0.0, "0", 0x788291),
        (0.236, "0.236", 0xEF4444),
        (0.382, "0.382", 0xF59E0B),
        (0.5, "0.5", 0x10B981),
        (0.618, "0.618", 0x1684ED),
        (0.786, "0.786", 0x0EA5E9),
        (1.0, "1", 0x788291),
        (1.618, "1.618", 0xA855F7),
    ]
}

struct TextAnnotationDraft: Equatable {
    var point: DrawingPoint
    var text: String = ""
    var editingDrawingId: String? = nil
}

struct DrawingEnvelope: Codable {
    var version: Int = 1
    var items: [ChartDrawingItem]
}

/// Persists drawings locally per contract using the exact UTC-seconds/price schema
/// compatible with the web frontend's spike:chart-drawings:v1 format.
@MainActor
final class DrawingStore {
    static let shared = DrawingStore()

    private var cache: [String: [ChartDrawingItem]] = [:]
    private let encoder: JSONEncoder = {
        let e = JSONEncoder()
        e.outputFormatting = [.prettyPrinted, .sortedKeys]
        return e
    }()
    private let decoder = JSONDecoder()

    private var rootDir: URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        return base.appendingPathComponent("SPIKE/drawings", isDirectory: true)
    }

    func items(for symbol: String) -> [ChartDrawingItem] {
        if let cached = cache[symbol] { return cached }
        let loaded = loadFromDisk(symbol: symbol)
        cache[symbol] = loaded
        return loaded
    }

    func save(_ items: [ChartDrawingItem], for symbol: String) {
        let trimmed = Array(items.prefix(100))
        cache[symbol] = trimmed
        let dir = rootDir
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let file = fileURL(for: symbol)
        if let data = try? encoder.encode(DrawingEnvelope(version: 1, items: trimmed)) {
            try? data.write(to: file, options: .atomic)
        }
    }

    func exportJSON(for symbol: String) throws -> String {
        let data = try encoder.encode(DrawingEnvelope(version: 1, items: items(for: symbol)))
        return String(decoding: data, as: UTF8.self)
    }

    func importJSON(_ jsonText: String, for symbol: String) throws -> [ChartDrawingItem] {
        guard let data = jsonText.data(using: .utf8) else {
            throw APIError(status: 0, message: "画线 JSON 编码无效")
        }
        let env = try decoder.decode(DrawingEnvelope.self, from: data)
        guard env.version == 1 else {
            throw APIError(status: 0, message: "不支持的画线格式版本")
        }
        let valid = env.items.filter { $0.points.count == $0.type.expectedStoredPoints && $0.points.allSatisfy { $0.time > 0 && $0.price > 0 && $0.time.isFinite && $0.price.isFinite } }
        save(valid, for: symbol)
        return valid
    }

    private func fileURL(for symbol: String) -> URL {
        let safe = symbol.replacingOccurrences(of: "/", with: "_")
        return rootDir.appendingPathComponent("\(safe).json")
    }

    private func loadFromDisk(symbol: String) -> [ChartDrawingItem] {
        guard let data = try? Data(contentsOf: fileURL(for: symbol)),
              let env = try? decoder.decode(DrawingEnvelope.self, from: data),
              env.version == 1 else {
            return []
        }
        return env.items
    }
}

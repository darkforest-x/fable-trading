import Foundation
import SwiftUI

// MARK: - Persistent Script Model & Store

struct PineUserScript: Identifiable, Codable, Equatable {
    var id: String
    var name: String
    var code: String
    var enabled: Bool
    var updatedAt: Date

    static let builtInTemplates: [PineUserScript] = [
        PineUserScript(
            id: "tpl-dual-ma-v11",
            name: "双均线 V1.1 (20/60/120 · SPIKE 原版)",
            code: """
            //@version=6
            indicator(title="双均线 V1.1 · SPIKE 样式", shorttitle="双均线 V1.1", overlay=true)
            len1 = input.int(20, title="周期 1", minval=1, display=display.none)
            len2 = input.int(60, title="周期 2", minval=1, display=display.none)
            len3 = input.int(120, title="周期 3", minval=1, display=display.none)

            sma1 = ta.sma(close, len1)
            sma2 = ta.sma(close, len2)
            sma3 = ta.sma(close, len3)
            ema1 = ta.ema(close, len1)
            ema2 = ta.ema(close, len2)
            ema3 = ta.ema(close, len3)

            plot(sma1, title="SMA 20", color=color.new(color.black, 38), linewidth=1, display=display.pane)
            plot(ema1, title="EMA 20", color=color.new(color.black, 58), linewidth=1, display=display.pane)
            plot(sma2, title="SMA 60", color=color.new(color.blue, 40), linewidth=1, display=display.pane)
            plot(ema2, title="EMA 60", color=color.new(color.blue, 60), linewidth=1, display=display.pane)
            plot(sma3, title="SMA 120", color=color.new(color.purple, 48), linewidth=1, display=display.pane)
            plot(ema3, title="EMA 120", color=color.new(color.purple, 66), linewidth=1, display=display.pane)
            """,
            enabled: false,
            updatedAt: Date()
        ),
        PineUserScript(
            id: "tpl-ema-ribbon",
            name: "EMA 趋势均线组 (21/55/200)",
            code: """
            //@version=5
            indicator("EMA 趋势均线组", overlay=true)
            len1 = input.int(21, title="快线")
            len2 = input.int(55, title="中线")
            len3 = input.int(200, title="慢线")

            e1 = ta.ema(close, len1)
            e2 = ta.ema(close, len2)
            e3 = ta.ema(close, len3)

            p1 = plot(e1, title="EMA 21", color=#F59E0B, linewidth=1.4)
            p2 = plot(e2, title="EMA 55", color=#38BDF8, linewidth=1.5)
            plot(e3, title="EMA 200", color=#A855F7, linewidth=1.8)
            fill(p1, p2, color=e1 >= e2 ? color.new(#089981, 86) : color.new(#F23645, 86))
            """,
            enabled: false,
            updatedAt: Date()
        ),
        PineUserScript(
            id: "tpl-bollinger",
            name: "布林带通道 (BB 20, 2.0)",
            code: """
            //@version=5
            indicator("布林带 (BB 20, 2.0)", overlay=true)
            length = input.int(20, title="周期")
            mult = input.float(2.0, title="标准差倍数")

            basis = ta.sma(close, length)
            dev = mult * ta.stdev(close, length)
            upper = basis + dev
            lower = basis - dev

            pU = plot(upper, title="上轨", color=color.new(#089981, 25), linewidth=1.2)
            plot(basis, title="中轨", color=color.new(#94A3B8, 20), linewidth=1.1)
            pL = plot(lower, title="下轨", color=color.new(#F23645, 25), linewidth=1.2)
            fill(pU, pL, color=color.new(#64748B, 90))
            """,
            enabled: false,
            updatedAt: Date()
        ),
        PineUserScript(
            id: "tpl-donchian-break",
            name: "唐奇安通道 (20) + 突破信号",
            code: """
            //@version=5
            indicator("唐奇安突破通道", overlay=true)
            n = input.int(20, title="回看周期")

            hi = ta.highest(high[1], n)
            lo = ta.lowest(low[1], n)
            mid = (hi + lo) / 2

            pH = plot(hi, title="高点上轨", color=color.new(#089981, 30), linewidth=1.2)
            plot(mid, title="中轴", color=color.new(#787B86, 45), linewidth=1)
            pL = plot(lo, title="低点下轨", color=color.new(#F23645, 30), linewidth=1.2)
            fill(pH, pL, color=color.new(#94A3B8, 92))

            longSig = ta.crossover(close, hi)
            shortSig = ta.crossunder(close, lo)
            plotshape(longSig, title="上破", style=shape.triangleup, location=location.belowbar, color=#089981, text="破高")
            plotshape(shortSig, title="下破", style=shape.triangledown, location=location.abovebar, color=#F23645, text="破低")
            """,
            enabled: false,
            updatedAt: Date()
        ),
    ]
}

final class PineScriptStore {
    static let shared = PineScriptStore()

    private let encoder: JSONEncoder = {
        let e = JSONEncoder()
        e.outputFormatting = [.prettyPrinted, .sortedKeys]
        e.dateEncodingStrategy = .iso8601
        return e
    }()

    private let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.dateDecodingStrategy = .iso8601
        return d
    }()

    private var fileURL: URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        return base.appendingPathComponent("SpikeDesktop/pine_scripts.json")
    }

    func load() -> [PineUserScript] {
        guard let data = try? Data(contentsOf: fileURL),
              let items = try? decoder.decode([PineUserScript].self, from: data),
              !items.isEmpty else {
            return PineUserScript.builtInTemplates
        }
        return items
    }

    func save(_ scripts: [PineUserScript]) {
        try? FileManager.default.createDirectory(at: fileURL.deletingLastPathComponent(), withIntermediateDirectories: true)
        if let data = try? encoder.encode(scripts) {
            try? data.write(to: fileURL, options: .atomic)
        }
    }
}

// MARK: - Evaluation Outputs

struct PineRGBA: Equatable {
    var r: Double
    var g: Double
    var b: Double
    var a: Double

    var swiftUIColor: Color {
        Color(.sRGB, red: r, green: g, blue: b, opacity: a)
    }

    func withTransparency(_ transp: Double) -> PineRGBA {
        let clamped = min(100, max(0, transp))
        return PineRGBA(r: r, g: g, b: b, a: 1.0 - clamped / 100.0)
    }

    static func fromHex(_ raw: String) -> PineRGBA? {
        let s = raw.hasPrefix("#") ? String(raw.dropFirst()) : raw
        guard s.count == 6 || s.count == 8, let val = UInt64(s, radix: 16) else { return nil }
        if s.count == 6 {
            return PineRGBA(
                r: Double((val >> 16) & 0xFF) / 255.0,
                g: Double((val >> 8) & 0xFF) / 255.0,
                b: Double(val & 0xFF) / 255.0,
                a: 1.0
            )
        } else {
            return PineRGBA(
                r: Double((val >> 24) & 0xFF) / 255.0,
                g: Double((val >> 16) & 0xFF) / 255.0,
                b: Double((val >> 8) & 0xFF) / 255.0,
                a: Double(val & 0xFF) / 255.0
            )
        }
    }

    static func named(_ name: String) -> PineRGBA? {
        switch name.lowercased() {
        case "color.red": return fromHex("#F23645")
        case "color.green": return fromHex("#089981")
        case "color.teal": return fromHex("#0D9488")
        case "color.lime": return fromHex("#22C55E")
        case "color.blue": return fromHex("#2962FF")
        case "color.aqua": return fromHex("#06B6D4")
        case "color.orange": return fromHex("#FF9800")
        case "color.yellow": return fromHex("#EAB308")
        case "color.purple": return fromHex("#A855F7")
        case "color.fuchsia": return fromHex("#EC4899")
        case "color.maroon": return fromHex("#991B1B")
        case "color.navy": return fromHex("#1E3A8A")
        case "color.olive": return fromHex("#65A30D")
        case "color.white": return fromHex("#FFFFFF")
        case "color.black": return fromHex("#131722")
        case "color.gray": return fromHex("#787B86")
        case "color.silver": return fromHex("#B2B5BE")
        default: return nil
        }
    }
}

enum PinePlotStyle: String, Equatable {
    case line
    case stepline
    case circles
    case histogram
}

enum PineShapeKind: String, Equatable {
    case triangleUp
    case triangleDown
    case circle
    case diamond
    case cross
    case labelUp
    case labelDown
}

enum PineShapeLocation: String, Equatable {
    case aboveBar
    case belowBar
}

struct PinePlotOutput: Equatable, Identifiable {
    let id: Int
    let title: String
    let values: [Double]
    let colors: [PineRGBA?]
    let defaultColor: PineRGBA
    let lineWidth: CGFloat
    let style: PinePlotStyle
}

struct PineHLineOutput: Equatable, Identifiable {
    let id: Int
    let title: String
    let price: Double
    let color: PineRGBA
    let dashed: Bool
}

struct PineFillOutput: Equatable, Identifiable {
    let id: Int
    let plotA: Int
    let plotB: Int
    let colors: [PineRGBA?]
    let defaultColor: PineRGBA
}

struct PineShapeOutput: Equatable, Identifiable {
    let id: Int
    let title: String
    let flags: [Bool]
    let shape: PineShapeKind
    let location: PineShapeLocation
    let color: PineRGBA
    let text: String?
}

struct PineScriptError: Error, Equatable {
    let line: Int
    let message: String
}

struct PineEvaluationResult: Equatable, Identifiable {
    let scriptId: String
    let title: String
    let overlay: Bool
    let plots: [PinePlotOutput]
    let hlines: [PineHLineOutput]
    let fills: [PineFillOutput]
    let shapes: [PineShapeOutput]
    let bgColors: [PineRGBA?]
    let error: PineScriptError?

    var id: String { scriptId }

    var latestReadoutText: String {
        let items = plots.compactMap { p -> String? in
            guard let v = p.values.last, v.isFinite else { return nil }
            return "\(p.title.isEmpty ? "" : "\(p.title) ")\(PriceFormatter.format(v))"
        }
        return items.prefix(3).joined(separator: "  ")
    }
}

// MARK: - Lightweight Native Pine v5/v6 Interpreter

enum PineScriptEngine {
    static func extractTitle(from code: String, fallback: String) -> String {
        let lines = code.components(separatedBy: .newlines)
        for line in lines {
            let trimmed = line.trimmingCharacters(in: .whitespaces)
            if trimmed.hasPrefix("indicator(") || trimmed.hasPrefix("study(") {
                if let q1 = trimmed.firstIndex(of: "\""),
                   let q2 = trimmed[trimmed.index(after: q1)...].firstIndex(of: "\"") {
                    let s = String(trimmed[trimmed.index(after: q1)..<q2]).trimmingCharacters(in: .whitespaces)
                    if !s.isEmpty { return s }
                }
                if let q1 = trimmed.firstIndex(of: "'"),
                   let q2 = trimmed[trimmed.index(after: q1)...].firstIndex(of: "'") {
                    let s = String(trimmed[trimmed.index(after: q1)..<q2]).trimmingCharacters(in: .whitespaces)
                    if !s.isEmpty { return s }
                }
            }
        }
        return fallback
    }

    static func evaluate(script: PineUserScript, candles: [Candle]) -> PineEvaluationResult {
        let fallbackTitle = extractTitle(from: script.code, fallback: script.name)
        guard !candles.isEmpty else {
            return PineEvaluationResult(
                scriptId: script.id, title: fallbackTitle, overlay: true,
                plots: [], hlines: [], fills: [], shapes: [], bgColors: [], error: nil
            )
        }
        let runtime = PineRuntime(scriptId: script.id, defaultName: script.name, candles: candles)
        return runtime.run(code: script.code)
    }
}

// MARK: - Lexer

private enum PineTokenKind: Equatable {
    case number(Double)
    case string(String)
    case hexColor(String)
    case ident(String)
    case op(String)
    case lParen, rParen, lBracket, rBracket, comma, question, colon, assign, reassign
    case eof
}

private struct PineToken {
    let kind: PineTokenKind
}

private struct PineLogicalLine {
    let lineNumber: Int
    let text: String
}

private enum PineLexer {
    /// Joins multi-line parenthesized expressions while tracking the starting line number for error reporting.
    static func logicalLines(from source: String) -> [PineLogicalLine] {
        let rawLines = source.components(separatedBy: .newlines)
        var out: [PineLogicalLine] = []
        var buffer = ""
        var startLine = 1
        var parenDepth = 0

        for (idx, raw) in rawLines.enumerated() {
            let lineNo = idx + 1
            let cleaned = stripLineComment(raw)
            let trimmed = cleaned.trimmingCharacters(in: .whitespaces)
            if buffer.isEmpty {
                if trimmed.isEmpty { continue }
                startLine = lineNo
                buffer = trimmed
            } else {
                buffer += " " + trimmed
            }
            parenDepth += netParenDelta(cleaned)
            if parenDepth <= 0 {
                parenDepth = 0
                out.append(PineLogicalLine(lineNumber: startLine, text: buffer))
                buffer = ""
            }
        }
        if !buffer.isEmpty {
            out.append(PineLogicalLine(lineNumber: startLine, text: buffer))
        }
        return out
    }

    private static func stripLineComment(_ line: String) -> String {
        var inSingle = false
        var inDouble = false
        let chars = Array(line)
        var i = 0
        while i < chars.count {
            let c = chars[i]
            if c == "'" && !inDouble { inSingle.toggle() }
            else if c == "\"" && !inSingle { inDouble.toggle() }
            else if !inSingle && !inDouble && c == "/" && i + 1 < chars.count && chars[i + 1] == "/" {
                return String(chars[0..<i])
            }
            i += 1
        }
        return line
    }

    private static func netParenDelta(_ s: String) -> Int {
        var inSingle = false, inDouble = false, delta = 0
        for c in s {
            if c == "'" && !inDouble { inSingle.toggle() }
            else if c == "\"" && !inSingle { inDouble.toggle() }
            else if !inSingle && !inDouble {
                if c == "(" || c == "[" { delta += 1 }
                else if c == ")" || c == "]" { delta -= 1 }
            }
        }
        return delta
    }

    static func tokenize(_ line: String, lineNumber: Int) throws -> [PineToken] {
        var tokens: [PineToken] = []
        let chars = Array(line)
        let n = chars.count
        var i = 0

        while i < n {
            let c = chars[i]
            if c.isWhitespace { i += 1; continue }

            // String literal
            if c == "\"" || c == "'" {
                let quote = c
                i += 1
                var buf = ""
                while i < n && chars[i] != quote {
                    if chars[i] == "\\" && i + 1 < n {
                        i += 1
                        buf.append(chars[i])
                    } else {
                        buf.append(chars[i])
                    }
                    i += 1
                }
                guard i < n else {
                    throw PineScriptError(line: lineNumber, message: "字符串缺少闭合引号")
                }
                i += 1
                tokens.append(PineToken(kind: .string(buf)))
                continue
            }

            // Hex color literal (#RRGGBB or #RRGGBBAA)
            if c == "#" {
                let start = i
                i += 1
                while i < n && chars[i].isHexDigit { i += 1 }
                let hex = String(chars[start..<i])
                tokens.append(PineToken(kind: .hexColor(hex)))
                continue
            }

            // Number literal
            if c.isNumber || (c == "." && i + 1 < n && chars[i + 1].isNumber) {
                let start = i
                var hasDot = (c == ".")
                i += 1
                while i < n {
                    if chars[i].isNumber {
                        i += 1
                    } else if chars[i] == "." && !hasDot {
                        hasDot = true
                        i += 1
                    } else {
                        break
                    }
                }
                let raw = String(chars[start..<i])
                guard let val = Double(raw) else {
                    throw PineScriptError(line: lineNumber, message: "无效数字格式：\(raw)")
                }
                tokens.append(PineToken(kind: .number(val)))
                continue
            }

            // Identifier (supports dot-namespaced symbols like ta.ema, color.new, input.int)
            if c.isLetter || c == "_" {
                let start = i
                i += 1
                while i < n && (chars[i].isLetter || chars[i].isNumber || chars[i] == "_" || chars[i] == ".") {
                    i += 1
                }
                let ident = String(chars[start..<i])
                if ident == "and" || ident == "or" || ident == "not" {
                    tokens.append(PineToken(kind: .op(ident)))
                } else {
                    tokens.append(PineToken(kind: .ident(ident)))
                }
                continue
            }

            // Two-character operators
            if i + 1 < n {
                let two = String([c, chars[i + 1]])
                switch two {
                case "==", "!=", "<=", ">=":
                    tokens.append(PineToken(kind: .op(two)))
                    i += 2
                    continue
                case ":=":
                    tokens.append(PineToken(kind: .reassign))
                    i += 2
                    continue
                default:
                    break
                }
            }

            switch c {
            case "(": tokens.append(PineToken(kind: .lParen))
            case ")": tokens.append(PineToken(kind: .rParen))
            case "[": tokens.append(PineToken(kind: .lBracket))
            case "]": tokens.append(PineToken(kind: .rBracket))
            case ",": tokens.append(PineToken(kind: .comma))
            case "?": tokens.append(PineToken(kind: .question))
            case ":": tokens.append(PineToken(kind: .colon))
            case "=": tokens.append(PineToken(kind: .assign))
            case "+", "-", "*", "/", "%", "<", ">":
                tokens.append(PineToken(kind: .op(String(c))))
            default:
                throw PineScriptError(line: lineNumber, message: "不支持的符号 '\(c)'")
            }
            i += 1
        }
        tokens.append(PineToken(kind: .eof))
        return tokens
    }
}

// MARK: - Runtime & Vectorized Evaluator

private enum PineValue {
    case number(Double)
    case series([Double])
    case boolVal(Bool)
    case boolSeries([Bool])
    case string(String)
    case color(PineRGBA)
    case colorSeries([PineRGBA?])
    case plotRef(Int)
    case tuple([PineValue])
    case na

    func asSeries(count: Int) -> [Double] {
        switch self {
        case .series(let arr): return arr
        case .number(let v): return Array(repeating: v, count: count)
        case .boolVal(let b): return Array(repeating: b ? 1.0 : 0.0, count: count)
        case .boolSeries(let arr): return arr.map { $0 ? 1.0 : 0.0 }
        case .na: return Array(repeating: Double.nan, count: count)
        default: return Array(repeating: Double.nan, count: count)
        }
    }

    func asScalarNumber() -> Double? {
        switch self {
        case .number(let v): return v
        case .series(let arr): return arr.last
        default: return nil
        }
    }

    func asBoolSeries(count: Int) -> [Bool] {
        switch self {
        case .boolSeries(let arr): return arr
        case .boolVal(let b): return Array(repeating: b, count: count)
        case .number(let v): return Array(repeating: v.isFinite && v != 0, count: count)
        case .series(let arr): return arr.map { $0.isFinite && $0 != 0 }
        default: return Array(repeating: false, count: count)
        }
    }

    func asColorSeries(count: Int) -> (series: [PineRGBA?], fallback: PineRGBA) {
        switch self {
        case .color(let c):
            return (Array(repeating: c, count: count), c)
        case .colorSeries(let arr):
            let fb = arr.compactMap { $0 }.last ?? PineRGBA(r: 0.92, g: 0.65, b: 0.15, a: 1.0)
            return (arr, fb)
        default:
            let fb = PineRGBA(r: 0.92, g: 0.65, b: 0.15, a: 1.0)
            return (Array(repeating: fb, count: count), fb)
        }
    }

    func asString() -> String? {
        if case .string(let s) = self { return s }
        return nil
    }
}

private struct PineArg {
    let name: String?
    let value: PineValue
}

private final class PineRuntime {
    let scriptId: String
    let candles: [Candle]
    let barCount: Int

    var title: String
    var overlay: Bool = true
    var env: [String: PineValue] = [:]
    var plots: [PinePlotOutput] = []
    var hlines: [PineHLineOutput] = []
    var fills: [PineFillOutput] = []
    var shapes: [PineShapeOutput] = []
    var bgColors: [PineRGBA?] = []

    init(scriptId: String, defaultName: String, candles: [Candle]) {
        self.scriptId = scriptId
        self.title = defaultName
        self.candles = candles
        self.barCount = candles.count
        self.bgColors = Array(repeating: nil, count: candles.count)
        seedBuiltins()
    }

    private func seedBuiltins() {
        env["open"] = .series(candles.map(\.open))
        env["high"] = .series(candles.map(\.high))
        env["low"] = .series(candles.map(\.low))
        env["close"] = .series(candles.map(\.close))
        env["volume"] = .series(candles.map(\.volume))
        env["hl2"] = .series(candles.map { ($0.high + $0.low) * 0.5 })
        env["hlc3"] = .series(candles.map { ($0.high + $0.low + $0.close) / 3.0 })
        env["ohlc4"] = .series(candles.map { ($0.open + $0.high + $0.low + $0.close) * 0.25 })
        env["time"] = .series(candles.map { $0.time * 1000.0 })
        env["bar_index"] = .series((0..<barCount).map { Double($0) })
        env["true"] = .boolVal(true)
        env["false"] = .boolVal(false)
        env["na"] = .na

        // Pine v5/v6 standard enum constants so scripts copied from TradingView parse cleanly
        env["display.none"] = .number(0)
        env["display.pane"] = .number(1)
        env["display.all"] = .number(2)
        env["display.data_window"] = .number(4)
        env["display.status_line"] = .number(8)
        env["display.price_scale"] = .number(16)
        env["syminfo.basecurrency"] = .string("BTC")
        env["syminfo.ticker"] = .string("BTCUSDT.P")
        env["syminfo.tickerid"] = .string("OKX:BTCUSDT.P")
        env["chart.bg_color"] = .color(PineRGBA(r: 1, g: 1, b: 1, a: 1))
        env["chart.fg_color"] = .color(PineRGBA(r: 0.075, g: 0.09, b: 0.133, a: 1))
        env["chart.is_standard"] = .boolVal(true)
        env["barmerge.lookahead_off"] = .number(0)
        env["barmerge.lookahead_on"] = .number(1)
        env["xloc.bar_time"] = .string("bar_time")
        env["xloc.bar_index"] = .string("bar_index")
        env["extend.right"] = .string("right")
        env["extend.none"] = .string("none")
        env["size.tiny"] = .string("tiny")
        env["size.small"] = .string("small")
        env["size.normal"] = .string("normal")
        env["line.style_solid"] = .string("solid")
        env["line.style_dashed"] = .string("dashed")
        env["line.style_dotted"] = .string("dotted")
        env["dayofweek.sunday"] = .number(1)
        env["dayofweek.monday"] = .number(2)
        env["dayofweek.tuesday"] = .number(3)
        env["dayofweek.wednesday"] = .number(4)
        env["dayofweek.thursday"] = .number(5)
        env["dayofweek.friday"] = .number(6)
        env["dayofweek.saturday"] = .number(7)
    }

    func run(code: String) -> PineEvaluationResult {
        // Detect complex TradingView server-only Pine v6 constructs upfront with actionable Chinese guidance
        if code.contains("request.security(") || code.contains("\ntype ") || code.contains("\nmethod ") {
            let isSpikeBuiltin = code.contains("SPIKE") || code.contains("月首周") || code.contains("mondayEngine")
            let isOrderSignalV3 = code.contains("做单指标") || code.contains("quatro_sma_signals") || code.contains("spa_sig_perfect_long")
            let hint: String
            if isOrderSignalV3 {
                hint = "此脚本已 1:1 原生内置为「做单指标 V3.0 (正式版)」，支持 5m/10m/15m/60m 跨周期过滤与全部信号标签；请直接在顶栏「fx 指标」中勾选开启即可流畅运行。"
            } else if isSpikeBuiltin {
                hint = "此脚本使用了 TradingView 跨周期(request.security)与自定义结构体(type/method)。本端已 1:1 原生内置「SPIKE 云带 V1.9 / 月首周 1.618 V1.5 / 双均线 V1.1」，直接在顶栏「fx 指标」开启即可流畅渲染且支持无前视回放。"
            } else {
                hint = "当前轻量引擎暂不支持 request.security 跨周期与 type/method 结构体；标准单周期指标(ta.*/plot/fill/hline/plotshape/bgcolor)可直接运行。"
            }
            return PineEvaluationResult(
                scriptId: scriptId, title: title, overlay: overlay,
                plots: [], hlines: [], fills: [], shapes: [], bgColors: bgColors,
                error: PineScriptError(line: 1, message: hint)
            )
        }
        let lines = PineLexer.logicalLines(from: code)
        for logical in lines {
            do {
                let tokens = try PineLexer.tokenize(logical.text, lineNumber: logical.lineNumber)
                guard tokens.count > 1 else { continue }
                try executeStatement(tokens: tokens, lineNumber: logical.lineNumber)
            } catch let err as PineScriptError {
                return PineEvaluationResult(
                    scriptId: scriptId, title: title, overlay: overlay,
                    plots: plots, hlines: hlines, fills: fills, shapes: shapes,
                    bgColors: bgColors, error: err
                )
            } catch {
                return PineEvaluationResult(
                    scriptId: scriptId, title: title, overlay: overlay,
                    plots: plots, hlines: hlines, fills: fills, shapes: shapes,
                    bgColors: bgColors,
                    error: PineScriptError(line: logical.lineNumber, message: error.localizedDescription)
                )
            }
        }
        return PineEvaluationResult(
            scriptId: scriptId, title: title, overlay: overlay,
            plots: plots, hlines: hlines, fills: fills, shapes: shapes,
            bgColors: bgColors, error: nil
        )
    }

    private func executeStatement(tokens: [PineToken], lineNumber: Int) throws {
        var parser = ExprParser(tokens: tokens, lineNumber: lineNumber, runtime: self)

        // Check unsupported control-flow blocks explicitly so user gets clear line feedback
        if case .ident(let kw) = parser.peek().kind,
           ["for", "while", "switch", "type", "method", "import", "export"].contains(kw) {
            throw PineScriptError(line: lineNumber, message: "当前轻量引擎暂不支持 '\(kw)' 语句")
        }
        if case .ident("strategy") = parser.peek().kind {
            throw PineScriptError(line: lineNumber, message: "桌面端仅支持只读指标 (indicator)，不支持 strategy 策略脚本")
        }

        // Optional leading type/var/const keyword: `const int x = ...`, `var float x = ...`, `int x = ...`
        var idx = 0
        while idx + 2 < tokens.count,
              case .ident(let kw) = tokens[idx].kind,
              ["const", "var", "varip", "float", "int", "bool", "color", "string", "series", "simple"].contains(kw) {
            idx += 1
        }

        // Tuple destructuring: `[a, b, c] = expr`
        if case .lBracket = tokens[idx].kind {
            var names: [String] = []
            var scan = idx + 1
            while scan < tokens.count {
                if case .ident(let nm) = tokens[scan].kind {
                    names.append(nm)
                    scan += 1
                    if case .comma = tokens[scan].kind { scan += 1; continue }
                    if case .rBracket = tokens[scan].kind { scan += 1; break }
                } else {
                    break
                }
            }
            if !names.isEmpty && scan < tokens.count && (tokens[scan].kind == .assign || tokens[scan].kind == .reassign) {
                var rhsParser = ExprParser(tokens: Array(tokens[(scan + 1)...]), lineNumber: lineNumber, runtime: self)
                let val = try rhsParser.parseExpression()
                if case .tuple(let vals) = val {
                    for (k, nm) in names.enumerated() where k < vals.count && nm != "_" {
                        env[nm] = vals[k]
                    }
                } else if let first = names.first, first != "_" {
                    env[first] = val
                }
                return
            }
        }

        // Variable assignment: `ident = expr` or `ident := expr`
        if case .ident(let varName) = tokens[idx].kind,
           idx + 1 < tokens.count,
           (tokens[idx + 1].kind == .assign || tokens[idx + 1].kind == .reassign) {
            var rhsParser = ExprParser(tokens: Array(tokens[(idx + 2)...]), lineNumber: lineNumber, runtime: self)
            let val = try rhsParser.parseExpression()
            env[varName] = val
            return
        }

        // Standalone expression / function call (indicator, plot, hline, fill, plotshape, bgcolor)
        _ = try parser.parseExpression()
    }

    // MARK: - Function Dispatch

    func callFunction(name: String, args: [PineArg], lineNumber: Int) throws -> PineValue {
        func arg(_ index: Int, _ keys: String...) -> PineValue? {
            for k in keys {
                if let hit = args.first(where: { $0.name == k }) { return hit.value }
            }
            let positional = args.filter { $0.name == nil }
            return index < positional.count ? positional[index].value : nil
        }

        switch name {
        case "indicator", "study":
            if let t = arg(0, "title", "shorttitle")?.asString(), !t.isEmpty {
                self.title = t
            }
            if let ov = arg(2, "overlay") {
                if case .boolVal(let b) = ov { self.overlay = b }
            }
            return .na

        case "input", "input.int", "input.float", "input.bool", "input.color", "input.source", "input.string":
            return arg(0, "defval") ?? .na

        case "nz":
            let src = (arg(0, "source") ?? .na).asSeries(count: barCount)
            let rep = (arg(1, "replacement") ?? .number(0)).asSeries(count: barCount)
            return .series((0..<barCount).map { src[$0].isFinite ? src[$0] : rep[$0] })

        case "na":
            if args.isEmpty { return .na }
            let src = (arg(0, "x") ?? .na).asSeries(count: barCount)
            return .boolSeries(src.map { !$0.isFinite })

        case "fixnan":
            let src = (arg(0, "source") ?? .na).asSeries(count: barCount)
            var out = Array(repeating: Double.nan, count: barCount)
            var lastValid = Double.nan
            for i in 0..<barCount {
                if src[i].isFinite { lastValid = src[i] }
                out[i] = lastValid
            }
            return .series(out)

        case "color.new":
            let base = (arg(0, "color") ?? .color(PineRGBA(r: 0.5, g: 0.5, b: 0.5, a: 1)))
            let transp = arg(1, "transp")?.asScalarNumber() ?? 0
            switch base {
            case .color(let c):
                return .color(c.withTransparency(transp))
            case .colorSeries(let arr):
                return .colorSeries(arr.map { $0?.withTransparency(transp) })
            default:
                return .color(PineRGBA(r: 0.5, g: 0.5, b: 0.5, a: 1).withTransparency(transp))
            }

        case "color.rgb":
            let r = (arg(0, "red")?.asScalarNumber() ?? 128) / 255.0
            let g = (arg(1, "green")?.asScalarNumber() ?? 128) / 255.0
            let b = (arg(2, "blue")?.asScalarNumber() ?? 128) / 255.0
            let t = arg(3, "transp")?.asScalarNumber() ?? 0
            return .color(PineRGBA(r: r, g: g, b: b, a: 1.0).withTransparency(t))

        // MARK: ta.* Technical Analysis
        case "ta.sma", "sma":
            let src = (arg(0, "source") ?? .na).asSeries(count: barCount)
            let len = max(1, Int(arg(1, "length")?.asScalarNumber() ?? 14))
            return .series(calcSMA(src, length: len))

        case "ta.ema", "ema":
            let src = (arg(0, "source") ?? .na).asSeries(count: barCount)
            let len = max(1, Int(arg(1, "length")?.asScalarNumber() ?? 14))
            return .series(calcEMA(src, length: len))

        case "ta.wma", "wma":
            let src = (arg(0, "source") ?? .na).asSeries(count: barCount)
            let len = max(1, Int(arg(1, "length")?.asScalarNumber() ?? 14))
            return .series(calcWMA(src, length: len))

        case "ta.rma", "rma":
            let src = (arg(0, "source") ?? .na).asSeries(count: barCount)
            let len = max(1, Int(arg(1, "length")?.asScalarNumber() ?? 14))
            return .series(calcRMA(src, length: len))

        case "ta.stdev", "stdev":
            let src = (arg(0, "source") ?? .na).asSeries(count: barCount)
            let len = max(1, Int(arg(1, "length")?.asScalarNumber() ?? 20))
            return .series(calcStdev(src, length: len))

        case "ta.highest", "highest":
            let (src, len): ([Double], Int) = {
                if args.count == 1 {
                    return (candles.map(\.high), max(1, Int(arg(0, "length")?.asScalarNumber() ?? 14)))
                }
                return ((arg(0, "source") ?? .na).asSeries(count: barCount), max(1, Int(arg(1, "length")?.asScalarNumber() ?? 14)))
            }()
            return .series(calcRollingExtreme(src, length: len, isMax: true))

        case "ta.lowest", "lowest":
            let (src, len): ([Double], Int) = {
                if args.count == 1 {
                    return (candles.map(\.low), max(1, Int(arg(0, "length")?.asScalarNumber() ?? 14)))
                }
                return ((arg(0, "source") ?? .na).asSeries(count: barCount), max(1, Int(arg(1, "length")?.asScalarNumber() ?? 14)))
            }()
            return .series(calcRollingExtreme(src, length: len, isMax: false))

        case "ta.tr", "tr":
            return .series(calcTR())

        case "ta.atr", "atr":
            let len = max(1, Int(arg(0, "length")?.asScalarNumber() ?? 14))
            return .series(calcRMA(calcTR(), length: len))

        case "ta.rsi", "rsi":
            let src = (arg(0, "source") ?? .na).asSeries(count: barCount)
            let len = max(1, Int(arg(1, "length")?.asScalarNumber() ?? 14))
            return .series(calcRSI(src, length: len))

        case "ta.vwap", "vwap":
            return .series(calcVWAP())

        case "ta.bb":
            let src = (arg(0, "series", "source") ?? .na).asSeries(count: barCount)
            let len = max(1, Int(arg(1, "length")?.asScalarNumber() ?? 20))
            let mult = arg(2, "mult")?.asScalarNumber() ?? 2.0
            let basis = calcSMA(src, length: len)
            let dev = calcStdev(src, length: len)
            let up = (0..<barCount).map { basis[$0] + mult * dev[$0] }
            let lo = (0..<barCount).map { basis[$0] - mult * dev[$0] }
            return .tuple([.series(basis), .series(up), .series(lo)])

        case "ta.crossover", "crossover":
            let a = (arg(0, "source1") ?? .na).asSeries(count: barCount)
            let b = (arg(1, "source2") ?? .na).asSeries(count: barCount)
            var res = Array(repeating: false, count: barCount)
            for i in 1..<barCount {
                if a[i].isFinite && b[i].isFinite && a[i - 1].isFinite && b[i - 1].isFinite {
                    res[i] = a[i] > b[i] && a[i - 1] <= b[i - 1]
                }
            }
            return .boolSeries(res)

        case "ta.crossunder", "crossunder":
            let a = (arg(0, "source1") ?? .na).asSeries(count: barCount)
            let b = (arg(1, "source2") ?? .na).asSeries(count: barCount)
            var res = Array(repeating: false, count: barCount)
            for i in 1..<barCount {
                if a[i].isFinite && b[i].isFinite && a[i - 1].isFinite && b[i - 1].isFinite {
                    res[i] = a[i] < b[i] && a[i - 1] >= b[i - 1]
                }
            }
            return .boolSeries(res)

        case "ta.change", "change":
            let a = (arg(0, "source") ?? .na).asSeries(count: barCount)
            let len = max(1, Int(arg(1, "length")?.asScalarNumber() ?? 1))
            var out = Array(repeating: Double.nan, count: barCount)
            for i in len..<barCount { out[i] = a[i] - a[i - len] }
            return .series(out)

        case "ta.rising":
            let a = (arg(0, "source") ?? .na).asSeries(count: barCount)
            let len = max(1, Int(arg(1, "length")?.asScalarNumber() ?? 1))
            var res = Array(repeating: false, count: barCount)
            for i in len..<barCount {
                var ok = a[i].isFinite
                for k in 1...len where ok {
                    ok = a[i - k].isFinite && a[i] > a[i - k]
                }
                res[i] = ok
            }
            return .boolSeries(res)

        case "ta.falling":
            let a = (arg(0, "source") ?? .na).asSeries(count: barCount)
            let len = max(1, Int(arg(1, "length")?.asScalarNumber() ?? 1))
            var res = Array(repeating: false, count: barCount)
            for i in len..<barCount {
                var ok = a[i].isFinite
                for k in 1...len where ok {
                    ok = a[i - k].isFinite && a[i] < a[i - k]
                }
                res[i] = ok
            }
            return .boolSeries(res)

        // MARK: math.*
        case "math.abs", "abs":
            return unaryMath(arg(0)) { abs($0) }
        case "math.sqrt", "sqrt":
            return unaryMath(arg(0)) { $0 >= 0 ? sqrt($0) : Double.nan }
        case "math.log", "log":
            return unaryMath(arg(0)) { $0 > 0 ? log($0) : Double.nan }
        case "math.round", "round":
            return unaryMath(arg(0)) { Foundation.round($0) }
        case "math.floor", "floor":
            return unaryMath(arg(0)) { Foundation.floor($0) }
        case "math.ceil", "ceil":
            return unaryMath(arg(0)) { Foundation.ceil($0) }
        case "math.max", "max":
            return binaryMath(arg(0), arg(1)) { Swift.max($0, $1) }
        case "math.min", "min":
            return binaryMath(arg(0), arg(1)) { Swift.min($0, $1) }
        case "math.pow", "pow":
            return binaryMath(arg(0), arg(1)) { Foundation.pow($0, $1) }

        // MARK: Drawing Primitives
        case "plot":
            let series = (arg(0, "series") ?? .na).asSeries(count: barCount)
            let plotTitle = arg(1, "title")?.asString() ?? ""
            let colVal = arg(2, "color") ?? .color(PineRGBA(r: 0.96, g: 0.62, b: 0.04, a: 1))
            let (colSeries, defCol) = colVal.asColorSeries(count: barCount)
            let lw = CGFloat(min(6, max(0.8, arg(3, "linewidth")?.asScalarNumber() ?? 1.4)))
            let styleRaw = arg(4, "style")?.asString() ?? "line"
            let style: PinePlotStyle = {
                if styleRaw.contains("step") { return .stepline }
                if styleRaw.contains("circle") { return .circles }
                if styleRaw.contains("hist") { return .histogram }
                return .line
            }()
            let idx = plots.count
            plots.append(PinePlotOutput(
                id: idx, title: plotTitle, values: series,
                colors: colSeries, defaultColor: defCol, lineWidth: lw, style: style
            ))
            return .plotRef(idx)

        case "hline":
            guard let price = arg(0, "price")?.asScalarNumber(), price.isFinite else { return .na }
            let hTitle = arg(1, "title")?.asString() ?? ""
            let (_, defCol) = (arg(2, "color") ?? .color(PineRGBA(r: 0.47, g: 0.48, b: 0.52, a: 0.8))).asColorSeries(count: barCount)
            let ls = arg(3, "linestyle")?.asString() ?? "dashed"
            let dashed = !ls.contains("solid")
            hlines.append(PineHLineOutput(id: hlines.count, title: hTitle, price: price, color: defCol, dashed: dashed))
            return .na

        case "fill":
            guard let a = arg(0, "plot1"), let b = arg(1, "plot2"),
                  case .plotRef(let idxA) = a, case .plotRef(let idxB) = b else {
                throw PineScriptError(line: lineNumber, message: "fill(p1, p2, ...) 需要传入两个 plot(...) 返回值")
            }
            let (colSeries, defCol) = (arg(2, "color") ?? .color(PineRGBA(r: 0.5, g: 0.55, b: 0.65, a: 0.14))).asColorSeries(count: barCount)
            fills.append(PineFillOutput(id: fills.count, plotA: idxA, plotB: idxB, colors: colSeries, defaultColor: defCol))
            return .na

        case "plotshape":
            let flags = (arg(0, "series") ?? .boolVal(false)).asBoolSeries(count: barCount)
            let sTitle = arg(1, "title")?.asString() ?? ""
            let styleRaw = arg(2, "style")?.asString() ?? "shape.triangleup"
            let locRaw = arg(3, "location")?.asString() ?? "location.abovebar"
            let (_, col) = (arg(4, "color") ?? .color(PineRGBA(r: 0.03, g: 0.6, b: 0.51, a: 1))).asColorSeries(count: barCount)
            let text = arg(5, "text")?.asString()
            let shape: PineShapeKind = {
                if styleRaw.contains("triangledown") { return .triangleDown }
                if styleRaw.contains("triangleup") { return .triangleUp }
                if styleRaw.contains("circle") { return .circle }
                if styleRaw.contains("diamond") { return .diamond }
                if styleRaw.contains("cross") || styleRaw.contains("xcross") { return .cross }
                if styleRaw.contains("labeldown") { return .labelDown }
                if styleRaw.contains("labelup") { return .labelUp }
                return locRaw.contains("below") ? .triangleUp : .triangleDown
            }()
            let loc: PineShapeLocation = locRaw.contains("below") ? .belowBar : .aboveBar
            shapes.append(PineShapeOutput(id: shapes.count, title: sTitle, flags: flags, shape: shape, location: loc, color: col, text: text))
            return .na

        case "bgcolor":
            guard let cVal = arg(0, "color") else { return .na }
            let (series, _) = cVal.asColorSeries(count: barCount)
            for i in 0..<barCount {
                if let c = series[i] { bgColors[i] = c }
            }
            return .na

        default:
            throw PineScriptError(line: lineNumber, message: "暂不支持函数 '\(name)(...)'")
        }
    }

    private func unaryMath(_ v: PineValue?, _ fn: (Double) -> Double) -> PineValue {
        guard let v else { return .na }
        if case .number(let x) = v { return .number(fn(x)) }
        return .series(v.asSeries(count: barCount).map { $0.isFinite ? fn($0) : Double.nan })
    }

    private func binaryMath(_ a: PineValue?, _ b: PineValue?, _ fn: (Double, Double) -> Double) -> PineValue {
        guard let a, let b else { return .na }
        if case .number(let x) = a, case .number(let y) = b { return .number(fn(x, y)) }
        let sa = a.asSeries(count: barCount)
        let sb = b.asSeries(count: barCount)
        return .series((0..<barCount).map { (sa[$0].isFinite && sb[$0].isFinite) ? fn(sa[$0], sb[$0]) : Double.nan })
    }

    // MARK: - TA Math Kernels

    private func calcSMA(_ src: [Double], length: Int) -> [Double] {
        var out = Array(repeating: Double.nan, count: barCount)
        guard length <= barCount else { return out }
        var sum = 0.0
        var valid = 0
        for i in 0..<barCount {
            if src[i].isFinite { sum += src[i]; valid += 1 }
            if i >= length {
                let old = src[i - length]
                if old.isFinite { sum -= old; valid -= 1 }
            }
            if i >= length - 1 && valid == length {
                out[i] = sum / Double(length)
            }
        }
        return out
    }

    private func calcEMA(_ src: [Double], length: Int) -> [Double] {
        var out = Array(repeating: Double.nan, count: barCount)
        let alpha = 2.0 / Double(length + 1)
        var ema = Double.nan
        var seedSum = 0.0
        var seedCount = 0
        for i in 0..<barCount {
            let v = src[i]
            guard v.isFinite else { continue }
            if !ema.isFinite {
                seedSum += v
                seedCount += 1
                if seedCount == length {
                    ema = seedSum / Double(length)
                    out[i] = ema
                }
            } else {
                ema = alpha * v + (1.0 - alpha) * ema
                out[i] = ema
            }
        }
        return out
    }

    private func calcRMA(_ src: [Double], length: Int) -> [Double] {
        var out = Array(repeating: Double.nan, count: barCount)
        let alpha = 1.0 / Double(length)
        var rma = Double.nan
        var seedSum = 0.0
        var seedCount = 0
        for i in 0..<barCount {
            let v = src[i]
            guard v.isFinite else { continue }
            if !rma.isFinite {
                seedSum += v
                seedCount += 1
                if seedCount == length {
                    rma = seedSum / Double(length)
                    out[i] = rma
                }
            } else {
                rma = alpha * v + (1.0 - alpha) * rma
                out[i] = rma
            }
        }
        return out
    }

    private func calcWMA(_ src: [Double], length: Int) -> [Double] {
        var out = Array(repeating: Double.nan, count: barCount)
        let denom = Double(length * (length + 1)) * 0.5
        for i in (length - 1)..<barCount {
            var num = 0.0
            var ok = true
            for k in 0..<length {
                let v = src[i - length + 1 + k]
                if !v.isFinite { ok = false; break }
                num += v * Double(k + 1)
            }
            if ok { out[i] = num / denom }
        }
        return out
    }

    private func calcStdev(_ src: [Double], length: Int) -> [Double] {
        var out = Array(repeating: Double.nan, count: barCount)
        let mean = calcSMA(src, length: length)
        for i in (length - 1)..<barCount {
            let m = mean[i]
            guard m.isFinite else { continue }
            var sq = 0.0
            var ok = true
            for k in (i - length + 1)...i {
                let v = src[k]
                if !v.isFinite { ok = false; break }
                let d = v - m
                sq += d * d
            }
            if ok { out[i] = sqrt(sq / Double(length)) }
        }
        return out
    }

    private func calcRollingExtreme(_ src: [Double], length: Int, isMax: Bool) -> [Double] {
        var out = Array(repeating: Double.nan, count: barCount)
        for i in (length - 1)..<barCount {
            var best = isMax ? -Double.infinity : Double.infinity
            var ok = true
            for k in (i - length + 1)...i {
                let v = src[k]
                if !v.isFinite { ok = false; break }
                best = isMax ? max(best, v) : min(best, v)
            }
            if ok { out[i] = best }
        }
        return out
    }

    private func calcTR() -> [Double] {
        var out = Array(repeating: Double.nan, count: barCount)
        for i in 0..<barCount {
            let c = candles[i]
            if i == 0 {
                out[i] = c.high - c.low
            } else {
                let pc = candles[i - 1].close
                out[i] = max(c.high - c.low, max(abs(c.high - pc), abs(c.low - pc)))
            }
        }
        return out
    }

    private func calcRSI(_ src: [Double], length: Int) -> [Double] {
        var gains = Array(repeating: Double.nan, count: barCount)
        var losses = Array(repeating: Double.nan, count: barCount)
        for i in 1..<barCount {
            if src[i].isFinite && src[i - 1].isFinite {
                let d = src[i] - src[i - 1]
                gains[i] = max(0, d)
                losses[i] = max(0, -d)
            }
        }
        let ag = calcRMA(gains, length: length)
        let al = calcRMA(losses, length: length)
        var out = Array(repeating: Double.nan, count: barCount)
        for i in 0..<barCount {
            if ag[i].isFinite && al[i].isFinite {
                if al[i] == 0 { out[i] = 100 }
                else { out[i] = 100.0 - 100.0 / (1.0 + ag[i] / al[i]) }
            }
        }
        return out
    }

    private func calcVWAP() -> [Double] {
        var out = Array(repeating: Double.nan, count: barCount)
        var cumPV = 0.0
        var cumV = 0.0
        var lastDay = -1
        for i in 0..<barCount {
            let c = candles[i]
            let day = Int(floor(c.time / 86_400.0))
            if day != lastDay {
                cumPV = 0
                cumV = 0
                lastDay = day
            }
            let tp = (c.high + c.low + c.close) / 3.0
            let vol = max(0, c.volume)
            cumPV += tp * vol
            cumV += vol
            out[i] = cumV > 0 ? cumPV / cumV : tp
        }
        return out
    }
}

// MARK: - Recursive Descent Expression Parser

private struct ExprParser {
    let tokens: [PineToken]
    let lineNumber: Int
    let runtime: PineRuntime
    var pos: Int = 0

    func peek(_ offset: Int = 0) -> PineToken {
        let idx = pos + offset
        return idx < tokens.count ? tokens[idx] : PineToken(kind: .eof)
    }

    mutating func consume() -> PineToken {
        let tok = peek()
        if pos < tokens.count { pos += 1 }
        return tok
    }

    mutating func parseExpression() throws -> PineValue {
        try parseTernary()
    }

    private mutating func parseTernary() throws -> PineValue {
        let cond = try parseOr()
        if peek().kind == .question {
            _ = consume()
            let tVal = try parseTernary()
            guard peek().kind == .colon else {
                throw PineScriptError(line: lineNumber, message: "三元表达式缺少 ':'")
            }
            _ = consume()
            let fVal = try parseTernary()
            return evalTernary(cond: cond, thenVal: tVal, elseVal: fVal)
        }
        return cond
    }

    private mutating func parseOr() throws -> PineValue {
        var left = try parseAnd()
        while case .op("or") = peek().kind {
            _ = consume()
            let right = try parseAnd()
            let a = left.asBoolSeries(count: runtime.barCount)
            let b = right.asBoolSeries(count: runtime.barCount)
            left = .boolSeries((0..<runtime.barCount).map { a[$0] || b[$0] })
        }
        return left
    }

    private mutating func parseAnd() throws -> PineValue {
        var left = try parseEquality()
        while case .op("and") = peek().kind {
            _ = consume()
            let right = try parseEquality()
            let a = left.asBoolSeries(count: runtime.barCount)
            let b = right.asBoolSeries(count: runtime.barCount)
            left = .boolSeries((0..<runtime.barCount).map { a[$0] && b[$0] })
        }
        return left
    }

    private mutating func parseEquality() throws -> PineValue {
        var left = try parseComparison()
        while case .op(let op) = peek().kind, (op == "==" || op == "!=") {
            _ = consume()
            let right = try parseComparison()
            let a = left.asSeries(count: runtime.barCount)
            let b = right.asSeries(count: runtime.barCount)
            left = .boolSeries((0..<runtime.barCount).map { op == "==" ? a[$0] == b[$0] : a[$0] != b[$0] })
        }
        return left
    }

    private mutating func parseComparison() throws -> PineValue {
        var left = try parseAdditive()
        while case .op(let op) = peek().kind, ["<", "<=", ">", ">="].contains(op) {
            _ = consume()
            let right = try parseAdditive()
            let a = left.asSeries(count: runtime.barCount)
            let b = right.asSeries(count: runtime.barCount)
            left = .boolSeries((0..<runtime.barCount).map { i in
                guard a[i].isFinite && b[i].isFinite else { return false }
                switch op {
                case "<": return a[i] < b[i]
                case "<=": return a[i] <= b[i]
                case ">": return a[i] > b[i]
                default: return a[i] >= b[i]
                }
            })
        }
        return left
    }

    private mutating func parseAdditive() throws -> PineValue {
        var left = try parseMultiplicative()
        while case .op(let op) = peek().kind, (op == "+" || op == "-") {
            _ = consume()
            let right = try parseMultiplicative()
            left = evalArithmetic(left, right, op: op)
        }
        return left
    }

    private mutating func parseMultiplicative() throws -> PineValue {
        var left = try parseUnary()
        while case .op(let op) = peek().kind, ["*", "/", "%"].contains(op) {
            _ = consume()
            let right = try parseUnary()
            left = evalArithmetic(left, right, op: op)
        }
        return left
    }

    private mutating func parseUnary() throws -> PineValue {
        if case .op(let op) = peek().kind {
            if op == "-" {
                _ = consume()
                let v = try parseUnary()
                if case .number(let n) = v { return .number(-n) }
                return .series(v.asSeries(count: runtime.barCount).map { -$0 })
            }
            if op == "+" {
                _ = consume()
                return try parseUnary()
            }
            if op == "not" {
                _ = consume()
                let v = try parseUnary()
                return .boolSeries(v.asBoolSeries(count: runtime.barCount).map { !$0 })
            }
        }
        return try parsePostfix()
    }

    private mutating func parsePostfix() throws -> PineValue {
        var val = try parsePrimary()
        while peek().kind == .lBracket {
            _ = consume()
            let offsetVal = try parseExpression()
            guard peek().kind == .rBracket else {
                throw PineScriptError(line: lineNumber, message: "历史偏移 '[...]' 缺少右括号 ']'")
            }
            _ = consume()
            let shift = max(0, Int(offsetVal.asScalarNumber() ?? 0))
            val = shiftHistory(val, by: shift)
        }
        return val
    }

    private mutating func parsePrimary() throws -> PineValue {
        let tok = consume()
        switch tok.kind {
        case .number(let n):
            return .number(n)
        case .string(let s):
            return .string(s)
        case .hexColor(let hex):
            guard let col = PineRGBA.fromHex(hex) else {
                throw PineScriptError(line: lineNumber, message: "无效颜色代码：\(hex)")
            }
            return .color(col)
        case .lParen:
            let inner = try parseExpression()
            guard peek().kind == .rParen else {
                throw PineScriptError(line: lineNumber, message: "括号未闭合，缺少 ')'")
            }
            _ = consume()
            return inner
        case .ident(let name):
            // Function call
            if peek().kind == .lParen {
                _ = consume()
                var args: [PineArg] = []
                if peek().kind != .rParen {
                    while true {
                        var argName: String? = nil
                        if case .ident(let paramName) = peek().kind, peek(1).kind == .assign {
                            argName = paramName
                            _ = consume()
                            _ = consume()
                        }
                        let val = try parseExpression()
                        args.append(PineArg(name: argName, value: val))
                        if peek().kind == .comma {
                            _ = consume()
                            continue
                        }
                        break
                    }
                }
                guard peek().kind == .rParen else {
                    throw PineScriptError(line: lineNumber, message: "函数 '\(name)' 缺少闭合括号 ')'")
                }
                _ = consume()
                return try runtime.callFunction(name: name, args: args, lineNumber: lineNumber)
            }
            if let existing = runtime.env[name] {
                return existing
            }
            if let col = PineRGBA.named(name) {
                return .color(col)
            }
            if name.hasPrefix("shape.") || name.hasPrefix("location.") || name.hasPrefix("plot.style_") || name.hasPrefix("hline.style_") {
                return .string(name)
            }
            throw PineScriptError(line: lineNumber, message: "未定义标识符 '\(name)'")
        default:
            throw PineScriptError(line: lineNumber, message: "意外语法标记")
        }
    }

    private func evalArithmetic(_ l: PineValue, _ r: PineValue, op: String) -> PineValue {
        if case .number(let a) = l, case .number(let b) = r {
            return .number(applyScalar(a, b, op: op))
        }
        let sa = l.asSeries(count: runtime.barCount)
        let sb = r.asSeries(count: runtime.barCount)
        return .series((0..<runtime.barCount).map { applyScalar(sa[$0], sb[$0], op: op) })
    }

    private func applyScalar(_ a: Double, _ b: Double, op: String) -> Double {
        guard a.isFinite && b.isFinite else { return Double.nan }
        switch op {
        case "+": return a + b
        case "-": return a - b
        case "*": return a * b
        case "/": return b == 0 ? Double.nan : a / b
        case "%": return b == 0 ? Double.nan : a.truncatingRemainder(dividingBy: b)
        default: return Double.nan
        }
    }

    private func evalTernary(cond: PineValue, thenVal: PineValue, elseVal: PineValue) -> PineValue {
        let mask = cond.asBoolSeries(count: runtime.barCount)
        let isColorBranch: Bool = {
            switch (thenVal, elseVal) {
            case (.color, _), (_, .color), (.colorSeries, _), (_, .colorSeries): return true
            default: return false
            }
        }()
        if isColorBranch {
            let tArr: [PineRGBA?] = {
                switch thenVal {
                case .color(let c): return Array(repeating: c, count: runtime.barCount)
                case .colorSeries(let a): return a
                default: return Array(repeating: nil, count: runtime.barCount)
                }
            }()
            let fArr: [PineRGBA?] = {
                switch elseVal {
                case .color(let c): return Array(repeating: c, count: runtime.barCount)
                case .colorSeries(let a): return a
                default: return Array(repeating: nil, count: runtime.barCount)
                }
            }()
            return .colorSeries((0..<runtime.barCount).map { mask[$0] ? tArr[$0] : fArr[$0] })
        }
        let tSer = thenVal.asSeries(count: runtime.barCount)
        let fSer = elseVal.asSeries(count: runtime.barCount)
        return .series((0..<runtime.barCount).map { mask[$0] ? tSer[$0] : fSer[$0] })
    }

    private func shiftHistory(_ val: PineValue, by shift: Int) -> PineValue {
        guard shift > 0 else { return val }
        switch val {
        case .boolSeries(let arr):
            var out = Array(repeating: false, count: runtime.barCount)
            for i in shift..<runtime.barCount { out[i] = arr[i - shift] }
            return .boolSeries(out)
        case .colorSeries(let arr):
            var out: [PineRGBA?] = Array(repeating: nil, count: runtime.barCount)
            for i in shift..<runtime.barCount { out[i] = arr[i - shift] }
            return .colorSeries(out)
        default:
            let arr = val.asSeries(count: runtime.barCount)
            var out = Array(repeating: Double.nan, count: runtime.barCount)
            for i in shift..<runtime.barCount { out[i] = arr[i - shift] }
            return .series(out)
        }
    }
}

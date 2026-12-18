// In-memory observation only. The native engine chooses the radar before the probe runs.
import Foundation

enum RadarProbe {
    static var latest: PlaybookV3Annotation?
    static var tail: [(PlaybookV3Annotation, PlaybookV3LiveRadar)] = []

    static func reset() {
        latest = nil
        tail.removeAll(keepingCapacity: true)
    }

    static func ranked(_ head: PlaybookV3LiveRadar?) -> [(PlaybookV3Annotation, PlaybookV3LiveRadar)] {
        guard let latest, let head else { return [] }
        precondition(latest.rangeKey == head.rangeKey && latest.kind == head.kind)
        return [(latest, head)] + tail
    }
}

struct Bars: Decodable {
    let h, q, f: [Candle]
    let low, high: Double
}

struct Input: Decodable {
    let book: [String: Bars]
    let start, cut, expires: Double
    let week: String
}

struct Observer {
    var seen = Set<String>()
    var rows = [[String: Any]]()
    var counts = [String: Int]()

    mutating func capture(_ arm: String, _ symbol: String, _ cut: Double, _ close: Double,
                          _ radar: PlaybookV3LiveRadar?, origin: PlaybookV3Annotation? = nil,
                          rank: Int = 0, head: PlaybookV3LiveRadar? = nil) {
        let tag = arm + "/" + (radar?.stage.rawValue ?? "absent")
        counts[tag, default: 0] += 1
        guard let r = radar, r.stage == .active || (traps && r.stage == .trap && r.kind == .m2d)
            else { return }
        guard let a = origin ?? RadarProbe.latest else { preconditionFailure("Missing native origin") }
        precondition(a.isLiveRange && r.rangeKey == a.rangeKey && r.kind == a.kind &&
                     a.originTime < cut && a.stage == r.stage && a.isLong == r.isLong)
        let id = [arm, symbol, r.rangeKey, r.kind.rawValue, String(Int(a.originTime))].joined(separator: "/")
        guard seen.insert(id).inserted else { return }
        var row: [String: Any] = [
            "arm": arm, "symbol": symbol, "event": id, "model": r.kind.rawValue,
            "side": a.isLong ? 1 : -1, "t": Int(cut) * 1000, "close": close,
            "origin": Int(a.originTime) * 1000, "recovery": a.isRecovery,
        ]
        if let msb = a.msbConfirmedTime {
            precondition(msb <= cut)
            row["msb"] = Int(msb) * 1000
        }
        if let score = r.qualityScore { row["score"] = score.score }
        if compare {
            row["swept"] = r.factorTags.contains(a.isLong ? "-1.618" : "+1.618")
        }
        if let head {
            precondition(head.rangeKey == r.rangeKey)
            row["rank"] = rank
            row["winner"] = head.kind.rawValue
            row["winner_stage"] = head.stage.rawValue
            row["winner_plan"] = head.tradePlan != nil
        }
        if let p = r.tradePlan {
            precondition(p.kind == a.kind && p.isLong == a.isLong && p.entryTime <= cut)
            row["plan_time"] = Int(p.entryTime) * 1000
            row["reference"] = p.entryPrice
            row["stop"] = p.slPrice
            row["mid"] = p.tpMidPrice
            row["target"] = p.tpPrice
        }
        rows.append(row)
    }
}

func closed(_ values: [Candle], _ step: Double, _ cut: Double) -> [Candle] {
    let count = Int((cut - values.first!.time) / step)
    let prefix = Array(values.prefix(count))
    precondition(count == prefix.count && prefix.last!.time + step == floor(cut / step) * step)
    return prefix
}

let msg = try JSONDecoder().decode(Input.self, from: FileHandle.standardInput.readDataToEndOfFile())
let reference = msg.book["BTC-USDT-SWAP"]!
let compare = CommandLine.arguments.contains("--compare")
let traps = CommandLine.arguments.contains("--traps")
let depth = CommandLine.arguments.contains("--depth")
let quarters = CommandLine.arguments.contains("--quarters")
var observer = Observer()
var expanded = Observer()
var early = Observer()
func record(_ arm: String, _ symbol: String, _ cut: Double, _ price: Double,
            _ head: PlaybookV3LiveRadar?) {
    observer.capture(arm, symbol, cut, price, head)
    guard depth, let head else { return }
    expanded.capture(arm, symbol, cut, price, head, rank: 1, head: head)
    for (i, item) in RadarProbe.tail.enumerated() {
        expanded.capture(arm, symbol, cut, price, item.1, origin: item.0, rank: i+2, head: head)
    }
}
// Reuse the confirmed H1 range and tracker. Only the closed M15 input advances.
func advanceRetests(_ arm: String, _ symbol: String, _ cut: Double, _ bars: [Candle],
                    _ head: PlaybookV3LiveRadar?, _ evaluate: ([Candle], Double) -> PlaybookV3LiveRadar?) {
    guard quarters else { return }
    let pending = RadarProbe.ranked(head).filter {
        $0.1.stage == .msbConfirmed && $0.0.kind.rawValue.hasPrefix("M1-")
    }
    guard !pending.isEmpty else { return }
    for at in stride(from: cut + 900, through: min(msg.cut, cut + 2700), by: 900.0) {
        let q = closed(bars, 900, at)
        guard let live = evaluate(q, at) else { continue }
        for (i, pair) in RadarProbe.ranked(live).enumerated() {
            let (a, r) = pair
            guard r.stage == .active, r.tradePlan?.entryTime == at - 900,
                  let original = pending.first(where: { $0.0.id == a.id })?.0 else { continue }
            precondition(original.msbConfirmedTime == a.msbConfirmedTime && a.msbConfirmedTime! <= cut)
            precondition(original.originPrice == a.originPrice && original.deepRetestPrice == a.deepRetestPrice)
            precondition(original.isRecovery == a.isRecovery && r.tradePlan!.entryPrice == q.last!.close)
            early.capture(arm, symbol, at, q.last!.close, r, origin: a, rank: i+1, head: live)
        }
    }
}
var checks = 0
for sym in msg.book.keys.sorted() where sym != "BTC-USDT-SWAP" {
    let a = msg.book[sym]!
    let wk = V19WeekRange(weekKey: msg.week, startTime: msg.start, readyTime: msg.start + 86400,
                          expiresTime: msg.expires, high: a.high, low: a.low)
    for cut in stride(from: wk.readyTime + 3600, through: msg.cut, by: 3600.0) {
        let h = closed(a.h, 3600, cut)
        let q = closed(a.q, 900, cut)
        let btc = closed(reference.h, 3600, cut)
        let lines = SpikeCloudV19Engine.compute4HTrendlines(
            chartCandles: h, chartPeriod: .h1, nativeH4Candles: closed(a.f, 14400, cut), cutoffTime: cut)
        func v3(_ sub: [Candle], _ at: Double) -> PlaybookV3LiveRadar? {
            RadarProbe.reset()
            return PlaybookModelV3Engine.compute(
                symbol: sym, chartPeriod: .h1, evalCandles: h, evalPeriod: .h1, m15Candles: sub,
                weeks: [wk], trendlines: lines, btcH1Candles: btc, isLastEvalBarLive: false, cutoffTime: at).liveRadar
        }
        let monday = v3(q, cut)
        record("V3", sym, cut, h.last!.close, monday)
        advanceRetests("V3", sym, cut, a.q, monday, v3)
        let modes: [StructureConfirmationMode] = compare ? [.singleSide, .bothSides] : [.singleSide]
        for mode in modes {
            let boxes = StructureRangeEngine.compute(
                candles: h, period: .h1, cutoffTime: cut, useLastTest: true, confirmationMode: mode)
            func v4(_ ranges: [StructureRange], _ sub: [Candle], _ at: Double) -> PlaybookV3LiveRadar? {
                RadarProbe.reset()
                return PlaybookModelV4Engine.compute(
                    symbol: sym, period: .h1, candles: h, ranges: ranges, m15Candles: sub,
                    trendlines: lines, btcH1Candles: btc, cutoffTime: at, confirmationMode: mode,
                    rangePeriod: .h1).liveRadar
            }
            let arm = mode == .singleSide ? "V4.2" : "V4.2-both"
            let last = Array(boxes.suffix(1))
            let latest = v4(last, q, cut)
            record(arm, sym, cut, h.last!.close, latest)
            advanceRetests(arm, sym, cut, a.q, latest) { sub, at in v4(last, sub, at) }
            if boxes.count > 1 && Int(cut) % 86400 == 0 {
                precondition(latest == v4(boxes, q, cut), "An older box affected the live radar")
                checks += 1
            }
        }
    }
}
var result: [String: Any] = ["rows": observer.rows, "clocks": observer.counts, "history_checks": checks]
if depth { result["expanded"] = expanded.rows }
if quarters { result["early"] = early.rows }
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: result))

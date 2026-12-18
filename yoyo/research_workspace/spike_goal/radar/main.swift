// In-memory observation only. The native engine chooses the radar before the probe runs.
import Foundation

enum RadarProbe {
    static var latest: PlaybookV3Annotation?
    static var tail: [(PlaybookV3Annotation, PlaybookV3LiveRadar)] = []

    static func reset() {
        latest = nil
        tail.removeAll(keepingCapacity: true)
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
var observer = Observer()
var expanded = Observer()
func record(_ arm: String, _ symbol: String, _ cut: Double, _ price: Double,
            _ head: PlaybookV3LiveRadar?) {
    observer.capture(arm, symbol, cut, price, head)
    guard depth, let head else { return }
    expanded.capture(arm, symbol, cut, price, head, rank: 1, head: head)
    for (i, item) in RadarProbe.tail.enumerated() {
        expanded.capture(arm, symbol, cut, price, item.1, origin: item.0, rank: i+2, head: head)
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
        RadarProbe.reset()
        let v3 = PlaybookModelV3Engine.compute(
            symbol: sym, chartPeriod: .h1, evalCandles: h, evalPeriod: .h1, m15Candles: q,
            weeks: [wk], trendlines: lines, btcH1Candles: btc, isLastEvalBarLive: false, cutoffTime: cut)
        record("V3", sym, cut, h.last!.close, v3.liveRadar)
        let modes: [StructureConfirmationMode] = compare ? [.singleSide, .bothSides] : [.singleSide]
        for mode in modes {
            let boxes = StructureRangeEngine.compute(
                candles: h, period: .h1, cutoffTime: cut, useLastTest: true, confirmationMode: mode)
            func v4(_ ranges: [StructureRange]) -> PlaybookV3LiveRadar? {
                RadarProbe.reset()
                return PlaybookModelV4Engine.compute(
                    symbol: sym, period: .h1, candles: h, ranges: ranges, m15Candles: q,
                    trendlines: lines, btcH1Candles: btc, cutoffTime: cut, confirmationMode: mode,
                    rangePeriod: .h1).liveRadar
            }
            let latest = v4(Array(boxes.suffix(1)))
            record(mode == .singleSide ? "V4.2" : "V4.2-both", sym, cut, h.last!.close, latest)
            if boxes.count > 1 && Int(cut) % 86400 == 0 {
                precondition(latest == v4(boxes), "An older box affected the live radar")
                checks += 1
            }
        }
    }
}
var result: [String: Any] = ["rows": observer.rows, "clocks": observer.counts, "history_checks": checks]
if depth { result["expanded"] = expanded.rows }
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: result))

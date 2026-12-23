// Read labels from the stock V3 chart at the archived decision and at expiration.
import Foundation

struct Packet: Decodable {
    let symbol, week: String
    let start, end, high, low: Double
    let bars: [[Double]]
    let observations: [[Int]]
}

while let line = readLine() {
    let p = try JSONDecoder().decode(Packet.self, from: Data(line.utf8))
    let week = V19WeekRange(weekKey: p.week, startTime: p.start, readyTime: p.start + 86400,
                            expiresTime: p.end, high: p.high, low: p.low)
    let bars = p.bars.map { Candle(time: $0[0], open: $0[1], high: $0[2], low: $0[3], close: $0[4]) }
    func active(_ cut: Double) -> [PlaybookV3Annotation] {
        let snap = PlaybookModelV3Engine.compute(
            symbol: p.symbol, chartPeriod: .m15, evalCandles: bars, evalPeriod: .m15,
            m15Candles: bars, weeks: [week], isLastEvalBarLive: false, cutoffTime: cut)
        return snap.annotations.filter { $0.kind == .m1a && $0.entryPrice != nil }
    }
    func row(_ a: PlaybookV3Annotation) -> [String:Any] {
        var d: [String:Any] = [
            "sweep_ms": Int(a.originTime * 1000), "sweep_low": a.originPrice,
            "msb": a.msbPrice!, "confirm_ms": Int(a.msbConfirmedTime! * 1000),
            "retest_ms": Int(a.retestExtremeTime! * 1000), "retest_low": a.retestExtremePrice!,
            "signal_ms": Int(a.entryTime! * 1000) + 900000, "signal_price": a.entryPrice!,
            "zone_high": a.zoneHigh!, "score": a.qualityScore?.score ?? -1
        ]
        if let t = a.targetTime, let value = a.targetPrice {
            d["peak_ms"] = Int(t * 1000)
            d["peak"] = value
        }
        return d
    }
    let final = active(p.end)
    var result = [[[String:Any]]]()
    for pair in p.observations {
        let first = active(Double(pair[1])/1000)
        let found = [first, final].compactMap { list in
            list.first { Int($0.originTime * 1000) == pair[0] }.map(row)
        }
        result.append(found)
    }
    let data = try JSONSerialization.data(withJSONObject: result)
    FileHandle.standardOutput.write(data + Data([10]))
}

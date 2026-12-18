// Read aligned, closed OKX 15m and 1h bars. Only the linked Mac engine decides signals.
import Foundation
@testable import SpikeDesktop

let symbol = CommandLine.arguments[1] + "-USDT-SWAP"
let start = Double(CommandLine.arguments[2])!
let settings = PlaybookV3Settings.default
precondition(settings.deepRetestRatio == 0.30 && settings.retestWindowHours == 36 &&
             settings.minDisplayScore == 0 && settings.enabledModelList.count == 10)
let data = FileHandle.standardInput.readDataToEndOfFile()
let n = data.count / (5 * 6 * 8)
precondition(n > 0 && data.count == n * 5 * 6 * 8)
func candles(_ indices: Range<Int>) -> [Candle] {
    data.withUnsafeBytes { raw in
        indices.map { i in
            func field(_ j: Int) -> Double {
                raw.loadUnaligned(fromByteOffset: (i * 6 + j) * 8, as: Double.self)
            }
            return Candle(time: field(0), open: field(1), high: field(2), low: field(3),
                          close: field(4), volume: field(5))
        }
    }
}
let q = candles(0..<(4 * n)), h = candles((4 * n)..<(5 * n))
let base = q[0].time, end = base + 3600 * Double(n)
let boxes = StructureRangeEngine.compute(candles: h, period: .h1, cutoffTime: end,
                                         useLastTest: true, confirmationMode: .singleSide)
func index(_ time: Double) -> Int { Int((time - base) / 900) }
func emit(_ row: [String: Any]) throws {
    print(String(decoding: try JSONSerialization.data(withJSONObject: row, options: .sortedKeys), as: UTF8.self))
}

// A weekly M1 can only confirm above its swept boundary and below the weekly mid.
// Query prefixes, since only three recent confirmed waves survive in a terminal snapshot.
func match(_ a: PlaybookV3Annotation, _ row: inout [String: Any]) {
    let w = SpikeCloudV19Engine.nyMondayBounds(for: a.originTime)
    row["week_end"] = w.expires
    guard a.originTime >= w.ready, w.start >= base else { row["eligibility"] = "monday"; return }
    let mon = h[(index(w.start) / 4)..<(index(w.ready) / 4)]
    let week = V19WeekRange(weekKey: w.key, startTime: w.start, readyTime: w.ready,
                            expiresTime: w.expires, high: mon.map(\.high).max()!, low: mon.map(\.low).min()!)
    row["mon_low"] = week.low
    row["mon_high"] = week.high
    guard a.originPrice < week.low else { row["eligibility"] = "above_mon_low"; return }
    row["eligibility"] = "pierced"
    let bound = a.originPrice < week.lower1618 && week.lower1618 > 0 ? week.lower1618 : week.low
    row["v3_bound"] = bound
    let from = max(0, index(w.start) - 450)
    let limit = min(q.count, index(w.expires))
    for i in (index(a.originTime) + 1)..<limit {
        if q[i].close <= bound || q[i].close >= (week.high + week.low) / 2 { continue }
        let now = q[i].time + 900
        let snap = PlaybookModelV3Engine.compute(
            symbol: symbol, chartPeriod: .m15, evalCandles: Array(q[from...i]), evalPeriod: .m15,
            weeks: [week], settings: settings, isLastEvalBarLive: false, cutoffTime: now)
        if let v = snap.annotations.first(where: {
            $0.isLong && ($0.kind == .m1a || $0.kind == .m1c) && $0.originTime == a.originTime &&
            ($0.stage == .msbConfirmed || $0.stage == .active)
        }) {
            precondition(v.originPrice == a.originPrice && v.msbConfirmedTime == now)
            row["t3"] = now
            row["kind3"] = v.kind.rawValue
            row["msb3"] = v.msbPrice
            return
        }
    }
}

// Prefilter only necessary recovery conditions. A replacement or a recovery expiry
// still permits the immediately preceding candle to finish. Never send future bars.
var brokenCount = 0
for (k, box) in boxes.enumerated() {
    guard let broken = box.invalidatedAt, broken < end, box.lower > 0 else { continue }
    let next = k + 1 < boxes.count ? boxes[k + 1].readyTime : end
    let b = index(broken)
    guard next > max(broken, start), q[b - 5].close < box.low, q[b - 1].close < box.low else { continue }
    if broken >= start { brokenCount += 1 }
    let from = max(0, index(min(box.highTime, box.lowTime)) - 450)
    var swept = false, outside = false
    var row: [String: Any] = ["ready": box.readyTime, "broken": broken, "low": box.low, "high": box.high]
    for i in (b - 1)..<index(next) {
        let bar = q[i], now = bar.time + 900
        let hourly = (i + 1) % 4 == 0
        if !swept {
            if bar.low < box.lower { swept = true }
            else if bar.close >= box.low { break }
        }
        let expired = bar.close >= (box.low + box.high) / 2 || (hourly && outside && bar.close < box.lower)
        if hourly { outside = bar.close < box.lower }
        if i >= b && swept && (row["first"] == nil || bar.close > box.low) {
            let snap = PlaybookModelV4Engine.compute(
                symbol: symbol, period: .m15, candles: Array(q[from...i]), ranges: [box],
                settings: settings, cutoffTime: now, confirmationMode: .singleSide, rangePeriod: .h1)
            if let a = snap.annotations.first(where: { $0.isRecovery && $0.isLong && $0.kind == .m1c }) {
                if row["first"] == nil { row["first"] = now }
                if let msb = a.msbConfirmedTime {
                    if row["msb4_time"] == nil {
                        precondition(msb == now)
                        row["msb4_time"] = now
                        row["msb4"] = a.msbPrice
                        row["origin"] = a.originTime
                        row["extreme"] = a.originPrice
                        row["msb4_stage"] = String(describing: a.stage)
                    }
                    if a.stage == .active {
                        precondition(a.entryTime! + 900 == now && a.entryPrice == bar.close)
                        row["t4"] = now
                        match(a, &row)
                        break
                    }
                    if a.stage == .invalidated { break }
                }
            }
        }
        if expired { break }
    }
    if let first = row["first"] as? Double, first > start { try emit(row) }
}
try emit(["boxes": boxes.filter { $0.readyTime > start }.count, "breaks": brokenCount])

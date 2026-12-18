// Recover the actual winning seed with the native selector, without editing the chart.
import Foundation
@testable import SpikeDesktop

let input = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([[Double]].self, from: input)
let bars = rows.map { Candle(time: $0[0], open: $0[1], high: $0[2], low: $0[3], close: $0[4], volume: $0[5]) }
let end = bars.last!.time + 3600
let seeds = StructureRangeEngine.candidates(candles: bars, period: .h1, cutoffTime: end, useLastTest: true)
let ranges = StructureRangeEngine.compute(candles: bars, period: .h1, cutoffTime: end,
                                          useLastTest: true, confirmationMode: .singleSide)
func index(_ t: Double) -> Int { Int((t - bars[0].time) / 3600) }

// The temporary trace records pending[j].seed just before the native append.
// Reject any discrepancy with the uninstrumented library, including invalidation.
var winners: [StructureRange] = []
let traced = StructureRangeEngine.traced(&winners, seeds: seeds, candles: bars, period: .h1,
                                          cutoffTime: end, confirmationMode: .singleSide)
precondition(traced == ranges && winners.count == ranges.count)
for (i, range) in ranges.enumerated() {
    let seed = winners[i]
    let k = index(range.readyTime)
    var frozen = range
    frozen.invalidatedAt = nil
    if i % 50 == 0 || i == ranges.count - 1 {
        for n in [k - 1, k] {
            let prefix = StructureRangeEngine.compute(candles: Array(bars.prefix(n)), period: .h1,
                cutoffTime: bars[n - 1].time + 3600, useLastTest: true, confirmationMode: .singleSide)
            precondition(n == k ? prefix.last == frozen : prefix.count == i)
            if n == k {
                let known = Array(bars.prefix(n))
                var origins: [StructureRange] = []
                let candidates = StructureRangeEngine.candidates(candles: known, period: .h1,
                    cutoffTime: range.readyTime, useLastTest: true)
                let observed = StructureRangeEngine.traced(&origins, seeds: candidates, candles: known,
                    period: .h1, cutoffTime: range.readyTime, confirmationMode: .singleSide)
                precondition(observed == prefix && origins.last == seed)
            }
        }
    }
    let record: [String: Double] = [
        "ready": range.readyTime, "seed_ready": seed.readyTime,
        "seed_lo": seed.low, "seed_hi": seed.high, "lo": range.low, "hi": range.high,
        "retest": range.highRetestTime ?? range.lowRetestTime!,
        "lo_time": range.lowTime, "hi_time": range.highTime
    ]
    print(String(decoding: try JSONSerialization.data(withJSONObject: record, options: .sortedKeys), as: UTF8.self))
}

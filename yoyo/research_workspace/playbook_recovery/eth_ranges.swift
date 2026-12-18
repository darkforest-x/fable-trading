// Emit native one-sided hourly range anchors. Model annotations are not a filter.
import Foundation
@testable import SpikeDesktop

let input = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([[Double]].self, from: input)
let candles = rows.map {
    Candle(time: $0[0], open: $0[1], high: $0[2], low: $0[3], close: $0[4], volume: $0[5])
}
func ranges(_ count: Int) -> [StructureRange] {
    StructureRangeEngine.compute(
        candles: Array(candles.prefix(count)), period: .h1,
        cutoffTime: candles[count - 1].time + 3600, useLastTest: true, confirmationMode: .singleSide)
}
let boxes = ranges(candles.count)
// Verify ready times on closed prefixes across the history and on the latest anchor.
for i in boxes.indices where i % 50 == 0 || i == boxes.count - 1 {
    let box = boxes[i]
    let k = Int((box.readyTime - candles[0].time) / 3600)
    precondition(ranges(k - 1).count == i)
    var justReady = box
    justReady.invalidatedAt = nil
    precondition(ranges(k).last == justReady)
}
for b in boxes {
    let item: [String: Double] = [
        "ready": b.readyTime, "invalidated": b.invalidatedAt ?? 0,
        "high": b.high, "low": b.low, "upper": b.upper, "lower": b.lower, "mid": b.midpoint,
    ]
    print(String(decoding: try JSONSerialization.data(withJSONObject: item), as: UTF8.self))
}

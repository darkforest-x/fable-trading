// Feed identical native closed candles to both V4.2 selectors.
import Foundation
@testable import SpikeDesktop

let period: CandlePeriod = CommandLine.arguments[1] == "1D" ? .d1 : .h1
let data = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([[Double]].self, from: data)
let candles = rows.map {
    Candle(time: $0[0], open: $0[1], high: $0[2], low: $0[3], close: $0[4], volume: $0[5])
}
var output: [String: [[String: Double]]] = [:]
for mode in [StructureConfirmationMode.singleSide, .bothSides] {
    func select(_ n: Int) -> [StructureRange] {
        StructureRangeEngine.compute(candles: Array(candles.prefix(n)), period: period,
            cutoffTime: candles[n-1].time + period.seconds, useLastTest: true, confirmationMode: mode)
    }
    let boxes = select(candles.count)
    for i in boxes.indices where period == .d1 || i % 100 == 0 || i == boxes.count - 1 {
        var b = boxes[i]
        let n = Int((b.readyTime - candles[0].time) / period.seconds)
        b.invalidatedAt = nil
        precondition(select(n - 1).count == i && select(n).last == b)
    }
    output[mode == .singleSide ? "single" : "both"] = boxes.map { b in
        ["ready": b.readyTime, "end": b.invalidatedAt ?? 0, "high": b.high, "low": b.low,
         "line": b.lower, "mid": b.midpoint, "high_time": b.highTime, "low_time": b.lowTime,
         "high_test": b.highRetestTime ?? 0, "low_test": b.lowRetestTime ?? 0]
    }
}
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: output, options: .sortedKeys))

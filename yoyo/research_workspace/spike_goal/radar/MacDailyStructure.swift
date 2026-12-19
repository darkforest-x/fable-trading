// Recreate the unpinned daily chart at each UTC close without the next quote.
struct DailyInput: Decodable {
    let symbol: String
    let days, four, btc: [Candle]
    let first, end: Double
}
let msg = try JSONDecoder().decode(DailyInput.self, from: FileHandle.standardInput.readDataToEndOfFile())
let compare = true
let traps = false
let step = CandlePeriod.d1.seconds
let settings = StructureRangeSettings.default
precondition(step == 86400 && settings.rangePeriod(for: .d1) == .d1 && settings.useLastTest)
precondition(!PlaybookV3RangeScope.structure.usesQuarterHourRetests(.d1))
var observer = Observer()
var trace = [[String: Any]]()
var clocks = 0
for cut in stride(from: msg.first, through: msg.end, by: step) {
    let bars = closed(msg.days, step, cut)
    let four = closed(msg.four, 14400, cut)
    let btc = closed(msg.btc, 3600, cut)
    let lines = SpikeCloudV19Engine.compute4HTrendlines(
        chartCandles: bars, chartPeriod: .d1, nativeH4Candles: four, cutoffTime: cut)
    for mode in [StructureConfirmationMode.singleSide, .bothSides] {
        clocks += 1
        let arm = mode == .singleSide ? "V4.2" : "V4.2-both"
        let boxes = StructureRangeEngine.compute(candles: bars, period: .d1, cutoffTime: cut,
                                                  useLastTest: settings.useLastTest, confirmationMode: mode)
        RadarProbe.reset()
        let snap = PlaybookModelV4Engine.compute(
            symbol: msg.symbol, period: .d1, candles: bars, ranges: boxes, trendlines: lines,
            btcH1Candles: btc, cutoffTime: cut, confirmationMode: mode, rangePeriod: .d1)
        if msg.symbol == "PEPE-USDT-SWAP", let box = boxes.last {
            precondition(box.readyTime <= cut && (box.invalidatedAt ?? 0) <= cut)
            var point: [String: Any] = [
                "arm": arm, "t": Int(cut)*1000, "ready": Int(box.readyTime)*1000,
                "high": box.high, "low": box.low, "lower": box.lower, "mid": box.midpoint,
                "bar_low": bars.last!.low, "bar_close": bars.last!.close,
                "broken": Int(box.invalidatedAt ?? 0)*1000]
            if let head = snap.liveRadar {
                point["kind"] = head.kind.rawValue
                point["stage"] = head.stage.rawValue
            }
            trace.append(point)
        }
        guard let head = snap.liveRadar, RadarProbe.latest != nil else { continue }
        for (idx, pair) in RadarProbe.ranked(head).enumerated() {
            observer.capture(arm, msg.symbol, cut, bars.last!.close, pair.1,
                             origin: pair.0, rank: idx + 1, head: head)
        }
    }
}
let data: [String: Any] = ["rows":observer.rows, "trace":trace, "clocks":clocks]
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: data))

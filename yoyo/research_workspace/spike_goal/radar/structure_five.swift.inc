// Standalone V4.2 5m preset only. The q array carries closed 5m bars here.
let msg = try JSONDecoder().decode(Input.self, from: FileHandle.standardInput.readDataToEndOfFile())
let reference = msg.book["BTC-USDT-SWAP"]!
let compare = true
let traps = true
let exhaustive = CommandLine.arguments.contains("--exhaustive")
let isMonday = CommandLine.arguments.contains("--monday")
let step = CandlePeriod.m5.seconds
let left = msg.start + (isMonday ? 0 : 86400)
precondition(step == 300 && StructureRangeSettings.default.rangePeriod(for: .m5) == .h1)
precondition(!PlaybookV3RangeScope.structure.usesQuarterHourRetests(.m5))
var observer = Observer()
var decisions = 0
var evaluated = 0
for sym in msg.book.keys.sorted() {
    let a = msg.book[sym]!
    var hour = -1.0
    var single = [StructureRange]()
    var both = [StructureRange]()
    for at in stride(from: left + step, through: msg.cut, by: step) {
        decisions += 1
        let via = floor(at / 3600) * 3600
        if hour != via || exhaustive {
            let h = closed(a.h, 3600, via)
            single = StructureRangeEngine.compute(candles: h, period: .h1, cutoffTime: via,
                                                   useLastTest: true, confirmationMode: .singleSide)
            both = StructureRangeEngine.compute(candles: h, period: .h1, cutoffTime: via,
                                                 useLastTest: true, confirmationMode: .bothSides)
            hour = via
        }
        if !exhaustive && single.isEmpty && both.isEmpty { continue }
        let bars = closed(a.q, step, at)
        let btc = closed(reference.h, 3600, at)
        let lines = SpikeCloudV19Engine.compute4HTrendlines(
            chartCandles: bars, chartPeriod: .m5, nativeH4Candles: closed(a.f, 14400, at), cutoffTime: at)
        for mode in [StructureConfirmationMode.singleSide, .bothSides] {
            let boxes = mode == .singleSide ? single : both
            if !exhaustive && boxes.isEmpty { continue }
            evaluated += 1
            RadarProbe.reset()
            let snap = PlaybookModelV4Engine.compute(
                symbol: sym, period: .m5, candles: bars, ranges: Array(boxes.suffix(1)),
                trendlines: lines, btcH1Candles: btc, cutoffTime: at,
                confirmationMode: mode, rangePeriod: .h1)
            guard let head = snap.liveRadar else { continue }
            let arm = mode == .singleSide ? "V4.2" : "V4.2-both"
            for (k,pair) in RadarProbe.ranked(head).enumerated() {
                observer.capture(arm, sym, at, bars.last!.close, pair.1, origin: pair.0, rank: k+1, head: head)
            }
        }
    }
}
let result: [String:Any] = ["rows":observer.rows, "decisions":decisions, "evaluated":evaluated]
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: result))

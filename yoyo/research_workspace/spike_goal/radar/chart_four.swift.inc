// Standalone 4H chart with the desk's original New York calendar.
let msg = try JSONDecoder().decode(Input.self, from: FileHandle.standardInput.readDataToEndOfFile())
let reference = msg.book["BTC-USDT-SWAP"]!
let compare = true
let traps = true
let isMonday = CommandLine.arguments.contains("--monday")
let step = CandlePeriod.h4.seconds
let left = msg.start + (isMonday ? 0 : 86400)
let first = (floor(left/step) + 1) * step
precondition(step == 14400 && StructureRangeSettings.default.rangePeriod(for: .h4) == .h4)
precondition(PlaybookV3RangeScope.structure.usesQuarterHourRetests(.h4))
var observer = Observer()
var decisions = 0

func collect(_ arm: String, _ symbol: String, _ at: Double, _ price: Double,
             _ head: PlaybookV3LiveRadar?) {
    guard let head else { return }
    for (k,pair) in RadarProbe.ranked(head).enumerated() {
        observer.capture(arm, symbol, at, price, pair.1, origin: pair.0, rank: k+1, head: head)
    }
}

for sym in msg.book.keys.sorted() {
    let a = msg.book[sym]!
    precondition((a.high == nil && a.low == nil) == isMonday)
    for at in stride(from: first, through: msg.cut, by: step) {
        decisions += 1
        let h4 = closed(a.f, step, at)
        let q = closed(a.q, 900, at)
        let btc = closed(reference.h, 3600, at)
        let price = h4.last!.close
        precondition(price == q.last!.close && h4.last!.time + step == at)
        let lines = SpikeCloudV19Engine.compute4HTrendlines(
            chartCandles: h4, chartPeriod: .h4, nativeH4Candles: h4, cutoffTime: at)
        if !isMonday {
            let wk = V19WeekRange(weekKey: msg.week, startTime: msg.start, readyTime: msg.start+86400,
                                  expiresTime: msg.expires, high: a.high!, low: a.low!)
            RadarProbe.reset()
            let snapshot = PlaybookModelV3Engine.compute(
                symbol: sym, chartPeriod: .h4, evalCandles: h4, evalPeriod: .h4, m15Candles: q,
                weeks: [wk], trendlines: lines, btcH1Candles: btc, isLastEvalBarLive: false, cutoffTime: at)
            collect("V3", sym, at, price, snapshot.liveRadar)
        }
        for mode in [StructureConfirmationMode.singleSide, .bothSides] {
            let ranges = StructureRangeEngine.compute(candles: h4, period: .h4, cutoffTime: at,
                                                       useLastTest: true, confirmationMode: mode)
            RadarProbe.reset()
            let snapshot = PlaybookModelV4Engine.compute(
                symbol: sym, period: .h4, candles: h4, ranges: ranges, m15Candles: q,
                trendlines: lines, btcH1Candles: btc, cutoffTime: at,
                confirmationMode: mode, rangePeriod: .h4)
            collect(mode == .singleSide ? "V4.2" : "V4.2-both", sym, at, price, snapshot.liveRadar)
        }
    }
}
let result: [String:Any] = ["rows":observer.rows, "decisions":decisions, "evaluated":(isMonday ? 2 : 3)*decisions]
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: result))

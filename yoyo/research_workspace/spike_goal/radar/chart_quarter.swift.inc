// The standalone Mac 15m chart, with the existing weekly and fixed-hourly ranges.
let msg = try JSONDecoder().decode(Input.self, from: FileHandle.standardInput.readDataToEndOfFile())
let reference = msg.book["BTC-USDT-SWAP"]!
let compare = true
let traps = true
let exhaustive = CommandLine.arguments.contains("--exhaustive")
precondition(StructureRangeSettings.default.rangePeriod(for: .m15) == .h1)
var observer = Observer()
var decisions = 0
var steps = [[String: Any]]()

func collect(_ arm: String, _ symbol: String, _ at: Double, _ price: Double,
             _ head: PlaybookV3LiveRadar?) {
    guard let head else {
        observer.capture(arm,symbol,at,price,nil)
        return
    }
    for (k,pair) in RadarProbe.ranked(head).enumerated() {
        let (a,r) = pair
        observer.capture(arm,symbol,at,price,r,origin:a,rank:k+1,head:head)
    }
}

for sym in msg.book.keys.sorted() where sym != "BTC-USDT-SWAP" {
    let a = msg.book[sym]!
    let wk = V19WeekRange(weekKey: msg.week, startTime: msg.start, readyTime: msg.start + 86400,
                          expiresTime: msg.expires, high: a.high, low: a.low)
    var hour = -1.0
    var single = [StructureRange]()
    var both = [StructureRange]()
    for at in stride(from: wk.readyTime + 900, through: msg.cut, by: 900.0) {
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
        let q = closed(a.q, 900, at)
        let price = q.last!.close
        let btc = closed(reference.h, 3600, at)
        let lines = SpikeCloudV19Engine.compute4HTrendlines(
            chartCandles: q, chartPeriod: .m15, nativeH4Candles: closed(a.f, 14400, at), cutoffTime: at)
        RadarProbe.reset()
        let monday = PlaybookModelV3Engine.compute(
            symbol: sym, chartPeriod: .m15, evalCandles: q, evalPeriod: .m15, m15Candles: q,
            weeks: [wk], trendlines: lines, btcH1Candles: btc, isLastEvalBarLive: false, cutoffTime: at)
        collect("V3",sym,at,price,monday.liveRadar)
        for mode in [StructureConfirmationMode.singleSide, .bothSides] {
            let boxes = mode == .singleSide ? single : both
            RadarProbe.reset()
            let snap = PlaybookModelV4Engine.compute(
                symbol: sym, period: .m15, candles: q, ranges: Array(boxes.suffix(1)),
                trendlines: lines, btcH1Candles: btc, cutoffTime: at,
                confirmationMode: mode, rangePeriod: .h1)
            let arm = mode == .singleSide ? "V4.2" : "V4.2-both"
            collect(arm,sym,at,price,snap.liveRadar)
        }
    }
}
let result: [String:Any] = ["rows":observer.rows,"clocks":observer.counts,"steps":steps,
                           "decisions":decisions,"evaluated":3*decisions]
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: result))

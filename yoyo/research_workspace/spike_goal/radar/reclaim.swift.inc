// Reuse the desk's closed H1 box and unmodified chart-native M15 recovery evaluator.
let msg = try JSONDecoder().decode(Input.self, from: FileHandle.standardInput.readDataToEndOfFile())
let reference = msg.book["BTC-USDT-SWAP"]!
let compare = true
let traps = false
let exhaustive = CommandLine.arguments.contains("--exhaustive")
var observer = Observer()
var decisions = 0
var evaluated = 0
var steps = [[String: Any]]()
for sym in msg.book.keys.sorted() where sym != "BTC-USDT-SWAP" {
    let a = msg.book[sym]!
    var hour = -1.0
    var box: StructureRange?
    for at in stride(from: msg.start + 86400 + 900, through: msg.cut, by: 900.0) {
        decisions += 1
        let via = floor(at / 3600) * 3600
        if hour != via {
            let h = closed(a.h, 3600, via)
            box = StructureRangeEngine.compute(candles: h, period: .h1, cutoffTime: via,
                                                useLastTest: true, confirmationMode: .singleSide).last
            hour = via
        }
        guard let box else { continue }
        precondition(box.readyTime <= via)
        // A live recovery can only exist strictly after a closed structural break.
        if !exhaustive && (box.invalidatedAt ?? .infinity) >= at { continue }
        let quarter = closed(a.q, 900, at)
        let price = quarter.last!.close
        let btc = closed(reference.h, 3600, at)
        let lines = SpikeCloudV19Engine.compute4HTrendlines(
            chartCandles: quarter, chartPeriod: .m15, nativeH4Candles: closed(a.f, 14400, at), cutoffTime: at)
        RadarProbe.reset()
        let snapshot = PlaybookModelV4Engine.compute(
            symbol: sym, period: .m15, candles: quarter, ranges: [box],
            trendlines: lines, btcH1Candles: btc, cutoffTime: at,
            confirmationMode: .singleSide, rangePeriod: .h1)
        evaluated += 1
        guard let head = snapshot.liveRadar else { continue }
        for (k,pair) in RadarProbe.ranked(head).enumerated() {
            let (a,r) = pair
            guard a.isRecovery && a.kind == .m1c else { continue }
            precondition(a.isLong && box.invalidatedAt! < at)
            if sym == "ETH-USDT-SWAP" && at >= 1797436800 && at <= 1797487200 {
                steps.append(["t":Int(at)*1000, "stage":r.stage.rawValue, "plan":r.tradePlan != nil,
                              "close":price, "origin":Int(a.originTime)*1000, "mid":box.midpoint])
            }
            let prior = observer.rows.count
            observer.capture("reclaim",sym,at,price,r,origin:a,rank:k+1,head:head)
            if observer.rows.count > prior {
                observer.rows[prior]["ready"] = Int(box.readyTime)*1000
                observer.rows[prior]["broken"] = Int(box.invalidatedAt!)*1000
                observer.rows[prior]["low"] = box.low
                observer.rows[prior]["high"] = box.high
                observer.rows[prior]["line"] = box.lower
                observer.rows[prior]["extreme"] = a.originPrice
            }
        }
    }
}
let result: [String:Any] = ["rows":observer.rows,"clocks":observer.counts,"steps":steps,
                           "decisions":decisions,"evaluated":evaluated]
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: result))

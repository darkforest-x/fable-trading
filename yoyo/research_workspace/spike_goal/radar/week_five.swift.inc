// Exercise the Mac's M15-backed path and its standalone M5 weekly calculation.
let msg = try JSONDecoder().decode(Input.self, from: FileHandle.standardInput.readDataToEndOfFile())
let reference = msg.book["BTC-USDT-SWAP"]!
let compare = true
let traps = true
let step = CandlePeriod.m5.seconds
precondition(step == 300 && PlaybookModelV3Engine.rangeScope(for: .m5) == .weeklyMonday)
var direct = Observer()
var auxiliary = Observer()
var decisions = 0
var quarters = 0
for sym in msg.book.keys.sorted() {
    let a = msg.book[sym]!
    let wk = V19WeekRange(weekKey: msg.week, startTime: msg.start, readyTime: msg.start + 86400,
                          expiresTime: msg.expires, high: a.high, low: a.low)
    let monday = a.bars.filter { $0.time >= wk.startTime && $0.time < wk.readyTime }
    precondition(monday.count == 288 && monday.map({$0.high}).max() == wk.high &&
                 monday.map({$0.low}).min() == wk.low)
    for at in stride(from: wk.readyTime + step, through: msg.cut, by: step) {
        let bars = closed(a.bars, step, at)
        let btc = closed(reference.h, 3600, at)
        let lines = SpikeCloudV19Engine.compute4HTrendlines(
            chartCandles: bars, chartPeriod: .m5, nativeH4Candles: closed(a.f, 14400, at), cutoffTime: at)
        func evaluate(_ stream: [Candle], _ period: CandlePeriod, _ observer: inout Observer) {
            RadarProbe.reset()
            let snap = PlaybookModelV3Engine.compute(
                symbol: sym, chartPeriod: .m5, evalCandles: stream, evalPeriod: period,
                m15Candles: period == .m15 ? stream : [], weeks: [wk], trendlines: lines,
                btcH1Candles: btc, isLastEvalBarLive: false, cutoffTime: at)
            guard let head = snap.liveRadar else { return }
            for (k,pair) in RadarProbe.ranked(head).enumerated() {
                observer.capture("V3",sym,at,stream.last!.close,pair.1,origin:pair.0,rank:k+1,head:head)
            }
        }
        if Int(at) % 900 == 0 {
            let q = closed(a.q, 900, at)
            precondition(q.last!.close == bars.last!.close)
            evaluate(q,.m15,&auxiliary)
            quarters += 1
        }
        evaluate(bars,.m5,&direct)
        decisions += 1
    }
}
let result: [String:Any] = ["rows":direct.rows,"reference":auxiliary.rows,
                           "decisions":decisions,"quarters":quarters]
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: result))

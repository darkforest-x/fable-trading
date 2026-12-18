// A peer votes only while a native M3 radar is visible on that closed M15 prefix.
let msg = try JSONDecoder().decode(Input.self, from: FileHandle.standardInput.readDataToEndOfFile())
let reference = msg.book["BTC-USDT-SWAP"]!
let compare = true
let traps = true
var observer = Observer()
var states = [String:String]()
for sym in msg.book.keys.sorted() {
    let a = msg.book[sym]!
    let wk = V19WeekRange(weekKey: msg.week, startTime: msg.start, readyTime: msg.start + 86400,
                          expiresTime: msg.expires, high: a.high, low: a.low)
    var votes = ""
    for at in stride(from: wk.readyTime + 900, through: msg.cut, by: 900.0) {
        let q = closed(a.q, 900, at)
        let btc = closed(reference.h, 3600, at)
        let lines = SpikeCloudV19Engine.compute4HTrendlines(
            chartCandles: q, chartPeriod: .m15, nativeH4Candles: closed(a.f,14400,at), cutoffTime: at)
        RadarProbe.reset()
        let head = PlaybookModelV3Engine.compute(
            symbol: sym, chartPeriod: .m15, evalCandles: q, evalPeriod: .m15, m15Candles: q,
            weeks: [wk], trendlines: lines, btcH1Candles: btc, isLastEvalBarLive: false, cutoffTime: at).liveRadar
        var vote: Character = "."
        for (k,pair) in RadarProbe.ranked(head).enumerated() {
            let (annotation,radar) = pair
            observer.capture("V3",sym,at,q.last!.close,radar,origin:annotation,rank:k+1,head:head)
            if radar.stage == .active && (radar.kind == .m3a || radar.kind == .m3b) {
                precondition(vote == "." && radar.tradePlan == nil && annotation.isLiveRange)
                let up = radar.kind == .m3a
                precondition(up ? q.last!.close > a.high : q.last!.close < a.low)
                vote = up ? "+" : "-"
            }
        }
        votes.append(vote)
    }
    states[sym] = votes
}
let result: [String:Any] = ["states":states,"rows":observer.rows]
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: result))

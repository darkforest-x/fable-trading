// Standalone existing H12 preset. Only one completed monthly anchor can be live.
struct MonthlyInput: Decodable {
    struct Asset: Decodable {
        let bars, four: [Candle]
        let anchor: MonthFirstWeekRange
    }
    let book: [String: Asset]
    let btc: [Candle]
    let until: Double
}

let msg = try JSONDecoder().decode(MonthlyInput.self, from: FileHandle.standardInput.readDataToEndOfFile())
let compare = true
let traps = false
let step = CandlePeriod.h12.seconds
precondition(step == 43200 && PlaybookModelV3Engine.rangeScope(for: .h12) == .monthlyFirstWeek)
precondition(!PlaybookV3RangeScope.monthlyFirstWeek.usesQuarterHourRetests(.h12))
var observer = Observer()
var clocks = 0
for sym in msg.book.keys.sorted() {
    let a = msg.book[sym]!
    let first = (floor(a.anchor.readyMs / 1000 / step) + 1) * step
    precondition(a.anchor.isValid)
    for at in stride(from: first, through: msg.until, by: step) {
        let bars = closed(a.bars, step, at)
        let four = closed(a.four, 14400, at)
        let btc = closed(msg.btc, 3600, at)
        precondition(bars.last!.time + step == at && at >= a.anchor.readyMs / 1000)
        let lines = SpikeCloudV19Engine.compute4HTrendlines(
            chartCandles: bars, chartPeriod: .h12, nativeH4Candles: four, cutoffTime: at)
        RadarProbe.reset()
        let snap = PlaybookModelV3Engine.compute(
            symbol: sym, chartPeriod: .h12, evalCandles: bars, evalPeriod: .h12,
            weeks: [], monthRanges: [a.anchor], trendlines: lines, btcH1Candles: btc,
            isLastEvalBarLive: false, cutoffTime: at)
        clocks += 1
        guard let head = snap.liveRadar, RadarProbe.latest != nil else { continue }
        for (idx, pair) in RadarProbe.ranked(head).enumerated() where pair.1.kind == .m4a {
            precondition(pair.1.rangeKey == a.anchor.month && pair.1.rangeScope == .monthlyFirstWeek)
            observer.capture("V3", sym, at, bars.last!.close, pair.1, origin: pair.0, rank: idx + 1, head: head)
        }
    }
}
let data: [String: Any] = ["rows": observer.rows, "clocks": clocks]
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: data))

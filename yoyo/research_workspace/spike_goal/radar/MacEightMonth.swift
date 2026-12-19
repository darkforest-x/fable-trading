// Standalone existing H8 preset. Only one completed monthly anchor can be live.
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
let step = CandlePeriod.h8.seconds
precondition(step == 28800 && PlaybookModelV3Engine.rangeScope(for: .h8) == .monthlyFirstWeek)
precondition(!PlaybookV3RangeScope.monthlyFirstWeek.usesQuarterHourRetests(.h8))
var observer = Observer()
var clocks = 0
for sym in msg.book.keys.sorted() {
    let a = msg.book[sym]!
    let derived = CandleAggregator.aggregate(a.four, into: .h8)
    precondition(CandlePeriod.h8.fetchSource == .h4 && derived.count * 2 == a.four.count)
    precondition(a.bars.count == derived.count)
    for (j, bar) in derived.enumerated() {
        let x = a.four[2 * j], y = a.four[2 * j + 1]
        precondition(x.time == bar.time && y.time == x.time + 14400)
        precondition(bar.confirmed && a.bars[j] == bar)
    }
    let first = (floor(a.anchor.readyMs / 1000 / step) + 1) * step
    precondition(a.anchor.isValid)
    for at in stride(from: first, through: msg.until, by: step) {
        let bars = closed(derived, step, at)
        let four = closed(a.four, 14400, at)
        let btc = closed(msg.btc, 3600, at)
        precondition(bars.last!.time + step == at && at >= a.anchor.readyMs / 1000)
        let lines = SpikeCloudV19Engine.compute4HTrendlines(
            chartCandles: bars, chartPeriod: .h8, nativeH4Candles: four, cutoffTime: at)
        RadarProbe.reset()
        let snap = PlaybookModelV3Engine.compute(
            symbol: sym, chartPeriod: .h8, evalCandles: bars, evalPeriod: .h8,
            weeks: [], monthRanges: [a.anchor], trendlines: lines, btcH1Candles: btc,
            isLastEvalBarLive: false, cutoffTime: at)
        clocks += 1
        guard let head = snap.liveRadar, RadarProbe.latest != nil else { continue }
        for (idx, pair) in RadarProbe.ranked(head).enumerated() {
            precondition(pair.1.rangeKey == a.anchor.month && pair.1.rangeScope == .monthlyFirstWeek)
            observer.capture("V3", sym, at, bars.last!.close, pair.1, origin: pair.0, rank: idx + 1, head: head)
        }
    }
}
let data: [String: Any] = ["rows": observer.rows, "clocks": clocks]
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: data))

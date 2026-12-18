// Queue the two observable events of an immutable native structure.
// A confirmation never carries a later invalidation timestamp.
struct RangeChanges {
    let mode: StructureConfirmationMode
    var changes = [Double:StructureRange]()
    var current: StructureRange?
    init(_ values: [Candle], _ mode: StructureConfirmationMode) {
        self.mode = mode
        let ranges = StructureRangeEngine.compute(candles: values, period: period, cutoffTime: msg.cut,
                                                   useLastTest: true, confirmationMode: mode)
        for box in ranges {
            var ready = box
            ready.invalidatedAt = nil
            changes[box.readyTime] = ready
            if let end = box.invalidatedAt {
                precondition(end > box.readyTime && end <= msg.cut)
                changes[end] = box
            }
        }
    }

    mutating func advance(_ values: [Candle], _ at: Double, _ check: Bool) -> [StructureRange] {
        if let value = changes[at] { current = value }
        if check {
            let direct = StructureRangeEngine.compute(candles: values, period: period, cutoffTime: at,
                                                       useLastTest: true, confirmationMode: mode)
            precondition(current == direct.last)
        }
        guard let current else { return [] }
        precondition(current.readyTime <= at && (current.invalidatedAt ?? at) <= at)
        return [current]
    }
}

let msg = try JSONDecoder().decode(Input.self, from: FileHandle.standardInput.readDataToEndOfFile())
let reference = msg.book["BTC-USDT-SWAP"]!
let compare = true
let traps = true
let exhaustive = CommandLine.arguments.contains("--exhaustive")
let isMonday = CommandLine.arguments.contains("--monday")
let period = CandlePeriod.m5
let step = period.seconds
let left = msg.start + (isMonday ? 0 : 86400)
var settings = StructureRangeSettings.default
precondition(settings.rangePeriod(for: period) == .h1 && settings.useLastTest)
settings.fixedH1OnLowerPeriods = false
precondition(settings.rangePeriod(for: period) == period)
var observer = Observer()
var decisions = 0
var evaluated = 0
var checks = 0
for sym in msg.book.keys.sorted() {
    let a = msg.book[sym]!
    var single = RangeChanges(a.q,.singleSide)
    var both = RangeChanges(a.q,.bothSides)
    let warmup = a.q.first!.time + step
    for at in stride(from: warmup, through: left, by: step) {
        _ = single.advance([],at,false)
        _ = both.advance([],at,false)
    }
    for at in stride(from: left + step, through: msg.cut, by: step) {
        decisions += 1
        let bars = closed(a.q, step, at)
        let check = exhaustive || at == left + step || at == msg.cut
        let one = single.advance(bars,at,check)
        let two = both.advance(bars,at,check)
        if check { checks += 2 }
        if !exhaustive && one.isEmpty && two.isEmpty { continue }
        let btc = closed(reference.h, 3600, at)
        let lines = SpikeCloudV19Engine.compute4HTrendlines(
            chartCandles: bars, chartPeriod: period, nativeH4Candles: closed(a.f, 14400, at), cutoffTime: at)
        for mode in [StructureConfirmationMode.singleSide, .bothSides] {
            let boxes = mode == .singleSide ? one : two
            if !exhaustive && boxes.isEmpty { continue }
            evaluated += 1
            RadarProbe.reset()
            let snap = PlaybookModelV4Engine.compute(
                symbol: sym, period: period, candles: bars, ranges: boxes,
                trendlines: lines, btcH1Candles: btc, cutoffTime: at,
                confirmationMode: mode, rangePeriod: period)
            guard let head = snap.liveRadar else { continue }
            let arm = mode == .singleSide ? "V4.2" : "V4.2-both"
            for (k,pair) in RadarProbe.ranked(head).enumerated() {
                observer.capture(arm, sym, at, bars.last!.close, pair.1, origin: pair.0, rank: k+1, head: head)
            }
        }
    }
}
let result: [String:Any] = ["rows":observer.rows,"decisions":decisions,"evaluated":evaluated,"checks":checks]
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: result))

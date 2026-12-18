// Independent native prefix checks with 15m, 1H, BTC 1H and 4H candles, in that order.
import Foundation

@testable import SpikeDesktop

let symbol = CommandLine.arguments[1] + "-USDT-SWAP"
let settings = PlaybookV3Settings.default
precondition(
  settings.deepRetestRatio == 0.30 && settings.retestWindowHours == 36
    && settings.minDisplayScore == 0 && settings.enabledModelList.count == 10)
let data = FileHandle.standardInput.readDataToEndOfFile()
let n = data.count / (25 * 6 * 8) * 4
precondition(n > 0 && data.count == n * 25 / 4 * 6 * 8)
func candles(_ indices: Range<Int>) -> [Candle] {
  data.withUnsafeBytes { raw in
    indices.map { i in
      func field(_ j: Int) -> Double {
        raw.loadUnaligned(fromByteOffset: (i * 6 + j) * 8, as: Double.self)
      }
      return Candle(
        time: field(0), open: field(1), high: field(2), low: field(3),
        close: field(4), volume: field(5))
    }
  }
}
let q = candles(0..<(4 * n))
let h = candles((4 * n)..<(5 * n))
let btc = candles((5 * n)..<(6 * n))
let fourHours = candles((6 * n)..<(6 * n + n / 4))
let base = q[0].time
let records =
  try JSONSerialization.jsonObject(
    with: Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[2]))) as! [[String: Double]]
for event in records {
  let t4 = event["t4"]!
  let t3 = event["t3"]
  let o = event["origin"]!
  var times = Set([t4, t4 - 900])
  if let t = t3 {
    times.insert(t)
    times.insert(t - 900)
  }
  for t in times {
    let hours = Array(h.prefix(Int((t - base) / 3600)))
    let bars = Array(q.prefix(Int((t - base) / 900)).suffix(4000))
    let weeks = SpikeCloudV19Engine.buildWeeks(
      candles: Array(hours.suffix(900)), period: .h1, h4Candles: [], backendWeeks: [], cutoffTime: t
    )
    let fourPrefix = Array(fourHours.prefix(Int((t - base) / 14400)).suffix(1000))
    let lines = SpikeCloudV19Engine.compute4HTrendlines(
      chartCandles: fourPrefix, chartPeriod: .h4,
      nativeH4Candles: fourPrefix, cutoffTime: t)
    let bench = symbol == "BTC-USDT-SWAP" ? [] : Array(btc.prefix(hours.count).suffix(1100))
    let three = PlaybookModelV3Engine.compute(
      symbol: symbol, chartPeriod: .m15, evalCandles: bars, evalPeriod: .m15, m15Candles: bars,
      weeks: weeks, trendlines: lines, btcH1Candles: bench, settings: settings,
      isLastEvalBarLive: false, cutoffTime: t)
    let a = three.annotations.first(where: {
      $0.isLong && $0.originTime == o && ($0.kind == .m1c || $0.kind == .m1a)
    })
    let stage = a.map { String(describing: $0.stage) } ?? "-"
    if let msb = t3, t == msb {
      precondition(a?.msbConfirmedTime == msb && a?.originPrice == event["extreme"])
    }
    if t == t3.map({ $0 - 900 }) {
      precondition(a?.msbConfirmedTime == nil)
    }
    if t == t4 || t == t4 - 900 {
      let boxes = StructureRangeEngine.compute(
        candles: hours, period: .h1, cutoffTime: t, useLastTest: true, confirmationMode: .singleSide
      )
      let four = PlaybookModelV4Engine.compute(
        symbol: symbol, period: .m15, candles: bars, ranges: Array(boxes.suffix(5)),
        trendlines: lines, btcH1Candles: bench, settings: settings, cutoffTime: t,
        confirmationMode: .singleSide, rangePeriod: .h1)
      let b = four.annotations.first(where: {
        $0.isRecovery && $0.isLong && $0.originTime == o && $0.stage == .active
      })
      precondition((b != nil) == (t == t4))
      if t == t4 {
        precondition(b?.originPrice == event["extreme"] && b?.entryTime == t4 - 900)
        print(
          CommandLine.arguments[1], Int(t4), stage, a?.kind.rawValue ?? "-", a?.msbPrice ?? -1.0,
          a?.msbConfirmedTime ?? -1.0)
      }
    }
  }
}

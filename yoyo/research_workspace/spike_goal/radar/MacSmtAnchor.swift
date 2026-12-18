// Offline Mac M4-A review. The host injects the exact pinned native swing and SMT methods.
import Foundation

struct Candle: Decodable {
    let time, high, low, close: Double
}

struct MacSmtAnchor: Decodable {
    let symbol: String
    let step, signal: Double
    let bars, benchmark: [Candle]

    struct Evidence: Encodable {
        let higher: Int
        let score: Int
        let smt, shared: Bool
        let first, second: [Int]
    }

    func observe() -> Evidence {
        let btc = benchmark.filter { $0.time + 3600 <= signal }
        let byTime = Dictionary(uniqueKeysWithValues: btc.enumerated().map { ($0.element.time, $0.offset) })
        let closed = bars.filter { $0.time + step <= signal }
        precondition(closed.last!.time + step == signal)
        let swings = Native.precomputeCausalSwings22(bars: closed, periodSeconds: step).isSH
        let first = closed[0]
        let pivot = closed.indices.first { swings[$0] && closed[$0].high >= first.low * 1.018 }!
        let end = closed.count - 1
        precondition(pivot + 2 < end && closed[end].close > closed[pivot].high)
        let hl = closed[(pivot + 1)..<end].min { $0.low < $1.low }!
        let smt = symbol != "BTC-USDT-SWAP" && Native.hasBullishSMT(
            t1: first.time, t2: hl.time, btcBars: btc, btcIdxMap: byTime)
        let grade = Native.computeQualityScore(isTop20: Native.isTop20Major(symbol), hasPreSweepFVG: smt,
            has4HTrendline: false, swept1618: false, isDeepReject: false, isEdgeReject: true, retestDelaySec: nil)

        func anchors(_ time: Double) -> [Int] {
            guard symbol != "BTC-USDT-SWAP" else { return [] }
            let span = byTime[time] == nil ? 10800.0 : 7200.0
            let nearby = btc.filter { abs($0.time - time) <= span }
            let low = nearby.map(\.low).min()
            return nearby.filter { $0.low == low }.map { Int($0.time) }
        }

        let a = anchors(first.time), b = anchors(hl.time)
        return Evidence(higher: Int(hl.time), score: grade.score, smt: smt,
                        shared: smt && !Set(a).isDisjoint(with: b), first: a, second: b)
    }
}

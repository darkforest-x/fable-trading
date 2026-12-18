// Research only. No projected duration changes a real order or its expiry.
import Foundation

struct MacTravelTime: Decodable {
    let plan: MacGoalPace
    let origin: Int
    let anchor: Double

    var eligible: Bool {
        let p = plan
        let original = p.expiry - p.signal - p.delay
        let move = Double(p.side) * (p.close - anchor)
        let remaining = Double(p.side) * (p.target - p.close)
        guard origin < p.signal, anchor > 0, original > 0, remaining > 0 else { return false }
        guard move > 0 else { return p.eligible }
        let estimate = Double(p.signal - origin) * remaining / move
        guard estimate < Double(original) else { return p.eligible }
        let horizon = max(1, Int(estimate.rounded(.up)))
        return MacGoalPace(model: p.model, side: p.side, close: p.close,
            stop: p.stop, mid: p.mid, target: p.target, signal: p.signal,
            expiry: p.signal + p.delay + horizon, delay: p.delay, window: p.window,
            slots: p.slots, risk: p.risk, cap: p.cap, taker: p.taker, maker: p.maker,
            slip: p.slip).eligible
    }
}

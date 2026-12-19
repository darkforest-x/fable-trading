// Offline signal screen. The projected span only prices the opportunity
// cost of a slot. It never changes the native order's expiry or barriers.
import Foundation

struct MacVarianceTime: Decodable {
    let plan: MacGoalPace
    let closes: [Double]

    var estimate: Int {
        let p = plan
        let cap = p.expiry - p.signal - p.delay
        precondition(cap > 0 && p.delay == 300_000 && closes.count == 289)
        precondition(closes.last == p.close && min(p.stop, p.target) > 0)
        precondition(closes.allSatisfy { $0 > 0 && $0.isFinite })
        let squared = zip(closes, closes.dropFirst()).reduce(0.0) { total, pair in
            let move = log(pair.1 / pair.0)
            return total + move * move
        }
        guard squared > 0 else { return cap }
        let distance = abs(log(p.stop / p.close) * log(p.target / p.close))
        let bars = max(1.0, (distance * Double(closes.count - 1) / squared).rounded(.up))
        guard bars * Double(p.delay) < Double(cap) else { return cap }
        return Int(bars) * p.delay
    }

    var decision: [Int] {
        let p = plan
        let span = estimate
        let shorter = MacGoalPace(model: p.model, side: p.side, close: p.close, stop: p.stop,
            mid: p.mid, target: p.target, signal: p.signal, expiry: p.signal + p.delay + span,
            delay: p.delay, window: p.window, slots: p.slots, risk: p.risk, cap: p.cap,
            taker: p.taker, maker: p.maker, slip: p.slip)
        return [span, p.eligible ? 1 : 0, shorter.eligible ? 1 : 0]
    }
}

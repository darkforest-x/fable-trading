// Offline eligibility only. No execution quote or outcome is an input.
import Foundation

struct MacGoalPace: Decodable {
    let model: String
    let side: Int
    let close, stop, mid, target: Double
    let signal, expiry, delay, window, slots: Int
    let risk, cap, taker, maker, slip: Double

    var eligible: Bool {
        let direction = Double(side)
        let span = expiry - signal - delay
        let loss = direction * (close - stop)
        guard abs(side) == 1, loss > 0, min(close, stop, target) > 0,
              slots > 0, delay > 0, span > 0, window > 0 else { return false }
        let first: Double
        switch model {
        case "M1-A", "M1-B", "M1-C", "M1-D": first = mid
        case "M2-A": first = close + direction * 2 * loss
        case "M4-A": first = target
        default: return false
        }
        guard direction * (first - close) > 0, direction * (target - first) >= 0 else { return false }
        let average = (first + target) / 2
        let reward = direction * (average - close) - close * (taker + slip) - maker * average
        let full = reward * min(risk / loss, cap / close)
        let goal = expm1(log(100.0) * Double(span) / (Double(window) * Double(slots)))
        return full >= goal
    }
}

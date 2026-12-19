import Foundation

// Potential payout only. A new signal never sees its execution quote, funding or later path.
struct MacDayRoom: Decodable {
    let side, days: Int
    let model: String
    let close, stop, mid, target, risk, cap, marketCost, limitCost: Double

    var gain: Double {
        let loss = Double(side) * (close - stop)
        guard loss > 0, close > 0, stop > 0, target > 0, abs(side) == 1 else { return -.infinity }
        let first: Double
        switch model {
        case "M1-A", "M1-B", "M1-C", "M1-D": first = mid
        case "M2-A": first = close + 2 * (close - stop)
        case "M4-A": first = target
        default: return -.infinity
        }
        let price = (first + target) * 0.5
        let reward = Double(side) * (price - close) - marketCost * close - limitCost * price
        return min(cap / close, risk / loss) * reward
    }

    var eligible: Bool {
        days > 0 && gain >= expm1(log(100.0) / Double(days))
    }
}

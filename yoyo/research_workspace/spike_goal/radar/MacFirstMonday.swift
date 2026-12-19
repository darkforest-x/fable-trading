import Foundation

// At confirmation only. The filled M2-A limit can differ after the next quote.
struct MacFirstMonday: Decodable {
    let signal, ready: Int64
    let model: String
    let close, stop, mid, target: Double
    let low, high: Double?

    var eligible: Bool {
        guard ready <= signal, let low, let high, high > low, low > 0 else { return false }
        let first: Double
        switch model {
        case "M1-A", "M1-B", "M1-C", "M1-D": first = mid
        case "M2-A": first = close + 2 * (close - stop)
        case "M4-A": first = target
        default: return false
        }
        return (low...high).contains(first)
    }
}

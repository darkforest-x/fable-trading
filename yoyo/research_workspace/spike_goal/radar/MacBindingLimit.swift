import Foundation

// Decide from the original close and stop only. An accepted plan is sized
// by the existing allocator after the delayed price arrives, never here.
struct MacBindingLimit: Decodable {
    let close, stop, risk, cap: Double
    let side: Int

    var eligible: Bool {
        let distance = Double(side) * (close - stop)
        return abs(side) == 1 && min(close, stop, risk, cap, distance) > 0
            && distance * cap >= close * risk
    }
}

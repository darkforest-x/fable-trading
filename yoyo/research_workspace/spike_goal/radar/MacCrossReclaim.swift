// Offline M15 observation only. Match the same symbol and NY week upstream.
import Foundation

struct MacCrossReclaim: Decodable {
    let ready, crossing, decision: Int
    let bottom, close: Double

    var eligible: Bool {
        let step = 900_000
        guard ready <= crossing - step, crossing < decision,
              crossing % step == 0, decision % step == 0, bottom > 0 else { return false }
        return close >= bottom
    }
}

// Immutable M15 downside observation followed by the selected V3 clock.
// The original origin-quarter tie is settled before this structural check.
import Foundation

struct MacReclaimFirst: Decodable {
    let ready, crossing, decision, step: Int
    let bottom, close: Double

    var eligible: Bool {
        guard step == 300_000 || step == 900_000 else { return false }
        guard ready <= crossing - 900_000, crossing < decision,
              crossing % 900_000 == 0, decision % step == 0, bottom > 0 else { return false }
        return close >= bottom
    }
}

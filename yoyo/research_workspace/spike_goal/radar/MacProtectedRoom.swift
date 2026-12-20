import Foundation

// Offline, per-unit test of posted prices only. No exit outcome or funding.
struct MacProtectedRoom: Decodable {
    let side: Int
    let price, first, protection, maker, taker, slip: String
    let same: Bool

    var keep: Bool {
        let values = [price, first, protection, maker, taker, slip].map {
            Decimal(string: $0, locale: Locale(identifier: "en_US_POSIX"))!
        }
        let entry = values[0]
        let target = values[1]
        let second = same ? target : values[2]
        let market = values[4] + values[5]
        let change = Decimal(side) * ((target - entry) + (second - entry))
        let exits = target * values[3] + second * (same ? values[3] : market)
        return change > 2 * entry * market + exits
    }
}

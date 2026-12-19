// Observation only. No subsequent quote, position status or realized gain.
struct MacReclaimMiddle: Decodable {
    let ready, crossing, decision: Int
    let bottom, upper, close: Double

    var eligible: Bool {
        guard ready < crossing, crossing < decision, bottom > 0, upper > bottom else { return false }
        return close >= (bottom + upper) / 2
    }
}

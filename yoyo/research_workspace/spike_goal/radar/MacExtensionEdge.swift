// The upstream observer supplies a strictly prior signed H1 sweep.
struct MacExtensionEdge: Decodable {
    let side, ready, crossing, signal: Int
    let bottom, upper, close: Double

    var eligible: Bool {
        guard ready < crossing, crossing < signal,
              bottom > 0, upper > bottom, close > 0,
              upper.isFinite, close.isFinite else { return false }
        switch side {
        case 1: return close >= bottom
        case -1: return close <= upper
        default: return false
        }
    }
}

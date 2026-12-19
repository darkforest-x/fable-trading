// Signed recovery on a frozen range at the existing decision close.
struct MacExtensionMiddle: Decodable {
    let side, ready, crossing, signal: Int
    let bottom, upper, close: Double

    var eligible: Bool {
        guard ready < crossing, crossing < signal, bottom > 0, bottom < upper, close > 0 else {
            return false
        }
        let mid = (bottom + upper) * 0.5
        switch side {
        case 1: return close >= mid
        case -1: return close <= mid
        default: return false
        }
    }
}

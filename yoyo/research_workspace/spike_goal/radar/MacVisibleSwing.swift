// Evaluate ordered pairs of closes. A move in the wrong temporal order is ineligible.
struct MacVisibleSwing: Decodable {
    let side: Int
    let closes: [Double]
    let target: Double

    var eligible: Bool {
        guard abs(side) == 1, closes.count == 289, let price = closes.last,
              price > 0, target > 0, Double(side) * (target - price) > 0 else { return false }
        var base = closes[0]
        for point in closes.dropFirst() {
            if side == 1 {
                if point * price >= base * target { return true }
                base = min(base, point)
            } else {
                if point * price <= base * target { return true }
                base = max(base, point)
            }
        }
        return false
    }
}

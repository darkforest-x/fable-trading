// Values are last completed marks at the original anchor and decision.
struct MacOriginDivergence: Decodable {
    let side: Int
    let start, close, referenceStart, referenceClose: Double

    var eligible: Bool {
        precondition(abs(side) == 1)
        precondition([start, close, referenceStart, referenceClose].allSatisfy { $0.isFinite && $0 > 0 })
        if side > 0 { return close > start && referenceClose <= referenceStart }
        return close < start && referenceClose >= referenceStart
    }
}

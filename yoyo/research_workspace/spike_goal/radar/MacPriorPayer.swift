// Arithmetic on the last published settlement only. A zero is not a payment.
struct MacPriorPayer: Decodable {
    let side, signal, settlement: Int
    let rate: Double?

    var eligible: Bool {
        guard let rate, rate.isFinite, abs(side) == 1,
              settlement > 0, settlement < signal else { return false }
        return side > 0 ? rate > 0 : rate < 0
    }
}

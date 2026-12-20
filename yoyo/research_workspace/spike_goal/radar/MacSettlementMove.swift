// Research only. The payer observer supplies the strictly earlier settlement.
struct MacSettlementMove: Decodable {
    let signal, settlement, side: Int
    let reference, close: Double?

    var keep: Bool {
        guard settlement > 0, settlement < signal, side == 1 || side == -1,
              let reference, let close, reference.isFinite, close.isFinite,
              reference > 0, close > 0 else { return false }
        return side == 1 ? close > reference : close < reference
    }
}

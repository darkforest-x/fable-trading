// Research only. The order price, fills and future candles never enter this vote.
struct MacRelativeDay: Decodable {
    let side: Int
    let own: Double
    let peers: [Double]

    var eligible: Bool {
        guard (side == 1 || side == -1), own > 0, own.isFinite, !peers.isEmpty,
              peers.allSatisfy({ $0 > 0 && $0.isFinite }) else { return false }
        let wins = peers.filter { side == 1 ? own > $0 : own < $0 }.count
        return wins * 2 > peers.count
    }
}

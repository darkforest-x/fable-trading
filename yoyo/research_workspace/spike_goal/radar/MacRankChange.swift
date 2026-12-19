// The two observations share an origin. A moving baseline can create
// a rank change when the asset has not moved relative to any peer.
struct MacRankChange: Decodable {
    struct Prices: Decodable {
        let origin, hourAgo, signal: Double

        var valid: Bool {
            [origin, hourAgo, signal].allSatisfy { $0.isFinite && $0 > 0 }
        }
    }

    let side: Int
    let own: Prices
    let peers: [Prices]

    var counts: [Int] {
        precondition((side == 1 || side == -1) && own.valid && !peers.isEmpty)
        precondition(peers.allSatisfy { $0.valid })
        return [\Prices.hourAgo, \Prices.signal].map { key in
            let value = own[keyPath: key] / own.origin
            return peers.filter { peer in
                let other = peer[keyPath: key] / peer.origin
                return side == 1 ? value > other : value < other
            }.count
        }
    }

    var eligible: Bool {
        let wins = counts
        return wins[1] > wins[0]
    }
}

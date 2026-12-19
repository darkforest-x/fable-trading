// Read-only research rule. Closed-price direction is measured before fees.
// The caller supplies observed open plans only, never their eventual outcome.
import Foundation

struct MacPeerMarks: Decodable {
    struct Mark: Decodable {
        let symbol: String
        let time, side: Int
        let entry, close: Double
    }
    let symbol: String
    let signal, side: Int
    let peers: [Mark]

    var eligible: Bool {
        precondition(abs(side) == 1)
        var seen = Set<String>()
        var favorable = 0
        for peer in peers {
            precondition(peer.symbol != symbol && peer.side == side)
            precondition(seen.insert(peer.symbol).inserted)
            precondition(peer.time < signal && peer.entry > 0 && peer.close > 0)
            if side > 0 ? peer.close > peer.entry : peer.close < peer.entry {
                favorable += 1
            }
        }
        return favorable * 2 > peers.count
    }
}

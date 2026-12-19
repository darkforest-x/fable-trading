import Foundation

// A single timestamp of closed M3 votes. The candidate cannot vote for itself.
struct MacPeerMajority: Decodable {
    let signal, ready, direction: Int
    let clock: Int?
    let symbol: String
    let votes: [String: Int]

    var eligible: Bool {
        guard let clock, clock > ready, clock <= signal, signal - clock < 900000,
              (clock - ready) % 900000 == 0, votes[symbol] != nil,
              abs(direction) == 1, votes.values.allSatisfy({ abs($0) <= 1 }) else { return false }
        let peers = votes.filter { $0.key != symbol }
        return peers.values.reduce(0,+) * direction > 0
    }
}

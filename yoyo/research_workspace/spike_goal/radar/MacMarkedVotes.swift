// Offline breadth at a confirmed close. No eventual exit or future fee is visible.
struct MacMarkedVotes: Decodable {
    struct Peer: Decodable {
        let side: Int
        let open: Int
        let settled, change, cost: Double

        var direction: Int {
            precondition(abs(side) == 1 && (1...2).contains(open))
            let net = settled + Double(open) * (Double(side) * change - cost)
            precondition(net.isFinite)
            return net == 0 ? 0 : net > 0 ? side : -side
        }
    }

    let side: Int
    let peers: [Peer]

    var counts: [Int] {
        let votes = peers.map { $0.direction }
        let up = votes.filter { $0 > 0 }.count
        let down = votes.filter { $0 < 0 }.count
        return [up, down, votes.count - up - down, side * (up - down) > 0 ? 1 : 0]
    }
}

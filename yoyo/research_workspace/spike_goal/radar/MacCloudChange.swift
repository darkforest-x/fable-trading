// Offline signal eligibility. Inputs are closed native M15 radar snapshots, never returns.
struct MacCloudChange {
    static let quarter = 900_000

    struct Snapshot {
        let ready: Int
        let close: Int
        let votes: [String: Int]
    }

    static func admitted(symbol: String, direction: Int, signal: Int, ready: Int,
                         previous: Snapshot?, current: Snapshot?) -> Bool {
        precondition(abs(direction) == 1)
        guard let prior = previous, let now = current,
              prior.ready == ready, now.ready == ready, prior.close > ready,
              (prior.close - ready) % quarter == 0, now.close - prior.close == quarter,
              now.close <= signal, signal - now.close < quarter,
              now.votes.keys == prior.votes.keys, now.votes[symbol] != nil else { return false }
        var difference = 0
        for (peer, value) in now.votes where peer != symbol {
            guard let old = prior.votes[peer], abs(value) <= 1, abs(old) <= 1 else { return false }
            difference += value - old
        }
        return direction * difference > 0
    }
}

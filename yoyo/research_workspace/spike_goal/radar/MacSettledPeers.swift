// Observe completed other-symbol plans. A query never carries a payoff.
struct MacSettledPeers {
    struct Message: Decodable {
        let time, kind: Int
        let event, symbol, channel: String
        let start: Int?
        let profitable: Bool?
        let score: Int?
    }

    private var latest = [String: [String: Message]]()
    private var stamp = (-1, -1)

    mutating func observe(_ m: Message) -> [Int]? {
        precondition((m.time, m.kind) >= stamp)
        stamp = (m.time, m.kind)
        if m.kind == 0 {
            precondition(m.profitable != nil && m.score != nil && m.start == nil)
            if let prior = latest[m.channel]?[m.symbol], prior.time == m.time {
                if prior.score! > m.score! || (prior.score == m.score && prior.event < m.event) {
                    return nil
                }
            }
            latest[m.channel, default: [:]][m.symbol] = m
            return nil
        }
        precondition(m.kind == 1 && m.start! <= m.time && m.profitable == nil && m.score == nil)
        var wins = 0, losses = 0
        if let pool = latest[m.channel] {
            for (peer, fill) in pool where peer != m.symbol && fill.time > m.start! {
                if fill.profitable! { wins += 1 } else { losses += 1 }
            }
        }
        return [wins, losses, wins > losses ? 1 : 0]
    }
}

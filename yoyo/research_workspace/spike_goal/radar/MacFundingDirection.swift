// Offline observer. A signal at a settlement timestamp is evaluated before publication.
struct MacFundingDirection {
    struct Observation: Decodable {
        let symbol: String
        let time, kind: Int
        let side: Int?
        let rate: Double?
    }

    private var last = (-1, -1)
    private var history: [String: [(Int, Double)]] = [:]

    mutating func observe(_ event: Observation) -> [Int]? {
        let stamp = (event.time, event.kind)
        precondition(last <= stamp)
        last = stamp
        var ticks = history[event.symbol, default: []]
        if event.kind == 1 {
            precondition(event.rate!.isFinite && (ticks.last?.0 ?? 0) < event.time)
            ticks.append((event.time, event.rate!))
            history[event.symbol] = Array(ticks.suffix(3))
            return nil
        }
        precondition(event.kind == 0 && abs(event.side!) == 1)
        guard ticks.count == 3 else { return [0, 0, 0, 0] }
        let (a, b, c) = (ticks[0], ticks[1], ticks[2])
        precondition(c.0 < event.time)
        let prior = b.1 * Double(c.0 - b.0)
        let current = c.1 * Double(b.0 - a.0)
        let aligned = event.side! == 1 ? current > prior : current < prior
        return [a.0, b.0, c.0, aligned ? 1 : 0]
    }
}

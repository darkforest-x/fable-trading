// Simulation-only listener. The clock is the completed 5m observation, not the intrabar fill.
struct MacOpposingStop {
    struct Input: Decodable {
        let week, time, side: Int
        let symbol: String
        let stopped: Bool?
    }
    private struct Key: Hashable {
        let week, side: Int
        let symbol: String
    }
    private var prior: (Int, Int)?
    private var latest = [Key: (time: Int, failed: Bool)]()

    mutating func observe(_ v: Input) -> Bool? {
        let key = (v.time, v.stopped == nil ? 1 : 0)
        if let prior { precondition(prior <= key) }
        prior = key
        precondition(v.side == 1 || v.side == -1)
        if let failed = v.stopped {
            let own = Key(week: v.week, side: v.side, symbol: v.symbol)
            let prev = latest[own]
            let stillFailed = prev?.time != v.time || prev?.failed == true
            latest[own] = (v.time, failed && stillFailed)
            return nil
        }
        return latest[Key(week: v.week, side: -v.side, symbol: v.symbol)]?.failed == true
    }
}

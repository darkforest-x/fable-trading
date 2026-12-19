// Source confirmations observe independently quoted plans before account allocation.
struct MacSameCoin {
    typealias Update = MacOpenVotes.Update
    private var bySymbol = [String: [String: Update]]()
    private var last = (-1, -1)

    mutating func observe(_ row: Update) -> [String]? {
        let stamp = (row.time, row.kind)
        precondition(last <= stamp)
        last = stamp
        switch row.kind {
        case 0:
            let retired = bySymbol[row.symbol]?.removeValue(forKey: row.event)
            precondition(retired != nil)
        case 1:
            let prior = bySymbol[row.symbol]?.values.min {
                if $0.time != $1.time { return $0.time > $1.time }
                if $0.score != $1.score { return $0.score! > $1.score! }
                return $0.event < $1.event
            }
            guard let prior else { return ["", "0"] }
            precondition(prior.time < row.time)
            return [prior.event, prior.side == row.side ? "1" : "0"]
        case 2:
            precondition(row.score != nil && abs(row.side!) == 1)
            precondition(bySymbol[row.symbol]?[row.event] == nil)
            bySymbol[row.symbol, default: [:]][row.event] = row
        default:
            preconditionFailure("Unknown update")
        }
        return nil
    }
}

// Independent native observer. Only earlier completed quotes can vote.
struct MacOpenVotes {
    struct Update: Decodable {
        let event, symbol: String
        let time, kind: Int
        let side, score: Int?
    }

    private var byCoin = [String: [String: Update]]()
    private var last = (-1, -1)

    private static func precedes(_ a: Update, _ b: Update) -> Bool {
        if a.time != b.time { return a.time > b.time }
        if a.score != b.score { return a.score! > b.score! }
        return a.event < b.event
    }

    mutating func observe(_ x: Update) -> [Int]? {
        let current = (x.time, x.kind)
        precondition(current >= last)
        last = current
        switch x.kind {
        case 0:
            let closed = byCoin[x.symbol]?.removeValue(forKey: x.event)
            precondition(closed != nil)
        case 1:
            var up = 0, down = 0
            for (coin, orders) in byCoin where coin != x.symbol {
                guard let active = orders.values.min(by: Self.precedes) else { continue }
                precondition(active.time < x.time)
                if active.side == 1 { up += 1 } else { down += 1 }
            }
            return [up, down, (up - down) * x.side! > 0 ? 1 : 0]
        case 2:
            precondition(x.score != nil && abs(x.side!) == 1)
            precondition(byCoin[x.symbol]?[x.event] == nil)
            byCoin[x.symbol, default: [:]][x.event] = x
        default:
            preconditionFailure("Unknown native plan update")
        }
        return nil
    }
}

// Offline only. A first target fill is published before retirements at the same close.
struct MacLiveRunner {
    struct Update: Decodable {
        let time, side, kind: Int
        let event, symbol: String
    }

    private var active = [String: Update]()
    private var previous: (Int, Int)?

    mutating func observe(_ row: Update) -> Bool? {
        if let previous { precondition(previous <= (row.time, row.kind)) }
        previous = (row.time, row.kind)
        precondition(row.side == 1 || row.side == -1)
        switch row.kind {
        case 0:
            precondition(active[row.event] == nil)
            active[row.event] = row
        case 1:
            active.removeValue(forKey: row.event)
        case 2:
            return active.values.contains { prior in
                prior.symbol == row.symbol && prior.side == row.side && prior.event != row.event
            }
        default:
            preconditionFailure("Unrecognized update")
        }
        return nil
    }
}

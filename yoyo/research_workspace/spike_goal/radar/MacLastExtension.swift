// Offline admission test. Read signals first when a crossing shares their close.
struct MacLastExtension {
    struct Update: Decodable {
        let time, side: Int
        let week, symbol: String
        let wick: Bool
    }
    private struct Key: Hashable {
        let week, symbol: String
    }
    private var previous: (Int, Int)?
    private var latest = [Key: (time: Int, side: Int)]()

    mutating func observe(_ e: Update) -> Bool? {
        let order = (e.time, e.wick ? 1 : 0)
        if let previous { precondition(previous <= order) }
        previous = order
        precondition(e.side == 1 || e.side == -1)
        let key = Key(week: e.week, symbol: e.symbol)
        let row = latest[key]
        if e.wick {
            let tied = row?.time == e.time && row?.side != e.side
            latest[key] = (e.time, tied ? 0 : e.side)
            return nil
        }
        guard let row else { return false }
        precondition(row.time < e.time)
        return row.side == e.side
    }
}

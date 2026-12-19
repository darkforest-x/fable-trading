// Use only quoted membership and already settled exits. Never evict an open order.
struct MacReserveCore {
    struct Message: Decodable {
        let symbol, event: String
        let kind, at: Int
        let core: Bool
    }

    private var active: [String: Message] = [:]

    mutating func observe(_ row: Message) -> String? {
        if row.kind == 0 {
            if active[row.symbol]?.event == row.event {
                active.removeValue(forKey: row.symbol)
            }
            return nil
        }
        precondition(row.kind == 1)
        if active[row.symbol] != nil { return "busy" }
        if active.count == 2 { return "capacity" }
        if !row.core && active.values.contains(where: { !$0.core }) { return "reserved" }
        active[row.symbol] = row
        return row.core ? "core" : "outside"
    }
}

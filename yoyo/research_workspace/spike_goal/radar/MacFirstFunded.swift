// Offline reservation only. A skipped quote never consumes an anchor.
struct MacFirstFunded {
    struct Message: Decodable {
        let time, kind: Int
        let event, symbol: String
        let source: String?
    }
    let slots: Int
    private var live = [String: String]()
    private var used = Set<String>()
    private var last: (Int, Int)?

    init(slots: Int) { self.slots = slots }

    mutating func observe(_ row: Message) -> String? {
        let stamp = (row.time, row.kind)
        if let last { precondition(last <= stamp) }
        last = stamp
        if row.kind == 0 {
            if live[row.symbol] == row.event { live.removeValue(forKey: row.symbol) }
            return nil
        }
        precondition(row.kind == 1)
        if let source = row.source, used.contains(source) { return "used" }
        if live[row.symbol] != nil { return "busy" }
        if live.count >= slots { return "capacity" }
        live[row.symbol] = row.event
        if let source = row.source { used.insert(source) }
        return "paid"
    }
}

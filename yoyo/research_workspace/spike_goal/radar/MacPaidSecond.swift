// Research-only listener. Exits precede quotes, target credits follow quotes.
// Neither the retirement time nor future results travel with an offer.
struct MacPaidSecond {
    struct Message: Decodable {
        let event, symbol: String
        let kind, at: Int
    }
    private var open: [String: String] = [:]
    private var credited = Set<String>()

    mutating func observe(_ row: Message) -> String? {
        switch row.kind {
        case 0:
            if open[row.symbol] == row.event {
                open.removeValue(forKey: row.symbol)
                credited.remove(row.event)
            }
        case 1:
            if open[row.symbol] != nil { return "busy" }
            if open.count == 2 { return "capacity" }
            if let prior = open.values.first, !credited.contains(prior) { return "reserved" }
            let first = open.isEmpty
            open[row.symbol] = row.event
            return first ? "flat" : "second"
        case 2:
            if open[row.symbol] == row.event { credited.insert(row.event) }
        default:
            preconditionFailure("Invalid funding event")
        }
        return nil
    }
}

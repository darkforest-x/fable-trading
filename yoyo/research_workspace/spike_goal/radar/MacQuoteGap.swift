// Offline only. All updates are final five-minute closes. Observe previous
// availability without advance notice of the next accepted or rejected quote.
struct MacQuoteGap {
    struct Update: Decodable {
        let time: Int
        let kind: Int
        let symbol: String
        let event: String
        let score: Double?
    }

    struct Decision: Encodable {
        let event: String
        let previous: String
        let opening: String
        let current: String
        let held: [String]
    }

    private let slots: Int
    private var active = [String: String]()
    private var previous = [String: String]()
    private var opening = [String: String]()
    private var last: Update?

    init(slots: Int) {
        precondition(slots > 0)
        self.slots = slots
    }

    private func state(_ symbol: String, _ seats: [String: String]) -> String {
        if seats[symbol] != nil { return "busy" }
        return seats.count == slots ? "full" : "free"
    }

    mutating func observe(_ row: Update) -> Decision? {
        precondition(row.time % 300_000 == 0 && (row.kind == 0 || row.kind == 1))
        if let prior = last {
            precondition((prior.time, prior.kind) <= (row.time, row.kind))
            if prior.time == row.time && prior.kind == 1 {
                precondition((-prior.score!, prior.event) < (-row.score!, row.event))
            }
        }
        if last?.time != row.time {
            // Without intervening messages the previous grid close is unchanged.
            previous = active
        }
        let first = last?.time != row.time || last?.kind == 0
        last = row
        if row.kind == 0 {
            if active[row.symbol] == row.event { active.removeValue(forKey: row.symbol) }
            return nil
        }
        precondition(row.score?.isFinite == true)
        if first { opening = active }
        let decision = Decision(event: row.event, previous: state(row.symbol, previous),
                                opening: state(row.symbol, opening), current: state(row.symbol, active),
                                held: active.values.sorted())
        if decision.previous == "free" { precondition(decision.opening == "free") }
        if decision.current == "free" { active[row.symbol] = row.event }
        return decision
    }

    var isFlat: Bool { active.isEmpty }
}

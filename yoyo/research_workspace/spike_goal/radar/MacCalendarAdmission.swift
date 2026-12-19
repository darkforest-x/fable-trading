// Offline calendar candidate admission. There is no sizing or execution here.
// Compute a ticket once at the original signal, even for shifted control quotes.
enum MacCalendarAdmission {
    struct Source: Decodable {
        enum Kind: Int, Decodable { case signal, funding, reference }
        let time: Int
        let kind: Kind
        let symbol, event: String?
        let side: Int?
        let rate: Double?
        let settled: [String: Double]?
    }

    struct Ticket: Encodable {
        let event, symbol: String
        let signal, side, settlement: Int
        let rate: Double?
        let rank: MacPriorCoin.Decision
        let payer: Bool
    }

    struct Signals {
        private var ranking = MacPriorCoin()
        private var ticks = [String: (time: Int, rate: Double)]()
        private var last = (-1, -1)

        // Query before publishing either a funding tick or an account
        // settlement at the same instant. Never revise a previously issued ticket.
        mutating func observe(_ source: Source) -> Ticket? {
            let stamp = (source.time, source.kind.rawValue)
            precondition(last <= stamp)
            last = stamp
            switch source.kind {
            case .reference:
                guard let values = source.settled else { preconditionFailure("Missing reference") }
                _ = ranking.observe(.init(time: source.time, symbol: nil, settled: values))
                return nil
            case .funding:
                guard let symbol = source.symbol, let rate = source.rate, rate.isFinite else {
                    preconditionFailure("Invalid funding publication")
                }
                if let prior = ticks[symbol] { precondition(prior.time < source.time) }
                ticks[symbol] = (source.time, rate)
                return nil
            case .signal:
                guard let event = source.event, let symbol = source.symbol,
                      let side = source.side, side == 1 || side == -1 else {
                    preconditionFailure("Invalid signal")
                }
                let tick = ticks[symbol]
                let rank = ranking.observe(.init(time: source.time, symbol: symbol, settled: nil))!
                let payer = MacPriorPayer(side: side, signal: source.time,
                                          settlement: tick?.time ?? 0, rate: tick?.rate)
                return Ticket(event: event, symbol: symbol, signal: source.time, side: side,
                              settlement: payer.settlement, rate: payer.rate,
                              rank: rank, payer: payer.eligible)
            }
        }
    }

    enum Status: String, Encodable { case excluded, busy, full, virtual, funded }

    struct Seats {
        private var gap: MacQuoteGap
        private let shiftedControl: Bool

        init(slots: Int, shiftedControl: Bool = false) {
            gap = MacQuoteGap(slots: slots)
            self.shiftedControl = shiftedControl
        }

        // A release only clears its own event. Rejected, excluded and stale
        // releases cannot cancel a later same-symbol occupant.
        mutating func observe(_ row: MacQuoteGap.Update, ticket: Ticket?) -> Status? {
            if row.kind == 0 {
                precondition(ticket == nil)
                _ = gap.observe(row)
                return nil
            }
            guard row.kind == 1, let ticket, ticket.event == row.event,
                  ticket.symbol == row.symbol else { preconditionFailure("Mismatched ticket") }
            precondition(shiftedControl || row.time == ticket.signal + 300_000)
            guard ticket.rank.allowed else { return .excluded }
            let decision = gap.observe(row)!
            switch decision.current {
            case "busy": return .busy
            case "full": return .full
            case "free": return ticket.payer ? .funded : .virtual
            default: preconditionFailure("Unknown seat state")
            }
        }

        var isFlat: Bool { gap.isFlat }
    }
}

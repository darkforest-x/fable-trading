// Research only. Query at signal close, and update records only after the
// native quote has actually appeared. Do not compare simultaneous signals.
struct MacWeeklyPayoff {
    struct Message: Decodable {
        let time, week: Int
        let publish: Bool
        let plan: MacDayRoom

        var ratio: Double {
            let loss = Double(plan.side) * (plan.close - plan.stop)
            let cost = plan.marketCost * (plan.close + plan.stop)
            precondition(loss > 0 && plan.gain.isFinite)
            return plan.gain / (min(plan.risk / loss, plan.cap / plan.close) * (loss + cost))
        }
    }

    private var maxima: [Int: Double] = [:]
    private var last: (Int, Int)?

    mutating func observe(_ message: Message) -> Bool? {
        let order = (message.time, message.publish ? 1 : 0)
        if let last { precondition(last <= order) }
        last = order
        let prior = maxima[message.week]
        if message.publish {
            maxima[message.week] = max(prior ?? -.infinity, message.ratio)
            return nil
        }
        return prior.map { message.ratio > $0 } ?? false
    }
}

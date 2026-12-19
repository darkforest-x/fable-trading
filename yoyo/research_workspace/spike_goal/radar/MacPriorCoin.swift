// Offline admission observer. It never owns orders, prices or account equity.
struct MacPriorCoin {
    struct Message: Decodable {
        let time: Int
        let symbol: String?
        let settled: [String: Double]?
    }

    struct Decision: Encodable {
        let excluded: String?
        let cutoff: Int?
        let allowed: Bool
    }

    private var lastTime: Int?
    private var cutoff: Int?
    private var excluded: String?

    // Deliver signal queries before the reference close at an equal timestamp.
    mutating func observe(_ message: Message) -> Decision? {
        if let lastTime { precondition(lastTime <= message.time) }
        lastTime = message.time
        if let values = message.settled {
            precondition(message.symbol == nil && !values.isEmpty)
            if let cutoff { precondition(cutoff < message.time) }
            precondition(values.values.allSatisfy { $0.isFinite })
            excluded = values.min { a, b in
                a.value == b.value ? a.key < b.key : a.value < b.value
            }?.key
            cutoff = message.time
            return nil
        }
        guard let coin = message.symbol else { preconditionFailure("Missing symbol") }
        if let cutoff { precondition(cutoff < message.time) }
        return Decision(excluded: excluded, cutoff: cutoff, allowed: coin != excluded)
    }
}

// Offline only. Queries precede all settlements at the same timestamp.
struct MacPriorChannel {
    struct Message: Decodable {
        let time: Int
        let query: String?
        let closed: [String: Double]?
    }

    private var lastTime: Int?
    private var cutoff: Int?
    private var eligible = Set<String>()

    mutating func observe(_ message: Message) -> Bool? {
        if let lastTime { precondition(lastTime <= message.time) }
        if let cutoff { precondition(cutoff < message.time) }
        lastTime = message.time
        if let summary = message.closed {
            precondition(message.query == nil && summary.values.allSatisfy { $0.isFinite })
            eligible = Set(summary.compactMap { $0.value > 0 ? $0.key : nil })
            cutoff = message.time
            return nil
        }
        guard let query = message.query else { preconditionFailure("Missing channel") }
        return eligible.contains(query)
    }
}

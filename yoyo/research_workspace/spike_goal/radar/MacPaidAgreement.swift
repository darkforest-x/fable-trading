// Offline, same-close evidence only. Contract IDs are assigned upstream
// after matching the actual economic terms, not the displayed signal name.
struct MacPaidAgreement {
    struct Ballot: Decodable {
        let time: Int
        let event, policy: String
    }

    struct Decision: Equatable {
        let event: String
        let count: Int
        var corroborated: Bool { count > 1 }
    }

    private var lastClose: Int?

    mutating func observe(_ batch: [Ballot]) -> [Decision] {
        guard let first = batch.first else { return [] }
        if let lastClose { precondition(lastClose < first.time) }
        var voters = [String: Set<String>]()
        for vote in batch {
            precondition(vote.time == first.time && !vote.event.isEmpty && !vote.policy.isEmpty)
            voters[vote.event, default: []].insert(vote.policy)
        }
        lastClose = first.time
        return voters.keys.sorted().map { Decision(event: $0, count: voters[$0]!.count) }
    }
}

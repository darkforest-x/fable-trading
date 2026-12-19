// Offline only. At an equal time consume V3 decisions before V4.2 quotes.
struct MacWeekAnchor {
    struct Message: Decodable {
        let time: Int
        let key, event: String
        let publish: Bool
    }

    private var anchors: [String: Message] = [:]
    private var last: (Int, Int)?

    mutating func observe(_ row: Message) -> String? {
        let now = (row.time, row.publish ? 1 : 0)
        if let last { precondition(last <= now) }
        last = now
        if row.publish {
            // Within a quote batch the highest native score is published first.
            if anchors[row.key]?.time != row.time { anchors[row.key] = row }
            return nil
        }
        guard let anchor = anchors[row.key] else { return "" }
        precondition(anchor.time < row.time)
        return anchor.event
    }
}

// Offline observer. Process every query before publishing receipts at that instant.
struct MacPaidAnchor {
    struct Message: Decodable {
        let time, kind: Int
        let event: String
        let source: String?
        let aligned, active, paid: Bool?
    }

    private var observed = Set<String>()
    private var last: (Int, Int)?

    mutating func observe(_ row: Message) -> Bool? {
        let now = (row.time, row.kind)
        if let last { precondition(last <= now) }
        last = now
        if row.kind == 1 {
            if row.paid == true { observed.insert(row.event) }
            return nil
        }
        precondition(row.kind == 0)
        guard let key = row.source else { return false }
        return row.aligned == true && row.active == true && observed.contains(key)
    }
}

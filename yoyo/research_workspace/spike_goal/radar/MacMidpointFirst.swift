// The existing payment gate applies once any funded position is open.
struct MacMidpointFirst: Decodable {
    let anchors: Set<String>
    let rows: [MacPaidSecond.Message]

    func route() -> [String] {
        var live = Set<String>()
        var account = MacPaidSecond()
        var result = [String]()
        for row in rows {
            if row.kind == 0 { live.remove(row.event) }
            if row.kind == 1 && live.isEmpty && !anchors.contains(row.event) {
                result.append("outside")
                continue
            }
            if let decision = account.observe(row) {
                if decision == "flat" || decision == "second" { live.insert(row.event) }
                result.append(decision)
            }
        }
        return result
    }
}

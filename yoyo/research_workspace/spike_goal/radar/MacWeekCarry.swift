import Foundation

// Offline notices carry the original signal week. Only final notices contain PnL.
struct MacWeekCarry {
    struct Notice: Decodable {
        let at, kind, start, end: Int
        let key, scope: String
        let previous: String?
        let ready: Bool?
        let net: Double?
    }

    struct Group {
        var offers: Set<String> = []
        var completed: Set<String> = []
        var total = 0.0

        var profitable: Bool {
            !offers.isEmpty && completed == offers && total > 0
        }
    }

    private var groups: [String: Group] = [:]
    private var last = (-1, -1)

    mutating func observe(_ n: Notice) -> Bool? {
        precondition(last <= (n.at, n.kind))
        last = (n.at, n.kind)
        if n.kind == 0 {
            precondition(n.net == nil && n.start <= n.at && n.at < n.end)
            return n.ready! && n.at > n.start && (groups[n.previous!]?.profitable ?? false)
        }
        if n.at > n.end { return nil }
        if n.kind == 1 {
            precondition(n.net == nil)
            let added = groups[n.scope, default: Group()].offers.insert(n.key)
            precondition(added.inserted)
        } else {
            precondition(n.kind == 2 && groups[n.scope]?.offers.contains(n.key) == true)
            let added = groups[n.scope]!.completed.insert(n.key)
            precondition(added.inserted)
            groups[n.scope]!.total += n.net!
        }
        return nil
    }
}

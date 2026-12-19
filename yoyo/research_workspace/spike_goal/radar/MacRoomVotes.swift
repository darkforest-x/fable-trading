// Offline comparator. All confirmations in a batch see only earlier batches.
struct MacRoomVotes {
    struct Signal: Decodable {
        let week, time: Int
        let symbol: String
        let gain: Double
    }

    static func check(_ rows: [Signal]) -> [[Int]] {
        var latest = [String: Double]()
        var result = [[Int]]()
        var start = 0
        while start < rows.count {
            let first = rows[start]
            if start == 0 || rows[start - 1].week != first.week { latest.removeAll() }
            var end = start
            while end < rows.count && rows[end].time == first.time {
                let q = rows[end]
                precondition(q.week == first.week && q.gain.isFinite)
                let peers = latest.filter { $0.key != q.symbol }
                let lower = peers.values.filter { $0 < q.gain }.count
                result.append([lower, peers.count, lower * 2 > peers.count ? 1 : 0])
                end += 1
            }
            // Same-time quotes arrive in native score and source order.
            var seen = Set<String>()
            for q in rows[start..<end] where seen.insert(q.symbol).inserted {
                latest[q.symbol] = q.gain
            }
            if end < rows.count { precondition(rows[end].time > first.time) }
            start = end
        }
        return result
    }
}

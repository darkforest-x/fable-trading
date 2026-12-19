// Offline Spike research. Events contain no information about the second leg.
struct MacPeerFirstExit: Decodable {
    let symbol: String
    let model: String
    let side, week, time: Int
    let paid: Bool?
    let quote, score: Int?
    let event: String

    struct Group: Hashable {
        let week, side: Int
        let model: String
    }

    private func prefer(_ old: Self) -> Bool {
        if time != old.time { return time > old.time }
        if quote != old.quote { return quote! > old.quote! }
        if score != old.score { return score! > old.score! }
        return event < old.event
    }

    static func replay(_ input: [Self]) -> [Bool] {
        var last: [Group: [String: Self]] = [:]
        var answers = [Bool]()
        var prior = 0
        for x in input {
            precondition(x.time >= prior && x.week <= x.time)
            prior = x.time
            let key = Group(week: x.week, side: x.side, model: x.model)
            if x.paid != nil {
                precondition(x.quote! < x.time)
                if let old = last[key]?[x.symbol], !x.prefer(old) { continue }
                last[key, default: [:]][x.symbol] = x
            } else {
                let peers = (last[key] ?? [:]).values.filter { $0.symbol != x.symbol }
                let clock = peers.map { $0.time }.max()
                let batch = peers.filter { $0.time == clock }
                answers.append(batch.filter { $0.paid == true }.count * 2 > batch.count)
            }
        }
        return answers
    }
}

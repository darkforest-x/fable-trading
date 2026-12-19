// Confirmed receipt messages only. A query never reserves a shadow slot.
struct MacSeatAtClose: Decodable {
    enum Kind: Int, Decodable { case release, quote, query }
    let time: Int
    let kind: Kind
    let symbol, event: String

    static func replay(_ messages: [Self], slots: Int) -> [Bool] {
        var occupied = [String: String]()
        var answers = [Bool]()
        var last = (-1, -1)
        for item in messages {
            let stamp = (item.time, item.kind.rawValue)
            precondition(last <= stamp)
            last = stamp
            switch item.kind {
            case .release:
                if occupied[item.symbol] == item.event {
                    occupied.removeValue(forKey: item.symbol)
                }
            case .quote, .query:
                let free = occupied.count < slots && occupied[item.symbol] == nil
                answers.append(free)
                if free && item.kind == .quote {
                    occupied[item.symbol] = item.event
                }
            }
        }
        return answers
    }
}

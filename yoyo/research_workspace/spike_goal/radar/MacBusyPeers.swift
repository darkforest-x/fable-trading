// A release applies to the exact previously admitted event only.
extension MacSeatAtClose {
    static func otherCoinsFull(_ messages: [Self], slots: Int) -> [Bool] {
        var held = [String: String]()
        var decisions = [Bool]()
        var stamp = (-1, -1)
        for item in messages {
            let current = (item.time, item.kind.rawValue)
            precondition(stamp <= current)
            stamp = current
            switch item.kind {
            case .release:
                if held[item.symbol] == item.event { held[item.symbol] = nil }
            case .quote:
                if held[item.symbol] == nil && held.count < slots { held[item.symbol] = item.event }
            case .query:
                decisions.append(held.count == slots && held[item.symbol] == nil)
            }
        }
        return decisions
    }
}

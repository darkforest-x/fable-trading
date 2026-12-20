import Foundation

// Offline check at a completed delayed quote. No exit or performance fields.
struct MacPeerLead: Decodable {
    let incumbent, candidate: Int
    let marks: [String]?

    var keep: Bool {
        precondition(abs(incumbent) == 1 && abs(candidate) == 1)
        if incumbent != candidate { return true }
        guard let marks, marks.count == 4 else { return false }
        let prices = marks.map { Decimal(string: $0, locale: Locale(identifier: "en_US_POSIX"))! }
        precondition(prices.allSatisfy { $0 > 0 })
        let old = prices[1] * prices[2]
        let new = prices[3] * prices[0]
        return candidate == 1 ? new > old : new < old
    }
}

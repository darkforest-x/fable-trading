// Research only. No order details or outcomes reach this observer.
struct MacM3Onset: Decodable {
    let ready, signal, direction: Int
    let clock: Int?
    let previous: String?
    let vote: String

    var invite: Bool {
        let step = 900_000
        precondition(abs(direction) == 1)
        guard let clock else {
            precondition(signal < ready + step && previous == nil)
            return false
        }
        precondition(clock > ready && (clock - ready) % step == 0)
        precondition(clock <= signal && signal < clock + step)
        precondition((clock == ready + step) == (previous == nil))
        return previous == "." && vote == (direction > 0 ? "+" : "-")
    }
}

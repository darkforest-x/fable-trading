// Research only. The Monday range and the M15 V3 plan are immutable at decision time.
struct MacMiddleMonday: Decodable {
    let mondayReady, decision: Int
    let mondayHigh, target: Double

    var eligible: Bool {
        mondayReady <= decision && mondayHigh > 0 && target == mondayHigh
    }
}

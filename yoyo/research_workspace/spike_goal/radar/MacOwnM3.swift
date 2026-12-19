// Offline input is the symbol's last closed weekly M15 state, never a stale alert.
import Foundation

struct MacOwnM3: Decodable {
    let signal, ready, direction: Int
    let clock: Int?
    let vote: String
    static let quarter = 900_000

    var eligible: Bool {
        precondition(abs(direction) == 1)
        guard let clock else {
            precondition(signal < ready + Self.quarter && vote == ".")
            return true
        }
        precondition(clock > ready && clock <= signal && signal < clock + Self.quarter)
        precondition((clock - ready) % Self.quarter == 0)
        switch vote {
        case "+": return direction == 1
        case "-": return direction == -1
        case ".": return true
        default: preconditionFailure("Unknown M3 state")
        }
    }
}

import Foundation

// Exactly 24h of completed M5 returns including the current signal close.
struct MacVolatilityExpansion: Decodable {
    let closes: [Double]

    var eligible: Bool {
        guard closes.count == 289, closes.allSatisfy({ $0.isFinite && $0 > 0 }) else {
            return false
        }
        var past = 0.0, hour = 0.0
        for i in 1..<closes.count {
            let r = log(closes[i] / closes[i - 1])
            if i <= 276 { past += r * r } else { hour += r * r }
        }
        return hour * 23 > past
    }
}

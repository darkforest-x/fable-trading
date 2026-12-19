import Foundation

// Use only bars in [origin, signal). Keep the subtraction centered at the
// signal price so flat bars exactly at that price cannot create a crossover.
struct MacOriginVWAP: Decodable {
    struct Request: Decodable {
        let begin, end, side: Int
    }

    let high, low, close, volume: [Double]
    let requests: [Request]

    var decisions: [Bool] {
        precondition(high.count == close.count && low.count == close.count && volume.count == close.count)
        return requests.map { row in
            precondition(row.begin >= 0 && row.begin < row.end && row.end <= close.count && abs(row.side) == 1)
            let price = close[row.end - 1]
            var balance = 0.0
            for k in row.begin..<row.end {
                let displacement = (price - high[k]) + (price - low[k]) + (price - close[k])
                balance += displacement * volume[k]
            }
            return Double(row.side) * balance > 0
        }
    }
}

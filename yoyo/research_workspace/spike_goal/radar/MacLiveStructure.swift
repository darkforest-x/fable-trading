// Offline observer. No price path, future exit or cash position is supplied.
import Foundation

struct MacLiveStructure {
    struct Update: Decodable {
        let time: Int
        let kind: Int // 0 retirement, 1 V3 signal, 2 V4.2 quote
        let event, symbol: String
        let side: Int
    }

    private var active = [String: Update]()
    private var previous: (Int, Int)?

    mutating func consume(_ row: Update) -> Bool? {
        if let previous {
            precondition(previous <= (row.time, row.kind))
        }
        previous = (row.time, row.kind)
        precondition(abs(row.side) == 1)
        switch row.kind {
        case 0:
            let prior = active.removeValue(forKey: row.event)
            precondition(prior?.symbol == row.symbol && prior?.side == row.side)
        case 1:
            return active.values.contains {
                $0.time < row.time && $0.symbol == row.symbol &&
                $0.side == row.side && $0.event != row.event
            }
        case 2:
            precondition(active[row.event] == nil)
            active[row.event] = row
        default:
            preconditionFailure("Unknown observation")
        }
        return nil
    }
}

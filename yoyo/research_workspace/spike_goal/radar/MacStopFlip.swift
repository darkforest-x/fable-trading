// Offline only. Query batches precede any final receipts at the same close.
struct MacStopFlip {
    struct Batch: Decodable {
        let time, kind: Int
        let scope: String
        let sides: [Int]
        let stops: [Bool]?
    }

    private var directions = [String: Int]()
    private var previous: (Int, Int, String)?

    mutating func observe(_ batch: Batch) -> [Bool] {
        let stamp = (batch.time, batch.kind, batch.scope)
        if let previous { precondition(previous < stamp) }
        previous = stamp
        let direction = directions.removeValue(forKey: batch.scope)
        precondition(!batch.sides.isEmpty && batch.sides.allSatisfy { $0 == 1 || $0 == -1 })
        if batch.kind == 0 {
            precondition(batch.stops == nil)
            return batch.sides.map { direction == -$0 }
        }
        precondition(batch.kind == 1 && batch.stops?.count == batch.sides.count)
        if batch.stops!.allSatisfy({ $0 }) && Set(batch.sides).count == 1 {
            directions[batch.scope] = batch.sides[0]
        }
        return []
    }
}

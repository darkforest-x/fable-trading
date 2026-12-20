import Foundation

// Offline only. Consume the previous calendar batch even when no price qualifies.
@main
struct MacCalendarReclaim: Decodable {
    let time, kind: Int
    let scope: String
    let sides: [Int]
    let stops: [Bool]?
    let entries: [Double]?
    let close: Double?

    static func main() throws {
        let data = FileHandle.standardInput.readDataToEndOfFile()
        let rows = try JSONDecoder().decode([MacCalendarReclaim].self, from: data)
        var pending = [String: MacCalendarReclaim]()
        var flags = [Bool]()
        var previous: (Int, Int, String)?
        for row in rows {
            let stamp = (row.time, row.kind, row.scope)
            if let previous { precondition(previous < stamp) }
            previous = stamp
            let prior = pending.removeValue(forKey: row.scope)
            if row.kind == 1 {
                pending[row.scope] = row
                continue
            }
            for side in row.sides {
                guard let parent = prior, let stops = parent.stops, let prices = parent.entries,
                      let close = row.close, parent.time < row.time else {
                    flags.append(false)
                    continue
                }
                precondition(stops.count == prices.count && prices.count == parent.sides.count)
                flags.append(stops.allSatisfy { $0 } && parent.sides.allSatisfy { $0 == side }
                    && prices.allSatisfy { side == 1 ? close > $0 : close < $0 })
            }
        }
        FileHandle.standardOutput.write(try JSONEncoder().encode(flags))
    }
}

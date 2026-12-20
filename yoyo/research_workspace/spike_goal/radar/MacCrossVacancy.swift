import Foundation

// No future release time, profit, or mark is visible when deciding on a quote.
@main
struct MacCrossVacancy: Decodable {
    let event, symbol: String
    let kind: Int
    let payer: Bool

    static func main() throws {
        let input = FileHandle.standardInput.readDataToEndOfFile()
        let events = try JSONDecoder().decode([MacCrossVacancy].self, from: input)
        var held = [String: String]()
        var states = [String]()
        for row in events {
            if row.kind == 0 {
                if held[row.symbol] == row.event { held.removeValue(forKey: row.symbol) }
                continue
            }
            precondition(row.kind == 1)
            if row.event.hasPrefix("WeekCross/") && !held.isEmpty {
                states.append("withheld")
            } else if held[row.symbol] != nil {
                states.append("symbol")
            } else if held.count == 2 {
                states.append("capacity")
            } else {
                held[row.symbol] = row.event
                states.append(row.payer ? "funded" : "virtual")
            }
        }
        FileHandle.standardOutput.write(try JSONEncoder().encode(states))
    }
}

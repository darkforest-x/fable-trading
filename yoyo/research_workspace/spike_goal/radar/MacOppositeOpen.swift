import Foundation

// Entries have no release field. Apply only releases already seen in the stream.
@main
struct MacOppositeOpen: Decodable {
    let key, symbol: String
    let side, kind, time: Int

    static func main() throws {
        let data = FileHandle.standardInput.readDataToEndOfFile()
        let messages = try JSONDecoder().decode([MacOppositeOpen].self, from: data)
        var live = [String: [String: Int]]()
        var answers = [[String]]()
        var last = (-1, -1)
        for m in messages {
            precondition(last <= (m.time, m.kind))
            last = (m.time, m.kind)
            switch m.kind {
            case 0:
                let side = live[m.symbol]?.removeValue(forKey: m.key)
                precondition(side == m.side)
            case 1:
                precondition(live[m.symbol]?[m.key] == nil)
                live[m.symbol, default: [:]][m.key] = m.side
            default:
                precondition(m.kind == 2)
                let ids = live[m.symbol, default: [:]].compactMap { $0.value == -m.side ? $0.key : nil }
                answers.append(ids.sorted())
            }
        }
        FileHandle.standardOutput.write(try JSONEncoder().encode(answers))
    }
}

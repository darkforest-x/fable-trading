import Foundation

@main
struct MacBTCDirection {
    struct Observation: Decodable {
        let before, at: Double
        let start, signal, quote: Int64
        let payer: Bool
        let side: Int
        var drop: Bool {
            precondition(signal - start == 86400000 && quote - signal == 300000)
            precondition(side == -1 || side == 1)
            return payer && (side == 1 ? at < before : at > before)
        }
    }

    static func main() throws {
        let data = FileHandle.standardInput.readDataToEndOfFile()
        let rows = try JSONDecoder().decode([Observation].self, from: data)
        FileHandle.standardOutput.write(try JSONEncoder().encode(rows.map { $0.drop }))
    }
}

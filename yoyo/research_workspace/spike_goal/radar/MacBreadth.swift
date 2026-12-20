import Foundation

@main
struct MacBreadth {
    struct Panel: Decodable {
        let start, signal, quote: Int64
        let symbol: String
        let side: Int
        let payer: Bool
        let endpoints: [String: [Double]]

        var drop: Bool {
            precondition(signal - start == 86400000 && quote - signal == 300000)
            precondition(abs(side) == 1 && endpoints[symbol] != nil)
            var balance = 0
            for (name, pair) in endpoints where name != symbol {
                precondition(pair.count == 2 && pair[0] > 0 && pair[1] > 0)
                if pair[1] > pair[0] { balance += 1 }
                if pair[1] < pair[0] { balance -= 1 }
            }
            return payer && side * balance < 0
        }
    }

    static func main() throws {
        let data = FileHandle.standardInput.readDataToEndOfFile()
        let rows = try JSONDecoder().decode([Panel].self, from: data)
        FileHandle.standardOutput.write(try JSONEncoder().encode(rows.map { $0.drop }))
    }
}

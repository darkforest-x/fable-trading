import Foundation

// Signed change across two strictly earlier, already settled closes.
@main
struct MacSettledReturn: Decodable {
    let signal, start, settlement, side: Int
    let first, last, rate: Double

    var keep: Bool {
        precondition(start < settlement && settlement < signal && abs(side) == 1)
        let change = last - first
        let charge = last * rate
        return side == 1 ? change > charge : change < charge
    }

    static func main() throws {
        let data = FileHandle.standardInput.readDataToEndOfFile()
        let rows = try JSONDecoder().decode([MacSettledReturn].self, from: data)
        FileHandle.standardOutput.write(try JSONEncoder().encode(rows.map { $0.keep }))
    }
}

import Foundation

// The five-minute confirmation belongs to the UTC day of its opening time.
@main
struct MacDayReentry: Decodable {
    let signal, end, side: Int
    let low, high: Double?
    let prior, close: Double

    var invite: Bool {
        precondition(signal % 300000 == 0 && abs(side) == 1)
        precondition(end % 86400000 == 0 && end < signal && signal <= end + 86400000)
        guard let low, let high else { return false }
        precondition(low > 0 && low <= high)
        if side == 1 { return prior < low && close > low }
        return prior > high && close < high
    }

    static func main() throws {
        let data = FileHandle.standardInput.readDataToEndOfFile()
        let rows = try JSONDecoder().decode([MacDayReentry].self, from: data)
        FileHandle.standardOutput.write(try JSONEncoder().encode(rows.map { $0.invite }))
    }
}

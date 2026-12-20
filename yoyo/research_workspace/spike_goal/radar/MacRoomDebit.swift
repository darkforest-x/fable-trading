import Foundation

// A single previously observed adverse per-unit funding charge, without future credits.
@main
struct MacRoomDebit: Decodable {
    let side, signal, settlement: Int
    let price, first, protection, maker, taker, slip, rate: String
    let same: Bool

    var keep: Bool {
        precondition(signal > settlement && abs(side) == 1)
        let values = [price, first, protection, maker, taker, slip, rate].map {
            Decimal(string: $0, locale: Locale(identifier: "en_US_POSIX"))!
        }
        let entry = values[0]
        let target = values[1]
        let second = same ? target : values[2]
        let market = values[4] + values[5]
        let change = Decimal(side) * ((target - entry) + (second - entry))
        let exits = target * values[3] + second * (same ? values[3] : market)
        let adverse = max(Decimal.zero, Decimal(side) * values[6])
        return change > 2 * entry * (market + adverse) + exits
    }

    static func main() throws {
        let data = FileHandle.standardInput.readDataToEndOfFile()
        let rows = try JSONDecoder().decode([MacRoomDebit].self, from: data)
        FileHandle.standardOutput.write(try JSONEncoder().encode(rows.map { $0.keep }))
    }
}

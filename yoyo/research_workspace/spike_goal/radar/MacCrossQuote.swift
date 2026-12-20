import Foundation

// The unslipped quote is known only after the original five-minute delay.
@main
struct MacCrossQuote: Decodable {
    let signal, time, side: Int
    let reference, price: Double

    var keep: Bool {
        precondition(time - signal == 300_000 && reference > 0 && price > 0)
        return side == 1 ? price > reference : side == -1 && price < reference
    }

    static func main() throws {
        let input = FileHandle.standardInput.readDataToEndOfFile()
        let quotes = try JSONDecoder().decode([MacCrossQuote].self, from: input)
        FileHandle.standardOutput.write(try JSONEncoder().encode(quotes.map { $0.keep }))
    }
}

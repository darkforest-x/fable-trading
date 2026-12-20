import Foundation

// Offline native confirmations only. The subsequent quote is never passed in.
@main
struct MacWeekCross: Decodable {
    let signal, boundary, side: Int
    let reference: Double?
    let prior, close: Double

    var invite: Bool {
        guard signal > boundary, let reference, reference > 0 else { return false }
        if side == 1 { return prior <= reference && close > reference }
        return side == -1 && prior >= reference && close < reference
    }

    static func main() throws {
        let rows = try JSONDecoder().decode([MacWeekCross].self, from: FileHandle.standardInput.readDataToEndOfFile())
        FileHandle.standardOutput.write(try JSONEncoder().encode(rows.map { $0.invite }))
    }
}

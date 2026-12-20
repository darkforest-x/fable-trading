import Foundation

// Offline opportunity counts. No outcome, sampled control, or cutoff is an input.
@main
struct MacPastSupport: Decodable {
    let quote, expiry: Int
    let candidates: [Int]

    static func main() throws {
        let data = FileHandle.standardInput.readDataToEndOfFile()
        let rows = try JSONDecoder().decode([MacPastSupport].self, from: data)
        let counts = rows.map { row in
            let horizon = row.expiry - row.quote
            precondition(horizon > 0 && Set(row.candidates).count == row.candidates.count)
            return row.candidates.filter { time in
                time >= row.quote - 30 * 86_400_000 && time + horizon < row.quote
            }.count
        }
        FileHandle.standardOutput.write(try JSONEncoder().encode(counts))
    }
}

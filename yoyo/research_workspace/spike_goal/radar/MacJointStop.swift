import Foundation

// Exact decimal-grid comparison at two common, strictly ordered historical closes.
@main
struct MacJointStop: Decodable {
    let side, stop: Int64
    let prices: [Int64]

    func touches(_ i: Int, _ j: Int) -> Bool {
        let moved = Int128(prices[j]) * Int128(prices.last!)
        let bound = Int128(stop) * Int128(prices[i])
        return side == 1 ? moved <= bound : moved >= bound
    }

    static func witness(_ pair: [MacJointStop]) -> [Int] {
        precondition(pair.count == 2)
        for item in pair {
            precondition(item.prices.count == 289 && abs(item.side) == 1 && item.stop > 0)
            precondition(item.prices.allSatisfy { $0 > 0 })
        }
        for j in 1..<289 {
            for i in 0..<j where pair[0].touches(i, j) && pair[1].touches(i, j) {
                return [i, j]
            }
        }
        return []
    }

    static func main() throws {
        let data = FileHandle.standardInput.readDataToEndOfFile()
        let pairs = try JSONDecoder().decode([[MacJointStop]].self, from: data)
        FileHandle.standardOutput.write(try JSONEncoder().encode(pairs.map(witness)))
    }
}

import Foundation

@main
struct MacFirstSpan {
    struct Check: Decodable {
        let low, high, price, stop, target: Double
        let side: Int

        var reason: String {
            precondition(side == 1 || side == -1)
            precondition(low > 0 && low <= price && price <= high && stop > 0 && target > 0)
            precondition(side == 1 ? stop < price && price < target : target < price && price < stop)
            let stopReached = side == 1 ? low <= stop : high >= stop
            let targetReached = side == 1 ? high >= target : low <= target
            if stopReached { return targetReached ? "both" : "stop" }
            return targetReached ? "target" : "clear"
        }
    }

    static func main() throws {
        let data = FileHandle.standardInput.readDataToEndOfFile()
        let checks = try JSONDecoder().decode([Check].self, from: data)
        FileHandle.standardOutput.write(try JSONEncoder().encode(checks.map { $0.reason }))
    }
}

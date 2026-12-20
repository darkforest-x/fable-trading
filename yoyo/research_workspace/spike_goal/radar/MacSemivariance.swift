import Foundation

@main
struct MacSemivariance {
    struct Observation: Decodable {
        let prices: [Double]
        let start, signal, quote: Int64
        let side: Int
        let payer: Bool

        func evaluate() -> Decision {
            precondition(prices.count == 289 && side * side == 1)
            precondition(prices.allSatisfy { $0.isFinite && $0 > 0 })
            precondition(signal - start == 86400000 && quote - signal == 300000 && quote % 300000 == 0)
            var favorable = 0.0, adverse = 0.0
            for (a, b) in zip(prices, prices.dropFirst()) {
                let move = Double(side) * (log(b) - log(a))
                if move > 0 {
                    favorable += move * move
                } else if move < 0 {
                    adverse += move * move
                }
            }
            return Decision(favorable: favorable, adverse: adverse,
                            opposite: adverse > favorable, drop: payer && adverse > favorable)
        }
    }

    struct Decision: Encodable {
        let favorable, adverse: Double
        let opposite, drop: Bool
    }

    static func main() throws {
        let data = FileHandle.standardInput.readDataToEndOfFile()
        let rows = try JSONDecoder().decode([Observation].self, from: data)
        FileHandle.standardOutput.write(try JSONEncoder().encode(rows.map { $0.evaluate() }))
    }
}

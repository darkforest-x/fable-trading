import Foundation

// Test the confirmed ratio against every preceding close without dividing.
// A tie disqualifies both directions. No quote or exit field is accepted as input.
@main
struct MacRelativeBreak: Decodable {
    let side: Int
    let local, btc: [UInt64]

    var invite: Bool {
        guard side == 1 || side == -1, local.count == 289, btc.count == 289,
              local.allSatisfy({ $0 > 0 }), btc.allSatisfy({ $0 > 0 }) else { return false }
        for i in 0..<288 {
            let here = local[288].multipliedFullWidth(by: btc[i])
            let prior = local[i].multipliedFullWidth(by: btc[288])
            if side == 1 ? here <= prior : here >= prior { return false }
        }
        return true
    }

    static func main() throws {
        let data = FileHandle.standardInput.readDataToEndOfFile()
        let rows = try JSONDecoder().decode([Self].self, from: data)
        FileHandle.standardOutput.write(try JSONEncoder().encode(rows.map { $0.invite }))
    }
}

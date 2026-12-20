import Foundation

// Offline observer of ordered native releases and quotes. No future legs or PnL.
@main
struct MacSecondVolume: Decodable {
    let event, symbol: String
    let bid, paid, refused: Bool
    let volume: [Double]

    static func main() throws {
        let bytes = FileHandle.standardInput.readDataToEndOfFile()
        let messages = try JSONDecoder().decode([MacSecondVolume].self, from: bytes)
        var seats = [String: MacSecondVolume]()
        var result = [[String]]()
        for row in messages {
            if !row.bid {
                if seats[row.symbol]?.event == row.event { seats[row.symbol] = nil }
                continue
            }
            var peer = ""
            let status: String
            if seats[row.symbol] != nil {
                status = "symbol"
            } else if seats.count == 2 {
                status = "capacity"
            } else if !row.paid {
                status = "virtual"
            } else {
                peer = seats.values.first(where: { $0.paid })?.event ?? ""
                precondition(row.volume.count == 2 && row.volume.allSatisfy { $0 >= 0 && $0.isFinite })
                if !peer.isEmpty && row.volume[0] >= row.volume[1] {
                    status = "filtered"
                } else {
                    status = row.refused ? "budget" : "funded"
                }
            }
            if status == "virtual" || status == "funded" { seats[row.symbol] = row }
            result.append([status, peer])
        }
        FileHandle.standardOutput.write(try JSONEncoder().encode(result))
    }
}

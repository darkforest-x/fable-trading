import Foundation

struct MacVirtualPriorityUpdate: Decodable {
    let time: Int
    let kind: Int
    let event: String
    let symbol: String
    let score: Int
    let payer: Bool
}

struct MacVirtualPriorityDecision: Encodable {
    let event: String
    let status: String
    let evicted: String
}

private struct MacVirtualPrioritySeat {
    let event: String
    let symbol: String
    let score: Int
    let payer: Bool
    let acceptedIndex: Int
}

@main
enum MacVirtualPriority {
    static func decide(_ updates: [MacVirtualPriorityUpdate]) -> [MacVirtualPriorityDecision] {
        var seats: [MacVirtualPrioritySeat] = []
        var decisions: [MacVirtualPriorityDecision] = []

        for (inputIndex, update) in updates.enumerated() {
            if update.kind == 0 {
                if let seatIndex = seats.firstIndex(where: {
                    $0.symbol == update.symbol && $0.event == update.event
                }) {
                    seats.remove(at: seatIndex)
                }
                continue
            }

            guard update.kind == 1 else { continue }

            if seats.contains(where: { $0.symbol == update.symbol }) {
                decisions.append(.init(event: update.event, status: "symbol", evicted: ""))
                continue
            }

            if seats.count < 2 {
                seats.append(.init(
                    event: update.event,
                    symbol: update.symbol,
                    score: update.score,
                    payer: update.payer,
                    acceptedIndex: inputIndex
                ))
                decisions.append(.init(
                    event: update.event,
                    status: update.payer ? "funded" : "virtual",
                    evicted: ""
                ))
                continue
            }

            guard update.payer else {
                decisions.append(.init(event: update.event, status: "capacity", evicted: ""))
                continue
            }

            let virtualIndices = seats.indices.filter { !seats[$0].payer }
            guard let lowestVirtualScore = virtualIndices.map({ seats[$0].score }).min(),
                  update.score > lowestVirtualScore else {
                decisions.append(.init(event: update.event, status: "capacity", evicted: ""))
                continue
            }

            let evictionIndex = virtualIndices
                .filter { seats[$0].score == lowestVirtualScore }
                .max { seats[$0].acceptedIndex < seats[$1].acceptedIndex }!
            let evictedEvent = seats[evictionIndex].event
            seats.remove(at: evictionIndex)
            seats.append(.init(
                event: update.event,
                symbol: update.symbol,
                score: update.score,
                payer: true,
                acceptedIndex: inputIndex
            ))
            decisions.append(.init(event: update.event, status: "funded", evicted: evictedEvent))
        }

        return decisions
    }

    static func main() {
        do {
            let input = FileHandle.standardInput.readDataToEndOfFile()
            let updates = try JSONDecoder().decode([MacVirtualPriorityUpdate].self, from: input)
            let output = try JSONEncoder().encode(decide(updates))
            FileHandle.standardOutput.write(output)
            FileHandle.standardOutput.write(Data("\n".utf8))
        } catch {
            let message = "MacVirtualPriority input error: \(error)\n"
            FileHandle.standardError.write(Data(message.utf8))
            exit(EXIT_FAILURE)
        }
    }
}

import Foundation

struct MacCellHistoryEvent: Decodable {
    let time: Int
    let event: String
    let symbol: String
    let model: String
    let side: Int
    let net: Double?
    let payer: Bool?
}

struct MacCellHistoryResult: Encodable, Equatable {
    let prior: [String]
    let settled: Int
    let drop: Bool
}

private struct MacCellHistoryKey: Hashable {
    let symbol: String
    let model: String
    let side: Int
}

private struct MacCellHistoryPlan {
    let event: String
    let net: Double
}

private struct MacCellHistoryCell {
    let time: Int
    let plans: [MacCellHistoryPlan]
}

@main
enum MacCellHistory {
    static func history(_ events: [MacCellHistoryEvent]) -> [String: MacCellHistoryResult] {
        let ordered = events.sorted { $0.time < $1.time }
        var latest: [MacCellHistoryKey: MacCellHistoryCell] = [:]
        var output: [String: MacCellHistoryResult] = [:]
        var start = 0

        while start < ordered.count {
            let time = ordered[start].time
            var end = start + 1
            while end < ordered.count && ordered[end].time == time {
                end += 1
            }

            var settlements: [MacCellHistoryKey: [MacCellHistoryPlan]] = [:]
            for item in ordered[start..<end] {
                let key = MacCellHistoryKey(symbol: item.symbol, model: item.model, side: item.side)
                guard let net = item.net else {
                    if let priorCell = latest[key] {
                        let prior = priorCell.plans.map(\.event).sorted()
                        output[item.event] = MacCellHistoryResult(
                            prior: prior,
                            settled: priorCell.time,
                            drop: (item.payer ?? false) && priorCell.plans.allSatisfy { $0.net < 0 }
                        )
                    } else {
                        output[item.event] = MacCellHistoryResult(prior: [], settled: 0, drop: false)
                    }
                    continue
                }

                settlements[key, default: []].append(MacCellHistoryPlan(event: item.event, net: net))
            }

            for (key, plans) in settlements {
                latest[key] = MacCellHistoryCell(time: time, plans: plans)
            }
            start = end
        }

        return output
    }

    static func main() {
        do {
            let input = FileHandle.standardInput.readDataToEndOfFile()
            let events = try JSONDecoder().decode([MacCellHistoryEvent].self, from: input)
            let output = try JSONEncoder().encode(history(events))
            FileHandle.standardOutput.write(output)
            FileHandle.standardOutput.write(Data("\n".utf8))
        } catch {
            let message = "MacCellHistory input error: \(error)\n"
            FileHandle.standardError.write(Data(message.utf8))
            exit(EXIT_FAILURE)
        }
    }
}

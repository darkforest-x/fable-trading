// Offline only. Compare complete confirmation batches before consulting any allocation.
import Foundation

@main
struct MacFamilyFirst {
    struct Plan: Decodable {
        let key, family: String
        let score: Double
    }
    struct Batch: Decodable {
        let time: Int
        let scope: String
        let ready: Bool
        let rows: [Plan]
    }

    static func main() throws {
        let data = FileHandle.standardInput.readDataToEndOfFile()
        let batches = try JSONDecoder().decode([Batch].self, from: data)
        var anchors = [String: Set<String>]()
        var last = [String: Int]()
        var spent = Set<String>()
        var picked = [String]()
        for batch in batches where batch.ready {
            let scope = batch.scope
            precondition(!batch.rows.isEmpty && batch.time > (last[scope] ?? -1))
            last[scope] = batch.time
            guard let first = anchors[scope] else {
                anchors[scope] = Set(batch.rows.map(\.family))
                continue
            }
            if spent.contains(scope) { continue }
            let fresh = batch.rows.filter { !first.contains($0.family) }
            guard let winner = fresh.sorted(by: {
                $0.score == $1.score ? $0.key < $1.key : $0.score > $1.score
            }).first else { continue }
            picked.append(winner.key)
            spent.insert(scope)
        }
        FileHandle.standardOutput.write(try JSONEncoder().encode(picked))
    }
}

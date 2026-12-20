// Offline diagnostics on a single completed admission batch. No future receipts.
enum MacTargetDistance {
    struct Position: Decodable {
        let side, halves: Int
        let units, mark, stop, first: Double
    }

    struct Snapshot: Decodable {
        let equity, peak, exitCost, limit: Double
        let positions: [Position]
    }

    static func warnings(_ x: Snapshot) -> [Bool] {
        var remaining = x.equity
        var potential = x.equity
        for p in x.positions {
            precondition([1, 2].contains(p.halves) && abs(p.side) == 1)
            remaining += p.units * (Double(p.side) * (p.stop - p.mark) - x.exitCost * p.stop)
            if p.halves == 2 {
                potential += p.units * max(0, Double(p.side) * (p.first - p.mark))
            }
        }
        return [x.peak, max(x.peak, potential)].map { remaining <= (1 - x.limit) * $0 }
    }
}

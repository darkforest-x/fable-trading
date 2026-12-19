// Signal queries at a settlement timestamp precede publication of that rate.
struct MacPriorFunding {
    struct Update: Decodable {
        let time, kind: Int
        let symbol: String
        let rate: Double?
        let side: Int?
    }

    private var last = (-1, -1)
    private var funding = [String: (Int,Double)]()

    mutating func observe(_ row: Update) -> [Int]? {
        let stamp = (row.time, row.kind)
        precondition(last <= stamp)
        last = stamp
        if row.kind == 1 {
            precondition(row.rate!.isFinite)
            funding[row.symbol] = (row.time, row.rate!)
            return nil
        }
        precondition(row.kind == 0 && abs(row.side!) == 1)
        guard let (at, rate) = funding[row.symbol] else { return [0, 0] }
        precondition(at < row.time)
        return [at, Double(row.side!) * rate < 0 ? 1 : 0]
    }
}

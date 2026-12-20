/// A batch contains only independent economic representatives from this quote.
struct MacChartAgreement: Decodable {
    let time: Int64
    let symbol: String
    let side: Int
    let chart: Int

    struct Direction: Hashable {
        let symbol: String
        let side: Int
    }

    static func evaluate(_ batch: [Self]) -> [Bool] {
        var charts = [Direction: Set<Int>]()
        for quote in batch {
            precondition(quote.time == batch.first?.time && abs(quote.side) == 1 && quote.chart > 0)
            let key = Direction(symbol: quote.symbol, side: quote.side)
            charts[key, default: []].insert(quote.chart)
        }
        return batch.map { quote in
            let key = Direction(symbol: quote.symbol, side: quote.side)
            return (charts[key]?.count ?? 0) >= 2
        }
    }
}

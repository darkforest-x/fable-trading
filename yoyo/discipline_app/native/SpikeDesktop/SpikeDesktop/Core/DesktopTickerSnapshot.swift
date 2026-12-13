import Foundation

protocol DesktopTickerSource: Sendable {
    func localTickerInputs() async -> (DesktopTickerSnapshot, DesktopQuoteSnapshot)?
    func fetchOkxSwapTickers() async -> [String: OkxSwapTickerInfo]
}

struct DesktopChartTick {
    let symbol: String
    let price: Double
    let receivedMs: Double
}

/// Only the public quote fields of the monitor's existing compact MondayFib feed.
/// Its price is the live OKX candle1m close. Never use it to trigger a client alert.
struct DesktopQuoteSnapshot: Decodable {
    struct Stream: Decodable {
        let connected: Bool
        let last_message_ms: Double
    }

    struct Quote: Decodable {
        let symbol: String
        let price: Double
        let received_ms: Double
        let candle_ms: Double
        let stale: Bool
    }

    let now_ms: Double
    let stream: Stream
    let items: [Quote]

    /// The monitor reads its clock before it takes the book lock. A new trade
    /// in that gap is marked stale. Re-read once, never waive the stale flag.
    var racedWithUpdate: Bool {
        stream.connected && items.contains {
            $0.stale && $0.received_ms > now_ms && $0.received_ms - now_ms <= 250
        }
    }
}

/// A REST baseline supplies the rolling open and base volume that candle1m lacks.
/// The original ticker formulas are identical for both sources.
struct DesktopTickerSnapshot {
    struct Reference {
        let last: Double
        let open: Double
        let volume: Double
        let timestampMs: Double

        func ticker(_ symbol: String, price: Double) -> OkxSwapTickerInfo {
            OkxSwapTickerInfo(symbol: symbol, last: price,
                              turnover24hUsdt: price > 0 && volume > 0 ? volume * price : 0,
                              change24hPct: price > 0 && open > 0 ? (price / open - 1) * 100 : nil)
        }
    }

    let receivedAt: Date
    let references: [String: Reference]

    init(rows: [OkxTickerRow], receivedAt: Date) {
        self.receivedAt = receivedAt
        var parsed = [String: Reference]()
        for row in rows where row.instId.hasSuffix("-USDT-SWAP") {
            parsed[row.instId] = Reference(last: Double(row.last ?? "") ?? 0,
                                           open: Double(row.open24h ?? "") ?? 0,
                                           volume: Double(row.volCcy24h ?? "") ?? 0,
                                           timestampMs: Double(row.ts ?? "") ?? 0)
        }
        references = parsed
    }

    func isCurrent(at date: Date) -> Bool {
        (0..<60).contains(date.timeIntervalSince(receivedAt))
    }

    func directTickers() -> [String: OkxSwapTickerInfo] {
        var result = [String: OkxSwapTickerInfo]()
        for (symbol, ref) in references { result[symbol] = ref.ticker(symbol, price: ref.last) }
        return result
    }

    /// Reject a partial, stale or replayed stream as a unit. The server snapshots
    /// its clock just before locking the book, so allow small clock skew.
    func merging(_ feed: DesktopQuoteSnapshot, at date: Date,
                 latestChartTick: DesktopChartTick? = nil) -> [String: OkxSwapTickerInfo]? {
        let now = date.timeIntervalSince1970 * 1000
        guard isCurrent(at: date), feed.stream.connected, !feed.items.isEmpty,
              abs(now - feed.now_ms) <= 2_000,
              (-250...2_500).contains(feed.now_ms - feed.stream.last_message_ms) else { return nil }
        var result = [String: OkxSwapTickerInfo]()
        result.reserveCapacity(references.count)
        for row in feed.items {
            guard let ref = references[row.symbol], result[row.symbol] == nil,
                  !row.stale, row.price.isFinite, row.price > 0,
                  (-250...12_000).contains(now - row.received_ms),
                  (0...72_000).contains(row.received_ms - row.candle_ms) else { return nil }
            // A thin market may not have traded since the REST snapshot.
            var price = row.received_ms >= ref.timestampMs ? row.price : ref.last
            // A chart websocket update may have arrived during the loopback read.
            if let tick = latestChartTick, tick.symbol == row.symbol,
               tick.receivedMs > max(row.received_ms, ref.timestampMs), tick.receivedMs <= now {
                price = tick.price
            }
            result[row.symbol] = ref.ticker(row.symbol, price: price)
        }
        for (symbol, ref) in references where result[symbol] == nil {
            // OKX also reports zero-volume test contracts outside the live catalog.
            guard symbol.hasPrefix("TEST"), ref.volume == 0 else { return nil }
            result[symbol] = ref.ticker(symbol, price: ref.last)
        }
        return result
    }
}

import Foundation

/// A read-only window for a distant date. Never insert it into the live feed or its disk cache.
struct ChartHistoryWindow {
    let id = UUID()
    let bars: [Candle]

    static func containing(_ time: Double, in bars: [Candle], period: CandlePeriod) -> Candle? {
        guard let bar = bars.last(where: { $0.time <= time }),
              bar.isValid, time < bar.time + period.seconds else { return nil }
        return bar
    }

    /// Keep only the contiguous run around the requested candle. A gap must never
    /// masquerade as a match or compress the chart's time-based horizontal axis.
    static func covering(_ target: Double, in native: [Candle], period: CandlePeriod, now: Double) -> [Candle] {
        var unique: [Double: Candle] = [:]
        for bar in native where bar.isValid && bar.confirmed && bar.time + period.fetchSource.seconds <= now {
            unique[bar.time] = bar
        }
        let sorted = unique.values.sorted { $0.time < $1.time }
        let bars = CandleAggregator.aggregate(sorted, into: period).filter(\.confirmed)
        guard let index = bars.lastIndex(where: { $0.time <= target }),
              target < bars[index].time + period.seconds else { return [] }
        var lo = index, hi = index
        while lo > 0, bars[lo].time - bars[lo - 1].time == period.seconds { lo -= 1 }
        while hi + 1 < bars.count, bars[hi + 1].time - bars[hi].time == period.seconds { hi += 1 }
        return Array(bars[lo...hi])
    }
}

extension MonitorAPI {
    /// Look up the requested area directly, independent of its distance from the current price.
    func chartHistory(symbol: String, period: CandlePeriod, around target: Double) async -> [Candle] {
        let now = Date().timeIntervalSince1970
        guard target.isFinite, target > 0, target <= now, !Task.isCancelled else { return [] }
        let source = period.fetchSource
        let factor = Int(period.seconds / source.seconds)
        if let local: FullHistoryCandlesPayload = try? await get(
            "/api/full-history/candles",
            query: [
                URLQueryItem(name: "symbol", value: symbol),
                URLQueryItem(name: "period", value: source.rawValue),
                URLQueryItem(name: "around_ms", value: String(Int64(target * 1000))),
                URLQueryItem(name: "limit", value: String(900 * factor))
            ], timeout: 4
        ), local.source == "local_full_history", local.symbol == symbol, local.period == source.rawValue {
            let bars = ChartHistoryWindow.covering(target, in: local.candles, period: period, now: now)
            if !bars.isEmpty { return bars }
        }
        guard !Task.isCancelled else { return [] }
        let native = await fetchOkxHistoricalCandles(
            instId: symbol, period: source,
            startMs: Int64(max(0, target - period.seconds * 450) * 1000),
            endMs: Int64(min(now, target + period.seconds * 300) * 1000),
            maxPages: 4 * factor
        )
        return ChartHistoryWindow.covering(target, in: native, period: period, now: now)
    }
}

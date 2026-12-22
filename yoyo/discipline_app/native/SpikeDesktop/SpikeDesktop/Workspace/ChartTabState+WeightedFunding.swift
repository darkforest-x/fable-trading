import Foundation

extension ChartTabState {
    /// Build only from the chart's own market and closed replay horizon.
    /// Passing nil for a disabled/hidden indicator leaves the network idle.
    func weightedFundingQuery(source: WeightedFundingSource?,
                              access: WeightedFundingAccess) -> WeightedFundingQuery? {
        guard let source else { return nil }
        let period = effectivePeriod
        let replay = replayPayload != nil || (barReplayActive && !barReplayPicking)
        let close: Double?
        if replay || controller.historyWindow != nil {
            guard let last = visibleCandles.last else { return nil }
            close = last.time + period.seconds
        } else {
            guard repo.activeSymbol == symbol, repo.activePeriod == period, !repo.candles.isEmpty else { return nil }
            close = nil
        }
        return WeightedFundingQuery(
            source: source, symbol: replayPayload?.symbol ?? symbol, period: period,
            replayClose: close, credentialVersion: source == .coinGlass ? access.version : 0
        )
    }
}

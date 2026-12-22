import Foundation

/// Current chart observations and recorded simulation quotes are separate data products.
/// No account state, order actions, realized returns or alerts are exposed by this view.
enum PlaybookModelV6Engine {
    struct Quote: Decodable, Equatable {
        let symbol: String
        let model: String
        let long: Bool
        let time: Double
        let price: Double
        let funded: Bool
    }

    struct Archive: Decodable {
        let start: Double
        let end: Double
        let orders: [Quote]
    }

    static let archive: Archive? = {
        guard let url = Bundle.main.url(forResource: "MacV6Quotes", withExtension: "json"),
              let data = try? Data(contentsOf: url),
              let doc = try? JSONDecoder().decode(Archive.self, from: data),
              doc.start < doc.end,
              doc.orders.allSatisfy({ $0.price > 0 && $0.time >= doc.start && $0.time < doc.end })
        else { return nil }
        return doc
    }()

    static let bySymbol = Dictionary(grouping: archive?.orders ?? [], by: \.symbol)

    struct Mark: Equatable {
        let quote: Quote
        let bar: Int
    }

    /// Quote time is a close. At a boundary the mark belongs to the candle ending there.
    static func marks(symbol: String, period: CandlePeriod, bars: [Candle], cutoff: Double) -> [Mark] {
        guard let first = bars.first, let rows = bySymbol[symbol] else { return [] }
        let step = period.seconds
        return rows.compactMap { row in
            guard row.time > first.time, row.time <= cutoff else { return nil }
            var lo = 0, hi = bars.count
            while lo < hi {
                let mid = (lo + hi) / 2
                if bars[mid].time < row.time { lo = mid + 1 } else { hi = mid }
            }
            let bar = bars[lo - 1]
            guard bar.confirmed, bar.isValid, bar.time + step >= row.time, bar.time + step <= cutoff,
                  bar.low <= row.price, row.price <= bar.high else { return nil }
            return Mark(quote: row, bar: lo - 1)
        }
    }

    /// Preserve the selected engine's geometry and recognition state verbatim.
    /// Its historical win rate and plan actions do not describe V6 execution.
    static func chart(_ source: PlaybookModelV3Snapshot) -> PlaybookModelV3Snapshot {
        var radar = source.liveRadar
        radar?.tradePlan = nil
        return .init(fingerprint: "V6/" + source.fingerprint, rangeScope: source.rangeScope,
                     timeframeLabel: source.timeframeLabel, annotations: source.annotations, liveRadar: radar)
    }

    static func summary(_ radar: PlaybookV3LiveRadar?) -> String {
        guard let radar else { return "等待区间" }
        if radar.kind == .none { return radar.stage.rawValue }
        return "\(radar.kind.rawValue)  \(radar.stage.rawValue)"
    }

    static func preview(calendar: PlaybookV3LiveRadar?, structure: PlaybookV3LiveRadar?,
                        symbol: String, period: CandlePeriod, bars: [Candle], cutoff: Double) -> PlaybookModelV3Snapshot {
        let closed = bars.last { $0.confirmed && $0.isValid && $0.time + period.seconds <= cutoff }
        let time = closed.map { $0.time + period.seconds } ?? 0
        let left = closed == nil ? nil : calendar
        let right = closed == nil ? nil : structure
        let records = marks(symbol: symbol, period: period, bars: bars, cutoff: time)
        let info: String
        if archive == nil {
            info = "历史模拟记录不可用"
        } else if bySymbol[symbol] == nil {
            info = "本币无历史模拟记录"
        } else if records.isEmpty {
            info = "已载入 K 线内无模拟记录"
        } else {
            info = "已载入  \(records.count) 个候选  ·  \(records.filter { $0.quote.funded }.count) 笔模拟出资"
        }
        let radar = PlaybookV3LiveRadar(
            rangeKey: "V6/\(symbol)/\(Int(time))", rangeScope: .weeklyMonday,
            timeframeLabel: period.label, kind: .none, stage: .watching,
            badgeText: "M1–M4 观察", headline: "日历  ·  " + summary(left),
            triggerDetail: "结构  ·  " + summary(right), riskTargetDetail: info,
            warningNote: nil, factorTags: [], retestRemainingSec: nil, isLong: nil
        )
        return .init(fingerprint: "\(radar.rangeKey)/\(period.label)/\(radar.headline)/\(radar.triggerDetail)/\(info)",
                     rangeScope: .weeklyMonday, timeframeLabel: period.label,
                     annotations: [], liveRadar: radar)
    }
}

#if os(macOS)
extension ChartTabState {
    // The two-radar research summary is not a substitute for the native chart.
    var chartPlaybookSnapshot: PlaybookModelV3Snapshot {
        guard overlayConfig.showPlaybookModelsV6 else { return activePlaybookSnapshot }
        guard replayPayload == nil else { return .empty }
        let native = overlayConfig.v6Calendar ? playbookModelsV3 : playbookModelsV4
        return PlaybookModelV6Engine.chart(native)
    }
}
#endif

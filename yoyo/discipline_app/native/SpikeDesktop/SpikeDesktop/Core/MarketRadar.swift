import Foundation

/// Read-only observations. No order, alert or strategy settings are mutated.
struct RadarObservation: Identifiable, Equatable {
    let symbol: String
    let period: CandlePeriod
    let kind: PlaybookModelKind
    let stage: PlaybookLiveStage
    let isLong: Bool
    let score: Int?
    let clouds: [Int]
    let level: Double?
    let zoneLow: Double?
    let zoneHigh: Double?
    let lastClose: Double
    let movesBP: [Int]
    let time: Double
    let expires: Double?
    let hasGap: Bool
    let hasTrendline: Bool

    var evidence = RadarEvidence()
    var sourceID: String?
    var range: PlaybookV3MotherRange?
    var annotation: PlaybookV3Annotation?
    // A free-standing market read has no directional signal and never joins the scan.
    var overview = false

    var id: String {
        let origin = sourceID ?? "\(kind.rawValue)-\(time)"
        return "\(symbol)-\(period.rawValue)-\(origin)"
    }
    var alignment: Int { clouds.filter { $0 == (isLong ? 1 : -1) }.count }
    // Cloud contact is a separate observation, never inferred to be M3 or a confirmed setup.
    var cloudOnly: Bool { kind == .none && !overview }
    var reviewable: Bool { !overview && (stage == .watching || stage == .msbConfirmed) }

    // Only a priority for manual inspection. No cloud contact can qualify as a V3 signal.
    var canPrioritize: Bool {
        guard reviewable, !evidence.manualOnly else { return false }
        guard cloudOnly || kind == .m3a || kind == .m3b else { return true }
        return evidence.fan4 == 2 && evidence.fan1 == 2 && evidence.flip &&
            (1...2).contains(evidence.contacts ?? 0) && (evidence.returnVolumePct ?? 100) < 100 &&
            evidence.microBreak
    }

    static func ranked(_ lhs: Self, _ rhs: Self) -> Bool {
        func priority(_ x: Self) -> (Int, Int, Int, Int, Int, Double) {
            let stage = x.stage == .msbConfirmed ? 2 : x.cloudOnly ? 0 : x.reviewable ? 1 : -1
            let e = x.evidence
            let support = [e.fan4 == 2, e.fan1 == 2, e.flip, e.microBreak,
                           (1...2).contains(e.contacts ?? 0), (e.returnVolumePct ?? 100) < 100]
                .filter { $0 }.count
            return (x.canPrioritize ? 1 : 0, stage, x.score ?? 0, support, x.alignment, x.time)
        }
        return priority(lhs) > priority(rhs)
    }
}

/// A successful evaluation can have no observation. Keep the directions for pinned symbols.
struct RadarInspection {
    let rows: [RadarObservation]
    let clouds: [Int]
    // Keep the exact closed candles used for the scan, in memory only.
    var frames: [[Candle]] = []
    var range: PlaybookV3MotherRange?

    func focus(_ symbol: String) -> RadarObservation? {
        guard frames.count == MarketRadar.periods.count, frames.allSatisfy({ $0.count >= 2 }),
              let last = frames.last?.last, rows.allSatisfy({ $0.symbol == symbol }) else { return nil }
        if let row = RadarReview.candidates(rows).first { return row }
        let moves = frames.map { bars in
            let n = bars.count
            return Int((10000 * (bars[n-1].close / bars[n-2].close - 1)).rounded().clampedBP)
        }
        return RadarObservation(symbol: symbol, period: range?.scope == .monthlyFirstWeek ? .h12 : .h1,
            kind: .none, stage: .watching, isLong: false, score: nil, clouds: clouds, level: nil,
            zoneLow: nil, zoneHigh: nil, lastClose: last.close, movesBP: moves, time: last.time,
            expires: nil, hasGap: false, hasTrendline: false, range: range, overview: true)
    }
}

enum MarketRadar {
    static let periods: [CandlePeriod] = [.h12, .h4, .h1, .m15]
    static let pinned = ["BTC-USDT-SWAP", "ETH-USDT-SWAP"]

    /// Priority affects latency only. Even a symbol absent from the screener gets a candle check.
    static func ranking(_ symbols: [String], entries: [String: WatchlistScreenerEntry],
                        quotes: [String: Double], building: Bool) -> [String] {
        var seen = Set(pinned)
        let rows = symbols.compactMap { raw -> (String, Int, Int, Int)? in
            let symbol = raw.uppercased()
            guard !symbol.isEmpty, seen.insert(symbol).inserted else { return nil }
            guard let e = entries[symbol] else { return (symbol, -1, 0, 0) }
            let aligned = e.c12 != 0 && e.c12 == e.c4
            // The server summary is only a work queue. It can include last week's trigger.
            guard let setup = building ? nil : e.pv3 else {
                return (symbol, 0, aligned ? (e.c1 == e.c4 ? 2 : 1) : 0, 0)
            }
            let inZone: Bool
            if let price = quotes[symbol], let low = setup.zoneLow, let high = setup.zoneHigh {
                inZone = price > 0 && price >= low && price <= high
            } else { inZone = false }
            let state = setup.stage == "msb_wait" ? (inZone ? 4 : 3) : setup.stage == "watching" ? 2 : 1
            return (symbol, state, aligned && (setup.isLong ? 1 : -1) == e.c4 ? 1 : 0, setup.score)
        }
        return pinned + rows.sorted { ($0.1, $0.2, $0.3) > ($1.1, $1.2, $1.3) }.map(\.0)
    }

    /// Reject an incomplete latest bucket, bad OHLC or a gap inside the required warm-up.
    static func closed(_ raw: [Candle], _ period: CandlePeriod, at cut: Double) -> [Candle]? {
        let step = period.seconds
        let end = floor(cut / step) * step
        let bars = raw.filter { $0.confirmed && $0.isValid && $0.time + step <= end }
            .sorted { $0.time < $1.time }
        guard let last = bars.last, last.time == end - step else { return nil }
        var start = bars.count - 1
        while start > 0 && bars[start].time - bars[start - 1].time == step { start -= 1 }
        guard bars.count - start >= 50 else { return nil }
        return Array(bars[start...])
    }

    static func cloud(_ bars: [Candle], _ period: CandlePeriod) -> Int {
        guard bars.count >= 50,
              let fast = ComputedIndicators.computeEMA(candles: bars, period: 20, step: period.seconds).last ?? nil,
              let slow = ComputedIndicators.computeEMA(candles: bars, period: 50, step: period.seconds).last ?? nil
        else { return 0 }
        return fast >= slow ? 1 : -1
    }

    static func useful(stage: PlaybookLiveStage, live: Bool, expired: Bool,
                       deadline: Double?, projected: Bool, at cut: Double) -> Bool {
        guard live, !expired else { return false }
        switch stage {
        case .watching, .msbConfirmed: return deadline.map { $0 > cut } ?? true
        case .active: return projected
        default: return false
        }
    }

    /// The watch-only condition is independent of the model classifier. The last
    /// closed hourly bar must reach its own EMA band from the trend side.
    static func cloudRetest(_ hours: [Candle], directions: [Int]) -> (low: Double, high: Double)? {
        guard directions.count == 4, (directions[0] == 1 || directions[0] == -1),
              directions[0] == directions[1], directions[1] == directions[2],
              hours.count >= 51, let bar = hours.last else { return nil }
        let i = hours.count - 1
        let fast = ComputedIndicators.computeEMA(candles: hours, period: 20, step: 3600)
        let slow = ComputedIndicators.computeEMA(candles: hours, period: 50, step: 3600)
        guard let f = fast[i], let s = slow[i], let prevF = fast[i-1], let prevS = slow[i-1] else { return nil }
        let low = min(f, s), high = max(f, s)
        let fromAbove = hours[i-1].close > max(prevF, prevS) && bar.close >= low
        let fromBelow = hours[i-1].close < min(prevF, prevS) && bar.close <= high
        guard bar.low <= high, bar.high >= low, directions[0] == 1 ? fromAbove : fromBelow else { return nil }
        return (low, high)
    }

    /// Keep the original chart timeframes. When NY Monday is still forming, only the
    /// separate 12H monthly playbook can supply a setup. Never carry a previous week across.
    static func evaluate(symbol: String, frames: [[Candle]], btc: [Candle],
                         months: [MonthFirstWeekRange], settings: IndicatorSettings,
                         cut: Double) -> RadarInspection? {
        guard frames.count == periods.count, frames.allSatisfy({ $0.count >= 50 }),
              let last = frames[3].last else { return nil }
        let bounds = SpikeCloudV19Engine.nyMondayBounds(for: cut)
        let monthly = cut < bounds.ready
        let period: CandlePeriod = monthly ? .h12 : .h1
        let eval = monthly ? frames[0] : frames[2]
        let h4 = frames[1]
        let m15 = frames[3]
        let weeks: [V19WeekRange]
        let ranges: [MonthFirstWeekRange]
        if monthly {
            weeks = []
            ranges = LevelProjection.mergedMonthRanges(candles: eval, period: period,
                authoritative: months.filter { $0.readyMs <= cut * 1000 },
                settings: settings.monthFib, cutoffTime: cut)
            guard !ranges.isEmpty else { return nil }
        } else {
            guard let first = eval.first, first.time <= bounds.start,
                  let first15 = m15.first, first15.time <= bounds.ready else { return nil }
            weeks = SpikeCloudV19Engine.buildWeeks(candles: eval, period: period, h4Candles: h4,
                backendWeeks: [], cutoffTime: cut).filter { $0.weekKey == bounds.key }
            guard !weeks.isEmpty else { return nil }
            ranges = []
        }
        let lines = SpikeCloudV19Engine.compute4HTrendlines(chartCandles: eval, chartPeriod: period,
            nativeH4Candles: h4, settings: settings.cloudV19, cutoffTime: cut)
        let result = PlaybookModelV3Engine.compute(symbol: symbol, chartPeriod: period, evalCandles: eval,
            evalPeriod: period, m15Candles: m15, weeks: weeks, monthRanges: ranges, trendlines: lines,
            btcH1Candles: btc, settings: settings.playbookV3, isLastEvalBarLive: false, cutoffTime: cut)
        let directions = zip(frames, periods).map { cloud($0, $1) }
        let moves = frames.map { bars -> Int in
            let i = bars.count - 1
            return Int((10000 * (bars[i].close / bars[i - 1].close - 1)).rounded().clampedBP)
        }
        let range = (weeks.map { PlaybookV3MotherRange(from: $0) } +
                     ranges.map { PlaybookV3MotherRange(from: $0) })
            .last { $0.readyTime <= cut && cut < $0.expiresTime && $0.span > 0 }
        let relative = RadarEvidence.relativeMove(hours: frames[2], btc: btc)
        let position = range.flatMap { Int(exactly: (1000 * (last.close - $0.low) / $0.span).rounded()) }
        let contact = cloudRetest(frames[2], directions: directions)
        var context = RadarEvidence()
        if let contact {
            context = RadarEvidence.cloud(hours: frames[2], four: h4, quarters: m15,
                                          long: directions[0] == 1, band: contact)
        }
        context.relativeBP = relative
        context.rangePosition = position
        var observations: [RadarObservation] = result.annotations.compactMap { a in
            guard useful(stage: a.stage, live: a.isLiveRange, expired: a.retestExpiredOrInvalidated,
                         deadline: a.retestExpiryTime, projected: a.isProjectedTarget, at: cut),
                  a.kind != .none, a.kind.isLong == a.isLong else { return nil }
            var evidence = RadarEvidence(relativeBP: relative, rangePosition: position)
            if (a.kind == .m3a || a.kind == .m3b) && a.isLong == (directions[0] == 1) {
                evidence = context
            }
            if a.kind == .m1d, !monthly, let range {
                evidence.outsideRun = RadarEvidence.outsideCloses(hours: eval, ready: range.readyTime,
                    high: range.high, upper: range.upper1618, origin: a.originTime, peak: a.originPrice)
            }
            return RadarObservation(symbol: symbol, period: period, kind: a.kind, stage: a.stage,
                isLong: a.isLong, score: a.qualityScore?.score, clouds: directions,
                level: a.msbPrice, zoneLow: a.zoneLow, zoneHigh: a.zoneHigh,
                lastClose: last.close, movesBP: moves,
                time: a.entryTime ?? a.msbConfirmedTime ?? a.originTime, expires: a.retestExpiryTime,
                hasGap: a.hasPreSweepFVG, hasTrendline: a.has4HTrendlineConfluence,
                evidence: evidence, sourceID: a.id, range: range, annotation: a)
        }
        if observations.isEmpty, let band = contact,
           let hour = frames[2].last {
            observations.append(RadarObservation(symbol: symbol, period: .h1, kind: .none, stage: .watching,
                isLong: directions[0] == 1, score: nil, clouds: directions, level: nil,
                zoneLow: band.low, zoneHigh: band.high, lastClose: last.close, movesBP: moves,
                time: hour.time, expires: nil, hasGap: false, hasTrendline: false, evidence: context, range: range))
        }
        return RadarInspection(rows: observations, clouds: directions, frames: frames, range: range)
    }
}

private extension Double {
    var clampedBP: Double { isFinite ? min(1_000_000, max(-1_000_000, self)) : 0 }
}

/// Same public OKX candle path as the chart. Keep screener and levels on loopback
/// without changing the workspace's selected monitor endpoint.
enum RadarFeed {
    enum Failure: Error { case unavailable }
    private static let session: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.connectionProxyDictionary = [:]
        config.requestCachePolicy = .reloadIgnoringLocalCacheData
        config.httpMaximumConnectionsPerHost = 8
        return URLSession(configuration: config)
    }()

    private static func get<T: Decodable>(_ path: String, _ params: [String: String]) async throws -> T {
        try Task.checkCancellation()
        var url = URLComponents(url: MonitorAPI.localBase.appendingPathComponent(path), resolvingAgainstBaseURL: false)!
        url.queryItems = params.map { URLQueryItem(name: $0.key, value: $0.value) }
        let (data, response) = try await session.data(for: URLRequest(url: url.url!, timeoutInterval: 6))
        guard (response as? HTTPURLResponse)?.statusCode == 200 else { throw Failure.unavailable }
        return try JSONDecoder().decode(T.self, from: data)
    }

    static func snapshot() async throws -> WatchlistScreenerPayload {
        let s: WatchlistScreenerPayload = try await get("api/watchlist-screener", ["days": "3"])
        guard !s.items.isEmpty, abs(s.nowMs / 1000 - Date().timeIntervalSince1970) < 900 else {
            throw Failure.unavailable
        }
        return s
    }

    static func candles(_ symbol: String, _ period: CandlePeriod, _ cut: Double) async -> [Candle]? {
        guard !Task.isCancelled else { return nil }
        // The local chart cache only allows two concurrent cold starts. Use the
        // chart's public OKX reader instead of racing its foreground refreshes.
        let raw = await MonitorAPI.shared.fetchOkxDirectCandles(instId: symbol, period: period)
        let bounds = SpikeCloudV19Engine.nyMondayBounds(for: cut)
        let requiredStart = period == .m15 && cut >= bounds.ready ? bounds.ready : cut
        if let bars = MarketRadar.closed(raw, period, at: cut),
           let first = bars.first, first.time <= requiredStart { return bars }

        // A late-week 15m retest may need more than the public 300-bar page.
        let params = ["symbol": symbol, "period": period.rawValue, "wait_ms": "1800"]
        for attempt in 0..<5 {
            guard !Task.isCancelled, let data: MondayCandlesPayload = try? await get("api/monday-fib/candles", params),
                  data.symbol == symbol, data.bar == period.rawValue else { return nil }
            if let bars = MarketRadar.closed(data.candles, period, at: cut),
               let first = bars.first, first.time <= requiredStart { return bars }
            guard data.loading == true || data.error != nil else { break }
            try? await Task.sleep(for: .milliseconds(300 * (attempt + 1)))
        }
        return nil
    }

    static func single(_ symbol: String, settings: IndicatorSettings, cut: Double) async -> RadarInspection? {
        guard let btc = await candles("BTC-USDT-SWAP", .h1, cut) else { return nil }
        return await inspect(symbol, btc: btc, settings: settings, cut: cut)
    }

    static func inspect(_ symbol: String, btc: [Candle], settings: IndicatorSettings,
                        cut: Double) async -> RadarInspection? {
        async let h12 = candles(symbol, .h12, cut)
        async let h4 = candles(symbol, .h4, cut)
        async let h1 = symbol == "BTC-USDT-SWAP" ? btc : candles(symbol, .h1, cut)
        async let m15 = candles(symbol, .m15, cut)
        guard let frames = await collect([h12, h4, h1, m15]), !Task.isCancelled else { return nil }
        var months: [MonthFirstWeekRange] = []
        if cut < SpikeCloudV19Engine.nyMondayBounds(for: cut).ready {
            guard let payload: MonthLevelsPayload = try? await get("api/month-first-week-1618/levels", ["symbol": symbol]),
                  payload.symbol == symbol else { return nil }
            months = payload.ranges
        }
        guard !Task.isCancelled else { return nil }
        return MarketRadar.evaluate(symbol: symbol, frames: frames, btc: btc, months: months,
                                     settings: settings, cut: cut)
    }

    private static func collect(_ values: [[Candle]?]) -> [[Candle]]? {
        let present = values.compactMap { $0 }
        return present.count == values.count ? present : nil
    }
}

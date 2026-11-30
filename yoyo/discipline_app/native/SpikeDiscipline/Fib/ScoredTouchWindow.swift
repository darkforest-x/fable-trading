import Foundation

/// A bounded historical candle page positioned on one scored-touch event.
/// `focusBarTime` is always the open time of the actual candle that contains `touch.candleMs`.
struct ScoredTouchWindow: Equatable {
    let symbol: String
    let period: CandlePeriod
    let bars: [Candle]
    let focusBarTime: Double
    let focusRange: ClosedRange<Double>

    typealias PageLoader = (_ symbol: String, _ sourcePeriod: CandlePeriod, _ before: Int?) async throws -> [Candle]

    /// Production entry point. `now` is injectable so callers/tests can classify a just-opened
    /// bar deterministically; this method only reads public display candles.
    @MainActor
    static func load(touch: ScoredTouch, period: CandlePeriod, connection: Connection?,
                     now: Date = Date()) async throws -> ScoredTouchWindow {
        try await load(touch: touch, period: period, nowMs: now.timeIntervalSince1970 * 1000) {
            symbol, sourcePeriod, before in
            try await CandleStore.page(symbol: symbol, period: sourcePeriod,
                                       before: before, connection: connection)
        }
    }

    /// The same paging and matching algorithm with an injected page source for offline tests.
    static func load(touch: ScoredTouch, period: CandlePeriod, nowMs: Double,
                     page: PageLoader) async throws -> ScoredTouchWindow {
        guard touch.candleMs.isFinite, touch.candleMs > 0 else {
            throw ScoredTouchWindowError.invalidEventTime
        }
        guard nowMs.isFinite, nowMs > 0 else {
            throw ScoredTouchWindowError.invalidClock
        }

        let eventTime = touch.candleMs / 1000
        let now = nowMs / 1000
        guard eventTime <= now else { throw ScoredTouchWindowError.futureEvent }

        let sourcePeriod = period.source
        let sourceSeconds = sourcePeriod.seconds
        let isNearRealTime = now - eventTime <= 2 * sourceSeconds
        // The latest endpoint is preferable for recent events because it includes the forming
        // candle. Historical events use a timestamped cursor so the page lands at the event.
        let isWithinLatestPage = now - eventTime <= 300 * sourceSeconds

        let cursor = try historicalCursor(eventTime: eventTime, period: period)
        var sourceBars: [Candle] = []
        if isWithinLatestPage {
            do {
                sourceBars = Candle.merge([], try await page(touch.symbol, sourcePeriod, nil))
            } catch is CancellationError {
                throw CancellationError()
            } catch {
                // A transient latest-page timeout must not block a historical event lookup.
                sourceBars = []
            }
        }

        if sourceBars.first(where: { contains(eventTime, in: $0, seconds: sourceSeconds) }) == nil {
            // For a recent touch this is a targeted retry after the newest page. For an older
            // touch this first request is already the targeted page.
            let targeted = try await page(touch.symbol, sourcePeriod, cursor)
            sourceBars = Candle.merge(sourceBars, targeted)
        }

        guard let sourceTarget = sourceBars.first(where: { contains(eventTime, in: $0, seconds: sourceSeconds) }) else {
            throw isNearRealTime ? ScoredTouchWindowError.recentCandleUnavailable
                                 : ScoredTouchWindowError.missingEventCandle
        }

        let requestedLower = sourceTarget.time - period.seconds * contextBars

        // If a short/edge page located the target but starts inside the requested left context,
        // use one older page. Failure to get optional context does not discard the verified bar.
        if let oldest = sourceBars.first, oldest.time > requestedLower,
           let olderCursor = Int(exactly: oldest.time), olderCursor > 0 {
            do {
                let older = try await page(touch.symbol, sourcePeriod, olderCursor)
                sourceBars = Candle.merge(older, sourceBars)
            } catch is CancellationError {
                throw CancellationError()
            } catch {
                // Extra left context is optional once the exact source bar was verified.
            }
        }

        // The verified source bar proves the event interval exists before aggregation. This is
        // essential for 12H: an aggregate bucket timestamp alone must not fill a missing 4H bar.
        let displayBars = period == .h12
            ? Candle.aggregate(sourceBars, seconds: period.seconds, source: sourceSeconds)
            : sourceBars
        guard let focus = displayBars.first(where: { contains(eventTime, in: $0, seconds: period.seconds) }) else {
            throw isNearRealTime ? ScoredTouchWindowError.recentCandleUnavailable
                                 : ScoredTouchWindowError.missingEventCandle
        }

        // Keep the viewport interval inside the time covered by returned bars. Sparse history can
        // shorten context, but can never move the marker to a neighboring candle.
        guard let first = displayBars.first, let last = displayBars.last else {
            throw ScoredTouchWindowError.missingEventCandle
        }
        let lower = max(focus.time - period.seconds * contextBars, first.time)
        let upper = min(focus.time + period.seconds * contextBars, last.time + period.seconds)
        let focusRange = lower...max(lower, upper)

        return ScoredTouchWindow(symbol: touch.symbol, period: period, bars: displayBars,
                                 focusBarTime: focus.time, focusRange: focusRange)
    }

    private static let contextBars = 16.0

    /// Cursor sits one source period past the right edge of the focus context. OKX `after`
    /// pagination then returns that context and the exact event source bar. Use the event's real
    /// timestamp instead of assuming a daily bar's exchange timezone; the returned bar establishes
    /// its actual open time below.
    private static func historicalCursor(eventTime: Double, period: CandlePeriod) throws -> Int {
        let source = period.source
        let value = ceil(eventTime + period.seconds * contextBars + source.seconds)
        guard value.isFinite, value > 0, let cursor = Int(exactly: value), cursor < 10_000_000_000 else {
            throw ScoredTouchWindowError.invalidEventTime
        }
        return cursor
    }

    private static func contains(_ time: Double, in candle: Candle, seconds: Double) -> Bool {
        candle.time <= time && time < candle.time + seconds
    }
}

enum ScoredTouchWindowError: Error, Equatable, LocalizedError {
    case invalidEventTime
    case invalidClock
    case futureEvent
    case recentCandleUnavailable
    case missingEventCandle

    var errorDescription: String? {
        switch self {
        case .invalidEventTime: "触价时间无效"
        case .invalidClock: "当前时间无效"
        case .futureEvent: "触价时间晚于当前时间"
        case .recentCandleUnavailable: "触价刚发生，目标周期 K 线尚未到达"
        case .missingEventCandle: "历史 K 线没有覆盖这次触价时间"
        }
    }
}

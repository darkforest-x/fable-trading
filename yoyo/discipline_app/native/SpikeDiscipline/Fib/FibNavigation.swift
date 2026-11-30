import Observation

struct MonthlyTouchRoute: Equatable, Identifiable {
    let id: Int
    let eventId: String
    let symbol: String
    let month: String
    let side: Edge?
    let occurredMs: Double?
}

struct TrendlineEventRoute: Equatable, Identifiable {
    let id: Int
    let event: TrendlineBreakEvent
    var symbol: String { event.symbol }
}

/// A monthly touch opens the existing 1.618 page in an event replay mode.
@MainActor @Observable
final class FibNavigation {
    private(set) var monthlyTouch: MonthlyTouchRoute?
    private(set) var touchEvent: TouchEventRoute?
    private(set) var trendlineEvent: TrendlineEventRoute?
    private(set) var scoredTouch: ScoredTouch?

    func openScoredTouch(_ touch: ScoredTouch) {
        showLiveChart()
        scoredTouch = touch
    }

    private var nextID = 0

    func openMonthlyTouch(eventId: String, symbol: String, month: String, side: Edge? = nil, occurredMs: Double? = nil) {
        guard !eventId.isEmpty, !symbol.isEmpty else { return }
        nextID += 1
        scoredTouch = nil
        touchEvent = nil
        trendlineEvent = nil
        monthlyTouch = MonthlyTouchRoute(id: nextID, eventId: eventId, symbol: symbol, month: month,
                                         side: side, occurredMs: occurredMs)
    }

    func openTouchEvent(source: TouchEventSource, eventId: String) {
        nextID += 1
        guard let route = TouchEventRoute(id: nextID, source: source, eventId: eventId) else { return }
        scoredTouch = nil
        monthlyTouch = nil
        trendlineEvent = nil
        touchEvent = route
    }

    func openTrendlineEvent(_ event: TrendlineBreakEvent) {
        nextID += 1
        scoredTouch = nil
        monthlyTouch = nil
        touchEvent = nil
        trendlineEvent = TrendlineEventRoute(id: nextID, event: event)
    }

    func showLiveChart() { scoredTouch = nil; monthlyTouch = nil; touchEvent = nil; trendlineEvent = nil }
}

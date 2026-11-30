import Foundation
import Observation

enum TouchEventSource: String, Codable, CaseIterable {
    case week, month

    var label: String { self == .week ? "周一" : "月首周" }
    var strategyScopeLabel: String { self == .week ? "周一策略模拟账户" : "策略账户不适用" }
}

/// A canonical read-only event route: `period|symbol|upper/lower`.
struct TouchEventRoute: Equatable, Identifiable {
    let id: Int
    let source: TouchEventSource
    let eventId: String
    let period: String
    let symbol: String
    let side: Edge

    init?(id: Int, source: TouchEventSource, eventId: String) {
        guard let identity = TouchEventIdentity(source: source, eventId: eventId) else { return nil }
        self.id = id
        self.source = source
        self.eventId = eventId
        self.period = identity.period
        self.symbol = identity.symbol
        self.side = identity.side
    }
}

struct TouchEventIdentity: Equatable {
    let period: String
    let symbol: String
    let side: Edge

    static func weekPeriod(at observedMs: Double?) -> String? {
        guard let observedMs, observedMs.isFinite, observedMs > 0 else { return nil }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "America/New_York")!
        calendar.firstWeekday = 2
        guard let monday = calendar.dateInterval(of: .weekOfYear, for: Date(timeIntervalSince1970: observedMs / 1000))?.start else { return nil }
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = calendar.timeZone
        formatter.dateFormat = "yyyy-MM-dd"
        return formatter.string(from: monday)
    }

    init?(source: TouchEventSource, eventId: String) {
        let parts = eventId.split(separator: "|", omittingEmptySubsequences: false).map(String.init)
        guard parts.count == 3,
              parts[1].range(of: #"^[A-Z0-9]{1,40}-USDT-SWAP$"#, options: .regularExpression) != nil,
              let side = Edge(rawValue: parts[2]) else { return nil }
        switch source {
        case .week:
            var calendar = Calendar(identifier: .iso8601)
            calendar.timeZone = TimeZone(secondsFromGMT: 0)!
            let formatter = ISO8601DateFormatter()
            let stamp = parts[0] + "T00:00:00Z"
            guard parts[0].range(of: #"^\d{4}-\d{2}-\d{2}$"#, options: .regularExpression) != nil,
                  let date = formatter.date(from: stamp), formatter.string(from: date) == stamp,
                  calendar.component(.weekday, from: date) == 2 else { return nil }
        case .month:
            guard parts[0].range(of: #"^\d{4}-(0[1-9]|1[0-2])$"#, options: .regularExpression) != nil else { return nil }
        }
        period = parts[0]
        symbol = parts[1]
        self.side = side
    }
}

struct TouchEventReclaim: Decodable, Equatable {
    let status: String?
    let close: Double?
    let closeMs: Double?
}

struct TouchEvent: Decodable, Equatable {
    let period: String?
    let week: String?
    let month: String?
    let symbol: String
    let side: Edge
    let level: Double
    let candleMs: Double
    let observedMs: Double?
    let source: String?
    let reclaims: [String: TouchEventReclaim]?
    let price: Double?
    let candleExtreme: Double?
}

struct TouchEventAccount: Decodable, Equatable, Identifiable {
    let track: String
    let status: String
    let stage: String?
    let note: String?
    let positionId: Int?
    var id: String { track }

    var webReplayURL: URL? {
        guard let positionId, positionId > 0, status == "funded" || status == "shadow" else { return nil }
        let tab: String
        switch stage {
        case "closed": tab = "closed"
        case "pending_confirm", "breakeven": tab = "open"
        default: return nil
        }
        var query = URLComponents()
        query.queryItems = [URLQueryItem(name: "pane", value: "reclaim"),
                            URLQueryItem(name: "track", value: track),
                            URLQueryItem(name: "tab", value: tab),
                            URLQueryItem(name: "scope", value: status),
                            URLQueryItem(name: "trade", value: String(positionId)),
                            URLQueryItem(name: "ledger", value: "1")]
        guard let encodedQuery = query.percentEncodedQuery else { return nil }
        var components = URLComponents()
        components.scheme = "https"
        components.host = "spikeok.com"
        components.path = "/"
        components.fragment = "signals?\(encodedQuery)"
        return components.url
    }
}

struct TouchEventProcessing: Decodable, Equatable {
    let status: String
    let score: Double?
    let scoreBasis: String?
    let preTouchScore: Double?
    let accounts: [TouchEventAccount]
}

struct TouchEventEnvelope: Decodable, Equatable {
    let source: TouchEventSource
    let eventId: String
    let event: TouchEvent
    let processing: TouchEventProcessing

    func validate(for route: TouchEventRoute) throws {
        guard source == route.source, eventId == route.eventId,
              event.symbol == route.symbol, event.side == route.side,
              event.level.isFinite, event.level > 0,
              event.candleMs.isFinite, event.candleMs > 0,
              event.observedMs.map({ $0.isFinite && $0 > 0 }) ?? true,
              event.source.map({ ["live", "history"].contains($0) }) ?? true else {
            throw APIError(status: 502, message: "触价事件身份与请求不匹配")
        }
    }
}

/// Read-only touch-event metadata and exact weekly chart candles.
@MainActor @Observable
final class TouchEventReplayFeed {
    private(set) var snapshot: TouchEventEnvelope?
    private(set) var candles: [Candle] = []
    private(set) var loading = false
    private(set) var error: String?
    private var requestGeneration = 0

    func load(route: TouchEventRoute, period: CandlePeriod, connection: Connection?) async {
        requestGeneration += 1
        let generation = requestGeneration
        snapshot = nil
        candles = []
        error = nil
        loading = connection != nil
        guard let connection else {
            error = "请连接纪律服务后查看触价回执"
            return
        }
        defer { if generation == requestGeneration { loading = false } }
        do {
            let query = [URLQueryItem(name: "source", value: route.source.rawValue),
                         URLQueryItem(name: "event_id", value: route.eventId)]
            let event: TouchEventEnvelope = try await API.get("/v1/monitor/touch-event", query: query, connection: connection)
            try event.validate(for: route)
            guard !Task.isCancelled, generation == requestGeneration else { return }
            // The authenticated event receipt is the source of truth for the drawer. Keep it
            // visible if the independent public-market candle relay is unavailable.
            snapshot = event
            if route.source == .week {
                do {
                    let bars = try await Self.weeklyCandles(route: route, event: event.event,
                                                            period: period, connection: connection)
                    guard !Task.isCancelled, generation == requestGeneration else { return }
                    candles = bars
                } catch is CancellationError {
                    return
                } catch {
                    guard !Task.isCancelled, generation == requestGeneration else { return }
                    self.error = Self.message(error, source: route.source)
                }
            }
        } catch is CancellationError {
            return
        } catch {
            guard !Task.isCancelled, generation == requestGeneration else { return }
            snapshot = nil
            self.error = Self.message(error, source: route.source)
        }
    }

    private static func weeklyCandles(route: TouchEventRoute, event: TouchEvent,
                                      period: CandlePeriod, connection: Connection) async throws -> [Candle] {
        let marker = event.candleMs / 1000
        let now = Date().timeIntervalSince1970
        let latestPageSpan = Double(Candle.maxCount) * period.source.seconds
        let firstBefore = now - marker <= latestPageSpan
            ? nil
            : Int(marker + 40 * period.seconds)
        // Query around the event timestamp in one bounded page. A latest page handles recent
        // touches; older events start 40 display bars after the marker so OKX's backward cursor
        // still returns context on both sides of the exact candle.
        let cursors = [firstBefore, Int(marker + 2 * period.source.seconds)]
        for cursor in cursors {
            try Task.checkCancellation()
            let page = try await CandleStore.page(symbol: route.symbol, period: period.source,
                                                 before: cursor, connection: connection)
            let bars = Candle.merge([], page)
            guard !bars.isEmpty else { continue }
            let displayBars = period == .h12
                ? Candle.aggregate(bars, seconds: period.seconds, source: period.source.seconds)
                : bars
            if displayBars.contains(where: { $0.time <= marker && marker < $0.time + period.seconds }) {
                return displayBars
            }
        }
        throw APIError(status: 404, message: "历史 K 线未覆盖这次触价时间")
    }

    private static func message(_ error: Error, source: TouchEventSource) -> String {
        if let api = error as? APIError {
            switch api.status {
            case 404: return source == .week ? "没有找到这次触价对应的历史 K 线" : "这条月首周触价记录暂不可用"
            case 422: return "触价事件编号无效"
            case 503: return "触价监控服务暂不可用"
            default: break
            }
        }
        return error.localizedDescription
    }
}

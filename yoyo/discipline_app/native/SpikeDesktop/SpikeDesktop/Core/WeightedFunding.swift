import Foundation
import Observation

/// Chart-only market data. No positions, orders or trading account are involved.
enum WeightedFundingSource: String, Codable, CaseIterable {
    case coinBoss = "CoinBoss"
    case coinGlass = "CoinGlass"

    var refreshInterval: TimeInterval { self == .coinBoss ? 300 : 60 }
}

struct WeightedFundingQuery: Equatable {
    let source: WeightedFundingSource
    let coin: String
    let interval: CandlePeriod
    let endMilliseconds: Int64?
    let credentialVersion: Int

    init(source: WeightedFundingSource, symbol: String, period: CandlePeriod,
         replayClose: Double? = nil, credentialVersion: Int = 0) {
        self.source = source
        coin = SpikeIndicatorMath.baseCurrency(from: symbol)
        // CoinBoss archives one snapshot per UTC hour, even when requesting 30m.
        interval = source == .coinBoss ? .h1 : period
        self.credentialVersion = source == .coinGlass ? credentialVersion : 0
        // Page replay in blocks so stepping a candle does not send another request.
        if source == .coinGlass, let replayClose {
            let block = 250 * period.seconds
            endMilliseconds = Int64(ceil(replayClose / block) * block * 1000)
        } else {
            endMilliseconds = nil
        }
    }

    func request(key: String?) throws -> URLRequest {
        guard !coin.isEmpty, coin.count <= 40,
              coin.allSatisfy({ $0.isLetter || $0.isNumber || $0 == "_" }) else {
            throw WeightedFundingError.unavailable
        }
        var url = URLComponents()
        url.scheme = "https"
        switch source {
        case .coinBoss:
            url.host = "www.coinboss.com"
            url.path = "/api/currency/funding-weighted"
            url.queryItems = [URLQueryItem(name: "coin", value: coin),
                              URLQueryItem(name: "days", value: "180"),
                              URLQueryItem(name: "iv", value: "1h")]
        case .coinGlass:
            url.host = "open-api-v4.coinglass.com"
            url.path = "/api/futures/funding-rate/oi-weight-history"
            var items = [URLQueryItem(name: "symbol", value: coin),
                         URLQueryItem(name: "interval", value: interval.rawValue.lowercased()),
                         URLQueryItem(name: "limit", value: "1000")]
            if let endMilliseconds {
                items.append(URLQueryItem(name: "end_time", value: String(endMilliseconds)))
            }
            url.queryItems = items
        }
        guard let endpoint = url.url else { throw WeightedFundingError.unavailable }
        var request = URLRequest(url: endpoint, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 15)
        if source == .coinGlass {
            guard let key, !key.isEmpty, key.utf8.allSatisfy({ (33...126).contains($0) }) else {
                throw WeightedFundingError.missingKey
            }
            request.setValue(key, forHTTPHeaderField: "CG-API-KEY")
        }
        return request
    }
}

enum WeightedFundingError: Error {
    case missingKey, denied, rateLimit, unavailable, invalid, network

    var message: String {
        switch self {
        case .missingKey: return "请在指标菜单填写 CoinGlass API Key"
        case .denied: return "请检查 API Key 和周期权限"
        case .rateLimit: return "请求受限，稍后重试"
        case .unavailable: return "暂无该币种或周期的数据"
        case .invalid: return "数据格式异常"
        case .network: return "数据源连接失败"
        }
    }
}

struct WeightedFundingHistory {
    let query: WeightedFundingQuery
    // Epoch seconds -> percentage points. Keys are sampling times (CoinBoss) or OHLC opens (CoinGlass).
    let points: [Int64: Double]
    var message: String? = nil

    func percent(open: Double, period: CandlePeriod, asOf: Double, replaying: Bool = false) -> Double? {
        guard open <= asOf else { return nil }
        if query.source == .coinGlass {
            // Historical OHLC close values are not known until this candle closes.
            guard query.interval == period, !replaying || open + period.seconds <= asOf else { return nil }
            return points[Int64(open)]
        }
        // A bar sees only snapshots strictly before its end. Never forward-fill a missing hour.
        let timestamp = min(Int64(asOf), Int64(open + period.seconds) - 1)
        return points[timestamp / 3600 * 3600]
    }

    static func decode(_ data: Data, for query: WeightedFundingQuery) throws -> Self {
        guard let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            throw WeightedFundingError.invalid
        }
        let rows: [[String: Any]]
        switch query.source {
        case .coinBoss:
            guard root["success"] as? Bool == true else { throw WeightedFundingError.unavailable }
            guard root["coin"] as? String == query.coin,
                  let payload = root["data"] as? [String: Any],
                  let funding = payload["funding"] as? [[String: Any]] else {
                throw WeightedFundingError.invalid
            }
            rows = funding
        case .coinGlass:
            switch String(describing: root["code"] ?? "") {
            case "0": break
            case "401", "403": throw WeightedFundingError.denied
            case "429": throw WeightedFundingError.rateLimit
            default: throw WeightedFundingError.unavailable
            }
            guard let funding = root["data"] as? [[String: Any]] else { throw WeightedFundingError.invalid }
            rows = funding
        }
        let isBoss = query.source == .coinBoss
        var points = [Int64: Double](minimumCapacity: rows.count)
        for row in rows {
            guard let time = (row[isBoss ? "t" : "time"] as? NSNumber)?.int64Value,
                  time > 0, time % (isBoss ? 3_600_000 : 1000) == 0,
                  let raw = row[isBoss ? "w" : "close"],
                  let number = Double(String(describing: raw)) else { continue }
            let percent = isBoss ? number * 100 : number
            guard percent.isFinite else { continue }
            points[time / 1000] = percent
        }
        guard !points.isEmpty else { throw WeightedFundingError.unavailable }
        return Self(query: query, points: points)
    }
}

private final class FundingRedirectBlocker: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

enum WeightedFundingClient {
    private static let session: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.httpCookieStorage = nil
        config.urlCredentialStorage = nil
        config.urlCache = nil
        return URLSession(configuration: config, delegate: FundingRedirectBlocker(), delegateQueue: nil)
    }()

    static func load(_ query: WeightedFundingQuery, key: String?) async throws -> WeightedFundingHistory {
        let request = try query.request(key: key)
        let (data, response) = try await session.data(for: request)
        switch (response as? HTTPURLResponse)?.statusCode {
        case 200: return try WeightedFundingHistory.decode(data, for: query)
        case 401, 403: throw WeightedFundingError.denied
        case 429: throw WeightedFundingError.rateLimit
        case 400, 404: throw WeightedFundingError.unavailable
        default: throw WeightedFundingError.network
        }
    }
}

/// Keep the optional CoinGlass credential in memory only. Neither task IDs nor
/// persisted overlays contain the secret.
@MainActor @Observable
final class WeightedFundingAccess {
    static let shared = WeightedFundingAccess()
    private(set) var key: String?
    var hasKey: Bool { key != nil }
    private(set) var version = 0

    init(environment: [String: String] = ProcessInfo.processInfo.environment) {
        let value = environment["COINGLASS_API_KEY"]?.trimmingCharacters(in: .whitespacesAndNewlines)
        key = value?.isEmpty == false ? value : nil
    }

    func use(_ input: String) {
        let value = input.trimmingCharacters(in: .whitespacesAndNewlines)
        key = value.isEmpty ? nil : value
        version += 1
    }
}

@MainActor @Observable
final class WeightedFundingFeed {
    private var result: WeightedFundingHistory?
    // A short per-window cache avoids downloading the full archive during repeated symbol switches.
    @ObservationIgnored private var recent: [(loaded: Date, history: WeightedFundingHistory)] = []

    func history(for query: WeightedFundingQuery?) -> WeightedFundingHistory? {
        guard let query, result?.query == query else { return nil }
        return result
    }

    /// A view task owns this loop. Hiding the pane or changing the query cancels it.
    func follow(_ query: WeightedFundingQuery?, access: WeightedFundingAccess,
                load: (WeightedFundingQuery, String?) async throws -> WeightedFundingHistory = WeightedFundingClient.load) async {
        guard !Task.isCancelled else { return }
        result = nil
        guard let query else { return }
        let ttl = query.source.refreshInterval
        recent.removeAll { Date().timeIntervalSince($0.loaded) >= $0.history.query.source.refreshInterval }
        do {
            if let cached = recent.first(where: { $0.history.query == query }) {
                result = cached.history
                if query.endMilliseconds != nil { return }
                try await Task.sleep(for: .seconds(max(0, ttl - Date().timeIntervalSince(cached.loaded))))
            } else {
                try await Task.sleep(for: .milliseconds(250))
            }
            while !Task.isCancelled {
                do {
                    let data = try await load(query, query.source == .coinGlass ? access.key : nil)
                    try Task.checkCancellation()
                    result = data
                    recent.removeAll { $0.history.query == query }
                    recent.insert((Date(), data), at: 0)
                    if recent.count > 6 { recent.removeLast() }
                    if query.endMilliseconds != nil { return }
                } catch {
                    guard !Task.isCancelled else { return }
                    let failure = (error as? WeightedFundingError) ?? .network
                    result = WeightedFundingHistory(query: query, points: [:], message: failure.message)
                    if failure != .network && failure != .rateLimit { return }
                }
                try await Task.sleep(for: .seconds(ttl))
            }
        } catch { /* The owning task was cancelled. */ }
    }
}

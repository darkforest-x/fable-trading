import Foundation

enum EndpointPreference: String, CaseIterable, Codable {
    case auto
    case localOnly
    case remoteOnly

    var title: String {
        switch self {
        case .auto: return "自动（优先本机）"
        case .localOnly: return "仅本机 127.0.0.1:8766"
        case .remoteOnly: return "仅公网 spikeok.com"
        }
    }
}

enum ConnectionStatus: Equatable {
    case connecting
    case local(latencyMs: Int)
    case remote(latencyMs: Int)
    case offline(String)

    var label: String {
        switch self {
        case .connecting: return "正在连接…"
        case .local(let ms): return "本机直连 · \(ms)ms"
        case .remote(let ms): return "公网隧道 · \(ms)ms"
        case .offline(let msg): return msg
        }
    }

    var isLocal: Bool {
        if case .local = self { return true }
        return false
    }

    var isHealthy: Bool {
        switch self {
        case .local, .remote: return true
        case .connecting, .offline: return false
        }
    }
}

struct APIError: LocalizedError {
    let status: Int
    let message: String
    var errorDescription: String? { message }
}

/// Read-only HTTP client prioritizing local loopback 127.0.0.1:8766 (<1ms) with
/// automatic fallback to https://spikeok.com when outside the host Mac.
actor MonitorAPI: DesktopTickerSource {
    static let shared = MonitorAPI()

    static let localBase = URL(string: "http://127.0.0.1:8766")!
    static let remoteBase = URL(string: "https://spikeok.com")!

    private let session: URLSession
    /// Dedicated direct loopback session bypassing macOS system HTTP/HTTPS proxies (Clash/Surge)
    /// so `http://127.0.0.1:8766` never stalls when `127.0.0.1` is missing from Proxy Exceptions.
    private let localSession: URLSession
    /// Long-lived SSE streaming sessions (infinite resource timeout) for `/api/spike-alerts/stream`.
    private let streamSession: URLSession
    private let localStreamSession: URLSession
    private let decoder = JSONDecoder()
    private let encoder = JSONEncoder()
    private var preference: EndpointPreference = .auto
    private var activeBase: URL = MonitorAPI.localBase
    private var desktopTickers: DesktopTickerSnapshot?
    private var lastLatencyMs: Int = 0
    private var lastProbeAt: Date = .distantPast

    init() {
        let cfg = URLSessionConfiguration.ephemeral
        cfg.timeoutIntervalForRequest = 8
        cfg.timeoutIntervalForResource = 15
        cfg.requestCachePolicy = .reloadIgnoringLocalCacheData
        cfg.httpMaximumConnectionsPerHost = 8
        self.session = URLSession(configuration: cfg)

        let localCfg = URLSessionConfiguration.ephemeral
        localCfg.timeoutIntervalForRequest = 12
        localCfg.timeoutIntervalForResource = 30
        localCfg.requestCachePolicy = .reloadIgnoringLocalCacheData
        localCfg.httpMaximumConnectionsPerHost = 12
        localCfg.connectionProxyDictionary = [:]
        self.localSession = URLSession(configuration: localCfg)

        let sCfg = URLSessionConfiguration.ephemeral
        sCfg.timeoutIntervalForRequest = 65
        sCfg.timeoutIntervalForResource = 60 * 60 * 24 * 7
        sCfg.requestCachePolicy = .reloadIgnoringLocalCacheData
        self.streamSession = URLSession(configuration: sCfg)

        let lsCfg = URLSessionConfiguration.ephemeral
        lsCfg.timeoutIntervalForRequest = 65
        lsCfg.timeoutIntervalForResource = 60 * 60 * 24 * 7
        lsCfg.requestCachePolicy = .reloadIgnoringLocalCacheData
        lsCfg.connectionProxyDictionary = [:]
        self.localStreamSession = URLSession(configuration: lsCfg)
    }

    private func session(for base: URL) -> URLSession {
        base == Self.localBase ? localSession : session
    }

    private func sseSession(for base: URL) -> URLSession {
        base == Self.localBase ? localStreamSession : streamSession
    }

    private func originHeader(for base: URL) -> String {
        guard let comp = URLComponents(url: base, resolvingAgainstBaseURL: false),
              let scheme = comp.scheme, let host = comp.host else {
            return base.absoluteString.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        }
        if let port = comp.port {
            return "\(scheme)://\(host):\(port)"
        }
        return "\(scheme)://\(host)"
    }

    func setPreference(_ pref: EndpointPreference) {
        preference = pref
        lastProbeAt = .distantPast
        switch pref {
        case .localOnly, .auto: activeBase = Self.localBase
        case .remoteOnly: activeBase = Self.remoteBase
        }
    }

    func currentStatus() -> ConnectionStatus {
        if lastProbeAt == .distantPast { return .connecting }
        return activeBase == Self.localBase
            ? .local(latencyMs: lastLatencyMs)
            : .remote(latencyMs: lastLatencyMs)
    }

    func probe() async -> ConnectionStatus {
        let candidates: [URL]
        switch preference {
        case .auto: candidates = [Self.localBase, Self.remoteBase]
        case .localOnly: candidates = [Self.localBase]
        case .remoteOnly: candidates = [Self.remoteBase]
        }

        for base in candidates {
            let start = Date()
            var req = URLRequest(url: base.appendingPathComponent("/api/health"))
            req.timeoutInterval = base == Self.localBase ? 2.5 : 5.0
            do {
                let (_, resp) = try await session(for: base).data(for: req)
                if let http = resp as? HTTPURLResponse, (200..<500).contains(http.statusCode) {
                    let ms = max(1, Int(Date().timeIntervalSince(start) * 1000))
                    activeBase = base
                    lastLatencyMs = ms
                    lastProbeAt = Date()
                    return base == Self.localBase ? .local(latencyMs: ms) : .remote(latencyMs: ms)
                }
            } catch {
                continue
            }
        }
        return .offline("监控服务未连接")
    }

    func get<T: Decodable>(_ path: String, query: [URLQueryItem] = [], timeout: TimeInterval = 8) async throws -> T {
        if preference == .auto && Date().timeIntervalSince(lastProbeAt) > 20 {
            _ = await probe()
        }
        do {
            return try await fetchOnce(base: activeBase, path: path, query: query, timeout: timeout)
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            if preference == .auto, activeBase == Self.localBase {
                // Transparently fall back once if local monitor stops mid-session.
                let fallback: T = try await fetchOnce(base: Self.remoteBase, path: path, query: query, timeout: max(timeout, 8))
                activeBase = Self.remoteBase
                lastProbeAt = Date()
                return fallback
            }
            throw error
        }
    }

    private func fetchOnce<T: Decodable>(base: URL, path: String, query: [URLQueryItem], timeout: TimeInterval) async throws -> T {
        var comp = URLComponents(url: base.appendingPathComponent(path), resolvingAgainstBaseURL: false)!
        if !query.isEmpty { comp.queryItems = query }
        guard let url = comp.url else { throw APIError(status: 0, message: "无效请求路径") }

        let start = Date()
        var req = URLRequest(url: url)
        req.timeoutInterval = timeout
        req.cachePolicy = .reloadIgnoringLocalCacheData

        let (data, response) = try await session(for: base).data(for: req)
        guard let http = response as? HTTPURLResponse else {
            throw APIError(status: 0, message: "响应无效")
        }
        guard http.statusCode == 200 else {
            throw APIError(status: http.statusCode, message: "HTTP \(http.statusCode)")
        }
        lastLatencyMs = max(1, Int(Date().timeIntervalSince(start) * 1000))
        lastProbeAt = Date()
        return try decoder.decode(T.self, from: data)
    }

    func post<Body: Encodable, T: Decodable>(_ path: String, body: Body, timeout: TimeInterval = 8) async throws -> T {
        let encoded = try encoder.encode(body)
        return try await mutate(method: "POST", path: path, bodyData: encoded, timeout: timeout)
    }

    func put<Body: Encodable, T: Decodable>(_ path: String, body: Body, timeout: TimeInterval = 8) async throws -> T {
        let encoded = try encoder.encode(body)
        return try await mutate(method: "PUT", path: path, bodyData: encoded, timeout: timeout)
    }

    func patch<Body: Encodable, T: Decodable>(_ path: String, body: Body, timeout: TimeInterval = 8) async throws -> T {
        let encoded = try encoder.encode(body)
        return try await mutate(method: "PATCH", path: path, bodyData: encoded, timeout: timeout)
    }

    func delete<T: Decodable>(_ path: String, query: [URLQueryItem] = [], timeout: TimeInterval = 8) async throws -> T {
        try await mutate(method: "DELETE", path: path, query: query, bodyData: nil, timeout: timeout)
    }

    /// Opens an authoritative Server-Sent Events stream for `/api/spike-alerts/stream` (zero polling).
    func openSpikeAlertStream() async throws -> (URLSession.AsyncBytes, URLResponse) {
        if preference == .auto && lastProbeAt == .distantPast {
            _ = await probe()
        }
        let base = activeBase
        let url = base.appendingPathComponent("/api/spike-alerts/stream")
        var req = URLRequest(url: url)
        req.httpMethod = "GET"
        req.cachePolicy = .reloadIgnoringLocalCacheData
        req.setValue("text/event-stream", forHTTPHeaderField: "Accept")
        req.setValue("no-cache", forHTTPHeaderField: "Cache-Control")
        return try await sseSession(for: base).bytes(for: req)
    }

    /// Sends a same-origin verified `x-spike-action` POST mutation (used by `/api/spike-alerts/{id}/ack` and `/test`).
    func postSpikeAction<T: Decodable>(_ path: String, action: String, timeout: TimeInterval = 10) async throws -> T {
        if preference == .auto && lastProbeAt == .distantPast {
            _ = await probe()
        }
        let base = activeBase
        let url = base.appendingPathComponent(path)
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.timeoutInterval = timeout
        req.cachePolicy = .reloadIgnoringLocalCacheData
        req.setValue(originHeader(for: base), forHTTPHeaderField: "Origin")
        req.setValue("same-origin", forHTTPHeaderField: "Sec-Fetch-Site")
        req.setValue(action, forHTTPHeaderField: "x-spike-action")
        let (data, response) = try await session(for: base).data(for: req)
        guard let http = response as? HTTPURLResponse else {
            throw APIError(status: 0, message: "响应无效")
        }
        guard (200..<300).contains(http.statusCode) else {
            let msg = (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["detail"] as? String
            throw APIError(status: http.statusCode, message: msg ?? "HTTP \(http.statusCode)")
        }
        return try decoder.decode(T.self, from: data)
    }

    private func mutate<T: Decodable>(method: String, path: String, query: [URLQueryItem] = [], bodyData: Data?, timeout: TimeInterval) async throws -> T {
        var comp = URLComponents(url: activeBase.appendingPathComponent(path), resolvingAgainstBaseURL: false)!
        if !query.isEmpty { comp.queryItems = query }
        guard let url = comp.url else { throw APIError(status: 0, message: "无效请求路径") }
        var req = URLRequest(url: url)
        req.httpMethod = method
        req.timeoutInterval = timeout
        req.cachePolicy = .reloadIgnoringLocalCacheData
        if let bodyData {
            req.httpBody = bodyData
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        let (data, response) = try await session(for: activeBase).data(for: req)
        guard let http = response as? HTTPURLResponse else {
            throw APIError(status: 0, message: "响应无效")
        }
        guard (200..<300).contains(http.statusCode) else {
            let msg = (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["detail"] as? String
            throw APIError(status: http.statusCode, message: msg ?? "HTTP \(http.statusCode)")
        }
        return try decoder.decode(T.self, from: data)
    }

    /// Never use get() for this optional fast path: it can probe or retry over the public tunnel.
    func localTickerInputs() async -> (DesktopTickerSnapshot, DesktopQuoteSnapshot)? {
        guard preference != .remoteOnly, activeBase == Self.localBase,
              let baseline = desktopTickers, baseline.isCurrent(at: Date()),
              let url = URL(string: "/api/monday-fib?compact=true", relativeTo: Self.localBase)?.absoluteURL
        else { return nil }
        let deadline = Date().addingTimeInterval(0.35)
        for attempt in 0..<2 {
            let remaining = deadline.timeIntervalSinceNow
            guard remaining > 0, !Task.isCancelled else { return nil }
            var request = URLRequest(url: url)
            request.timeoutInterval = remaining
            guard let (data, response) = try? await localSession.data(for: request),
                  response.url == url, (response as? HTTPURLResponse)?.statusCode == 200,
                  let feed = try? decoder.decode(DesktopQuoteSnapshot.self, from: data),
                  preference != .remoteOnly, activeBase == Self.localBase, !Task.isCancelled
            else { return nil }
            if attempt == 0 && feed.racedWithUpdate { continue }
            return (baseline, feed)
        }
        return nil
    }

    /// Original direct path for first load, metadata refresh, local alerts and any feed failure.
    func fetchOkxSwapTickers() async -> [String: OkxSwapTickerInfo] {
        guard let url = URL(string: "https://www.okx.com/api/v5/market/tickers?instType=SWAP") else { return [:] }
        var req = URLRequest(url: url)
        req.timeoutInterval = 5
        guard let (data, resp) = try? await session.data(for: req),
              let http = resp as? HTTPURLResponse, http.statusCode == 200,
              let envelope = try? decoder.decode(OkxTickersEnvelope.self, from: data) else {
            return [:]
        }
        let snapshot = DesktopTickerSnapshot(rows: envelope.data, receivedAt: Date())
        guard !snapshot.references.isEmpty else { return [:] }
        desktopTickers = snapshot
        return snapshot.directTickers()
    }

    /// Public read-only OKX SWAP instrument categories (`1` crypto, `3` tokenized stocks, `4` commodities).
    /// Used as a zero-backend fallback so "Hide US Stocks" works identically even when remote/offline.
    func fetchOkxSwapInstrumentCategories() async -> [String: String] {
        guard let url = URL(string: "https://www.okx.com/api/v5/public/instruments?instType=SWAP") else { return [:] }
        var req = URLRequest(url: url)
        req.timeoutInterval = 6
        guard let (data, resp) = try? await session.data(for: req),
              let http = resp as? HTTPURLResponse, http.statusCode == 200,
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let rows = obj["data"] as? [[String: Any]] else {
            return [:]
        }
        var out: [String: String] = [:]
        out.reserveCapacity(rows.count)
        for row in rows {
            guard let instId = row["instId"] as? String, instId.hasSuffix("-USDT-SWAP") else { continue }
            let cat = (row["instCategory"] as? String) ?? String(describing: row["instCategory"] ?? "1")
            out[instId.uppercased()] = cat
        }
        return out
    }

    /// Fast public read-only OKX recent candles fetcher (~150ms for 300 bars on ANY of the 534 USDT-SWAP pairs).
    /// Eliminates cold-symbol 2.5s stall when switching to a coin not yet warmed up on the local monitor cache.
    func fetchOkxDirectCandles(instId: String, period: CandlePeriod, limit: Int = 300) async -> [Candle] {
        if period.isDerived {
            let src = await fetchOkxDirectCandles(instId: instId, period: period.fetchSource, limit: 300)
            return CandleAggregator.aggregate(src, into: period)
        }
        var comps = URLComponents(string: "https://www.okx.com/api/v5/market/candles")
        comps?.queryItems = [
            URLQueryItem(name: "instId", value: instId),
            URLQueryItem(name: "bar", value: period.nativeBar),
            URLQueryItem(name: "limit", value: String(min(300, max(10, limit)))),
        ]
        guard let url = comps?.url else { return [] }
        var req = URLRequest(url: url)
        req.timeoutInterval = 5
        guard let (data, resp) = try? await session.data(for: req),
              let http = resp as? HTTPURLResponse, http.statusCode == 200,
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let rows = obj["data"] as? [[Any]], !rows.isEmpty else {
            return []
        }
        var out: [Candle] = []
        out.reserveCapacity(rows.count)
        for r in rows where r.count >= 6 {
            guard let tMs = Int64(String(describing: r[0])),
                  let o = Double(String(describing: r[1])),
                  let h = Double(String(describing: r[2])),
                  let l = Double(String(describing: r[3])),
                  let c = Double(String(describing: r[4])),
                  let v = Double(String(describing: r[5])) else { continue }
            let confirmed = r.count >= 9 ? (String(describing: r[8]) == "1") : true
            let bar = Candle(time: Double(tMs) / 1000.0, open: o, high: h, low: l, close: c, volume: v, confirmed: confirmed)
            if bar.isValid { out.append(bar) }
        }
        return out.sorted { $0.time < $1.time }
    }

    /// Public read-only OKX historical candles fetcher (used when drilling into finer replay intervals like 5m/15m on OKX strategies).
    func fetchOkxHistoricalCandles(instId: String, period: CandlePeriod, startMs: Int64, endMs: Int64, maxPages: Int = 6) async -> [Candle] {
        if period.isDerived {
            let stepMs = period.ms
            let alignedStart = (startMs / stepMs) * stepMs
            let alignedEnd = (endMs / stepMs) * stepMs + stepMs - 1
            let factor = Int(period.seconds / period.fetchSource.seconds)
            let src = await fetchOkxHistoricalCandles(
                instId: instId, period: period.fetchSource,
                startMs: alignedStart, endMs: alignedEnd, maxPages: maxPages * factor
            )
            return CandleAggregator.aggregate(src, into: period).filter { Int64($0.time * 1000) >= alignedStart && Int64($0.time * 1000) <= endMs }
        }
        var cursorAfter = endMs + Int64(period.seconds * 1000)
        var collected: [Double: Candle] = [:]
        let barParam = period.nativeBar

        for _ in 0..<maxPages {
            var comps = URLComponents(string: "https://www.okx.com/api/v5/market/history-candles")
            comps?.queryItems = [
                URLQueryItem(name: "instId", value: instId),
                URLQueryItem(name: "bar", value: barParam),
                URLQueryItem(name: "after", value: String(cursorAfter)),
                URLQueryItem(name: "limit", value: "300"),
            ]
            guard let url = comps?.url else { break }
            var req = URLRequest(url: url)
            req.timeoutInterval = 8
            guard let (data, resp) = try? await session.data(for: req),
                  let http = resp as? HTTPURLResponse, http.statusCode == 200,
                  let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let rows = obj["data"] as? [[Any]], !rows.isEmpty else {
                break
            }
            var pageMinMs = Int64.max
            for r in rows where r.count >= 6 {
                guard let tMs = Int64(String(describing: r[0])),
                      let o = Double(String(describing: r[1])),
                      let h = Double(String(describing: r[2])),
                      let l = Double(String(describing: r[3])),
                      let c = Double(String(describing: r[4])),
                      let v = Double(String(describing: r[5])) else { continue }
                pageMinMs = min(pageMinMs, tMs)
                if tMs >= startMs && tMs <= endMs {
                    let bar = Candle(time: Double(tMs) / 1000.0, open: o, high: h, low: l, close: c, volume: v, confirmed: true)
                    if bar.isValid { collected[bar.time] = bar }
                }
            }
            if pageMinMs == Int64.max || pageMinMs <= startMs || pageMinMs >= cursorAfter {
                break
            }
            cursorAfter = pageMinMs
        }
        return collected.values.sorted { $0.time < $1.time }
    }

    /// Direct client-side fallback binary probe for a symbol's true earliest OKX candle timestamp (ms) when offline/remote.
    func probeOkxEarliestCandleMs(instId: String, period: CandlePeriod) async -> Double? {
        let p = period.fetchSource
        let stepMs = Int64(max(60.0, p.rawValue == "2m" ? 60.0 : p.seconds) * 1000.0)
        let dayMs: Int64 = 86_400_000
        var lo: Int64 = 1_569_888_000_000 // 2019-10-01 UTC fallback
        let nowMs = Int64(Date().timeIntervalSince1970 * 1000.0)
        var hi: Int64 = nowMs

        if var instComps = URLComponents(string: "https://www.okx.com/api/v5/public/instruments") {
            instComps.queryItems = [
                URLQueryItem(name: "instType", value: "SWAP"),
                URLQueryItem(name: "instId", value: instId),
            ]
            if let url = instComps.url,
               let (data, _) = try? await session.data(from: url),
               let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
               let arr = obj["data"] as? [[String: Any]],
               let ltStr = arr.first?["listTime"] as? String,
               let lt = Int64(ltStr), lt > 0 {
                lo = lt
            }
        }

        func queryOldest(bar: String, afterMs: Int64, limit: Int) async -> Int64? {
            var comps = URLComponents(string: "https://www.okx.com/api/v5/market/history-candles")
            comps?.queryItems = [
                URLQueryItem(name: "instId", value: instId),
                URLQueryItem(name: "bar", value: bar),
                URLQueryItem(name: "after", value: String(afterMs)),
                URLQueryItem(name: "limit", value: String(limit)),
            ]
            guard let url = comps?.url,
                  let (data, resp) = try? await session.data(from: url),
                  let http = resp as? HTTPURLResponse, http.statusCode == 200,
                  let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let rows = obj["data"] as? [[Any]], !rows.isEmpty else {
                return nil
            }
            return rows.compactMap { r -> Int64? in
                guard let first = r.first else { return nil }
                return Int64(String(describing: first))
            }.min()
        }

        let barArg = period.nativeBar
        var best = hi
        for _ in 0..<18 where hi - lo > 240 * stepMs {
            let mid = ((lo + hi) / 2) / stepMs * stepMs
            if let ts = await queryOldest(bar: barArg, afterMs: mid + stepMs, limit: 1) {
                best = min(best, ts)
                hi = ts
            } else {
                lo = mid + stepMs
            }
        }

        if let exact = await queryOldest(bar: barArg, afterMs: best + 2 * stepMs, limit: 300) {
            return Double(min(best, exact))
        }
        return Double(best)
    }
}

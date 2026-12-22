import Foundation

/// A narrow projection of the discipline API. Decimal strings stay exact on the wire.
enum DesktopOrder {
    struct Failure: LocalizedError {
        let message: String
        init(_ message: String) { self.message = message }
        var errorDescription: String? { message }
    }

    struct Account: Decodable, Identifiable, Hashable {
        let id, name, environment: String
    }

    struct Accounts: Decodable {
        let items: [Account]
        let defaultAccountId: String
    }

    struct Quote: Decodable {
        let bid, ask, last: String
        let time: Double
    }

    struct Instrument: Decodable {
        let tick: String
        let tradable: Bool?
    }

    struct Position: Decodable, Equatable {
        let id, symbol, side, stop: String
    }

    struct Limits: Decodable {
        let supported: Bool
        let reason, balanceBasis, balance, symbol: String?
        let symbolUsedNotional, accountUsedNotional, symbolCapMultiple, accountCapMultiple: String?
    }

    struct Policy: Decodable { let slippageRate: String }

    struct Snapshot: Decodable {
        let mode, accountId: String
        let policyRevision: Int
        let serverTime: Double
        let privateError: String?
        let entryLimits: Limits?
        let positions: [Position]
        let quotes: [String: Quote]
        let instruments: [String: Instrument]
        var policy: Policy? = nil
    }

    struct Ticket: Encodable, Equatable {
        let symbol, side, kind, price, stop, balanceMultiple: String
        let takeProfits: [String?]?
        let clientSurface = "desktop"
        let sizingMode = "exposure"
        let fraction = "1"
        // Required legacy hint. The service resolves exchange leverage independently.
        let leverage = 1
    }

    struct Plan: Decodable {
        let quantity, notional, margin, risk, entry, stop: String
        let leverage: Double
        let takeProfitPrices: [String]?
        let addTo, reservedNotional: String?
        let riskLimited: Bool?
    }

    struct AutoStop: Decodable { let stop: String }

    struct Preview: Decodable {
        let mode, previewId: String
        let plan: Plan
        let policyRevision: Int
        let entryLimits: Limits
    }

    struct Entry: Encodable {
        let requestId, previewId: String
        let policyRevision: Int
        let ticket: Ticket
        let confirmedLive = true
    }

    struct Receipt: Decodable {
        let id, status, mode: String
        let message: String?
        var resolved: Bool {
            ["pending", "partially_filled", "filled", "closed", "rejected", "cancelled", "interrupted"].contains(status)
        }

        var title: String {
            switch status {
            case "pending": "限价委托已挂出"
            case "partially_filled": "部分成交，剩余委托等待成交"
            case "filled": "开仓已成交"
            case "closed": "仓位已结束"
            case "rejected": "委托被拒绝"
            case "cancelled": "委托已取消或未送达"
            case "interrupted": "请求已中断"
            default: "正在核对委托"
            }
        }
    }
}

protocol DesktopOrderServing {
    func accounts() async throws -> DesktopOrder.Accounts
    func snapshot(account: String, symbol: String) async throws -> DesktopOrder.Snapshot
    func autoStop(account: String, ticket: DesktopOrder.Ticket) async throws -> DesktopOrder.AutoStop
    func preview(account: String, ticket: DesktopOrder.Ticket) async throws -> DesktopOrder.Preview
    func submit(account: String, entry: DesktopOrder.Entry) async throws -> DesktopOrder.Receipt
    func status(account: String, id: String, fenceMissing: Bool) async throws -> DesktopOrder.Receipt
}

/// Only the independent local service may receive this credential. Never use the chart
/// fallback, a remote proxy, redirects or a credential bundled with the application.
final class DesktopOrderService: NSObject, DesktopOrderServing, URLSessionTaskDelegate {
    private let base: URL
    private let token: String

    static func local() throws -> DesktopOrderService {
        #if DEBUG
        if ProcessInfo.processInfo.environment["SPIKE_ORDER_FIXTURE"] == "1" {
            return DesktopOrderService(port: 8916, token: "ui-fixture-only-not-an-account-secret-123456")
        }
        #endif
        let path = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/SpikeDiscipline/access-token")
        guard let value = try? String(contentsOf: path, encoding: .utf8).trimmingCharacters(in: .whitespacesAndNewlines),
              !value.isEmpty else { throw DesktopOrder.Failure("未找到本机交易服务授权，请检查 Spike 交易服务") }
        return DesktopOrderService(port: 8897, token: value)
    }

    private init(port: Int, token: String) {
        self.base = URL(string: "http://127.0.0.1:\(port)/v1")!
        self.token = token
    }

    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }

    private static let session: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.requestCachePolicy = .reloadIgnoringLocalCacheData
        config.connectionProxyDictionary = [:]
        config.httpShouldSetCookies = false
        return URLSession(configuration: config)
    }()

    private func send<T: Decodable>(_ path: String, account: String, symbol: String? = nil,
                                    body: Data? = nil) async throws -> T {
        var components = URLComponents(url: base.appendingPathComponent(path), resolvingAgainstBaseURL: false)!
        if let symbol { components.queryItems = [URLQueryItem(name: "entry_symbol", value: symbol)] }
        var request = URLRequest(url: components.url!)
        request.timeoutInterval = path == "preview" ? 45 : 12
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        request.setValue(account, forHTTPHeaderField: "X-Spike-Account")
        if let body {
            request.httpMethod = "POST"
            request.httpBody = body
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        let (data, response) = try await Self.session.data(for: request, delegate: self)
        let code = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(code) else {
            let detail = (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["detail"] as? String
            throw DesktopOrder.Failure(detail ?? "本机交易服务返回错误（\(code)）")
        }
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return try decoder.decode(T.self, from: data)
    }

    static func encode(_ value: some Encodable) throws -> Data {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        return try encoder.encode(value)
    }

    func accounts() async throws -> DesktopOrder.Accounts {
        try await send("accounts", account: "primary")
    }

    func snapshot(account: String, symbol: String) async throws -> DesktopOrder.Snapshot {
        try await send("state", account: account, symbol: symbol)
    }

    func autoStop(account: String, ticket: DesktopOrder.Ticket) async throws -> DesktopOrder.AutoStop {
        try await send("auto-stop", account: account, body: Self.encode(ticket))
    }

    func preview(account: String, ticket: DesktopOrder.Ticket) async throws -> DesktopOrder.Preview {
        try await send("preview", account: account, body: Self.encode(ticket))
    }

    func submit(account: String, entry: DesktopOrder.Entry) async throws -> DesktopOrder.Receipt {
        try await send("order-requests", account: account, body: Self.encode(entry))
    }

    func status(account: String, id: String, fenceMissing: Bool) async throws -> DesktopOrder.Receipt {
        let path = "order-requests/\(id)"
        if fenceMissing {
            return try await send(path + "/abandon-unreceived", account: account, body: Data("{}".utf8))
        }
        return try await send(path, account: account)
    }
}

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
        static let paper = Self(id: "desktop-paper", name: "模拟账户", environment: "paper")
        var isPaper: Bool { self == .paper }

        static func mode(for id: String) -> String {
            id == paper.id ? "paper" : "okx_live"
        }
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
        var step, minimum: String?
    }

    struct Position: Decodable, Equatable {
        let id, symbol, side, stop: String
        var entry, remaining: String?
        // Live snapshots retain a slot for each target while protection is pending.
        var takeProfitPrices: [String?]?
        var stages: [Int]?
        var protectionRevision: String?
        var closeStep, closeMinimum: String?
        var quantity, entryFee: String?
        var policy: Policy?
        var protection: String?
        var protectionEditable: Bool?
    }

    struct Pending: Decodable, Equatable {
        let id, symbol, side, price: String
        var expires: Double?
        var stop, revision, quantity, addTo: String?
        var takeProfitPrices: [String]?
        var takeProfitOverrides: [String?]?
    }

    struct Cancellation: Decodable, Identifiable {
        let id, symbol, side, price, reason: String
        let time: Double
    }

    struct PaperHistoryPage: Decodable {
        let mode, accountId: String
        let total: Int
        let items: [PaperOpening]

        func validated() throws -> Self {
            guard mode == "paper", accountId == Account.paper.id, total >= items.count,
                  Set(items.map(\.id)).count == items.count else { throw Failure("无法核对模拟开仓记录") }
            return self
        }
    }

    struct PaperOpening: Decodable, Identifiable {
        enum Status: String, Decodable { case open, partial, closed }
        let id, symbol, side, entry, notional, entryFee: String
        let status: Status
        let opened: Double
        let closed: Double?
        let realizedPnl, exit: String?
        var net: Decimal? { realizedPnl.flatMap { Decimal(string: $0, locale: Locale(identifier: "en_US_POSIX")) } }
    }

    enum PaperAction: Equatable {
        case close(PaperClose)
        case cancel(Pending)

        var id: String {
            switch self {
            case let .close(close): return close.size.id
            case let .cancel(row): return row.id
            }
        }
    }

    struct Limits: Decodable {
        let supported: Bool
        let reason, balanceBasis, balance, symbol: String?
        let symbolUsedNotional, accountUsedNotional, symbolCapMultiple, accountCapMultiple: String?
        var feeAdjustedRoom, collateralNotional: String?
    }

    struct Policy: Decodable, Equatable {
        let slippageRate: String
        var feeRate, riskFraction: String?
        var takeProfits: [[String]]?
    }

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
        var pending: [Pending]? = nil
        var equity: String? = nil
        var pendingTtlSeconds: Int?
        var recentCancellations: [Cancellation]?
        var accountSynced: Bool?
        var privateAt: Double?
        var cooldownUntil: Double?
        var lossStreak: Int?
        var scaleInRemainingBudget: String?
        var chartWritable: Bool?

        var coolingDown: Bool { (cooldownUntil ?? 0) > serverTime }

        func hasVerifiedProtection(_ position: Position) -> Bool {
            guard mode == "okx_live", accountSynced == true, let privateAt,
                  (0...15).contains(serverTime - privateAt), privateError?.isEmpty != false,
                  position.protection == "exchange-verified", position.protectionEditable == true,
                  let prices = position.takeProfitPrices, !prices.isEmpty else { return false }
            return prices.allSatisfy { (DesktopOrder.number($0) ?? 0) > 0 }
        }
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
        var parentSnapshot: Position?
    }

    struct AutoStop: Decodable {
        let stop: String
        var plan: Plan? = nil
    }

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
        let confirmedLive: Bool
    }

    struct Receipt: Decodable {
        let id, status, mode: String
        let message: String?
        var quantity, remaining: String?
        var protection, filledNotional: String?
        var partialCancelled: Bool?
        var remainderCancelled: Bool { status == "partial_cancelled" || partialCancelled == true }
        var needsProtectionCheck: Bool {
            mode == "okx_live" && (remainderCancelled || status == "filled" || status == "partially_filled")
                && protection != "exchange-verified"
        }
        var resolved: Bool {
            !needsProtectionCheck && (remainderCancelled ||
                ["pending", "partially_filled", "filled", "closed", "rejected", "cancelled", "interrupted"].contains(status))
        }

        var automaticReturnID: String? {
            guard resolved, !remainderCancelled, message?.isEmpty != false,
                  status == "pending" || status == "filled" else { return nil }
            return id
        }

        var title: String {
            if remainderCancelled { return "部分成交，余单已撤" }
            return switch status {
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

protocol DesktopPaperManaging {
    func perform(_ action: DesktopOrder.PaperAction) async throws -> DesktopOrder.Receipt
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
final class DesktopOrderService: NSObject, DesktopOrderServing, DesktopPaperManaging, URLSessionTaskDelegate {
    private struct Endpoint {
        let base: URL
        let token: String
    }

    // Resolve exactly one route per request. Never fall back to another
    // environment when authentication, a quote or a request fails.
    private func endpoint(account: String) throws -> Endpoint {
        let paper = account == DesktopOrder.Account.paper.id
        var port = paper ? 8917 : 8897
        let root = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support")
        let file = root.appendingPathComponent(paper ? "SpikeDesktop/Paper/access-token" : "SpikeDiscipline/access-token")
        let token: String?
        #if DEBUG
        if ProcessInfo.processInfo.environment["SPIKE_ORDER_FIXTURE"] == "1" {
            port = paper ? 8918 : 8916
            token = paper ? "fixture-paper-unauthorized-for-live-123456" : "ui-fixture-only-not-an-account-secret-123456"
        } else {
            token = try? String(contentsOf: file, encoding: .utf8)
        }
        #else
        token = try? String(contentsOf: file, encoding: .utf8)
        #endif
        guard let value = token?.trimmingCharacters(in: .whitespacesAndNewlines), !value.isEmpty else {
            throw DesktopOrder.Failure(paper ? "未找到本机模拟服务，请检查模拟账户服务" : "未找到本机实盘交易服务授权")
        }
        let prefix = paper ? "paper/v1" : "v1"
        return Endpoint(base: URL(string: "http://127.0.0.1:\(port)/\(prefix)")!, token: value)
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
                                    query: [URLQueryItem]? = nil, body: Data? = nil) async throws -> T {
        let route = try endpoint(account: account)
        var components = URLComponents(url: route.base.appendingPathComponent(path), resolvingAgainstBaseURL: false)!
        components.queryItems = symbol.map { [URLQueryItem(name: "entry_symbol", value: $0)] } ?? query
        var request = URLRequest(url: components.url!)
        request.timeoutInterval = path == "preview" ? 45 : 12
        request.setValue("Bearer \(route.token)", forHTTPHeaderField: "Authorization")
        request.setValue(account, forHTTPHeaderField: "X-Spike-Account")
        if let body {
            request.httpMethod = "POST"
            request.httpBody = body
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        let (data, response) = try await Self.session.data(for: request, delegate: self)
        let code = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(code) else {
            // A server error can happen after the paper ledger committed. Keep the
            // original request identity so a lost response cannot trigger a retry.
            if path == "order-requests", !(400..<500).contains(code) {
                throw URLError(.badServerResponse)
            }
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
        let live: DesktopOrder.Accounts? = try? await send("accounts", account: "primary")
        let accounts = (live?.items ?? []).filter { $0.environment == "okx_live" && $0.id != DesktopOrder.Account.paper.id }
        return .init(items: [.paper] + accounts, defaultAccountId: DesktopOrder.Account.paper.id)
    }

    func snapshot(account: String, symbol: String) async throws -> DesktopOrder.Snapshot {
        try await send("state", account: account, symbol: symbol)
    }

    func paperHistory(offset: Int, limit: Int) async throws -> DesktopOrder.PaperHistoryPage {
        let page: DesktopOrder.PaperHistoryPage = try await send("history", account: DesktopOrder.Account.paper.id,
            query: [.init(name: "offset", value: String(offset)), .init(name: "limit", value: String(limit))])
        return try page.validated()
    }

    func autoStop(account: String, ticket: DesktopOrder.Ticket) async throws -> DesktopOrder.AutoStop {
        try await send("auto-stop", account: account, body: Self.encode(ticket))
    }

    func preview(account: String, ticket: DesktopOrder.Ticket) async throws -> DesktopOrder.Preview {
        try await send("preview", account: account, body: Self.encode(ticket))
    }

    func submit(account: String, entry: DesktopOrder.Entry) async throws -> DesktopOrder.Receipt {
        let paper = account == DesktopOrder.Account.paper.id
        guard entry.confirmedLive == !paper else { throw DesktopOrder.Failure("确认环境与下单账户不一致") }
        do {
            return try await send("order-requests", account: account, body: Self.encode(entry))
        } catch let error as DesktopOrder.Failure where paper {
            return .init(id: entry.requestId, status: "rejected", mode: "paper", message: error.message)
        }
    }

    func perform(_ action: DesktopOrder.PaperAction) async throws -> DesktopOrder.Receipt {
        struct Command: Encodable {
            let requestId = UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()
        }
        guard action.id.range(of: #"^[a-f0-9]{32}$"#, options: .regularExpression) != nil else {
            throw DesktopOrder.Failure("模拟记录编号无效")
        }
        let account = DesktopOrder.Account.paper.id
        switch action {
        case let .close(close):
            // Older workers only support full close. Never fall back to that route.
            return try await send("positions/\(action.id)/close-quantity", account: account,
                                  body: Self.encode(close.body))
        case .cancel:
            return try await send("orders/\(action.id)/cancel", account: account, body: Self.encode(Command()))
        }
    }

    func status(account: String, id: String, fenceMissing: Bool) async throws -> DesktopOrder.Receipt {
        let path = "order-requests/\(id)"
        if fenceMissing {
            return try await send(path + "/abandon-unreceived", account: account, body: Data("{}".utf8))
        }
        return try await send(path, account: account)
    }
}

extension DesktopOrderService: PaperChartServing {
    func liveChartSnapshot(account: String, symbol: String) async throws -> DesktopOrder.Snapshot {
        guard account != DesktopOrder.Account.paper.id, !account.isEmpty else { throw DesktopOrder.Failure("实盘账户无效") }
        return try await send("chart-state", account: account, symbol: symbol)
    }

    func submitLiveChartChange(_ command: LiveChartCommand) async throws -> String {
        struct Reply: Decodable {
            let id, mode, status, requestId, accountId: String
            var revision, protectionRevision, protection: String?
        }
        let account = command.body.accountId
        guard command.body.confirmedLive, account != DesktopOrder.Account.paper.id,
              command.id.range(of: #"^[A-Za-z0-9]{16,80}$"#, options: .regularExpression) != nil else {
            throw DesktopOrder.Failure("实盘修改编号无效")
        }
        let path = command.position ? "positions/\(command.id)/chart-protection" : "orders/\(command.id)/amend"
        let reply: Reply = try await send(path, account: account, body: Self.encode(command.body))
        guard reply.id == command.id, reply.mode == "okx_live", reply.accountId == account,
              reply.requestId == command.body.requestId,
              reply.status == (command.position ? "verified" : "amended"),
              !command.position || reply.protection == "exchange-verified",
              let revised = command.position ? reply.protectionRevision : reply.revision,
              !revised.isEmpty, revised != command.body.revision else {
            throw DesktopOrder.Failure("实盘修改尚未核实，请核对 OKX 订单")
        }
        return revised
    }

    func amendPaperOrder(_ edit: PaperPendingEdit) async throws -> String {
        struct Reply: Decodable {
            let id, mode, status, revision: String
        }
        let id = edit.order.id
        guard id.range(of: #"^[a-f0-9]{32}$"#, options: .regularExpression) != nil else {
            throw DesktopOrder.Failure("模拟挂单编号无效")
        }
        let result: Reply = try await send("orders/\(id)/amend", account: DesktopOrder.Account.paper.id,
                                           body: Self.encode(edit.body))
        guard result.id == id, result.mode == "paper", result.status == "amended",
              !result.revision.isEmpty, result.revision != edit.body.revision else {
            throw DesktopOrder.Failure("未能核对改单，请刷新挂单")
        }
        return result.revision
    }

    func paperSnapshot(symbol: String) async throws -> DesktopOrder.Snapshot {
        try await snapshot(account: DesktopOrder.Account.paper.id, symbol: symbol)
    }

    func changePaperProtection(_ edit: PaperProtectionEdit) async throws {
        let id = edit.positionID
        guard id.range(of: #"^[a-f0-9]{32}$"#, options: .regularExpression) != nil else {
            throw DesktopOrder.Failure("模拟仓位编号无效")
        }
        let result: DesktopOrder.Receipt = try await send("positions/\(id)/protection",
            account: DesktopOrder.Account.paper.id, body: Self.encode(edit.body))
        guard result.id == id, result.mode == "paper", result.status == "verified" else {
            throw DesktopOrder.Failure("未能核对模拟保护价格，正在刷新")
        }
    }
}

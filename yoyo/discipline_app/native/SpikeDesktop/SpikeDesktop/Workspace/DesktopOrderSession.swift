import Foundation
import Observation

/// A request identity survives a window close, a lost response and an app restart.
/// No credential or re-playable order body is persisted here.
struct DesktopOrderJournal {
    struct Intent: Codable, Equatable {
        let id, account, symbol, side: String
    }
    let url: URL

    static var local: Self {
        var name = "pending-entry.json"
        #if DEBUG
        if ProcessInfo.processInfo.environment["SPIKE_ORDER_FIXTURE"] == "1" { name = "fixture-entry.json" }
        #endif
        return Self(url: FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/SpikeDesktop").appendingPathComponent(name))
    }

    func pending() throws -> Intent? {
        guard FileManager.default.fileExists(atPath: url.path) else { return nil }
        let value = try JSONDecoder().decode(Intent.self, from: Data(contentsOf: url))
        guard value.id.range(of: #"^[a-f0-9]{32}$"#, options: .regularExpression) != nil else {
            throw DesktopOrder.Failure("上笔委托编号异常，请核对本机记录")
        }
        return value
    }

    func save(_ intent: Intent) throws {
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        try JSONEncoder().encode(intent).write(to: url, options: .withoutOverwriting)
        guard try pending() == intent else { throw DesktopOrder.Failure("无法保存委托编号") }
    }

    func resolve(_ intent: Intent) throws {
        guard try pending() == intent else { return }
        try FileManager.default.removeItem(at: url)
    }
}

@MainActor @Observable
final class DesktopOrderSession {
    typealias Order = DesktopOrder
    typealias Intent = DesktopOrderJournal.Intent

    private struct PendingChartLimit {
        let price: Double
        let side: String
    }

    let symbol: String
    let tabID: UUID
    private let journal: DesktopOrderJournal
    private let preferredAccount: String?
    private var api: DesktopOrderServing?
    private(set) var accounts: [Order.Account] = []
    private(set) var account: Order.Account?
    private(set) var market: Order.Market?
    private(set) var review: Order.Review?
    private(set) var intent: Intent?
    private(set) var receipt: Order.Receipt?
    private(set) var busy = false
    private(set) var connectionIssue: String?
    private(set) var chartLimitID: UUID?
    private(set) var automaticPlan: Order.Plan?
    var chartDrag: ChartOrderDrag?
    var selectedSection: PaperBookSection = .entry {
        didSet {
            if selectedSection != .entry {
                chartDrag = nil
                pendingChartLimit = nil
            }
        }
    }
    var issue: String?
    private var pendingChartLimit: PendingChartLimit?
    private(set) var calculatedStop = false
    var marketHandlesRequested = false
    var hasDraft: Bool {
        var initial = Order.Draft()
        if let position = market?.position {
            initial.side = position.side
            initial.stop = position.stop
        }
        return draft != initial || marketHandlesRequested || review != nil
    }
    var showsChartDraft: Bool {
        selectedSection == .entry && intent == nil && market?.snapshot.coolingDown == false && hasDraft
    }
    var draft = Order.Draft() {
        didSet {
            chartDrag = nil
            if draft != oldValue { review = nil; issue = nil }
            if draft.stop != oldValue.stop || draft.side != oldValue.side || draft.price != oldValue.price
                || draft.kind != oldValue.kind || draft.multiple != oldValue.multiple {
                automaticPlan = nil
            }
            if draft.stop != oldValue.stop { calculatedStop = false }
            if calculatedStop, draft.multiple != oldValue.multiple || draft.price != oldValue.price
                || draft.kind != oldValue.kind || draft.side != oldValue.side {
                calculatedStop = false
                draft.stop = ""
            }
        }
    }
    private var generation = UUID()
    private var missingReads = 0
    private var sending = false
    var refreshID = UUID()

    /// Discard only the local ticket. The paper book and a submitted intent
    /// are independent of both the input fields and chart visibility.
    func clearDraft() {
        guard !busy, intent == nil else { return }
        generation = UUID()
        chartLimitID = nil
        pendingChartLimit = nil
        review = nil
        automaticPlan = nil
        calculatedStop = false
        issue = nil
        var empty = Order.Draft()
        if let position = market?.position {
            empty.side = position.side
            empty.stop = position.stop
        }
        draft = empty
        marketHandlesRequested = false
        refreshID = UUID()
    }

    init(symbol: String, tabID: UUID, api: DesktopOrderServing? = nil, journal: DesktopOrderJournal = .local,
         preferredAccount: String? = nil) {
        self.preferredAccount = preferredAccount
        self.symbol = symbol
        self.tabID = tabID
        self.api = api
        self.journal = journal
    }

    func select(_ next: Order.Account) {
        guard intent == nil, !busy, account != next, accounts.contains(next) else { return }
        generation = UUID()
        account = next
        market = nil
        review = nil
        pendingChartLimit = nil
        chartLimitID = nil
        automaticPlan = nil
        selectedSection = .entry
        draft = .init()
        marketHandlesRequested = false
        issue = nil
        connectionIssue = nil
        refreshID = UUID()
    }

    func follow() async {
        while !Task.isCancelled {
            await refresh()
            try? await Task.sleep(for: .seconds(intent == nil ? 2 : 3))
        }
    }

    func refresh() async {
        let current = generation
        do {
            if api == nil { api = DesktopOrderService() }
            guard let api else { return }
            if accounts.isEmpty {
                let result = try await api.accounts()
                guard current == generation, !Task.isCancelled else { return }
                let saved = try journal.pending()
                let allowed = result.items.filter { $0.isPaper || ($0.id != Order.Account.paper.id && $0.environment == "okx_live") }
                let preferred = allowed.first { $0.id == preferredAccount }
                let id = saved?.account ?? preferred?.id ?? result.defaultAccountId
                guard let match = allowed.first(where: { $0.id == id }) else {
                    throw Order.Failure("原交易账户不可用，请核对本机服务")
                }
                accounts = allowed
                account = match
                intent = saved
                if saved != nil {
                    pendingChartLimit = nil
                    chartLimitID = nil
                }
            }
            guard let account else { return }
            if let intent {
                if !sending, receipt?.resolved != true || receipt?.status == "partially_filled" {
                    let status = try await api.status(account: intent.account, id: intent.id, fenceMissing: missingReads >= 6)
                    guard !Task.isCancelled, self.intent == intent else { return }
                    try accept(status, for: intent)
                }
                return
            }
            guard !busy else { return }
            let reviewID = review?.id
            let state = try await api.snapshot(account: account.id, symbol: symbol)
            guard current == generation, !Task.isCancelled, review?.id == reviewID, !busy, intent == nil else { return }
            // Keep an active review immutable unless a newly settled trade
            // has put this very account into cooldown.
            if reviewID != nil {
                guard state.accountId == account.id, state.mode == Order.Account.mode(for: account.id),
                      state.coolingDown else { return }
                review = nil
            }
            let next = try Order.Market(state, account: account.id, symbol: symbol)
            if state.coolingDown {
                pendingChartLimit = nil
                chartDrag = nil
                if market?.snapshot.coolingDown != true { issue = nil }
            }
            if next.position != market?.position {
                automaticPlan = nil
                marketHandlesRequested = false
                draft = .init()
                if let position = next.position { draft.side = position.side; draft.stop = position.stop }
            }
            market = next
            if let pendingChartLimit {
                self.pendingChartLimit = nil
                _ = applyChartLimit(pendingChartLimit.price, side: pendingChartLimit.side, market: next, updatesID: false)
            }
            connectionIssue = nil
        } catch {
            guard current == generation, !Task.isCancelled, review == nil, !busy else { return }
            market = nil
            connectionIssue = error.localizedDescription
        }
    }

    @discardableResult
    func stageChartLimit(price: Double, side: String) -> Bool {
        guard !busy, review == nil, intent == nil else { return false }
        guard price.isFinite, price > 0, side == "long" || side == "short" else {
            issue = "图表选价或方向无效"
            return false
        }
        if let market {
            return applyChartLimit(price, side: side, market: market, updatesID: true)
        }
        pendingChartLimit = .init(price: price, side: side)
        issue = nil
        chartLimitID = UUID()
        return true
    }

    func changeSide(_ side: String) {
        guard !busy, review == nil, intent == nil else { return }
        guard side == "long" || side == "short" else {
            issue = "委托方向无效"
            return
        }
        if let position = market?.position, position.side != side {
            issue = positionDirectionIssue(position.side)
            return
        }
        guard draft.side != side else { return }

        draft.side = side
        draft.stop = ""
        draft.targets = ["", ""]
        issue = nil
    }

    private func applyChartLimit(_ price: Double, side: String, market: Order.Market, updatesID: Bool) -> Bool {
        guard !busy, review == nil, intent == nil else { return false }
        guard !market.snapshot.coolingDown else { return false }
        guard let formatted = Order.chartLimitPrice(price, tick: market.tick) else {
            issue = "图表选价无法按合约最小单位取整"
            return false
        }
        if let position = market.position, position.side != side {
            issue = positionDirectionIssue(position.side)
            return false
        }
        changeSide(side)
        guard draft.side == side else { return false }
        draft.kind = "limit"
        draft.price = formatted
        issue = nil
        selectedSection = .entry
        if updatesID { chartLimitID = UUID() }
        return true
    }

    private func positionDirectionIssue(_ side: String) -> String {
        let direction = side == "long" ? "做多" : side == "short" ? "做空" : "当前"
        return "已有\(direction)仓位，只能同向加仓"
    }

    func calculate(automaticStop: Bool = false) async {
        guard !busy, review == nil, intent == nil, let account, let api, let market else { return }
        guard !market.snapshot.coolingDown else { return }
        let previous = draft
        let current = generation
        let suggest = market.position == nil && (automaticStop || calculatedStop || previous.needsStopSuggestion(market))
        guard !automaticStop || suggest else { return }
        var working = previous
        busy = true
        issue = nil
        defer { busy = false }
        do {
            if suggest {
                let ticket = try previous.ticket(market, automaticStop: true)
                let result = try await api.autoStop(account: account.id, ticket: ticket)
                guard current == generation, previous == draft, !Task.isCancelled else { return }
                let long = ticket.side == "long"
                let reference = ticket.kind == "limit" ? ticket.price : (long ? market.quote.ask : market.quote.bid)
                guard let oneR = Order.number(result.stop),
                      let entry = Order.number(result.plan?.entry ?? reference) else {
                    throw Order.Failure("未取得有效止损价")
                }
                let stop = try Order.suggestedStop(oneR: oneR, entry: entry, long: long, tick: market.tick)
                working.stop = stop.description
                if automaticStop {
                    draft = working
                    calculatedStop = true
                    // Widening changes both sizing and targets. Never reuse the tighter plan.
                    automaticPlan = Order.number(result.plan?.stop) == stop && stop == oneR ? result.plan : nil
                    return
                }
            }
            // A market quote can move between the stop suggestion and preview.
            // Reprice once against the returned entry, never submit from this path.
            for attempt in 0...1 {
                let ticket = try working.ticket(market)
                let result = try await api.preview(account: account.id, ticket: ticket)
                guard current == generation, previous == draft, !Task.isCancelled else { return }
                let checked = try Order.Review(account: account, market: market, ticket: ticket, preview: result)
                if suggest, let entry = Order.number(result.plan.entry), let stop = Order.number(ticket.stop) {
                    let updated = try Order.suggestedStop(oneR: stop, entry: entry, long: ticket.side == "long", tick: market.tick)
                    if updated != stop {
                        guard attempt == 0 else { throw Order.Failure("行情变化，自动止损距离不足 2%，请重新预览") }
                        working.stop = updated.description
                        continue
                    }
                    draft = working
                    calculatedStop = true
                    automaticPlan = ticket.takeProfits == nil ? result.plan : nil
                }
                review = checked
                return
            }
        } catch {
            if current == generation, previous == draft {
                if error.localizedDescription == "风险允许数量低于最小委托量" {
                    issue = Order.ScaleInCapacity(market, draft: previous)?.blocked ??
                        "按当前止损和额度，可委托金额低于合约最小值"
                } else {
                    issue = error.localizedDescription
                }
            }
        }
    }

    func edit() {
        review = nil
        issue = nil
        refreshID = UUID()
    }

    func confirm(_ selected: Order.Review, now: Date = Date()) async {
        guard review?.id == selected.id, selected.account == account, !busy, intent == nil, let api else { return }
        guard now < selected.expires else {
            edit()
            issue = "预览已过期，请重新预览"
            return
        }
        let record = Intent(id: selected.id, account: selected.account.id, symbol: symbol, side: selected.ticket.side)
        do {
            try journal.save(record)
        } catch {
            issue = "无法保存本次请求，未发送。请重新打开面板核对上笔记录"
            return
        }
        intent = record
        review = nil
        market = nil
        sending = true
        defer { sending = false }
        do {
            let result = try await api.submit(account: record.account, entry: selected.entry)
            try accept(result, for: record)
        } catch {
            // A timeout is ambiguous. The poller only reads back the original ID.
            connectionIssue = "未收到有效回执，正在按原编号核对。不会重复发送"
        }
    }

    private func accept(_ result: Order.Receipt, for record: Intent) throws {
        guard result.id == record.id, result.mode == Order.Account.mode(for: record.account), intent == record else {
            throw Order.Failure("回执编号或环境不一致，继续核对")
        }
        missingReads = result.status == "not_found" ? missingReads + 1 : 0
        if result.resolved { try journal.resolve(record) }
        receipt = result
        connectionIssue = nil
    }

    @discardableResult
    func managePaper(_ action: Order.PaperAction) async -> Bool {
        guard account?.isPaper == true, let api = api as? DesktopPaperManaging,
              let snapshot = market?.snapshot, snapshot.mode == "paper",
              snapshot.accountId == Order.Account.paper.id, !busy,
              review == nil, intent == nil else { return false }
        switch action {
        case let .close(close):
            guard snapshot.positions.contains(close.size.row) else {
                issue = "模拟仓位已变化，请重新选择平仓数量"
                return false
            }
        case let .cancel(row): guard snapshot.pending?.contains(row) == true else { return false }
        }
        generation = UUID()
        busy = true
        issue = nil
        let success: Bool
        do {
            let result = try await api.perform(action)
            switch action {
            case let .close(close):
                guard close.matches(result) else { throw Order.Failure("模拟平仓回执不一致，请核对剩余持仓") }
            case .cancel:
                guard result.mode == "paper", result.id == action.id, result.status == "cancelled" else {
                    throw Order.Failure("请核对模拟账户中的最新挂单")
                }
            }
            success = true
        } catch {
            issue = (error as? Order.Failure)?.message ?? "未能确认模拟操作结果，请核对最新持仓和挂单"
            success = false
        }
        busy = false
        await refresh()
        return success
    }

    @discardableResult
    func returnAfterSuccess(_ id: String) -> Bool {
        guard receipt?.automaticReturnID == id, intent?.id == id else { return false }
        selectedSection = account?.isPaper == true ? PaperBookSection.after(receipt?.status) : .entry
        startNext()
        return true
    }

    func startNext() {
        guard receipt?.resolved == true else { return }
        generation = UUID()
        receipt = nil
        intent = nil
        missingReads = 0
        marketHandlesRequested = false
        automaticPlan = nil
        calculatedStop = false
        issue = nil
        draft = .init()
        refreshID = UUID()
    }
}

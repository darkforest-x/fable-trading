import Foundation
import Observation

/// The chart outlives the order ticket. Changes to the active tab, market or
/// account invalidate in-flight reads and any unfinished mouse gesture.
@MainActor @Observable
final class PaperChartSession {
    struct Context: Equatable {
        let tab: UUID
        let symbol: String
        let period: CandlePeriod
        var account: DesktopOrder.Account = .paper
    }

    var drag: PaperChartDrag?
    var pendingDrag: ChartOrderDrag?
    var amendment: PaperPendingEdit?
    private(set) var pendingTick: Decimal?
    private(set) var pendingBasis: ProtectionEstimate.Basis?
    private var pendingQuoteTime: Double?
    private(set) var amending = false
    private(set) var liveReview: LiveChartReview?
    private(set) var sendingLive = false
    private var privateAt: Double?
    private var pendingBlocked = false
    private(set) var liveWritable = false

    private func synchronized(at now: Double) -> Bool {
        guard context?.account.isPaper == false else { return true }
        guard let privateAt else { return false }
        return (0...15).contains(now - privateAt)
    }

    var canAmend: Bool {
        guard !amending, !sendingLive, !unavailable, saving == nil, drag == nil, pendingTick != nil,
              let context, let pending, pending.revision?.isEmpty == false,
              let time = pendingQuoteTime else { return false }
        let now = Date().timeIntervalSince1970
        guard (0...15).contains(now - time) else { return false }
        if context.account.isPaper { return (pending.expires ?? 0) > now }
        return liveWritable && !pendingBlocked && synchronized(at: now) && (pending.expires ?? .infinity) > now
    }
    var hover: PaperLevel?
    var showAll = false

    @discardableResult
    func cancelDrag() -> Bool {
        guard drag != nil || pendingDrag != nil || amendment != nil || liveReview != nil else { return false }
        liveReview = nil
        pendingDrag = nil
        amendment = nil
        drag = nil
        hover = nil
        return true
    }

    private let api: PaperChartServing
    private(set) var context: Context?
    private(set) var position: PaperChartPosition?
    private(set) var pending: DesktopOrder.Pending?
    private(set) var unavailable = false
    private(set) var saving: PaperLevel?
    @ObservationIgnored private var epoch = UUID()

    init(api: PaperChartServing = DesktopOrderService()) {
        self.api = api
    }

    func follow(_ next: Context?) async {
        if Task.isCancelled { return }
        activate(next)
        guard let next else { return }
        while !Task.isCancelled, context == next {
            if saving == nil && !amending && !sendingLive { await refresh() }
            try? await Task.sleep(for: .seconds(1))
        }
    }

    func activate(_ next: Context?) {
        epoch = UUID()
        liveReview = nil
        privateAt = nil
        liveWritable = false
        pendingBlocked = false
        pendingDrag = nil
        amendment = nil
        pendingTick = nil
        pendingBasis = nil
        pendingQuoteTime = nil
        amending = false
        drag = nil
        hover = nil
        showAll = false
        context = next
        position = nil
        pending = nil
        unavailable = false
        saving = nil
    }

    func refresh() async {
        guard let context else { return }
        let current = epoch
        do {
            let account = context.account
            let snapshot = try await account.isPaper ? api.paperSnapshot(symbol: context.symbol)
                : api.liveChartSnapshot(account: account.id, symbol: context.symbol)
            guard !Task.isCancelled, epoch == current else { return }
            guard snapshot.accountId == account.id, snapshot.mode == account.environment,
                  account.isPaper || (account.environment == "okx_live" && account.id != DesktopOrder.Account.paper.id)
            else { throw DesktopOrder.Failure("账户已变化") }
            if !account.isPaper {
                privateAt = snapshot.privateAt
                guard snapshot.accountSynced == true, snapshot.privateError?.isEmpty != false,
                      synchronized(at: snapshot.serverTime), synchronized(at: Date().timeIntervalSince1970)
                else { throw DesktopOrder.Failure("实盘同步中") }
                liveWritable = snapshot.chartWritable == true
                pendingBlocked = snapshot.coolingDown
                if !liveWritable { cancelDrag() }
            }
            let next = PaperChartPosition(snapshot, symbol: context.symbol, account: account)
            unavailable = snapshot.privateError?.isEmpty == false || next.map {
                !(0...15).contains(snapshot.serverTime - $0.quotedAt)
            } == true
            let matches = snapshot.pending?.filter { $0.symbol == context.symbol } ?? []
            let order = matches.count == 1 ? matches.first : nil
            let spec = snapshot.instruments[context.symbol]
            let tick = spec.flatMap { DesktopOrder.input($0.tick) }
            if order != pending || tick != pendingTick || unavailable {
                pendingDrag = nil
                amendment = nil
                pending = order
            }
            pendingTick = tick
            pendingQuoteTime = snapshot.quotes[context.symbol]?.time
            pendingBasis = order == nil ? nil : ProtectionEstimate.Basis(snapshot.policy, step: spec?.step)
            if next?.revision != position?.revision || next?.id != position?.id || unavailable {
                drag = nil
                hover = nil
            }
            if next?.id != position?.id { showAll = false }
            if next != position { position = next }
            if let review = liveReview, !matchesLive(review) { cancelDrag() }
        } catch {
            if epoch == current, !Task.isCancelled {
                unavailable = true
                liveWritable = false
                pending = nil
                if !context.account.isPaper || error is DesktopOrder.Failure { position = nil }
                cancelDrag()
            }
        }
    }

    func fresh(_ position: PaperChartPosition, now: Date = Date()) -> Bool {
        !unavailable && synchronized(at: now.timeIntervalSince1970) &&
            (0...15).contains(now.timeIntervalSince1970 - position.quotedAt)
    }

    private func matchesLive(_ review: LiveChartReview) -> Bool {
        guard context == review.context, review.context.account.environment == "okx_live",
              liveWritable, !sendingLive, !amending, saving == nil else { return false }
        if let edit = review.pendingEdit { return canAmend && pending == edit.order }
        guard let position, fresh(position), position.id == review.rowID,
              position.revision == review.revision, position.long == review.long,
              position.reason(review.level, price: review.price) == nil else { return false }
        return position.price(review.level) == review.oldPrice
    }

    func stageLive(_ edit: PaperPendingEdit) throws {
        guard let context, liveReview == nil else { throw DesktopOrder.Failure("请先核对当前修改") }
        let long = edit.order.side == "long"
        if edit.level == .stop, long ? edit.price < edit.oldPrice : edit.price > edit.oldPrice {
            throw DesktopOrder.Failure("止损只能收紧")
        }
        let order = edit.order
        let levels = ChartOrderLevel.pendingLevels(order)
        guard let entry = edit.level == .entry ? edit.price : order.price(at: .entry) else {
            throw DesktopOrder.Failure("委托价已变化")
        }
        var last = entry
        for item in levels where item.id != .pending {
            let price = item.pendingLevel == edit.level ? edit.price : item.price
            if item.id == .stop {
                guard long ? price < entry : price > entry else { throw DesktopOrder.Failure("止损不能越过委托价") }
            } else {
                guard long ? price > last : price < last else { throw DesktopOrder.Failure("止盈不能越过委托价或其他档位") }
                last = price
            }
        }
        let review = LiveChartReview(context: context, rowID: edit.order.id, revision: edit.body.revision,
            long: long, level: edit.level, oldPrice: edit.oldPrice, price: edit.price,
            pendingEdit: edit, positionDrag: nil)
        guard matchesLive(review) else { throw DesktopOrder.Failure("实盘挂单已变化，请重新核对") }
        liveReview = review
    }

    func stageLive(_ drag: PaperChartDrag) throws {
        guard let context, let position, !drag.outside, liveReview == nil,
              position.levels.contains(drag.level), position.price(drag.level) != drag.preview
        else { throw DesktopOrder.Failure("请重新核对当前持仓") }
        let review = LiveChartReview(context: context, rowID: drag.id, revision: drag.revision,
            long: position.long, level: drag.level, oldPrice: position.price(drag.level), price: drag.preview,
            pendingEdit: nil, positionDrag: drag)
        guard matchesLive(review) else { throw DesktopOrder.Failure("实盘持仓已变化，请重新核对") }
        liveReview = review
    }

    func confirmLive(_ id: String, in source: Context) async -> String? {
        guard let review = liveReview, review.id == id, review.context == source else { return nil }
        liveReview = nil
        guard matchesLive(review) else { return "实盘委托或行情已变化，请重新核对" }
        let command = LiveChartCommand(confirmed: review)
        epoch = UUID()
        let current = epoch
        sendingLive = true
        defer { sendingLive = false }
        let revision: String
        do {
            revision = try await api.submitLiveChartChange(command)
        } catch {
            guard current == epoch else { return nil }
            await refresh()
            return (error as? DesktopOrder.Failure)?.message ?? "实盘修改结果待核对，请查看 OKX"
        }
        guard current == epoch else { return nil }
        await refresh()
        guard current == epoch else { return nil }
        let verified: Bool
        if command.position, let position {
            verified = position.id == command.id && position.revision == revision &&
                position.levels.contains(review.level) && position.price(review.level) == review.price
        } else {
            verified = !command.position && pending?.id == command.id && pending?.revision == revision &&
                pending?.price(at: review.level) == review.price
        }
        guard !unavailable, verified, revision != review.revision else { return "实盘状态已变化，请核对 OKX" }
        return "实盘 \(review.label) 已更新至 \(review.price)"
    }

    func amend(_ edit: PaperPendingEdit, in source: Context) async -> String? {
        guard source.account.isPaper, context == source, canAmend, pending == edit.order else { return "行情或挂单已变化，请重新核对" }
        epoch = UUID()
        let current = epoch
        amending = true
        let errorMessage: String?
        var revision: String?
        do {
            revision = try await api.amendPaperOrder(edit)
            errorMessage = nil
        } catch {
            errorMessage = (error as? DesktopOrder.Failure)?.message ?? "改单结果待核对，请刷新挂单"
        }
        guard current == epoch else { return nil }
        await refresh()
        guard current == epoch else { return nil }
        amending = false
        if let errorMessage { return errorMessage }
        guard let pending, pending.id == edit.order.id, pending.revision == revision,
              pending.price(at: edit.level) == edit.price else { return "挂单状态已变化，请核对成交和委托" }
        return "模拟挂单\(edit.title)已更新至 \(edit.price)"
    }

    func apply(_ edit: PaperProtectionEdit, level: PaperLevel, in source: Context) async -> String? {
        guard source.account.isPaper, context == source, saving == nil, let position,
              position.id == edit.positionID, position.revision == edit.body.protectionRevision,
              fresh(position) else { return "模拟持仓或行情已变化，请重试" }
        epoch = UUID()
        let current = epoch
        saving = level
        let errorMessage: String?
        do {
            try await api.changePaperProtection(edit)
            errorMessage = nil
        } catch let error as DesktopOrder.Failure {
            errorMessage = error.message
        } catch {
            errorMessage = "模拟服务连接中断，请核对最新保护价"
        }
        guard current == epoch else { return nil }
        await refresh()
        guard current == epoch else { return nil }
        saving = nil
        if let errorMessage { return errorMessage }
        guard !unavailable, let updated = self.position, updated.id == position.id,
              updated.levels.contains(level), updated.price(level) == edit.price else { return "模拟仓位已变化，请核对最新状态" }
        return "模拟\(level.title) 已更新至 \(updated.price(level))"
    }
}

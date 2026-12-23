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
    }

    var drag: PaperChartDrag?
    var pendingDrag: ChartOrderDrag?
    var amendment: PaperPendingEdit?
    private(set) var pendingTick: Decimal?
    private(set) var pendingBasis: ProtectionEstimate.Basis?
    private var pendingQuoteTime: Double?
    private(set) var amending = false
    var canAmend: Bool {
        guard !amending, !unavailable, saving == nil, drag == nil, pendingTick != nil,
              let pending, pending.revision?.isEmpty == false, let time = pendingQuoteTime,
              let expires = pending.expires else { return false }
        let now = Date().timeIntervalSince1970
        return (0...15).contains(now - time) && expires > now
    }
    var hover: PaperLevel?
    var showAll = false

    @discardableResult
    func cancelDrag() -> Bool {
        guard drag != nil || pendingDrag != nil || amendment != nil else { return false }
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
            if saving == nil && !amending { await refresh() }
            try? await Task.sleep(for: .seconds(1))
        }
    }

    func activate(_ next: Context?) {
        epoch = UUID()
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
            let snapshot = try await api.paperSnapshot(symbol: context.symbol)
            guard !Task.isCancelled, epoch == current else { return }
            guard snapshot.accountId == DesktopOrder.Account.paper.id, snapshot.mode == "paper" else {
                cancelDrag()
                position = nil
                pending = nil
                return
            }
            let next = PaperChartPosition(snapshot, symbol: context.symbol)
            unavailable = snapshot.privateError?.isEmpty == false || next.map {
                !(0...15).contains(snapshot.serverTime - $0.quotedAt)
            } == true
            // The paper book allows only one pending entry per contract.
            let order = snapshot.pending?.first { $0.symbol == context.symbol }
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
            if next?.revision != position?.revision || unavailable {
                drag = nil
                hover = nil
            }
            if next?.id != position?.id { showAll = false }
            if next != position { position = next }
        } catch {
            if epoch == current, !Task.isCancelled { unavailable = true; pending = nil; cancelDrag() }
        }
    }

    func fresh(_ position: PaperChartPosition, now: Date = Date()) -> Bool {
        !unavailable && (0...15).contains(now.timeIntervalSince1970 - position.quotedAt)
    }

    func amend(_ edit: PaperPendingEdit, in source: Context) async -> String? {
        guard context == source, canAmend, pending == edit.order else { return "行情或挂单已变化，请重新核对" }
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
        guard context == source, saving == nil, let position,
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

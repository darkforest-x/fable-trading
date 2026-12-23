import SwiftUI

/// A menu selection stages one draft. Only the order review can create an intent.
struct ChartLimitChoice {
    let label: String
    let side: String?
    let select: @MainActor (String) -> Void
}

extension DesktopCandleCanvas {
    var orderStore: WorkspaceStore? {
        guard let store = tradeWorkspace, store.orderContext != nil,
              store.activeTab.symbol == symbol, store.activeTab.effectivePeriod == period,
              replayPayload == nil, replayCutoffTime == nil, !isReplayPicking, !isBarReplayActive else { return nil }
        return store
    }

    func chartLimitChoice(at point: CGPoint, mapper: ChartCoordinateMapper) -> ChartLimitChoice? {
        guard let store = orderStore, mapper.plot.contains(point), !store.hasModalOverlayOpen else { return nil }
        let selected = store.orderSession
        guard selected?.busy != true, selected?.review == nil, selected?.intent == nil,
              store.paperChart.liveReview == nil, !store.paperChart.sendingLive else { return nil }
        let price = mapper.price(forY: point.y)
        guard price.isFinite, price > 0 else { return nil }
        let context = store.orderContext
        let period = store.activeTab.effectivePeriod
        let accountID = store.orderAccountID
        let tick = selected?.market?.tick ?? activePaperChart?.position?.tick
        let display = tick.flatMap { DesktopOrder.chartLimitPrice(price, tick: $0) } ?? PriceFormatter.format(price)
        let side = selected?.market?.position?.side ?? activePaperChart?.position.map { $0.long ? "long" : "short" }
        return ChartLimitChoice(label: display, side: side) { [weak store] side in
            guard let store, store.orderContext == context, store.activeTab.effectivePeriod == period,
                  store.orderAccountID == accountID, store.orderSession === selected, !store.hasModalOverlayOpen else { return }
            let order = selected ?? DesktopOrderSession(symbol: store.activeTab.symbol, tabID: store.activeTab.id,
                                                        preferredAccount: accountID)
            guard order.tabID == store.activeTab.id, order.symbol == store.activeTab.symbol else { return }
            if order.stageChartLimit(price: price, side: side) {
                if selected == nil { store.orderSession = order }
            } else if let issue = order.issue { store.showToast(issue) }
        }
    }
}

/// Draft levels are independent of the paper book. Estimated targets come
/// from the same cost-aware sizing plan as the stop, never a client-side R multiple.
struct ChartOrderLevel: Identifiable, Equatable {
    enum Kind: Hashable {
        case limit, market, stop, target(Int), pending
    }

    let id: Kind
    let price: Decimal
    let long: Bool

    var caption: String {
        switch id {
        case .limit, .pending: return long ? "LMT ▲" : "LMT ▼"
        case .market: return long ? "MKT ▲" : "MKT ▼"
        case .stop: return "SL"
        case .target(let index): return "TP\(index + 1)"
        }
    }

    static func levels(draft: DesktopOrder.Draft, plan: DesktopOrder.Plan?, adding: Bool,
                       reference: Decimal? = nil) -> [Self] {
        var levels = [Self]()
        let long = draft.side == "long"
        func add(_ kind: Kind, _ value: Decimal?) {
            if let value, value > 0 { levels.append(Self(id: kind, price: value, long: long)) }
        }
        if draft.kind == "limit" { add(.limit, DesktopOrder.input(draft.price)) }
        else if let plan { add(.market, DesktopOrder.number(plan.entry)) }
        else if !adding { add(.market, reference) }
        guard !adding else { return levels }
        add(.stop, DesktopOrder.input(draft.stop))
        for (index, custom) in draft.targets.enumerated() {
            let automatic = plan?.takeProfitPrices.flatMap { $0.indices.contains(index) ? $0[index] : nil }
            add(.target(index), custom.isEmpty ? DesktopOrder.number(automatic) : DesktopOrder.input(custom))
        }
        return levels
    }

    static func pendingLevels(_ order: DesktopOrder.Pending) -> [Self] {
        let long = order.side == "long"
        guard long || order.side == "short", let entry = order.price(at: .entry) else { return [] }
        var result = [Self(id: .pending, price: entry, long: long)]
        if let stop = order.price(at: .stop) { result.append(.init(id: .stop, price: stop, long: long)) }
        for i in (order.takeProfitPrices ?? []).indices {
            if let price = order.price(at: .target(i)) {
                result.append(.init(id: .target(i), price: price, long: long))
            }
        }
        return result
    }

    // Preview only automatic targets when repricing a resting entry or stop.
    // Explicit tiers keep their trigger, as they do in the paper book.
    static func pendingEstimate(_ order: DesktopOrder.Pending, basis: ProtectionEstimate.Basis,
                                tick: Decimal, moving: Self?) -> ProtectionEstimate? {
        guard order.addTo == nil, tick > 0, let size = DesktopOrder.input(order.quantity ?? "") else { return nil }
        func price(_ level: PaperLevel) -> Decimal? {
            if let moving, moving.pendingLevel == level { return moving.price }
            return order.price(at: level)
        }
        guard let entry = price(.entry), let stop = price(.stop) else { return nil }
        let long = order.side == "long"
        let distance = long ? entry - stop : stop - entry
        guard distance > 0 else { return nil }
        let risk = distance + entry * (2 * basis.fee + basis.slip)
        let repricing = moving?.id == .pending || moving?.id == .stop
        let targets = basis.fractions.indices.map { i -> Decimal? in
            if repricing, let overrides = order.takeProfitOverrides, overrides.indices.contains(i), overrides[i] == nil {
                return basis.automatic(i, entry: entry, risk: risk, long: long, tick: tick)
            }
            return price(.target(i))
        }
        return ProtectionEstimate(basis: basis, long: long, entry: entry, entryFee: entry * size * basis.fee,
                                  original: size, remaining: size, stop: stop, prices: targets)
    }

    var pendingLevel: PaperLevel? {
        switch id {
        case .pending: return .entry
        case .target(let index): return .target(index)
        case .stop: return .stop
        case .limit, .market: return nil
        }
    }

    func adjustedPrice(_ point: CGPoint, from start: CGPoint? = nil, in mapper: ChartCoordinateMapper, tick: Decimal) -> String? {
        guard mapper.plot.contains(point) else { return nil }
        // When adjacent labels were separated, drag by the same distance as
        // the pointer instead of jumping the line to the center of its label.
        let y = mapper.y(forPrice: NSDecimalNumber(decimal: price).doubleValue)
        let offset = start.map { y - $0.y } ?? 0
        let useOffset = (mapper.plot.minY...mapper.plot.maxY).contains(y)
        let end = useOffset ? point.y + offset : point.y
        guard (mapper.plot.minY...mapper.plot.maxY).contains(end) else { return nil }
        return DesktopOrder.chartLimitPrice(mapper.price(forY: end), tick: tick)
    }

    func protectionIssue(entry: Decimal, targets: [String]) -> String? {
        let side = long ? "做多" : "做空"
        switch id {
        case .stop:
            guard long ? price < entry : price > entry else {
                return side + (long ? "止损应低于入场价" : "止损应高于入场价")
            }
        case .target(let index):
            guard long ? price > entry : price < entry else {
                return side + (long ? "止盈应高于入场价" : "止盈应低于入场价")
            }
            let other = index == 0 ? 1 : 0
            if targets.indices.contains(other), let sibling = DesktopOrder.input(targets[other]) {
                let first = index == 0 ? price : sibling
                let second = index == 0 ? sibling : price
                guard long ? second > first : second < first else {
                    return side + (long ? " TP2 应高于 TP1" : " TP2 应低于 TP1")
                }
            }
        default: break
        }
        return nil
    }

    func isEditable(adding: Bool) -> Bool {
        switch id {
        case .limit: return true
        case .stop, .target: return !adding
        case .market, .pending: return false
        }
    }
}

struct ChartOrderLayout {
    typealias Kind = ChartOrderLevel.Kind

    struct Row: Identifiable {
        let level: ChartOrderLevel
        let y: CGFloat
        var center: CGFloat
        var frame = CGRect.zero
        var id: Kind { level.id }
    }

    struct Handle: Identifiable {
        let kind: Kind
        let frame: CGRect
        let title: String
        var id: Kind { kind }
    }

    struct Hit {
        let level: ChartOrderLevel
        let creating: Bool
    }

    let rows: [Row]
    let handles: [Handle]

    init(levels: [ChartOrderLevel], mapper: ChartCoordinateMapper, topInset: CGFloat,
         allowsProtection: Bool = false, leftAligned: Bool = false, moving: ChartOrderLevel? = nil,
         pointer: CGPoint? = nil) {
        // Base handle availability on the original draft. A temporary line
        // must not consume its own handle or replace the entry during a drag.
        var missing: [Kind] = []
        if allowsProtection {
            let ids = Set(levels.map(\.id))
            if !ids.contains(.stop) { missing.append(.stop) }
            if !ids.contains(.target(0)) { missing.append(.target(0)) }
            else if !ids.contains(.target(1)) { missing.append(.target(1)) }
        }
        var visible = levels
        if let moving {
            if let index = visible.firstIndex(where: { $0.id == moving.id }) { visible[index] = moving }
            else { visible.append(moving) }
        }
        var rows = visible.map { level in
            let y = mapper.y(forPrice: NSDecimalNumber(decimal: level.price).doubleValue)
            return Row(level: level, y: y, center: y)
        }.sorted { $0.y < $1.y }
        let plot = mapper.plot
        let gap = min(27, plot.height / CGFloat(max(1, rows.count)))
        let bottom = plot.maxY - gap * 0.5
        var next = min(plot.minY + topInset + gap * 0.5, bottom - gap * CGFloat(max(0, rows.count - 1)))
        var handles: [Handle] = []
        let right = plot.maxX - TradeReferenceBox.axisInset
        let available = max(0, right - plot.minX - 16)
        let hasStop = visible.contains { $0.id == .stop }
        for i in rows.indices {
            let last = bottom - gap * CGFloat(rows.count - i - 1)
            let center = min(last, max(next, rows[i].y))
            rows[i].center = center
            next = center + gap
            let isEntry = rows[i].id == .limit || rows[i].id == .market
            let extras = isEntry && available >= 156 ? missing : []
            let extraWidth = CGFloat(extras.count) * 39
            let compactWidth: CGFloat = rows[i].id == .pending ? 136 : isEntry ? 115 : 100
            let anchor = leftAligned ? plot.minX + 16 : right - extraWidth
            let compact = CGRect(x: leftAligned ? anchor : anchor - compactWidth, y: center - 11.5,
                                 width: compactWidth, height: 23)
            let details = moving != nil || pointer.map(compact.contains) == true
            let badgeWidth: CGFloat
            switch rows[i].id {
            case .stop: badgeWidth = details ? 175 : compactWidth
            case .target: badgeWidth = details ? 224 : compactWidth
            case .limit, .market: badgeWidth = details && hasStop ? 246 : compactWidth
            case .pending: badgeWidth = compactWidth
            }
            let width = min(badgeWidth, available - extraWidth)
            let x = leftAligned ? anchor : anchor - width
            let frame = CGRect(x: x, y: center - 11.5, width: width, height: 23)
            rows[i].frame = frame
            for (index, kind) in extras.enumerated() {
                let rect = CGRect(x: frame.maxX + 4 + CGFloat(index) * 39, y: frame.minY, width: 35, height: frame.height)
                let name = kind == .stop ? "SL" : kind == .target(1) ? "TP2" : "TP"
                handles.append(.init(kind: kind, frame: rect, title: name))
            }
        }
        self.rows = rows
        self.handles = handles
    }

    func hit(_ point: CGPoint) -> Hit? {
        if let handle = handles.first(where: { $0.frame.insetBy(dx: -1, dy: -1).contains(point) }),
           let entry = rows.first(where: { $0.id == .limit || $0.id == .market })?.level {
            return Hit(level: .init(id: handle.kind, price: entry.price, long: entry.long), creating: true)
        }
        guard let row = rows.first(where: { $0.frame.insetBy(dx: 0, dy: -1).contains(point) }) else { return nil }
        return Hit(level: row.level, creating: false)
    }
}

struct ChartOrderDrag {
    let original: ChartOrderLevel
    let start: CGPoint
    let period: CandlePeriod
    let tick: Decimal
    var creating = false
    var preview: ChartOrderLevel?

    mutating func update(_ point: CGPoint, mapper: ChartCoordinateMapper) {
        guard abs(point.y - start.y) >= 2,
              let raw = original.adjustedPrice(point, from: creating ? nil : start, in: mapper, tick: tick),
              let price = DesktopOrder.input(raw) else { preview = nil; return }
        preview = .init(id: original.id, price: price, long: original.long)
    }
}

extension DesktopOrderSession {
    var chartEntryPrice: Decimal? {
        guard let market else { return nil }
        if draft.kind == "limit" { return DesktopOrder.input(draft.price) }
        if let plan = review?.preview.plan ?? automaticPlan { return DesktopOrder.number(plan.entry) }
        guard market.fresh, market.budget.room > 0, market.position == nil else { return nil }
        let long = draft.side == "long"
        guard let best = DesktopOrder.number(long ? market.quote.ask : market.quote.bid) else { return nil }
        let slip = calculatedStop ? DesktopOrder.number(market.snapshot.policy?.slippageRate) ?? 0 : 0
        return best * (1 + (long ? slip : -slip))
    }

    /// Fit only complete, calculated levels. Ignore transient cursor prices
    /// and partial text input so dragging never moves its own price scale.
    var chartFitPrices: [Double] {
        guard showsChartDraft, let market else { return [] }
        if let plan = review?.preview.plan ?? automaticPlan {
            var prices = [plan.entry, plan.stop]
            for (index, target) in (plan.takeProfitPrices ?? []).enumerated()
                where review != nil || (draft.targets.indices.contains(index) && draft.targets[index].isEmpty) {
                prices.append(target)
            }
            return prices.compactMap { Double($0) }.filter { $0.isFinite && $0 > 0 }
        }
        guard calculatedStop, let entry = chartEntryPrice, let stop = DesktopOrder.input(draft.stop) else { return [] }
        let estimate = ProtectionEstimate.draft(draft, market: market, automatic: nil)
        var prices = [entry, stop]
        for index in draft.targets.indices where draft.targets[index].isEmpty {
            if let price = estimate?.targets[index]?.price { prices.append(price) }
        }
        return prices.map { NSDecimalNumber(decimal: $0).doubleValue }
    }

    var chartEstimate: ProtectionEstimate? {
        guard let market else { return nil }
        if let review {
            return ProtectionEstimate.reviewed(review.preview.plan, market: market, long: review.ticket.side == "long")
        }
        var moving = draft
        var plan = automaticPlan
        if let level = chartDrag?.preview {
            switch level.id {
            case .stop:
                moving.stop = level.price.description
                plan = nil
            case .target(let index):
                moving.targets[index] = level.price.description
            case .limit:
                moving.price = level.price.description
                plan = nil
            case .market, .pending: break
            }
        }
        return ProtectionEstimate.draft(moving, market: market, automatic: plan)
    }

    func chartProtectionIssue(for level: ChartOrderLevel) -> String? {
        guard level.id != .limit else { return nil }
        guard let entry = chartEntryPrice else { return "请先确认入场价" }
        return level.protectionIssue(entry: entry, targets: draft.targets)
    }
}

extension DesktopCandleCanvas {
    func orderOverlay(_ mapper: ChartCoordinateMapper, resting: Bool = false) -> ChartOrderOverlay? {
        guard let store = orderStore, store.showTradeLevels,
              resting ? activePaperChart?.pending != nil : store.orderSession?.showsChartDraft == true else { return nil }
        return ChartOrderOverlay(store: store, mapper: mapper, pending: resting ? activePaperChart?.pending : nil,
                                 palette: palette, topInset: paperTopInset, allowEditing: activeTool == .select,
                                 pointer: controller.hoverPoint)
    }

    func pendingHit(_ point: CGPoint, mapper: ChartCoordinateMapper) -> ChartOrderLayout.Hit? {
        guard let overlay = orderOverlay(mapper, resting: true) else { return nil }
        if let hit = overlay.hit(point) { return hit }
        // Labels own their area. Bare lines yield to drawings, alerts and
        // existing position controls on the same contract.
        guard activePaperChart?.position == nil, mapper.plot.contains(point),
              DrawingHitTest.hitTestPriceAlert(point: point, alerts: priceAlerts, mapper: mapper) == nil else { return nil }
        if config.wrappedValue.showDrawings && !drawingsLocked,
           DrawingHitTest.hitTest(point: point, drawings: drawings, mapper: mapper) != nil { return nil }
        return overlay.hit(point, line: true)
    }

    func beginOrderDrag(at point: CGPoint, mapper: ChartCoordinateMapper) -> Bool {
        if let chart = activePaperChart, let tick = chart.pendingTick,
           let hit = pendingHit(point, mapper: mapper) {
            controller.glide = nil
            chart.pendingDrag = .init(original: hit.level, start: point, period: period, tick: tick)
            return true
        }
        guard let order = orderStore?.orderSession, let market = order.market,
              let hit = orderOverlay(mapper)?.hit(point) else { return false }
        controller.glide = nil
        order.chartDrag = .init(original: hit.level, start: point, period: period, tick: market.tick,
                                creating: hit.creating)
        return true
    }

    func finishOrderDrag(at point: CGPoint, metrics: ChartLayoutMetrics) {
        if let chart = tradeWorkspace?.paperChart, var drag = chart.pendingDrag {
            chart.pendingDrag = nil
            guard let store = orderStore, store.showTradeLevels, chart === activePaperChart, chart.canAmend,
                  let order = chart.pending, drag.period == period, drag.tick == chart.pendingTick,
                  activeTool == .select, !store.hasModalOverlayOpen,
                  let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars) else { return }
            drag.update(point, mapper: mapper)
            guard let next = drag.preview, let level = next.pendingLevel,
                  next.price != order.price(at: level) else { return }
            do {
                let edit = try PaperPendingEdit(order: order, level: level, price: next.price)
                if chart.context?.account.isPaper == true { chart.amendment = edit }
                else { try chart.stageLive(edit) }
            } catch { store.showToast(error.localizedDescription) }
            return
        }
        guard let order = tradeWorkspace?.orderSession, var drag = order.chartDrag else { return }
        order.chartDrag = nil
        guard let store = orderStore, store.showTradeLevels, store.orderSession === order, order.symbol == symbol,
              order.tabID == store.activeTab.id, drag.period == period, !store.hasModalOverlayOpen,
              order.intent == nil, order.review == nil, !order.busy, order.selectedSection == .entry,
              activeTool == .select, let market = order.market, market.tick == drag.tick,
              drag.original.isEditable(adding: market.position != nil),
              let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars) else { return }
        drag.update(point, mapper: mapper)
        guard let level = drag.preview else {
            if drag.creating, abs(point.y - drag.start.y) < 2, abs(point.x - drag.start.x) < 2 {
                let above = (drag.original.id == .stop) != drag.original.long
                store.showToast("按住" + (above ? "向上" : "向下") + "拖动设置" + drag.original.caption)
            }
            return
        }
        if let issue = order.chartProtectionIssue(for: level) {
            store.showToast(issue)
            return
        }
        let price = level.price.description
        switch drag.original.id {
        case .limit: order.draft.price = price
        case .stop: order.draft.stop = price
        case .target(let index): order.draft.targets[index] = price
        case .market, .pending: break
        }
    }
}

/// Drafts and resting paper orders use independent layouts and gestures.
/// A resting price is committed only after an explicit user confirmation.
struct ChartOrderOverlay: View {
    let store: WorkspaceStore
    let mapper: ChartCoordinateMapper
    let pending: DesktopOrder.Pending?
    let palette: TerminalPalette
    let topInset: CGFloat
    let allowEditing: Bool
    let pointer: CGPoint?

    private var session: DesktopOrderSession? {
        guard pending == nil, let order = store.orderSession, order.tabID == store.activeTab.id,
              order.symbol == store.activeTab.symbol, order.showsChartDraft else { return nil }
        return order
    }

    private func originalLevels(estimate: ProtectionEstimate?) -> [ChartOrderLevel] {
        if let pending {
            return ChartOrderLevel.pendingLevels(pending).map { level in
                guard pendingPreview != nil, case .target(let i) = level.id,
                      let price = estimate?.targets[i]?.price else { return level }
                return ChartOrderLevel(id: level.id, price: price, long: level.long)
            }
        }
        var result: [ChartOrderLevel] = []
        if let session {
            result = ChartOrderLevel.levels(draft: session.draft,
                plan: session.review?.preview.plan ?? session.automaticPlan, adding: session.market?.position != nil,
                reference: session.chartEntryPrice)
            // A widened suggestion has no reusable server sizing plan. Show
            // its own projected tiers instead of the old 1R targets.
            if session.calculatedStop, session.automaticPlan == nil, session.review == nil {
                for i in session.draft.targets.indices where session.draft.targets[i].isEmpty {
                    if let price = estimate?.targets[i]?.price {
                        result.append(.init(id: .target(i), price: price, long: session.draft.side == "long"))
                    }
                }
            }
            // During a drag keep visible automatic targets in sync with the
            // projected amounts, without changing the user's draft or plan.
            if session.automaticPlan != nil, let moving = session.chartDrag?.preview,
               moving.id == .stop || moving.id == .limit {
                result = result.compactMap { level in
                    guard case .target(let index) = level.id, session.draft.targets[index].isEmpty else { return level }
                    guard let price = estimate?.targets[index]?.price else { return nil }
                    return ChartOrderLevel(id: level.id, price: price, long: level.long)
                }
            }
        }
        return result
    }

    private var sharesChart: Bool {
        store.paperChartContext != nil && (store.paperChart.position != nil ||
            (pending == nil && store.paperChart.pending != nil))
    }

    private var drag: ChartOrderDrag? {
        pending == nil ? session?.chartDrag : store.paperChart.pendingDrag
    }

    private var pendingPreview: ChartOrderLevel? {
        guard let pending else { return nil }
        if let moving = drag?.preview { return moving }
        guard let edit = store.paperChart.amendment ?? store.paperChart.liveReview?.pendingEdit, edit.order == pending,
              let level = ChartOrderLevel.pendingLevels(pending).first(where: { $0.pendingLevel == edit.level })
        else { return nil }
        return .init(id: level.id, price: edit.price, long: level.long)
    }

    private var editable: Bool {
        guard allowEditing, !store.hasModalOverlayOpen, store.paperChart.amendment == nil,
              !store.paperChart.amending, !store.paperChart.sendingLive, store.paperChart.liveReview == nil else { return false }
        if let pending {
            let order = store.orderSession
            return store.paperChart.canAmend && store.paperChart.pending == pending &&
                order?.busy != true && order?.review == nil && order?.intent == nil
        }
        return session?.busy == false && session?.review == nil
    }

    private func editable(_ level: ChartOrderLevel) -> Bool {
        if let pending { return editable && (level.id != .stop || pending.addTo == nil) }
        return editable && level.isEditable(adding: session?.market?.position != nil)
    }

    private func layout(estimate: ProtectionEstimate?) -> ChartOrderLayout {
        ChartOrderLayout(levels: originalLevels(estimate: estimate), mapper: mapper, topInset: sharesChart ? max(90, topInset) : topInset,
                         allowsProtection: pending == nil && editable && session?.market?.position == nil,
                         leftAligned: sharesChart, moving: pendingPreview ?? drag?.preview, pointer: pointer)
    }

    func hit(_ point: CGPoint, line: Bool = false) -> ChartOrderLayout.Hit? {
        guard editable, mapper.plot.width > 104 else { return nil }
        let layout = layout(estimate: session?.calculatedStop == true && session?.automaticPlan == nil ? session?.chartEstimate : nil)
        if line {
            guard pending != nil, let row = layout.rows.min(by: { abs(point.y - $0.y) < abs(point.y - $1.y) }),
                  abs(row.y - point.y) <= 4, editable(row.level) else { return nil }
            return .init(level: row.level, creating: false)
        }
        guard let hit = layout.hit(point), editable(hit.level) else { return nil }
        return hit
    }

    private var estimate: ProtectionEstimate? {
        guard var pending else { return session?.chartEstimate }
        if store.paperChart.context?.account.isPaper == false { pending.takeProfitOverrides = nil }
        guard let basis = store.paperChart.pendingBasis, let tick = store.paperChart.pendingTick else { return nil }
        return ChartOrderLevel.pendingEstimate(pending, basis: basis, tick: tick, moving: pendingPreview)
    }

    var body: some View {
        let plot = mapper.plot
        let estimate = self.estimate
        let layout = layout(estimate: estimate)
        let rows = layout.rows
        let box = store.showTradeBox ? layout.referenceBox(mapper: mapper, automaticTarget: estimate?.targets[0]?.price) : nil
        if !rows.isEmpty && plot.width > 104 {
            ZStack(alignment: .topLeading) {
                Canvas { context, _ in
                    context.clip(to: Path(plot))
                    box?.draw(in: &context, palette: palette)
                    for row in rows {
                        let tint = color(row.level)
                        if (plot.minY...plot.maxY).contains(row.y) {
                            var line = Path()
                            line.move(to: CGPoint(x: plot.minX, y: row.y))
                            line.addLine(to: CGPoint(x: plot.maxX, y: row.y))
                            context.stroke(line, with: .color(tint.opacity(drag?.original.id == row.id ? 0.9 : 0.42)),
                                           style: StrokeStyle(lineWidth: 1, dash: [5, 4]))
                        }
                        if abs(row.y - row.center) > 1 {
                            var leader = Path()
                            let isEntry = row.id == .market || row.id == .limit
                            let right = isEntry ? layout.handles.last?.frame.maxX ?? row.frame.maxX : row.frame.maxX
                            let edge = sharesChart ? row.frame.minX : right
                            leader.move(to: CGPoint(x: edge, y: row.center))
                            leader.addLine(to: CGPoint(x: sharesChart ? plot.minX : plot.maxX,
                                                       y: min(plot.maxY, max(plot.minY, row.y))))
                            context.stroke(leader, with: .color(tint.opacity(0.8)), lineWidth: 1)
                        }
                    }
                }
                .allowsHitTesting(false)
                ForEach(rows) { row in
                    handle(row, width: row.frame.width, estimate: estimate)
                        .position(x: row.frame.midX, y: row.frame.midY)
                }
                ForEach(layout.handles) { control in
                    protectionHandle(control)
                        .position(x: control.frame.midX, y: control.frame.midY)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .allowsHitTesting(false)
        }
    }

    @ViewBuilder var amendmentPrompt: some View {
        if let pending, let edit = store.paperChart.amendment, edit.order == pending,
           let source = store.paperChartContext {
            HStack(spacing: 10) {
                Text(edit.title + "  " + edit.oldPrice.description + " → " + edit.price.description)
                    .font(.system(size: 12, weight: .medium)).monospacedDigit().foregroundStyle(palette.textPrimary)
                Button("取消") { store.paperChart.amendment = nil }.foregroundStyle(palette.textSecondary)
                Button {
                    let chart = store.paperChart
                    guard chart.amendment?.id == edit.id, store.paperChartContext == source, store.showTradeLevels else { return }
                    chart.amendment = nil
                    Task { @MainActor in
                        guard store.paperChartContext == source, store.orderSession?.busy != true,
                              store.orderSession?.review == nil, store.orderSession?.intent == nil else { return }
                        if let message = await chart.amend(edit, in: source), store.paperChartContext == source {
                            store.showToast(message)
                            await store.orderSession?.refresh()
                        }
                    }
                } label: {
                    Text("确认模拟改单").fontWeight(.semibold).foregroundStyle(palette.accent)
                        .padding(.horizontal, 10).frame(height: 27).background(palette.accentSoft, in: Capsule())
                }
            }
            .font(.system(size: 12)).buttonStyle(.plain)
            .padding(9).background(palette.cardElevatedBg, in: RoundedRectangle(cornerRadius: 10))
            .shadow(color: Color.black.opacity(0.15), radius: 6)
            .padding(.trailing, TradeReferenceBox.axisInset).padding(.bottom, 14)
            .frame(width: mapper.plot.width, height: mapper.plot.height, alignment: .bottomTrailing)
            .offset(x: mapper.plot.minX, y: mapper.plot.minY)
        }
    }

    private func protectionHandle(_ control: ChartOrderLayout.Handle) -> some View {
        let tint = control.kind == .stop ? palette.bear : palette.bull
        let active = drag?.original.id == control.kind
        let shape = RoundedRectangle(cornerRadius: 5)
        return Text(control.title)
            .font(.system(size: 11.5, weight: .bold)).foregroundStyle(tint)
            .frame(width: control.frame.width, height: control.frame.height)
            .background(tint.opacity(active ? 0.25 : 0.09), in: shape)
            .background(palette.canvasBg, in: shape)
            .accessibilityLabel(control.kind == .stop ? "拖动设置止损 SL" : "拖动设置止盈 \(control.title)")
    }

    private func color(_ level: ChartOrderLevel) -> Color {
        switch level.id {
        case .stop: return palette.bear
        case .target: return palette.bull
        case .pending: return palette.warn
        case .limit, .market: return palette.accent
        }
    }

    @ViewBuilder private func handle(_ row: ChartOrderLayout.Row, width: CGFloat, estimate: ProtectionEstimate?) -> some View {
        let level = row.level
        let warning = session?.chartDrag?.preview?.id == level.id ? session?.chartProtectionIssue(for: level) : nil
        let tint = warning == nil ? color(level) : palette.warn
        let editable = self.editable(level)
        let arrow = row.y < mapper.plot.minY ? "↑ " : row.y > mapper.plot.maxY ? "↓ " : ""
        let badge = HStack(spacing: 5) {
            if let warning {
                Image(systemName: "exclamationmark.triangle").accessibilityLabel(warning)
            } else {
                if level.id == .pending {
                    if store.paperChart.context?.account.isPaper == false {
                        Text("LIVE").font(.system(size: 9, weight: .bold))
                    } else { Image(systemName: "clock").font(.system(size: 10)) }
                } else if level.id == .limit || level.id == .market {
                    Image(systemName: session?.review == nil ? "pencil" : "doc.text.magnifyingglass")
                        .font(.system(size: 10))
                } else if editable && (width > 145 || drag?.original.id == level.id) {
                    Image(systemName: "arrow.up.and.down").font(.system(size: 9, weight: .medium))
                }
            }
            Text(arrow + level.caption)
            Text(level.price.description).foregroundStyle(palette.canvasTextPrimary)
            if warning == nil, let estimate, width > 145 {
                switch level.id {
                case .stop:
                    if let stop = estimate.stop {
                        ProtectionLabel(amount: stop.amount, ratio: nil, palette: palette)
                    }
                case .target(let i):
                    if let leg = estimate.targets[i], leg.price == level.price {
                        ProtectionLabel(amount: leg.amount, ratio: leg.ratio, palette: palette)
                    }
                case .limit, .market:
                    if let total = estimate.total, estimate.stop != nil, width > 175 {
                        ProtectionLabel(amount: total, ratio: estimate.ratio, palette: palette, aggregate: true)
                    }
                case .pending: EmptyView()
                }
            }
        }
        .font(.system(size: 11.5, weight: .semibold)).monospacedDigit().lineLimit(1).minimumScaleFactor(0.72)
        .foregroundStyle(tint).padding(.horizontal, 6).frame(height: 22)
        .background(tint.opacity(drag?.original.id == level.id ? 0.15 : 0), in: RoundedRectangle(cornerRadius: 3))
        .background(palette.canvasBg, in: RoundedRectangle(cornerRadius: 3))
        .frame(width: width, alignment: .trailing)
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
        .accessibilityHint(pending != nil ? (editable ? "拖动后确认修改挂单" : "挂单只读") : session?.review == nil ? "下单草稿" : "下单预览")
        badge
    }
}

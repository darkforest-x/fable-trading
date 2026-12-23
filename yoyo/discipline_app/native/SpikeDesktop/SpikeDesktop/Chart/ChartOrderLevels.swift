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
        guard selected?.busy != true, selected?.review == nil, selected?.intent == nil else { return nil }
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
        case .limit: return long ? "限多" : "限空"
        case .market: return long ? "预估开多" : "预估开空"
        case .stop: return "止损"
        case .target(let index): return "止盈 \(index + 1)"
        case .pending: return long ? "模拟挂单 · 多" : "模拟挂单 · 空"
        }
    }

    static func levels(draft: DesktopOrder.Draft, plan: DesktopOrder.Plan?, adding: Bool) -> [Self] {
        var levels = [Self]()
        let long = draft.side == "long"
        func add(_ kind: Kind, _ value: Decimal?) {
            if let value, value > 0 { levels.append(Self(id: kind, price: value, long: long)) }
        }
        if draft.kind == "limit" { add(.limit, DesktopOrder.input(draft.price)) }
        else if let plan { add(.market, DesktopOrder.number(plan.entry)) }
        guard !adding else { return levels }
        add(.stop, DesktopOrder.input(draft.stop))
        for (index, custom) in draft.targets.enumerated() {
            let automatic = plan?.takeProfitPrices.flatMap { $0.indices.contains(index) ? $0[index] : nil }
            add(.target(index), custom.isEmpty ? DesktopOrder.number(automatic) : DesktopOrder.input(custom))
        }
        return levels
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

    func isEditable(adding: Bool) -> Bool {
        switch id {
        case .limit: return true
        case .stop, .target: return !adding
        case .market, .pending: return false
        }
    }
}

struct ChartOrderLayout {
    struct Row: Identifiable {
        let level: ChartOrderLevel
        let y: CGFloat
        var center: CGFloat
        var id: ChartOrderLevel.Kind { level.id }
    }
    let rows: [Row]

    init(levels: [ChartOrderLevel], mapper: ChartCoordinateMapper, topInset: CGFloat) {
        var rows = levels.map { level in
            let y = mapper.y(forPrice: NSDecimalNumber(decimal: level.price).doubleValue)
            return Row(level: level, y: y, center: y)
        }.sorted { $0.y < $1.y }
        let plot = mapper.plot
        let gap = min(27, plot.height / CGFloat(max(1, rows.count)))
        let bottom = plot.maxY - gap * 0.5
        var next = min(plot.minY + topInset + gap * 0.5, bottom - gap * CGFloat(max(0, rows.count - 1)))
        for i in rows.indices {
            let last = bottom - gap * CGFloat(rows.count - i - 1)
            rows[i].center = min(last, max(next, rows[i].y))
            next = rows[i].center + gap
        }
        self.rows = rows
    }
}

struct ChartOrderDrag {
    let original: ChartOrderLevel
    let start: CGPoint
    let period: CandlePeriod
    let tick: Decimal
    var preview: ChartOrderLevel?

    mutating func update(_ point: CGPoint, mapper: ChartCoordinateMapper) {
        guard abs(point.y - start.y) >= 2,
              let raw = original.adjustedPrice(point, from: start, in: mapper, tick: tick),
              let price = DesktopOrder.input(raw) else { preview = nil; return }
        preview = .init(id: original.id, price: price, long: original.long)
    }
}

extension DesktopCandleCanvas {
    func orderOverlay(_ mapper: ChartCoordinateMapper) -> ChartOrderOverlay? {
        guard let store = orderStore, store.orderSession != nil || activePaperChart?.pending != nil else { return nil }
        return ChartOrderOverlay(store: store, mapper: mapper, pending: activePaperChart?.pending,
                                 palette: palette, topInset: paperTopInset, allowEditing: activeTool == .select)
    }

    func beginOrderDrag(at point: CGPoint, mapper: ChartCoordinateMapper) -> Bool {
        guard let order = orderStore?.orderSession, let market = order.market,
              let level = orderOverlay(mapper)?.hit(point) else { return false }
        controller.glide = nil
        order.chartDrag = .init(original: level, start: point, period: period, tick: market.tick)
        return true
    }

    func finishOrderDrag(at point: CGPoint, metrics: ChartLayoutMetrics) {
        guard let order = tradeWorkspace?.orderSession, var drag = order.chartDrag else { return }
        order.chartDrag = nil
        guard let store = orderStore, store.orderSession === order, order.symbol == symbol,
              order.tabID == store.activeTab.id, drag.period == period, !store.hasModalOverlayOpen,
              order.intent == nil, order.review == nil, !order.busy, order.selectedSection == .entry,
              activeTool == .select, let market = order.market, market.tick == drag.tick,
              drag.original.isEditable(adding: market.position != nil),
              let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars) else { return }
        drag.update(point, mapper: mapper)
        guard let price = drag.preview?.price.description else { return }
        switch drag.original.id {
        case .limit: order.draft.price = price
        case .stop: order.draft.stop = price
        case .target(let index): order.draft.targets[index] = price
        case .market, .pending: break
        }
    }
}

/// Stitch da72e899b5814d389fb068c6c74be97a. Only draft handles accept a
/// gesture. The underlying chart keeps its crosshair, drawing and zoom events.
struct ChartOrderOverlay: View {
    let store: WorkspaceStore
    let mapper: ChartCoordinateMapper
    let pending: DesktopOrder.Pending?
    let palette: TerminalPalette
    let topInset: CGFloat
    let allowEditing: Bool


    private var session: DesktopOrderSession? {
        guard let order = store.orderSession, order.tabID == store.activeTab.id,
              order.symbol == store.activeTab.symbol, order.market != nil,
              order.intent == nil, order.selectedSection == .entry else { return nil }
        return order
    }

    private var originalLevels: [ChartOrderLevel] {
        var result: [ChartOrderLevel] = []
        if let session {
            result = ChartOrderLevel.levels(draft: session.draft,
                plan: session.review?.preview.plan ?? session.automaticPlan, adding: session.market?.position != nil)
        }
        if let pending, let price = DesktopOrder.number(pending.price), price > 0 {
            result.append(.init(id: .pending, price: price, long: pending.side == "long"))
        }
        return result
    }

    private var sharesChart: Bool {
        store.paperChartContext != nil && store.paperChart.position != nil
    }

    private var width: CGFloat { min(188, max(0, mapper.plot.width - 44)) }
    private var x: CGFloat { sharesChart ? mapper.plot.minX + 16 + width / 2 : mapper.plot.maxX - 26 - width / 2 }
    private var layout: ChartOrderLayout {
        let moving = session?.chartDrag?.preview
        let levels = originalLevels.map { $0.id == moving?.id ? moving ?? $0 : $0 }
        return ChartOrderLayout(levels: levels, mapper: mapper, topInset: sharesChart ? max(90, topInset) : topInset)
    }

    func hit(_ point: CGPoint) -> ChartOrderLevel? {
        guard allowEditing, width > 60, let session, !session.busy, session.review == nil,
              abs(point.x - x) <= width / 2 else { return nil }
        return layout.rows.first { abs(point.y - $0.center) <= 12 &&
            $0.level.isEditable(adding: session.market?.position != nil) }?.level
    }

    var body: some View {
        let plot = mapper.plot
        let rows = layout.rows
        let x = self.x
        let width = self.width
        if !rows.isEmpty && width > 60 {
            ZStack(alignment: .topLeading) {
                Canvas { context, _ in
                    context.clip(to: Path(plot))
                    for row in rows {
                        let tint = color(row.level)
                        if (plot.minY...plot.maxY).contains(row.y) {
                            var line = Path()
                            line.move(to: CGPoint(x: plot.minX, y: row.y))
                            line.addLine(to: CGPoint(x: plot.maxX, y: row.y))
                            context.stroke(line, with: .color(tint.opacity(0.76)),
                                           style: StrokeStyle(lineWidth: 1, dash: [5, 4]))
                        }
                        if abs(row.y - row.center) > 1 {
                            var leader = Path()
                            let edge = sharesChart ? x - width / 2 : x + width / 2
                            leader.move(to: CGPoint(x: edge, y: row.center))
                            leader.addLine(to: CGPoint(x: sharesChart ? plot.minX : plot.maxX,
                                                       y: min(plot.maxY, max(plot.minY, row.y))))
                            context.stroke(leader, with: .color(tint.opacity(0.8)), lineWidth: 1)
                        }
                    }
                }
                .allowsHitTesting(false)
                ForEach(rows) { row in
                    handle(row, width: width)
                        .position(x: x, y: row.center)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .allowsHitTesting(false)
        }
    }

    private func color(_ level: ChartOrderLevel) -> Color {
        switch level.id {
        case .stop: return palette.bear
        case .target: return palette.bull
        case .pending: return palette.warn
        case .limit, .market: return palette.accent
        }
    }

    @ViewBuilder private func handle(_ row: ChartOrderLayout.Row, width: CGFloat) -> some View {
        let level = row.level
        let tint = color(level)
        let editable = allowEditing && session?.busy == false && session?.review == nil &&
            level.isEditable(adding: session?.market?.position != nil)
        let prefix = level.id == .pending ? "" : (session?.review == nil ? "草稿 " : "预览 ")
        let arrow = row.y < mapper.plot.minY ? "↑ " : row.y > mapper.plot.maxY ? "↓ " : ""
        let badge = HStack(spacing: 5) {
            if editable { Image(systemName: "arrow.up.and.down").font(.system(size: 10, weight: .medium)) }
            Text(arrow + prefix + level.caption)
            Spacer(minLength: 1)
            Text(level.price.description).monospacedDigit()
        }
        .font(.system(size: 11.5, weight: .semibold)).lineLimit(1).minimumScaleFactor(0.72)
        .foregroundStyle(tint).padding(.horizontal, 8).frame(width: width, height: 23)
        .background(tint.opacity(0.065), in: RoundedRectangle(cornerRadius: 5))
        .background(palette.canvasBg, in: RoundedRectangle(cornerRadius: 5))
        .overlay(RoundedRectangle(cornerRadius: 5).strokeBorder(tint.opacity(0.8)))
        .contentShape(Rectangle())
        badge
    }
}

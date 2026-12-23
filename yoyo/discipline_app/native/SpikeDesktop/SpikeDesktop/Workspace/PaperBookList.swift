import SwiftUI

enum PaperBookSection: Hashable {
    case entry, positions, orders

    static func initial(_ market: DesktopOrder.Market) -> Self {
        if market.position != nil { return .positions }
        return market.snapshot.pending?.contains { $0.symbol == market.symbol } == true ? .orders : .entry
    }

    static func after(_ status: String?) -> Self {
        switch status {
        case "filled", "partially_filled": return .positions
        case "pending": return .orders
        default: return .entry
        }
    }
}

/// Native layout of Stitch screen 0da52e44847b41c3a015d977fe43d743.
struct PaperBookTabs: View {
    let market: DesktopOrder.Market
    let selection: PaperBookSection
    let palette: TerminalPalette
    let select: (PaperBookSection) -> Void

    var body: some View {
        HStack(spacing: 14) {
            tab(.entry, "下单")
            tab(.positions, "持仓 (\(market.snapshot.positions.count))")
            tab(.orders, "挂单 (\(market.snapshot.pending?.count ?? 0))")
            Spacer(minLength: 0)
            if let raw = market.snapshot.equity, let value = Decimal(string: raw) {
                Text("权益 \(value.formatted(.number.precision(.fractionLength(2)))) U")
                    .font(.system(size: 11)).foregroundStyle(palette.textSecondary)
                    .lineLimit(1).minimumScaleFactor(0.8)
                    .help("模拟账户权益，包含持仓浮动盈亏")
            }
        }
        .background(alignment: .bottom) { Rectangle().fill(palette.hairline).frame(height: 1) }
    }

    private func tab(_ section: PaperBookSection, _ title: String) -> some View {
        let active = selection == section
        return Button { select(section) } label: {
            Text(title).font(.system(size: 13, weight: active ? .semibold : .medium))
                .foregroundStyle(active ? palette.textPrimary : palette.textSecondary)
                .fixedSize().padding(.bottom, 11).padding(.top, 1)
                .overlay(alignment: .bottom) {
                    if active { Capsule().fill(palette.accent).frame(height: 2) }
                }
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(active ? .isSelected : [])
    }
}

struct PaperBookList: View {
    typealias Order = DesktopOrder
    let section: PaperBookSection
    let market: Order.Market
    let session: DesktopOrderSession
    let store: WorkspaceStore
    let palette: TerminalPalette
    @State private var pending: Order.PaperAction?

    var body: some View {
        let state = market.snapshot
        let orders = state.pending ?? []
        ScrollView {
            LazyVStack(spacing: 12) {
                if section == .positions {
                    if state.positions.isEmpty { empty("暂无模拟持仓", icon: "tray") }
                    let rows = state.positions.sorted { $0.symbol == market.symbol && $1.symbol != market.symbol }
                    ForEach(rows, id: \.id) { row in
                        PaperPositionCard(row: row, cash: market.budget.cash, session: session,
                                          store: store, palette: palette) { pending = .close(row) }
                    }
                } else {
                    if orders.isEmpty { empty("暂无模拟挂单", icon: "clock") }
                    ForEach(orders, id: \.id) { row in orderCard(row) }
                }
            }
        }
        .onChange(of: state.pending) { _, orders in
            if case let .cancel(row) = pending, orders?.contains(row) != true { pending = nil }
        }
        .onChange(of: state.positions) { _, positions in
            if case let .close(row) = pending, !positions.contains(row) { pending = nil }
        }
        .alert(pending?.title ?? "", isPresented: Binding(get: { pending != nil }, set: { if !$0 { pending = nil } }),
               presenting: pending) { action in
            Button("取消", role: .cancel) {}
            Button("确认\(action.title)", role: .destructive) {
                Task {
                    guard store.orderSession === session, session.account?.isPaper == true else { return }
                    await session.managePaper(action)
                    if case let .close(row) = action, row.symbol == session.symbol,
                       store.orderSession === session, session.account?.isPaper == true {
                        await store.paperChart.refresh()
                    }
                }
            }
        } message: { action in
            switch action {
            case let .close(pos):
                let coin = PriceFormatter.shortSymbol(pos.symbol)
                Text("将按市价模拟平掉 \(coin)USDT 全部\(pos.side == "long" ? "多" : "空")仓，共 \(pos.remaining ?? "—") \(coin)。")
            case let .cancel(order):
                Text("撤销 \(PriceFormatter.shortSymbol(order.symbol))USDT \(order.side == "long" ? "买入" : "卖出")限价单，委托价 \(order.price) USDT。")
            }
        }
    }

    private func empty(_ text: String, icon: String) -> some View {
        VStack(spacing: 10) {
            Image(systemName: icon).font(.title2)
            Text(text)
        }
        .foregroundStyle(palette.textSecondary).frame(maxWidth: .infinity).padding(.top, 64)
    }

    private func orderCard(_ row: Order.Pending) -> some View {
        VStack(spacing: 12) {
            HStack {
                PaperContractLabel(symbol: row.symbol, side: row.side, palette: palette)
                Spacer()
                Text("限价委托").font(.caption).foregroundStyle(palette.textSecondary)
            }
            HStack {
                Text("委托价").foregroundStyle(palette.textSecondary)
                Text("\(row.price) USDT").fontWeight(.medium).lineLimit(1).minimumScaleFactor(0.8)
                Spacer()
                Button("撤单") { pending = .cancel(row) }.buttonStyle(.bordered)
            }
        }
        .modifier(PaperCardSurface(palette: palette))
    }
}

struct PaperContractLabel: View {
    let symbol, side: String
    let palette: TerminalPalette

    var body: some View {
        let long = side == "long"
        HStack(spacing: 6) {
            Text(long ? "多" : "空").font(.system(size: 12, weight: .bold))
                .foregroundStyle(long ? palette.bull : palette.bear)
                .frame(width: 21, height: 21)
                .background(long ? palette.bullSoft : palette.bearSoft, in: RoundedRectangle(cornerRadius: 4))
            Text("\(PriceFormatter.shortSymbol(symbol))USDT 永续")
                .font(.system(size: 15, weight: .semibold)).lineLimit(1).minimumScaleFactor(0.75)
        }
    }
}

struct PaperCardSurface: ViewModifier {
    let palette: TerminalPalette

    func body(content: Content) -> some View {
        content.padding(13)
            .background(palette.cardElevatedBg, in: RoundedRectangle(cornerRadius: 10))
            .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(palette.hairline))
    }
}

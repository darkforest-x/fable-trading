import SwiftUI

enum PaperBookSection: Hashable {
    case entry, positions, orders, history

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
            tab(.history, "历史开仓")
            Spacer(minLength: 0)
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
    @State private var pending: Order.Pending?

    var body: some View {
        let state = market.snapshot
        let orders = state.pending ?? []
        ScrollView {
            LazyVStack(spacing: 12) {
                if section == .positions {
                    if state.positions.isEmpty { empty("暂无模拟持仓", icon: "tray") }
                    PaperPositionRows(market: market, session: session, store: store, palette: palette)
                } else {
                    let recent = state.recentCancellations ?? []
                    if orders.isEmpty {
                        if recent.isEmpty {
                            empty("暂无模拟挂单", icon: "clock")
                        } else {
                            Text("暂无有效挂单").foregroundStyle(palette.textSecondary).padding(.vertical, 10)
                        }
                    }
                    ForEach(orders, id: \.id) { row in orderCard(row) }
                    if !recent.isEmpty {
                        Text("最近撤单").fontWeight(.semibold).frame(maxWidth: .infinity, alignment: .leading)
                        ForEach(recent) { row in
                            VStack(alignment: .leading, spacing: 8) {
                                HStack {
                                    PaperContractLink(symbol: row.symbol, side: row.side, session: session, store: store, palette: palette)
                                    Spacer()
                                    Text(row.price).fontWeight(.medium)
                                }
                                HStack {
                                    Text(row.reason).foregroundStyle(palette.textSecondary)
                                    Spacer()
                                    Text(Date(timeIntervalSince1970: row.time), format: .dateTime.month().day().hour().minute())
                                        .foregroundStyle(palette.textSecondary).font(.caption)
                                }
                            }
                            .modifier(PaperCardSurface(palette: palette))
                        }
                    }
                }
            }
        }
        .onChange(of: state.pending) { _, orders in
            if let pending, orders?.contains(pending) != true { self.pending = nil }
        }
        .alert("模拟撤单", isPresented: Binding(get: { pending != nil }, set: { if !$0 { pending = nil } }),
               presenting: pending) { order in
            Button("取消", role: .cancel) {}
            Button("确认模拟撤单", role: .destructive) {
                Task {
                    guard store.orderSession === session, session.account?.isPaper == true else { return }
                    await session.managePaper(.cancel(order))
                }
            }
        } message: { order in
            Text("撤销 \(PriceFormatter.shortSymbol(order.symbol))USDT \(order.side == "long" ? "买入" : "卖出")限价单，委托价 \(order.price) USDT。")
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
                PaperContractLink(symbol: row.symbol, side: row.side, session: session, store: store, palette: palette)
                Spacer()
                Text("限价委托").font(.caption).foregroundStyle(palette.textSecondary)
            }
            HStack {
                Text("委托价").foregroundStyle(palette.textSecondary)
                Text("\(row.price) USDT").fontWeight(.medium).lineLimit(1).minimumScaleFactor(0.8)
                Spacer()
                Button("撤单") { pending = row }.buttonStyle(.bordered)
                    .disabled(store.paperChart.amending || store.paperChart.amendment?.order.id == row.id)
            }
            if let stop = row.stop {
                HStack(spacing: 5) {
                    Text("SL").foregroundStyle(palette.bear)
                    Text(stop)
                    ForEach(Array((row.takeProfitPrices ?? []).enumerated()), id: \.offset) { index, price in
                        Spacer(minLength: 2)
                        Text("TP\(index + 1)").foregroundStyle(palette.bull)
                        Text(price)
                    }
                }
                .font(.system(size: 12, weight: .medium)).lineLimit(1).minimumScaleFactor(0.7)
                .help(row.addTo == nil ? "在 K 线上拖动委托价、止损或止盈调整挂单" : "加仓挂单沿用持仓止损")
            }
            if let expires = row.expires {
                HStack {
                    Text("到期自动撤单")
                    Spacer()
                    Text(Date(timeIntervalSince1970: expires), format: .dateTime.month().day().hour().minute().second())
                }.font(.caption).foregroundStyle(palette.textSecondary)
            }
        }
        .modifier(PaperCardSurface(palette: palette))
    }
}

extension DesktopOrder.Market {
    var paperPositions: [DesktopOrder.Position] {
        guard snapshot.mode == "paper", snapshot.accountId == DesktopOrder.Account.paper.id else { return [] }
        return snapshot.positions.sorted { $0.symbol == symbol && $1.symbol != symbol }
    }
}

/// Both surfaces share the same card, quote lifetime, and protection/close actions.
/// The parent owns scrolling so the entry page never nests two scroll views.
struct PaperPositionRows: View {
    let market: DesktopOrder.Market
    let session: DesktopOrderSession
    let store: WorkspaceStore
    let palette: TerminalPalette

    var body: some View {
        ForEach(market.paperPositions, id: \.id) { row in
            PaperPositionCard(row: row, cash: market.budget.cash, session: session, store: store, palette: palette)
        }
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

struct PaperContractLink: View {
    let symbol, side: String
    let session: DesktopOrderSession
    let store: WorkspaceStore
    let palette: TerminalPalette

    var body: some View {
        Button {
            guard store.orderSession === session, let account = session.account, !session.busy,
                  !store.paperChart.sendingLive else { return }
            store.paperChart.cancelDrag()
            store.chartAccount = account
            store.orderAccountID = account.id
            store.orderSession = nil
            if session.symbol == symbol {
                store.paperChart.showAll = true
                store.activeTab.controller.resetAutoScale()
            } else {
                store.activeTab.setSymbol(symbol)
            }
        } label: {
            HStack(spacing: 6) {
                PaperContractLabel(symbol: symbol, side: side, palette: palette)
                Image(systemName: "chart.xyaxis.line").font(.caption).foregroundStyle(palette.textSecondary)
            }
        }
        .buttonStyle(.plain)
        .help("查看 \(PriceFormatter.shortSymbol(symbol))USDT K 线")
    }
}

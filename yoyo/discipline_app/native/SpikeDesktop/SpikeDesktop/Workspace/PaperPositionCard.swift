import SwiftUI

/// The active contract shares the chart's quote and protection session.
/// Other contracts only need a quote while their card is visible.
struct PaperPositionCard: View {
    let row: DesktopOrder.Position
    let cash: Decimal
    let session: DesktopOrderSession
    let store: WorkspaceStore
    let palette: TerminalPalette

    @State private var other = PaperChartSession()
    @State private var editing = false
    @State private var closing: PaperCloseSize?

    private var current: Bool { session.symbol == row.symbol }
    private var book: PaperChartSession { current ? store.paperChart : other }
    private var coin: String { PriceFormatter.shortSymbol(row.symbol) }
    private var source: PaperChartSession.Context {
        .init(tab: session.tabID, symbol: row.symbol, period: store.activeTab.effectivePeriod)
    }

    var body: some View {
        let position = book.position
        let values = position.flatMap { p in
            book.context == source && book.fresh(p) ?
                PaperPositionValues(row: row, position: p, cash: cash, latest: current ? store.latestPaperMark(p) : nil) : nil
        }
        VStack(spacing: 12) {
            contract(values)
            profit(values)
            Rectangle().fill(palette.hairline).frame(height: 1)
            details(values, tick: position?.tick)
            HStack(spacing: 8) {
                Button("K 线", action: showChart)
                    .help("在主图查看 \(coin)USDT")
                Button("止盈止损") { editing = true }
                    .disabled(values == nil || book.saving != nil)
                    .sheet(isPresented: $editing) {
                        if let position, values != nil {
                            PaperProtectionForm(position: position, palette: palette) { edit, level in
                                save(edit, level: level)
                            }
                        } else {
                            VStack(spacing: 12) {
                                Text("模拟持仓或行情已变化，请重新打开")
                                Button("关闭") { editing = false }.keyboardShortcut(.cancelAction)
                            }.padding()
                        }
                    }
                Button("平仓") {
                    if let size = PaperCloseSize(row) {
                        closing = size
                    } else {
                        store.showToast("无法核对平仓数量规则，请检查模拟服务版本和行情")
                    }
                }
                .disabled(book.saving != nil)
                .help("按比例或数量模拟市价平仓")
            }
            .buttonStyle(PaperCardButton(palette: palette))
        }
        .modifier(PaperCardSurface(palette: palette))
        .sheet(item: $closing) { size in
            PaperCloseSheet(size: size, session: session, store: store, book: book, palette: palette)
        }
        .onChange(of: row) { _, _ in editing = false }
        .task(id: source) {
            if !current { await other.follow(source) }
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("paper.position.\(row.symbol)")
    }

    private func contract(_ values: PaperPositionValues?) -> some View {
        HStack(spacing: 6) {
            Button(action: showChart) {
                HStack(spacing: 6) {
                    PaperContractLabel(symbol: row.symbol, side: row.side, palette: palette)
                    Image(systemName: "chart.xyaxis.line").font(.caption).foregroundStyle(palette.textSecondary)
                }
            }
            .buttonStyle(.plain)
            .help("查看 \(coin)USDT K 线")
            Spacer(minLength: 0)
            if let exposure = values?.exposure {
                Text("余额杠杆 \(DesktopOrder.format(exposure))×")
                    .font(.system(size: 11, weight: .medium)).foregroundStyle(palette.textSecondary)
                    .lineLimit(1).minimumScaleFactor(0.85)
                    .padding(.horizontal, 6).padding(.vertical, 3)
                    .background(palette.controlTrackBg, in: RoundedRectangle(cornerRadius: 4))
                    .help("本笔仓位价值 ÷ USDT 现金余额，不含挂单")
            } else if values == nil {
                Text("待同步").font(.caption).foregroundStyle(palette.warn)
            }
        }
    }

    private func profit(_ values: PaperPositionValues?) -> some View {
        let pnl = values?.pnl ?? 0
        let color = pnl > 0 ? palette.bull : pnl < 0 ? palette.bear : palette.textPrimary
        return HStack(alignment: .firstTextBaseline, spacing: 8) {
            VStack(alignment: .leading, spacing: 3) {
                caption("未实现盈亏 (USDT)")
                Text(values.map { signed($0.pnl) } ?? "—")
                    .font(.system(size: 22, weight: .semibold)).foregroundStyle(color)
            }
            .help("按剩余持仓量与最新价计算，不含已实现盈亏、手续费和滑点")
            Spacer(minLength: 0)
            VStack(alignment: .trailing, spacing: 3) {
                caption("余额收益率")
                Text(values?.balanceReturn.map { signed($0) + "%" } ?? "—")
                    .font(.system(size: 19, weight: .semibold)).foregroundStyle(color)
            }
            .help("本笔未实现盈亏 ÷ 当前 USDT 现金余额")
        }
        .lineLimit(1).minimumScaleFactor(0.7)
    }

    private func details(_ values: PaperPositionValues?, tick: Decimal?) -> some View {
        let targets = row.openTargets
        let entry = DesktopOrder.number(row.entry).map { value in
            tick.map { DesktopOrder.format(value, digits: max(2, -$0.exponent + 2)) } ?? value.description
        }
        return VStack(spacing: 10) {
            HStack(alignment: .top, spacing: 5) {
                metric("持仓量 (\(coin))", DesktopOrder.number(row.remaining).map {
                    $0.formatted(.number.precision(.fractionLength(0...max(0, -$0.exponent))))
                }, alignment: .leading)
                metric("仓位价值 (USDT)", values?.notional.formatted(.number.precision(.fractionLength(2))))
                metric("最新价", values.map { DesktopOrder.format($0.last, digits: -(tick?.exponent ?? -8)) },
                       alignment: .trailing)
            }
            HStack(alignment: .top, spacing: 5) {
                metric("开仓均价", entry, alignment: .leading).help(row.entry ?? "—")
                metric(targets.count == 1 ? "止盈 \(targets[0].index + 1)" : "止盈",
                       targets.isEmpty ? nil : targets.map(\.price).joined(separator: "\n"))
                metric("止损", row.stop, alignment: .trailing)
            }
        }
    }

    private func caption(_ label: String) -> some View {
        Text(label).font(.system(size: 11.5)).foregroundStyle(palette.textSecondary)
            .lineLimit(1).minimumScaleFactor(0.8)
    }

    private func metric(_ label: String, _ value: String?, alignment: HorizontalAlignment = .center) -> some View {
        VStack(alignment: alignment, spacing: 3) {
            caption(label)
            Text(value ?? "—")
                .font(.system(size: 13, weight: .medium))
                .lineLimit(value?.contains("\n") == true ? 2 : 1).minimumScaleFactor(0.68)
                .multilineTextAlignment(.center)
                .help(value ?? "待同步")
        }
        .frame(maxWidth: .infinity, alignment: Alignment(horizontal: alignment, vertical: .top))
    }

    private func signed(_ value: Decimal) -> String {
        value.formatted(.number.precision(.fractionLength(2)).sign(strategy: .always()))
    }

    private func showChart() {
        guard store.orderSession === session, session.account?.isPaper == true, !session.busy else { return }
        store.orderAccountID = DesktopOrder.Account.paper.id
        store.orderSession = nil
        if current {
            store.paperChart.showAll = true
            store.activeTab.controller.resetAutoScale()
        } else {
            store.activeTab.setSymbol(row.symbol)
        }
    }

    private func save(_ edit: PaperProtectionEdit, level: PaperLevel) {
        let context = source
        let chart = book
        editing = false
        Task { @MainActor in
            guard store.orderSession === session, session.account?.isPaper == true,
                  !session.busy, session.intent == nil, session.review == nil,
                  session.market?.snapshot.positions.contains(row) == true else { return }
            if let notice = await chart.apply(edit, level: level, in: context),
               store.orderSession === session, session.account?.isPaper == true {
                store.showToast(notice)
                await session.refresh()
            }
        }
    }
}

private struct PaperCardButton: ButtonStyle {
    let palette: TerminalPalette
    @Environment(\.isEnabled) private var enabled
    @State private var hovered = false

    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.system(size: 13, weight: .medium))
            .frame(maxWidth: .infinity).frame(height: 31)
            .background(hovered && enabled ? palette.rowSelectedBg : palette.controlTrackBg, in: Capsule())
            .overlay(Capsule().strokeBorder(palette.hairline))
            .opacity(!enabled ? 0.45 : configuration.isPressed ? 0.7 : 1)
            .contentShape(Capsule())
            .onHover { hovered = $0 }
    }
}

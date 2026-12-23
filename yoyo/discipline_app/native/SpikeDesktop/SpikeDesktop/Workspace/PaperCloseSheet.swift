import SwiftUI

/// Native adaptation of Stitch a7b0a08202354320afea80a7efc5ea54.
struct PaperCloseSheet: View {
    let size: PaperCloseSize
    let session: DesktopOrderSession
    let store: WorkspaceStore
    let book: PaperChartSession
    let palette: TerminalPalette
    @Environment(\.dismiss) private var dismiss
    @State private var preset: Int? = 50
    @State private var typed = ""
    @State private var submitted = false
    @FocusState private var focused: Bool

    private var input: String {
        preset.map { size.preset($0).description } ?? typed
    }

    private var quantity: Decimal? { DesktopOrder.input(input) }

    private var isCurrent: Bool {
        store.orderSession === session && session.account?.isPaper == true &&
        store.activeTab.id == session.tabID && store.activeTab.symbol == session.symbol &&
        session.market?.snapshot.positions.contains(size.row) == true &&
        book.position?.id == size.id && book.position?.revision == size.revision
    }

    private var latest: Decimal? {
        guard let position = book.position, isCurrent, book.fresh(position) else { return nil }
        return store.latestPaperMark(position) ?? position.mark
    }

    private var issue: String? {
        if !isCurrent { return "仓位已变化，请关闭后重新选择平仓数量" }
        if latest == nil { return "等待该合约的最新行情" }
        if let preset, size.preset(preset) == 0 { return "所选比例不足一个数量步长，请提高比例或选择 100%" }
        return size.issue(quantity)
    }

    private var submitTitle: String {
        if quantity == size.remaining { return "确认模拟全部平仓" }
        if let preset { return "确认模拟平仓 \(preset)%" }
        return "确认模拟平仓"
    }

    private func notional(_ amount: Decimal?) -> String {
        guard let latest, let amount else { return "—" }
        return (amount * latest).formatted(.number.precision(.fractionLength(2)))
    }

    var body: some View {
        let problem = issue
        let amount = problem == nil ? quantity : nil
        let net = amount.flatMap { book.position?.estimatedClosePnL(quantity: $0) }
        VStack(spacing: 16) {
            PaperSheetHeader(symbol: size.row.symbol, side: size.row.side, title: "模拟市价平仓", palette: palette)
            VStack(spacing: 6) {
                Text("本次平仓金额").font(.system(size: 12)).foregroundStyle(palette.textSecondary)
                HStack(alignment: .firstTextBaseline, spacing: 5) {
                    Text(notional(amount)).font(.system(size: 26, weight: .semibold))
                    Text("USDT").foregroundStyle(palette.textSecondary)
                }
                HStack(spacing: 5) {
                    Text("预计净盈亏").foregroundStyle(palette.textSecondary)
                    Text(net.map(ProtectionEstimate.amountText) ?? "—").fontWeight(.semibold)
                        .foregroundStyle((net ?? 0) > 0 ? palette.bull : (net ?? 0) < 0 ? palette.bear : palette.textSecondary)
                }
            }
            .lineLimit(1).minimumScaleFactor(0.7)
            .frame(maxWidth: .infinity).padding(.vertical, 13)
            .background(palette.cardElevatedBg, in: RoundedRectangle(cornerRadius: 11))
            .help("金额按最新价折算，盈亏按平仓对手价估算，含分摊的开仓费、平仓费和滑点")
            VStack(spacing: 10) {
                HStack(spacing: 6) {
                    ForEach([25, 50, 75, 100], id: \.self) { value in
                        let selected = preset == value
                        Button {
                            focused = false
                            preset = value
                        } label: {
                            Text("\(value)%").fontWeight(.semibold)
                                .foregroundStyle(selected ? palette.accent : palette.textSecondary)
                                .frame(maxWidth: .infinity).frame(height: 29)
                                .background(selected ? palette.accentSoft : palette.controlTrackBg, in: Capsule())
                                .overlay(Capsule().strokeBorder(selected ? palette.accent.opacity(0.6) : Color.clear))
                                .contentShape(Capsule())
                        }
                        .accessibilityAddTraits(selected ? .isSelected : [])
                    }
                }
                HStack(spacing: 8) {
                    Text("平仓数量").foregroundStyle(palette.textSecondary)
                    TextField("输入数量", text: Binding(get: { input }, set: { text in
                        guard text != input else { return }
                        typed = text
                        preset = nil
                    }))
                    .textFieldStyle(.plain).focused($focused).accessibilityLabel("平仓数量")
                    .multilineTextAlignment(.trailing).font(.system(size: 15, weight: .medium))
                    .onSubmit { focused = false }
                    Text(size.coin).foregroundStyle(palette.textSecondary)
                }
                .padding(.horizontal, 11).frame(height: 38)
                .background(palette.controlTrackBg, in: RoundedRectangle(cornerRadius: 8))
                .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(focused ? palette.accent : Color.clear))
                .help("可平 \(size.remaining.description) \(size.coin)，步长 \(size.step.description) \(size.coin)")
                if let problem {
                    Text(problem).foregroundStyle(palette.warn).frame(maxWidth: .infinity, alignment: .leading)
                } else {
                    HStack {
                        Text("平仓后剩余").foregroundStyle(palette.textSecondary)
                        Spacer()
                        Text(notional(amount.map { size.remaining - $0 }) + " USDT").fontWeight(.medium)
                    }.help("剩余仓位沿用当前止盈止损")
                }
            }
            Button(action: submit) {
                Text(submitTitle).font(.system(size: 14, weight: .semibold))
                    .foregroundStyle(palette.darkChrome ? Color.black : Color.white)
                    .frame(maxWidth: .infinity).frame(height: 37)
                    .background(palette.bear, in: Capsule()).contentShape(Capsule())
            }
            .disabled(problem != nil || submitted || session.busy || book.saving != nil)
        }
        .padding(18).frame(width: 368).background(palette.sidebarBg)
        .buttonStyle(.plain).font(.system(size: 13)).monospacedDigit().foregroundStyle(palette.textPrimary)
    }

    private func submit() {
        guard !submitted, !session.busy, book.saving == nil, issue == nil,
              let quantity, let close = PaperClose(size, quantity: quantity) else { return }
        submitted = true
        dismiss()
        Task { @MainActor in
            guard isCurrent, latest != nil, !session.busy, book.saving == nil else { return }
            let confirmed = await session.managePaper(.close(close))
            guard store.orderSession === session, session.account?.isPaper == true else { return }
            await book.refresh()
            if confirmed {
                store.showToast(close.remaining == 0 ? "\(size.coin) 模拟仓位已平" : "\(size.coin) 已部分平仓")
            }
        }
    }
}

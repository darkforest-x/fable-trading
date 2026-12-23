import SwiftUI

/// Native adaptation of Stitch bcbabde10a814c9a804ea814bb5640fe.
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
    private var divider: some View { Rectangle().fill(palette.hairline).frame(height: 1) }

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
        if let quantity, issue == nil { return "确认模拟平仓 \(quantity) \(size.coin)" }
        return "确认模拟平仓"
    }

    var body: some View {
        let problem = issue
        let amount = problem == nil ? quantity : nil
        VStack(spacing: 0) {
            HStack {
                Text("模拟平仓").font(.system(size: 15, weight: .semibold))
                Spacer()
                Button { dismiss() } label: {
                    Image(systemName: "xmark").frame(width: 24, height: 24).contentShape(Rectangle())
                }
                .accessibilityLabel("取消平仓").keyboardShortcut(.cancelAction)
            }
            .padding(.horizontal, 18).padding(.vertical, 12)
            divider
            VStack(alignment: .leading, spacing: 13) {
                HStack {
                    PaperContractLabel(symbol: size.row.symbol, side: size.row.side, palette: palette)
                    Spacer()
                    Text("市价").foregroundStyle(palette.textSecondary)
                }
                HStack {
                    Text("可平数量").foregroundStyle(palette.textSecondary)
                    Text("\(size.remaining.description) \(size.coin)").fontWeight(.medium)
                        .lineLimit(1).minimumScaleFactor(0.7)
                }
                quantityField
                HStack(spacing: 8) {
                    ForEach([25, 50, 75, 100], id: \.self) { value in
                        let selected = preset == value
                        Button {
                            focused = false
                            preset = value
                        } label: {
                            Text("\(value)%").fontWeight(.medium)
                                .frame(maxWidth: .infinity).frame(height: 30)
                                .background(selected ? palette.accentSoft : palette.controlTrackBg,
                                            in: RoundedRectangle(cornerRadius: 6))
                                .overlay(RoundedRectangle(cornerRadius: 6)
                                    .strokeBorder(selected ? palette.accent : palette.hairline))
                                .contentShape(Rectangle())
                        }
                        .accessibilityAddTraits(selected ? .isSelected : [])
                    }
                }
                divider
                VStack(spacing: 9) {
                    summary("本次平仓", amount)
                    summary("平仓后剩余", amount.map { size.remaining - $0 })
                }
                .help("按最新价折合 USDT，实际成交以模拟撮合为准")
                Text(problem ?? (amount == size.remaining ? "平掉全部剩余仓位，止盈止损随之结束。" : "剩余仓位继续执行止盈止损。"))
                    .font(.system(size: 12)).foregroundStyle(problem == nil ? palette.textSecondary : palette.warn)
                    .fixedSize(horizontal: false, vertical: true)
                Button(action: submit) {
                    Text(submitTitle).font(.system(size: 14, weight: .semibold))
                        .lineLimit(1).minimumScaleFactor(0.75).foregroundStyle(Color.white)
                        .frame(maxWidth: .infinity).frame(height: 38)
                        .background(palette.bear, in: RoundedRectangle(cornerRadius: 7))
                        .contentShape(Rectangle())
                }
                .disabled(problem != nil || submitted || session.busy || book.saving != nil)
            }
            .padding(18)
        }
        .buttonStyle(.plain).font(.system(size: 13)).monospacedDigit()
        .foregroundStyle(palette.textPrimary)
        .frame(width: 380).background(palette.sidebarBg)
    }

    private var quantityField: some View {
        VStack(spacing: 7) {
            HStack {
                Text("平仓数量")
                Spacer()
                Text("步长 \(size.step.description) \(size.coin)").font(.caption)
            }
            .foregroundStyle(palette.textSecondary)
            HStack {
                TextField("输入数量", text: Binding(get: { input }, set: { text in
                    // AppKit writes the displayed value back when the field first takes focus.
                    guard text != input else { return }
                    typed = text
                    preset = nil
                }))
                .textFieldStyle(.plain).focused($focused).accessibilityLabel("平仓数量")
                .font(.system(size: 18, weight: .semibold))
                .onSubmit { focused = false }
                Text(size.coin).foregroundStyle(palette.textSecondary)
            }
            .padding(.horizontal, 12).frame(height: 42)
            .background(palette.cardElevatedBg, in: RoundedRectangle(cornerRadius: 7))
            .overlay(RoundedRectangle(cornerRadius: 7).strokeBorder(focused ? palette.accent : palette.hairline))
        }
    }

    private func summary(_ label: String, _ amount: Decimal?) -> some View {
        HStack(spacing: 5) {
            Text(label).foregroundStyle(palette.textSecondary).fixedSize()
            Spacer(minLength: 0)
            if let amount, let latest {
                let value = (amount * latest).formatted(.number.precision(.fractionLength(2)))
                Text("\(amount.description) \(size.coin)  (≈ \(value) USDT)")
                    .fontWeight(.medium).lineLimit(1).minimumScaleFactor(0.7)
            } else {
                Text("—")
            }
        }
    }

    private func submit() {
        guard !submitted, !session.busy, book.saving == nil, issue == nil,
              let quantity, let close = PaperClose(size, quantity: quantity) else { return }
        submitted = true
        dismiss()
        Task { @MainActor in
            guard store.orderSession === session, session.account?.isPaper == true else { return }
            let confirmed = await session.managePaper(.close(close))
            guard store.orderSession === session, session.account?.isPaper == true else { return }
            await book.refresh()
            if confirmed {
                store.showToast("模拟已平 \(quantity) \(size.coin) · 剩余 \(close.remaining) \(size.coin)")
            }
        }
    }
}

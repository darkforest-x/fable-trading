import SwiftUI

struct PaperSheetHeader: View {
    let symbol, side, title: String
    let palette: TerminalPalette
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        HStack(spacing: 9) {
            PaperContractLabel(symbol: symbol, side: side, palette: palette)
            Spacer(minLength: 2)
            Text(title).font(.system(size: 12)).foregroundStyle(palette.textSecondary)
            Button { dismiss() } label: {
                Image(systemName: "xmark").frame(width: 22, height: 22).contentShape(Rectangle())
            }
            .keyboardShortcut(.cancelAction).accessibilityLabel("关闭" + title)
        }
        .lineLimit(1).minimumScaleFactor(0.8)
    }
}

extension PaperChartPosition {
    var breakEvenHelp: String {
        guard let price = breakEvenPrice else { return "等待模拟持仓成本" }
        if breakEvenSecured { return "当前止损已覆盖预估成本，不会放宽" }
        if breakEvenEdit == nil { return "最新价需\(long ? "高于" : "低于") \(price) USDT" }
        return "将模拟止损移至 \(price) USDT，已估算手续费和滑点"
    }
}

// Stitch 9c52bff5a0bb45d1be2ac532bcde422d. One immutable revision per edit.
struct PaperProtectionForm: View {
    let position: PaperChartPosition
    let book: PaperChartSession
    let palette: TerminalPalette
    let save: (PaperProtectionEdit, PaperLevel) -> Void

    @State private var changed: PaperLevel?
    @State private var input = ""
    @FocusState private var focus: PaperLevel?

    private var current: PaperChartPosition? {
        guard let p = book.position, p.id == position.id, p.revision == position.revision,
              book.fresh(p), book.saving == nil, book.drag == nil else { return nil }
        return p
    }

    var body: some View {
        let p = current ?? position
        let error = current == nil ? "等待最新仓位和行情" : changed.flatMap { p.inputIssue($0, text: input) }
        let estimate = p.estimate(moving: changed, price: DesktopOrder.input(input))
        VStack(spacing: 15) {
            PaperSheetHeader(symbol: p.symbol, side: p.long ? "long" : "short", title: "模拟止盈止损", palette: palette)
            HStack(spacing: 6) {
                Text("开仓均价").foregroundStyle(palette.textSecondary)
                Text(DesktopOrder.format(p.entry, digits: max(2, 2 - p.tick.exponent))).help(p.entry.description)
                Spacer()
                Text("最新价").foregroundStyle(palette.textSecondary)
                Text(p.mark.description)
            }.lineLimit(1).minimumScaleFactor(0.75)
            HStack(spacing: 7) {
                Image(systemName: "shield.checkered").foregroundStyle(palette.accent)
                Text("保本价").foregroundStyle(palette.textSecondary)
                Text(p.breakEvenPrice?.description ?? "—").fontWeight(.semibold)
                Spacer(minLength: 2)
                Button {
                    if changed == nil, let edit = current?.breakEvenEdit { save(edit, .stop) }
                } label: {
                    Text(p.breakEvenSecured ? "已保本" : "一键保本").fontWeight(.medium)
                        .padding(.horizontal, 12).frame(height: 28)
                        .background(palette.accentSoft, in: Capsule()).foregroundStyle(palette.accent)
                }
                .disabled(current?.breakEvenEdit == nil || changed != nil)
            }
            .padding(.horizontal, 12).frame(height: 46)
            .background(palette.cardElevatedBg, in: RoundedRectangle(cornerRadius: 10))
            .help(p.breakEvenHelp)
            VStack(spacing: 8) {
                ForEach(p.levels.filter { $0 != .entry }, id: \.self) { level in
                    row(level, p, estimate)
                }
            }
            if let error {
                Text(error).font(.caption).foregroundStyle(palette.warn)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            if let changed {
                HStack(spacing: 10) {
                    Button("还原") {
                        focus = nil
                        self.changed = nil
                    }.foregroundStyle(palette.textSecondary).frame(width: 60)
                    Button {
                        guard let p = current, p.inputIssue(changed, text: input) == nil,
                              let price = DesktopOrder.input(input),
                              let edit = PaperProtectionEdit(position: p, level: changed, price: price) else { return }
                        save(edit, changed)
                    } label: {
                        Text("保存" + changed.title).fontWeight(.semibold)
                            .foregroundStyle(palette.darkChrome ? Color.black : Color.white)
                            .frame(maxWidth: .infinity).frame(height: 35).background(palette.accent, in: Capsule())
                    }
                    .disabled(error != nil || DesktopOrder.input(input) == p.price(changed))
                }
            }
        }
        .padding(18).frame(width: 368).background(palette.sidebarBg)
        .foregroundStyle(palette.textPrimary).buttonStyle(.plain).monospacedDigit()
    }

    private func row(_ level: PaperLevel, _ p: PaperChartPosition, _ estimate: ProtectionEstimate?) -> some View {
        let amount: Decimal?
        if case .target(let i) = level { amount = estimate?.targets[i]?.amount }
        else { amount = estimate?.stop?.amount }
        let original = p.price(level).description
        return HStack(spacing: 8) {
            Circle().fill(level == .stop ? palette.bear : palette.bull).frame(width: 6, height: 6)
            Text(level.title).frame(width: 45, alignment: .leading)
            TextField("价格", text: Binding(get: { changed == level ? input : original }, set: { value in
                guard changed == nil || changed == level, value != (changed == level ? input : original) else { return }
                input = value
                changed = value == original ? nil : level
            }))
            .textFieldStyle(.plain).focused($focus, equals: level)
            .font(.system(size: 14, weight: .medium))
            .padding(.horizontal, 10).frame(height: 33)
            .background(palette.controlTrackBg, in: RoundedRectangle(cornerRadius: 7))
            .overlay(RoundedRectangle(cornerRadius: 7).strokeBorder(focus == level ? palette.accent : Color.clear))
            .disabled(changed != nil && changed != level).accessibilityLabel(level.title + "价格")
            Text(amount.map(ProtectionEstimate.amountText) ?? "—")
                .foregroundStyle((amount ?? 0) > 0 ? palette.bull : (amount ?? 0) < 0 ? palette.bear : palette.textSecondary)
                .lineLimit(1).minimumScaleFactor(0.72).frame(width: 98, alignment: .trailing)
                .help("预计净盈亏，含手续费和滑点")
        }
    }
}

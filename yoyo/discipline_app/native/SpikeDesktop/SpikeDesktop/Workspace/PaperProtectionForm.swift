import SwiftUI

/// An edit targets exactly one original tier, just like a chart drag.
struct PaperProtectionForm: View {
    let position: PaperChartPosition
    let palette: TerminalPalette
    let save: (PaperProtectionEdit, PaperLevel) -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var level: PaperLevel = .stop
    @State private var input = ""
    @FocusState private var focused: Bool

    var body: some View {
        let issue = position.inputIssue(level, text: input)
        let edit = DesktopOrder.input(input).flatMap { PaperProtectionEdit(position: position, level: level, price: $0) }
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("\(PriceFormatter.shortSymbol(position.symbol))USDT · 模拟\(position.long ? "多" : "空")仓").font(.headline)
                Spacer()
                Text("止盈止损").foregroundStyle(.secondary)
            }
            Picker("保护价", selection: $level) {
                ForEach(position.levels.filter { $0 != .entry }, id: \.self) { level in
                    Text(level.title).tag(level)
                }
            }
            .labelsHidden().pickerStyle(.segmented)
            .onChange(of: level, initial: true) { _, next in
                input = position.price(next).description
                focused = true
            }
            HStack {
                Text(level.title)
                TextField("价格", text: $input)
                    .multilineTextAlignment(.trailing).accessibilityLabel(level.title + "价格").focused($focused)
                Text("USDT").foregroundStyle(.secondary)
            }
            Text(issue ?? (level == .stop ? "止损只能收紧" : "止盈档位不能交叉或重合"))
                .font(.caption).foregroundStyle(issue == nil ? Color.secondary : palette.warn)
            HStack {
                Text("最新价 \(position.mark.description)").font(.caption).foregroundStyle(.secondary)
                Spacer()
                Button("取消") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("保存") {
                    if let edit, issue == nil { save(edit, level) }
                }
                .buttonStyle(.borderedProminent).disabled(edit == nil || issue != nil)
            }
        }
        .padding(20).frame(width: 340).monospacedDigit()
    }
}

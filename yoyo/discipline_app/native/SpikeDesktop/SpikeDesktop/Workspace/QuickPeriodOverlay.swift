import SwiftUI

enum PeriodQuickParser {
    /// Parses TradingView-style quick interval inputs (`1`, `3`, `5`, `15`, `30`, `60`, `1h`, `240`, `4h`, `720`, `12h`, `1d`, `d`).
    static func parse(_ raw: String) -> CandlePeriod? {
        let s = raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        switch s {
        case "1", "1m": return .m1
        case "3", "3m": return .m3
        case "5", "5m": return .m5
        case "15", "15m": return .m15
        case "30", "30m": return .m30
        case "60", "1h", "h": return .h1
        case "120", "2h": return .h2
        case "240", "4h": return .h4
        case "480", "8h": return .h8
        case "720", "12h": return .h12
        case "1440", "1d", "d": return .d1
        case "10080", "1w", "w": return .w1
        default: return nil
        }
    }
}

/// 1:1 TradingView quick interval popup triggered by typing a digit (`0-9`) on the chart.
struct QuickPeriodOverlay: View {
    var store: WorkspaceStore
    let palette: TerminalPalette

    @State private var input: String = ""
    @FocusState private var focused: Bool

    private var matched: CandlePeriod? {
        PeriodQuickParser.parse(input)
    }

    var body: some View {
        ZStack {
            Color.black.opacity(0.32)
                .ignoresSafeArea()
                .onTapGesture { close() }

            VStack(spacing: 10) {
                Text("更改周期")
                    .font(.system(size: 12, weight: .semibold))
                    .foregroundStyle(palette.textSecondary)

                TextField("如 15 / 60 / 2h / 4h / 1d / 1w", text: $input)
                    .textFieldStyle(.plain)
                    .font(.system(size: 22, weight: .semibold))
                    .monospacedDigit()
                    .multilineTextAlignment(.center)
                    .foregroundStyle(palette.textPrimary)
                    .focused($focused)
                    .padding(.vertical, 8)
                    .padding(.horizontal, 14)
                    .background(palette.sidebarBg)
                    .overlay(RoundedRectangle(cornerRadius: 7).stroke(palette.hairline, lineWidth: 1))
                    .clipShape(RoundedRectangle(cornerRadius: 7))
                    .onSubmit { submit() }

                if let matched {
                    Text("按回车切换至 \(matched.label)")
                        .font(.system(size: 11.5, weight: .medium))
                        .foregroundStyle(palette.bull)
                } else {
                    Text("支持 1 / 3 / 5 / 15 / 30 / 1h / 2h / 4h / 8h / 12h / 1d / 1w")
                        .font(.system(size: 10.5))
                        .foregroundStyle(palette.textMuted)
                }
            }
            .padding(18)
            .frame(width: 286)
            .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: 10, isModal: true)
            .shadow(color: Color.black.opacity(0.45), radius: 24, y: 10)
        }
        .onAppear {
            input = store.quickPeriodInitialDigit
            focused = true
        }
        .onExitCommand { close() }
    }

    private func submit() {
        if let p = matched {
            store.activeTab.setPeriod(p, pineScripts: store.pineScripts)
        }
        close()
    }

    private func close() {
        store.showQuickPeriodPicker = false
        store.quickPeriodInitialDigit = ""
    }
}

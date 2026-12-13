import SwiftUI

/// 1:1 TradingView Fibonacci Retracement settings dialog (matches user's exact two-column level checklist & style controls).
struct FibSettingsModal: View {
    var store: WorkspaceStore
    let drawingId: String?
    let palette: TerminalPalette

    @State private var draft: FibRetracementSettings = .default
    @State private var original: FibRetracementSettings = .default

    var body: some View {
        ZStack {
            Color.black.opacity(palette.darkChrome ? 0.36 : 0.16)
                .ignoresSafeArea()
                .onTapGesture { confirm() }

            VStack(spacing: 0) {
                // Header
                HStack {
                    Text("斐波那契回撤")
                        .font(.system(size: 14.5, weight: .semibold))
                        .foregroundStyle(palette.textPrimary)
                    Spacer()
                    Button { cancel() } label: {
                        Image(systemName: "xmark")
                            .font(.system(size: 11.5, weight: .semibold))
                            .foregroundStyle(palette.textSecondary)
                            .frame(width: 24, height: 24)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }
                .padding(.horizontal, 18)
                .padding(.top, 14)
                .padding(.bottom, 10)

                // Underline tab header matching TradingView screenshot
                HStack(spacing: 20) {
                    VStack(spacing: 6) {
                        Text("样式")
                            .font(.system(size: 12.5, weight: .semibold))
                            .foregroundStyle(palette.textPrimary)
                        Rectangle().fill(palette.textPrimary).frame(height: 2)
                    }
                    Spacer()
                }
                .padding(.horizontal, 18)
                .overlay(alignment: .bottom) {
                    Rectangle().fill(palette.hairline).frame(height: 1)
                }

                ScrollView {
                    VStack(alignment: .leading, spacing: 12) {
                        // Top style rows: Trendline toggle, Horizontal line style, Extension mode
                        HStack {
                            Toggle("趋势线", isOn: $draft.showTrendline)
                                .toggleStyle(.checkbox)
                                .font(.system(size: 12))
                                .foregroundStyle(palette.textPrimary)
                            Spacer()
                            Toggle("显示价格", isOn: $draft.showPrices)
                                .toggleStyle(.checkbox)
                                .font(.system(size: 12))
                                .foregroundStyle(palette.textPrimary)
                        }

                        HStack {
                            Toggle("OTE 区 (0.705–0.79)", isOn: $draft.showOteZone)
                                .toggleStyle(.checkbox)
                                .font(.system(size: 12))
                                .foregroundStyle(palette.textPrimary)
                            Spacer()
                            TradingViewHexColorButton(
                                hex: $draft.oteColorHex,
                                palette: palette,
                                compact: true,
                                enabled: draft.showOteZone
                            )
                        }

                        HStack {
                            Text("水平线")
                                .font(.system(size: 12))
                                .foregroundStyle(palette.textSecondary)
                                .frame(width: 58, alignment: .leading)
                            Picker("", selection: $draft.lineStyle) {
                                ForEach(DrawingLineStyle.allCases) { st in
                                    Text(st.label).tag(st)
                                }
                            }
                            .pickerStyle(.segmented)
                            .frame(width: 150)

                            Spacer()

                            Menu {
                                ForEach([0.5, 0.75, 0.85, 1.0, 1.5, 2.0], id: \.self) { w in
                                    Button(String(format: "%.2g px", w)) { draft.lineWidth = w }
                                }
                            } label: {
                                Text(String(format: "%.2gpx", draft.lineWidth))
                                    .font(.system(size: 11, design: .monospaced))
                                    .foregroundStyle(palette.textPrimary)
                                    .padding(.horizontal, 8)
                                    .padding(.vertical, 4)
                                    .background(palette.rowHoverBg)
                                    .clipShape(RoundedRectangle(cornerRadius: 4))
                            }
                            .menuStyle(.borderlessButton)
                        }

                        HStack {
                            Text("延伸")
                                .font(.system(size: 12))
                                .foregroundStyle(palette.textSecondary)
                                .frame(width: 58, alignment: .leading)
                            Picker("", selection: $draft.extendMode) {
                                ForEach(FibExtendMode.allCases) { mode in
                                    Text(mode.label).tag(mode)
                                }
                            }
                            .labelsHidden()
                            .frame(width: 164)
                            Spacer()
                        }

                        Rectangle().fill(palette.hairline).frame(height: 1)

                        // Two-column TradingView level checklist (checkbox + editable numeric ratio + color swatch)
                        let columns = [GridItem(.flexible(), spacing: 14), GridItem(.flexible(), spacing: 14)]
                        LazyVGrid(columns: columns, spacing: 8) {
                            ForEach($draft.levels) { $lv in
                                HStack(spacing: 6) {
                                    Toggle("", isOn: $lv.enabled)
                                        .labelsHidden()
                                        .toggleStyle(.checkbox)

                                    TextField(
                                        "",
                                        value: $lv.ratio,
                                        format: .number.precision(.fractionLength(0...4))
                                    )
                                    .textFieldStyle(.plain)
                                    .font(.system(size: 11.5, design: .monospaced))
                                    .foregroundStyle(lv.enabled ? palette.textPrimary : palette.textMuted)
                                    .padding(.horizontal, 7)
                                    .padding(.vertical, 4)
                                    .background(palette.rowHoverBg)
                                    .overlay(RoundedRectangle(cornerRadius: 4).stroke(palette.hairline, lineWidth: 1))
                                    .clipShape(RoundedRectangle(cornerRadius: 4))

                                    TradingViewHexColorButton(
                                        hex: $lv.colorHex,
                                        palette: palette,
                                        compact: true,
                                        enabled: lv.enabled
                                    )
                                }
                            }
                        }
                    }
                    .padding(18)
                }
                .frame(maxHeight: 400)

                Rectangle().fill(palette.hairline).frame(height: 1)

                // Footer
                HStack(spacing: 10) {
                    Button {
                        draft = .default
                        applyLive()
                    } label: {
                        Text("重置默认")
                            .font(.system(size: 12))
                            .foregroundStyle(palette.textSecondary)
                            .padding(.horizontal, 10)
                            .padding(.vertical, 6)
                            .background(palette.rowHoverBg)
                            .clipShape(RoundedRectangle(cornerRadius: 5))
                    }
                    .buttonStyle(.plain)

                    Spacer()

                    Button("取消") { cancel() }
                        .buttonStyle(.plain)
                        .font(.system(size: 12))
                        .foregroundStyle(palette.textSecondary)
                        .padding(.horizontal, 12)
                        .padding(.vertical, 6)
                        .overlay(RoundedRectangle(cornerRadius: 6).stroke(palette.hairline, lineWidth: 1))

                    Button("确认") { confirm() }
                        .buttonStyle(.plain)
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundStyle(palette.solidActiveFg)
                        .padding(.horizontal, 16)
                        .padding(.vertical, 6)
                        .background(palette.solidActiveBg)
                        .clipShape(RoundedRectangle(cornerRadius: 6))
                }
                .padding(.horizontal, 18)
                .padding(.vertical, 12)
            }
            .frame(width: 398)
            .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: AppRadius.panel, isModal: true)
            .shadow(color: Color.black.opacity(palette.darkChrome ? 0.48 : 0.2), radius: 26, y: 12)
        }
        .onAppear {
            if let id = drawingId,
               let existing = store.activeTab.drawings.first(where: { $0.id == id }),
               let custom = existing.fibSettings {
                draft = custom
                original = custom
            } else {
                draft = store.fibSettings
                original = store.fibSettings
            }
        }
        .onChange(of: draft) { _, _ in
            applyLive()
        }
        .onExitCommand { cancel() }
    }

    private func applyLive() {
        store.fibSettings = draft
        if let id = drawingId,
           var existing = store.activeTab.drawings.first(where: { $0.id == id }) {
            existing.fibSettings = draft
            store.activeTab.updateDrawing(existing, persist: false)
        }
    }

    private func cancel() {
        draft = original
        store.fibSettings = original
        if let id = drawingId,
           var existing = store.activeTab.drawings.first(where: { $0.id == id }) {
            existing.fibSettings = original
            store.activeTab.updateDrawing(existing, persist: true)
        }
        store.editingFibDrawingId = nil
        store.showFibSettingsModal = false
    }

    private func confirm() {
        store.fibSettings = draft
        if let id = drawingId,
           var existing = store.activeTab.drawings.first(where: { $0.id == id }) {
            existing.fibSettings = draft
            store.activeTab.updateDrawing(existing, persist: true)
        }
        store.editingFibDrawingId = nil
        store.showFibSettingsModal = false
    }
}

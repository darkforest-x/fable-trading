import AppKit
import SwiftUI

/// 1:1 TradingView macOS Chart Settings Modal (aligned to Stitch screen `8150d34f5fe6484b98ec6a16f2d85a99`).
/// Houses「商品代码 (K线图自定义主体/边框/影线颜色 + 80色板 & 不透明度)」、「外观与终端」、「画线与数据」.
struct ChartSettingsModal: View {
    var store: WorkspaceStore
    let palette: TerminalPalette

    enum Section: String, CaseIterable, Identifiable {
        case symbol = "商品代码"
        case appearance = "外观与终端"
        case drawings = "画线与数据"

        var id: String { rawValue }
    }

    enum SwatchSlot: String, Identifiable {
        case bodyUp, bodyDown, borderUp, borderDown, wickUp, wickDown
        var id: String { rawValue }
    }

    @State private var activeSection: Section = .symbol
    @State private var activePickerSlot: SwatchSlot? = nil
    @State private var originalV19Palette = true
    @State private var originalStyle: CandleStyleSettings = .default
    @State private var originalTheme: ThemeMode = .tvClassic
    @State private var originalAccent: AccentPreset = .tvBlue
    @State private var originalGlass: GlassAppearanceMode = .solid
    @State private var originalSolidCanvasGuard: Bool = true
    @State private var originalEndpoint: EndpointPreference = .auto
    @State private var originalInvertTrackpad: Bool = false
    @State private var importNotice: String?

    var body: some View {
        ZStack {
            Color.black.opacity(palette.darkChrome ? 0.42 : 0.22)
                .ignoresSafeArea()
                .onTapGesture { confirmAndClose() }

            VStack(spacing: 0) {
                // Header: left "设置" (16pt semibold), right close ×
                HStack {
                    Text("设置")
                        .font(.system(size: 16, weight: .semibold))
                        .foregroundStyle(palette.textPrimary)
                    Spacer()
                    Button { cancelAndClose() } label: {
                        Image(systemName: "xmark")
                            .font(.system(size: 12, weight: .regular))
                            .foregroundStyle(palette.textSecondary)
                            .frame(width: 28, height: 28)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }
                .padding(.horizontal, 20)
                .frame(height: 50)

                Rectangle().fill(palette.hairline).frame(height: 1)

                // Body: Left 156pt Navigation Sidebar + Right Content Pane
                HStack(spacing: 0) {
                    leftSidebar
                    Rectangle().fill(palette.hairline).frame(width: 1)
                    rightContentPane
                }
                .frame(height: 360)

                Rectangle().fill(palette.hairline).frame(height: 1)

                // Footer: Bottom-left "模板 ▾", bottom-right "取消" & solid "确认"
                HStack(spacing: 10) {
                    Menu {
                        Button("深海冰蓝（默认）") {
                            store.candleStyle.pinOceanCandles = true
                        }
                        Button("TradingView 绿红") {
                            applyCustomTemplate(.tvClassic)
                        }
                        Button("TradingView 青绿 / 绯红 (含边框)") {
                            applyCustomTemplate(.tvTealRed)
                        }
                        Button("空心阳线经典") {
                            applyCustomTemplate(.hollowClassic)
                        }
                        Button("极简灰蓝专业版") {
                            applyCustomTemplate(.monochromePro)
                        }
                    } label: {
                        HStack(spacing: 6) {
                            Text("模板")
                                .font(.system(size: 12.5, weight: .regular))
                            Image(systemName: "chevron.down")
                                .font(.system(size: 9.5, weight: .medium))
                        }
                        .foregroundStyle(palette.textPrimary)
                        .padding(.horizontal, 12)
                        .frame(height: 32)
                        .overlay(RoundedRectangle(cornerRadius: 6).stroke(palette.hairline, lineWidth: 1))
                    }
                    .menuStyle(.borderlessButton)
                    .fixedSize()

                    Spacer()

                    Button("取消") { cancelAndClose() }
                        .buttonStyle(.plain)
                        .font(.system(size: 12.5, weight: .regular))
                        .foregroundStyle(palette.textPrimary)
                        .padding(.horizontal, 16)
                        .frame(height: 32)
                        .overlay(RoundedRectangle(cornerRadius: 6).stroke(palette.hairline, lineWidth: 1))

                    Button("确认") { confirmAndClose() }
                        .buttonStyle(.plain)
                        .font(.system(size: 12.5, weight: .medium))
                        .foregroundStyle(palette.solidActiveFg)
                        .padding(.horizontal, 18)
                        .frame(height: 32)
                        .background(palette.solidActiveBg)
                        .clipShape(RoundedRectangle(cornerRadius: 6))
                }
                .padding(.horizontal, 20)
                .frame(height: 56)
            }
            .frame(width: 620)
            .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: AppRadius.panel, isModal: true)
        }
        .onAppear {
            originalStyle = store.candleStyle
            originalV19Palette = store.activeTab.overlayConfig.useV19CandlePalette
            originalTheme = store.themeMode
            originalAccent = store.accentPreset
            originalGlass = store.glassMode
            originalSolidCanvasGuard = store.solidCanvasGuard
            originalEndpoint = store.endpointPreference
            originalInvertTrackpad = store.invertTrackpadHorizontal
        }
        .onExitCommand { cancelAndClose() }
    }

    // MARK: - Left Sidebar

    private var leftSidebar: some View {
        VStack(alignment: .leading, spacing: 4) {
            ForEach(Section.allCases) { sec in
                let selected = (activeSection == sec)
                Button {
                    activePickerSlot = nil
                    activeSection = sec
                } label: {
                    HStack(spacing: 9) {
                        sidebarIcon(for: sec)
                            .frame(width: 16, height: 16)
                        Text(sec.rawValue)
                            .font(.system(size: 13, weight: selected ? .medium : .regular))
                        Spacer(minLength: 0)
                    }
                    .foregroundStyle(selected ? palette.textPrimary : palette.textSecondary)
                    .padding(.horizontal, 12)
                    .frame(height: 34)
                    .background(selected ? palette.rowSelectedBg : Color.clear)
                    .clipShape(RoundedRectangle(cornerRadius: 6))
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
            Spacer()
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 14)
        .frame(width: 156, alignment: .topLeading)
    }

    @ViewBuilder
    private func sidebarIcon(for section: Section) -> some View {
        switch section {
        case .symbol:
            Image(systemName: "chart.bar.xaxis")
                .font(.system(size: 12.5, weight: .regular))
        case .appearance:
            Image(systemName: "paintpalette")
                .font(.system(size: 12.5, weight: .regular))
        case .drawings:
            Image(systemName: "pencil")
                .font(.system(size: 12.5, weight: .regular))
        }
    }

    // MARK: - Right Content Pane

    @ViewBuilder
    private var rightContentPane: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                switch activeSection {
                case .symbol:
                    symbolCandleSection
                case .appearance:
                    appearanceSection
                case .drawings:
                    drawingsSection
                }
            }
            .padding(.horizontal, 24)
            .padding(.vertical, 18)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    // MARK: Tab 1 — 商品代码 (1:1 TradingView K线图设置)

    private var symbolCandleSection: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 14) {
            Text("K线图")
                .font(.system(size: 11, weight: .medium))
                .foregroundStyle(palette.textMuted)
                .tracking(0.4)

            tvCheckboxRow("固定深海冰蓝 K 线", isOn: s.candleStyle.pinOceanCandles)
            if store.candleStyle.pinOceanCandles {
                Text("所有主题使用冰蓝阳线和深灰蓝阴线。纽约周一使用深浅两种绿色。取消固定后可编辑自定义颜色。")
                    .font(.system(size: 12))
                    .foregroundStyle(palette.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            } else {
                tvCheckboxRow("K线颜色基于前一收盘价", isOn: s.candleStyle.colorBasedOnPrevClose)

                candleStylePairRow(
                    label: "主体",
                    isOn: s.candleStyle.showBody,
                    upSlot: .bodyUp,
                    upSwatch: s.candleStyle.bodyUp,
                    downSlot: .bodyDown,
                    downSwatch: s.candleStyle.bodyDown
                )

                candleStylePairRow(
                    label: "边框",
                    isOn: s.candleStyle.showBorder,
                    upSlot: .borderUp,
                    upSwatch: s.candleStyle.borderUp,
                    downSlot: .borderDown,
                    downSwatch: s.candleStyle.borderDown
                )

                candleStylePairRow(
                    label: "影线",
                    isOn: s.candleStyle.showWick,
                    upSlot: .wickUp,
                    upSwatch: s.candleStyle.wickUp,
                    downSlot: .wickDown,
                    downSwatch: s.candleStyle.wickDown
                )
            }

            Divider().padding(.vertical, 2)

            // Live miniature candle preview matching current custom Body / Border / Wick
            HStack(spacing: 12) {
                Text("实时预览")
                    .font(.system(size: 11.5, weight: .regular))
                    .foregroundStyle(palette.textSecondary)
                Spacer()
                CandleStyleMiniPreview(style: store.candleStyle, background: palette.canvasBg)
            }

            if !store.candleStyle.pinOceanCandles && store.activeTab.overlayConfig.useV19CandlePalette && store.activeTab.overlayConfig.showCloud {
                HStack(spacing: 8) {
                    Image(systemName: "info.circle")
                        .font(.system(size: 12))
                        .foregroundStyle(palette.accent)
                    Text("当前已开启「SPIKE 云带 V1.9 灰绿 K 线配色」，关闭后立即显示自定义 K 线颜色。")
                        .font(.system(size: 11))
                        .foregroundStyle(palette.textSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 4)
                    Button("立即关闭灰绿") {
                        store.activeTab.overlayConfig.useV19CandlePalette = false
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 11, weight: .medium))
                    .foregroundStyle(palette.accent)
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 8)
                .background(palette.rowSelectedBg)
                .clipShape(RoundedRectangle(cornerRadius: 6))
            }
        }
    }

    private func tvCheckboxRow(_ title: String, isOn: Binding<Bool>) -> some View {
        Button {
            isOn.wrappedValue.toggle()
        } label: {
            HStack(spacing: 10) {
                tvCheckboxGlyph(checked: isOn.wrappedValue)
                Text(title)
                    .font(.system(size: 13, weight: .regular))
                    .foregroundStyle(palette.textPrimary)
                Spacer(minLength: 0)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }

    private func candleStylePairRow(
        label: String,
        isOn: Binding<Bool>,
        upSlot: SwatchSlot,
        upSwatch: Binding<CandleColorSwatch>,
        downSlot: SwatchSlot,
        downSwatch: Binding<CandleColorSwatch>
    ) -> some View {
        HStack(spacing: 10) {
            Button {
                isOn.wrappedValue.toggle()
            } label: {
                HStack(spacing: 10) {
                    tvCheckboxGlyph(checked: isOn.wrappedValue)
                    Text(label)
                        .font(.system(size: 13, weight: .regular))
                        .foregroundStyle(palette.textPrimary)
                }
                .frame(width: 118, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)

            HStack(spacing: 8) {
                swatchButton(slot: upSlot, swatch: upSwatch, enabled: isOn.wrappedValue)
                swatchButton(slot: downSlot, swatch: downSwatch, enabled: isOn.wrappedValue)
            }
            Spacer(minLength: 0)
        }
    }

    private func tvCheckboxGlyph(checked: Bool) -> some View {
        ZStack {
            RoundedRectangle(cornerRadius: 4, style: .continuous)
                .fill(checked ? palette.solidActiveBg : Color.clear)
                .overlay(
                    RoundedRectangle(cornerRadius: 4, style: .continuous)
                        .stroke(checked ? Color.clear : palette.textMuted.opacity(0.65), lineWidth: 1.2)
                )
            if checked {
                Image(systemName: "checkmark")
                    .font(.system(size: 9.5, weight: .bold))
                    .foregroundStyle(palette.solidActiveFg)
            }
        }
        .frame(width: 16, height: 16)
    }

    private func swatchButton(slot: SwatchSlot, swatch: Binding<CandleColorSwatch>, enabled: Bool) -> some View {
        let isOpen = (activePickerSlot == slot)
        return Button {
            activePickerSlot = isOpen ? nil : slot
        } label: {
            ZStack {
                CheckerboardPatternView(tileSize: 5)
                    .clipShape(RoundedRectangle(cornerRadius: 4))
                RoundedRectangle(cornerRadius: 4)
                    .fill(swatch.wrappedValue.swiftUIColor)
            }
            .frame(width: 24, height: 24)
            .padding(2)
            .background(
                RoundedRectangle(cornerRadius: 6)
                    .stroke(isOpen ? palette.accent : palette.hairline, lineWidth: isOpen ? 1.8 : 1.0)
            )
            .opacity(enabled ? 1.0 : 0.45)
        }
        .buttonStyle(.plain)
        .popover(
            isPresented: Binding(
                get: { activePickerSlot == slot },
                set: { if !$0 && activePickerSlot == slot { activePickerSlot = nil } }
            ),
            arrowEdge: .bottom
        ) {
            TradingViewColorPickerPopover(swatch: swatch, palette: palette)
        }
    }

    // MARK: Tab 2 — 外观与终端

    private var appearanceSection: some View {
        VStack(alignment: .leading, spacing: 15) {
            Text("外观与交互")
                .font(.system(size: 11, weight: .medium))
                .foregroundStyle(palette.textMuted)

            VStack(alignment: .leading, spacing: 6) {
                Text("外观主题")
                    .font(AppFont.body(.regular))
                    .foregroundStyle(palette.textSecondary)
                let cols = [GridItem(.flexible(), spacing: 6), GridItem(.flexible(), spacing: 6), GridItem(.flexible(), spacing: 6)]
                LazyVGrid(columns: cols, spacing: 6) {
                    ForEach(ThemeMode.allCases) { m in
                        let sel = (store.themeMode == m)
                        Button {
                            withAnimation(AppMotion.snappy) { store.themeMode = m }
                        } label: {
                            Text(m.label)
                                .font(AppFont.caption(sel ? .semibold : .regular))
                                .foregroundStyle(sel ? .white : palette.textPrimary)
                                .frame(maxWidth: .infinity)
                                .padding(.vertical, 5.5)
                                .background(sel ? palette.accent : palette.controlTrackBg)
                                .clipShape(RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous))
                                .contentShape(Rectangle())
                        }
                        .buttonStyle(TactileButtonStyle())
                    }
                }
            }

            HStack(spacing: 12) {
                Text("主强调色")
                    .font(AppFont.body(.regular))
                    .foregroundStyle(palette.textSecondary)
                Spacer()
                HStack(spacing: 8) {
                    ForEach(AccentPreset.allCases) { preset in
                        let sel = (store.accentPreset == preset)
                        Button {
                            withAnimation(AppMotion.snappy) { store.accentPreset = preset }
                        } label: {
                            ZStack {
                                Circle().fill(Color(hex: preset.swatchHex)).frame(width: 18, height: 18)
                                if sel {
                                    Circle().stroke(palette.chromeBg, lineWidth: 1.8).frame(width: 14, height: 14)
                                    Circle().stroke(Color(hex: preset.swatchHex), lineWidth: 1.6).frame(width: 22, height: 22)
                                }
                            }
                        }
                        .buttonStyle(TactileButtonStyle(pressedScale: 0.92))
                        .help(preset.label)
                    }
                }
            }

            VStack(alignment: .leading, spacing: 6) {
                Text("窗口玻璃质感")
                    .font(AppFont.body(.regular))
                    .foregroundStyle(palette.textSecondary)
                Picker("", selection: Binding(get: { store.glassMode }, set: { store.glassMode = $0 })) {
                    ForEach(GlassAppearanceMode.allCases) { m in
                        Text(m.label).tag(m)
                    }
                }
                .pickerStyle(.segmented)
                .labelsHidden()
            }

            tvCheckboxRow("仅外框通透 · K 线画布保持纯底锐利", isOn: Binding(
                get: { store.solidCanvasGuard },
                set: { store.solidCanvasGuard = $0 }
            ))

            VStack(alignment: .leading, spacing: 6) {
                Text("数据源节点")
                    .font(.system(size: 12.5, weight: .regular))
                    .foregroundStyle(palette.textSecondary)
                Picker("", selection: Binding(get: { store.endpointPreference }, set: { store.endpointPreference = $0 })) {
                    ForEach(EndpointPreference.allCases, id: \.self) { ep in
                        Text(ep.title).tag(ep)
                    }
                }
                .labelsHidden()
            }

            tvCheckboxRow("反转触控板双指左右平移方向", isOn: Binding(
                get: { store.invertTrackpadHorizontal },
                set: { store.invertTrackpadHorizontal = $0 }
            ))
        }
    }

    // MARK: Tab 3 — 画线与数据

    private var drawingsSection: some View {
        let tab = store.activeTab
        return VStack(alignment: .leading, spacing: 14) {
            Text("本合约画线同步 (\(PriceFormatter.shortSymbol(tab.symbol)))")
                .font(.system(size: 11, weight: .medium))
                .foregroundStyle(palette.textMuted)

            HStack(spacing: 10) {
                Button("导出到剪贴板") {
                    if let text = try? DrawingStore.shared.exportJSON(for: tab.symbol) {
                        NSPasteboard.general.clearContents()
                        NSPasteboard.general.setString(text, forType: .string)
                        importNotice = "已复制 \(tab.drawings.count) 条画线"
                    }
                }
                .buttonStyle(.plain)
                .font(.system(size: 12.5))
                .foregroundStyle(palette.textPrimary)
                .padding(.horizontal, 12)
                .frame(height: 30)
                .overlay(RoundedRectangle(cornerRadius: 6).stroke(palette.hairline, lineWidth: 1))

                Button("从剪贴板导入") {
                    if let raw = NSPasteboard.general.string(forType: .string),
                       let items = try? DrawingStore.shared.importJSON(raw, for: tab.symbol) {
                        tab.drawings = items
                        importNotice = "已导入 \(items.count) 条画线"
                    } else {
                        importNotice = "剪贴板格式无效"
                    }
                }
                .buttonStyle(.plain)
                .font(.system(size: 12.5))
                .foregroundStyle(palette.textPrimary)
                .padding(.horizontal, 12)
                .frame(height: 30)
                .overlay(RoundedRectangle(cornerRadius: 6).stroke(palette.hairline, lineWidth: 1))

                Spacer()
            }

            if let importNotice {
                Text(importNotice)
                    .font(.system(size: 11.5))
                    .foregroundStyle(palette.bull)
            }
        }
    }

    private func applyCustomTemplate(_ style: CandleStyleSettings) {
        store.candleStyle = style
        store.activeTab.overlayConfig.useV19CandlePalette = false
    }

    private func cancelAndClose() {
        store.candleStyle = originalStyle
        store.activeTab.overlayConfig.useV19CandlePalette = originalV19Palette
        store.themeMode = originalTheme
        store.accentPreset = originalAccent
        store.glassMode = originalGlass
        store.solidCanvasGuard = originalSolidCanvasGuard
        store.endpointPreference = originalEndpoint
        store.invertTrackpadHorizontal = originalInvertTrackpad
        store.showChartSettingsModal = false
    }

    private func confirmAndClose() {
        store.candleStyle.save()
        store.showChartSettingsModal = false
    }
}

// MARK: - 1:1 TradingView 80-Color Picker Popover with Custom Hex & Opacity Slider

struct TradingViewColorPickerPopover: View {
    @Binding var swatch: CandleColorSwatch
    let palette: TerminalPalette
    var showOpacity: Bool = true

    @State private var showCustomInput = false
    @State private var hexDraft = ""
    @State private var systemColor: Color = .green

    /// Exact 10-column TradingView swatch matrix (10 grayscale + 10 vivid primary + 6x10 tint/shade steps = 80 colors).
    static let grayscaleRow: [UInt32] = [
        0xFFFFFF, 0xE0E3EB, 0xD1D4DC, 0xB2B5BE, 0x9598A1, 0x787B86, 0x5D606B, 0x434651, 0x2A2E39, 0x000000,
    ]

    static let primaryRow: [UInt32] = [
        0xEF384A, 0xFF9800, 0xFFEB3B, 0x4CAF50, 0x089981, 0x00BCD4, 0x2962FF, 0x673AB7, 0x9C27B0, 0xE91E63,
    ]

    static let shadeMatrix: [[UInt32]] = [
        [0xFFCDD2, 0xFFE0B2, 0xFFF9C4, 0xC8E6C9, 0xB2DFDB, 0xB2EBF2, 0xBBDEFB, 0xD1C4E9, 0xE1BEE7, 0xF8BBD0],
        [0xEF9A9A, 0xFFCC80, 0xFFF59D, 0xA5D6A7, 0x80CBC4, 0x80DEEA, 0x90CAF9, 0xB39DDB, 0xCE93D8, 0xF48FB1],
        [0xE57373, 0xFFB74D, 0xFFF176, 0x81C784, 0x4DB6AC, 0x4DD0E1, 0x64B5F6, 0x9575CD, 0xBA68C8, 0xF06292],
        [0xF23645, 0xFFA726, 0xFFEE58, 0x66BB6A, 0x26A69A, 0x26C6DA, 0x42A5F5, 0x7E57C2, 0xAB47BC, 0xEC407A],
        [0xD32F2F, 0xF57C00, 0xFBC02D, 0x388E3C, 0x00796B, 0x0097A7, 0x1976D2, 0x512DA8, 0x7B1FA2, 0xC2185B],
        [0x8B0000, 0xE65100, 0xF57F17, 0x1B5E20, 0x004D40, 0x006064, 0x0D47A1, 0x311B92, 0x4A148C, 0x880E4F],
    ]

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            // Row 1: 10 Grayscale
            swatchGridRow(Self.grayscaleRow)

            // Row 2: 10 Vivid Primary Colors
            swatchGridRow(Self.primaryRow)

            // Rows 3-8: 60 Tint/Shade Matrix
            VStack(spacing: 4) {
                ForEach(0..<Self.shadeMatrix.count, id: \.self) { r in
                    swatchGridRow(Self.shadeMatrix[r])
                }
            }

            Rectangle().fill(palette.hairline).frame(height: 1)

            // Custom "+" & Hex input + native macOS ColorPicker
            HStack(spacing: 8) {
                Button {
                    showCustomInput.toggle()
                    hexDraft = swatch.hexString
                } label: {
                    HStack(spacing: 4) {
                        Image(systemName: "plus")
                            .font(.system(size: 11, weight: .semibold))
                        Text("自定义")
                            .font(.system(size: 11.5))
                    }
                    .foregroundStyle(palette.textPrimary)
                    .padding(.horizontal, 8)
                    .frame(height: 24)
                    .overlay(RoundedRectangle(cornerRadius: 5).stroke(palette.hairline, lineWidth: 1))
                }
                .buttonStyle(.plain)

                ColorPicker("", selection: $systemColor, supportsOpacity: false)
                    .labelsHidden()
                    .frame(width: 24, height: 22)
                    .onChange(of: systemColor) { _, next in
                        if let hex = next.toHexUInt32() {
                            swatch.hex = hex
                            hexDraft = swatch.hexString
                        }
                    }

                Spacer()

                Text(swatch.hexString)
                    .font(.system(size: 11, design: .monospaced))
                    .foregroundStyle(palette.textSecondary)
            }

            if showCustomInput {
                HStack(spacing: 6) {
                    TextField("#4CAF50", text: $hexDraft)
                        .textFieldStyle(.roundedBorder)
                        .font(.system(size: 11.5, design: .monospaced))
                        .onSubmit { applyHexDraft() }
                    Button("应用") { applyHexDraft() }
                        .buttonStyle(.borderedProminent)
                        .controlSize(.small)
                }
            }

            // Opacity section: label + checkered gradient track + live percentage pill
            if showOpacity {
                VStack(alignment: .leading, spacing: 6) {
                    Text("不透明度")
                        .font(.system(size: 11.5, weight: .regular))
                        .foregroundStyle(palette.textSecondary)

                    HStack(spacing: 10) {
                        CheckeredOpacitySlider(
                            value: $swatch.opacity,
                            baseColor: swatch.opaqueColor
                        )
                        .frame(height: 16)

                        Text("\(Int(Foundation.round(swatch.opacity * 100)))%")
                            .font(.system(size: 11.5, weight: .regular))
                            .monospacedDigit()
                            .foregroundStyle(palette.textPrimary)
                            .frame(width: 44, height: 24)
                            .overlay(RoundedRectangle(cornerRadius: 4).stroke(palette.hairline, lineWidth: 1))
                    }
                }
            }
        }
        .padding(14)
        .frame(width: 262)
        .background(palette.chromeBg)
        .preferredColorScheme(palette.darkChrome ? .dark : .light)
        .onAppear {
            hexDraft = swatch.hexString
            systemColor = swatch.opaqueColor
        }
    }

    private func swatchGridRow(_ hexes: [UInt32]) -> some View {
        HStack(spacing: 4) {
            ForEach(hexes, id: \.self) { h in
                let selected = (swatch.hex == h)
                Button {
                    swatch.hex = h
                    hexDraft = swatch.hexString
                    systemColor = swatch.opaqueColor
                } label: {
                    ZStack {
                        RoundedRectangle(cornerRadius: 3)
                            .fill(Color(hex: h))
                            .overlay(
                                RoundedRectangle(cornerRadius: 3)
                                    .stroke(h == 0xFFFFFF ? Color.black.opacity(0.14) : Color.clear, lineWidth: 0.8)
                            )
                        if selected {
                            RoundedRectangle(cornerRadius: 4)
                                .stroke(palette.darkChrome ? Color.white : Color(hex: 0x131722), lineWidth: 1.8)
                                .padding(-1.5)
                        }
                    }
                    .frame(width: 19.5, height: 19.5)
                }
                .buttonStyle(.plain)
            }
        }
    }

    private func applyHexDraft() {
        let cleaned = hexDraft.trimmingCharacters(in: .whitespacesAndNewlines)
            .replacingOccurrences(of: "#", with: "")
        guard cleaned.count == 6, let parsed = UInt32(cleaned, radix: 16) else { return }
        swatch.hex = parsed
        systemColor = swatch.opaqueColor
    }
}

/// Reusable TradingView-style swatch button that opens the 80-color `TradingViewColorPickerPopover`
/// for any `UInt32` RGB hex binding (used across indicator & Fibonacci settings modals).
struct TradingViewHexColorButton: View {
    @Binding var hex: UInt32
    let palette: TerminalPalette
    var compact: Bool = false
    var enabled: Bool = true

    @State private var isPresented = false

    private var swatchBinding: Binding<CandleColorSwatch> {
        Binding(
            get: { CandleColorSwatch(hex: hex, opacity: 1.0) },
            set: { hex = $0.hex }
        )
    }

    var body: some View {
        Button {
            isPresented.toggle()
        } label: {
            if compact {
                RoundedRectangle(cornerRadius: 4)
                    .fill(Color(hex: hex).opacity(enabled ? 1.0 : 0.45))
                    .frame(width: 22, height: 22)
                    .padding(2)
                    .background(
                        RoundedRectangle(cornerRadius: 5.5)
                            .stroke(isPresented ? palette.accent : palette.hairline, lineWidth: isPresented ? 1.6 : 1.0)
                    )
            } else {
                HStack(spacing: 6) {
                    RoundedRectangle(cornerRadius: 3.5)
                        .fill(Color(hex: hex).opacity(enabled ? 1.0 : 0.45))
                        .frame(width: 24, height: 16)
                        .overlay(
                            RoundedRectangle(cornerRadius: 3.5)
                                .stroke(Color.black.opacity(palette.darkChrome ? 0.25 : 0.14), lineWidth: 0.7)
                        )
                    Image(systemName: "chevron.down")
                        .font(.system(size: 8.5, weight: .semibold))
                        .foregroundStyle(palette.textMuted)
                }
                .padding(.horizontal, 6)
                .padding(.vertical, 4)
                .background(palette.rowHoverBg)
                .overlay(
                    RoundedRectangle(cornerRadius: 5.5)
                        .stroke(isPresented ? palette.accent : palette.hairline, lineWidth: isPresented ? 1.4 : 0.9)
                )
                .clipShape(RoundedRectangle(cornerRadius: 5.5))
            }
        }
        .buttonStyle(.plain)
        .popover(isPresented: $isPresented, arrowEdge: .bottom) {
            TradingViewColorPickerPopover(swatch: swatchBinding, palette: palette, showOpacity: false)
        }
    }
}

// MARK: - Checkered Opacity Slider & Miniature Preview

private struct CheckeredOpacitySlider: View {
    @Binding var value: Double
    let baseColor: Color

    var body: some View {
        GeometryReader { geo in
            let w = max(1, geo.size.width)
            let clamped = min(1.0, max(0.0, value))
            let thumbX = clamped * w

            ZStack(alignment: .leading) {
                ZStack {
                    CheckerboardPatternView(tileSize: 4)
                    LinearGradient(
                        colors: [baseColor.opacity(0.0), baseColor.opacity(1.0)],
                        startPoint: .leading,
                        endPoint: .trailing
                    )
                }
                .frame(height: 10)
                .clipShape(Capsule())
                .overlay(Capsule().stroke(Color.black.opacity(0.12), lineWidth: 0.6))

                Circle()
                    .fill(Color.white)
                    .overlay(Circle().stroke(Color(hex: 0x131722), lineWidth: 1.6))
                    .shadow(color: Color.black.opacity(0.22), radius: 2, y: 1)
                    .frame(width: 14, height: 14)
                    .offset(x: min(max(0, thumbX - 7), max(0, w - 14)))
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .contentShape(Rectangle())
            .gesture(
                DragGesture(minimumDistance: 0)
                    .onChanged { g in
                        value = min(1.0, max(0.0, Double(g.location.x / w)))
                    }
            )
        }
    }
}

private struct CheckerboardPatternView: View {
    let tileSize: CGFloat

    var body: some View {
        Canvas { ctx, size in
            let light = Color(hex: 0xFFFFFF)
            let gray = Color(hex: 0xD1D4DC)
            let cols = Int(ceil(size.width / tileSize))
            let rows = Int(ceil(size.height / tileSize))
            for r in 0..<rows {
                for c in 0..<cols {
                    let rect = CGRect(x: CGFloat(c) * tileSize, y: CGFloat(r) * tileSize, width: tileSize, height: tileSize)
                    ctx.fill(Path(rect), with: .color((r + c).isMultiple(of: 2) ? light : gray))
                }
            }
        }
    }
}

private struct CandleStyleMiniPreview: View {
    let style: CandleStyleSettings
    let background: Color

    var body: some View {
        Canvas { ctx, size in
            let samples: [(x: CGFloat, h: CGFloat, o: CGFloat, c: CGFloat, l: CGFloat, up: Bool)] = [
                (16, 4, 24, 10, 30, true),
                (34, 6, 12, 26, 31, false),
                (52, 3, 25, 8, 29, true),
                (70, 5, 11, 24, 30, false),
            ]
            for (i, s) in samples.enumerated() {
                let top = min(s.o, s.c), bot = max(s.o, s.c)
                let bodyRect = CGRect(x: s.x - 4, y: top, width: 8, height: max(2, bot - top))
                if style.pinOceanCandles {
                    let colors: OceanCandle = i < 2 ? (s.up ? .up : .down) : (s.up ? .mondayUp : .mondayDown)
                    ctx.fill(Path(CGRect(x: s.x - 0.5, y: s.h, width: 1, height: s.l - s.h)), with: .color(colors.edge))
                    ctx.fill(Path(bodyRect), with: .color(colors.body))
                    ctx.stroke(Path(bodyRect.insetBy(dx: 0.5, dy: 0.5)), with: .color(colors.edge), lineWidth: 1)
                    continue
                }
                let bodySw = s.up ? style.bodyUp : style.bodyDown
                let borderSw = s.up ? style.borderUp : style.borderDown
                let wickSw = s.up ? style.wickUp : style.wickDown

                if style.showWick {
                    let split = !style.showBody || bodySw.opacity < 0.99
                    if split {
                        if top > s.h { ctx.fill(Path(CGRect(x: s.x - 0.5, y: s.h, width: 1, height: top - s.h)), with: .color(wickSw.swiftUIColor)) }
                        if s.l > bot { ctx.fill(Path(CGRect(x: s.x - 0.5, y: bot, width: 1, height: s.l - bot)), with: .color(wickSw.swiftUIColor)) }
                    } else {
                        ctx.fill(Path(CGRect(x: s.x - 0.5, y: s.h, width: 1, height: s.l - s.h)), with: .color(wickSw.swiftUIColor))
                    }
                }
                if style.showBody && bodySw.opacity > 0.001 {
                    ctx.fill(Path(bodyRect), with: .color(bodySw.swiftUIColor))
                }
                if style.showBorder && borderSw.opacity > 0.001 {
                    ctx.stroke(Path(bodyRect.insetBy(dx: 0.5, dy: 0.5)), with: .color(borderSw.swiftUIColor), lineWidth: 1.0)
                }
            }
        }
        .frame(width: 86, height: 34)
        .background(background)
        .clipShape(RoundedRectangle(cornerRadius: 6))
        .overlay(RoundedRectangle(cornerRadius: 6).stroke(Color.gray.opacity(0.25), lineWidth: 1))
    }
}

private extension Color {
    func toHexUInt32() -> UInt32? {
        guard let ns = NSColor(self).usingColorSpace(.sRGB) else { return nil }
        let r = UInt32(max(0, min(255, Foundation.round(ns.redComponent * 255.0))))
        let g = UInt32(max(0, min(255, Foundation.round(ns.greenComponent * 255.0))))
        let b = UInt32(max(0, min(255, Foundation.round(ns.blueComponent * 255.0))))
        return (r << 16) | (g << 8) | b
    }
}

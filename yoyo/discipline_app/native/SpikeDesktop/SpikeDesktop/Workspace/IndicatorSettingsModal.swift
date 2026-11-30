import SwiftUI

/// 1:1 TradingView Indicator Settings Modal (Inputs / Style tabs, live preview, Reset Defaults, translucent glass card).
struct IndicatorSettingsModal: View {
    var store: WorkspaceStore
    let target: IndicatorSettingsTarget
    let palette: TerminalPalette

    enum Tab: String, CaseIterable {
        case inputs = "输入"
        case style = "样式"
    }

    @State private var activeTab: Tab = .inputs
    @State private var originalSnapshot: IndicatorSettings = .default
    @State private var originalOverlayConfig: ChartOverlayConfig = ChartOverlayConfig()

    var body: some View {
        ZStack {
            Color.black.opacity(palette.darkChrome ? 0.36 : 0.16)
                .ignoresSafeArea()
                .onTapGesture { confirmAndClose() }

            VStack(spacing: 0) {
                // Header
                HStack {
                    Text(target.title)
                        .font(.system(size: 14.5, weight: .semibold))
                        .foregroundStyle(palette.textPrimary)
                    Spacer()
                    Button { cancelAndClose() } label: {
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

                // TradingView underline tabs (输入 / 样式)
                HStack(spacing: 20) {
                    ForEach(Tab.allCases, id: \.self) { t in
                        let sel = (activeTab == t)
                        Button {
                            activeTab = t
                        } label: {
                            VStack(spacing: 6) {
                                Text(t.rawValue)
                                    .font(.system(size: 12.5, weight: sel ? .semibold : .regular))
                                    .foregroundStyle(sel ? palette.textPrimary : palette.textSecondary)
                                Rectangle()
                                    .fill(sel ? palette.textPrimary : Color.clear)
                                    .frame(height: 2)
                            }
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                    }
                    Spacer()
                }
                .padding(.horizontal, 18)
                .overlay(alignment: .bottom) {
                    Rectangle().fill(palette.hairline).frame(height: 1)
                }

                // Body content
                ScrollView {
                    VStack(alignment: .leading, spacing: 12) {
                        switch target {
                        case .cloudV19:
                            if activeTab == .inputs { cloudV19Inputs } else { cloudV19Styles }
                        case .monthFib:
                            if activeTab == .inputs { monthFibInputs } else { monthFibStyles }
                        case .dualMA:
                            if activeTab == .inputs { dualMAInputs } else { dualMAStyles }
                        case .orderSignalV3:
                            if activeTab == .inputs { orderSignalV3Inputs } else { orderSignalV3Styles }
                        }
                    }
                    .padding(18)
                }
                .frame(maxHeight: 410)

                Rectangle().fill(palette.hairline).frame(height: 1)

                // Footer
                HStack(spacing: 10) {
                    Button {
                        resetCurrentTarget()
                    } label: {
                        HStack(spacing: 4) {
                            Image(systemName: "arrow.counterclockwise")
                                .font(.system(size: 10.5))
                            Text("默认设置")
                                .font(.system(size: 12))
                        }
                        .foregroundStyle(palette.textSecondary)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 6)
                        .background(palette.rowHoverBg)
                        .clipShape(RoundedRectangle(cornerRadius: 5))
                    }
                    .buttonStyle(.plain)

                    Spacer()

                    Button("取消") { cancelAndClose() }
                        .buttonStyle(.plain)
                        .font(.system(size: 12))
                        .foregroundStyle(palette.textSecondary)
                        .padding(.horizontal, 12)
                        .padding(.vertical, 6)
                        .overlay(RoundedRectangle(cornerRadius: 6).stroke(palette.hairline, lineWidth: 1))

                    Button("确定") { confirmAndClose() }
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
            .frame(width: 416)
            .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: AppRadius.panel, isModal: true)
            .shadow(color: Color.black.opacity(palette.darkChrome ? 0.45 : 0.18), radius: 26, y: 12)
        }
        .onAppear {
            originalSnapshot = store.indicatorSettings
            originalOverlayConfig = store.activeTab.overlayConfig
        }
        .onExitCommand { cancelAndClose() }
    }

    // MARK: - SPIKE Cloud V1.9 Tabs

    private var cloudV19Inputs: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("参考框信号周期")
            HStack {
                Text("确认周期")
                    .font(.system(size: 12))
                    .foregroundStyle(palette.textPrimary)
                Spacer()
                Picker("", selection: s.indicatorSettings.cloudV19.planTimeframe) {
                    ForEach(CloudPlanTimeframe.allCases) { tf in
                        Text(tf.label).tag(tf)
                    }
                }
                .pickerStyle(.segmented)
                .labelsHidden()
                .frame(width: 196)
            }
            toggleRow("固定 12H 云带定方向（小周期提前确认）", isOn: s.indicatorSettings.cloudV19.lock12HCloudDirection)
            let curTf = store.indicatorSettings.cloudV19.planTimeframe
            let lock12H = store.indicatorSettings.cloudV19.lock12HCloudDirection
            Text(
                curTf == .h12
                    ? "默认 12H（与原 V1.9 一致）；切换 15m / 1H / 4H 后可配合上方开关对比两种口径。"
                    : (lock12H
                        ? "当前：12H 云带定方向与翻云退出，按 \(curTf.label) 收盘每周首根提前确认插针收回。"
                        : "当前：纯 \(curTf.label) 自身 EMA20/50 云带定方向、收回与退出（每周首根）。")
            )
            .font(.system(size: 11))
            .foregroundStyle(palette.textMuted)
            .fixedSize(horizontal: false, vertical: true)

            sectionTitle("止损设置")
            doubleRow("BTC / ETH 止损 (%)", value: s.indicatorSettings.cloudV19.btcEthStopPct, range: 0.2...20.0, step: 0.1, format: "%.1f%%")
            doubleRow("其他币种止损 (%)", value: s.indicatorSettings.cloudV19.otherStopPct, range: 0.2...25.0, step: 0.1, format: "%.1f%%")

            sectionTitle("4H 主趋势线 V1.3 参数")
            toggleRow("同时画上升支撑线", isOn: s.indicatorSettings.cloudV19.tlShowSupport)
            toggleRow("向左延长 12 天作参考", isOn: s.indicatorSettings.cloudV19.tlLeftGuide)
            intRow("高低点左右确认根数 (swing)", value: s.indicatorSettings.cloudV19.tlSwing, range: 1...12)
            intRow("首末触点最小间隔 (4H 根数)", value: s.indicatorSettings.cloudV19.tlMinSpan, range: 12...240, step: 6)
            intRow("独立触点最小间隔 (4H 根数)", value: s.indicatorSettings.cloudV19.tlGap, range: 4...60, step: 2)
            doubleRow("贴线容差 (ATR)", value: s.indicatorSettings.cloudV19.tlNearAtr, range: 0.1...1.5, step: 0.05, format: "%.2f")
            doubleRow("最大悬空距离 (ATR)", value: s.indicatorSettings.cloudV19.tlMaxGap, range: 1.0...30.0, step: 0.5, format: "%.1f")
        }
    }

    private var cloudV19Styles: some View {
        let s = Bindable(store)
        let tab = store.activeTab
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("4H 主趋势线样式")
            toggleRow("显示 4H 主趋势线", isOn: Binding(get: { tab.overlayConfig.showTrendline }, set: { tab.overlayConfig.showTrendline = $0 }))
            colorRow("下降压力线 (深色画布)", hex: s.indicatorSettings.cloudV19.tlResistanceDarkHex)
            colorRow("下降压力线 (浅色画布)", hex: s.indicatorSettings.cloudV19.tlResistanceLightHex)
            colorRow("上升支撑线颜色", hex: s.indicatorSettings.cloudV19.tlSupportHex)
            widthRow("趋势线粗细", value: s.indicatorSettings.cloudV19.tlLineWidth)
            sliderRow("历史趋势线透明度", value: s.indicatorSettings.cloudV19.tlHistoryOpacity, range: 0.08...0.95)

            sectionTitle("EMA 20/50 云带与参考框")
            toggleRow("显示 EMA 20/50 云带", isOn: Binding(get: { tab.overlayConfig.showCloud }, set: { tab.overlayConfig.showCloud = $0; tab.recomputeIndicators() }))
            colorRow("多头云带颜色", hex: s.indicatorSettings.cloudV19.cloudBullHex)
            colorRow("空头云带颜色", hex: s.indicatorSettings.cloudV19.cloudBearHex)
            sliderRow("云带透明度", value: s.indicatorSettings.cloudV19.cloudOpacity, range: 0.05...0.55)
            toggleRow("显示历史交易参考框", isOn: Binding(get: { tab.overlayConfig.showV19Plans }, set: { tab.overlayConfig.showV19Plans = $0 }))
            toggleRow("区分确认前区间（暗色 · 显首K）", isOn: s.indicatorSettings.cloudV19.distinguishPreConfirmZone)
            toggleRow("显示小号 R 数字 (5R/10R/最高)", isOn: s.indicatorSettings.cloudV19.showRLabels)
            colorRow("参考框盈利区", hex: s.indicatorSettings.cloudV19.profitFillHex)
            colorRow("参考框止损区", hex: s.indicatorSettings.cloudV19.lossFillHex)
            sliderRow("参考框透明度", value: s.indicatorSettings.cloudV19.planOpacity, range: 0.08...0.50)

            sectionTitle("K 线与周一 1.618")
            toggleRow("显示周一 1.618 与高低点", isOn: Binding(get: { tab.overlayConfig.showMondayFib }, set: { tab.overlayConfig.showMondayFib = $0 }))
            widthRow("周一 1.618 线宽", value: s.indicatorSettings.cloudV19.mondayLineWidth)
            toggleRow("显示区间外 Stoch 勾叉 (✓ / ×)", isOn: Binding(get: { tab.overlayConfig.showV19Markers }, set: { tab.overlayConfig.showV19Markers = $0 }))
            toggleRow("V1.9 灰绿 K 线配色", isOn: Binding(get: { tab.overlayConfig.useV19CandlePalette }, set: { tab.overlayConfig.useV19CandlePalette = $0 }))
            colorRow("周一 K 线颜色", hex: s.indicatorSettings.cloudV19.mondayCandleHex)
            colorRow("普通 K 线颜色", hex: s.indicatorSettings.cloudV19.ordinaryCandleHex)
            toggleRow("信号关键 K 蓝色高亮", isOn: Binding(get: { tab.overlayConfig.showV19KeyCandles }, set: { tab.overlayConfig.showV19KeyCandles = $0 }))
        }
    }

    // MARK: - Month First Week 1.618 Tabs

    private var monthFibInputs: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("区间计算口径")
            HStack {
                Text("区间时区")
                    .font(.system(size: 12))
                    .foregroundStyle(palette.textPrimary)
                Spacer()
                Picker("", selection: s.indicatorSettings.monthFib.timezoneId) {
                    ForEach(MonthFibSettings.supportedTimezones, id: \.id) { tz in
                        Text(tz.label).tag(tz.id)
                    }
                }
                .labelsHidden()
                .frame(width: 196)
            }
            Text("按所选时区取每月第一个完整周一 00:00 至下周一 00:00 的高低区间，首周结束后生效。")
                .font(.system(size: 11))
                .foregroundStyle(palette.textMuted)
        }
    }

    private var monthFibStyles: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("线条颜色与线型")
            colorRow("上 1.618 颜色", hex: s.indicatorSettings.monthFib.upper1618Hex)
            colorRow("下 1.618 颜色", hex: s.indicatorSettings.monthFib.lower1618Hex)
            toggleRow("显示首周高低点线", isOn: s.indicatorSettings.monthFib.showFirstWeekBounds)
            if store.indicatorSettings.monthFib.showFirstWeekBounds {
                colorRow("首周高低点颜色", hex: s.indicatorSettings.monthFib.boundaryHex)
            }
            widthRow("线宽", value: s.indicatorSettings.monthFib.lineWidth)
            HStack {
                Text("线型")
                    .font(.system(size: 12))
                    .foregroundStyle(palette.textPrimary)
                Spacer()
                Picker("", selection: s.indicatorSettings.monthFib.lineStyle) {
                    ForEach(DrawingLineStyle.allCases) { st in
                        Text(st.label).tag(st)
                    }
                }
                .pickerStyle(.segmented)
                .frame(width: 160)
            }
            sliderRow("历史月份不透明度", value: s.indicatorSettings.monthFib.historyOpacity, range: 0.2...1.0)
            toggleRow("首周区间背景填充", isOn: s.indicatorSettings.monthFib.showFirstWeekShade)
            toggleRow("显示右侧价格文字标签", isOn: s.indicatorSettings.monthFib.showPriceLabels)
        }
    }

    // MARK: - Dual MA V1.1 Tabs

    private var dualMAInputs: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("均线周期 (SMA + EMA)")
            intRow("短周期 (默认 20)", value: s.indicatorSettings.dualMA.shortPeriod, range: 2...200)
            intRow("中周期 (默认 60)", value: s.indicatorSettings.dualMA.midPeriod, range: 5...300)
            intRow("长周期 (默认 120)", value: s.indicatorSettings.dualMA.longPeriod, range: 10...500)
        }
    }

    private var dualMAStyles: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("均线配色与粗细")
            colorRow("短周期组颜色", hex: s.indicatorSettings.dualMA.shortHex)
            colorRow("中周期组颜色", hex: s.indicatorSettings.dualMA.midHex)
            colorRow("长周期组颜色", hex: s.indicatorSettings.dualMA.longHex)
            widthRow("线条粗细", value: s.indicatorSettings.dualMA.lineWidth)
        }
    }

    // MARK: - Reusable Setting Rows

    private func sectionTitle(_ title: String) -> some View {
        Text(title)
            .font(.system(size: 11, weight: .semibold))
            .foregroundStyle(palette.textMuted)
            .padding(.top, 4)
    }

    private func toggleRow(_ label: String, isOn: Binding<Bool>) -> some View {
        HStack {
            Text(label)
                .font(.system(size: 12))
                .foregroundStyle(palette.textPrimary)
            Spacer()
            Toggle("", isOn: isOn)
                .labelsHidden()
                .toggleStyle(.switch)
                .controlSize(.small)
        }
    }

    private func intRow(_ label: String, value: Binding<Int>, range: ClosedRange<Int>, step: Int = 1) -> some View {
        HStack {
            Text(label)
                .font(.system(size: 12))
                .foregroundStyle(palette.textPrimary)
            Spacer()
            HStack(spacing: 4) {
                Button { value.wrappedValue = max(range.lowerBound, value.wrappedValue - step) } label: {
                    Image(systemName: "minus").font(.system(size: 10, weight: .bold))
                        .frame(width: 22, height: 22)
                        .background(palette.rowHoverBg)
                        .clipShape(RoundedRectangle(cornerRadius: 4))
                }.buttonStyle(.plain)

                Text("\(value.wrappedValue)")
                    .font(.system(size: 12, weight: .medium, design: .monospaced))
                    .foregroundStyle(palette.textPrimary)
                    .frame(width: 44, alignment: .center)

                Button { value.wrappedValue = min(range.upperBound, value.wrappedValue + step) } label: {
                    Image(systemName: "plus").font(.system(size: 10, weight: .bold))
                        .frame(width: 22, height: 22)
                        .background(palette.rowHoverBg)
                        .clipShape(RoundedRectangle(cornerRadius: 4))
                }.buttonStyle(.plain)
            }
            .foregroundStyle(palette.textSecondary)
        }
    }

    private func doubleRow(_ label: String, value: Binding<Double>, range: ClosedRange<Double>, step: Double, format: String) -> some View {
        HStack {
            Text(label)
                .font(.system(size: 12))
                .foregroundStyle(palette.textPrimary)
            Spacer()
            HStack(spacing: 4) {
                Button {
                    let next = (value.wrappedValue - step).clamped(to: range)
                    value.wrappedValue = (next * 100).rounded() / 100
                } label: {
                    Image(systemName: "minus").font(.system(size: 10, weight: .bold))
                        .frame(width: 22, height: 22)
                        .background(palette.rowHoverBg)
                        .clipShape(RoundedRectangle(cornerRadius: 4))
                }.buttonStyle(.plain)

                Text(String(format: format, value.wrappedValue))
                    .font(.system(size: 11.5, weight: .medium, design: .monospaced))
                    .foregroundStyle(palette.textPrimary)
                    .frame(width: 52, alignment: .center)

                Button {
                    let next = (value.wrappedValue + step).clamped(to: range)
                    value.wrappedValue = (next * 100).rounded() / 100
                } label: {
                    Image(systemName: "plus").font(.system(size: 10, weight: .bold))
                        .frame(width: 22, height: 22)
                        .background(palette.rowHoverBg)
                        .clipShape(RoundedRectangle(cornerRadius: 4))
                }.buttonStyle(.plain)
            }
            .foregroundStyle(palette.textSecondary)
        }
    }

    private func sliderRow(_ label: String, value: Binding<Double>, range: ClosedRange<Double>) -> some View {
        HStack(spacing: 10) {
            Text(label)
                .font(.system(size: 12))
                .foregroundStyle(palette.textPrimary)
            Spacer()
            Slider(value: value, in: range)
                .frame(width: 112)
                .controlSize(.small)
            Text("\(Int(round(value.wrappedValue * 100)))%")
                .font(.system(size: 11, design: .monospaced))
                .foregroundStyle(palette.textSecondary)
                .frame(width: 34, alignment: .trailing)
        }
    }

    private func widthRow(_ label: String, value: Binding<Double>) -> some View {
        let presets: [Double] = [0.5, 0.75, 1.0, 1.5, 2.0]
        return HStack {
            Text(label)
                .font(.system(size: 12))
                .foregroundStyle(palette.textPrimary)
            Spacer()
            HStack(spacing: 4) {
                ForEach(presets, id: \.self) { w in
                    let sel = abs(value.wrappedValue - w) < 0.08
                    Button {
                        value.wrappedValue = w
                    } label: {
                        Text(w == 0.75 ? "0.75" : (abs(w - w.rounded()) < 0.01 ? "\(Int(w))" : String(format: "%.1f", w)))
                            .font(.system(size: 10.5, weight: sel ? .semibold : .regular, design: .monospaced))
                            .foregroundStyle(sel ? palette.solidActiveFg : palette.textSecondary)
                            .padding(.horizontal, 6)
                            .padding(.vertical, 3)
                            .background(sel ? palette.solidActiveBg : palette.rowHoverBg)
                            .clipShape(RoundedRectangle(cornerRadius: 4))
                    }
                    .buttonStyle(.plain)
                }
            }
        }
    }

    private func colorRow(_ label: String, hex: Binding<UInt32>) -> some View {
        HStack {
            Text(label)
                .font(.system(size: 12))
                .foregroundStyle(palette.textPrimary)
            Spacer()
            TradingViewHexColorButton(hex: hex, palette: palette)
        }
    }

    private func resetCurrentTarget() {
        switch target {
        case .cloudV19:
            store.indicatorSettings.cloudV19 = .default
            store.activeTab.overlayConfig.showCloud = true
            store.activeTab.overlayConfig.showV19Plans = true
            store.activeTab.overlayConfig.showV19Markers = true
            store.activeTab.overlayConfig.showV19KeyCandles = false
            store.activeTab.overlayConfig.useV19CandlePalette = true
            store.activeTab.overlayConfig.showMondayFib = true
            store.activeTab.overlayConfig.showTrendline = true
        case .monthFib:
            store.indicatorSettings.monthFib = .default
            store.activeTab.overlayConfig.showMonthFib = true
        case .dualMA:
            store.indicatorSettings.dualMA = .default
        case .orderSignalV3:
            store.indicatorSettings.orderSignalV3 = .default
        }
    }

    // MARK: - Order Signal V3.0 Tabs

    private var orderSignalV3Inputs: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("多周期复合信号参数 (1:1 正式版)")
            HStack {
                Text("超短对向信号过滤周期")
                    .font(.system(size: 12))
                    .foregroundStyle(palette.textPrimary)
                Spacer()
                Picker("", selection: s.indicatorSettings.orderSignalV3.ultraShortFilterHours) {
                    Text("12小时").tag(12)
                    Text("24小时").tag(24)
                }
                .pickerStyle(.segmented)
                .labelsHidden()
                .frame(width: 140)
            }
            doubleRow("聚合 VWAP 标准差倍数", value: s.indicatorSettings.orderSignalV3.vwapMult, range: 0.1...4.0, step: 0.05, format: "%.2f")
            Text("原生内置 13 组子信号 + Box-v6 + SMA MACD + Steven PA (9+1) + DT 系统 + 18 线日/周/月 VWAP 聚合，自动按需同步 5m/10m/15m/60m 跨周期过滤。")
                .font(.system(size: 11))
                .foregroundStyle(palette.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private var orderSignalV3Styles: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("图元显示开关")
            toggleRow("显示 M12 支撑 / 阻力虚线 (Pivot 20)", isOn: s.indicatorSettings.orderSignalV3.showSRLines)
            toggleRow("显示右侧 Osc 动能百分比标签", isOn: s.indicatorSettings.orderSignalV3.showOscBadge)
        }
    }

    private func cancelAndClose() {
        store.indicatorSettings = originalSnapshot
        store.activeTab.overlayConfig = originalOverlayConfig
        store.activeTab.recomputeIndicators(settings: originalSnapshot)
        store.editingIndicatorTarget = nil
    }

    private func confirmAndClose() {
        store.editingIndicatorTarget = nil
    }
}

private extension Comparable {
    func clamped(to limits: ClosedRange<Self>) -> Self {
        min(max(self, limits.lowerBound), limits.upperBound)
    }
}

import SwiftUI

/// 1:1 TradingView Indicator Settings Modal (Inputs / Style tabs, live preview, Reset Defaults, translucent glass card).
struct IndicatorSettingsModal: View {
    @AppStorage(RangeExtensionInk.storageKey) private var unified1618 = true
    var store: WorkspaceStore
    let target: IndicatorSettingsTarget
    let palette: TerminalPalette

    enum Tab: String, CaseIterable {
        case inputs = "输入"
        case style = "样式"
    }

    @State private var activeTab: Tab = .inputs
    private var editingResearchModels: Bool {
        let cfg = store.activeTab.overlayConfig
        return cfg.showPlaybookModelsV6 && target == cfg.v6SettingsTarget
    }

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
                    Text(editingResearchModels ? (target == .playbookV4 ? "SPIKE V6.0 · 与 V4.2 共用结构模型设置" : "SPIKE V6.0 · 与 V3.0 共用日历模型设置") : target.title)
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
                        case .playbookV3, .playbookV4:
                            if activeTab == .inputs {
                                if target == .playbookV4 { structureInputs }
                                playbookInputs
                            } else {
                                playbookStyles
                                if target == .playbookV4 { structureStyles }
                            }
                        case .playbookV7:
                            if activeTab == .inputs { playbookV7Inputs } else { playbookV7Styles }
                        case .dualMA:
                            if activeTab == .inputs { dualMAInputs } else { dualMAStyles }
                        case .momentumV1:
                            if activeTab == .inputs { momentumV1Inputs } else { momentumV1Styles }
                        case .spikeBurstV1:
                            if activeTab == .inputs { spikeBurstV1Inputs } else { spikeBurstV1Styles }
                        case .spikeBurstV9:
                            if activeTab == .inputs { spikeBurstV9Inputs } else { spikeBurstV9Styles }
                        case .spikeBurstV131:
                            if activeTab == .inputs { spikeBurstV131Inputs } else { spikeBurstV131Styles }
                        case .fanshenV1:
                            if activeTab == .inputs { fanshenV1Inputs } else { fanshenV1Styles }
                        case .stochastic:
                            if activeTab == .inputs { stochasticInputs } else { stochasticStyles }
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
            toggleRow("显示周一 1.618 线", isOn: Binding(get: { tab.overlayConfig.showMondayFib }, set: { tab.overlayConfig.showMondayFib = $0 }))
            toggleRow("显示周一高低点线", isOn: s.indicatorSettings.cloudV19.showMondayBounds)
                .disabled(!tab.overlayConfig.showMondayFib)
                .opacity(tab.overlayConfig.showMondayFib ? 1 : 0.45)
            widthRow("周一 1.618 线宽", value: s.indicatorSettings.cloudV19.mondayLineWidth)
            toggleRow("显示区间外 Stoch 勾叉 (✓ / ×)", isOn: Binding(get: { tab.overlayConfig.showV19Markers }, set: { tab.overlayConfig.showV19Markers = $0 }))
            HStack {
                Text("勾叉触发区间外")
                    .font(.system(size: 12))
                    .foregroundStyle(palette.textPrimary)
                Spacer()
                Picker("", selection: s.indicatorSettings.cloudV19.markerBoundary) {
                    ForEach(V19MarkerBoundary.allCases) { mode in
                        Text(mode.label).tag(mode)
                    }
                }
                .pickerStyle(.segmented)
                .labelsHidden()
                .frame(width: 154)
            }
            .disabled(!tab.overlayConfig.showV19Markers)
            .opacity(tab.overlayConfig.showV19Markers ? 1 : 0.45)
            if store.candleStyle.pinOceanCandles {
                Text("已固定深海冰蓝 K 线。可在「外观与密度」中取消固定。")
                    .font(.caption).foregroundStyle(palette.textSecondary)
            } else {
                toggleRow("V1.9 灰绿 K 线配色", isOn: Binding(get: { tab.overlayConfig.useV19CandlePalette }, set: { tab.overlayConfig.useV19CandlePalette = $0 }))
                colorRow("周一 K 线颜色", hex: s.indicatorSettings.cloudV19.mondayCandleHex)
                colorRow("普通 K 线颜色", hex: s.indicatorSettings.cloudV19.ordinaryCandleHex)
            }
            toggleRow("信号关键 K 蓝色高亮", isOn: Binding(get: { tab.overlayConfig.showV19KeyCandles }, set: { tab.overlayConfig.showV19KeyCandles = $0 }))
        }
    }

    // MARK: - Structure range (Stitch HTML 459e9ee71b5a44b0895090db64847f81)

    private var structureInputs: some View {
        let s = Bindable(store)
        let tab = store.activeTab
        let pinned = tab.pinnedStructureID != nil
        let mode = store.indicatorSettings.structureRange.confirmationMode
        let condition = mode == .singleSide ? "上沿或下沿任一侧复测并收回" : "上下沿交替复测且都收回"
        return VStack(alignment: .leading, spacing: 11) {
            if !editingResearchModels {
                toggleRow("显示 V4.2 结构模型 · 主图 \(tab.effectivePeriod.label)", isOn: Binding(
                    get: { tab.overlayConfig.showPlaybookModelsV4 },
                    set: { tab.overlayConfig.showPlaybookModelsV4 = $0; tab.recomputeIndicators() }
                ))
            }
            toggleRow("小周期固定用 1H 区间", isOn: s.indicatorSettings.structureRange.fixedH1OnLowerPeriods)
            Text("开启后，1H 以下共用小时区间和 1.618，MSB 与回踩按主图周期判断。关闭后区间跟随主图。")
                .font(.system(size: 11)).foregroundStyle(palette.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
            sectionTitle("区间确认方式 · \(tab.structurePeriod.label)")
            Picker("区间确认方式", selection: s.indicatorSettings.structureRange.confirmationMode) {
                ForEach(StructureConfirmationMode.allCases, id: \.self) { option in
                    Text("\(option.label)收回").tag(option)
                }
            }
            .labelsHidden()
            .pickerStyle(.segmented)
            Text("\(condition)后启用 M1–M4。复测拐点由左右各 2 根 K 线确认。连续两根 \(tab.structurePeriod.label) K 线收在同一侧区间外，区间失效。")
                .font(.system(size: 11)).foregroundStyle(palette.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
            sectionTitle("反向波段取点")
            Picker("取点", selection: s.indicatorSettings.structureRange.useLastTest) {
                Text("同一影线区最后一次测试").tag(true)
                Text("最高或最低影线").tag(false)
            }
            .labelsHidden()
            .pickerStyle(.segmented)
            if tab.overlayConfig.usesStructureChart {
                sectionTitle(pinned ? "已固定 · 北京时间" : "最新确认 · 北京时间")
                if let box = tab.displayedStructureRanges.last {
                    Grid(alignment: .leading, horizontalSpacing: 16, verticalSpacing: 6) {
                        GridRow {
                            Text("高点")
                            Text(PriceFormatter.format(box.high))
                            Text(PriceFormatter.shanghaiShort(epochSeconds: box.highTime))
                        }
                        GridRow {
                            Text("低点")
                            Text(PriceFormatter.format(box.low))
                            Text(PriceFormatter.shanghaiShort(epochSeconds: box.lowTime))
                        }
                        if let highTest = box.highRetestTime {
                            GridRow {
                                Text("上沿复测")
                                Text(PriceFormatter.shanghaiFull(epochSeconds: highTest)).gridCellColumns(2)
                            }
                        }
                        if let lowTest = box.lowRetestTime {
                            GridRow {
                                Text("下沿复测")
                                Text(PriceFormatter.shanghaiFull(epochSeconds: lowTest)).gridCellColumns(2)
                            }
                        }
                        GridRow {
                            Text("确认")
                            Text(PriceFormatter.shanghaiFull(epochSeconds: box.readyTime)).gridCellColumns(2)
                        }
                        if let expiry = box.invalidatedAt {
                            GridRow {
                                Text("失效")
                                Text(PriceFormatter.shanghaiFull(epochSeconds: expiry)).gridCellColumns(2)
                            }
                        }
                    }
                    .font(.system(size: 12)).monospacedDigit().foregroundStyle(palette.textPrimary)
                } else {
                    Text(pinned ? "固定区间尚未确认或未载入，请检查回放时间与历史数据。" : "暂无有效区间，等待\(condition)。")
                        .font(.system(size: 12)).foregroundStyle(palette.textSecondary)
                }
                if pinned || !tab.structureRanges.isEmpty {
                    Button(pinned ? "恢复自动切换" : "固定最新区间") {
                        tab.pinnedStructureID = pinned ? nil : tab.structureRanges.last?.id
                    }
                }
                Text("实心点是原始高低点，空心圈标记复测，短竖线标记确认。两种模式分别记住固定区间。跌破失效后，延续下探并扫过下 1.618 时单独跟踪 M1-C。")
                    .font(.system(size: 11)).foregroundStyle(palette.textMuted)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private var structureStyles: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("区间与延伸线")
            toggleRow("区间线与 1.618 跟随 V3 样式", isOn: s.indicatorSettings.structureRange.followV3Style)
            if !store.indicatorSettings.structureRange.followV3Style {
                colorRow("高低点颜色", hex: s.indicatorSettings.structureRange.boundaryHex)
                widthRow("区间与 1.618 线宽", value: s.indicatorSettings.structureRange.lineWidth)
            }
            toggleRow("展示中线", isOn: s.indicatorSettings.structureRange.showMidpoint)
            toggleRow("显示上下 1.618", isOn: s.indicatorSettings.structureRange.showExtensions)
            toggleRow("显示右轴价格", isOn: s.indicatorSettings.structureRange.showLabels)
            toggleRow("自动切换时淡显历史区间", isOn: s.indicatorSettings.structureRange.showHistory)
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
            toggleRow("统一 1.618 配色", isOn: $unified1618)
            if !unified1618 {
                colorRow("上 1.618 颜色", hex: s.indicatorSettings.monthFib.upper1618Hex)
                colorRow("下 1.618 颜色", hex: s.indicatorSettings.monthFib.lower1618Hex)
            }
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
        case .playbookV3:
            store.indicatorSettings.playbookV3 = .default
            if !editingResearchModels { store.activeTab.overlayConfig.isPlaybookV3Active = true }
        case .playbookV4:
            store.indicatorSettings.playbookV4 = .default
            if !editingResearchModels { store.activeTab.overlayConfig.showPlaybookModelsV4 = true }
            store.indicatorSettings.structureRange = .default
            store.activeTab.pinnedStructureID = nil
        case .playbookV7:
            store.indicatorSettings.playbookV7 = .default
            store.activeTab.overlayConfig.showPlaybookModelsV7 = true
        case .dualMA:
            store.indicatorSettings.dualMA = .default
        case .momentumV1:
            store.indicatorSettings.momentumV1 = .default
        case .spikeBurstV1:
            store.indicatorSettings.spikeBurstV1 = .default
        case .spikeBurstV9:
            store.indicatorSettings.spikeBurstV9 = .default
        case .spikeBurstV131:
            store.indicatorSettings.spikeBurstV131 = .default
        case .fanshenV1:
            store.indicatorSettings.fanshenV1 = .default
        case .stochastic:
            store.indicatorSettings.stochastic = .default
        }
    }

    // MARK: - 动能指标 1.0 Tabs

    private var momentumV1Inputs: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("移动平均线设置")
            HStack {
                Text("MA 类型")
                    .font(.system(size: 12))
                    .foregroundStyle(palette.textPrimary)
                Spacer()
                Picker("", selection: s.indicatorSettings.momentumV1.maType) {
                    ForEach(MomentumMAType.allCases) { t in Text(t.label).tag(t) }
                }
                .labelsHidden()
                .frame(width: 150)
            }
            intRow("MA 长度 (默认 50)", value: s.indicatorSettings.momentumV1.maLength, range: 2...500)

            sectionTitle("动能异常标签规则")
            toggleRow("开启动能异常标注 (动能↑ / 动能↓)", isOn: s.indicatorSettings.momentumV1.useOscAlert)
            intRow("检测窗口（根K）", value: s.indicatorSettings.momentumV1.alertOscBars, range: 1...30)
            intRow("触发阈值次数（根K）", value: s.indicatorSettings.momentumV1.alertOscCount, range: 1...20)
            doubleRow("动能阈值 (%)", value: s.indicatorSettings.momentumV1.alertOscThreshold, range: 50...100, step: 5, format: "%.0f%%")
            intRow("最小间隔 K 线数", value: s.indicatorSettings.momentumV1.oscAlertMinBars, range: 1...30)
        }
    }

    private var momentumV1Styles: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("颜色与显示元素")
            colorRow("正向动能颜色 (+100%)", hex: s.indicatorSettings.momentumV1.colUpHex)
            colorRow("负向动能颜色 (-100%)", hex: s.indicatorSettings.momentumV1.colDnHex)
            toggleRow("绘制移动平均线 (MA)", isOn: s.indicatorSettings.momentumV1.showMA)
            toggleRow("K 线按动能红蓝渐变着色", isOn: s.indicatorSettings.momentumV1.colorCandles)
            toggleRow("绘制极值拐头菱形", isOn: s.indicatorSettings.momentumV1.showDiamonds)
            toggleRow("绘制水平支撑 / 阻力线", isOn: s.indicatorSettings.momentumV1.showLevels)
            toggleRow("显示最新 Osc 百分比标签", isOn: s.indicatorSettings.momentumV1.showOscLabel)
            toggleRow("显示右侧 21 格动能量表", isOn: s.indicatorSettings.momentumV1.showGaugeTable)
        }
    }

    // MARK: - SPIKE 强劲爆发 V1 Tabs

    private var spikeBurstV1Inputs: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("01 · 蓄势资格")
            intRow("IMACD 长度", value: s.indicatorSettings.spikeBurstV1.maLen, range: 2...200)
            intRow("信号线长度", value: s.indicatorSettings.spikeBurstV1.sigLen, range: 1...100)
            intRow("连续近零根数", value: s.indicatorSettings.spikeBurstV1.minQuiet, range: 2...100)
            doubleRow("近零带 / 前根 ATR", value: s.indicatorSettings.spikeBurstV1.nearAtr, range: 0.01...1.0, step: 0.01, format: "%.2f")
            intRow("释放前密集窗口", value: s.indicatorSettings.spikeBurstV1.denseLen, range: 2...100)
            doubleRow("平均六均线宽度 / ATR 上限", value: s.indicatorSettings.spikeBurstV1.denseWidth, range: 0.5...10.0, step: 0.1, format: "%.1f")
            intRow("至少交织次数", value: s.indicatorSettings.spikeBurstV1.denseCrosses, range: 0...50)
            intRow("爆发窗口（含释放根）", value: s.indicatorSettings.spikeBurstV1.opportunity, range: 1...30)

            sectionTitle("02 · 强劲爆发门控")
            HStack {
                Text("方向").font(.system(size: 12)).foregroundStyle(palette.textPrimary)
                Spacer()
                Picker("", selection: s.indicatorSettings.spikeBurstV1.direction) {
                    ForEach(BurstDirectionMode.allCases) { d in Text(d.label).tag(d) }
                }
                .pickerStyle(.segmented).labelsHidden().frame(width: 170)
            }
            doubleRow("最低量比 (RV)", value: s.indicatorSettings.spikeBurstV1.minVolume, range: 1.0...20.0, step: 0.25, format: "%.2f×")
            doubleRow("最低 TR / 前根 ATR", value: s.indicatorSettings.spikeBurstV1.minExpansion, range: 1.0...15.0, step: 0.25, format: "%.2f×")
            doubleRow("最低实体占比", value: s.indicatorSettings.spikeBurstV1.minBody, range: 0.1...1.0, step: 0.05, format: "%.2f")
            doubleRow("最低方向侧收盘位置", value: s.indicatorSettings.spikeBurstV1.minEnd, range: 0.5...1.0, step: 0.05, format: "%.2f")

            sectionTitle("03 · 宽止损与趋势保护")
            intRow("初始结构回看根数", value: s.indicatorSettings.spikeBurstV1.stopLen, range: 1...50)
            doubleRow("最小初始距离 (ATR)", value: s.indicatorSettings.spikeBurstV1.riskFloor, range: 0.25...10.0, step: 0.25, format: "%.2f")
            doubleRow("启动跟踪浮盈 (R)", value: s.indicatorSettings.spikeBurstV1.armR, range: 0.0...10.0, step: 0.25, format: "%.2fR")
            doubleRow("趋势保护距离 (ATR)", value: s.indicatorSettings.spikeBurstV1.trailAtr, range: 0.5...12.0, step: 0.25, format: "%.2f")
        }
    }

    private var spikeBurstV1Styles: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("04 · 显示元素")
            toggleRow("显示六条均线 (20 / 60 / 120)", isOn: s.indicatorSettings.spikeBurstV1.showMas)
            toggleRow("显示淡色蓄势区", isOn: s.indicatorSettings.spikeBurstV1.showZone)
            toggleRow("显示风险区与保护线", isOn: s.indicatorSettings.spikeBurstV1.showRisk)
            toggleRow("显示副图紧凑状态面板", isOn: s.indicatorSettings.spikeBurstV1.showPanel)
            toggleRow("标记已达到 3R / 5R / 10R", isOn: s.indicatorSettings.spikeBurstV1.showMilestones)
            toggleRow("爆发关键 K 线着色", isOn: s.indicatorSettings.spikeBurstV1.colorSignalBars)
            intRow("保留蓄势区组数", value: s.indicatorSettings.spikeBurstV1.keepZones, range: 1...30)
        }
    }

    // MARK: - SPIKE V9 Tabs

    private var spikeBurstV9Inputs: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("02 · BB 压缩通道与过滤")
            toggleRow("仅保留近期持续压缩后的信号", isOn: s.indicatorSettings.spikeBurstV9.useBbFilter)
            intRow("BB SMA 长度", value: s.indicatorSettings.spikeBurstV9.bbLength, range: 20...400, step: 10)
            doubleRow("BB 标准差倍数", value: s.indicatorSettings.spikeBurstV9.bbMult, range: 0.5...5.0, step: 0.1, format: "%.1f")

            sectionTitle("03 · V8 噪音与 V9 硬过滤")
            toggleRow("过滤离六线超过 3ATR 的迟到信号", isOn: s.indicatorSettings.spikeBurstV9.useOverheatFilter)
            Text("V9 固定排除底层 USDC、量比 RV>50 及 UTC 周日收盘信号。")
                .font(.system(size: 11)).foregroundStyle(palette.textMuted)

            sectionTitle("05 · 趋势盈亏框")
            toggleRow("显示盈亏双框 (3R 观察位)", isOn: s.indicatorSettings.spikeBurstV9.rrShow)
            intRow("保留盈亏框组数", value: s.indicatorSettings.spikeBurstV9.rrKeep, range: 1...60)
            intRow("当前框向右展示根数", value: s.indicatorSettings.spikeBurstV9.rrAhead, range: 2...60)
        }
    }

    private var spikeBurstV9Styles: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("01 · 显示开关与颜色")
            toggleRow("显示六条均线", isOn: s.indicatorSettings.spikeBurstV9.showMas)
            toggleRow("显示确认收盘价格标签", isOn: s.indicatorSettings.spikeBurstV9.showLabels)
            toggleRow("显示风险区与保护线", isOn: s.indicatorSettings.spikeBurstV9.showRisk)
            toggleRow("显示 R 参考与里程碑 (1R-10R)", isOn: s.indicatorSettings.spikeBurstV9.showMilestones)
            toggleRow("显示退出文字标签", isOn: s.indicatorSettings.spikeBurstV9.showExitLabels)
            toggleRow("显示副图状态面板", isOn: s.indicatorSettings.spikeBurstV9.showPanel)
            toggleRow("确认关键 K 线着色", isOn: s.indicatorSettings.spikeBurstV9.colorSignalBars)
            colorRow("信号 K 线颜色", hex: s.indicatorSettings.spikeBurstV9.signalColorHex)
            Divider()
            toggleRow("显示 BB 压缩通道", isOn: s.indicatorSettings.spikeBurstV9.showBb)
            toggleRow("BB 仅显示压缩段", isOn: s.indicatorSettings.spikeBurstV9.bbOnlyCompressed)
            toggleRow("BB 显示中线", isOn: s.indicatorSettings.spikeBurstV9.bbShowBasis)
            colorRow("BB 通道颜色", hex: s.indicatorSettings.spikeBurstV9.bbChannelHex)
            colorRow("BB 压缩阴影颜色", hex: s.indicatorSettings.spikeBurstV9.bbCompressionHex)
        }
    }

    // MARK: - SPIKE V13.1 Tabs

    private var spikeBurstV131Inputs: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("00 · V13.1 回踩再突破模式")
            HStack {
                Text("信号模式").font(.system(size: 12)).foregroundStyle(palette.textPrimary)
                Spacer()
                Picker("", selection: s.indicatorSettings.spikeBurstV131.mode) {
                    ForEach(V131SignalMode.allCases) { m in Text(m.label).tag(m) }
                }
                .pickerStyle(.segmented).labelsHidden().frame(width: 170)
            }
            HStack {
                Text("回踩候选来源").font(.system(size: 12)).foregroundStyle(palette.textPrimary)
                Spacer()
                Picker("", selection: s.indicatorSettings.spikeBurstV131.armSource) {
                    ForEach(V131ArmSource.allCases) { a in Text(a.label).tag(a) }
                }
                .pickerStyle(.segmented).labelsHidden().frame(width: 170)
            }
            toggleRow("叠加原始候选标记", isOn: s.indicatorSettings.spikeBurstV131.showBaseMarks)
            toggleRow("显示待确认价位与首段极值", isOn: s.indicatorSettings.spikeBurstV131.showLevels)
            toggleRow("显示回踩风险参考双框", isOn: s.indicatorSettings.spikeBurstV131.showRetestRisk)

            sectionTitle("02/03 · BB / V8 / 上级均线过滤")
            toggleRow("仅保留近期持续压缩后的信号 (BB)", isOn: s.indicatorSettings.spikeBurstV131.useBbFilter)
            toggleRow("过滤离六线超过 3ATR 的迟到信号", isOn: s.indicatorSettings.spikeBurstV131.useOverheatFilter)
            toggleRow("15m 启用 1h SMA60 方向过滤", isOn: s.indicatorSettings.spikeBurstV131.useH1Sma60)
            toggleRow("5m 启用 15m EMA120 方向过滤", isOn: s.indicatorSettings.spikeBurstV131.useM15Ema120)

            sectionTitle("04 · 自动下降线 / V11 上级 / V12 局部回踩")
            toggleRow("启用自动下降线与联合提示", isOn: s.indicatorSettings.spikeBurstV131.v10Enabled)
            toggleRow("识别主高点＋局部回踩线 (V12)", isOn: s.indicatorSettings.spikeBurstV131.localEnabled)
            HStack {
                Text("突破来源").font(.system(size: 12)).foregroundStyle(palette.textPrimary)
                Spacer()
                Picker("", selection: s.indicatorSettings.spikeBurstV131.sourceMode) {
                    ForEach(V131SourceMode.allCases) { m in Text(m.label).tag(m) }
                }
                .labelsHidden().frame(width: 150)
            }
            toggleRow("自动匹配上级周期 (15m→1h, 1h→4h)", isOn: s.indicatorSettings.spikeBurstV131.autoHtf)
            if !store.indicatorSettings.spikeBurstV131.autoHtf {
                HStack {
                    Text("手动上级周期").font(.system(size: 12)).foregroundStyle(palette.textPrimary)
                    Spacer()
                    Picker("", selection: s.indicatorSettings.spikeBurstV131.manualHtfPeriod) {
                        ForEach([CandlePeriod.m5, .m15, .h1, .h4, .d1]) { p in Text(p.label).tag(p) }
                    }
                    .labelsHidden().frame(width: 110)
                }
            }
            HStack {
                Text("联合配对规则").font(.system(size: 12)).foregroundStyle(palette.textPrimary)
                Spacer()
                Picker("", selection: s.indicatorSettings.spikeBurstV131.pairRule) {
                    ForEach(V131PairRule.allCases) { r in Text(r.label).tag(r) }
                }
                .pickerStyle(.segmented).labelsHidden().frame(width: 170)
            }
            toggleRow("先突破站稳后出现 V9 也算联合", isOn: s.indicatorSettings.spikeBurstV131.holdPair)
            toggleRow("V12.8 两次加仓候选与结构保护 (原版模式)", isOn: s.indicatorSettings.spikeBurstV131.v128Enabled)
            intRow("突破连续收盘确认根数", value: s.indicatorSettings.spikeBurstV131.breakConfirmBars, range: 1...5)
            doubleRow("突破缓冲 (ATR)", value: s.indicatorSettings.spikeBurstV131.breakBufferAtr, range: 0...1.5, step: 0.05, format: "%.2f")
        }
    }

    private var spikeBurstV131Styles: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("V12.6 显示与 K 线着色")
            toggleRow("极简模式（仅六均线＋趋势线主线）", isOn: s.indicatorSettings.spikeBurstV131.minimalMode)
            toggleRow("仅显示突破+spike 联合信号", isOn: s.indicatorSettings.spikeBurstV131.onlyJoint)
            toggleRow("趋势线自动适配背景（浅黑深白）", isOn: s.indicatorSettings.spikeBurstV131.autoContrast)
            toggleRow("突破站稳 K 线着色", isOn: s.indicatorSettings.spikeBurstV131.paintBreak)
            intRow("突破着色根数", value: s.indicatorSettings.spikeBurstV131.breakBars, range: 1...20)
            toggleRow("Pin Bar 独立着色", isOn: s.indicatorSettings.spikeBurstV131.paintPin)
            toggleRow("Pin Bar 优先于突破着色", isOn: s.indicatorSettings.spikeBurstV131.pinPriority)
            colorRow("Pin Bar 长下影", hex: s.indicatorSettings.spikeBurstV131.lowerPinHex)
            colorRow("Pin Bar 长上影", hex: s.indicatorSettings.spikeBurstV131.upperPinHex)

            sectionTitle("图元可见性")
            toggleRow("显示六条均线", isOn: s.indicatorSettings.spikeBurstV131.showMas)
            toggleRow("显示 BB 压缩段", isOn: s.indicatorSettings.spikeBurstV131.showBb)
            toggleRow("显示 1h SMA60 方向线 (15m)", isOn: s.indicatorSettings.spikeBurstV131.showH1Sma60)
            toggleRow("显示 15m EMA120 方向线 (5m)", isOn: s.indicatorSettings.spikeBurstV131.showM15Ema120)
            toggleRow("显示当前候选下降线", isOn: s.indicatorSettings.spikeBurstV131.showActiveLine)
            toggleRow("显示上级周期候选线", isOn: s.indicatorSettings.spikeBurstV131.showHtfLine)
            toggleRow("显示 A / B / C (C·RT) 标注", isOn: s.indicatorSettings.spikeBurstV131.showABC)
            toggleRow("整理同区域重复线 (V12.2)", isOn: s.indicatorSettings.spikeBurstV131.localTidy)
            toggleRow("合并同 B 点附近 bk 提示", isOn: s.indicatorSettings.spikeBurstV131.compactBreaks)
            toggleRow("显示副图状态面板", isOn: s.indicatorSettings.spikeBurstV131.showPanel)
            toggleRow("诊断：显示全部有效候选线", isOn: s.indicatorSettings.spikeBurstV131.showAllDiagLines)
        }
    }

    // MARK: - 翻身版本 V1-2025-07-06 Tabs

    private var fanshenV1Inputs: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("Stochastic 参数 (默认 5 / 3 / 3)")
            intRow("%K 长度", value: s.indicatorSettings.fanshenV1.periodK, range: 1...100)
            intRow("%K 平滑", value: s.indicatorSettings.fanshenV1.smoothK, range: 1...50)
            intRow("%D 平滑", value: s.indicatorSettings.fanshenV1.periodD, range: 1...50)

            sectionTitle("Williams Vix Fix 参数")
            intRow("LookBack Period (pd)", value: s.indicatorSettings.fanshenV1.pd, range: 2...100)
            intRow("Bollinger Band Length (bbl)", value: s.indicatorSettings.fanshenV1.bbl, range: 2...100)
            doubleRow("StdDev 倍数 (mult)", value: s.indicatorSettings.fanshenV1.mult, range: 1.0...5.0, step: 0.1, format: "%.1f")
            intRow("Percentile LookBack (lb)", value: s.indicatorSettings.fanshenV1.lb, range: 5...200)
            doubleRow("Highest Percentile (ph)", value: s.indicatorSettings.fanshenV1.ph, range: 0.5...1.0, step: 0.01, format: "%.2f")
            doubleRow("Lowest Percentile (pl)", value: s.indicatorSettings.fanshenV1.pl, range: 1.0...1.2, step: 0.01, format: "%.2f")
        }
    }

    private var fanshenV1Styles: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("颜色与显示选项")
            colorRow("%K 线颜色", hex: s.indicatorSettings.fanshenV1.kColorHex)
            colorRow("%D 线颜色", hex: s.indicatorSettings.fanshenV1.dColorHex)
            colorRow("WVF 高亮绿柱颜色", hex: s.indicatorSettings.fanshenV1.wvfLimeHex)
            colorRow("WVF 普通灰柱颜色", hex: s.indicatorSettings.fanshenV1.wvfGrayHex)
            toggleRow("显示百分位区间橙线 (hp)", isOn: s.indicatorSettings.fanshenV1.showHighRange)
            toggleRow("显示标准差上轨青线 (sd)", isOn: s.indicatorSettings.fanshenV1.showStdDevLine)
            toggleRow("同步在主图 K 线叠加 ✓ / × (可选)", isOn: s.indicatorSettings.fanshenV1.showMainOverlayChecks)
        }
    }

    // MARK: - 随机指数 (Stochastic) Tabs

    private var stochasticInputs: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("Stochastic 参数 (TradingView 默认 14 / 1 / 3)")
            intRow("%K 长度", value: s.indicatorSettings.stochastic.periodK, range: 1...200)
            intRow("%K 平滑", value: s.indicatorSettings.stochastic.smoothK, range: 1...100)
            intRow("%D 平滑", value: s.indicatorSettings.stochastic.periodD, range: 1...100)
            doubleRow("超买上轨 (默认 80)", value: s.indicatorSettings.stochastic.upperBand, range: 50...99, step: 1, format: "%.0f")
            doubleRow("超卖下轨 (默认 20)", value: s.indicatorSettings.stochastic.lowerBand, range: 1...50, step: 1, format: "%.0f")
        }
    }

    private var stochasticStyles: some View {
        let s = Bindable(store)
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("曲线与背景样式")
            colorRow("%K 线颜色", hex: s.indicatorSettings.stochastic.kColorHex)
            colorRow("%D 线颜色", hex: s.indicatorSettings.stochastic.dColorHex)
            colorRow("超买超卖带填充色", hex: s.indicatorSettings.stochastic.bandFillHex)
            widthRow("线条粗细", value: s.indicatorSettings.stochastic.lineWidth)
        }
    }

    // MARK: - Shared chart model controls

    private var playbookBinding: Binding<PlaybookV3Settings> {
        let s = Bindable(store)
        return target == .playbookV4 ? s.indicatorSettings.playbookV4 : s.indicatorSettings.playbookV3
    }

    private var playbookInputs: some View {
        let models = playbookBinding
        let curMinScore = models.wrappedValue.minDisplayScore
        return VStack(alignment: .leading, spacing: 11) {
            HStack {
                sectionTitle("模型开关")
                Spacer()
                Button("全选") {
                    var next = models.wrappedValue
                    next.enableAllModels()
                    models.wrappedValue = next
                }
                .buttonStyle(.plain)
                .font(.system(size: 11, weight: .medium))
                .foregroundStyle(palette.accent)
                Text("·").foregroundStyle(palette.textMuted)
                Button("仅 M1") {
                    var next = models.wrappedValue
                    next.enableOnlyM1()
                    models.wrappedValue = next
                }
                .buttonStyle(.plain)
                .font(.system(size: 11, weight: .medium))
                .foregroundStyle(palette.accent)
            }

            toggleRow("M1-A 多头中继扫低", isOn: models.showM1A)
            toggleRow("M1-B 空头中继扫高", isOn: models.showM1B)
            toggleRow("M1-C 底部反转扫低", isOn: models.showM1C)
            toggleRow("M1-D 顶部反转扫高", isOn: models.showM1D)
            toggleRow("M2-A 破线回踩多", isOn: models.showM2A)
            toggleRow("M2-D 假破陷阱空", isOn: models.showM2D)
            toggleRow("M3-A 绿云突破多", isOn: models.showM3A)
            toggleRow("M3-B 红云跌破空", isOn: models.showM3B)
            toggleRow("M4-A 清算二探多", isOn: models.showM4A)
            toggleRow("M4-B 抢跑龙头多", isOn: models.showM4B)

            sectionTitle("评分过滤")
            intRow("最低显示评分", value: models.minDisplayScore, range: 0...95, step: 5)
            HStack(spacing: 6) {
                ForEach([(0, "全部"), (60, "≥60 (B)"), (70, "≥70 (A)"), (85, "≥85 (S)")], id: \.0) { val, lbl in
                    let active = (curMinScore == val)
                    Button {
                        models.wrappedValue.minDisplayScore = val
                    } label: {
                        Text(lbl)
                            .font(.system(size: 10.5, weight: active ? .semibold : .medium))
                            .foregroundStyle(active ? palette.solidActiveFg : palette.textSecondary)
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 4.5)
                            .background(active ? palette.solidActiveBg : palette.rowHoverBg)
                            .clipShape(RoundedRectangle(cornerRadius: 4.5))
                    }
                    .buttonStyle(.plain)
                }
            }

            sectionTitle("参数")
            doubleRow("深踩比例", value: models.deepRetestRatio, range: 0.10...0.65, step: 0.05, format: "%.2f")
            intRow("回踩窗口 (小时)", value: models.retestWindowHours, range: 4...72, step: 2)
        }
    }

    private var playbookStyles: some View {
        let models = playbookBinding
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("画布显示")
            toggleRow("显示扫前 FVG 失衡区", isOn: models.showPreSweepFVG)
            toggleRow("显示 30% 深踩线", isOn: models.showDeepRetestLine)
            toggleRow("雷达显示因子标签", isOn: models.showFactorBadges)
            toggleRow("雷达显示回踩倒计时", isOn: models.showRetestCountdown)
            toggleRow("显示历史未触发区", isOn: models.showHistoryExpiredZones)
        }
    }

    // MARK: - SPIKE V7.0 All-in-One Settings

    private var playbookV7Inputs: some View {
        let s = Bindable(store)
        let v7 = s.indicatorSettings.playbookV7
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("区间引擎 · 尺度与确认")
            Picker("区间识别算法", selection: v7.rangeAlgorithm) {
                ForEach(PlaybookV7RangeAlgorithm.allCases, id: \.self) { algo in
                    Text(algo.label).tag(algo)
                }
            }
            .labelsHidden()
            .pickerStyle(.segmented)
            toggleRow("小周期固定用 1H 区间（关闭则按当前周期如 5m/15m 画区间）", isOn: v7.fixedH1OnLowerPeriods)
            toggleRow("保留确认当根首波扫损（防漏顶部/底部第一浪）", isOn: v7.preserveConfirmationSweep)
            toggleRow("主区间失效后开启对称 ±1.618 恢复跟踪", isOn: v7.enableSymmetricRecovery)

            if store.indicatorSettings.playbookV7.rangeAlgorithm == .swingBox {
                Text("周期自适应摆点箱体：5m (4/4摆点 ≥0.60%) · 15m (3/3 ≥0.90%) · 1H (3/3 ≥1.80%)，自动过滤孤立长针与单边斜坡。")
                    .font(.system(size: 11))
                    .foregroundStyle(palette.textMuted)
                    .fixedSize(horizontal: false, vertical: true)
            } else {
                Picker("区间确认方式", selection: v7.confirmationMode) {
                    ForEach(StructureConfirmationMode.allCases, id: \.self) { option in
                        Text("\(option.label)收回").tag(option)
                    }
                }
                .labelsHidden()
                .pickerStyle(.segmented)
                toggleRow("强拒绝快确认（消除 flank=2 滞后）", isOn: v7.enableFastRejectConfirm)
                doubleRow("主区间最小高度 (×ATR)", value: v7.minMainSpanAtr, range: 1.5...6.0, step: 0.25, format: "%.2f")
                doubleRow("主区间最小涨跌幅 (%)", value: v7.minMainSpanPct, range: 0.0...5.0, step: 0.25, format: "%.2f")
                intRow("主区间最小形成 K 线数", value: v7.minMainBars, range: 3...24, step: 1)
            }

            sectionTitle("实证精选交易机会 · 默认裁剪负期望噪音")
            toggleRow("仅显示实证精选机会（TL4H-L3 · ±1.618反转 · HTF狙击）", isOn: v7.curatedEdgeOnly)
            Text("默认只显示 4H压力线首破（TL4H-L3）、±1.618 极端清算反转与 5m 大锚位狙击；隐藏负期望 M3 追破位与纯 5m 箱体盲打。")
                .font(.system(size: 11))
                .foregroundStyle(palette.textMuted)
                .fixedSize(horizontal: false, vertical: true)
            toggleRow("启用 TL4H-L3（4H压力线首破 + 1H绿云 + BTC 4H绿云）", isOn: Binding(
                get: { store.indicatorSettings.playbookV7.isEnabled(.tl4hBreak) },
                set: { store.indicatorSettings.playbookV7.setEnabled(.tl4hBreak, $0) }
            ))
            toggleRow("启用 HTF-Sniper（1H箱体边/周一 + 顺1H云带 + 5m/15m MSB）", isOn: Binding(
                get: { store.indicatorSettings.playbookV7.isEnabled(.htfSniper) },
                set: { store.indicatorSettings.playbookV7.setEnabled(.htfSniper, $0) }
            ))
            toggleRow("实验性：Stretch-MR（1H极端回归 · SL≥1.5% 剔除±20%妖币 · 默认关）", isOn: v7.showExperimentalStretchMR)
            Text("按天聚类复审显示 Stretch-MR 同步暴跌日易集中止损且多单样本外走弱，因此默认关闭；仅建议手动打开作 1R 减半保本观察。")
                .font(.system(size: 10.5))
                .foregroundStyle(palette.textMuted)
                .fixedSize(horizontal: false, vertical: true)

            if !store.indicatorSettings.playbookV7.curatedEdgeOnly {
                sectionTitle("传统研究模型 · 15m MSB 与 M1–M4 逐项开关")
                toggleRow("启用 15m 早期微结构 MSB（减少过中轴踏空）", isOn: v7.use15mEarlyMSB)
                intRow("快扫允许最大外侧收盘根数", value: v7.maxFastSweepOutsideBars, range: 1...12, step: 1)
                intRow("回踩观察窗口 (小时)", value: v7.retestWindowHours, range: 6...72, step: 2)

                HStack {
                    sectionTitle("全对称 M1–M4 研究开关")
                    Spacer()
                    Button("全选") {
                        var next = store.indicatorSettings.playbookV7
                        for kind in PlaybookV7ModelKind.legacyModelCases { next.setEnabled(kind, true) }
                        store.indicatorSettings.playbookV7 = next
                    }
                    .buttonStyle(.plain).font(.system(size: 11, weight: .medium)).foregroundStyle(palette.accent)
                    Text("·").foregroundStyle(palette.textMuted)
                    Button("仅 M1") {
                        var next = store.indicatorSettings.playbookV7
                        for kind in PlaybookV7ModelKind.legacyModelCases { next.setEnabled(kind, kind.family == "M1") }
                        store.indicatorSettings.playbookV7 = next
                    }
                    .buttonStyle(.plain).font(.system(size: 11, weight: .medium)).foregroundStyle(palette.accent)
                }
                ForEach(PlaybookV7ModelKind.legacyModelCases, id: \.self) { kind in
                    toggleRow(kind.shortTitle, isOn: Binding(
                        get: { store.indicatorSettings.playbookV7.isEnabled(kind) },
                        set: { store.indicatorSettings.playbookV7.setEnabled(kind, $0) }
                    ))
                }
            }
        }
    }

    private var playbookV7Styles: some View {
        let s = Bindable(store)
        let v7 = s.indicatorSettings.playbookV7
        return VStack(alignment: .leading, spacing: 11) {
            sectionTitle("V7 全合一内建图层")
            toggleRow("显示 EMA 20/50 云带", isOn: v7.showCloudBand)
            toggleRow("显示本周纽约周一边界 (MonH / MonL)", isOn: v7.showMondayReference)
            toggleRow("显示纽约周一 ±1.618 扩展线", isOn: v7.showMondayExtensions)
            toggleRow("纽约周一 K 线着色", isOn: v7.highlightMondayCandles)
            toggleRow("显示 4H 下降阻力趋势线", isOn: v7.showTrendlines4H)
            toggleRow("显示 4H 上升支撑趋势线", isOn: v7.showSupportTrendlines4H)

            sectionTitle("区间与形态视觉")
            toggleRow("精选机会显示止损 / 2R / 3R 标尺", isOn: v7.showRiskRewardRuler)
            toggleRow("小周期 (5m/15m) 投影 1H 主箱体关键位", isOn: v7.showHTFLevelsOnLTF)
            toggleRow("活跃主区间极淡背景填充", isOn: v7.showRangeFill)
            toggleRow("显示实体沿 + 针尖沿双层带宽", isOn: v7.showBodyBounds)
            toggleRow("显示结构区间 ±1.618 扩展线", isOn: v7.showExtensions)
            toggleRow("显示中轴线 (EQ 0.5)", isOn: v7.showMidpoint)
            toggleRow("显示试探态区间（虚框预告）", isOn: v7.showProvisionalRange)
            toggleRow("显示窄小派发/吸筹子区间", isOn: v7.showSubRanges)
            toggleRow("显示历史区间与历史标注", isOn: v7.showHistoryRanges)
            toggleRow("显示扫前磁铁 FVG (Pre-FVG)", isOn: v7.showPreSweepFVG)
            toggleRow("显示反转/突破位移 FVG (Disp-FVG)", isOn: v7.showDisplacementFVG)
            toggleRow("历史模型也展开 OB / FVG 方框", isOn: v7.showHistoryZones)
            toggleRow("保留已失效形态（如退回颈线 M3）", isOn: v7.showInvalidatedModels)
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

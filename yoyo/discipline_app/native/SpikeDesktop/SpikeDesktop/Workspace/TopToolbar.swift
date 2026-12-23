import AppKit
import SwiftUI

/// Single-row flush macOS titlebar + TradingView toolbar with density-controlled height.
/// Eliminates the wasted blank titlebar gap while embedding traffic lights cleanly on the left.
struct TopToolbar: View {
    var store: WorkspaceStore
    let palette: TerminalPalette
    @Environment(\.appDensity) private var density

    @AppStorage(V6MondayDisplayPreference.storageKey) private var v6MondayDisplay = false
    @AppStorage(RangeExtensionInk.storageKey) private var unified1618 = true
    @State private var showIndicatorsPopover = false
    @State private var showAppearancePopover = false
    @State private var showTradingPopover = false
    @State private var hoveredId: String?
    @Namespace private var periodNS

    var body: some View {
        let tab = store.activeTab
        VStack(spacing: 0) {
            HStack(spacing: 5) {
                // Flush traffic-light safe zone keeps the controls vertically centered in the bar.
                Color.clear.frame(width: 72, height: density.toolbarHeight)

                symbolSearchButton(tab)
                divider
                ViewThatFits(in: .horizontal) {
                    periodStrip(tab, inset: 6.5).fixedSize()
                    periodStrip(tab, inset: 3).fixedSize()
                }
                .layoutPriority(1)
                divider
                indicatorsButton(tab)
                playbookVersionPicker(tab)
                replayButton(tab)

                WindowDragArea()
                    .frame(minWidth: 24, maxWidth: .infinity, maxHeight: .infinity)

                tradingVisibilityButton
                Button {
                    store.toggleOrderPanel()
                } label: {
                    Label("下单", systemImage: "arrow.up.arrow.down")
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundStyle(store.orderSession == nil ? palette.textPrimary : palette.accent)
                        .padding(.horizontal, 9)
                        .frame(height: 26)
                        .background(store.orderSession == nil ? palette.rowHoverBg : palette.accentSoft,
                                    in: RoundedRectangle(cornerRadius: 6))
                        .contentShape(Rectangle())
                }
                .fixedSize()
                .buttonStyle(TactileButtonStyle(pressedScale: 0.96))
                .disabled(store.orderContext == nil)
                .help(store.orderContext == nil ? "返回实时合约图表后下单" : "当前合约下单（⇧⌘O）")
                .keyboardShortcut("o", modifiers: [.command, .shift])

                screenshotButton
                newTabButton
                appearanceButton
                settingsButton(tab)
            }
            .padding(.trailing, 8)
            .frame(height: density.toolbarHeight)
            .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: AppRadius.panel)

            // Multi-tab strip appears smoothly only when 2+ tabs are open
            if store.tabs.count > 1 {
                MultiTabStrip(store: store, palette: palette)
                    .padding(.top, 4)
                    .transition(.move(edge: .top).combined(with: .opacity))
            }
        }
        .animation(AppMotion.snappy, value: store.tabs.count)
    }

    private var divider: some View {
        Rectangle()
            .fill(palette.hairline)
            .frame(width: 1, height: 16)
            .padding(.horizontal, 2)
    }

    private func symbolSearchButton(_ tab: ChartTabState) -> some View {
        let pillBg = palette.darkChrome ? Color.white.opacity(0.09) : Color.black.opacity(0.065)
        let pillHoverBg = palette.darkChrome ? Color.white.opacity(0.14) : Color.black.opacity(0.095)
        let innerCircleBg = palette.darkChrome ? Color(hex: 0x2A2E39) : Color.white
        let symText = PriceFormatter.tabSymbol(tab.symbol)

        return HStack(spacing: 7) {
            // 1:1 TradingView top-left symbol capsule: bold symbol text (no coin icon) + embedded circular hollow-candle button
            HStack(spacing: 4) {
                Button {
                    withAnimation(.spring(response: 0.22, dampingFraction: 0.88)) {
                        store.openQuickSymbolPicker()
                    }
                } label: {
                    Text(symText)
                        .font(AppFont.primary(.semibold, density: density))
                        .tracking(-0.15)
                        .foregroundStyle(palette.textPrimary)
                        .lineLimit(1)
                        .frame(width: 96, alignment: .leading)
                        .padding(.leading, 10)
                        .padding(.vertical, 4)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .help("切换合约 (⌘K 或直接打字输入币名)")

                Button {
                    tab.overlayConfig.hollowBullCandles.toggle()
                } label: {
                    TVCandlesIcon(
                        color: palette.textPrimary,
                        hollowRight: !tab.overlayConfig.hollowBullCandles
                    )
                    .frame(width: 14, height: 14)
                    .frame(width: 24, height: 22)
                    .background(
                        Capsule()
                            .fill(innerCircleBg)
                            .shadow(color: Color.black.opacity(palette.darkChrome ? 0.22 : 0.08), radius: 1.5, y: 0.5)
                    )
                    .contentShape(Capsule())
                }
                .buttonStyle(.plain)
                .padding(.trailing, 2)
                .help(tab.overlayConfig.hollowBullCandles ? "当前空心阳线（点击切为实心阳线）" : "当前实心阳线（点击切为空心阳线）")
            }
            .frame(height: 26)
            .background(Capsule().fill(hoveredId == "sym" ? pillHoverBg : pillBg))
            .onHover { hoveredId = $0 ? "sym" : (hoveredId == "sym" ? nil : hoveredId) }

            // 1:1 TradingView standalone circular outline plus button (⊕) right beside the symbol pill
            Button {
                withAnimation(.spring(response: 0.22, dampingFraction: 0.88)) {
                    store.openQuickSymbolPicker(addToWatchlist: true)
                }
            } label: {
                ZStack {
                    Circle()
                        .stroke(hoveredId == "symPlus" ? palette.textPrimary : palette.textPrimary.opacity(0.72), lineWidth: 1.25)
                        .frame(width: 19, height: 19)
                    Image(systemName: "plus")
                        .font(.system(size: 10.5, weight: .regular))
                        .foregroundStyle(hoveredId == "symPlus" ? palette.textPrimary : palette.textPrimary.opacity(0.85))
                }
                .frame(width: 26, height: 26)
                .background(hoveredId == "symPlus" ? palette.rowHoverBg : Color.clear)
                .clipShape(RoundedRectangle(cornerRadius: 5))
                .contentShape(Rectangle())
            }
            .onHover { hoveredId = $0 ? "symPlus" : (hoveredId == "symPlus" ? nil : hoveredId) }
            .buttonStyle(.plain)
            .help("添加合约到自选列表")
        }
    }

    private func periodStrip(_ tab: ChartTabState, inset: CGFloat) -> some View {
        let curBar = tab.replayPayload?.bar ?? tab.period.rawValue
        return HStack(spacing: 1) {
            ForEach(CandlePeriod.allCases) { p in
                let selected = (curBar == p.rawValue)
                let hid = "p-\(p.rawValue)"
                Button {
                    withAnimation(AppMotion.snappy) {
                        tab.setPeriod(p)
                    }
                } label: {
                    Text(p.label)
                        .font(.system(size: density.primaryFontSize - 0.5, weight: selected ? .semibold : .regular))
                        .monospacedDigit()
                        .foregroundStyle(selected ? palette.textPrimary : (hoveredId == hid ? palette.textPrimary : palette.textSecondary))
                        .padding(.horizontal, inset)
                        .padding(.vertical, 4)
                        .background {
                            if selected {
                                RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous)
                                    .fill(palette.tabActiveBg)
                                    .overlay(
                                        RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous)
                                            .stroke(palette.accent.opacity(0.35), lineWidth: 0.8)
                                    )
                                    .matchedGeometryEffect(id: "topPeriodPill", in: periodNS)
                            } else if hoveredId == hid {
                                RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous)
                                    .fill(palette.rowHoverBg)
                            }
                        }
                        .contentShape(Rectangle())
                }
                .onHover { hoveredId = $0 ? hid : (hoveredId == hid ? nil : hoveredId) }
                .buttonStyle(TactileButtonStyle(pressedScale: 0.96))
            }
        }
    }

    private func playbookVersionPicker(_ tab: ChartTabState) -> some View {
        HStack(spacing: 1) {
            playbookVersionButton(tab, id: "V3", title: "V3.0 日历区间", shortcut: "3", key: \.isPlaybookV3Active)
            playbookVersionButton(tab, id: "V6", title: "V6.0 研究版 · 日历与结构观察", shortcut: "6", key: \.showPlaybookModelsV6)
            playbookVersionButton(tab, id: "V7", title: "V7.0 全合一引擎 · 区间与全对称模型", shortcut: "7", key: \.showPlaybookModelsV7)
        }
        .padding(2)
        .background(palette.rowHoverBg, in: RoundedRectangle(cornerRadius: 6))
        .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(palette.hairline))
        .fixedSize()
        .disabled(store.hasModalOverlayOpen)
    }

    private func playbookVersionButton(_ tab: ChartTabState, id: String, title: String,
                                       shortcut: KeyEquivalent, key: WritableKeyPath<ChartOverlayConfig, Bool>) -> some View {
        let unavailable = tab.replayPayload != nil
        let selected = !unavailable && tab.overlayConfig[keyPath: key]
        let shape = RoundedRectangle(cornerRadius: 4, style: .continuous)
        return Button {
            let tab = store.activeTab
            guard !tab.overlayConfig[keyPath: key], tab.replayPayload == nil else { return }
            tab.overlayConfig[keyPath: key] = true
            tab.recomputeIndicators()
        } label: {
            Text(id)
                .font(.system(size: 11.5, weight: .semibold))
                .foregroundStyle(selected ? palette.accent : hoveredId == id ? palette.textPrimary : palette.textSecondary)
                .frame(width: 32, height: 22)
                .background(selected ? palette.accent.opacity(0.16) : hoveredId == id ? palette.rowHoverBg : .clear, in: shape)
                .overlay(shape.strokeBorder(selected ? palette.accent.opacity(0.4) : .clear))
                .contentShape(Rectangle())
        }
        .buttonStyle(TactileButtonStyle(pressedScale: 0.96))
        .keyboardShortcut(shortcut, modifiers: .command)
        .accessibilityIdentifier("playbook." + id)
        .disabled(unavailable)
        .accessibilityLabel(title)
        .accessibilityAddTraits(selected ? .isSelected : [])
        .onHover { hoveredId = $0 ? id : (hoveredId == id ? nil : hoveredId) }
        .fastTooltip(unavailable ? "策略交易回放不显示 \(id)" : title + " (⌘\(shortcut.character))",
                     edge: .bottom, darkChrome: palette.darkChrome)
    }

    private func indicatorsButton(_ tab: ChartTabState) -> some View {
        let cfg = tab.overlayConfig
        let mondayLevels = V6MondayDisplayPreference.showsMondayLevels(
            config: cfg, preferenceEnabled: v6MondayDisplay, isStrategyReplay: tab.replayPayload != nil
        )
        let activeCount: Int = {
            if cfg.isV7Active(inStrategyReplay: tab.replayPayload != nil) {
                let extraCount = [
                    cfg.showAverages, cfg.showMomentumV1,
                    cfg.showSpikeBurstV1, cfg.showSpikeBurstV9, cfg.showSpikeBurstV131,
                    cfg.showFanshenV1, cfg.showStochastic, cfg.showWeightedFunding
                ].filter { $0 }.count
                return 1 + extraCount
            }
            return [
                cfg.showPlaybookModelsV6, mondayLevels, cfg.showInternalFib, cfg.showCloud,
                cfg.isPlaybookV3Active,
                cfg.showAverages, cfg.showMomentumV1,
                cfg.showSpikeBurstV1, cfg.showSpikeBurstV9, cfg.showSpikeBurstV131,
                cfg.showFanshenV1, cfg.showStochastic, cfg.showTrendline, cfg.showWeightedFunding
            ].filter { $0 }.count
        }()

        return Button {
            showIndicatorsPopover.toggle()
        } label: {
            // 1:1 TradingView hollow line-over-bars indicators icon + delicate downward chevron (zero heavy 'fx 指标' text)
            HStack(spacing: 4) {
                TVIndicatorsIcon(color: (showIndicatorsPopover || hoveredId == "ind") ? palette.textPrimary : palette.textSecondary)
                    .frame(width: 17, height: 16)
                Image(systemName: "chevron.down")
                    .font(.system(size: 8.5, weight: .regular))
                    .foregroundStyle((showIndicatorsPopover || hoveredId == "ind") ? palette.textPrimary : palette.textMuted)
            }
            .padding(.horizontal, 6)
            .frame(height: 26)
            .background((showIndicatorsPopover || hoveredId == "ind") ? palette.rowHoverBg : Color.clear)
            .clipShape(RoundedRectangle(cornerRadius: 4))
            .contentShape(Rectangle())
        }
        .onHover { hoveredId = $0 ? "ind" : (hoveredId == "ind" ? nil : hoveredId) }
        .buttonStyle(.plain)
        .help("指标与脚本 (\(activeCount))")
        .popover(isPresented: $showIndicatorsPopover, arrowEdge: .bottom) {
            indicatorsPopover(tab)
        }
    }

    private func indicatorsPopover(_ tab: ChartTabState) -> some View {
        ScrollView(.vertical, showsIndicators: true) {
            VStack(alignment: .leading, spacing: 9) {
                Text("SPIKE V7.0（单指标全合一）")
                    .font(.system(size: 11.5, weight: .semibold))
                    .foregroundStyle(palette.accent)

                HStack {
                    Toggle("SPIKE V7.0 · 区间 + 周一 + 云带 + 4H线 + M1–M4", isOn: Binding(
                        get: { tab.overlayConfig.showPlaybookModelsV7 },
                        set: { tab.overlayConfig.showPlaybookModelsV7 = $0; tab.recomputeIndicators() }
                    ))
                    .disabled(tab.replayPayload != nil)
                    Spacer()
                    indicatorGearButton(.playbookV7)
                }
                if tab.overlayConfig.isV7Active(inStrategyReplay: tab.replayPayload != nil) {
                    v7QuickFamilyStrip()
                    Text("已自动接管主图结构区间、纽约周一、云带、4H 阻支线与全对称 M1–M4；点右侧齿轮可细调参数与内建图层。")
                        .font(.system(size: 10.5))
                        .foregroundStyle(palette.textSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }

                Divider()
                Text("内置主图指标 (1:1 TradingView)")
                    .font(.system(size: 11.5, weight: .semibold))
                    .foregroundStyle(palette.textSecondary)

                HStack {
                    Toggle("SPIKE 云带 V1.9 (EMA 20/50)", isOn: Binding(get: { tab.overlayConfig.showCloud }, set: { tab.overlayConfig.setCloudBandFromMenu($0); tab.recomputeIndicators() }))
                    Spacer()
                    indicatorGearButton(.cloudV19)
                }
                Toggle("V1.9 历史交易参考框 & R 数字", isOn: Binding(get: { tab.overlayConfig.showV19Plans }, set: { tab.overlayConfig.showV19Plans = $0 }))
                    .disabled(!tab.overlayConfig.showCloud)
                Toggle("V1.9 区间外 Stoch 勾叉 (✓ / ×)", isOn: Binding(get: { tab.overlayConfig.showV19Markers }, set: { tab.overlayConfig.showV19Markers = $0 }))
                    .disabled(!tab.overlayConfig.showCloud)
                Toggle(store.candleStyle.pinOceanCandles ? "V1.9 灰绿配色（已固定冰蓝）" : (tab.overlayConfig.usesStructureChart ? "V1.9 普通 K 线配色" : "V1.9 灰绿 K 线配色 (周一绿)"), isOn: Binding(get: { tab.overlayConfig.useV19CandlePalette }, set: { tab.overlayConfig.useV19CandlePalette = $0 }))
                    .disabled(store.candleStyle.pinOceanCandles || !tab.overlayConfig.showCloud)
                Toggle("V1.9 信号关键 K 蓝标", isOn: Binding(get: { tab.overlayConfig.showV19KeyCandles }, set: { tab.overlayConfig.showV19KeyCandles = $0 }))
                    .disabled(!tab.overlayConfig.showCloud)
                Toggle("统一 1.618 配色", isOn: $unified1618)
                    .accessibilityIdentifier("range.unified1618")
                    .help("结构与周一 1.618 统一上红下青绿，历史线淡化。关闭后恢复主题与原指标颜色。")

                Divider()
                Text("SPIKE 模型标注系列（版本独立）")
                    .font(.system(size: 11.5, weight: .semibold))
                    .foregroundStyle(palette.textSecondary)

                Toggle("SPIKE V6.0 研究版 · 日历与结构观察", isOn: Binding(
                    get: { tab.overlayConfig.showPlaybookModelsV6 },
                    set: { tab.overlayConfig.showPlaybookModelsV6 = $0; tab.recomputeIndicators() }
                ))
                .disabled(tab.replayPayload != nil)
                .help("沿用原生 M1–M4 识别和图表设置。模拟报价可单独显示，仅供研究。")
                if tab.overlayConfig.showPlaybookModelsV6 && tab.replayPayload == nil {
                    Toggle("使用日历区间与模型（V3）", isOn: Binding(
                        get: { tab.overlayConfig.v6Calendar },
                        set: { tab.overlayConfig.v6Calendar = $0; tab.recomputeIndicators() }
                    ))
                    .padding(.leading, 18)
                    .help("默认沿用 V4.2 结构区间和模型。切换后使用 V3 日历模型及已有日历显示设置。")
                    if !tab.overlayConfig.v6Calendar {
                        Toggle("周一 K 线着色与区间", isOn: $v6MondayDisplay)
                            .accessibilityIdentifier("v6-monday")
                            .padding(.leading, 18)
                            .help("按纽约时间为周一 K 线着色，叠加周一高低点与 1.618。仅影响显示，结构区间和 M1–M4 不变。")
                    }
                    Toggle("显示历史模拟记录", isOn: Binding(
                        get: { tab.overlayConfig.v6Receipts },
                        set: { tab.overlayConfig.v6Receipts = $0 }
                    ))
                    .padding(.leading, 18)
                    .help("2026 年 6 月 18 日至 12 月 18 日的历史回测。空心点为候选，实心点为模拟出资。")
                    if tab.overlayConfig.v6Receipts, let summary = tab.activePlaybookSnapshot.liveRadar {
                        Text(summary.riskTargetDetail)
                            .font(.system(size: 10.5))
                            .foregroundStyle(palette.textSecondary)
                            .padding(.leading, 18)
                    }
                    playbookQuickModelFilterStrip(isV4: !tab.overlayConfig.v6Calendar, research: true)
                }
                if tab.overlayConfig.usesStructureChart {
                    Toggle("小周期固定用 1H 区间", isOn: Bindable(store).indicatorSettings.structureRange.fixedH1OnLowerPeriods)
                        .padding(.leading, 18)
                        .help("1H 以下沿用小时区间，MSB 和回踩按主图周期判断。关闭后区间跟随主图。")
                }
                HStack {
                    Toggle("SPIKE 模型标注 V3.0", isOn: Binding(get: { tab.overlayConfig.isPlaybookV3Active }, set: { tab.overlayConfig.isPlaybookV3Active = $0; tab.recomputeIndicators() }))
                    Spacer()
                    indicatorGearButton(.playbookV3)
                }
                if tab.overlayConfig.isPlaybookV3Active {
                    playbookQuickModelFilterStrip(isV4: false)
                }
                Toggle("V3.0 供需区触达报警 (M1-C / M1-D · 全市场)", isOn: Binding(
                    get: {
                        store.alertRules.first(where: { $0.id == "playbook_v3_retest_15m" })?.enabled ?? store.playbookV3RetestAlertsEnabled
                    },
                    set: { next in
                        store.playbookV3RetestAlertsEnabled = next
                        Task { await store.updateAlertRule(ruleId: "playbook_v3_retest_15m", enabled: next) }
                    }
                ))

                Divider()
                Group {
                    Toggle("周一 1.618 线", isOn: Binding(get: { tab.overlayConfig.showsMondayLevels }, set: { tab.overlayConfig.showMondayFib = $0 }))
                    Toggle("周一高低点线", isOn: Binding(get: { store.indicatorSettings.cloudV19.showMondayBounds }, set: { store.indicatorSettings.cloudV19.showMondayBounds = $0 }))
                        .disabled(!tab.overlayConfig.showMondayFib)
                }
                .disabled(tab.overlayConfig.usesStructureChart)
                .help(tab.overlayConfig.showPlaybookModelsV6 && !tab.overlayConfig.v6Calendar ? "在 V6 研究版下开启「周一 K 线着色与区间」。" : tab.overlayConfig.usesStructureChart ? "使用 \(tab.structurePeriod.label) 结构区间，关闭后恢复日历区间。" : "")
                Toggle("内部线 (0.705 / 0.618 / 0.5)", isOn: Binding(get: { tab.overlayConfig.showInternalFib }, set: { tab.overlayConfig.showInternalFib = $0 }))
                HStack {
                    Toggle("双均线 V1.1 (SMA/EMA)", isOn: Binding(get: { tab.overlayConfig.showAverages }, set: { tab.overlayConfig.showAverages = $0; tab.recomputeIndicators() }))
                    Spacer()
                    indicatorGearButton(.dualMA)
                }
                HStack {
                    Toggle("动能指标 1.0", isOn: Binding(get: { tab.overlayConfig.showMomentumV1 }, set: { tab.overlayConfig.showMomentumV1 = $0; tab.recomputeIndicators() }))
                    Spacer()
                    indicatorGearButton(.momentumV1)
                }
                HStack {
                    Toggle("4H 主趋势线 (全历史淡线)", isOn: Binding(
                        get: { tab.overlayConfig.showTrendline },
                        set: { next in
                            tab.overlayConfig.showTrendline = next
                            if next && tab.backendTrendline == nil {
                                tab.refreshTrendlineOnly()
                            }
                        }
                    ))
                    Spacer()
                    indicatorGearButton(.cloudV19)
                }

                Divider()
                Text("SPIKE 爆发系列（主图 + 副图）")
                    .font(.system(size: 11.5, weight: .semibold))
                    .foregroundStyle(palette.textSecondary)

                HStack {
                    Toggle("SPIKE V13.1 · 回踩再突破", isOn: Binding(get: { tab.overlayConfig.showSpikeBurstV131 }, set: { tab.overlayConfig.showSpikeBurstV131 = $0; tab.recomputeIndicators() }))
                    Spacer()
                    indicatorGearButton(.spikeBurstV131)
                }
                HStack {
                    Toggle("SPIKE V9 · 标的量能时段过滤", isOn: Binding(get: { tab.overlayConfig.showSpikeBurstV9 }, set: { tab.overlayConfig.showSpikeBurstV9 = $0; tab.recomputeIndicators() }))
                    Spacer()
                    indicatorGearButton(.spikeBurstV9)
                }
                HStack {
                    Toggle("SPIKE 强劲爆发 V1", isOn: Binding(get: { tab.overlayConfig.showSpikeBurstV1 }, set: { tab.overlayConfig.showSpikeBurstV1 = $0; tab.recomputeIndicators() }))
                    Spacer()
                    indicatorGearButton(.spikeBurstV1)
                }

                Divider()
                Text("副图振荡指标")
                    .font(.system(size: 11.5, weight: .semibold))
                    .foregroundStyle(palette.textSecondary)

                HStack {
                    Toggle("翻身版本 V1-2025-07-06", isOn: Binding(get: { tab.overlayConfig.showFanshenV1 }, set: { tab.overlayConfig.showFanshenV1 = $0; tab.recomputeIndicators() }))
                    Spacer()
                    indicatorGearButton(.fanshenV1)
                }
                HStack {
                    Toggle("随机指数 (Stochastic)", isOn: Binding(get: { tab.overlayConfig.showStochastic }, set: { tab.overlayConfig.showStochastic = $0; tab.recomputeIndicators() }))
                    Spacer()
                    indicatorGearButton(.stochastic)
                }
                WeightedFundingControls(tab: tab, palette: palette)

                Divider()
                Toggle("成交量柱", isOn: Binding(get: { tab.overlayConfig.showVolume }, set: { tab.overlayConfig.showVolume = $0 }))
                Toggle("背景网格线", isOn: Binding(get: { tab.overlayConfig.showGrid }, set: { tab.overlayConfig.showGrid = $0 }))
                Toggle("叠加所选模拟盘进出场点位", isOn: Binding(get: { tab.overlayConfig.showPaperTrades }, set: { tab.overlayConfig.showPaperTrades = $0 }))
            }
            .toggleStyle(.checkbox)
            .font(.system(size: 12))
            .foregroundStyle(palette.textPrimary)
            .padding(14)
        }
        .frame(width: 312)
        .frame(maxHeight: 560)
        .background(palette.chromeBg)
        .preferredColorScheme(palette.darkChrome ? .dark : .light)
    }

    private func playbookQuickModelFilterStrip(isV4: Bool, research: Bool = false) -> some View {
        let bindings = Bindable(store)
        let models = isV4 ? bindings.indicatorSettings.playbookV4 : bindings.indicatorSettings.playbookV3
        let row1: [PlaybookModelKind] = [.m1a, .m1b, .m1c, .m1d]
        let row2: [PlaybookModelKind] = [.m2a, .m2d, .m3a, .m3b]
        let row3: [PlaybookModelKind] = [.m4a, .m4b]

        func chipColor(_ kind: PlaybookModelKind) -> Color {
            switch kind {
            case .m1a, .m1c, .m3a: return Color(hex: 0x34C796)
            case .m1b, .m1d, .m3b: return Color(hex: 0xE05A6D)
            case .m2a: return Color(hex: 0x38BDF8)
            case .m2d: return Color(hex: 0xF05265)
            case .m4a, .m4b: return Color(hex: 0xF5B74F)
            case .none: return palette.textSecondary
            }
        }

        @ViewBuilder
        func modelChip(_ kind: PlaybookModelKind) -> some View {
            let on = models.wrappedValue.isEnabled(kind)
            let col = chipColor(kind)
            Button {
                var next = models.wrappedValue
                next.setEnabled(kind, !on)
                models.wrappedValue = next
            } label: {
                Text(kind.rawValue)
                    .font(.system(size: 10.5, weight: on ? .semibold : .regular, design: .monospaced))
                    .foregroundStyle(on ? col : palette.textMuted)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 3.5)
                    .background(on ? col.opacity(0.14) : palette.rowHoverBg.opacity(0.45))
                    .overlay(
                        RoundedRectangle(cornerRadius: 4)
                            .stroke(on ? col.opacity(0.55) : palette.hairline.opacity(0.6), lineWidth: 0.8)
                    )
                    .clipShape(RoundedRectangle(cornerRadius: 4))
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help("独立开关 \(kind.shortTitle)")
        }

        return VStack(alignment: .leading, spacing: 5) {
            HStack(spacing: 6) {
                Text(research ? "V6.0 分模型显示" : (isV4 ? "V4.2 分模型显示" : "V3.0 分模型显示"))
                    .font(.system(size: 10.5, weight: .medium))
                    .foregroundStyle(palette.textMuted)
                Spacer()
                Button("全选") {
                    var next = models.wrappedValue
                    next.enableAllModels()
                    models.wrappedValue = next
                }
                .buttonStyle(.plain)
                .font(.system(size: 10, weight: .medium))
                .foregroundStyle(palette.accent)
                Text("·").foregroundStyle(palette.textMuted).font(.system(size: 10))
                Button("仅 M1") {
                    var next = models.wrappedValue
                    next.enableOnlyM1()
                    models.wrappedValue = next
                }
                .buttonStyle(.plain)
                .font(.system(size: 10, weight: .medium))
                .foregroundStyle(palette.accent)
            }
            HStack(spacing: 4) {
                ForEach(row1, id: \.rawValue) { k in modelChip(k) }
            }
            HStack(spacing: 4) {
                ForEach(row2, id: \.rawValue) { k in modelChip(k) }
            }
            HStack(spacing: 4) {
                ForEach(row3, id: \.rawValue) { k in modelChip(k) }
                Spacer(minLength: 0).frame(maxWidth: .infinity)
                Spacer(minLength: 0).frame(maxWidth: .infinity)
            }
        }
        .padding(.leading, 18)
        .padding(.vertical, 3)
    }

    private func replayButton(_ tab: ChartTabState) -> some View {
        let active = tab.barReplayActive
        return Button {
            withAnimation(.easeOut(duration: 0.16)) {
                tab.toggleFreeBarReplay()
            }
        } label: {
            // 1:1 TradingView hollow double-left-triangle replay icon (◁◁, zero redundant text)
            TVReplayIcon(
                color: active ? palette.solidActiveFg : (hoveredId == "replay" ? palette.textPrimary : palette.textSecondary)
            )
            .frame(width: 17, height: 15)
            .frame(width: 28, height: 26)
            .background(active ? palette.solidActiveBg : (hoveredId == "replay" ? palette.rowHoverBg : Color.clear))
            .clipShape(RoundedRectangle(cornerRadius: 4))
            .contentShape(Rectangle())
        }
        .onHover { hoveredId = $0 ? "replay" : (hoveredId == "replay" ? nil : hoveredId) }
        .buttonStyle(.plain)
        .fastTooltip("K 线回放 (TradingView 同款复盘)", edge: .bottom, darkChrome: palette.darkChrome)
    }

    /// Stitch 298a828fcfb54f0c9bb46bcc19b005f0. Keep visibility accessible even
    /// after closing the ticket, without putting more controls on the plot.
    private var tradingVisibilityButton: some View {
        @Bindable var state = store
        return Button { showTradingPopover.toggle() } label: {
            Image(systemName: store.showTradeLevels ? "eye" : "eye.slash")
                .font(.system(size: 14))
                .foregroundStyle(showTradingPopover ? palette.accent : palette.textSecondary)
                .frame(width: 26, height: 26).contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help("显示或隐藏图表交易信息")
        .accessibilityLabel("图表交易显示")
        .popover(isPresented: $showTradingPopover, arrowEdge: .bottom) {
            VStack(alignment: .leading, spacing: 11) {
                Toggle("交易标记", isOn: $state.showTradeLevels)
                    .help("显示或隐藏草稿、持仓、挂单和保护线。不会撤单或平仓。")
                Toggle("交易参考框", isOn: $state.showTradeBox)
                    .disabled(!store.showTradeLevels)
                    .help("隐藏红绿区域，保留可拖动的价格线")
            }
            .toggleStyle(.switch).controlSize(.small).font(.system(size: 13))
            .frame(width: 154).padding(14)
        }
    }

    private var screenshotButton: some View {
        Button {
            store.copyWindowSnapshotToClipboard()
        } label: {
            Image(systemName: "camera")
                .font(.system(size: 13, weight: .light))
                .foregroundStyle(hoveredId == "shot" ? palette.textPrimary : palette.textSecondary)
                .frame(width: 26, height: 26)
                .background(hoveredId == "shot" ? palette.rowHoverBg : Color.clear)
                .clipShape(RoundedRectangle(cornerRadius: 4))
                .contentShape(Rectangle())
        }
        .onHover { hoveredId = $0 ? "shot" : (hoveredId == "shot" ? nil : hoveredId) }
        .buttonStyle(.plain)
        .fastTooltip("复制截图 (⌥S)", edge: .bottom, darkChrome: palette.darkChrome)
    }

    private var newTabButton: some View {
        Button {
            store.openTab(symbol: store.activeTab.symbol, period: store.activeTab.period)
        } label: {
            Image(systemName: "plus.rectangle.on.rectangle")
                .font(.system(size: 12.5, weight: .light))
                .foregroundStyle(hoveredId == "newtab" ? palette.textPrimary : palette.textSecondary)
                .frame(width: 26, height: 26)
                .background(hoveredId == "newtab" ? palette.rowHoverBg : Color.clear)
                .clipShape(RoundedRectangle(cornerRadius: 4))
                .contentShape(Rectangle())
        }
        .onHover { hoveredId = $0 ? "newtab" : (hoveredId == "newtab" ? nil : hoveredId) }
        .buttonStyle(.plain)
        .fastTooltip("新建标签页 (⌘T)", edge: .bottom, darkChrome: palette.darkChrome)
    }

    @ViewBuilder
    private func v7QuickFamilyStrip() -> some View {
        let families = ["M1", "M2", "M3", "M4"]
        HStack(spacing: 4) {
            ForEach(families, id: \.self) { fam in
                let kinds = PlaybookV7ModelKind.selectableCases.filter { $0.family == fam }
                let active = kinds.contains { store.indicatorSettings.playbookV7.isEnabled($0) }
                Button {
                    var next = store.indicatorSettings.playbookV7
                    next.setFamily(fam, !active)
                    store.indicatorSettings.playbookV7 = next
                } label: {
                    Text(fam)
                        .font(.system(size: 10.5, weight: .semibold, design: .monospaced))
                        .foregroundStyle(active ? palette.accent : palette.textMuted)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 3.5)
                        .background(active ? palette.accent.opacity(0.15) : palette.rowHoverBg)
                        .overlay(RoundedRectangle(cornerRadius: 4).stroke(active ? palette.accent.opacity(0.45) : palette.hairline, lineWidth: 0.8))
                        .clipShape(RoundedRectangle(cornerRadius: 4))
                }
                .buttonStyle(.plain)
            }
        }
        .padding(.leading, 18)
    }

    private func indicatorGearButton(_ target: IndicatorSettingsTarget) -> some View {
        Button {
            showIndicatorsPopover = false
            withAnimation(.spring(response: 0.2, dampingFraction: 0.9)) {
                store.editingIndicatorTarget = target
            }
        } label: {
            Image(systemName: "gearshape")
                .font(.system(size: 11))
                .foregroundStyle(palette.textSecondary)
                .frame(width: 20, height: 18)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help("自定义 \(target.title) 参数与样式")
    }

    private var appearanceButton: some View {
        let active = showAppearancePopover
        return Button {
            showAppearancePopover.toggle()
        } label: {
            Image(systemName: palette.darkCanvas ? "moon.stars" : "sun.max")
                .font(.system(size: 13, weight: .light))
                .foregroundStyle(active ? palette.accent : (hoveredId == "appearance" ? palette.textPrimary : palette.textSecondary))
                .frame(width: 26, height: 26)
                .background(active ? palette.accentSoft : (hoveredId == "appearance" ? palette.rowHoverBg : Color.clear))
                .overlay(
                    RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous)
                        .stroke(active ? palette.accent.opacity(0.45) : Color.clear, lineWidth: 0.9)
                )
                .clipShape(RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous))
                .contentShape(Rectangle())
        }
        .onHover { hoveredId = $0 ? "appearance" : (hoveredId == "appearance" ? nil : hoveredId) }
        .buttonStyle(TactileButtonStyle())
        .fastTooltip("外观与密度 (\(store.themeMode.label) · ⌘D)", edge: .bottom, darkChrome: palette.darkChrome)
        .popover(isPresented: $showAppearancePopover, arrowEdge: .bottom) {
            AppearancePopover(store: store, palette: palette) {
                showAppearancePopover = false
            }
        }
    }

    private func settingsButton(_ tab: ChartTabState) -> some View {
        Button {
            withAnimation(.spring(response: 0.22, dampingFraction: 0.9)) {
                store.showChartSettingsModal.toggle()
            }
        } label: {
            Image(systemName: "gearshape")
                .font(.system(size: 13, weight: .light))
                .foregroundStyle((hoveredId == "set" || store.showChartSettingsModal) ? palette.textPrimary : palette.textSecondary)
                .frame(width: 26, height: 26)
                .background((hoveredId == "set" || store.showChartSettingsModal) ? palette.rowHoverBg : Color.clear)
                .clipShape(RoundedRectangle(cornerRadius: 4))
                .contentShape(Rectangle())
        }
        .onHover { hoveredId = $0 ? "set" : (hoveredId == "set" ? nil : hoveredId) }
        .buttonStyle(.plain)
        .fastTooltip("图表与 K 线设置", edge: .bottom, darkChrome: palette.darkChrome)
    }
}

// MARK: - 1:1 TradingView Precision Hollow Line Icons (1.25–1.35px stroke)

/// 1:1 TradingView dual hollow candlestick glyph (tall left candle + shorter right candle with crisp wicks).
private struct TVCandlesIcon: View {
    let color: Color
    var hollowRight: Bool = true

    var body: some View {
        Canvas { ctx, size in
            let w = size.width, h = size.height
            func pt(_ x: CGFloat, _ y: CGFloat) -> CGPoint {
                CGPoint(x: x / 18.0 * w, y: y / 18.0 * h)
            }
            let st = StrokeStyle(lineWidth: 1.25, lineCap: .round, lineJoin: .round)

            // Left candle (taller, lower)
            var leftWicks = Path()
            leftWicks.move(to: pt(5.5, 2.0)); leftWicks.addLine(to: pt(5.5, 4.8))
            leftWicks.move(to: pt(5.5, 13.4)); leftWicks.addLine(to: pt(5.5, 16.0))
            ctx.stroke(leftWicks, with: .color(color), style: st)
            let leftBody = CGRect(x: 3.3 / 18 * w, y: 4.8 / 18 * h, width: 4.4 / 18 * w, height: 8.6 / 18 * h)
            ctx.stroke(Path(roundedRect: leftBody, cornerRadius: 0.7), with: .color(color), style: st)

            // Right candle (shorter, higher)
            var rightWicks = Path()
            rightWicks.move(to: pt(12.5, 3.0)); rightWicks.addLine(to: pt(12.5, 5.8))
            rightWicks.move(to: pt(12.5, 11.4)); rightWicks.addLine(to: pt(12.5, 14.5))
            ctx.stroke(rightWicks, with: .color(color), style: st)
            let rightBody = CGRect(x: 10.3 / 18 * w, y: 5.8 / 18 * h, width: 4.4 / 18 * w, height: 5.6 / 18 * h)
            if !hollowRight {
                ctx.fill(Path(roundedRect: rightBody, cornerRadius: 0.7), with: .color(color.opacity(0.24)))
            }
            ctx.stroke(Path(roundedRect: rightBody, cornerRadius: 0.7), with: .color(color), style: st)
        }
    }
}

/// 1:1 TradingView indicators icon: rising zigzag line over 3 hollow bars (exact match to TradingView macOS topbar).
private struct TVIndicatorsIcon: View {
    let color: Color

    var body: some View {
        Canvas { ctx, size in
            let w = size.width, h = size.height
            func pt(_ x: CGFloat, _ y: CGFloat) -> CGPoint {
                CGPoint(x: x / 18.0 * w, y: y / 18.0 * h)
            }
            let st = StrokeStyle(lineWidth: 1.25, lineCap: .round, lineJoin: .round)

            var trend = Path()
            trend.move(to: pt(2.2, 8.2))
            trend.addLine(to: pt(6.4, 4.2))
            trend.addLine(to: pt(10.0, 6.8))
            trend.addLine(to: pt(15.6, 2.4))
            ctx.stroke(trend, with: .color(color), style: st)

            let b1 = CGRect(x: 2.2 / 18 * w, y: 12.2 / 18 * h, width: 3.2 / 18 * w, height: 3.6 / 18 * h)
            let b2 = CGRect(x: 7.4 / 18 * w, y: 10.2 / 18 * h, width: 3.2 / 18 * w, height: 5.6 / 18 * h)
            let b3 = CGRect(x: 12.6 / 18 * w, y: 7.8 / 18 * h, width: 3.2 / 18 * w, height: 8.0 / 18 * h)
            ctx.stroke(Path(roundedRect: b1, cornerRadius: 0.5), with: .color(color), style: st)
            ctx.stroke(Path(roundedRect: b2, cornerRadius: 0.5), with: .color(color), style: st)
            ctx.stroke(Path(roundedRect: b3, cornerRadius: 0.5), with: .color(color), style: st)
        }
    }
}

/// 1:1 TradingView Bar Replay icon: twin crisp hollow left-pointing triangles (◁◁).
private struct TVReplayIcon: View {
    let color: Color

    var body: some View {
        Canvas { ctx, size in
            let w = size.width, h = size.height
            func pt(_ x: CGFloat, _ y: CGFloat) -> CGPoint {
                CGPoint(x: x / 18.0 * w, y: y / 18.0 * h)
            }
            let st = StrokeStyle(lineWidth: 1.25, lineCap: .round, lineJoin: .round)

            var leftTri = Path()
            leftTri.move(to: pt(2.2, 9.0))
            leftTri.addLine(to: pt(8.4, 4.0))
            leftTri.addLine(to: pt(8.4, 14.0))
            leftTri.closeSubpath()
            ctx.stroke(leftTri, with: .color(color), style: st)

            var rightTri = Path()
            rightTri.move(to: pt(9.4, 9.0))
            rightTri.addLine(to: pt(15.6, 4.0))
            rightTri.addLine(to: pt(15.6, 14.0))
            rightTri.closeSubpath()
            ctx.stroke(rightTri, with: .color(color), style: st)
        }
    }
}

struct WeightedFundingControls: View {
    let tab: ChartTabState
    let palette: TerminalPalette
    @State private var draft = ""

    private var access: WeightedFundingAccess { .shared }

    var body: some View {
        @Bindable var tab = tab
        let source = tab.overlayConfig.weightedFundingSource ?? .coinBoss
        VStack(alignment: .leading, spacing: 7) {
            Toggle("持仓加权平均费率", isOn: $tab.overlayConfig.showWeightedFunding)
                .help("跟随当前币种，按各交易所合约持仓量加权")
                .accessibilityIdentifier("weightedFundingToggle")
            if tab.overlayConfig.showWeightedFunding {
                VStack(alignment: .leading, spacing: 6) {
                    Picker("数据源", selection: Binding(
                        get: { source },
                        set: { tab.overlayConfig.weightedFundingSource = $0; draft = "" }
                    )) {
                        Text("CoinBoss · 免密").tag(WeightedFundingSource.coinBoss)
                        Text("CoinGlass · API").tag(WeightedFundingSource.coinGlass)
                    }
                    .labelsHidden()
                    .pickerStyle(.segmented)
                    .controlSize(.small)
                    if source == .coinBoss {
                        Text("1H 快照 · 小周期沿用当小时的费率")
                            .help("跨交易所持仓加权，未统一结算间隔，数值可能与 CoinGlass 不同。")
                    } else {
                        HStack(spacing: 5) {
                            SecureField(access.hasKey ? "已配置，输入新 Key 替换" : "CoinGlass API Key", text: $draft)
                                .textFieldStyle(.roundedBorder)
                                .onSubmit(apply)
                            Button("应用", action: apply)
                                .disabled(draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                            if access.hasKey {
                                Button("清除") { access.use(""); draft = "" }
                            }
                        }
                        .controlSize(.small)
                        Text("仅本次运行有效 · 可用周期取决于 API 权限")
                    }
                }
                .font(.system(size: 10.5))
                .foregroundStyle(palette.textSecondary)
                .padding(.leading, 18)
            }
        }
        .onDisappear { draft = "" }
        .onChange(of: tab.overlayConfig.showWeightedFunding) { _, _ in draft = "" }
    }

    private func apply() {
        guard !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        access.use(draft)
        draft = ""
    }
}

import SwiftUI

struct MainTerminalView: View {
    @Environment(\.colorScheme) private var systemScheme
    var store: WorkspaceStore

    @State private var radar = MarketRadarSession()
    @State private var workspaceWidth: CGFloat = 1400
    @State private var plotWidth: CGFloat = 1000

    private var palette: TerminalPalette {
        TerminalPalette.resolve(store.themeMode, systemScheme: systemScheme, accent: store.accentPreset)
    }

    var body: some View {
        let tab = store.activeTab
        let showRadarButton = !radar.visible && !tab.blocksMarketRadar
        ZStack {
            WindowGlassBackdrop(mode: store.glassMode, palette: palette)

            VStack(spacing: 4) {
                TopToolbar(store: store, palette: palette)
                    .padding(.horizontal, 4)
                    .padding(.top, 2)

                HStack(spacing: 4) {
                    DrawingRail(store: store, palette: palette)
                        .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: AppRadius.panel)

                    VStack(spacing: 4) {
                        ZStack(alignment: .bottom) {
                            GeometryReader { geo in
                                DesktopCandleCanvas(
                                    symbol: tab.symbol,
                                    period: tab.effectivePeriod,
                                    bars: tab.visibleCandles,
                                    indicators: tab.indicators,
                                    cloudV19: tab.cloudV19,
                                    playbookModelsV1: tab.playbookModelsV1,
                                    playbookModels: tab.playbookModels,
                                    playbookModelsV3: tab.playbookModelsV3,
                                    orderSignalV3: tab.orderSignalV3,
                                    momentumV1: tab.momentumV1,
                                    spikeBurstV1: tab.spikeBurstV1,
                                    spikeBurstV9: tab.spikeBurstV9,
                                    spikeBurstV131: tab.spikeBurstV131,
                                    fanshenV1: tab.fanshenV1,
                                    stochastic: tab.stochastic,
                                    bybitFunding: tab.bybitFunding,
                                    indicatorSettings: store.indicatorSettings,
                                    candleStyle: store.candleStyle,
                                    defaultFibSettings: store.fibSettings,
                                    glassMode: store.effectiveCanvasGlassMode,
                                    pineResults: tab.pineResults,
                                    mondayLevels: tab.effectiveMondayLevels,
                                    historicalMondays: tab.effectiveHistoricalMondays,
                                    monthRanges: tab.effectiveMonthRanges,
                                    mergedMonthRanges: tab.cachedMergedMonthRanges,
                                    activeTrendline: tab.effectiveTrendline,
                                    trendlineStatus: tab.trendlineStatus,
                                    trendlineReason: tab.trendlineReason,
                                    isTrendlineFocusMode: tab.isTrendlineFocusMode,
                                    eventMarkers: tab.eventMarkers,
                                    paperTrades: store.paperOverlays(for: tab.symbol),
                                    priceAlerts: store.activePriceAlerts(for: tab.symbol),
                                    replayPayload: tab.replayPayload,
                                    drawings: tab.drawings,
                                    activeTool: store.activeDrawingTool,
                                    magnetMode: store.magnetMode,
                                    drawingsLocked: store.drawingsLocked,
                                    isLoadingMoreHistory: tab.repo.loadingMore || tab.barReplayBackwardLoading,
                                    isBarReplayActive: tab.barReplayActive,
                                    isReplayPicking: tab.barReplayPicking,
                                    isBarReplayLoading: tab.barReplayLoading,
                                    replayCutoffTime: tab.barReplayCutoffTime,
                                    symbolFlag: store.flagColor(for: tab.symbol),
                                    isKeyboardCaptureSuspended: store.hasModalOverlayOpen,
                                    invertTrackpadHorizontal: store.invertTrackpadHorizontal,
                                    config: Binding(
                                        get: { tab.overlayConfig },
                                        set: { tab.overlayConfig = $0; tab.recomputeIndicators() }
                                    ),
                                    controller: tab.controller,
                                    palette: palette,
                                    onCommitDrawing: { item in
                                        var committed = item
                                        if committed.type == .fib && committed.fibSettings == nil {
                                            committed.fibSettings = store.fibSettings
                                        }
                                        tab.addDrawing(committed)
                                        if !store.stayInDrawingMode {
                                            store.activeDrawingTool = .select
                                        }
                                    },
                                    onUpdateDrawing: { item, persist in
                                        tab.updateDrawing(item, persist: persist)
                                    },
                                    onDuplicateDrawing: { item in
                                        tab.duplicateDrawing(item)
                                    },
                                    onPersistDrawings: {
                                        tab.persistDrawings()
                                    },
                                    onSelectDrawing: { id in
                                        tab.controller.selectedDrawingId = id
                                    },
                                    onDeleteDrawing: { id in
                                        tab.deleteDrawing(id: id)
                                    },
                                    onClearDrawings: {
                                        tab.clearDrawings()
                                    },
                                    onRequestTextAnnotation: { pt in
                                        withAnimation(.spring(response: 0.2, dampingFraction: 0.9)) {
                                            store.textAnnotationDraft = TextAnnotationDraft(point: pt)
                                        }
                                    },
                                    onEditTextDrawing: { item in
                                        guard let pt = item.points.first else { return }
                                        withAnimation(.spring(response: 0.2, dampingFraction: 0.9)) {
                                            store.textAnnotationDraft = TextAnnotationDraft(
                                                point: pt,
                                                text: item.text ?? "",
                                                editingDrawingId: item.id
                                            )
                                        }
                                    },
                                    onAddPriceAlert: { price in
                                        withAnimation(.spring(response: 0.22, dampingFraction: 0.88)) {
                                            store.openPriceAlertCreator(symbol: tab.symbol, price: price)
                                        }
                                    },
                                    onUpdatePriceAlert: { id, price in
                                        Task { await store.updatePriceAlert(id: id, targetPrice: price) }
                                    },
                                    onDeletePriceAlert: { id in
                                        Task { await store.deletePriceAlert(id: id) }
                                    },
                                    onToggleFlag: {
                                        store.toggleFlag(for: tab.symbol)
                                    },
                                    onSetFlag: { color in
                                        store.setFlag(color, for: tab.symbol)
                                    },
                                    onTogglePineScript: { id in
                                        store.togglePineScript(id: id)
                                    },
                                    onEditPineScript: { id in
                                        withAnimation(.easeOut(duration: 0.16)) {
                                            store.openPineEditor(scriptId: id)
                                        }
                                    },
                                    onOpenIndicatorSettings: { target in
                                        withAnimation(.spring(response: 0.2, dampingFraction: 0.9)) {
                                            store.editingIndicatorTarget = target
                                        }
                                    },
                                    onOpenFibSettings: { drawingId in
                                        withAnimation(.spring(response: 0.2, dampingFraction: 0.9)) {
                                            store.editingFibDrawingId = drawingId
                                            store.showFibSettingsModal = true
                                        }
                                    },
                                    onOpenChartSettings: {
                                        withAnimation(.spring(response: 0.22, dampingFraction: 0.9)) {
                                            store.showChartSettingsModal = true
                                        }
                                    },
                                    onQuickPeriodDigit: { digit in
                                        withAnimation(.spring(response: 0.2, dampingFraction: 0.9)) {
                                            store.openQuickPeriodPicker(initialDigit: digit)
                                        }
                                    },
                                    onQuickScreenshot: {
                                        store.copyWindowSnapshotToClipboard()
                                    },
                                    onShortcutTool: { tool in
                                        store.selectDrawingTool(tool)
                                    },
                                    onEscapeTool: {
                                        if tab.barReplayPicking {
                                            tab.barReplayPicking = false
                                            if tab.replayPayload == nil {
                                                tab.exitBarReplay(pineScripts: store.pineScripts)
                                            }
                                            return
                                        }
                                        store.activeDrawingTool = .select
                                        tab.controller.draftDrawing = nil
                                    },
                                    onStepSymbol: { delta in
                                        store.stepActiveList(by: delta)
                                    },
                                    onQuickSymbolType: { ch in
                                        withAnimation(.spring(response: 0.22, dampingFraction: 0.88)) {
                                            store.openQuickSymbolPicker(initialText: ch)
                                        }
                                    },
                                    onLoadMoreHistory: {
                                        tab.loadOlderHistoryForCurrentView(pineScripts: store.pineScripts)
                                    },
                                    onReplayPeriodChange: { p in
                                        tab.setPeriod(p, pineScripts: store.pineScripts)
                                    },
                                    onExitReplay: {
                                        tab.exitReplay()
                                        tab.recomputePineScripts(store.pineScripts)
                                    },
                                    onStartStrategyAutoPlay: {
                                        tab.startStrategyTradeAutoPlay(pineScripts: store.pineScripts)
                                    },
                                    onPickReplayCutIndex: { idx in
                                        tab.commitBarReplayCut(at: idx, pineScripts: store.pineScripts)
                                    },
                                    onBarReplayTogglePlay: {
                                        tab.toggleBarReplayPlay(pineScripts: store.pineScripts)
                                    },
                                    onBarReplayStepForward: {
                                        tab.stepBarReplay(by: 1, pineScripts: store.pineScripts)
                                    },
                                    hudTrailingInset: showRadarButton ? MarketRadarToggle.size + 7 : 0
                                )
                                .overlay(alignment: .topTrailing) {
                                    if showRadarButton {
                                        MarketRadarToggle(radar: radar, store: store, palette: palette)
                                            .padding(.top, 9)
                                            .padding(.trailing, ChartLayoutMetrics.rightAxisWidth + 10)
                                    }
                                }
                                .onAppear { plotWidth = geo.size.width }
                                .onChange(of: geo.size.width) { _, w in plotWidth = w }
                            }

                            if store.showFavoritesToolbar && !store.favoriteDrawingTools.isEmpty {
                                VStack {
                                    FavoriteDrawingToolbar(store: store, palette: palette)
                                        .padding(.top, (tab.controller.selectedDrawingId == nil && tab.replayPayload == nil) ? 8 : 44)
                                    Spacer()
                                }
                                .transition(.opacity.combined(with: .scale(scale: 0.96, anchor: .top)))
                            }

                            if let noDataMsg = tab.barReplayNoDataMessage, tab.barReplayActive && !tab.barReplayLoading {
                                VStack(spacing: 6) {
                                    Text(noDataMsg)
                                        .font(.system(size: 13, weight: .semibold))
                                        .foregroundStyle(palette.textPrimary)
                                    Text("当前仍保持全局回放时点，切换其他币种即可继续回放")
                                        .font(.system(size: 11.5))
                                        .foregroundStyle(palette.textSecondary)
                                }
                                .padding(.horizontal, 18)
                                .padding(.vertical, 12)
                                .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: 9, isModal: true)
                                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .center)
                                .allowsHitTesting(false)
                            }

                            if tab.barReplayActive || tab.replayPayload != nil {
                                BarReplayControlBar(tab: tab, store: store, palette: palette)
                                    .padding(.bottom, ChartLayoutMetrics.bottomAxisHeight + 10)
                                    .transition(.move(edge: .bottom).combined(with: .opacity))
                            }

                            if tab.repo.loading || tab.repo.loadingMore || tab.barReplayLoading || tab.barReplayBackwardLoading {
                                VStack(spacing: 0) {
                                    CanvasTopLoadingHairline(accent: palette.accent)
                                    Spacer(minLength: 0)
                                }
                                .allowsHitTesting(false)
                                .transition(.opacity)
                            }
                        }
                        .glassPanel(
                            mode: store.glassMode,
                            palette: palette,
                            cornerRadius: AppRadius.panel,
                            useCanvasTint: true,
                            solidCanvasGuard: store.solidCanvasGuard
                        )
                        .animation(AppMotion.snappy, value: tab.barReplayActive)
                        .animation(AppMotion.snappy, value: store.showFavoritesToolbar)

                        if store.showPineEditor {
                            PineEditorDrawer(store: store, palette: palette)
                                .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: AppRadius.panel)
                                .transition(.move(edge: .bottom).combined(with: .opacity))
                        }

                        bottomStatusBar(tab)
                            .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: AppRadius.panel)
                    }
                    .animation(AppMotion.drawer, value: store.showPineEditor)
                    .onChange(of: tab.repo.candles.count) { _, _ in
                        if tab.symbol.uppercased() == "BTC-USDT-SWAP" && tab.effectivePeriod == .h1 {
                            store.ingestBtcBenchmarkH1(tab.repo.candles)
                        } else if tab.btcBenchmarkH1.isEmpty && !store.btcBenchmarkH1.isEmpty {
                            tab.btcBenchmarkH1 = store.btcBenchmarkH1
                        }
                        tab.recomputeIndicators()
                        tab.recomputePineScripts(store.pineScripts)
                        if let oldest = tab.repo.candles.first?.time {
                            tab.ensureH4Covers(timeSeconds: oldest)
                        }
                    }
                    .onChange(of: tab.repo.livePrice) { _, nextPrice in
                        store.recordLiveQuoteTick(symbol: tab.symbol, price: nextPrice)
                        tab.recomputeIndicators()
                        tab.recomputePineScripts(store.pineScripts)
                    }

                    if radar.visible && !tab.blocksMarketRadar {
                        MarketRadarPanel(radar: radar, store: store, palette: palette)
                            .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: AppRadius.panel)
                    }

                    // Keep the saved right dock state intact on narrow windows.
                    if !radar.visible || !store.rightSidebarVisible || workspaceWidth >= store.rightSidebarWidth + MarketRadarPanel.width + 546 {
                        SignalSidebar(store: store, palette: palette)
                            .environment(radar)
                    }
                }
                .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { workspaceWidth = $0 }
                .onChange(of: tab.blocksMarketRadar) { _, blocked in
                    if blocked { radar.close() }
                }
                .onDisappear { radar.close() }
                .padding(.horizontal, 4)
                .padding(.bottom, 4)
            }
            .ignoresSafeArea(.container, edges: .top)

            // Lightweight dismiss-on-outside-click overlays with crisp native animations
            if store.showSymbolPicker {
                SymbolPickerSheet(store: store, palette: palette, isPresented: Bindable(store).showSymbolPicker)
                    .transition(.opacity.combined(with: .scale(scale: 0.97)))
                    .zIndex(20)
            }

            if store.showQuickPeriodPicker {
                QuickPeriodOverlay(store: store, palette: palette)
                    .transition(.opacity.combined(with: .scale(scale: 0.96)))
                    .zIndex(22)
            }

            if store.showReplayDatePicker {
                ReplayDatePickerModal(tab: tab, store: store, palette: palette)
                    .transition(.opacity.combined(with: .scale(scale: 0.96)))
                    .zIndex(24)
            }

            if let draft = store.alertDraft {
                PriceAlertOverlay(store: store, draft: draft, palette: palette)
                    .transition(.opacity.combined(with: .scale(scale: 0.96)))
                    .zIndex(25)
            }

            if let textDraft = store.textAnnotationDraft {
                TextAnnotationModal(store: store, draft: textDraft, palette: palette)
                    .transition(.opacity.combined(with: .scale(scale: 0.96)))
                    .zIndex(26)
            }

            if let indTarget = store.editingIndicatorTarget {
                IndicatorSettingsModal(store: store, target: indTarget, palette: palette)
                    .transition(.opacity.combined(with: .scale(scale: 0.96)))
                    .zIndex(27)
            }

            if store.showFibSettingsModal {
                FibSettingsModal(store: store, drawingId: store.editingFibDrawingId, palette: palette)
                    .transition(.opacity.combined(with: .scale(scale: 0.96)))
                    .zIndex(28)
            }

            if store.showChartSettingsModal {
                ChartSettingsModal(store: store, palette: palette)
                    .transition(.opacity.combined(with: .scale(scale: 0.96)))
                    .zIndex(28.5)
            }

            if store.showNotificationSettings {
                NotificationProfileModal(store: store, palette: palette)
                    .transition(.opacity.combined(with: .scale(scale: 0.96)))
                    .zIndex(29)
            }

            if store.showCreateListModal || store.renamingCustomListId != nil {
                CustomListNameModal(store: store, renamingListId: store.renamingCustomListId, palette: palette)
                    .transition(.opacity.combined(with: .scale(scale: 0.96)))
                    .zIndex(29)
            }

            if store.showBookletSheet {
                StrategyBookletSheet(store: store, palette: palette, isPresented: Bindable(store).showBookletSheet)
                    .transition(.opacity.combined(with: .scale(scale: 0.97)))
                    .zIndex(30)
            }

            if let toast = store.toastMessage {
                let isWarn = toast.contains("失败") || toast.contains("不可用") || toast.contains("未连接") || toast.contains("无法")
                let isDone = toast.contains("已") || toast.contains("✓") || toast.contains("成功") || toast.contains("复制")
                let iconName = isWarn ? "exclamationmark.triangle.fill" : (isDone ? "checkmark.circle.fill" : "sparkles")
                let iconColor = isWarn ? palette.warn : (isDone ? palette.bull : palette.accent)
                VStack {
                    HStack(spacing: 7) {
                        Image(systemName: iconName)
                            .font(.system(size: 12, weight: .semibold))
                            .foregroundStyle(iconColor)
                        Text(toast)
                            .font(AppFont.caption(.medium))
                            .foregroundStyle(palette.textPrimary)
                            .lineLimit(1)
                    }
                    .padding(.horizontal, 13)
                    .padding(.vertical, 7)
                    .background {
                        ZStack {
                            if store.glassMode.isTranslucent {
                                VisualEffectBlur(
                                    material: palette.darkChrome ? .hudWindow : .popover,
                                    blendingMode: .withinWindow,
                                    isEmphasized: true
                                )
                            }
                            palette.chromeBg.opacity(store.glassMode.isTranslucent ? 0.78 : 0.96)
                        }
                    }
                    .clipShape(Capsule())
                    .overlay(
                        Capsule()
                            .stroke(palette.darkChrome ? Color.white.opacity(0.16) : palette.hairline, lineWidth: 0.9)
                    )
                    .proPopoverShadow(dark: palette.darkChrome, elevated: false)
                    .padding(.top, 48)
                    Spacer()
                }
                .allowsHitTesting(false)
                .transition(.move(edge: .top).combined(with: .opacity))
                .zIndex(40)
            }

            if store.globalSpikeAlarm.shouldShowMinimizedPill {
                VStack {
                    GlobalSpikeMinimizedBanner(store: store, palette: palette)
                        .padding(.top, 46)
                    Spacer()
                }
                .transition(.move(edge: .top).combined(with: .opacity))
                .zIndex(45)
            }
        }
        .animation(AppMotion.snappy, value: store.globalSpikeAlarm.shouldShowMinimizedPill)
        .onChange(of: store.globalSpikeAlarm.shouldPresentOverlay) { _, shouldShow in
            GlobalAlarmFullscreenPresenter.shared.sync(presented: shouldShow, store: store, palette: palette)
        }
        .onChange(of: store.globalSpikeAlarm.effectiveSelection) { _, _ in
            if store.globalSpikeAlarm.shouldPresentOverlay {
                GlobalAlarmFullscreenPresenter.shared.sync(presented: true, store: store, palette: palette)
            }
        }
        .animation(AppMotion.sheet, value: store.showSymbolPicker)
        .animation(AppMotion.sheet, value: store.showQuickPeriodPicker)
        .animation(AppMotion.sheet, value: store.showReplayDatePicker)
        .animation(AppMotion.sheet, value: store.alertDraft != nil)
        .animation(AppMotion.sheet, value: store.textAnnotationDraft != nil)
        .animation(AppMotion.sheet, value: store.editingIndicatorTarget != nil)
        .animation(AppMotion.sheet, value: store.showFibSettingsModal)
        .animation(AppMotion.sheet, value: store.showChartSettingsModal)
        .animation(AppMotion.sheet, value: store.showNotificationSettings)
        .animation(AppMotion.sheet, value: store.showCreateListModal || store.renamingCustomListId != nil)
        .animation(AppMotion.sheet, value: store.showBookletSheet)
        .animation(AppMotion.snappy, value: store.toastMessage)
        .onAppear {
            store.start()
            store.recomputeAllTabsPine()
        }
    }

    private func bottomStatusBar(_ tab: ChartTabState) -> some View {
        let activeBars = tab.visibleCandles
        let activePeriod = tab.effectivePeriod

        return HStack(spacing: 4) {
            ForEach(ChartTimePreset.allCases) { preset in
                TimePresetButton(title: preset.rawValue, palette: palette) {
                    let chartWidth = max(120, plotWidth - ChartLayoutMetrics.rightAxisWidth)
                    tab.controller.applyPreset(preset, bars: activeBars, period: activePeriod, plotWidth: chartWidth)
                    if tab.replayPayload == nil && !tab.barReplayActive, let latestTime = activeBars.last?.time {
                        if let sec = preset.seconds {
                            tab.repo.ensureCovers(timeSeconds: latestTime - sec, maxPages: 12)
                        } else {
                            // "全部": pull deeper historical pages so left side fills seamlessly
                            tab.repo.ensureCovers(timeSeconds: latestTime - 3 * 365 * 86_400, maxPages: 12)
                        }
                    }
                }
            }

            Rectangle().fill(palette.hairline).frame(width: 1, height: 12).padding(.horizontal, 4)

            Button {
                withAnimation(.easeOut(duration: 0.16)) {
                    store.showPineEditor.toggle()
                }
            } label: {
                HStack(spacing: 4) {
                    Image(systemName: "curlybraces")
                        .font(.system(size: 10.5, weight: .regular))
                    Text("Pine 编辑器")
                        .font(.system(size: 11.5, weight: store.showPineEditor ? .medium : .regular))
                    if store.enabledPineCount > 0 {
                        Text("\(store.enabledPineCount)")
                            .font(.system(size: 10, weight: .regular))
                            .monospacedDigit()
                            .foregroundStyle(palette.bull)
                    }
                }
                .foregroundStyle(store.showPineEditor ? palette.textPrimary : palette.textSecondary)
                .padding(.horizontal, 7)
                .padding(.vertical, 3)
                .background(store.showPineEditor ? palette.controlActiveBg : Color.clear)
                .clipShape(RoundedRectangle(cornerRadius: 4))
            }
            .buttonStyle(.plain)
            .fastTooltip("打开 / 收起自定义 Pine 编辑器", edge: .top, darkChrome: palette.darkChrome)

            Spacer()

            if let err = tab.replayError ?? tab.repo.error ?? store.feedError {
                Text(err)
                    .font(.system(size: 11, weight: .regular))
                    .foregroundStyle(palette.warn)
            }

            HStack(spacing: 5) {
                Circle()
                    .fill(tab.barReplayActive ? palette.accent : (tab.repo.wsConnected ? palette.bull : palette.warn))
                    .frame(width: 6, height: 6)
                Text(
                    tab.replayPayload != nil
                        ? "\(tab.replayPayload?.source ?? "历史") 策略回放"
                        : (tab.barReplayActive ? "K 线回放中" : (tab.repo.wsConnected ? "OKX 实时流" : "轮询兜底"))
                )
                    .font(.system(size: 11, weight: .regular))
                    .foregroundStyle(palette.textSecondary)
            }

            Rectangle().fill(palette.hairline).frame(width: 1, height: 12)

            if store.isAppActive {
                TimelineView(.periodic(from: .now, by: 1.0)) { _ in
                    Text("\(PriceFormatter.shanghaiClockNow()) UTC+8")
                        .font(.system(size: 11, weight: .regular))
                        .monospacedDigit()
                        .foregroundStyle(palette.textSecondary)
                }
            } else {
                Text("\(PriceFormatter.shanghaiClockNow()) UTC+8")
                    .font(.system(size: 11, weight: .regular))
                    .monospacedDigit()
                    .foregroundStyle(palette.textSecondary)
            }
        }
        .padding(.horizontal, 10)
        .frame(height: 28)
        .background(store.glassMode.isTranslucent ? Color.clear : palette.chromeBg)
    }
}

private struct TimePresetButton: View {
    let title: String
    let palette: TerminalPalette
    let action: () -> Void

    @State private var isHovered = false

    var body: some View {
        Button(action: action) {
            Text(title)
                .font(AppFont.caption(.regular))
                .foregroundStyle(isHovered ? palette.textPrimary : palette.textSecondary)
                .padding(.horizontal, 7)
                .padding(.vertical, 3)
                .background(isHovered ? palette.rowHoverBg : Color.clear)
                .clipShape(RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous))
        }
        .buttonStyle(TactileButtonStyle())
        .onHover { isHovered = $0 }
    }
}

/// Non-blocking 1.5px luminous progress bar along the top edge of the chart canvas (mounted only while loading).
private struct CanvasTopLoadingHairline: View {
    let accent: Color
    @State private var sweepPhase: CGFloat = -0.35

    var body: some View {
        GeometryReader { geo in
            let w = max(1, geo.size.width)
            ZStack(alignment: .leading) {
                accent.opacity(0.14)
                LinearGradient(
                    colors: [.clear, accent.opacity(0.95), accent, .clear],
                    startPoint: .leading,
                    endPoint: .trailing
                )
                .frame(width: max(90, w * 0.28))
                .offset(x: sweepPhase * w)
            }
            .onAppear {
                guard !AppMotion.prefersReducedMotion else { return }
                withAnimation(.linear(duration: 1.05).repeatForever(autoreverses: false)) {
                    sweepPhase = 1.1
                }
            }
        }
        .frame(height: 1.75)
        .clipped()
    }
}

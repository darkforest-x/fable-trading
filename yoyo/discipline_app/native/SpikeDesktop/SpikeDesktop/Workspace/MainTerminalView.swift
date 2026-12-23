import SwiftUI

private struct ChartRefreshKey: Equatable {
    let tab: UUID
    let count: Int
    let price: Double?
    let confirmed: Bool?
    let historyRevision: UInt64
    let windowID: UUID?

    @MainActor init(_ state: ChartTabState) {
        tab = state.id
        let window = state.controller.historyWindow
        windowID = window?.id
        count = window?.bars.count ?? state.repo.candles.count
        price = window == nil ? state.repo.livePrice : nil
        confirmed = window == nil ? state.repo.candles.last?.confirmed : nil
        historyRevision = window == nil ? state.repo.historyRevision : 0
    }
}

struct MainTerminalView: View {
    @Environment(\.colorScheme) private var systemScheme
    var store: WorkspaceStore

    @AppStorage(AppDensity.storageKey) private var densityRaw = AppDensity.standard.rawValue
    private var density: AppDensity { AppDensity(rawValue: densityRaw) ?? .standard }
    @State private var radar = MarketRadarSession()
    @State private var fundingFeed = WeightedFundingFeed()
    @State private var workspaceWidth: CGFloat = 1400
    @State private var plotWidth: CGFloat = 1000

    private var palette: TerminalPalette {
        TerminalPalette.resolve(store.themeMode, systemScheme: systemScheme, accent: store.accentPreset)
    }

    var body: some View {
        let tab = store.activeTab
        let paperContext = store.paperChartContext
        let showRadarButton = store.orderSession == nil && !radar.visible && !tab.blocksMarketRadar
        let fundingQuery = tab.weightedFundingQuery(source: tab.overlayConfig.activeFundingSource,
                                                    access: WeightedFundingAccess.shared)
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
                                    playbookSnapshot: tab.chartPlaybookSnapshot,
                                    playbookV7Snapshot: tab.playbookModelsV7,
                                    momentumV1: tab.momentumV1,
                                    spikeBurstV1: tab.spikeBurstV1,
                                    spikeBurstV9: tab.spikeBurstV9,
                                    spikeBurstV131: tab.spikeBurstV131,
                                    fanshenV1: tab.fanshenV1,
                                    stochastic: tab.stochastic,
                                    weightedFunding: fundingFeed.history(for: fundingQuery),
                                    indicatorSettings: store.indicatorSettings,
                                    candleStyle: store.candleStyle,
                                    defaultFibSettings: store.fibSettings,
                                    glassMode: store.effectiveCanvasGlassMode,
                                    mondayLevels: tab.effectiveMondayLevels,
                                    historicalMondays: tab.effectiveHistoricalMondays,
                                    monthRanges: tab.effectiveMonthRanges,
                                    mergedMonthRanges: tab.cachedMergedMonthRanges,
                                    structureRanges: tab.displayedStructureRanges,
                                    structurePinned: tab.pinnedStructureID != nil,
                                    onPinStructure: { tab.pinnedStructureID = $0 },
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
                                    isKeyboardCaptureSuspended: store.hasModalOverlayOpen || store.orderSession != nil,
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
                                                tab.exitBarReplay()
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
                                        tab.loadOlderHistoryForCurrentView()
                                    },
                                    onReplayPeriodChange: { p in
                                        tab.setPeriod(p)
                                    },
                                    onExitReplay: {
                                        tab.exitReplay()
                                    },
                                    onStartStrategyAutoPlay: {
                                        tab.startStrategyTradeAutoPlay()
                                    },
                                    onPickReplayCutIndex: { idx in
                                        tab.commitBarReplayCut(at: idx)
                                    },
                                    onBarReplayTogglePlay: {
                                        tab.toggleBarReplayPlay()
                                    },
                                    onBarReplayStepForward: {
                                        tab.stepBarReplay(by: 1)
                                    },
                                    hudTrailingInset: showRadarButton ? MarketRadarToggle.size + 7 : 0,
                                    tradeWorkspace: store.orderContext == nil ? nil : store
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
                                GeometryReader { geometry in
                                    let layout = ChartLayoutMetrics(size: geometry.size, subPaneSpecs: tab.overlayConfig.activeSubPaneSpecs)
                                    BarReplayControlBar(tab: tab, store: store, palette: palette)
                                        .frame(maxWidth: .infinity, alignment: .center)
                                        .frame(height: max(0, layout.plotRect.maxY - 10), alignment: .bottom)
                                }
                                .transition(.move(edge: .bottom).combined(with: .opacity))
                            }

                            if tab.repo.loading || tab.repo.loadingMore || tab.barReplayLoading || tab.barReplayBackwardLoading || tab.controller.restoringHistory {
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

                        bottomStatusBar(tab)
                            .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: AppRadius.panel)
                    }
                    .onChange(of: ChartRefreshKey(tab)) { old, new in
                        tab.recomputeIndicators()
                        guard new.windowID == nil, old.count != new.count || old.tab != new.tab || old.historyRevision != new.historyRevision || old.windowID != nil else { return }
                        if tab.symbol.uppercased() == "BTC-USDT-SWAP" && tab.effectivePeriod == .h1 {
                            store.ingestBtcBenchmarkH1(tab.repo.candles)
                        } else if tab.btcBenchmarkH1.isEmpty && !store.btcBenchmarkH1.isEmpty {
                            tab.btcBenchmarkH1 = store.btcBenchmarkH1
                        }
                        if let oldest = tab.repo.candles.first?.time {
                            tab.ensureH4Covers(timeSeconds: oldest)
                        }
                    }
                    .onChange(of: tab.repo.livePrice) { _, nextPrice in
                        // Disk and memory previews are for drawing only, never alert samples.
                        if tab.repo.hasLiveUpdate, tab.repo.activeSymbol == tab.symbol, !tab.repo.isPaused {
                            store.recordLiveQuoteTick(symbol: tab.symbol, price: nextPrice)
                        }
                    }

                    if let session = store.orderSession, session.tabID == tab.id,
                       session.symbol == tab.symbol, store.orderContext != nil {
                        DesktopOrderPanel(session: session, store: store, palette: palette)
                            .id(ObjectIdentifier(session))
                            .frame(width: min(368, max(335, workspaceWidth - 610)))
                            .layoutPriority(1)
                    } else {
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
                }
                .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { workspaceWidth = $0 }
                .task(id: paperContext) { await store.paperChart.follow(paperContext) }
                .onChange(of: store.orderContext) { _, _ in
                    store.orderSession = nil
                }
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

            if let mode = store.chartDatePicker {
                ReplayDatePickerModal(tab: tab, store: store, palette: palette, mode: mode)
                    .id(tab.id)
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
        .environment(\.appDensity, density)
        .font(.system(size: density.primaryFontSize))
        .task(id: fundingQuery) {
            await fundingFeed.follow(fundingQuery, access: WeightedFundingAccess.shared)
        }
        .task(id: tab.controller.restoringHistory ? "\(tab.id)-\(tab.controller.focusToken)" : nil) {
            guard tab.controller.restoringHistory, let target = tab.controller.historyTime else { return }
            let moved = await tab.jumpToTime(target)
            if !moved, !Task.isCancelled, tab.controller.restoringHistory {
                tab.controller.resetToLatest()
                store.showToast("该周期没有对应的历史 K 线，已返回最新行情")
            }
        }
        .task(id: "\(tab.id)-\(tab.symbol)-\(tab.period.rawValue)") {
            guard ProcessInfo.processInfo.environment["XCTestConfigurationFilePath"] == nil else { return }
            do { try await Task.sleep(for: .milliseconds(180)) } catch { return }
            store.prewarmNeighbours()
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
        .animation(AppMotion.sheet, value: store.chartDatePicker)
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
        }
    }

    private func bottomStatusBar(_ tab: ChartTabState) -> some View {
        let activeBars = tab.controller.historyWindow == nil ? tab.visibleCandles : tab.repo.candles
        let activePeriod = tab.effectivePeriod
        let restoring = tab.controller.restoringHistory
        let viewingHistory = tab.canJumpToTime && (tab.controller.historyWindow != nil || tab.controller.historyTime != nil)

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
                store.chartDatePicker = .history
            } label: {
                Image(systemName: "calendar.badge.clock")
                    .font(.system(size: 13, weight: .medium))
                    .foregroundStyle(store.chartDatePicker == .history ? palette.accent : palette.textSecondary)
                    .frame(width: 28, height: 22)
                    .background(store.chartDatePicker == .history ? palette.controlActiveBg : Color.clear,
                                in: RoundedRectangle(cornerRadius: AppRadius.pill))
                    .contentShape(Rectangle())
            }
            .buttonStyle(TactileButtonStyle())
            .accessibilityIdentifier("chart.jumpToTime")
            .accessibilityLabel("跳转到时间")
            .disabled(!tab.canJumpToTime || restoring)
            .fastTooltip(restoring ? "正在定位历史行情" : (tab.canJumpToTime ? "跳转到时间 (UTC+8)" : "退出回放后可跳转到时间"),
                         edge: .top, darkChrome: palette.darkChrome)

            Spacer()

            DataStatusButton(store: store, palette: palette)

            if let err = tab.replayError ?? tab.repo.error ?? store.feedError {
                Text(err)
                    .font(.system(size: 11, weight: .regular))
                    .foregroundStyle(palette.warn)
            }

            HStack(spacing: 5) {
                Circle()
                    .fill(viewingHistory || tab.barReplayActive ? palette.accent : (tab.repo.wsConnected ? palette.bull : palette.warn))
                    .frame(width: 6, height: 6)
                Text(viewingHistory ? "OKX 历史行情" :
                    tab.replayPayload != nil ? "\(tab.replayPayload?.source ?? "历史") 策略回放" :
                    tab.barReplayActive ? "K 线回放中" : (tab.repo.wsConnected ? "OKX 实时流" : "轮询兜底"))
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

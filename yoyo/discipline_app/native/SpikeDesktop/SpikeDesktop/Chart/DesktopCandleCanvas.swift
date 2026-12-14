import AppKit
import SwiftUI

struct ChartOverlayConfig: Equatable, Codable {
    var showGrid: Bool = false
    var showMonthFib: Bool = true
    var showMondayFib: Bool = true
    var showInternalFib: Bool = false
    var showCloud: Bool = true
    var showV19Plans: Bool = true
    var showV19Markers: Bool = true
    var showV19KeyCandles: Bool = false
    var useV19CandlePalette: Bool = true
    var showPlaybookModelsV3: Bool = true
    var showPlaybookModels: Bool = false
    var showPlaybookModelsV1: Bool = false
    var playbookHudCollapsed: Bool = false
    var showAverages: Bool = false
    var showOrderSignalV3: Bool = false
    var showMomentumV1: Bool = false
    var showSpikeBurstV1: Bool = false
    var showSpikeBurstV9: Bool = false
    var showSpikeBurstV131: Bool = false
    var showFanshenV1: Bool = false
    var showStochastic: Bool = false
    var showBybitFunding: Bool = false
    var showTrendline: Bool = true
    var showVolume: Bool = false
    var showPaperTrades: Bool = false
    var showDrawings: Bool = true
    var hollowBullCandles: Bool = false
    var indicatorsExpanded: Bool = true

    /// User-resized heights for active sub-panes (default height when absent).
    var subPaneHeights: [ChartSubPaneKind: CGFloat] = [:]
    /// Sub-panes whose body is temporarily hidden via eye toggle (pane stays collapsed/dimmed or hidden cleanly).
    var hiddenSubPanes: Set<ChartSubPaneKind> = []

    var activeSubPaneSpecs: [(kind: ChartSubPaneKind, height: CGFloat)] {
        var specs: [(ChartSubPaneKind, CGFloat)] = []
        if showSpikeBurstV131 {
            specs.append((.spikeBurstV131, subPaneHeights[.spikeBurstV131] ?? ChartSubPaneKind.spikeBurstV131.defaultHeight))
        }
        if showSpikeBurstV9 {
            specs.append((.spikeBurstV9, subPaneHeights[.spikeBurstV9] ?? ChartSubPaneKind.spikeBurstV9.defaultHeight))
        }
        if showSpikeBurstV1 {
            specs.append((.spikeBurstV1, subPaneHeights[.spikeBurstV1] ?? ChartSubPaneKind.spikeBurstV1.defaultHeight))
        }
        if showFanshenV1 {
            specs.append((.fanshenV1, subPaneHeights[.fanshenV1] ?? ChartSubPaneKind.fanshenV1.defaultHeight))
        }
        if showStochastic {
            specs.append((.stochastic, subPaneHeights[.stochastic] ?? ChartSubPaneKind.stochastic.defaultHeight))
        }
        if showBybitFunding {
            specs.append((.bybitFunding, subPaneHeights[.bybitFunding] ?? ChartSubPaneKind.bybitFunding.defaultHeight))
        }
        return specs
    }

    mutating func disableSubPane(_ kind: ChartSubPaneKind) {
        switch kind {
        case .spikeBurstV131: showSpikeBurstV131 = false
        case .spikeBurstV9: showSpikeBurstV9 = false
        case .spikeBurstV1: showSpikeBurstV1 = false
        case .fanshenV1: showFanshenV1 = false
        case .stochastic: showStochastic = false
        case .bybitFunding: showBybitFunding = false
        }
        hiddenSubPanes.remove(kind)
    }
}

struct ChartEventMarker: Equatable, Identifiable {
    let id: String
    let time: Double
    let price: Double
    let title: String
    let bullish: Bool
    let highlight: Bool
}

struct PaperOverlayTrade: Equatable, Identifiable {
    let id: Int
    let symbol: String
    let side: Int
    let entry: Double
    let target: Double?
    let stop: Double?
    let entryTime: Double
    let exitTime: Double?
    let exitPrice: Double?
    let pnl: Double?
    let netBp: Double?
    let reason: String?
    let pnlText: String?
    let isSelected: Bool

    init(
        id: Int,
        symbol: String,
        side: Int,
        entry: Double,
        target: Double?,
        stop: Double?,
        entryTime: Double,
        exitTime: Double?,
        exitPrice: Double?,
        pnl: Double? = nil,
        netBp: Double? = nil,
        reason: String? = nil,
        pnlText: String? = nil,
        isSelected: Bool = false
    ) {
        self.id = id
        self.symbol = symbol
        self.side = side
        self.entry = entry
        self.target = target
        self.stop = stop
        self.entryTime = entryTime
        self.exitTime = exitTime
        self.exitPrice = exitPrice
        self.pnl = pnl
        self.netBp = netBp
        self.reason = reason
        self.pnlText = pnlText
        self.isSelected = isSelected
    }
}

struct DrawingEditSession {
    let drawingId: String
    let part: DrawingHitTest.HitPart
    let initialPoints: [DrawingPoint]
    let anchorTime: Double
    let anchorPrice: Double
}

@MainActor @Observable
final class ChartCanvasController {
    var spacing: CGFloat = 10.0
    var rightOffsetBars: CGFloat = ChartLayoutMetrics.defaultRightPadBars
    var autoScale: Bool = true
    var isLogScale: Bool = false
    var manualDomain: ChartPriceDomain? = nil
    var yZoom: Double = 1.0
    var yShift: Double = 0.0

    var hoverPoint: CGPoint?
    var hoverModifiers: NSEvent.ModifierFlags = []
    var hoveredDrawingId: String?
    var hoveredAlertId: Int?
    var draggingAlert: (id: Int, previewPrice: Double)?
    var magnetIndicator: MagnetSnapResult?
    var glide: ChartGlide?

    var draftDrawing: (type: DrawingToolType, points: [DrawingPoint])?
    var selectedDrawingId: String?
    var editingSession: DrawingEditSession?
    var quickMeasure: (start: DrawingPoint, end: DrawingPoint)?
    var hasInitializedFit: Bool = false

    var focusTimestamp: Double?
    var pendingFocus = false
    var focusToken: Int = 0

    func setFocus(time: Double) {
        focusTimestamp = time
        pendingFocus = true
        hasInitializedFit = false
        focusToken &+= 1
    }

    func markNeedsResetToLatest() {
        focusTimestamp = nil
        pendingFocus = false
        hasInitializedFit = false
        glide = nil
        resetAutoScale()
        rightOffsetBars = ChartLayoutMetrics.defaultRightPadBars
        focusToken &+= 1
    }

    func resetAutoScale() {
        autoScale = true
        manualDomain = nil
        yZoom = 1.0
        yShift = 0.0
    }

    func resetToLatest(plotWidth: CGFloat? = nil, barCount: Int = 0) {
        glide = nil
        focusTimestamp = nil
        pendingFocus = false
        resetAutoScale()
        if let plotWidth, plotWidth > 120 {
            let targetBars = CGFloat(min(max(60, barCount > 0 ? barCount : 120), 125))
            spacing = min(18, max(5.5, plotWidth / targetBars))
        }
        rightOffsetBars = ChartLayoutMetrics.defaultRightPadBars
    }

    func jumpToLatestKeepingSpacing() {
        let target = ChartLayoutMetrics.defaultRightPadBars
        if let g = ChartGlide.easeTo(from: rightOffsetBars, to: target, duration: 0.30) {
            glide = g
        } else {
            glide = nil
            rightOffsetBars = target
        }
    }

    func resetSpacingDefault() {
        glide = nil
        spacing = 10.0
    }

    func isScrolledAwayFromLatest() -> Bool {
        rightOffsetBars < -14.0
    }

    func applyPreset(_ preset: ChartTimePreset, bars: [Candle], period: CandlePeriod, plotWidth: CGFloat) {
        guard !bars.isEmpty, plotWidth > 40 else { return }
        glide = nil
        focusTimestamp = nil
        pendingFocus = false
        resetAutoScale()
        let targetBars: CGFloat
        if let sec = preset.seconds {
            targetBars = max(20, CGFloat(sec / period.seconds))
        } else {
            targetBars = CGFloat(bars.count)
        }
        spacing = min(ChartLayoutMetrics.maxSpacing, max(ChartLayoutMetrics.minSpacing, plotWidth / targetBars))
        rightOffsetBars = ChartLayoutMetrics.defaultRightPadBars
    }

    /// Positions the viewport cleanly so `time` is in optimal view without ever pushing latest bars off-screen.
    /// Remember: `rightBarPos = totalSpanBars + rightOffsetBars`, so `rightOffsetBars = desiredRightPos - totalSpanBars`.
    func focusOn(time: Double, bars: [Candle], period: CandlePeriod, plotWidth: CGFloat) {
        guard let first = bars.first?.time, let last = bars.last?.time, plotWidth > 40 else { return }
        glide = nil
        resetAutoScale()
        spacing = max(6.5, min(14.0, plotWidth / 96.0))
        let totalSpanBars = CGFloat((last - first) / period.seconds)
        let targetPos = CGFloat((time - first) / period.seconds)
        let visibleBars = plotWidth / spacing

        // If the event happened recently (within 58% of screen width from latest bar), anchor cleanly to latest bars
        // so both the signal and the live rightmost market action are immediately visible together.
        let barsFromLatest = totalSpanBars - targetPos
        if barsFromLatest <= visibleBars * 0.58 {
            rightOffsetBars = ChartLayoutMetrics.defaultRightPadBars
            return
        }

        // For older historical events, frame the event ~35% from the right edge.
        let desiredRightPos = targetPos + visibleBars * 0.35
        let desiredOffset = desiredRightPos - totalSpanBars
        rightOffsetBars = ChartPanMath.clampOffset(
            desiredOffset,
            spacing: spacing,
            barCount: bars.count,
            plotWidth: plotWidth
        )
    }

    func fitReplayRange(entryMs: Double, exitMs: Double, bars: [Candle], period: CandlePeriod, plotWidth: CGFloat) {
        guard let first = bars.first?.time, let last = bars.last?.time, plotWidth > 60 else { return }
        glide = nil
        resetAutoScale()
        let tEntry = entryMs / 1000.0
        let tExit = max(tEntry, exitMs / 1000.0)
        let spanBars = max(20.0, (tExit - tEntry) / period.seconds + 32.0)
        spacing = min(22.0, max(3.0, plotWidth / CGFloat(spanBars)))
        let totalSpanBars = CGFloat((last - first) / period.seconds)
        let exitPos = CGFloat((tExit - first) / period.seconds)
        let desiredRightPos = exitPos + 14.0
        rightOffsetBars = ChartPanMath.clampOffset(
            desiredRightPos - totalSpanBars,
            spacing: spacing,
            barCount: bars.count,
            plotWidth: plotWidth
        )
    }
}

struct DesktopCandleCanvas: View {
    @Environment(\.displayScale) private var displayScale
    var effectiveDisplayScale: CGFloat { displayScale }
    let symbol: String
    let period: CandlePeriod
    let bars: [Candle]
    let indicators: ComputedIndicators
    let cloudV19: SpikeCloudV19Snapshot
    let playbookModelsV1: PlaybookModelSnapshot
    let playbookModels: PlaybookModelSnapshot
    let playbookModelsV3: PlaybookModelV3Snapshot
    let orderSignalV3: OrderSignalV3Snapshot
    let momentumV1: MomentumV1Snapshot
    let spikeBurstV1: SpikeBurstV1Snapshot
    let spikeBurstV9: SpikeBurstV9Snapshot
    let spikeBurstV131: SpikeBurstV131Snapshot
    let fanshenV1: FanshenV1Snapshot
    let stochastic: StochasticSnapshot
    let bybitFunding: BybitFundingSnapshot
    let indicatorSettings: IndicatorSettings
    let candleStyle: CandleStyleSettings
    let defaultFibSettings: FibRetracementSettings
    let glassMode: GlassAppearanceMode
    let pineResults: [PineEvaluationResult]
    let mondayLevels: MondayLevelsPayload?
    let historicalMondays: [MondayLevelsPayload]
    let monthRanges: [MonthFirstWeekRange]
    let mergedMonthRanges: [MonthFirstWeekRange]
    let activeTrendline: TrendlineSegment?
    let trendlineStatus: String?
    let trendlineReason: String?
    let isTrendlineFocusMode: Bool
    let eventMarkers: [ChartEventMarker]
    let paperTrades: [PaperOverlayTrade]
    let priceAlerts: [PriceAlertItem]
    let replayPayload: StrategyBacktestCandlesPayload?
    let drawings: [ChartDrawingItem]
    let activeTool: DrawingToolType
    let magnetMode: MagnetMode
    let drawingsLocked: Bool
    let isLoadingMoreHistory: Bool
    let isBarReplayActive: Bool
    let isReplayPicking: Bool
    let isBarReplayLoading: Bool
    let replayCutoffTime: Double?
    let symbolFlag: SymbolFlagColor?
    let isKeyboardCaptureSuspended: Bool
    let invertTrackpadHorizontal: Bool
    var config: Binding<ChartOverlayConfig>
    var controller: ChartCanvasController
    let palette: TerminalPalette

    var onCommitDrawing: (ChartDrawingItem) -> Void
    var onUpdateDrawing: (ChartDrawingItem, Bool) -> Void
    var onDuplicateDrawing: (ChartDrawingItem) -> Void
    var onPersistDrawings: () -> Void
    var onSelectDrawing: (String?) -> Void
    var onDeleteDrawing: (String?) -> Void
    var onClearDrawings: () -> Void
    var onRequestTextAnnotation: (DrawingPoint) -> Void
    var onEditTextDrawing: (ChartDrawingItem) -> Void
    var onAddPriceAlert: (Double) -> Void
    var onUpdatePriceAlert: (Int, Double) -> Void
    var onDeletePriceAlert: (Int) -> Void
    var onToggleFlag: () -> Void
    var onSetFlag: (SymbolFlagColor?) -> Void
    var onTogglePineScript: (String) -> Void
    var onEditPineScript: (String) -> Void
    var onOpenIndicatorSettings: (IndicatorSettingsTarget) -> Void
    var onOpenFibSettings: (String?) -> Void
    var onOpenChartSettings: () -> Void
    var onQuickPeriodDigit: (String) -> Void
    var onQuickScreenshot: () -> Void
    var onShortcutTool: (DrawingToolType) -> Void
    var onEscapeTool: () -> Void
    var onStepSymbol: (Int) -> Void
    var onQuickSymbolType: (String) -> Void
    var onLoadMoreHistory: () -> Void
    var onReplayPeriodChange: (CandlePeriod) -> Void
    var onExitReplay: () -> Void
    var onStartStrategyAutoPlay: () -> Void
    var onPickReplayCutIndex: (Int) -> Void
    var onBarReplayTogglePlay: () -> Void
    var onBarReplayStepForward: () -> Void
    var hudTrailingInset: CGFloat = 0

    @State var lastPlotSize: CGSize = .zero

    var activeBars: [Candle] {
        bars
    }

    var activePeriod: CandlePeriod {
        if let replay = replayPayload, let p = CandlePeriod(rawValue: replay.bar) {
            return p
        }
        return period
    }

    var selectedDrawing: ChartDrawingItem? {
        guard replayPayload == nil, !drawingsLocked, let id = controller.selectedDrawingId else { return nil }
        return drawings.first { $0.id == id }
    }

    var body: some View {
        GeometryReader { geo in
            let subSpecs = config.wrappedValue.activeSubPaneSpecs
            let metrics = ChartLayoutMetrics(size: geo.size, subPaneSpecs: subSpecs)
            let baseOffset = controller.glide == nil ? controller.rightOffsetBars : controller.rightOffsetBars
            let legendMapper = buildMapper(metrics: metrics, rightOffset: baseOffset)

            ZStack(alignment: .topLeading) {
                timelineCanvas(metrics: metrics)

                AppKitChartEventBridge(
                    isDrawingToolActive: activeTool != .select,
                    isHoveringDrawing: controller.hoveredDrawingId != nil || controller.hoveredAlertId != nil,
                    isReplayMode: replayPayload != nil,
                    isReplayPicking: isReplayPicking,
                    isBarReplayActive: isBarReplayActive,
                    isKeyboardCaptureSuspended: isKeyboardCaptureSuspended,
                    invertTrackpadHorizontal: invertTrackpadHorizontal,
                    subPaneSpecs: subSpecs,
                    callbacks: makeCallbacks(metrics: metrics)
                )

                topLeftOverlayLegend(mapper: legendMapper)

                if !metrics.subPanes.isEmpty {
                    subPaneHeadersOverlay(metrics: metrics, mapper: legendMapper)
                }

                if let replay = replayPayload {
                    replayBanner(replay)
                        .frame(maxWidth: .infinity, alignment: .topTrailing)
                        .padding(.top, 8)
                        .padding(.trailing, ChartLayoutMetrics.rightAxisWidth + 10)
                        .transition(.move(edge: .top).combined(with: .opacity))
                } else if let selected = selectedDrawing {
                    DrawingFloatingToolbar(
                        drawing: selected,
                        palette: palette,
                        glassMode: glassMode,
                        onUpdate: { onUpdateDrawing($0, true) },
                        onEditText: { onEditTextDrawing($0) },
                        onOpenFibSettings: { onOpenFibSettings($0.id) },
                        onDuplicate: onDuplicateDrawing,
                        onDelete: { onDeleteDrawing($0) }
                    )
                    .frame(maxWidth: .infinity, alignment: .top)
                    .padding(.top, 8)
                    .transition(.opacity.combined(with: .scale(scale: 0.96, anchor: .top)))
                } else if config.wrappedValue.showPlaybookModelsV3, let radarV3 = playbookModelsV3.liveRadar {
                    playbookV3LiveRadarHUD(
                        radar: radarV3,
                        historyStats: playbookModelsV3.historyStats,
                        settings: indicatorSettings.playbookV3
                    )
                        .frame(maxWidth: .infinity, alignment: .topTrailing)
                        .padding(.top, 10)
                        .padding(.trailing, ChartLayoutMetrics.rightAxisWidth + 10 + hudTrailingInset)
                        .transition(.opacity)
                } else if config.wrappedValue.showPlaybookModels, let radar = playbookModels.liveRadar {
                    playbookLiveRadarHUD(radar: radar, versionTag: "V2.0")
                        .frame(maxWidth: .infinity, alignment: .topTrailing)
                        .padding(.top, 10)
                        .padding(.trailing, ChartLayoutMetrics.rightAxisWidth + 10 + hudTrailingInset)
                        .transition(.opacity)
                } else if config.wrappedValue.showPlaybookModelsV1, let radarV1 = playbookModelsV1.liveRadar {
                    playbookLiveRadarHUD(radar: radarV1, versionTag: "V1.0")
                        .frame(maxWidth: .infinity, alignment: .topTrailing)
                        .padding(.top, 10)
                        .padding(.trailing, ChartLayoutMetrics.rightAxisWidth + 10 + hudTrailingInset)
                        .transition(.opacity)
                }

                if isBarReplayLoading {
                    HStack(spacing: 6) {
                        ProgressView().controlSize(.small)
                        Text("正在同步 \(activePeriod.label) 回放历史 K 线…")
                            .font(.system(size: 11, weight: .medium))
                            .foregroundStyle(palette.canvasTextPrimary)
                    }
                    .padding(.horizontal, 12)
                    .padding(.vertical, 6)
                    .background(palette.canvasBg.opacity(0.92))
                    .overlay(RoundedRectangle(cornerRadius: 6).stroke(palette.canvasHairline, lineWidth: 1))
                    .clipShape(RoundedRectangle(cornerRadius: 6))
                    .shadow(color: Color.black.opacity(0.14), radius: 8, y: 3)
                    .frame(maxWidth: .infinity, alignment: .top)
                    .padding(.top, 12)
                    .transition(.opacity)
                }

                if replayPayload == nil && isLoadingMoreHistory {
                    historyLoadingBadge(metrics: metrics)
                        .transition(.opacity)
                }

                if controller.isScrolledAwayFromLatest() && !activeBars.isEmpty {
                    jumpToLatestButton(metrics: metrics)
                        .transition(.opacity.combined(with: .scale(scale: 0.85)))
                }

                bottomRightScaleControls(metrics: metrics)
            }
            .animation(.easeOut(duration: 0.14), value: controller.selectedDrawingId)
            .animation(.easeOut(duration: 0.16), value: controller.isScrolledAwayFromLatest())
            .animation(.easeOut(duration: 0.16), value: isLoadingMoreHistory)
            .animation(.easeOut(duration: 0.14), value: isBarReplayLoading)
            .background(glassMode.isTranslucent ? Color.clear : palette.canvasBg)
            .onAppear {
                lastPlotSize = metrics.plotRect.size
                fitOrFocusIfReady(plotWidth: metrics.plotRect.width)
                checkLoadMoreHistory(plotWidth: metrics.plotRect.width)
            }
            .onChange(of: geo.size) { _, next in
                let nextMetrics = ChartLayoutMetrics(size: next, subPaneSpecs: config.wrappedValue.activeSubPaneSpecs)
                let w = nextMetrics.plotRect.width
                lastPlotSize = nextMetrics.plotRect.size
                if !controller.hasInitializedFit && !activeBars.isEmpty && w > 120 {
                    fitOrFocusIfReady(plotWidth: w)
                }
                checkLoadMoreHistory(plotWidth: w)
            }
            .onChange(of: symbol) { _, _ in
                fitOrFocusIfReady(plotWidth: metrics.plotRect.width)
                checkLoadMoreHistory(plotWidth: metrics.plotRect.width)
            }
            .onChange(of: period) { _, _ in
                if !isBarReplayActive {
                    fitOrFocusIfReady(plotWidth: metrics.plotRect.width)
                    checkLoadMoreHistory(plotWidth: metrics.plotRect.width)
                }
            }
            .onChange(of: activeBars.count) { _, _ in
                if !isBarReplayActive {
                    fitOrFocusIfReady(plotWidth: metrics.plotRect.width)
                    checkLoadMoreHistory(plotWidth: metrics.plotRect.width)
                } else if !controller.hasInitializedFit {
                    fitOrFocusIfReady(plotWidth: metrics.plotRect.width)
                }
            }
            .onChange(of: activeBars.first?.time) { _, _ in
                if !isBarReplayActive {
                    checkLoadMoreHistory(plotWidth: metrics.plotRect.width)
                }
            }
            .onChange(of: activeBars.last?.time) { _, _ in
                if !isBarReplayActive {
                    fitOrFocusIfReady(plotWidth: metrics.plotRect.width)
                }
            }
            .onChange(of: isLoadingMoreHistory) { wasLoading, nowLoading in
                if wasLoading && !nowLoading && !isBarReplayActive {
                    checkLoadMoreHistory(plotWidth: metrics.plotRect.width)
                }
            }
            .onChange(of: replayPayload?.tradeId) { _, _ in
                if let replay = replayPayload {
                    let t = replay.backtestTrade
                    controller.fitReplayRange(
                        entryMs: t.entryStartMs ?? t.entryMs,
                        exitMs: t.exitMs,
                        bars: replay.candles,
                        period: activePeriod,
                        plotWidth: metrics.plotRect.width
                    )
                    controller.hasInitializedFit = true
                }
            }
            .onChange(of: replayPayload?.bar) { _, _ in
                if let replay = replayPayload {
                    // If user is mid-playback in strategy replay, keep their current replay cursor instead of snapping to exit.
                    if replayCutoffTime != nil && activeBars.count < replay.candles.count {
                        controller.jumpToLatestKeepingSpacing()
                        controller.hasInitializedFit = true
                    } else {
                        let t = replay.backtestTrade
                        controller.fitReplayRange(
                            entryMs: t.entryStartMs ?? t.entryMs,
                            exitMs: t.exitMs,
                            bars: replay.candles,
                            period: activePeriod,
                            plotWidth: metrics.plotRect.width
                        )
                        controller.hasInitializedFit = true
                    }
                }
            }
            .onChange(of: controller.focusToken) { _, _ in
                fitOrFocusIfReady(plotWidth: metrics.plotRect.width)
                checkLoadMoreHistory(plotWidth: metrics.plotRect.width)
            }
        }
    }

    func checkLoadMoreHistory(plotWidth: CGFloat) {
        guard replayPayload == nil, !isLoadingMoreHistory else { return }
        if ChartHistoryTrigger.shouldLoadMore(
            bars: activeBars,
            period: activePeriod,
            spacing: controller.spacing,
            rightOffsetBars: controller.rightOffsetBars,
            plotWidth: plotWidth
        ) {
            onLoadMoreHistory()
        }
    }

    func fitOrFocusIfReady(plotWidth: CGFloat) {
        let curBars = activeBars
        guard !curBars.isEmpty, plotWidth > 120 else { return }
        if let replay = replayPayload {
            if !controller.hasInitializedFit {
                let t = replay.backtestTrade
                controller.fitReplayRange(
                    entryMs: t.entryStartMs ?? t.entryMs,
                    exitMs: t.exitMs,
                    bars: curBars,
                    period: activePeriod,
                    plotWidth: plotWidth
                )
                controller.hasInitializedFit = true
            }
            return
        }
        if controller.pendingFocus, let t = controller.focusTimestamp {
            if let earliest = curBars.first?.time, let latest = curBars.last?.time {
                controller.focusOn(time: t, bars: curBars, period: activePeriod, plotWidth: plotWidth)
                // Only clear pendingFocus once loaded candles truly span target time (prevents stale disk cache from eating focus)
                if t >= earliest - activePeriod.seconds * 2 && t <= latest + activePeriod.seconds * 2 {
                    controller.pendingFocus = false
                    controller.hasInitializedFit = true
                }
            }
            return
        }
        if !controller.hasInitializedFit {
            controller.resetToLatest(plotWidth: plotWidth, barCount: curBars.count)
            controller.hasInitializedFit = true
        }
    }

    // MARK: - Layered Canvas Pipeline

    @ViewBuilder
    func timelineCanvas(metrics: ChartLayoutMetrics) -> some View {
        if controller.glide != nil {
            TimelineView(.animation) { timeline in
                renderedCanvas(metrics: metrics, now: timeline.date, drawCountdownInCanvas: true)
                    .onChange(of: timeline.date) { _, d in
                        if let g = controller.glide, g.isFinished(at: d) {
                            controller.rightOffsetBars = g.offset(at: d)
                            controller.glide = nil
                            checkLoadMoreHistory(plotWidth: metrics.plotRect.width)
                        }
                    }
            }
        } else {
            let now = Date()
            let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars)
            let badgeLayout = mapper.flatMap { livePriceBadgeLayout(mapper: $0, metrics: metrics, now: now) }
            let hoverCoversBadge: Bool = {
                guard let layout = badgeLayout,
                      let hover = controller.hoverPoint,
                      metrics.plotRect.contains(hover),
                      !isReplayPicking else { return false }
                return abs(hover.y - layout.badgeRect.midY) < (layout.badgeRect.height * 0.5 + 12)
            }()
            ZStack(alignment: .topLeading) {
                renderedCanvas(metrics: metrics, now: now, drawCountdownInCanvas: hoverCoversBadge, precomputedMapper: mapper)
                if let layout = badgeLayout, layout.showCountdown, !hoverCoversBadge {
                    LiveCandleCountdownOverlay(layout: layout)
                }
            }
        }
    }

    func renderedCanvas(
        metrics: ChartLayoutMetrics,
        now: Date,
        drawCountdownInCanvas: Bool = true,
        precomputedMapper: ChartCoordinateMapper? = nil
    ) -> some View {
        let effectiveOffset = controller.glide?.offset(at: now) ?? controller.rightOffsetBars
        let mapper = precomputedMapper ?? buildMapper(metrics: metrics, rightOffset: effectiveOffset)

        return Canvas(rendersAsynchronously: false) { ctx, size in
            guard let mapper else {
                drawEmptyHint(ctx: &ctx, size: size)
                return
            }
            if config.wrappedValue.showGrid {
                drawGrid(ctx: &ctx, mapper: mapper, metrics: metrics)
            }

            // Full indicators stay alive in BOTH live and Bar/Strategy Replay (strictly causal on visibleCandles)
            if !pineResults.isEmpty {
                drawPineBackgrounds(ctx: &ctx, mapper: mapper)
            }
            if replayPayload == nil && config.wrappedValue.showMonthFib && indicatorSettings.monthFib.showFirstWeekShade {
                let allMonths = mergedMonthRanges.isEmpty ? monthRanges : mergedMonthRanges
                let (_, zones) = LevelProjection.monthLines(ranges: allMonths, palette: palette, settings: indicatorSettings.monthFib, cutoffTime: replayCutoffTime)
                drawMonthZones(ctx: &ctx, zones: zones, mapper: mapper)
            }
            if config.wrappedValue.showCloud {
                drawCloudBands(ctx: &ctx, segments: indicators.cloudSegments, mapper: mapper)
            }
            if replayPayload == nil && config.wrappedValue.showCloud && config.wrappedValue.showV19Plans && !cloudV19.plans.isEmpty {
                drawV19TradePlans(ctx: &ctx, plans: cloudV19.plans, mapper: mapper)
            }
            if !pineResults.isEmpty {
                drawPineFills(ctx: &ctx, mapper: mapper)
            }
            if config.wrappedValue.showVolume {
                drawVolume(ctx: &ctx, mapper: mapper)
            }
            if config.wrappedValue.showAverages {
                drawAverages(ctx: &ctx, averages: indicators.averages, mapper: mapper)
            }
            drawBurstAndMomentumUnderlay(ctx: &ctx, mapper: mapper)

            drawCandles(ctx: &ctx, mapper: mapper)
            if replayPayload == nil && config.wrappedValue.showCloud && config.wrappedValue.showV19Markers && !cloudV19.markers.isEmpty {
                drawV19FanshenMarkers(ctx: &ctx, markers: cloudV19.markers, mapper: mapper)
            }
            if config.wrappedValue.showOrderSignalV3 && !orderSignalV3.fingerprint.isEmpty {
                drawOrderSignalV3(ctx: &ctx, snapshot: orderSignalV3, mapper: mapper)
            }
            drawBurstAndMomentumOverlay(ctx: &ctx, mapper: mapper)
            if !pineResults.isEmpty {
                drawPinePlotsAndHLines(ctx: &ctx, mapper: mapper)
                drawPineShapes(ctx: &ctx, mapper: mapper)
            }
            drawHorizontalAndAuxiliaryLines(ctx: &ctx, mapper: mapper)

            if replayPayload == nil && config.wrappedValue.showPlaybookModelsV1 && !playbookModelsV1.annotations.isEmpty {
                drawPlaybookModels(ctx: &ctx, snapshot: playbookModelsV1, mapper: mapper)
            }
            if replayPayload == nil && config.wrappedValue.showPlaybookModels && !playbookModels.annotations.isEmpty {
                drawPlaybookModels(ctx: &ctx, snapshot: playbookModels, mapper: mapper)
            }
            if replayPayload == nil && config.wrappedValue.showPlaybookModelsV3 && !playbookModelsV3.annotations.isEmpty {
                drawPlaybookModelsV3(ctx: &ctx, snapshot: playbookModelsV3, settings: indicatorSettings.playbookV3, mapper: mapper)
            }

            if config.wrappedValue.showTrendline {
                if replayPayload == nil && !cloudV19.trendlines.isEmpty {
                    drawV19Trendlines(ctx: &ctx, recs: cloudV19.trendlines, mapper: mapper)
                }
                if let seg = activeTrendline, (replayPayload != nil || isTrendlineFocusMode || cloudV19.trendlines.isEmpty) {
                    drawBackendTrendline(ctx: &ctx, seg: seg, mapper: mapper)
                }
            }

            if config.wrappedValue.showDrawings || controller.draftDrawing?.type == .zoomIn || controller.draftDrawing?.type == .measure {
                drawUserDrawings(ctx: &ctx, mapper: mapper)
            }

            if let qm = controller.quickMeasure {
                drawQuickMeasure(ctx: &ctx, start: qm.start, end: qm.end, mapper: mapper)
            }

            if replayPayload == nil && config.wrappedValue.showPaperTrades && replayCutoffTime == nil && !paperTrades.isEmpty {
                drawPaperTradeBoxes(ctx: &ctx, mapper: mapper)
            }

            if let replay = replayPayload {
                drawBacktestReplay(ctx: &ctx, replay: replay, mapper: mapper)
            } else {
                drawMarkers(ctx: &ctx, mapper: mapper)
            }

            drawAxes(ctx: &ctx, mapper: mapper, metrics: metrics, now: now, drawCountdownInCanvas: drawCountdownInCanvas)
            if !metrics.subPanes.isEmpty {
                drawSubPanes(ctx: &ctx, mapper: mapper, metrics: metrics)
            }
            if replayPayload == nil && replayCutoffTime == nil && !priceAlerts.isEmpty {
                drawPriceAlerts(ctx: &ctx, mapper: mapper, metrics: metrics)
            }
            drawCrosshairAndMagnet(ctx: &ctx, mapper: mapper, metrics: metrics)
        }
    }

    func buildMapper(metrics: ChartLayoutMetrics, rightOffset: CGFloat) -> ChartCoordinateMapper? {
        let curBars = activeBars
        let curPeriod = activePeriod
        guard let first = curBars.first?.time, let last = curBars.last?.time else { return nil }
        let totalSpan = CGFloat((last - first) / curPeriod.seconds)
        let rightPos = totalSpan + rightOffset
        let tempMapper = ChartCoordinateMapper(
            bars: curBars,
            periodSeconds: curPeriod.seconds,
            plot: metrics.plotRect,
            spacing: controller.spacing,
            rightBarPos: rightPos,
            priceLow: 0.1,
            priceHigh: 1.0,
            isLogScale: false
        )
        let visible = tempMapper.visibleIndexRange()
        var extra: [Double] = []
        if let replay = replayPayload {
            let f = replay.backtestTrade.fills
            let lastMs = last * 1000.0
            let entryMs = replay.backtestTrade.entryStartMs ?? replay.backtestTrade.entryMs
            let exitMs = replay.backtestTrade.exitMs
            if replayCutoffTime == nil || entryMs <= lastMs {
                if let ep = f?.entryPrice { extra.append(ep) }
            }
            if replayCutoffTime == nil || exitMs <= lastMs {
                if let xp = f?.exitPrice { extra.append(xp) }
            }
        } else {
            if config.wrappedValue.showPaperTrades && replayCutoffTime == nil {
                extra = paperTrades.flatMap { [$0.entry, $0.exitPrice ?? $0.target].compactMap { $0 } }
            }
            // Include price-aligned overlay Pine plots in auto-scale without letting oscillator scripts crush candles
            if let vis = visible, !pineResults.isEmpty, let refClose = curBars[vis.upperBound].close as Double?, refClose > 0 {
                let loGuard = refClose * 0.25
                let hiGuard = refClose * 4.0
                for res in pineResults where res.overlay && res.error == nil {
                    for plot in res.plots where plot.values.count == curBars.count {
                        var pLo = Double.infinity, pHi = -Double.infinity
                        for i in vis {
                            let v = plot.values[i]
                            if v.isFinite && v >= loGuard && v <= hiGuard {
                                pLo = min(pLo, v)
                                pHi = max(pHi, v)
                            }
                        }
                        if pLo.isFinite && pHi.isFinite {
                            extra.append(pLo)
                            extra.append(pHi)
                        }
                    }
                }
            }
        }
        let domain = ChartScaleCalculator.priceDomain(
            bars: curBars,
            visibleRange: visible,
            extraPrices: extra,
            autoScale: controller.autoScale,
            manualDomain: controller.manualDomain,
            isLogScale: controller.isLogScale,
            yZoom: controller.yZoom,
            yShift: controller.yShift
        )
        return ChartCoordinateMapper(
            bars: curBars,
            periodSeconds: curPeriod.seconds,
            plot: metrics.plotRect,
            spacing: controller.spacing,
            rightBarPos: rightPos,
            priceLow: domain.low,
            priceHigh: domain.high,
            isLogScale: controller.isLogScale
        )
    }

    func ensureManualDomainCaptured(metrics: ChartLayoutMetrics) {
        if controller.autoScale || controller.manualDomain == nil {
            if let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars) {
                controller.manualDomain = ChartPriceDomain(low: mapper.priceLow, high: mapper.priceHigh)
            }
            controller.autoScale = false
        }
    }

}

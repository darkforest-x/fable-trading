import AppKit
import SwiftUI

struct ChartOverlayConfig: Equatable, Codable {
    var showGrid: Bool = false
    /// Legacy Codable field kept for workspace compatibility; month-first-week overlay is retired.
    var showMonthFib: Bool = false
    // Optional storage keeps workspaces saved before this indicator directly decodable.
    private(set) var structureEnabled: Bool?
    private(set) var researchEnabled: Bool?
    private(set) var v7Enabled: Bool?
    var showPlaybookModelsV7: Bool {
        get { v7Enabled == true }
        set {
            v7Enabled = newValue ? true : nil
            if newValue {
                researchEnabled = nil
                structureEnabled = nil
                showPlaybookModelsV3 = false
            }
        }
    }
    func isV7Active(inStrategyReplay replay: Bool) -> Bool {
        showPlaybookModelsV7 && !replay
    }
    var showPlaybookModelsV6: Bool {
        get { researchEnabled == true && v7Enabled != true }
        set {
            researchEnabled = newValue ? true : nil
            if newValue {
                v7Enabled = nil
                structureEnabled = nil
                showPlaybookModelsV3 = false
            }
        }
    }
    var needsStructureRadar: Bool { showPlaybookModelsV4 || showPlaybookModelsV6 }
    // Older workspaces open V6 with the native structure chart. Keep both optional
    // preferences independent from the user's cloud, calendar and model switches.
    private(set) var researchCalendarEnabled: Bool?
    private(set) var researchReceiptsEnabled: Bool?
    var v6Calendar: Bool {
        get { researchCalendarEnabled == true }
        set { researchCalendarEnabled = newValue ? true : nil }
    }
    var v6Receipts: Bool {
        get { researchReceiptsEnabled == true }
        set { researchReceiptsEnabled = newValue ? true : nil }
    }
    var usesStructureChart: Bool { showPlaybookModelsV4 || (showPlaybookModelsV6 && !v6Calendar) }
    var v6SettingsTarget: IndicatorSettingsTarget { v6Calendar ? .playbookV3 : .playbookV4 }
    func showsStructureRange(inStrategyReplay replay: Bool) -> Bool {
        usesStructureChart && (!replay || showPlaybookModelsV4)
    }
    func showsReceipts(inStrategyReplay replay: Bool) -> Bool {
        showPlaybookModelsV6 && v6Receipts && !replay
    }

    var needsCalendarRadar: Bool { isPlaybookV3Active || showPlaybookModelsV6 }
    // Migrate the previous lines-only toggle. V4 owns both its lines and the active model.
    var showPlaybookModelsV4: Bool {
        get { structureEnabled == true && !showPlaybookModelsV6 && !showPlaybookModelsV7 }
        set {
            structureEnabled = newValue ? true : nil
            if newValue { v7Enabled = nil; researchEnabled = nil; showPlaybookModelsV3 = false }
        }
    }
    var isPlaybookV3Active: Bool {
        get { showPlaybookModelsV3 && !showPlaybookModelsV4 && !showPlaybookModelsV6 && !showPlaybookModelsV7 }
        set {
            if newValue { v7Enabled = nil; researchEnabled = nil; showPlaybookModelsV4 = false }
            showPlaybookModelsV3 = newValue
        }
    }
    var showsMondayLevels: Bool { showMondayFib && !usesStructureChart }
    var showsMonthLevels: Bool { false }
    var highlightsMonday: Bool { !usesStructureChart }
    var structurePins: [String: String]?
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
    // Optional settings keep older workspaces decodable. Closing retains the source preference.
    private(set) var weightedFundingEnabled: Bool?
    var weightedFundingSource: WeightedFundingSource?
    var showWeightedFunding: Bool {
        get { weightedFundingEnabled == true }
        set {
            weightedFundingEnabled = newValue ? true : nil
            hiddenSubPanes.remove(.weightedFunding)
        }
    }
    var activeFundingSource: WeightedFundingSource? {
        guard showWeightedFunding, !hiddenSubPanes.contains(.weightedFunding) else { return nil }
        return weightedFundingSource ?? .coinBoss
    }
    var showTrendline: Bool = true
    var showVolume: Bool = false
    var showPaperTrades: Bool = false
    var showDrawings: Bool = true
    var hollowBullCandles: Bool = false
    var indicatorsExpanded: Bool = true
    var legendState: ChartLegendState?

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
        if showWeightedFunding {
            specs.append((.weightedFunding, subPaneHeights[.weightedFunding] ?? ChartSubPaneKind.weightedFunding.defaultHeight))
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
        case .weightedFunding: showWeightedFunding = false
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
    var hoveringOrderLevel = false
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

    @ObservationIgnored var viewportWidth: CGFloat = 0
    private(set) var periodCenterTime: Double?
    @ObservationIgnored private var requestedPeriodHistory = false
    var historyWindow: ChartHistoryWindow?
    private(set) var historyTime: Double?
    private(set) var restoringHistory = false

    /// Keep the exact request across period changes, but center on the actual candle open.
    func centerHistory(target: Double, open: Double, window: ChartHistoryWindow?, bars: [Candle], period: CandlePeriod) {
        glide = nil
        hoverPoint = nil
        focusTimestamp = nil
        pendingFocus = false
        resetAutoScale()
        historyWindow = window
        historyTime = target
        restoringHistory = false
        periodCenterTime = open
        requestedPeriodHistory = false
        hasInitializedFit = true
        if viewportWidth > 40 {
            restorePeriodCenter(bars: bars, period: period, plotWidth: viewportWidth)
        }
        focusToken &+= 1
    }

    /// Keep the live edge pinned. For a historical view the bar offset is period-specific,
    /// so carry the UTC time under the plot center across cache and network updates.
    func prepareForPeriodChange(bars: [Candle], period: CandlePeriod) {
        let offset = glide?.offset(at: Date()) ?? rightOffsetBars
        glide = nil
        requestedPeriodHistory = false
        if periodCenterTime == nil, !pendingFocus, (offset < 0 || historyWindow != nil), viewportWidth > 0, spacing > 0,
           let first = bars.first?.time, let last = bars.last?.time {
            let center = last + Double(offset - viewportWidth / (2 * spacing)) * period.seconds
            periodCenterTime = min(last, max(first, center))
        }
        if historyWindow != nil && historyTime == nil { historyTime = periodCenterTime }
        historyWindow = nil
        restoringHistory = historyTime != nil
        if periodCenterTime != nil || !bars.isEmpty { hasInitializedFit = true }
        focusToken &+= 1
    }

    func clearPeriodAnchor() {
        historyTime = nil
        restoringHistory = false
        periodCenterTime = nil
        requestedPeriodHistory = false
    }

    func restorePeriodCenter(bars: [Candle], period: CandlePeriod, plotWidth: CGFloat) {
        guard let time = periodCenterTime, let first = bars.first?.time, let last = bars.last?.time else { return }
        // A cold preview may not cover the desired time yet. Keep the target for the next page.
        let center = min(max(time, first), last)
        let offset = CGFloat((center - last) / period.seconds) + plotWidth / (2 * spacing)
        rightOffsetBars = historyTime != nil ? offset :
            ChartPanMath.clampOffset(offset, spacing: spacing, barCount: bars.count, plotWidth: plotWidth)
        hasInitializedFit = true
    }

    /// Use the repository's bounded historical fetch once per switch, even for 1W → 1m.
    func requestPeriodHistoryIfNeeded(earliest: Double, request: (Double) -> Void) -> Bool {
        guard let time = periodCenterTime, earliest > time else { return false }
        if !requestedPeriodHistory {
            requestedPeriodHistory = true
            request(time)
        }
        return true
    }

    func setFocus(time: Double) {
        historyWindow = nil
        clearPeriodAnchor()
        focusTimestamp = time
        pendingFocus = true
        hasInitializedFit = false
        focusToken &+= 1
    }

    func markNeedsResetToLatest() {
        historyWindow = nil
        clearPeriodAnchor()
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
        historyWindow = nil
        clearPeriodAnchor()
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
        if historyWindow != nil {
            resetToLatest()
            return
        }
        clearPeriodAnchor()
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
        historyWindow != nil || historyTime != nil || rightOffsetBars < -14.0
    }

    func applyPreset(_ preset: ChartTimePreset, bars: [Candle], period: CandlePeriod, plotWidth: CGFloat) {
        historyWindow = nil
        clearPeriodAnchor()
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
        clearPeriodAnchor()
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
    @Environment(\.appDensity) var density
    @AppStorage(V6MondayDisplayPreference.storageKey) var v6MondayDisplayPreference = false
    @AppStorage(RangeExtensionInk.storageKey) var unified1618 = true
    var effectiveDisplayScale: CGFloat { displayScale }

    func chartAnnotationFont(
        _ baseSize: CGFloat,
        weight: Font.Weight = .regular,
        design: Font.Design = .default
    ) -> Font {
        .system(size: density.annotationFontSize(for: baseSize), weight: weight, design: design)
    }

    func chartPrimaryAnnotationFont(
        weight: Font.Weight = .regular,
        design: Font.Design = .default
    ) -> Font {
        .system(size: density.chartAnnotationFontSize, weight: weight, design: design)
    }

    let symbol: String
    let period: CandlePeriod
    let bars: [Candle]
    let indicators: ComputedIndicators
    let cloudV19: SpikeCloudV19Snapshot
    let playbookSnapshot: PlaybookModelV3Snapshot
    var playbookV7Snapshot: PlaybookV7Snapshot = .empty
    private var playbookSettings: PlaybookV3Settings {
        config.wrappedValue.usesStructureChart ? indicatorSettings.playbookV4 : indicatorSettings.playbookV3
    }
    var showsStructureRange: Bool {
        config.wrappedValue.showsStructureRange(inStrategyReplay: replayPayload != nil)
    }
    private var showsPlaybook: Bool {
        let cfg = config.wrappedValue
        if cfg.showPlaybookModelsV6 { return replayPayload == nil }
        return cfg.showPlaybookModelsV4 ? playbookSnapshot.rangeScope == .structure :
            cfg.isPlaybookV3Active && playbookSnapshot.rangeScope != .structure
    }
    let momentumV1: MomentumV1Snapshot
    let spikeBurstV1: SpikeBurstV1Snapshot
    let spikeBurstV9: SpikeBurstV9Snapshot
    let spikeBurstV131: SpikeBurstV131Snapshot
    let fanshenV1: FanshenV1Snapshot
    let stochastic: StochasticSnapshot
    var weightedFunding: WeightedFundingHistory? = nil
    let indicatorSettings: IndicatorSettings
    let candleStyle: CandleStyleSettings
    let defaultFibSettings: FibRetracementSettings
    let glassMode: GlassAppearanceMode
    let mondayLevels: MondayLevelsPayload?
    let historicalMondays: [MondayLevelsPayload]
    let monthRanges: [MonthFirstWeekRange]
    let mergedMonthRanges: [MonthFirstWeekRange]
    let structureRanges: [StructureRange]
    let structurePinned: Bool
    let onPinStructure: (String?) -> Void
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
    var tradeWorkspace: WorkspaceStore?
    @State private var paperHUDHeight: CGFloat = 0

    var paperTopInset: CGFloat {
        if selectedDrawing != nil { return 50 }
        let hasRadar = (isV7CanvasActive && playbookV7Snapshot.liveRadar != nil)
            || (showsPlaybook && playbookSnapshot.liveRadar != nil)
        return hasRadar ? paperHUDHeight + 18 : 48
    }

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
                    isHoveringProtection: tradeWorkspace?.showTradeLevels == true &&
                        (tradeWorkspace?.paperChart.hover != nil ||
                         (controller.hoveringOrderLevel && (orderStore?.orderSession?.showsChartDraft == true || activePaperChart?.pending != nil))),
                    isReplayMode: replayPayload != nil,
                    isReplayPicking: isReplayPicking,
                    isBarReplayActive: isBarReplayActive,
                    isKeyboardCaptureSuspended: isKeyboardCaptureSuspended,
                    invertTrackpadHorizontal: invertTrackpadHorizontal,
                    subPaneSpecs: subSpecs,
                    callbacks: makeCallbacks(metrics: metrics)
                )

                if let mapper = legendMapper {
                    orderOverlay(mapper)
                    if let resting = orderOverlay(mapper, resting: true) {
                        resting
                        resting.amendmentPrompt
                    }
                    if let store = orderStore, store.showTradeLevels, let chart = activePaperChart,
                       chart.liveReview != nil || chart.sendingLive {
                        LiveChartPrompt(store: store, chart: chart, palette: palette)
                            .padding(.trailing, TradeReferenceBox.axisInset).padding(.bottom, 14)
                            .frame(width: mapper.plot.width, height: mapper.plot.height, alignment: .bottomTrailing)
                            .offset(x: mapper.plot.minX, y: mapper.plot.minY)
                    }
                }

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
                } else if isV7CanvasActive, let radarV7 = playbookV7Snapshot.liveRadar {
                    playbookV7LiveRadarHUD(radar: radarV7)
                        .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { paperHUDHeight = $0 }
                        .frame(maxWidth: .infinity, alignment: .topTrailing)
                        .padding(.top, 10)
                        .padding(.trailing, ChartLayoutMetrics.rightAxisWidth + 10 + hudTrailingInset)
                        .transition(.opacity)
                } else if showsPlaybook, let radar = playbookSnapshot.liveRadar {
                    playbookV3LiveRadarHUD(
                        radar: radar,
                        historyStats: playbookSnapshot.historyStats,
                        settings: playbookSettings
                    )
                        .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { paperHUDHeight = $0 }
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
                } else if replayPayload == nil, !isBarReplayActive,
                          let target = controller.periodCenterTime, let first = activeBars.first?.time, first > target {
                    historyLoadingBadge(metrics: metrics, missingHistory: true)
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
                fitOrFocusIfReady(plotWidth: metrics.plotRect.width)
                checkLoadMoreHistory(plotWidth: metrics.plotRect.width)
            }
            .onChange(of: geo.size) { _, next in
                let nextMetrics = ChartLayoutMetrics(size: next, subPaneSpecs: config.wrappedValue.activeSubPaneSpecs)
                let w = nextMetrics.plotRect.width
                controller.viewportWidth = w
                if (!controller.hasInitializedFit || controller.periodCenterTime != nil) && !activeBars.isEmpty && w > 120 {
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
                    if controller.periodCenterTime != nil { fitOrFocusIfReady(plotWidth: metrics.plotRect.width) }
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
        guard replayPayload == nil, !isLoadingMoreHistory, !controller.restoringHistory else { return }
        if controller.historyWindow != nil {
            onLoadMoreHistory()
            return
        }
        if !isBarReplayActive, let time = controller.periodCenterTime, let first = activeBars.first?.time, time < first {
            onLoadMoreHistory()
            return
        }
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
        controller.viewportWidth = plotWidth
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
        if !isBarReplayActive, controller.periodCenterTime != nil {
            controller.restorePeriodCenter(bars: curBars, period: activePeriod, plotWidth: plotWidth)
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

        // Keep indicator overrides in a single pass. Otherwise SwiftUI can reuse
        // the history layer between ticks while the forming candle changes.
        let history: ClosedRange<Int>? = {
            guard let mapper, !hasAnyIndicatorCandleOverride,
                  let visible = mapper.visibleIndexRange(), visible.count > 1 else { return nil }
            return visible.lowerBound...min(visible.upperBound, mapper.bars.count - 2)
        }()
        return ZStack {
            Canvas(rendersAsynchronously: false) { ctx, size in
                guard let mapper else {
                    drawEmptyHint(ctx: &ctx, size: size)
                    return
                }
                if config.wrappedValue.showGrid {
                    drawGrid(ctx: &ctx, mapper: mapper, metrics: metrics)
                }

                // Full indicators stay alive in BOTH live and Bar/Strategy Replay (strictly causal on visibleCandles)
                if isV7CanvasActive {
                    drawPlaybookV7Underlay(ctx: &ctx, mapper: mapper)
                } else {
                    if replayPayload == nil && config.wrappedValue.showsMonthLevels && indicatorSettings.monthFib.showFirstWeekShade {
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
                }
                if config.wrappedValue.showVolume {
                    drawVolume(ctx: &ctx, mapper: mapper)
                }
                if config.wrappedValue.showAverages {
                    drawAverages(ctx: &ctx, averages: indicators.averages, mapper: mapper)
                }
                drawBurstAndMomentumUnderlay(ctx: &ctx, mapper: mapper)
            }
            if let mapper, let history {
                historyLayer(mapper: mapper, range: history)
            }
            Canvas(rendersAsynchronously: false) { ctx, _ in
                guard let mapper else { return }
                if let history {
                    let last = mapper.bars.count - 1
                    if history.upperBound == last - 1, mapper.visibleIndexRange()?.contains(last) == true {
                        drawCandles(ctx: &ctx, mapper: mapper, range: last...last)
                    }
                } else {
                    drawCandles(ctx: &ctx, mapper: mapper)
                }
                if !isV7CanvasActive && replayPayload == nil && config.wrappedValue.showCloud && config.wrappedValue.showV19Markers && !cloudV19.markers.isEmpty {
                    drawV19FanshenMarkers(ctx: &ctx, markers: cloudV19.markers, mapper: mapper)
                }
                drawBurstAndMomentumOverlay(ctx: &ctx, mapper: mapper)
                var rayTags: [RayPriceTag] = []
                if isV7CanvasActive {
                    rayTags += drawPlaybookV7LevelsAndTrendlines(ctx: &ctx, mapper: mapper)
                    drawPlaybookV7Annotations(ctx: &ctx, mapper: mapper)
                } else {
                    rayTags = drawHorizontalAndAuxiliaryLines(ctx: &ctx, mapper: mapper)

                    if (replayPayload == nil || config.wrappedValue.showPlaybookModelsV4) && showsPlaybook && !playbookSnapshot.annotations.isEmpty {
                        drawPlaybookModelsV3(ctx: &ctx, snapshot: playbookSnapshot, settings: playbookSettings, mapper: mapper)
                    }

                    if config.wrappedValue.showTrendline {
                        if replayPayload == nil && !cloudV19.trendlines.isEmpty {
                            drawV19Trendlines(ctx: &ctx, recs: cloudV19.trendlines, mapper: mapper)
                        }
                        if let seg = activeTrendline, (replayPayload != nil || isTrendlineFocusMode || cloudV19.trendlines.isEmpty) {
                            drawBackendTrendline(ctx: &ctx, seg: seg, mapper: mapper)
                        }
                    }

                    rayTags += drawStructureRanges(ctx: &ctx, mapper: mapper)
                    if config.wrappedValue.showsReceipts(inStrategyReplay: replayPayload != nil) {
                        drawV6Receipts(ctx: &ctx, mapper: mapper)
                    }
                }
                rayTags += drawUserDrawings(ctx: &ctx, mapper: mapper)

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

                let occupiedBands = drawAxes(ctx: &ctx, mapper: mapper, metrics: metrics, now: now,
                                             drawCountdownInCanvas: drawCountdownInCanvas, rayTags: rayTags)
                if !metrics.subPanes.isEmpty {
                    drawSubPanes(ctx: &ctx, mapper: mapper, metrics: metrics)
                }
                if replayPayload == nil && replayCutoffTime == nil && !priceAlerts.isEmpty {
                    drawPriceAlerts(ctx: &ctx, mapper: mapper, metrics: metrics)
                }
                drawCrosshairAndMagnet(ctx: &ctx, mapper: mapper, metrics: metrics)
                drawRayPriceTags(ctx: &ctx, tags: rayTags, axis: metrics.priceAxisRect, occupiedBands: occupiedBands)
            }
            if let mapper, let store = tradeWorkspace, store.showTradeLevels,
               let session = activePaperChart, let position = session.position {
                PaperPositionOverlay(position: position, session: session, mapper: mapper, palette: palette,
                                     latest: store.latestPaperMark(position), topInset: paperTopInset,
                                     showBox: store.showTradeBox, pointer: controller.hoverPoint)
            }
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
        }
        // Fit the complete pinned setup while its pivots are in view. Distant old pins must
        // leave the scale alone when zooming into newer price action.
        if controller.autoScale, showsStructureRange, structurePinned,
           let box = structureRanges.last,
           min(box.highTime, box.lowTime) >= tempMapper.time(atX: metrics.plotRect.minX),
           box.isActive(at: min(replayCutoffTime ?? .infinity, tempMapper.time(atX: metrics.plotRect.maxX))) {
            extra += [box.low, box.high]
            if indicatorSettings.structureRange.showExtensions { extra += [box.lower, box.upper] }
        }
        if tradeWorkspace?.showTradeLevels == true, let chart = activePaperChart, chart.showAll, let position = chart.position {
            extra += position.levels.map { NSDecimalNumber(decimal: position.price($0)).doubleValue }
        }
        if controller.autoScale, let store = orderStore, store.showTradeLevels,
           let order = store.orderSession, order.symbol == symbol, order.tabID == store.activeTab.id {
            extra += order.chartFitPrices
        }
        if controller.autoScale, tradeWorkspace?.showTradeLevels == true, let order = activePaperChart?.pending {
            extra += ChartOrderLevel.pendingLevels(order).map { NSDecimalNumber(decimal: $0.price).doubleValue }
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

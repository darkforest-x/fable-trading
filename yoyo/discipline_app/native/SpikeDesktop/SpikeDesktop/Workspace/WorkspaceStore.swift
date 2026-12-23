import AppKit
import Foundation
import SwiftUI
import UserNotifications

enum TouchSideFilter: String, CaseIterable {
    case all, upper, lower

    var label: String {
        switch self {
        case .all: return "全部"
        case .upper: return "上轨"
        case .lower: return "下轨"
        }
    }

    var mondayLabel: String {
        switch self {
        case .all: return "全部"
        case .upper: return "上 1.618"
        case .lower: return "下 1.618"
        }
    }
}

enum TrendKindFilter: String, CaseIterable {
    case all = "全部"
    case breakOnly = "突破"
    case touchOnly = "触达"
}

struct PriceAlertDraft: Equatable {
    var symbol: String
    var targetPrice: Double?
    var referencePrice: Double?
    var note: String = ""
    var initialMode: AlertCreatorMode = .price

    static func initialTargetPrice(suggestedPrice: Double?, referencePrice: Double?) -> Double? {
        validPrice(suggestedPrice) ?? validPrice(referencePrice)
    }

    static func chartReferencePrice(
        for symbol: String,
        chartSymbol: String?,
        hasLiveUpdate: Bool,
        chartLivePrice: Double?,
        chartCandleClose: Double?
    ) -> Double? {
        let key = normalizedSymbol(symbol)
        guard !key.isEmpty,
              hasLiveUpdate,
              let chartSymbol,
              normalizedSymbol(chartSymbol) == key else { return nil }
        return validPrice(chartLivePrice) ?? validPrice(chartCandleClose)
    }

    private static func validPrice(_ value: Double?) -> Double? {
        guard let value, value.isFinite, value > 0 else { return nil }
        return value
    }

    private static func normalizedSymbol(_ symbol: String) -> String {
        symbol.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
    }
}

enum SignalSortMode: String, CaseIterable {
    case timeDesc = "最新优先"
    case timeAsc = "最早优先"
    case scoreDesc = "评分从高到低"
    case changeDesc = "涨跌% 从高到低"
    case changeAsc = "涨跌% 从低到高"
    case priceDesc = "最新价从高到低"
    case priceAsc = "最新价从低到高"
    case symbolAsc = "商品 A → Z"
    case symbolDesc = "商品 Z → A"
}

struct PriceTickDiff: Equatable {
    let previousText: String
    let direction: Int // +1 bull green, -1 bear red
    let updatedAt: Date
}

enum WatchlistSortColumn {
    case symbol
    case price
    case change
}

enum WatchlistSortMode: String, CaseIterable {
    case custom = "默认排序"
    case playbookZoneNearest = "离供需区最近优先"
    case playbookScoreDesc = "模型评分从高到低"
    case trendlineNearest = "按趋势线位置优先"
    case changeDesc = "24h 涨幅优先"
    case changeAsc = "24h 跌幅优先"
    case priceDesc = "最新价从高到低"
    case priceAsc = "最新价从低到高"
    case symbolAsc = "商品 A → Z"
    case symbolDesc = "商品 Z → A"
    case turnoverDesc = "24h 成交额优先"
}

enum MonitorFeedChannel: Hashable, CaseIterable {
    case mondayFib
    case watchlistScreener
    case weekTouches
    case cloudSignals
    case trendlineBreaks
    case spikeAlerts
    case serverAlerts
    case paperTracks
    case fullHistory
}

@MainActor @Observable
final class WorkspaceStore {
    var tabs: [ChartTabState] = [] {
        didSet { scheduleWorkspacePersist() }
    }
    var activeTabId: UUID {
        didSet { if activeTabId != oldValue { scheduleWorkspacePersist() } }
    }
    @ObservationIgnored var workspacePersistTask: Task<Void, Never>?
    /// Stays false during init so restoring the layout never re-saves half-initialized state.
    @ObservationIgnored var workspacePersistenceReady = false
    var themeMode: ThemeMode {
        didSet { UserDefaults.standard.set(themeMode.rawValue, forKey: "spike.desktop.theme") }
    }
    var accentPreset: AccentPreset {
        didSet { UserDefaults.standard.set(accentPreset.rawValue, forKey: "spike.desktop.accentPreset") }
    }
    var glassMode: GlassAppearanceMode {
        didSet { UserDefaults.standard.set(glassMode.rawValue, forKey: "spike.desktop.glassMode") }
    }
    /// Solid-Canvas Guard: keeps surrounding chrome translucent liquid-glass while locking the K-line canvas 100% opaque for razor-sharp readability.
    var solidCanvasGuard: Bool {
        didSet { UserDefaults.standard.set(solidCanvasGuard, forKey: "spike.desktop.solidCanvasGuard") }
    }
    var effectiveCanvasGlassMode: GlassAppearanceMode {
        (glassMode.isTranslucent && solidCanvasGuard) ? .solid : glassMode
    }
    var indicatorSettings: IndicatorSettings {
        didSet {
            guard oldValue != indicatorSettings else { return }
            indicatorSettings.save()
            for tab in tabs {
                tab.applyIndicatorSettings(indicatorSettings)
            }
        }
    }
    var editingIndicatorTarget: IndicatorSettingsTarget? = nil
    var fibSettings: FibRetracementSettings {
        didSet { fibSettings.save() }
    }
    var candleStyle: CandleStyleSettings {
        didSet { candleStyle.save() }
    }
    var showChartSettingsModal: Bool = false
    var editingFibDrawingId: String? = nil
    var showFibSettingsModal: Bool = false

    // Custom user-created watchlists (1:1 TradingView `创建新列表...`)
    var customWatchlists: [CustomWatchlist] = []
    var activeCustomListId: String? = nil {
        didSet { if activeCustomListId != oldValue { scheduleWorkspacePersist() } }
    }
    var showCreateListModal: Bool = false
    var renamingCustomListId: String? = nil

    // Zero-friction optional personal notification profile (all OFF by default — never affects owner's machine)
    var notificationStorageWarning: String?
    var notificationProfile: UserNotificationProfile {
        didSet {
            if !oldValue.hasAnyCustomChannel && notificationProfile.hasAnyCustomChannel {
                resumeClientAlertSampling()
            }
        }
    }
    /// Independent toggle for SPIKE Playbook V3.0 Two-Stage Retest alerts (1H Swing MSB Forecast + 15m >=30% Deep Rejection Trigger).
    var playbookV3RetestAlertsEnabled: Bool {
        didSet {
            UserDefaults.standard.set(playbookV3RetestAlertsEnabled, forKey: "spike.desktop.playbookV3RetestAlerts.v1")
            if playbookV3RetestAlertsEnabled && !oldValue {
                playbookV3RetestAlertsActivatedMs = Date().timeIntervalSince1970 * 1000.0
                requestMacNotificationPermissionIfNeeded()
            }
        }
    }
    var playbookV3RetestAlertsActivatedMs: Double = 0 {
        didSet {
            UserDefaults.standard.set(playbookV3RetestAlertsActivatedMs, forKey: "spike.desktop.playbookV3RetestAlertsActivatedMs.v1")
        }
    }
    /// Shared BTC-USDT-SWAP 1H benchmark injected by WorkspaceStore for M4-A SMT divergence & M4-B leader rotation.
    var btcBenchmarkH1: [Candle] = []
    /// Shared long-horizon BTC-USDT-SWAP 4H benchmark (~2 years) for V7 TL4H-L3 historical & live BTC 4H green cloud gating.
    var btcBenchmarkH4: [Candle] = []
    @ObservationIgnored var btcBenchmarkFetchedAt: Date = .distantPast
    @ObservationIgnored var btcBenchmarkInFlight: Bool = false
    var showNotificationSettings: Bool = false
    var endpointPreference: EndpointPreference {
        didSet {
            UserDefaults.standard.set(endpointPreference.rawValue, forKey: "spike.desktop.endpoint")
            Task {
                await MonitorAPI.shared.setPreference(endpointPreference)
                await refreshConnection()
                globalSpikeAlarm.reconnect()
            }
        }
    }
    var invertTrackpadHorizontal: Bool {
        didSet { UserDefaults.standard.set(invertTrackpadHorizontal, forKey: "spike.desktop.invertHScroll") }
    }

    var connectionStatus: ConnectionStatus = .connecting {
        didSet {
            if oldValue.isLocal && !connectionStatus.isLocal { resumeClientAlertSampling() }
        }
    }

    // 1:1 TradingView Left Drawing Rail state
    var activeDrawingTool: DrawingToolType = .select
    var magnetMode: MagnetMode = .weak {
        didSet { scheduleWorkspacePersist() }
    }
    var magnetEnabled: Bool {
        get { magnetMode.isEnabled }
        set { magnetMode = newValue ? .weak : .off }
    }
    var stayInDrawingMode: Bool = false {
        didSet { scheduleWorkspacePersist() }
    }
    var drawingsLocked: Bool = false
    var showFavoritesToolbar: Bool = false
    var favoriteDrawingTools: [DrawingToolType] = [.trend, .hline, .rect, .fib, .long, .short]
    var groupSelectedTool: [DrawingToolGroup: DrawingToolType] = [
        .cursor: .select,
        .trendLines: .trend,
        .fib: .fib,
        .projection: .long,
        .shapes: .rect,
        .annotation: .text,
    ]
    var textAnnotationDraft: TextAnnotationDraft? = nil

    func selectDrawingTool(_ tool: DrawingToolType) {
        activeDrawingTool = tool
        if let g = tool.group {
            groupSelectedTool[g] = tool
        }
        activeTab.controller.draftDrawing = nil
    }

    func activeTool(for group: DrawingToolGroup) -> DrawingToolType {
        groupSelectedTool[group] ?? group.defaultTool
    }

    func toggleFavoriteTool(_ tool: DrawingToolType) {
        if let idx = favoriteDrawingTools.firstIndex(of: tool) {
            favoriteDrawingTools.remove(at: idx)
        } else {
            favoriteDrawingTools.append(tool)
        }
        UserDefaults.standard.set(favoriteDrawingTools.map(\.rawValue), forKey: "spike.desktop.favDrawTools")
    }

    // Right sidebar & dock state (compact TradingView default width ~288px, zero truncation)
    var rightSidebarVisible: Bool = true {
        didSet {
            if rightSidebarVisible && !oldValue {
                scheduleVisibleFeedRefreshIfStale()
            }
            scheduleWorkspacePersist()
        }
    }
    var rightSidebarWidth: CGFloat = 288 {
        didSet {
            UserDefaults.standard.set(Double(rightSidebarWidth), forKey: "spike.desktop.sidebarWidth")
        }
    }
    var activeDockTab: RightDockTab = .signals {
        didSet {
            if activeDockTab != oldValue {
                scheduleVisibleFeedRefreshIfStale()
                scheduleWorkspacePersist()
            }
        }
    }
    var selectedSource: SignalSource = .watchlist {
        didSet {
            if selectedSource != oldValue {
                scheduleVisibleFeedRefreshIfStale()
                scheduleWorkspacePersist()
                if selectedSource == .v7Scanner {
                    refreshV7MarketScanIfStale()
                }
            }
        }
    }
    // MARK: - V7 Curated Market Radar State (Read-Only)
    var v7ScanMode: PlaybookV7ScanMode = .swing1H {
        didSet {
            if v7ScanMode != oldValue, selectedSource == .v7Scanner {
                refreshV7MarketScanIfStale(mode: v7ScanMode)
            }
        }
    }
    var v7DirectionFilter: PlaybookV7DirectionFilter = .all
    var v7ShowFinishedHits: Bool = true
    var v7ScanLimit: PlaybookV7ScanLimit = .top60 {
        didSet {
            if v7ScanLimit != oldValue {
                if workspacePersistenceReady {
                    UserDefaults.standard.set(v7ScanLimit.rawValue, forKey: "spike.desktop.v7ScanLimit.v1")
                    if selectedSource == .v7Scanner {
                        refreshV7MarketScan(mode: v7ScanMode, force: true)
                    }
                }
            }
        }
    }
    var v7HitsByMode: [PlaybookV7ScanMode: [PlaybookV7ScanHit]] = [:]
    private struct V7ScanProgress {
        let limit: Int
        let scheduledClose: Double?
        var total: Int
        var completed = 0
        var unavailable = 0
    }
    private var v7Progress: [PlaybookV7ScanMode: V7ScanProgress] = [:]
    var v7Scanning: Bool { !v7Progress.isEmpty }
    var v7ScanningMode: PlaybookV7ScanMode? { v7Progress[v7ScanMode] != nil ? v7ScanMode : nil }
    var v7ScanCompleted: Int { v7Progress[v7ScanMode]?.completed ?? 0 }
    var v7ScanTotal: Int { v7Progress[v7ScanMode]?.total ?? 0 }
    var v7UnavailableCount: [PlaybookV7ScanMode: Int] = [:]
    var v7LastScannedAt: [PlaybookV7ScanMode: Date] = [:]
    var v7LastUniverseCount: [PlaybookV7ScanMode: Int] = [:]
    var v7SelectedHitId: String? = nil
    @ObservationIgnored private var v7ScanTasks: [PlaybookV7ScanMode: Task<Void, Never>] = [:]
    @ObservationIgnored private var v7CloseTask: Task<Void, Never>?
    @ObservationIgnored private var v7PowerObservers: [NSObjectProtocol] = []
    var screenerAsOf: Date?
    var lastLocalSampleAt: Date?
    var tickerFailure: String?
    var tickerRoute = ""
    var feedHealth = FeedHealth()
    var watchlistSortMode: WatchlistSortMode = .custom {
        didSet { scheduleWorkspacePersist() }
    }
    var watchlistSymbols: [String] = []
    /// Symbols explicitly removed by the user from the full OKX USDT.P watchlist.
    var removedWatchlistSymbols: Set<String> = []
    /// Signal event keys (`"<sourceRaw>|<eventId>"`) explicitly removed by the user from 月 / 周 / 云 / 趋 lists.
    var hiddenSignalKeys: Set<String> = []
    /// Symbol color flags matching TradingView flagged lists (persisted locally).
    var symbolFlags: [String: SymbolFlagColor] = [:] {
        didSet { flagRevision &+= 1 }
    }
    var flaggedOrder: [String] = [] {
        didSet { flagRevision &+= 1 }
    }
    /// Lightweight monotonically increasing token for NativeWatchlistTableView flag badge refreshes.
    var flagRevision: Int = 0
    var lastUsedFlagColor: SymbolFlagColor = .red
    var selectedFlagColorFilter: SymbolFlagColor? = nil
    var sideFilter: TouchSideFilter = .all
    static let weekTouchSideKey = "spike.desktop.weekTouchSide.v1"
    var weekTouchSide: TouchSideFilter = .all {
        didSet { UserDefaults.standard.set(weekTouchSide.rawValue, forKey: Self.weekTouchSideKey) }
    }
    var trendKindFilter: TrendKindFilter = .all
    /// Watchlist screener filter state (persisted locally; hidden behind minimalist header funnel icon).
    var watchlistFilter: WatchlistFilterState = WatchlistFilterState() {
        didSet {
            if let data = try? JSONEncoder().encode(watchlistFilter) {
                UserDefaults.standard.set(data, forKey: "spike.desktop.watchlistFilter.v1")
            }
        }
    }
    /// Per-source rolling time windows for signal monitor lists (周 defaults 5D cap, 月 7D, 云 5D, 趋 3D).
    var signalTimeWindows: [String: SignalTimeWindow] = [:] {
        didSet {
            let raw = signalTimeWindows.mapValues(\.rawValue)
            UserDefaults.standard.set(raw, forKey: "spike.desktop.signalTimeWindows.v1")
        }
    }
    /// Per-source same-symbol deduplication (keeps newest event per coin; defaults ON for 趋 & 云).
    var dedupeSignalBySymbol: [String: Bool] = [
        SignalSource.trendlineBreak.rawValue: true,
        SignalSource.cloud12H.rawValue: true,
    ] {
        didSet {
            UserDefaults.standard.set(dedupeSignalBySymbol, forKey: "spike.desktop.signalDedupe.v1")
        }
    }
    /// Optional US-stock filter for signal monitor lists (月 / 周 / 云 / 趋).
    var hideStocksInSignals: Bool = false {
        didSet {
            UserDefaults.standard.set(hideStocksInSignals, forKey: "spike.desktop.hideStocksInSignals.v1")
        }
    }
    /// Watermark timestamp (ms) below which historical spike resonance batches are hidden after user clear.
    var clearedAlertBatchesBeforeMs: Double = 0 {
        didSet {
            UserDefaults.standard.set(clearedAlertBatchesBeforeMs, forKey: "spike.desktop.clearedAlertBatchesMs.v1")
        }
    }
    var dismissedAlertBatchIds: Set<Int> = [] {
        didSet {
            UserDefaults.standard.set(Array(dismissedAlertBatchIds), forKey: "spike.desktop.dismissedAlertBatchIds.v1")
        }
    }
    /// Legacy compatibility bridge for 24H toggle tests/callers: updates all 4 signal monitor lists.
    var onlyRecent24H: Bool {
        get {
            let target: SignalSource = [.weekTouch, .cloud12H, .trendlineBreak].contains(selectedSource)
                ? selectedSource
                : .trendlineBreak
            return timeWindow(for: target) == .h24
        }
        set {
            for src in [SignalSource.weekTouch, .cloud12H, .trendlineBreak] {
                setTimeWindow(newValue ? .h24 : .all, for: src)
            }
        }
    }
    /// Watermark of the latest triggered price alert already seen by the user (prevents pending alerts from showing a red badge).
    var lastSeenTriggeredAlertMs: Double = 0 {
        didSet {
            UserDefaults.standard.set(lastSeenTriggeredAlertMs, forKey: "spike.desktop.lastSeenAlertMs")
        }
    }
    var sortMode: SignalSortMode = .timeDesc
    var signalSearch: String = ""
    // Keep the user's explicit choice across chart changes, within this launch only.
    var orderAccountID: String?
    var chartAccount: DesktopOrder.Account = .paper
    var orderSession: DesktopOrderSession?

    let paperChart = PaperChartSession()

    // Presentation only. Keep the book connected for direction checks even
    // with all annotations hidden, and discard unfinished pointer gestures.
    var showTradeLevels = UserDefaults.standard.object(forKey: "spike.desktop.tradeLevels") as? Bool ?? true {
        didSet {
            UserDefaults.standard.set(showTradeLevels, forKey: "spike.desktop.tradeLevels")
            if !showTradeLevels {
                orderSession?.chartDrag = nil
                paperChart.cancelDrag()
                paperChart.hover = nil
                paperChart.showAll = false
                activeTab.controller.hoveringOrderLevel = false
            }
        }
    }
    var showTradeBox = UserDefaults.standard.object(forKey: "spike.desktop.tradeBox") as? Bool ?? true {
        didSet { UserDefaults.standard.set(showTradeBox, forKey: "spike.desktop.tradeBox") }
    }

    var paperChartContext: PaperChartSession.Context? {
        let tab = activeTab
        let selected = orderSession?.account ?? chartAccount
        guard orderContext != nil, selected.isPaper ||
            (selected.environment == "okx_live" && selected.id != DesktopOrder.Account.paper.id &&
             !selected.id.isEmpty && (orderSession?.account != nil || orderAccountID == selected.id)) else { return nil }
        return .init(tab: tab.id, symbol: tab.symbol, period: tab.effectivePeriod, account: selected)
    }

    var orderContext: String? {
        let tab = activeTab
        guard !tab.blocksMarketRadar, tab.controller.historyWindow == nil, tab.controller.historyTime == nil,
              !tab.controller.restoringHistory, tab.symbol.hasSuffix("-USDT-SWAP") else { return nil }
        return "\(tab.id)-\(tab.symbol)"
    }

    func dismissOrderStep() {
        if orderSession?.chartDrag != nil { orderSession?.chartDrag = nil; return }
        if paperChart.cancelDrag() { return }
        if let session = orderSession, session.review != nil {
            session.edit()
        } else {
            orderSession = nil
        }
    }

    func toggleOrderPanel() {
        if orderSession != nil {
            orderSession = nil
        } else if orderContext != nil {
            orderSession = DesktopOrderSession(symbol: activeTab.symbol, tabID: activeTab.id, preferredAccount: orderAccountID)
        }
    }

    var showSymbolPicker: Bool = false
    var symbolPickerInitialQuery: String = ""
    var symbolPickerAddToWatchlist: Bool = false
    var showQuickPeriodPicker: Bool = false
    var quickPeriodInitialDigit: String = ""
    var chartDatePicker: ChartDatePickerMode?
    var showBookletSheet: Bool = false
    var selectedPaperTrack: String = "spike"
    var selectedPaperPositionId: Int?
    var selectedEventId: String?

    // Watchlist & signal list price tick diff coloring (+1 up / -1 down) & lightweight toast banner
    var priceFlashDirection: [String: Int] = [:]
    var priceTickDiffs: [String: PriceTickDiff] = [:]
    var toastMessage: String?
    var flashClearTask: Task<Void, Never>?
    var toastClearTask: Task<Void, Never>?
    var tickerPollingTask: Task<Void, Never>?

    static let defaultWatchlistSymbols: [String] = [
        "BTC-USDT-SWAP", "ETH-USDT-SWAP", "XAU-USDT-SWAP", "SOL-USDT-SWAP",
        "XRP-USDT-SWAP", "BNB-USDT-SWAP", "DOGE-USDT-SWAP", "SUI-USDT-SWAP",
        "HYPE-USDT-SWAP", "PEPE-USDT-SWAP", "ZEC-USDT-SWAP", "ADA-USDT-SWAP",
        "LINK-USDT-SWAP", "AVAX-USDT-SWAP", "LTC-USDT-SWAP", "AAVE-USDT-SWAP",
        "UNI-USDT-SWAP", "WIF-USDT-SWAP", "TRUMP-USDT-SWAP", "ENA-USDT-SWAP",
        "ARB-USDT-SWAP", "OP-USDT-SWAP", "DOT-USDT-SWAP", "NEAR-USDT-SWAP",
    ]

    // Live market & signal feeds
    var marketItems: [MondayFibMarketItem] = [] {
        didSet { marketBatchVersion &+= 1 }
    }
    var marketQuotes: [String: Double] = [:]
    var okxTickers: [String: OkxSwapTickerInfo] = [:] {
        didSet { marketBatchVersion &+= 1 }
    }
    /// All-market Watchlist screener snapshot (`/api/watchlist-screener`: category, 12H/4H/1H cloud, live 4H trendline, 3d Monday reclaims).
    var screenerItems: [String: WatchlistScreenerEntry] = [:] {
        didSet { screenerVersion &+= 1 }
    }
    var screenerCoverage: WatchlistScreenerCoverage?
    var screenerVersion: Int = 0
    /// Fallback OKX public `instCategory` map (`1` crypto, `3` stocks, `4` commodities) for remote/offline mode.
    var okxInstrumentCategories: [String: String] = [:] {
        didSet { screenerVersion &+= 1 }
    }
    var hasFetchedOkxCategories: Bool = false
    /// Incremented ONLY on batch market refreshes (every ~5s), NEVER on single-symbol WebSocket live ticks.
    /// Allows NativeWatchlistTableView and sorted-list caches to completely ignore 10Hz tick invalidations.
    var marketBatchVersion: Int = 0
    /// Direct point-to-point live tick callback for NativeWatchlistTableView to update ONLY the visible row cell in-place.
    @ObservationIgnored var onLiveQuoteTick: ((String) -> Void)?
    /// Non-observed mirrors of live quotes & digit diffs so 120Hz NSTableView & watchlist sorting NEVER register
    /// SwiftUI `@Observable` dependencies on 10Hz WebSocket ticks.
    @ObservationIgnored var rawQuotesSnapshot: [String: Double] = [:]
    @ObservationIgnored var rawPriceTickDiffs: [String: PriceTickDiff] = [:]
    /// Memoized sorted watchlist snapshots keyed by structural inputs (avoids re-sorting 280+ symbols during scroll or live ticks).
    @ObservationIgnored var watchlistCacheKey: Int = 0
    @ObservationIgnored var watchlistCacheValid: Bool = false
    @ObservationIgnored var watchlistCacheValue: [String] = []
    @ObservationIgnored var flaggedCacheKey: Int = 0
    @ObservationIgnored var flaggedCacheValue: [String] = []
    var weekTouches: [TouchReclaimItem] = []
    var cloudSignals: [CloudSignalItem] = []
    var trendlineBreaks: [TrendlineBreakItem] = []
    var alertBatches: [SpikeAlertBatch] = []
    var priceAlerts: [PriceAlertItem] = []
    var localPriceAlerts: [PriceAlertItem] = []
    var alertRules: [AlertRuleItem] = AlertRuleItem.fallbackDefaults
    var localAlertRules: [AlertRuleItem] = LocalSignalAlertEngine.localDefaultRules()
    var customConditionAlerts: [CustomConditionAlertItem] = []
    var localCustomConditionAlerts: [CustomConditionAlertItem] = []
    var alertTriggerLogs: [AlertTriggerLogItem] = []
    var localAlertTriggerLogs: [AlertTriggerLogItem] = []
    let localSignalScanner = LocalSignalAlertScanner()
    let globalSpikeAlarm = GlobalSpikeAlarmController()
    var localSignalTask: Task<Void, Never>?
    var alertChannels: AlertChannelOverview = .init(telegramConfigured: false, barkConfigured: false)
    var lastSyncedWatchlistSig: String = ""
    var alertDraft: PriceAlertDraft? = nil
    var paperTracks: [String: PaperTrackSnapshot] = [:]
    var lastSyncAt: Date?
    var feedError: String?
    /// Offline full-history K-line status per symbol (local SSD store on the monitor host).
    var fullHistoryBySymbol: [String: FullHistorySymbolStatus] = [:]
    var fullHistoryPollTask: Task<Void, Never>?

    var lastTickerFetchAt: Date = .distantPast
    @ObservationIgnored private var tickerRefreshInFlight = false
    @ObservationIgnored var latestChartTick: DesktopChartTick?
    // Keep display-only monitor prices out of the independent V3 scanner even
    // during a transition from server alerts to client alerts.
    @ObservationIgnored var clientAlertQuotes: [String: Double] = [:]
    /// Tracks whether the macOS app is currently foreground-active for adaptive polling & timer throttling.
    var isAppActive: Bool = true
    /// Per-channel last successful fetch timestamp driving tiered on-demand polling.
    var feedLastFetchedAt: [MonitorFeedChannel: Date] = [:]
    /// Channels currently in-flight to prevent overlapping duplicate requests across timer & tab switches.
    var inFlightFeedChannels: Set<MonitorFeedChannel> = []
    @ObservationIgnored var appLifecycleObservers: [NSObjectProtocol] = []

    // Strategy booklet & backtest replay state
    var researchBooklet: ResearchBookletPayload?
    var bookletHistory: [String: BookletHistoryPayload] = [:]
    var backtestPages: [String: StrategyBacktestPage] = [:]
    var backtestSearch: String = ""
    var backtestOriginFilter: BacktestOriginFilter = .all
    var backtestLoading: Bool = false
    var selectedBacktestTradeId: Int?
    var paperExtraClosed: [String: [PaperPositionItem]] = [:]
    var paperHistoryHasMore: [String: Bool] = [:]
    var paperHistoryNextOffset: [String: Int] = [:]
    var paperHistoryLoading: Bool = false

    var pollingTask: Task<Void, Never>?

    init() {
        let savedTheme = ThemeMode(rawValue: UserDefaults.standard.string(forKey: "spike.desktop.theme") ?? "tvClassic") ?? .tvClassic
        let savedAccent = AccentPreset(rawValue: UserDefaults.standard.string(forKey: "spike.desktop.accentPreset") ?? "tvBlue") ?? .tvBlue
        let savedGlass = GlassAppearanceMode(rawValue: UserDefaults.standard.string(forKey: "spike.desktop.glassMode") ?? "liquid") ?? .liquid
        let savedSolidGuard: Bool = UserDefaults.standard.object(forKey: "spike.desktop.solidCanvasGuard") == nil
            ? true
            : UserDefaults.standard.bool(forKey: "spike.desktop.solidCanvasGuard")
        let savedEp = EndpointPreference(rawValue: UserDefaults.standard.string(forKey: "spike.desktop.endpoint") ?? "auto") ?? .auto
        let loadedIndicators = IndicatorSettings.load()
        let loadedFib = FibRetracementSettings.load()
        let loadedNotify = ProcessInfo.processInfo.environment["XCTestConfigurationFilePath"] == nil
            ? NotificationVault().load() : NotificationVault.Loaded(profile: .default)
        self.themeMode = savedTheme
        self.accentPreset = savedAccent
        self.glassMode = savedGlass
        self.solidCanvasGuard = savedSolidGuard
        self.indicatorSettings = loadedIndicators
        self.fibSettings = loadedFib
        self.candleStyle = CandleStyleSettings.load()
        self.notificationProfile = loadedNotify.profile
        self.notificationStorageWarning = loadedNotify.warning
        self.playbookV3RetestAlertsEnabled = UserDefaults.standard.object(forKey: "spike.desktop.playbookV3RetestAlerts.v1") == nil
            ? true
            : UserDefaults.standard.bool(forKey: "spike.desktop.playbookV3RetestAlerts.v1")
        self.playbookV3RetestAlertsActivatedMs = UserDefaults.standard.double(forKey: "spike.desktop.playbookV3RetestAlertsActivatedMs.v1")
        if let rawAlerts = UserDefaults.standard.data(forKey: "spike.desktop.localPriceAlerts.v1"),
           let decodedAlerts = try? JSONDecoder().decode([PriceAlertItem].self, from: rawAlerts) {
            self.localPriceAlerts = decodedAlerts
        }
        if let rawCond = UserDefaults.standard.data(forKey: "spike.desktop.localConditionAlerts.v1"),
           let decodedCond = try? JSONDecoder().decode([CustomConditionAlertItem].self, from: rawCond) {
            self.localCustomConditionAlerts = decodedCond
        }
        if let rawLocalRules = UserDefaults.standard.data(forKey: "spike.desktop.localAlertRules.v1"),
           let decodedRules = try? JSONDecoder().decode([AlertRuleItem].self, from: rawLocalRules) {
            self.localAlertRules = LocalSignalAlertEngine.mergeLocalRules(saved: decodedRules)
        }
        if let rawLocalLogs = UserDefaults.standard.data(forKey: "spike.desktop.localTriggerLogs.v1"),
           let decodedLogs = try? JSONDecoder().decode([AlertTriggerLogItem].self, from: rawLocalLogs) {
            self.localAlertTriggerLogs = decodedLogs
        }
        self.endpointPreference = savedEp
        if let rawLists = UserDefaults.standard.data(forKey: "spike.desktop.customWatchlists.v1"),
           let decoded = try? JSONDecoder().decode([CustomWatchlist].self, from: rawLists) {
            self.customWatchlists = decoded
        }
        self.invertTrackpadHorizontal = UserDefaults.standard.bool(forKey: "spike.desktop.invertHScroll")
        if let rawFilter = UserDefaults.standard.data(forKey: "spike.desktop.watchlistFilter.v1"),
           let decodedFilter = SettingsPersistence.decodeMerged(WatchlistFilterState.self, from: rawFilter, defaultValue: WatchlistFilterState()) {
            self.watchlistFilter = decodedFilter
        }
        if let savedSide = UserDefaults.standard.string(forKey: Self.weekTouchSideKey) {
            self.weekTouchSide = TouchSideFilter(rawValue: savedSide) ?? .all
        }
        if let rawWin = UserDefaults.standard.dictionary(forKey: "spike.desktop.signalTimeWindows.v1") as? [String: String] {
            var parsed: [String: SignalTimeWindow] = [:]
            for (k, v) in rawWin {
                if let w = SignalTimeWindow(rawValue: v) {
                    parsed[k] = (k == SignalSource.weekTouch.rawValue && (w == .d7 || w == .d14 || w == .all)) ? .d5 : w
                }
            }
            self.signalTimeWindows = parsed
        }
        if let rawDedupe = UserDefaults.standard.dictionary(forKey: "spike.desktop.signalDedupe.v1") as? [String: Bool] {
            self.dedupeSignalBySymbol = rawDedupe
        }
        self.hideStocksInSignals = UserDefaults.standard.bool(forKey: "spike.desktop.hideStocksInSignals.v1")
        self.clearedAlertBatchesBeforeMs = UserDefaults.standard.double(forKey: "spike.desktop.clearedAlertBatchesMs.v1")
        if let rawDismissedBatches = UserDefaults.standard.array(forKey: "spike.desktop.dismissedAlertBatchIds.v1") as? [Int] {
            self.dismissedAlertBatchIds = Set(rawDismissedBatches)
        }
        self.lastSeenTriggeredAlertMs = UserDefaults.standard.double(forKey: "spike.desktop.lastSeenAlertMs")
        let savedW = UserDefaults.standard.double(forKey: "spike.desktop.sidebarWidth")
        if savedW >= 264 && savedW <= 440 {
            self.rightSidebarWidth = CGFloat(savedW)
        }
        if let savedList = UserDefaults.standard.stringArray(forKey: "spike.desktop.watchlist"), !savedList.isEmpty {
            // Migrate delisted TON-USDT-SWAP to live XAU-USDT-SWAP so no dead "—" row lingers
            var migrated = savedList.map { $0 == "TON-USDT-SWAP" ? "XAU-USDT-SWAP" : $0 }
            var seen = Set<String>()
            migrated = migrated.filter { seen.insert($0).inserted }
            self.watchlistSymbols = migrated
            if migrated != savedList {
                UserDefaults.standard.set(migrated, forKey: "spike.desktop.watchlist")
            }
        } else {
            self.watchlistSymbols = Self.defaultWatchlistSymbols
        }
        if let savedRemoved = UserDefaults.standard.stringArray(forKey: "spike.desktop.watchlistRemoved") {
            self.removedWatchlistSymbols = Set(savedRemoved.map { $0.uppercased() })
        }
        if let savedHiddenSignals = UserDefaults.standard.stringArray(forKey: "spike.desktop.hiddenSignals.v1") {
            self.hiddenSignalKeys = Set(savedHiddenSignals)
        }
        var decodedFlags: [String: SymbolFlagColor] = [:]
        if let rawFlags = UserDefaults.standard.dictionary(forKey: "spike.desktop.symbolFlags") as? [String: String] {
            for (k, v) in rawFlags {
                if let c = SymbolFlagColor(rawValue: v) {
                    decodedFlags[k.uppercased()] = c
                }
            }
        }
        self.symbolFlags = decodedFlags
        if let savedOrder = UserDefaults.standard.stringArray(forKey: "spike.desktop.flaggedOrder") {
            let valid = savedOrder.map { $0.uppercased() }.filter { decodedFlags[$0] != nil }
            let missing = decodedFlags.keys.filter { !valid.contains($0) }.sorted()
            self.flaggedOrder = valid + missing
        } else {
            self.flaggedOrder = decodedFlags.keys.sorted()
        }
        if let rawColor = UserDefaults.standard.string(forKey: "spike.desktop.lastFlagColor"),
           let c = SymbolFlagColor(rawValue: rawColor) {
            self.lastUsedFlagColor = c
        }
        if let savedFavs = UserDefaults.standard.stringArray(forKey: "spike.desktop.favDrawTools") {
            let parsed = savedFavs.compactMap(DrawingToolType.init(rawValue:))
            if !parsed.isEmpty {
                self.favoriteDrawingTools = parsed
            }
        }

        let restored = Self.restoredTabs(indicatorSettings: loadedIndicators)
        self.tabs = restored.tabs
        self.activeTabId = restored.tabs[restored.activeIndex].id
        if let ws = restored.workspace {
            self.magnetMode = MagnetMode(rawValue: ws.magnetMode) ?? .weak
            self.stayInDrawingMode = ws.stayInDrawingMode
            self.rightSidebarVisible = ws.rightSidebarVisible
            self.activeDockTab = RightDockTab(rawValue: ws.activeDockTab) ?? .signals
            self.selectedSource = SignalSource(rawValue: ws.selectedSource) ?? .watchlist
            self.watchlistSortMode = WatchlistSortMode(rawValue: ws.watchlistSortMode) ?? .custom
            if let cid = ws.activeCustomListId, self.customWatchlists.contains(where: { $0.id == cid }) {
                self.activeCustomListId = cid
            }
        }
        for tab in self.tabs {
            wirePersistence(for: tab)
        }
        if ProcessInfo.processInfo.environment["XCTestConfigurationFilePath"] == nil {
            self.loadV7RadarHistory()
        }
        self.workspacePersistenceReady = true

        // Immediately start off-thread pre-rendering of bundled 40x40px circular coin icons so first scroll is warm at 120Hz.
        CoinIconProvider.shared.preheat(symbols: self.watchlistSymbols)
    }

    func addToWatchlist(_ symbol: String) {
        let norm = symbol.uppercased()
        if let cid = activeCustomListId, let idx = customWatchlists.firstIndex(where: { $0.id == cid }) {
            if !customWatchlists[idx].symbols.contains(norm) {
                customWatchlists[idx].symbols.insert(norm, at: 0)
                saveCustomWatchlists()
            }
            return
        }
        removedWatchlistSymbols.remove(norm)
        UserDefaults.standard.set(Array(removedWatchlistSymbols), forKey: "spike.desktop.watchlistRemoved")
        if !watchlistSymbols.contains(norm) {
            watchlistSymbols.insert(norm, at: 0)
            UserDefaults.standard.set(watchlistSymbols, forKey: "spike.desktop.watchlist")
        }
    }

    func removeFromWatchlist(_ symbol: String) {
        let norm = symbol.uppercased()
        if let cid = activeCustomListId, let idx = customWatchlists.firstIndex(where: { $0.id == cid }) {
            customWatchlists[idx].symbols.removeAll { $0 == norm }
            saveCustomWatchlists()
            return
        }
        watchlistSymbols.removeAll { $0 == norm }
        removedWatchlistSymbols.insert(norm)
        UserDefaults.standard.set(watchlistSymbols, forKey: "spike.desktop.watchlist")
        UserDefaults.standard.set(Array(removedWatchlistSymbols), forKey: "spike.desktop.watchlistRemoved")
    }

    // MARK: - Signal List Row Removal (月 / 周 / 云 / 趋)

    static func signalHideKey(source: SignalSource, id: String) -> String {
        "\(source.rawValue)|\(id)"
    }

    func isSignalHidden(source: SignalSource, id: String) -> Bool {
        hiddenSignalKeys.contains(Self.signalHideKey(source: source, id: id))
    }

    func dismissSignal(source: SignalSource, id: String, symbol: String) {
        let key = Self.signalHideKey(source: source, id: id)
        hiddenSignalKeys.insert(key)
        UserDefaults.standard.set(Array(hiddenSignalKeys), forKey: "spike.desktop.hiddenSignals.v1")
        if selectedEventId == id {
            selectedEventId = nil
        }
        showToast("已从\(source.title)移除 \(PriceFormatter.shortSymbol(symbol))")
    }

    func hiddenSignalCount(for source: SignalSource) -> Int {
        let prefix = "\(source.rawValue)|"
        return hiddenSignalKeys.reduce(0) { $0 + ($1.hasPrefix(prefix) ? 1 : 0) }
    }

    func restoreHiddenSignals(for source: SignalSource) {
        let prefix = "\(source.rawValue)|"
        let before = hiddenSignalKeys.count
        hiddenSignalKeys = hiddenSignalKeys.filter { !$0.hasPrefix(prefix) }
        let restored = before - hiddenSignalKeys.count
        UserDefaults.standard.set(Array(hiddenSignalKeys), forKey: "spike.desktop.hiddenSignals.v1")
        if restored > 0 {
            showToast("已恢复\(source.title)中 \(restored) 条已移除信号")
        }
    }


    var activeTab: ChartTabState {
        tabs.first(where: { $0.id == activeTabId }) ?? tabs[0]
    }

    var hasModalOverlayOpen: Bool {
        globalSpikeAlarm.shouldPresentOverlay || showSymbolPicker || showQuickPeriodPicker || chartDatePicker != nil || showBookletSheet || alertDraft != nil || textAnnotationDraft != nil || editingIndicatorTarget != nil || showFibSettingsModal || showChartSettingsModal || showNotificationSettings || showCreateListModal || renamingCustomListId != nil
    }

    func start() {
        guard ProcessInfo.processInfo.environment["XCTestConfigurationFilePath"] == nil else { return }
        isAppActive = NSApp?.isActive ?? true
        installAppLifecycleObservers()
        startV7CloseScans()

        Task {
            await MonitorAPI.shared.setPreference(endpointPreference)
            await refreshConnection()
            globalSpikeAlarm.start()
            await loadBookletAndBacktest(track: selectedPaperTrack)
            await refreshBtcBenchmarkH1IfNeeded(force: true)
        }
        if playbookV3RetestAlertsEnabled {
            requestMacNotificationPermissionIfNeeded()
        }
        activeTab.activate()

        pollingTask?.cancel()
        pollingTask = Task { [weak self] in
            while !Task.isCancelled {
                await self?.refreshAllFeeds()
                let delaySec = Self.nextFeedPollDelaySeconds(isAppActive: self?.isAppActive ?? true)
                try? await Task.sleep(for: .seconds(delaySec))
            }
        }

        // Adaptive OKX SWAP ticker stream (2.5s active watchlist/local-alerts -> 8s folded -> 5s/25s background)
        tickerPollingTask?.cancel()
        tickerPollingTask = Task { [weak self] in
            while !Task.isCancelled {
                await self?.refreshOkxTickers()
                let delaySec = self?.currentTickerPollDelaySeconds() ?? 2.5
                try? await Task.sleep(for: .milliseconds(Int((delaySec * 1000.0).rounded())))
            }
        }

        // Independent client-side causal indicator alert engine (runs ONLY on standalone/remote Macs or custom-channel mode; 0% host CPU)
        localSignalTask?.cancel()
        localSignalTask = Task { [weak self] in
            while !Task.isCancelled {
                await self?.tickLocalSignalAlertEngine()
                try? await Task.sleep(for: .seconds(10))
            }
        }
    }

    private func installAppLifecycleObservers() {
        for token in appLifecycleObservers {
            NotificationCenter.default.removeObserver(token)
        }
        appLifecycleObservers.removeAll()

        let nc = NotificationCenter.default
        let activeObs = nc.addObserver(forName: NSApplication.didBecomeActiveNotification, object: nil, queue: .main) { [weak self] _ in
            Task { @MainActor [weak self] in
                guard let self else { return }
                let wasInactive = !self.isAppActive
                self.isAppActive = true
                if wasInactive {
                    self.scheduleVisibleFeedRefreshIfStale(minStaleSeconds: 6.0)
                    if Date().timeIntervalSince(self.lastTickerFetchAt) >= 3.0 {
                        Task { [weak self] in await self?.refreshOkxTickers() }
                    }
                }
            }
        }
        let resignObs = nc.addObserver(forName: NSApplication.didResignActiveNotification, object: nil, queue: .main) { [weak self] _ in
            Task { @MainActor [weak self] in
                self?.isAppActive = false
            }
        }
        let terminateObs = nc.addObserver(forName: NSApplication.willTerminateNotification, object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated {
                self?.persistWorkspaceNow()
            }
        }
        appLifecycleObservers = [activeObs, resignObs, terminateObs]

        let power = NSWorkspace.shared.notificationCenter
        for token in v7PowerObservers { power.removeObserver(token) }
        v7PowerObservers = [
            power.addObserver(forName: NSWorkspace.willSleepNotification, object: nil, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated { self?.stopV7CloseScans() }
            },
            power.addObserver(forName: NSWorkspace.didWakeNotification, object: nil, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated { self?.startV7CloseScans() }
            }
        ]
    }

    private func resumeClientAlertSampling() {
        guard tickerPollingTask != nil, !tickerRefreshInFlight, usesLocalPriceAlerts else { return }
        Task { [weak self] in await self?.refreshOkxTickers() }
    }

    func refreshOkxTickers(using source: any DesktopTickerSource = MonitorAPI.shared) async {
        guard !tickerRefreshInFlight else { return }
        tickerRefreshInFlight = true
        defer { tickerRefreshInFlight = false }
        let fetched: [String: OkxSwapTickerInfo]
        // Keep direct sampling for client alerts, including mid-request route changes.
        if !usesLocalPriceAlerts, let (baseline, feed) = await source.localTickerInputs(),
           !usesLocalPriceAlerts,
           let local = baseline.merging(feed, at: Date(), latestChartTick: latestChartTick) {
            fetched = local
            tickerRoute = "本机快照"
            clientAlertQuotes.removeAll(keepingCapacity: true)
        } else {
            guard !Task.isCancelled else { return }
            fetched = await source.fetchOkxSwapTickers()
            guard !Task.isCancelled else { return }
            guard fetched.values.contains(where: { $0.last.isFinite && $0.last > 0 }) else {
                tickerFailure = "OKX 报价请求失败或响应为空"
                return
            }
            tickerRoute = "OKX 直连"
            clientAlertQuotes = fetched.mapValues(\.last).filter { $0.value > 0 }
        }
        if isAppActive && rightSidebarVisible && activeDockTab == .signals {
            let oldMap = okxTickers.mapValues(\.last)
            let newMap = fetched.mapValues(\.last)
            recordPriceFlashes(old: oldMap, new: newMap)
        }
        tickerFailure = nil
        okxTickers = fetched
        for (sym, info) in fetched where info.last > 0 {
            marketQuotes[sym] = info.last
            rawQuotesSnapshot[sym] = info.last
        }
        if usesLocalPriceAlerts {
            if !clientAlertQuotes.isEmpty { lastLocalSampleAt = Date() }
            evaluateAllLocalPriceAlerts(quotes: clientAlertQuotes)
        }
        if lastTickerFetchAt == .distantPast {
            // One-shot background icon preheat so first Watchlist scroll hits warm memory cache at 120Hz
            CoinIconProvider.shared.preheat(symbols: allWatchlistSymbols)
        }
        if !hasFetchedOkxCategories {
            hasFetchedOkxCategories = true
            Task { [weak self] in
                let cats = await MonitorAPI.shared.fetchOkxSwapInstrumentCategories()
                guard !cats.isEmpty else {
                    self?.hasFetchedOkxCategories = false
                    return
                }
                self?.okxInstrumentCategories = cats
            }
        }
        lastTickerFetchAt = Date()
    }

    func refreshConnection() async {
        connectionStatus = await MonitorAPI.shared.probe()
    }

    func refreshBtcBenchmarkH1IfNeeded(force: Bool = false) async {
        guard !btcBenchmarkInFlight else { return }
        if !force && !btcBenchmarkH1.isEmpty && Date().timeIntervalSince(btcBenchmarkFetchedAt) < 600 {
            return
        }
        btcBenchmarkInFlight = true
        defer { btcBenchmarkInFlight = false }
        let endMs = Int64(Date().timeIntervalSince1970 * 1000)
        let startMs = endMs - Int64(90 * 86_400 * 1000) // ~90d (2160 1H bars)
        let fetched = await MonitorAPI.shared.fetchOkxHistoricalCandles(
            instId: "BTC-USDT-SWAP", period: .h1, startMs: startMs, endMs: endMs, maxPages: 8
        )
        let h4StartMs = endMs - Int64(730 * 86_400 * 1000) // ~2y (4380 4H bars) so historical TL4H-L3 always has BTC 4H cloud
        let fetchedH4 = await MonitorAPI.shared.fetchOkxHistoricalCandles(
            instId: "BTC-USDT-SWAP", period: .h4, startMs: h4StartMs, endMs: endMs, maxPages: 16
        )
        if fetchedH4.contains(where: { $0.close.isFinite && $0.close > 0 }) {
            applyBtcBenchmarkH4(fetchedH4)
        }
        guard fetched.contains(where: { $0.close.isFinite && $0.close > 0 }) else { return }
        btcBenchmarkFetchedAt = Date()
        applyBtcBenchmarkH1(fetched)
    }

    private func applyBtcBenchmarkH4(_ candles: [Candle]) {
        var byTime: [Double: Candle] = [:]
        for c in btcBenchmarkH4 { byTime[c.time] = c }
        for c in candles where c.isValid && c.close > 0 { byTime[c.time] = c }
        let merged = byTime.values.sorted { $0.time < $1.time }
        btcBenchmarkH4 = merged
        for tab in tabs {
            tab.mergeBtcBenchmarkH4(merged)
            if tab.overlayConfig.showPlaybookModelsV7 {
                tab.recomputeIndicators()
            }
        }
    }

    func ingestBtcBenchmarkH1(_ candles: [Candle]) {
        guard candles.count >= 120, let latest = candles.last?.time else { return }
        if let curLatest = btcBenchmarkH1.last?.time, curLatest > latest + 1.0 && btcBenchmarkH1.count >= candles.count {
            return
        }
        btcBenchmarkFetchedAt = Date()
        applyBtcBenchmarkH1(candles)
    }

    private func applyBtcBenchmarkH1(_ candles: [Candle]) {
        btcBenchmarkH1 = candles
        for tab in tabs {
            tab.btcBenchmarkH1 = candles
            if (tab.overlayConfig.needsCalendarRadar || tab.overlayConfig.needsStructureRadar || tab.overlayConfig.showPlaybookModelsV7) && !tab.symbol.uppercased().hasPrefix("BTC") {
                tab.recomputeIndicators()
            }
        }
    }

    func openTab(symbol: String, period: CandlePeriod? = nil, focusTime: Double? = nil) {
        let p = period ?? activeTab.period
        let tab = ChartTabState(symbol: symbol, period: p, overlayConfig: activeTab.overlayConfig)
        tab.indicatorSettings = indicatorSettings
        tab.btcBenchmarkH1 = btcBenchmarkH1
        tab.btcBenchmarkH4 = btcBenchmarkH4
        wirePersistence(for: tab)
        activeTab.deactivate()
        tabs.append(tab)
        activeTabId = tab.id
        tab.activate()
        if let focusTime {
            tab.repo.ensureCovers(timeSeconds: focusTime)
            tab.controller.setFocus(time: focusTime)
        }
    }

    func selectTab(_ id: UUID) {
        guard activeTabId != id, tabs.contains(where: { $0.id == id }) else { return }
        activeTab.deactivate()
        activeTabId = id
        activeTab.activate()
    }

    func closeTab(_ id: UUID) {
        guard tabs.count > 1, let idx = tabs.firstIndex(where: { $0.id == id }) else { return }
        tabs[idx].deactivate()
        tabs.remove(at: idx)
        if activeTabId == id {
            let nextIdx = min(idx, tabs.count - 1)
            activeTabId = tabs[nextIdx].id
            activeTab.activate()
        }
    }

    func cycleTheme() {
        let presets = ThemeMode.visualPresets
        if let idx = presets.firstIndex(of: themeMode) {
            themeMode = presets[(idx + 1) % presets.count]
        } else {
            themeMode = .midnightSlate
        }
        let guardTag = (glassMode.isTranslucent && solidCanvasGuard) ? " · 壳透底稳" : ""
        showToast("已切换：\(themeMode.label)\(guardTag)")
    }

    func resetAppearanceToDefaults() {
        candleStyle.pinOceanCandles = true
        themeMode = .tvClassic
        accentPreset = .tvBlue
        glassMode = .liquid
        solidCanvasGuard = true
        showToast("外观已恢复默认")
    }

    func cycleGlassMode() {
        switch glassMode {
        case .liquid: glassMode = .subtle
        case .subtle: glassMode = .solid
        case .solid: glassMode = .liquid
        }
        showToast("界面材质：\(glassMode.label)")
    }

    func selectMonthOrWeekTouch(_ item: TouchReclaimItem, isMonth: Bool) {
        selectedEventId = item.eventId
        let inFreeReplay = activeTab.barReplayActive && !activeTab.barReplayPicking && activeTab.replayPayload == nil
        let tSec = item.eventMs > 0 ? item.eventMs / 1000.0 : nil
        activeTab.setSymbol(item.symbol, period: activeTab.period, focusTime: inFreeReplay ? nil : tSec)
        guard !inFreeReplay else { return }
        var markerList: [ChartEventMarker] = []
        if let t = tSec, let price = item.level ?? item.price {
            let side = TouchSideFilter(rawValue: item.side)?.mondayLabel ?? "触价"
            let score = item.score.map { String(format: " · %.2f分", $0) } ?? ""
            let title = isMonth ? "月首周\(item.isUpper ? "上" : "下") 1.618" : "周一\(side)\(score)"
            markerList.append(ChartEventMarker(
                id: item.eventId, time: t, price: price,
                title: title, bullish: !item.isUpper, highlight: true
            ))
        }
        activeTab.eventMarkers = markerList
    }

    func selectCloudSignal(_ item: CloudSignalItem) {
        selectedEventId = item.id
        let inFreeReplay = activeTab.barReplayActive && !activeTab.barReplayPicking && activeTab.replayPayload == nil
        let tSec = item.confirmedMs / 1000.0
        activeTab.setSymbol(item.symbol, period: inFreeReplay ? activeTab.period : .h12, focusTime: inFreeReplay ? nil : tSec)
        guard !inFreeReplay else { return }
        activeTab.overlayConfig.showCloud = true
        if let entry = item.entry ?? item.confirmationClose {
            activeTab.eventMarkers = [ChartEventMarker(
                id: item.id, time: tSec, price: entry,
                title: item.side >= 0 ? "云带多" : "云带空",
                bullish: item.side >= 0, highlight: true
            )]
        }
    }

    func selectV7ScanHit(_ hit: PlaybookV7ScanHit) {
        v7SelectedHitId = hit.id
        selectedEventId = hit.id
        let inFreeReplay = activeTab.barReplayActive && !activeTab.barReplayPicking && activeTab.replayPayload == nil
        activeTab.overlayConfig.showPlaybookModelsV7 = true
        activeTab.setSymbol(
            hit.symbol,
            period: inFreeReplay ? activeTab.period : hit.period,
            focusTime: nil
        )
        activeTab.recomputeIndicators()
    }

    var filteredV7ScanHits: [PlaybookV7ScanHit] {
        let base = v7HitsByMode[v7ScanMode] ?? []
        let q = signalSearch.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        return base.filter { hit in
            if !v7ShowFinishedHits && hit.isFinished { return false }
            switch v7DirectionFilter {
            case .all: break
            case .long: if !hit.isLong { return false }
            case .short: if hit.isLong { return false }
            }
            if !q.isEmpty {
                let symMatch = hit.symbol.uppercased().contains(q)
                    || PriceFormatter.shortSymbol(hit.symbol).uppercased().contains(q)
                let badgeMatch = hit.badgeText.uppercased().contains(q)
                if !symMatch && !badgeMatch { return false }
            }
            return true
        }
    }

    var v7HiddenFinishedCount: Int {
        let base = v7HitsByMode[v7ScanMode] ?? []
        return base.filter(\.isFinished).count
    }

    func v7ActiveCount(for mode: PlaybookV7ScanMode) -> Int {
        let base = v7HitsByMode[mode] ?? []
        return v7ShowFinishedHits ? base.count : base.filter { !$0.isFinished }.count
    }

    func refreshV7MarketScanIfStale(mode: PlaybookV7ScanMode? = nil) {
        let targetMode = mode ?? v7ScanMode
        if v7Progress[targetMode] != nil { return }
        if let last = v7LastScannedAt[targetMode], Date().timeIntervalSince(last) < 300.0, v7HitsByMode[targetMode] != nil {
            return
        }
        refreshV7MarketScan(mode: targetMode, force: false)
    }

    func loadV7RadarHistory() {
        let savedLimit = UserDefaults.standard.integer(forKey: "spike.desktop.v7ScanLimit.v1")
        if let parsed = PlaybookV7ScanLimit(rawValue: savedLimit) {
            v7ScanLimit = parsed
        }
        let persisted = PlaybookV7RadarHistoryStore.load()
        for mode in PlaybookV7ScanMode.allCases {
            if let list = persisted.hitsByMode[mode.rawValue], !list.isEmpty {
                v7HitsByMode[mode] = list
            }
            if let ts = persisted.lastScannedAt[mode.rawValue], ts > 0 {
                v7LastScannedAt[mode] = Date(timeIntervalSince1970: ts)
            }
            if let cnt = persisted.lastUniverseCount[mode.rawValue], cnt > 0 {
                v7LastUniverseCount[mode] = cnt
            }
        }
    }

    func persistV7RadarHistory() {
        guard workspacePersistenceReady else { return }
        var out = PlaybookV7PersistedRadarHistory()
        for mode in PlaybookV7ScanMode.allCases {
            if let list = v7HitsByMode[mode] { out.hitsByMode[mode.rawValue] = list }
            if let dt = v7LastScannedAt[mode] { out.lastScannedAt[mode.rawValue] = dt.timeIntervalSince1970 }
            if let cnt = v7LastUniverseCount[mode] { out.lastUniverseCount[mode.rawValue] = cnt }
        }
        PlaybookV7RadarHistoryStore.save(out)
    }

    func clearV7RadarHistory() {
        for task in v7ScanTasks.values { task.cancel() }
        v7ScanTasks.removeAll()
        v7Progress.removeAll()
        v7UnavailableCount.removeAll()
        v7LastUniverseCount.removeAll()
        v7HitsByMode = [:]
        v7LastScannedAt = [:]
        v7SelectedHitId = nil
        if workspacePersistenceReady {
            PlaybookV7RadarHistoryStore.clear()
        }
        showToast("已清空 V7 精选雷达历史记录")
    }

    // This clock belongs to the workspace, independent of the visible sidebar or chart.
    private func startV7CloseScans() {
        guard v7CloseTask == nil else { return }
        refreshV7MarketScan(mode: .sniper5m, force: false)
        v7CloseTask = Task { [weak self] in
            while !Task.isCancelled, self != nil {
                let now = Date().timeIntervalSince1970
                let close = PlaybookV7ScanClock.nextClose(after: now)
                // Give the exchange a moment to publish the confirmed bar, then re-align every cycle.
                do { try await Task.sleep(for: .seconds(close + 2 - now)) } catch { return }
                let firedAt = Date().timeIntervalSince1970
                guard !Task.isCancelled, firedAt >= close else { continue }
                let scheduled = firedAt < close + PlaybookV7ScanClock.step ? close : nil
                self?.refreshV7MarketScan(mode: .sniper5m, scheduledClose: scheduled)
            }
        }
    }

    private func stopV7CloseScans() {
        v7CloseTask?.cancel()
        v7CloseTask = nil
        v7ScanTasks.removeValue(forKey: .sniper5m)?.cancel()
        v7Progress[.sniper5m] = nil
    }

    // The general watchlist defaults an unknown category to crypto. A cold radar scan
    // must wait for an actual category before admitting a symbol, including flagged ones.
    func v7HasCryptoCategory(_ symbol: String) -> Bool {
        let key = symbol.uppercased()
        return (screenerItems[key]?.cat ?? okxInstrumentCategories[key]) == "1"
    }

    func refreshV7MarketScan(
        mode: PlaybookV7ScanMode? = nil, force: Bool = true, scheduledClose: Double? = nil
    ) {
        let targetMode = mode ?? v7ScanMode
        let targetLimit = v7ScanLimit.rawValue
        if let running = v7Progress[targetMode] {
            // Keep a running close sweep intact on sidebar entry or repeated manual refresh.
            if !force || (running.limit == targetLimit && (scheduledClose == nil || scheduledClose == running.scheduledClose)) {
                return
            }
            v7ScanTasks[targetMode]?.cancel()
        }
        v7Progress[targetMode] = V7ScanProgress(limit: targetLimit, scheduledClose: scheduledClose, total: targetLimit)
        let scanNow = scheduledClose ?? Date().timeIntervalSince1970

        let settingsSnapshot = indicatorSettings.playbookV7
        let flaggedSnapshot = flaggedOrder
        let watchlistFallback = watchlistSymbols
        let existingTickers = okxTickers
        let existingBtcH1 = btcBenchmarkH1
        let existingBtcH4 = btcBenchmarkH4

        v7ScanTasks[targetMode] = Task { [weak self] in
            guard let self, !Task.isCancelled else { return }
            var tickers = existingTickers
            if tickers.isEmpty {
                let fetched = await MonitorAPI.shared.fetchOkxSwapTickers()
                if !Task.isCancelled, !fetched.isEmpty {
                    tickers = fetched
                    if self.okxTickers.isEmpty { self.okxTickers = fetched }
                }
            }
            if Task.isCancelled { return }

            if self.screenerItems.isEmpty && self.okxInstrumentCategories.isEmpty {
                let categories = await MonitorAPI.shared.fetchOkxSwapInstrumentCategories()
                guard !Task.isCancelled else { return }
                if self.okxInstrumentCategories.isEmpty { self.okxInstrumentCategories = categories }
            }
            let excluded = Set((Array(tickers.keys) + watchlistFallback + flaggedSnapshot)
                .filter { !self.v7HasCryptoCategory($0) }
                .map { $0.uppercased() })
            var universe = PlaybookV7MarketScanner.selectUniverse(
                tickers: tickers,
                stockSymbols: excluded,
                flaggedSymbols: flaggedSnapshot,
                maxCount: targetLimit
            )
            if universe.isEmpty {
                universe = Array(watchlistFallback.filter { !excluded.contains($0.uppercased()) }.prefix(targetLimit))
            }
            self.v7Progress[targetMode]?.total = universe.count
            await PlaybookV7MarketScanner.scanUniverse(
                symbols: universe,
                mode: targetMode,
                tickers: tickers,
                btcH1Bars: existingBtcH1,
                btcH4Bars: existingBtcH4,
                settings: settingsSnapshot,
                nowSec: scanNow
            ) { [weak self] done, symbol, hits in
                guard let self, !Task.isCancelled else { return }
                self.v7Progress[targetMode]?.completed = done
                guard let hits else {
                    self.v7Progress[targetMode]?.unavailable += 1
                    return
                }
                self.acceptV7Symbol(symbol, hits: hits, mode: targetMode, seenAt: Date().timeIntervalSince1970)
            }
            guard !Task.isCancelled else { return }
            self.v7HitsByMode[targetMode] = PlaybookV7MarketScanner.mergeHistoricalHits(
                existing: self.v7HitsByMode[targetMode] ?? [], fresh: [], scannedSymbols: [],
                mode: targetMode, nowSec: Date().timeIntervalSince1970
            )
            self.v7LastScannedAt[targetMode] = Date()
            self.v7LastUniverseCount[targetMode] = universe.count
            self.v7UnavailableCount[targetMode] = self.v7Progress[targetMode]?.unavailable ?? 0
            self.v7Progress[targetMode] = nil
            self.v7ScanTasks[targetMode] = nil
            self.persistV7RadarHistory()
        }
    }

    private func acceptV7Symbol(_ symbol: String, hits: [PlaybookV7ScanHit], mode: PlaybookV7ScanMode, seenAt: Double) {
        let existing = v7HitsByMode[mode] ?? []
        guard !hits.isEmpty || existing.contains(where: { $0.symbol == symbol && $0.status == .watching }) else { return }
        let merged = PlaybookV7MarketScanner.mergeHistoricalHits(
            existing: existing, fresh: hits, scannedSymbols: [symbol.uppercased()], mode: mode,
            nowSec: seenAt, scheduledClose: v7Progress[mode]?.scheduledClose
        )
        v7HitsByMode[mode] = merged
        // Save a new discovery before a later symbol, cancellation or shutdown can erase its time.
        if merged.contains(where: { $0.firstSeenAt == seenAt }) {
            persistV7RadarHistory()
        }
    }

    func selectTrendlineBreak(_ item: TrendlineBreakItem) {
        selectedEventId = item.eventId
        let inFreeReplay = activeTab.barReplayActive && !activeTab.barReplayPicking && activeTab.replayPayload == nil
        let tSec = item.candleMs / 1000.0
        let targetPeriod: CandlePeriod = (item.kind == "touch" && item.timeframe == "5m") ? .m5 : .h1
        activeTab.setSymbol(item.symbol, period: inFreeReplay ? activeTab.period : targetPeriod, focusTime: inFreeReplay ? nil : tSec)
        guard !inFreeReplay else { return }
        activeTab.overlayConfig.showTrendline = true
        activeTab.isTrendlineFocusMode = true
        activeTab.eventTrendline = TrendlineSegment(
            aMs: item.aMs,
            aPrice: item.aPrice,
            bMs: item.bMs,
            bPrice: item.bPrice,
            eventCandleMs: item.candleMs,
            eventKind: item.kind
        )
        activeTab.eventMarkers = [ChartEventMarker(
            id: item.eventId, time: tSec, price: item.level,
            title: item.kind == "touch" ? "趋势线触达" : "趋势线突破",
            bullish: true, highlight: true
        )]
    }

    func openQuickSymbolPicker(initialText: String = "", addToWatchlist: Bool = false) {
        symbolPickerInitialQuery = initialText
        symbolPickerAddToWatchlist = addToWatchlist
        showSymbolPicker = true
    }

    /// Keyboard Up/Down/Space navigation through the active right-panel list (TradingView quick flip).
    func stepActiveList(by delta: Int) {
        guard delta != 0 else { return }
        switch activeDockTab {
        case .signals:
            switch selectedSource {
            case .watchlist:
                let list = filteredWatchlist
                guard !list.isEmpty else { return }
                let idx = list.firstIndex(of: activeTab.symbol)
                let next = idx.map { max(0, min(list.count - 1, $0 + delta)) } ?? (delta > 0 ? 0 : list.count - 1)
                activeTab.setSymbol(list[next])
            case .flagged:
                let list = filteredFlaggedSymbols
                guard !list.isEmpty else { return }
                let idx = list.firstIndex(of: activeTab.symbol)
                let next = idx.map { max(0, min(list.count - 1, $0 + delta)) } ?? (delta > 0 ? 0 : list.count - 1)
                activeTab.setSymbol(list[next])
            case .v7Scanner:
                let list = filteredV7ScanHits
                guard !list.isEmpty else { return }
                let idx = list.firstIndex(where: { $0.id == v7SelectedHitId })
                let next = idx.map { max(0, min(list.count - 1, $0 + delta)) } ?? (delta > 0 ? 0 : list.count - 1)
                selectV7ScanHit(list[next])
            case .weekTouch:
                let list = filteredWeekTouches
                guard !list.isEmpty else { return }
                let idx = list.firstIndex(where: { $0.eventId == selectedEventId })
                let next = idx.map { max(0, min(list.count - 1, $0 + delta)) } ?? (delta > 0 ? 0 : list.count - 1)
                selectMonthOrWeekTouch(list[next], isMonth: false)
            case .cloud12H:
                let list = filteredCloudSignals
                guard !list.isEmpty else { return }
                let idx = list.firstIndex(where: { $0.id == selectedEventId })
                let next = idx.map { max(0, min(list.count - 1, $0 + delta)) } ?? (delta > 0 ? 0 : list.count - 1)
                selectCloudSignal(list[next])
            case .trendlineBreak:
                let list = filteredTrendlines
                guard !list.isEmpty else { return }
                let idx = list.firstIndex(where: { $0.eventId == selectedEventId })
                let next = idx.map { max(0, min(list.count - 1, $0 + delta)) } ?? (delta > 0 ? 0 : list.count - 1)
                selectTrendlineBreak(list[next])
            case .marketAlarm:
                break
            }
        case .booklet:
            let rows = backtestPages[selectedPaperTrack]?.rows ?? []
            guard !rows.isEmpty else { return }
            let idx = rows.firstIndex(where: { $0.id == selectedBacktestTradeId })
            let next = idx.map { max(0, min(rows.count - 1, $0 + delta)) } ?? (delta > 0 ? 0 : rows.count - 1)
            selectBacktestTrade(rows[next], track: selectedPaperTrack)
        case .paper:
            let openRows = (paperTracks[selectedPaperTrack]?.sortedOpen ?? []).filter(\.isFunded)
            let closedRows = mergedPaperClosed(for: selectedPaperTrack, includeUnfunded: false)
            let rows = openRows + closedRows
            guard !rows.isEmpty else { return }
            let idx = rows.firstIndex(where: { $0.id == selectedPaperPositionId })
                ?? rows.firstIndex(where: { $0.symbol == activeTab.symbol })
            let next = idx.map { max(0, min(rows.count - 1, $0 + delta)) } ?? (delta > 0 ? 0 : rows.count - 1)
            selectPaperPosition(rows[next])
        case .alarms:
            break
        }
    }

    func selectPaperPosition(_ pos: PaperPositionItem) {
        selectedPaperPositionId = pos.id
        let tSec = (pos.fillMs ?? 0) > 0 ? (pos.fillMs ?? 0) / 1000.0 : nil
        activeTab.overlayConfig.showPaperTrades = true
        activeTab.setSymbol(pos.symbol, period: activeTab.period, focusTime: tSec)
    }

    func openPaperTradeInReplay(_ pos: PaperPositionItem, track: String) {
        selectedPaperTrack = track
        activeDockTab = .booklet
        let defaultPeriod = StrategyTrackInfo.defaultReplayPeriod(for: track)
        Task {
            await loadBookletAndBacktest(track: track)
            if track == "live-cloud-v17",
               let matched = backtestPages[track]?.rows.first(where: {
                   $0.isPaper && $0.swapSymbol == pos.symbol && abs($0.entryMs - (pos.fillMs ?? 0)) < 5_000
               }) {
                selectBacktestTrade(matched, track: track)
            } else {
                let replayId = BacktestTradeRow.paperIdBase + pos.id
                selectedBacktestTradeId = replayId
                activeTab.loadReplay(track: track, tradeId: replayId, period: defaultPeriod)
            }
        }
    }

    func selectBacktestTrade(_ row: BacktestTradeRow, track: String) {
        selectedBacktestTradeId = row.id
        let defaultPeriod = StrategyTrackInfo.defaultReplayPeriod(for: track)
        activeTab.loadReplay(track: track, tradeId: row.id, period: defaultPeriod)
    }

    /// Always includes new backend strategies (such as `live-tl4h-combo` / `live-tl4h-l3`) dynamically.
    var availableStrategyTracks: [StrategyTrackInfo] {
        var extra: [String] = []
        if let accounts = researchBooklet?.accounts.keys {
            extra.append(contentsOf: accounts)
        }
        extra.append(contentsOf: paperTracks.keys)
        return StrategyTrackInfo.mergedTracks(extraKeys: extra)
    }

}

import AppKit
import Foundation
import SwiftUI
import UserNotifications

enum TouchSideFilter: String, CaseIterable {
    case all = "全部"
    case upper = "上轨"
    case lower = "下轨"
}

enum TrendKindFilter: String, CaseIterable {
    case all = "全部"
    case breakOnly = "突破"
    case touchOnly = "触达"
}

struct PriceAlertDraft: Equatable {
    var symbol: String
    var targetPrice: Double
    var referencePrice: Double?
    var note: String = ""
    var initialMode: AlertCreatorMode = .price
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
    case monthTouches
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
    var tabs: [ChartTabState] = []
    var activeTabId: UUID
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
            indicatorSettings.save()
            for tab in tabs {
                tab.recomputeIndicators(settings: indicatorSettings)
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
    var activeCustomListId: String? = nil
    var showCreateListModal: Bool = false
    var renamingCustomListId: String? = nil

    // Zero-friction optional personal notification profile (all OFF by default — never affects owner's machine)
    var notificationProfile: UserNotificationProfile {
        didSet { notificationProfile.save() }
    }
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

    var connectionStatus: ConnectionStatus = .connecting

    // 1:1 TradingView Left Drawing Rail state
    var activeDrawingTool: DrawingToolType = .select
    var magnetMode: MagnetMode = .weak
    var magnetEnabled: Bool {
        get { magnetMode.isEnabled }
        set { magnetMode = newValue ? .weak : .off }
    }
    var stayInDrawingMode: Bool = false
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
            }
        }
    }
    var selectedSource: SignalSource = .watchlist {
        didSet {
            if selectedSource != oldValue {
                scheduleVisibleFeedRefreshIfStale()
            }
        }
    }
    var watchlistSortMode: WatchlistSortMode = .custom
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
    var trendKindFilter: TrendKindFilter = .all
    /// Quick 24H filter applied across the 4 right-side signal monitor feeds (月 / 周 / 云 / 趋).
    var onlyRecent24H: Bool = false {
        didSet {
            UserDefaults.standard.set(onlyRecent24H, forKey: "spike.desktop.onlyRecent24H")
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
    var showSymbolPicker: Bool = false
    var symbolPickerInitialQuery: String = ""
    var symbolPickerAddToWatchlist: Bool = false
    var showQuickPeriodPicker: Bool = false
    var quickPeriodInitialDigit: String = ""
    var showReplayDatePicker: Bool = false
    var showBookletSheet: Bool = false
    var selectedPaperTrack: String = "spike"
    var selectedPaperPositionId: Int?
    var selectedEventId: String?

    // Custom Pine script editor & overlays
    var pineScripts: [PineUserScript] = []
    var selectedPineScriptId: String = ""
    var showPineEditor: Bool = false
    var pineDrawerHeight: CGFloat = 248
    var pineLastError: PineScriptError?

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
    @ObservationIgnored var watchlistCacheValue: [String] = []
    @ObservationIgnored var flaggedCacheKey: Int = 0
    @ObservationIgnored var flaggedCacheValue: [String] = []
    var monthTouches: [TouchReclaimItem] = []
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
        let loadedNotify = UserNotificationProfile.load()
        self.themeMode = savedTheme
        self.accentPreset = savedAccent
        self.glassMode = savedGlass
        self.solidCanvasGuard = savedSolidGuard
        self.indicatorSettings = loadedIndicators
        self.fibSettings = loadedFib
        self.candleStyle = CandleStyleSettings.load()
        self.notificationProfile = loadedNotify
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
        self.onlyRecent24H = UserDefaults.standard.bool(forKey: "spike.desktop.onlyRecent24H")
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
        let loadedPine = PineScriptStore.shared.load()
        self.pineScripts = loadedPine
        self.selectedPineScriptId = loadedPine.first?.id ?? ""

        let initialTab = ChartTabState(symbol: "BTC-USDT-SWAP", period: .h1)
        initialTab.indicatorSettings = loadedIndicators
        self.tabs = [initialTab]
        self.activeTabId = initialTab.id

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
        globalSpikeAlarm.shouldPresentOverlay || showSymbolPicker || showQuickPeriodPicker || showReplayDatePicker || showBookletSheet || alertDraft != nil || textAnnotationDraft != nil || editingIndicatorTarget != nil || showFibSettingsModal || showChartSettingsModal || showNotificationSettings || showCreateListModal || renamingCustomListId != nil
    }

    func start() {
        isAppActive = NSApp?.isActive ?? true
        installAppLifecycleObservers()

        Task {
            await MonitorAPI.shared.setPreference(endpointPreference)
            await refreshConnection()
            globalSpikeAlarm.start()
            await loadBookletAndBacktest(track: selectedPaperTrack)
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
        appLifecycleObservers = [activeObs, resignObs]
    }

    func refreshOkxTickers() async {
        let fetched = await MonitorAPI.shared.fetchOkxSwapTickers()
        guard !fetched.isEmpty else { return }
        if isAppActive && rightSidebarVisible && activeDockTab == .signals {
            let oldMap = okxTickers.mapValues(\.last)
            let newMap = fetched.mapValues(\.last)
            recordPriceFlashes(old: oldMap, new: newMap)
        }
        okxTickers = fetched
        for (sym, info) in fetched where info.last > 0 {
            marketQuotes[sym] = info.last
            rawQuotesSnapshot[sym] = info.last
        }
        if usesLocalPriceAlerts {
            evaluateAllLocalPriceAlerts(quotes: marketQuotes)
        }
        if lastTickerFetchAt == .distantPast {
            // One-shot background icon preheat so first Watchlist scroll hits warm memory cache at 120Hz
            CoinIconProvider.shared.preheat(symbols: allWatchlistSymbols)
        }
        lastTickerFetchAt = Date()
    }

    func refreshConnection() async {
        connectionStatus = await MonitorAPI.shared.probe()
    }

    func openTab(symbol: String, period: CandlePeriod? = nil, focusTime: Double? = nil) {
        let p = period ?? activeTab.period
        let tab = ChartTabState(symbol: symbol, period: p, overlayConfig: activeTab.overlayConfig)
        tab.indicatorSettings = indicatorSettings
        tabs.append(tab)
        activeTabId = tab.id
        tab.activate()
        if let focusTime {
            tab.repo.ensureCovers(timeSeconds: focusTime)
            tab.controller.setFocus(time: focusTime)
        }
    }

    func selectTab(_ id: UUID) {
        guard tabs.contains(where: { $0.id == id }) else { return }
        activeTabId = id
        activeTab.activate()
    }

    func closeTab(_ id: UUID) {
        guard tabs.count > 1, let idx = tabs.firstIndex(where: { $0.id == id }) else { return }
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
        let tSec = item.eventMs > 0 ? item.eventMs / 1000.0 : nil
        activeTab.setSymbol(item.symbol, period: activeTab.period, focusTime: tSec)
        var markerList: [ChartEventMarker] = []
        if let t = tSec, let price = item.level ?? item.price {
            let title = isMonth ? "月首周\(item.isUpper ? "上" : "下") 1.618" : String(format: "%.2f分", item.score ?? 0)
            markerList.append(ChartEventMarker(
                id: item.eventId, time: t, price: price,
                title: title, bullish: !item.isUpper, highlight: true
            ))
        }
        activeTab.eventMarkers = markerList
    }

    func selectCloudSignal(_ item: CloudSignalItem) {
        selectedEventId = item.id
        let tSec = item.confirmedMs / 1000.0
        activeTab.setSymbol(item.symbol, period: .h12, focusTime: tSec)
        activeTab.overlayConfig.showCloud = true
        if let entry = item.entry ?? item.confirmationClose {
            activeTab.eventMarkers = [ChartEventMarker(
                id: item.id, time: tSec, price: entry,
                title: item.side >= 0 ? "云带多" : "云带空",
                bullish: item.side >= 0, highlight: true
            )]
        }
    }

    func selectTrendlineBreak(_ item: TrendlineBreakItem) {
        selectedEventId = item.eventId
        let tSec = item.candleMs / 1000.0
        let targetPeriod: CandlePeriod = (item.kind == "touch" && item.timeframe == "5m") ? .m5 : .h1
        activeTab.setSymbol(item.symbol, period: targetPeriod, focusTime: tSec)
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
            case .monthTouch:
                let list = filteredMonthTouches
                guard !list.isEmpty else { return }
                let idx = list.firstIndex(where: { $0.eventId == selectedEventId })
                let next = idx.map { max(0, min(list.count - 1, $0 + delta)) } ?? (delta > 0 ? 0 : list.count - 1)
                selectMonthOrWeekTouch(list[next], isMonth: true)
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
                activeTab.loadReplay(track: track, tradeId: replayId, period: defaultPeriod, pineScripts: pineScripts)
            }
        }
    }

    func selectBacktestTrade(_ row: BacktestTradeRow, track: String) {
        selectedBacktestTradeId = row.id
        let defaultPeriod = StrategyTrackInfo.defaultReplayPeriod(for: track)
        activeTab.loadReplay(track: track, tradeId: row.id, period: defaultPeriod, pineScripts: pineScripts)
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

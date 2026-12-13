import AppKit
import Foundation

/// Restart-persistent workspace layout: open chart tabs (symbol / period / indicator toggles),
/// active tab, drawing-rail modes and right-dock navigation.
struct PersistedChartTab: Codable, Equatable {
    var symbol: String
    var period: String
    var overlay: ChartOverlayConfig
}

struct PersistedWorkspace: Codable, Equatable {
    var tabs: [PersistedChartTab] = []
    var activeIndex: Int = 0
    var magnetMode: String = MagnetMode.weak.rawValue
    var stayInDrawingMode: Bool = false
    var rightSidebarVisible: Bool = true
    var activeDockTab: String = RightDockTab.signals.rawValue
    var selectedSource: String = SignalSource.watchlist.rawValue
    var watchlistSortMode: String = WatchlistSortMode.custom.rawValue
    var activeCustomListId: String? = nil

    static let storageKey = "spike.desktop.workspace.v1"

    static func load() -> PersistedWorkspace? {
        guard let data = UserDefaults.standard.data(forKey: storageKey) else { return nil }
        return SettingsPersistence.decodeMerged(PersistedWorkspace.self, from: data, defaultValue: PersistedWorkspace())
    }

    /// Tabs restore per-tab so one corrupted overlay blob never drops the other tabs.
    static func decodeTabs(from data: Data) -> [PersistedChartTab] {
        guard let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let rawTabs = root["tabs"] as? [[String: Any]] else { return [] }
        return rawTabs.compactMap { raw in
            guard let symbol = raw["symbol"] as? String, !symbol.isEmpty else { return nil }
            let period = (raw["period"] as? String) ?? CandlePeriod.h1.rawValue
            var overlay = ChartOverlayConfig()
            if let ov = raw["overlay"] as? [String: Any],
               let ovData = try? JSONSerialization.data(withJSONObject: ov),
               let decoded = SettingsPersistence.decodeMerged(ChartOverlayConfig.self, from: ovData, defaultValue: ChartOverlayConfig()) {
                overlay = decoded
            }
            return PersistedChartTab(symbol: symbol, period: period, overlay: overlay)
        }
    }
}

extension WorkspaceStore {
    /// Builds tabs from the persisted layout; falls back to the classic BTC 1H single tab.
    static func restoredTabs(indicatorSettings: IndicatorSettings) -> (tabs: [ChartTabState], activeIndex: Int, workspace: PersistedWorkspace?) {
        let ws = PersistedWorkspace.load()
        var restored: [ChartTabState] = []
        if let data = UserDefaults.standard.data(forKey: PersistedWorkspace.storageKey) {
            for t in PersistedWorkspace.decodeTabs(from: data) {
                let period = CandlePeriod(rawValue: t.period) ?? .h1
                let tab = ChartTabState(symbol: t.symbol, period: period, overlayConfig: t.overlay)
                tab.indicatorSettings = indicatorSettings
                restored.append(tab)
            }
        }
        if restored.isEmpty {
            let initialTab = ChartTabState(symbol: "BTC-USDT-SWAP", period: .h1)
            initialTab.indicatorSettings = indicatorSettings
            restored = [initialTab]
        }
        let idx = max(0, min(ws?.activeIndex ?? 0, restored.count - 1))
        return (restored, idx, ws)
    }

    func currentPersistedWorkspace() -> PersistedWorkspace {
        PersistedWorkspace(
            tabs: tabs.map { PersistedChartTab(symbol: $0.symbol, period: $0.period.rawValue, overlay: $0.overlayConfig) },
            activeIndex: tabs.firstIndex(where: { $0.id == activeTabId }) ?? 0,
            magnetMode: magnetMode.rawValue,
            stayInDrawingMode: stayInDrawingMode,
            rightSidebarVisible: rightSidebarVisible,
            activeDockTab: activeDockTab.rawValue,
            selectedSource: selectedSource.rawValue,
            watchlistSortMode: watchlistSortMode.rawValue,
            activeCustomListId: activeCustomListId
        )
    }

    func persistWorkspaceNow() {
        guard workspacePersistenceReady else { return }
        workspacePersistTask?.cancel()
        workspacePersistTask = nil
        SettingsPersistence.save(currentPersistedWorkspace(), key: PersistedWorkspace.storageKey)
    }

    /// Debounced (0.5s) save so slider drags / rapid toggles don't hammer UserDefaults.
    func scheduleWorkspacePersist() {
        guard workspacePersistenceReady else { return }
        workspacePersistTask?.cancel()
        workspacePersistTask = Task { @MainActor [weak self] in
            try? await Task.sleep(for: .milliseconds(500))
            guard !Task.isCancelled else { return }
            self?.persistWorkspaceNow()
        }
    }

    func wirePersistence(for tab: ChartTabState) {
        tab.onPersistableChange = { [weak self] in
            self?.scheduleWorkspacePersist()
        }
    }
}

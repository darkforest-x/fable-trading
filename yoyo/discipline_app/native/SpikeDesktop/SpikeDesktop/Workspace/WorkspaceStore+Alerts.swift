import AppKit
import Foundation
import SwiftUI
import UserNotifications

extension WorkspaceStore {
    // MARK: - K-Line Price Alerts (Host uses /api/price-alerts; Shared/Remote Friends use Isolated Local Alerts)

    /// True when running on a friend's remote Mac (non-loopback) OR when personal custom Bark/TG is enabled.
    /// Guarantees friends NEVER read, overwrite, or delete the owner's server `/api/price-alerts`.
    var usesLocalPriceAlerts: Bool {
        if notificationProfile.hasAnyCustomChannel { return true }
        switch connectionStatus {
        case .local: return false
        case .remote, .offline, .connecting: return true
        }
    }

    func saveLocalPriceAlerts() {
        if let data = try? JSONEncoder().encode(localPriceAlerts) {
            UserDefaults.standard.set(data, forKey: "spike.desktop.localPriceAlerts.v1")
        }
    }

    func nextLocalPriceAlertId() -> Int {
        (localPriceAlerts.map(\.id).max() ?? 900_000) + 1
    }

    func activePriceAlerts(for symbol: String) -> [PriceAlertItem] {
        priceAlerts.filter { $0.symbol == symbol && $0.isActive }
    }

    func openPriceAlertCreator(symbol: String, price: Double?, mode: AlertCreatorMode? = nil) {
        let ref = marketQuotes[symbol] ?? activeTab.repo.livePrice ?? activeTab.repo.candles.last?.close
        let resolvedMode: AlertCreatorMode = {
            if let mode { return mode }
            if let p = price, p < 0 { return .condition }
            return .price
        }()
        let target = (price != nil && (price ?? 0) > 0) ? price! : (ref ?? 1.0)
        alertDraft = PriceAlertDraft(symbol: symbol, targetPrice: target, referencePrice: ref, note: "", initialMode: resolvedMode)
    }

    func createPriceAlert(symbol: String, targetPrice: Double, direction: String?, note: String) async throws {
        let normSym = symbol.uppercased()
        let ref = marketQuotes[normSym] ?? activeTab.repo.livePrice ?? activeTab.repo.candles.last?.close
        let dir = direction ?? ((ref != nil && targetPrice < ref!) ? "below" : "above")

        if usesLocalPriceAlerts {
            let item = PriceAlertItem(
                id: nextLocalPriceAlertId(),
                symbol: normSym,
                targetPrice: targetPrice,
                direction: dir,
                note: note,
                status: "active",
                createdMs: Date().timeIntervalSince1970 * 1000.0,
                triggeredMs: nil,
                triggeredPrice: nil
            )
            localPriceAlerts.insert(item, at: 0)
            saveLocalPriceAlerts()
            priceAlerts = localPriceAlerts
            return
        }

        let body = CreatePriceAlertBody(
            symbol: normSym,
            target_price: targetPrice,
            reference_price: ref,
            direction: dir,
            note: note
        )
        let res: PriceAlertsPayload = try await MonitorAPI.shared.post("/api/price-alerts", body: body)
        priceAlerts = res.items
    }

    func updatePriceAlert(id: Int, targetPrice: Double, note: String? = nil) async {
        let existing = priceAlerts.first(where: { $0.id == id })
        let sym = existing?.symbol ?? activeTab.symbol
        let ref = marketQuotes[sym] ?? activeTab.repo.livePrice ?? activeTab.repo.candles.last?.close

        if usesLocalPriceAlerts {
            guard let idx = localPriceAlerts.firstIndex(where: { $0.id == id }) else { return }
            let old = localPriceAlerts[idx]
            let newDir = (ref != nil && ref! > 0) ? (targetPrice >= ref! ? "above" : "below") : old.direction
            localPriceAlerts[idx] = PriceAlertItem(
                id: old.id,
                symbol: old.symbol,
                targetPrice: targetPrice,
                direction: newDir,
                note: note ?? old.note,
                status: "active",
                createdMs: old.createdMs,
                triggeredMs: nil,
                triggeredPrice: nil
            )
            saveLocalPriceAlerts()
            priceAlerts = localPriceAlerts
            return
        }

        let body = UpdatePriceAlertBody(
            target_price: targetPrice,
            reference_price: ref,
            direction: nil,
            note: note,
            enabled: nil
        )
        if let res: PriceAlertsPayload = try? await MonitorAPI.shared.patch("/api/price-alerts/\(id)", body: body) {
            priceAlerts = res.items
        }
    }

    func togglePriceAlert(id: Int, enabled: Bool) async {
        if usesLocalPriceAlerts {
            guard let idx = localPriceAlerts.firstIndex(where: { $0.id == id }) else { return }
            let old = localPriceAlerts[idx]
            localPriceAlerts[idx] = PriceAlertItem(
                id: old.id,
                symbol: old.symbol,
                targetPrice: old.targetPrice,
                direction: old.direction,
                note: old.note,
                status: enabled ? "active" : "paused",
                createdMs: old.createdMs,
                triggeredMs: nil,
                triggeredPrice: nil
            )
            saveLocalPriceAlerts()
            priceAlerts = localPriceAlerts
            return
        }
        let body = UpdatePriceAlertBody(
            target_price: nil,
            reference_price: nil,
            direction: nil,
            note: nil,
            enabled: enabled
        )
        if let res: PriceAlertsPayload = try? await MonitorAPI.shared.patch("/api/price-alerts/\(id)", body: body) {
            priceAlerts = res.items
        }
    }

    // MARK: - Unified Strategy Alert Rules & Condition Alerts

    func saveLocalCustomConditionAlerts() {
        if let data = try? JSONEncoder().encode(localCustomConditionAlerts) {
            UserDefaults.standard.set(data, forKey: "spike.desktop.localConditionAlerts.v1")
        }
    }

    func saveLocalAlertRules() {
        if let data = try? JSONEncoder().encode(localAlertRules) {
            UserDefaults.standard.set(data, forKey: "spike.desktop.localAlertRules.v1")
        }
    }

    func saveLocalTriggerLogs() {
        if let data = try? JSONEncoder().encode(Array(localAlertTriggerLogs.prefix(120))) {
            UserDefaults.standard.set(data, forKey: "spike.desktop.localTriggerLogs.v1")
        }
    }

    func requestMacNotificationPermissionIfNeeded() {
        guard Bundle.main.bundleIdentifier == "com.spike.desktop",
              ProcessInfo.processInfo.environment["XCTestConfigurationFilePath"] == nil else { return }
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { _, _ in }
    }

    func postMacSystemNotification(id: String, title: String, body: String) {
        guard Bundle.main.bundleIdentifier == "com.spike.desktop",
              ProcessInfo.processInfo.environment["XCTestConfigurationFilePath"] == nil else { return }
        let content = UNMutableNotificationContent()
        content.title = title
        content.body = body
        content.sound = .default
        let req = UNNotificationRequest(identifier: id, content: content, trigger: nil)
        UNUserNotificationCenter.current().add(req) { _ in }
    }

    func tickLocalSignalAlertEngine() async {
        // Keep shared BTC 1H benchmark warm every 10 minutes for M4-A SMT divergence & M4-B leader rotation
        await refreshBtcBenchmarkH1IfNeeded()

        let nowMs = Date().timeIntervalSince1970 * 1000.0
        // 1) Independent SPIKE Playbook V3.0 Intrabar Supply/Demand Zone-Touch Scanner (Scheme B):
        //    When connected to local backend (`!usesLocalPriceAlerts`), the 24h backend `PlaybookV3AlertService`
        //    runs all-market scanning + TG/Bark + trigger feed centrally (zero duplicate pushes!).
        //    In standalone/offline mode (`usesLocalPriceAlerts`), this local engine evaluates live `marketQuotes` directly.
        let localRuleV3On = usesLocalPriceAlerts && localAlertRules.contains { $0.id == "playbook_v3_retest_15m" && $0.enabled }
        if usesLocalPriceAlerts && (playbookV3RetestAlertsEnabled || localRuleV3On) {
            let localRule = localAlertRules.first(where: { $0.id == "playbook_v3_retest_15m" })
            let effectiveV3Activated = max(playbookV3RetestAlertsActivatedMs, localRule?.activatedMs ?? 0)
            let v3Deliveries = await localSignalScanner.scanPlaybookV3TwoStage(
                nowMs: nowMs,
                enabled: true,
                activatedMs: effectiveV3Activated,
                watchlist: effectiveWatchlistForSync,
                liveQuotes: marketQuotes,
                ruleParams: localRule?.params,
                settings: indicatorSettings.playbookV3
            )
            if !v3Deliveries.isEmpty {
                applyLocalSignalDeliveries(v3Deliveries)
            }
        }

        // 2) Preserved V2.0 Playbook MSB 1H Scanner (untouched legacy behavior)
        let localRuleMsbOn = usesLocalPriceAlerts && localAlertRules.contains { $0.id == "playbook_msb_1h" && $0.enabled }
        let msbEnabled = playbookMsbAlertsEnabled || localRuleMsbOn
        if msbEnabled {
            let localMsbActivated = localAlertRules.first(where: { $0.id == "playbook_msb_1h" })?.activatedMs ?? 0
            let effectiveActivatedMs = playbookMsbAlertsEnabled ? playbookMsbAlertsActivatedMs : localMsbActivated
            let msbDeliveries = await localSignalScanner.scanPlaybookMSB(
                nowMs: nowMs,
                enabled: true,
                activatedMs: effectiveActivatedMs,
                watchlist: effectiveWatchlistForSync
            )
            if !msbDeliveries.isEmpty {
                applyLocalSignalDeliveries(msbDeliveries)
            }
        }

        guard usesLocalPriceAlerts else { return }
        let hasActiveRule = localAlertRules.contains {
            $0.enabled && $0.id != "playbook_msb_1h" && $0.id != "playbook_v3_retest_15m"
                && LocalSignalAlertEngine.isLocallySupported(ruleId: $0.id)
        }
        let hasActiveCustom = localCustomConditionAlerts.contains { $0.enabled && LocalSignalAlertEngine.isLocallySupported(customKind: $0.kind) }
        guard hasActiveRule || hasActiveCustom else { return }

        let deliveries = await localSignalScanner.scanDue(
            nowMs: nowMs,
            rules: localAlertRules,
            customAlerts: localCustomConditionAlerts,
            watchlist: effectiveWatchlistForSync,
            v3Settings: indicatorSettings.orderSignalV3,
            monthSettings: indicatorSettings.monthFib
        )
        guard !deliveries.isEmpty else { return }
        applyLocalSignalDeliveries(deliveries)
    }

    func applyLocalSignalDeliveries(_ deliveries: [LocalAlertDelivery]) {
        guard !deliveries.isEmpty else { return }
        let profile = notificationProfile
        var ruleChanged = false
        var customChanged = false

        var insertedLogs: [AlertTriggerLogItem] = []
        for d in deliveries {
            let log = AlertTriggerLogItem(
                id: "local:\(d.eventKey)",
                category: d.category,
                ruleId: d.ruleId,
                ruleTitle: d.ruleTitle,
                symbol: d.symbol,
                timeframe: d.timeframe,
                direction: d.direction,
                summary: d.summary,
                price: d.price,
                level: d.level,
                eventMs: d.barCloseMs
            )
            if !localAlertTriggerLogs.contains(where: { $0.id == log.id }) {
                localAlertTriggerLogs.insert(log, at: 0)
            }
            insertedLogs.append(log)
            if let rIdx = localAlertRules.firstIndex(where: { $0.id == d.ruleId }) {
                localAlertRules[rIdx].lastTriggeredMs = d.barCloseMs
                localAlertRules[rIdx].triggerCount = (localAlertRules[rIdx].triggerCount ?? 0) + 1
                ruleChanged = true
            }
            for cid in d.matchedCustomIds {
                if let cIdx = localCustomConditionAlerts.firstIndex(where: { $0.id == cid }) {
                    localCustomConditionAlerts[cIdx].lastTriggeredMs = d.barCloseMs
                    localCustomConditionAlerts[cIdx].triggerCount += 1
                    customChanged = true
                }
            }

            showToast(d.pushTitle)
            postMacSystemNotification(id: d.eventKey, title: d.pushTitle, body: d.pushBody)
            if profile.hasAnyCustomChannel {
                Task {
                    _ = await dispatchCustomNotification(profile: profile, title: d.pushTitle, body: d.pushBody)
                }
            }
        }

        if localAlertTriggerLogs.count > 120 {
            localAlertTriggerLogs = Array(localAlertTriggerLogs.prefix(120))
        }
        saveLocalTriggerLogs()
        if ruleChanged { saveLocalAlertRules() }
        if customChanged { saveLocalCustomConditionAlerts() }

        if usesLocalPriceAlerts {
            alertTriggerLogs = localAlertTriggerLogs
            alertRules = localAlertRules
            customConditionAlerts = localCustomConditionAlerts
        } else {
            for log in insertedLogs.reversed() {
                if !alertTriggerLogs.contains(where: { $0.id == log.id }) {
                    alertTriggerLogs.insert(log, at: 0)
                }
            }
            if alertTriggerLogs.count > 160 {
                alertTriggerLogs = Array(alertTriggerLogs.prefix(160))
            }
        }
        NSSound(named: "Glass")?.play()
    }

    func applyAlertRulesSnapshot(_ snap: AlertRulesSnapshot) {
        if !snap.rules.isEmpty, alertRules != snap.rules {
            alertRules = snap.rules
        }
        if customConditionAlerts != snap.customAlerts {
            customConditionAlerts = snap.customAlerts
        }
        // Preserve locally detected SPIKE Playbook V2/V3 alerts alongside backend trigger history
        let clearedCutoff = snap.triggersClearedMs ?? 0
        let localPlaybookCategories: Set<String> = ["playbook_msb", "playbook_v3_forecast", "playbook_v3_retest"]
        let localPlaybookLogs = localAlertTriggerLogs.filter {
            localPlaybookCategories.contains($0.category) && $0.eventMs > clearedCutoff
        }
        let mergedTriggers: [AlertTriggerLogItem]
        if localPlaybookLogs.isEmpty {
            mergedTriggers = snap.recentTriggers
        } else {
            var seenIds = Set<String>()
            var combined: [AlertTriggerLogItem] = []
            for item in snap.recentTriggers + localPlaybookLogs {
                if seenIds.insert(item.id).inserted {
                    combined.append(item)
                }
            }
            combined.sort { $0.eventMs > $1.eventMs }
            mergedTriggers = Array(combined.prefix(160))
        }
        if alertTriggerLogs != mergedTriggers {
            alertTriggerLogs = mergedTriggers
        }
        if let cleared = snap.triggersClearedMs, cleared > clearedAlertBatchesBeforeMs {
            clearedAlertBatchesBeforeMs = cleared
        }
        if let ch = snap.channels, alertChannels != ch {
            alertChannels = ch
        }
    }

    var visibleAlertBatches: [SpikeAlertBatch] {
        alertBatches.filter { batch in
            if dismissedAlertBatchIds.contains(batch.id) { return false }
            if clearedAlertBatchesBeforeMs > 0 && batch.lastMs <= clearedAlertBatchesBeforeMs { return false }
            return true
        }
    }

    func dismissAlertBatch(id: Int) {
        dismissedAlertBatchIds.insert(id)
        showToast("已删除该条全市场共振记录")
    }

    func deleteAlertTriggerItem(_ log: AlertTriggerLogItem) async {
        if usesLocalPriceAlerts {
            localAlertTriggerLogs.removeAll { $0.id == log.id }
            saveLocalTriggerLogs()
            alertTriggerLogs = localAlertTriggerLogs
            showToast("已删除记录")
            return
        }
        alertTriggerLogs.removeAll { $0.id == log.id }
        if log.id.hasPrefix("local:") {
            localAlertTriggerLogs.removeAll { $0.id == log.id }
            saveLocalTriggerLogs()
            showToast("已删除记录")
            return
        }
        if log.id.hasPrefix("spike-"), let rawId = Int(log.id.dropFirst(6)) {
            dismissedAlertBatchIds.insert(rawId)
        }
        let encoded = log.id.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? log.id
        if let res: AlertRulesSnapshot = try? await MonitorAPI.shared.delete("/api/alert-rules/triggers/\(encoded)") {
            applyAlertRulesSnapshot(res)
        }
        showToast("已删除记录")
    }

    func clearAlertTriggerHistory(category: String = "all", keepHours: Int? = nil) async {
        let nowMs = Date().timeIntervalSince1970 * 1000.0
        let cutoffMs = keepHours.map { nowMs - Double($0) * 3_600_000.0 } ?? nowMs

        func matchesCategory(_ itemCat: String, target: String) -> Bool {
            switch target {
            case "all": return true
            case "fanshen": return itemCat == "fanshen"
            case "order_v3": return itemCat == "order_v3"
            case "spike": return itemCat == "spike"
            case "other": return itemCat != "fanshen" && itemCat != "order_v3" && itemCat != "spike"
            default: return true
            }
        }

        if category == "all" || category == "spike" {
            clearedAlertBatchesBeforeMs = max(clearedAlertBatchesBeforeMs, cutoffMs)
        }
        lastSeenTriggeredAlertMs = max(lastSeenTriggeredAlertMs, nowMs)

        let toastText: String = {
            if let h = keepHours { return "已清理 \(h) 小时前的历史消息" }
            switch category {
            case "fanshen": return "已清空勾叉信号历史记录"
            case "order_v3": return "已清空做单 V3 历史记录"
            case "spike": return "已清空全市场共振历史记录"
            case "other": return "已清空策略/价格历史记录"
            default: return "已清空全部报警历史消息"
            }
        }()

        if usesLocalPriceAlerts {
            localAlertTriggerLogs.removeAll { log in
                log.eventMs <= cutoffMs && matchesCategory(log.category, target: category)
            }
            saveLocalTriggerLogs()
            alertTriggerLogs = localAlertTriggerLogs
            showToast(toastText)
            return
        }

        alertTriggerLogs.removeAll { log in
            log.eventMs <= cutoffMs && matchesCategory(log.category, target: category)
        }
        localAlertTriggerLogs.removeAll { log in
            log.eventMs <= cutoffMs && matchesCategory(log.category, target: category)
        }
        saveLocalTriggerLogs()
        var query: [URLQueryItem] = [URLQueryItem(name: "category", value: category)]
        if let keepHours {
            query.append(URLQueryItem(name: "keep_hours", value: String(keepHours)))
        }
        if let res: AlertRulesSnapshot = try? await MonitorAPI.shared.delete("/api/alert-rules/triggers", query: query) {
            applyAlertRulesSnapshot(res)
        }
        showToast(toastText)
    }

    func updateAlertRule(ruleId: String, enabled: Bool? = nil, params: AlertRuleParams? = nil) async {
        if usesLocalPriceAlerts {
            guard LocalSignalAlertEngine.isLocallySupported(ruleId: ruleId) else { return }
            let nowMs = Date().timeIntervalSince1970 * 1000.0
            if let idx = localAlertRules.firstIndex(where: { $0.id == ruleId }) {
                let wasEnabled = localAlertRules[idx].enabled
                if let enabled {
                    localAlertRules[idx].enabled = enabled
                    if enabled && !wasEnabled {
                        localAlertRules[idx].activatedMs = nowMs
                        requestMacNotificationPermissionIfNeeded()
                    }
                }
                if var params {
                    params.scope = "watchlist"
                    localAlertRules[idx].params = params
                }
                localAlertRules[idx].updatedMs = nowMs
                saveLocalAlertRules()
                alertRules = localAlertRules
            }
            return
        }
        if let idx = alertRules.firstIndex(where: { $0.id == ruleId }) {
            if let enabled { alertRules[idx].enabled = enabled }
            if let params { alertRules[idx].params = params }
        }
        if ruleId == "order_signal_v3" && enabled == true {
            await syncWatchlistToBackend(force: true)
        }
        let body = UpdateAlertRuleBody(enabled: enabled, params: params)
        if let res: AlertRulesSnapshot = try? await MonitorAPI.shared.put("/api/alert-rules/\(ruleId)", body: body) {
            applyAlertRulesSnapshot(res)
        }
    }

    func createCustomConditionAlert(
        kind: String,
        targetScope: String,
        symbol: String,
        timeframes: [String],
        signals: [String]? = nil,
        boundary: String,
        direction: String,
        minTurnoverMusd: Double,
        note: String
    ) async throws {
        let normSym = targetScope == "symbol" ? symbol.uppercased() : ""
        let cleanSignals: [String]? = kind == "order_v3" ? (signals ?? ["agg_perfect", "spa", "real"]) : nil
        if usesLocalPriceAlerts {
            let effectiveScope = targetScope == "all" ? "watchlist" : targetScope
            let effectiveSym = effectiveScope == "symbol" ? symbol.uppercased() : ""
            let nextId = (localCustomConditionAlerts.map(\.id).max() ?? 950_000) + 1
            let nowMs = Date().timeIntervalSince1970 * 1000.0
            let kindLabels = [
                "fanshen": "1.618 勾叉信号 (✓/×)",
                "order_v3": "做单指标 V3.0",
                "playbook_v3": "SPIKE 模型标注 V3.0",
                "tl4h_break": "4H 趋势线 · 1H 上破",
                "tl4h_touch": "4H 趋势线 · 盘中触达",
                "cloud_12h": "12H 云带插针收回",
            ]
            let bLabels = [
                "week_1618": "周 1.618 外",
                "month_1618": "月首周 1.618 外",
                "monday_hl": "周一高低点外",
            ]
            let dLabels = ["both": "双向", "long": "仅做多 ✓", "short": "仅做空 ×"]
            let sigLbl = cleanSignals?.map { OrderV3SignalTier.shortLabel($0) }.joined(separator: " / ")
            let item = CustomConditionAlertItem(
                id: nextId,
                kind: kind,
                kindLabel: kindLabels[kind] ?? kind,
                targetScope: effectiveScope,
                symbol: effectiveSym,
                timeframes: timeframes,
                signals: cleanSignals,
                signalsLabel: sigLbl,
                boundary: boundary,
                boundaryLabel: bLabels[boundary] ?? boundary,
                direction: direction,
                directionLabel: dLabels[direction] ?? direction,
                minTurnoverMusd: 0.0,
                note: note,
                enabled: true,
                activatedMs: nowMs,
                createdMs: nowMs,
                lastTriggeredMs: nil,
                triggerCount: 0
            )
            localCustomConditionAlerts.insert(item, at: 0)
            saveLocalCustomConditionAlerts()
            customConditionAlerts = localCustomConditionAlerts
            requestMacNotificationPermissionIfNeeded()
            return
        }

        if targetScope == "watchlist" {
            await syncWatchlistToBackend(force: true)
        }
        let body = CreateCustomConditionBody(
            kind: kind,
            target_scope: targetScope,
            symbol: normSym,
            timeframes: timeframes,
            signals: cleanSignals,
            boundary: boundary,
            direction: direction,
            min_turnover_musd: minTurnoverMusd,
            note: note
        )
        let res: AlertRulesSnapshot = try await MonitorAPI.shared.post("/api/alert-rules/custom", body: body)
        applyAlertRulesSnapshot(res)
    }

    func toggleCustomConditionAlert(id: Int, enabled: Bool) async {
        if usesLocalPriceAlerts {
            guard let idx = localCustomConditionAlerts.firstIndex(where: { $0.id == id }) else { return }
            let wasEnabled = localCustomConditionAlerts[idx].enabled
            localCustomConditionAlerts[idx].enabled = enabled
            if enabled && !wasEnabled {
                localCustomConditionAlerts[idx].activatedMs = Date().timeIntervalSince1970 * 1000.0
                requestMacNotificationPermissionIfNeeded()
            }
            saveLocalCustomConditionAlerts()
            customConditionAlerts = localCustomConditionAlerts
            return
        }
        if let idx = customConditionAlerts.firstIndex(where: { $0.id == id }) {
            customConditionAlerts[idx].enabled = enabled
        }
        let body = UpdateCustomConditionBody(enabled: enabled, timeframes: nil, signals: nil, boundary: nil, direction: nil, min_turnover_musd: nil, note: nil)
        if let res: AlertRulesSnapshot = try? await MonitorAPI.shared.patch("/api/alert-rules/custom/\(id)", body: body) {
            applyAlertRulesSnapshot(res)
        }
    }

    func deleteCustomConditionAlert(id: Int) async {
        if usesLocalPriceAlerts {
            localCustomConditionAlerts.removeAll { $0.id == id }
            saveLocalCustomConditionAlerts()
            customConditionAlerts = localCustomConditionAlerts
            return
        }
        if let res: AlertRulesSnapshot = try? await MonitorAPI.shared.delete("/api/alert-rules/custom/\(id)") {
            applyAlertRulesSnapshot(res)
        }
    }

    var effectiveWatchlistForSync: [String] {
        var combined: [String] = []
        var seen = Set<String>()
        if let activeCustom = customWatchlists.first(where: { $0.id == activeCustomListId }) {
            for s in activeCustom.symbols where seen.insert(s.uppercased()).inserted {
                combined.append(s.uppercased())
            }
        }
        for s in watchlistSymbols where !removedWatchlistSymbols.contains(s.uppercased()) && seen.insert(s.uppercased()).inserted {
            combined.append(s.uppercased())
        }
        for list in customWatchlists {
            for s in list.symbols where seen.insert(s.uppercased()).inserted {
                combined.append(s.uppercased())
            }
        }
        return combined
    }

    func syncWatchlistToBackend(force: Bool = false) async {
        guard !usesLocalPriceAlerts else { return }
        let syms = effectiveWatchlistForSync
        let sig = syms.joined(separator: ",")
        guard force || sig != lastSyncedWatchlistSig else { return }
        let body = SyncWatchlistBody(symbols: syms)
        if let _: SyncWatchlistResponse = try? await MonitorAPI.shared.put("/api/alert-rules/watchlist", body: body) {
            lastSyncedWatchlistSig = sig
        }
    }

    func deletePriceAlert(id: Int) async {
        if usesLocalPriceAlerts {
            localPriceAlerts.removeAll { $0.id == id }
            saveLocalPriceAlerts()
            priceAlerts = localPriceAlerts
            return
        }
        if let res: PriceAlertsPayload = try? await MonitorAPI.shared.delete("/api/price-alerts/\(id)") {
            priceAlerts = res.items
        }
    }

    func evaluateAllLocalPriceAlerts(quotes: [String: Double]) {
        guard usesLocalPriceAlerts, localPriceAlerts.contains(where: \.isActive) else { return }
        let nowMs = Date().timeIntervalSince1970 * 1000.0
        var changed = false
        var fired: [(PriceAlertItem, Double)] = []

        for idx in localPriceAlerts.indices where localPriceAlerts[idx].isActive {
            let item = localPriceAlerts[idx]
            guard let cur = quotes[item.symbol], cur.isFinite, cur > 0 else { continue }
            let hit = item.isAbove ? (cur >= item.targetPrice) : (cur <= item.targetPrice)
            if hit {
                let updated = PriceAlertItem(
                    id: item.id,
                    symbol: item.symbol,
                    targetPrice: item.targetPrice,
                    direction: item.direction,
                    note: item.note,
                    status: "triggered",
                    createdMs: item.createdMs,
                    triggeredMs: nowMs,
                    triggeredPrice: cur
                )
                localPriceAlerts[idx] = updated
                fired.append((updated, cur))
                changed = true
            }
        }

        guard changed else { return }
        saveLocalPriceAlerts()
        priceAlerts = localPriceAlerts
        NSSound(named: "Glass")?.play()

        let profile = notificationProfile
        for (alert, cur) in fired {
            let short = PriceFormatter.shortSymbol(alert.symbol)
            let dirText = alert.isAbove ? "涨破" : "跌破"
            let title = "\(short) \(dirText) \(PriceFormatter.format(alert.targetPrice))"
            let notePart = alert.note.isEmpty ? "" : " · \(alert.note)"
            let body = "当前价 \(PriceFormatter.format(cur))\(notePart)"
            showToast("🔔 \(title)")
            if profile.hasAnyCustomChannel {
                Task {
                    _ = await dispatchCustomNotification(profile: profile, title: title, body: body)
                }
            }
        }
    }

    func evaluateLocalPriceAlerts(symbol: String, price: Double) {
        guard usesLocalPriceAlerts else { return }
        evaluateAllLocalPriceAlerts(quotes: [symbol: price])
    }

}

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
        guard usesLocalPriceAlerts else { return }
        let hasActiveRule = localAlertRules.contains { $0.enabled && LocalSignalAlertEngine.isLocallySupported(ruleId: $0.id) }
        let hasActiveCustom = localCustomConditionAlerts.contains { $0.enabled && LocalSignalAlertEngine.isLocallySupported(customKind: $0.kind) }
        guard hasActiveRule || hasActiveCustom else { return }

        let nowMs = Date().timeIntervalSince1970 * 1000.0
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
        if alertTriggerLogs != snap.recentTriggers {
            alertTriggerLogs = snap.recentTriggers
        }
        if let ch = snap.channels, alertChannels != ch {
            alertChannels = ch
        }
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

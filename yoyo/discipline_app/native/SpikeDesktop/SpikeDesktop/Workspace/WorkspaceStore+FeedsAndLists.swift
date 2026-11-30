import AppKit
import Foundation
import SwiftUI

extension WorkspaceStore {
    // MARK: - Custom Watchlists CRUD

    var activeCustomWatchlist: CustomWatchlist? {
        guard let cid = activeCustomListId else { return nil }
        return customWatchlists.first(where: { $0.id == cid })
    }

    func saveCustomWatchlists() {
        if let data = try? JSONEncoder().encode(customWatchlists) {
            UserDefaults.standard.set(data, forKey: "spike.desktop.customWatchlists.v1")
        }
    }

    func createCustomWatchlist(name: String) {
        let trimmed = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        let list = CustomWatchlist(id: UUID().uuidString, name: trimmed, symbols: [], starred: true)
        customWatchlists.append(list)
        saveCustomWatchlists()
        selectedSource = .watchlist
        activeCustomListId = list.id
        showToast("已创建列表「\(trimmed)」")
    }

    func renameCustomWatchlist(id: String, name: String) {
        let trimmed = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty, let idx = customWatchlists.firstIndex(where: { $0.id == id }) else { return }
        customWatchlists[idx].name = trimmed
        saveCustomWatchlists()
    }

    func clearCustomWatchlist(id: String) {
        guard let idx = customWatchlists.firstIndex(where: { $0.id == id }) else { return }
        customWatchlists[idx].symbols.removeAll()
        saveCustomWatchlists()
    }

    func deleteCustomWatchlist(id: String) {
        customWatchlists.removeAll { $0.id == id }
        if activeCustomListId == id { activeCustomListId = nil }
        saveCustomWatchlists()
    }

    func toggleStarCustomWatchlist(id: String) {
        guard let idx = customWatchlists.firstIndex(where: { $0.id == id }) else { return }
        customWatchlists[idx].starred.toggle()
        saveCustomWatchlists()
    }

    func addSymbol(_ symbol: String, toCustomList id: String) {
        let norm = symbol.uppercased()
        guard let idx = customWatchlists.firstIndex(where: { $0.id == id }) else { return }
        if !customWatchlists[idx].symbols.contains(norm) {
            customWatchlists[idx].symbols.insert(norm, at: 0)
            saveCustomWatchlists()
            showToast("已添加 \(PriceFormatter.shortSymbol(norm)) 到「\(customWatchlists[idx].name)」")
        }
    }

    /// Dispatches an optional personal Bark / Telegram notification (never touches server defaults).
    func dispatchCustomNotification(profile: UserNotificationProfile, title: String, body: String) async -> String {
        let prefix = profile.displayName.trimmingCharacters(in: .whitespacesAndNewlines)
        let fullTitle = prefix.isEmpty ? title : "[\(prefix)] \(title)"
        var notes: [String] = []

        if profile.customBarkEnabled {
            let raw = profile.barkURL.trimmingCharacters(in: .whitespacesAndNewlines)
            if !raw.isEmpty {
                let base = raw.hasSuffix("/") ? raw : (raw + "/")
                let tEnc = fullTitle.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? "SPIKE"
                let bEnc = body.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? "OK"
                if let url = URL(string: "\(base)\(tEnc)/\(bEnc)") {
                    var req = URLRequest(url: url)
                    req.timeoutInterval = 6
                    if let (_, resp) = try? await URLSession.shared.data(for: req),
                       let http = resp as? HTTPURLResponse, (200...299).contains(http.statusCode) {
                        notes.append("Bark 发送成功")
                    } else {
                        notes.append("Bark 发送失败，请核对 URL")
                    }
                }
            }
        }

        if profile.customTelegramEnabled {
            let token = profile.telegramBotToken.trimmingCharacters(in: .whitespacesAndNewlines)
            let chat = profile.telegramChatId.trimmingCharacters(in: .whitespacesAndNewlines)
            if !token.isEmpty, !chat.isEmpty,
               let url = URL(string: "https://api.telegram.org/bot\(token)/sendMessage") {
                var req = URLRequest(url: url)
                req.httpMethod = "POST"
                req.timeoutInterval = 8
                req.setValue("application/json", forHTTPHeaderField: "Content-Type")
                req.httpBody = try? JSONSerialization.data(withJSONObject: [
                    "chat_id": chat,
                    "text": "\(fullTitle)\n\(body)",
                ])
                if let (_, resp) = try? await URLSession.shared.data(for: req),
                   let http = resp as? HTTPURLResponse, (200...299).contains(http.statusCode) {
                    notes.append("Telegram 发送成功")
                } else {
                    notes.append("Telegram 发送失败，请核对 Token / Chat ID")
                }
            }
        }

        return notes.isEmpty ? "请先开启并填写至少一个通知通道" : notes.joined(separator: " · ")
    }

    func resetWatchlistToDefault() {
        watchlistSymbols = Self.defaultWatchlistSymbols
        removedWatchlistSymbols.removeAll()
        watchlistSortMode = .custom
        UserDefaults.standard.set(watchlistSymbols, forKey: "spike.desktop.watchlist")
        UserDefaults.standard.removeObject(forKey: "spike.desktop.watchlistRemoved")
    }

    func pinWatchlistSymbol(_ symbol: String) {
        let norm = symbol.uppercased()
        if let cid = activeCustomListId, let idx = customWatchlists.firstIndex(where: { $0.id == cid }) {
            customWatchlists[idx].symbols.removeAll { $0 == norm }
            customWatchlists[idx].symbols.insert(norm, at: 0)
            watchlistSortMode = .custom
            saveCustomWatchlists()
            return
        }
        removedWatchlistSymbols.remove(norm)
        watchlistSymbols.removeAll { $0 == norm }
        watchlistSymbols.insert(norm, at: 0)
        watchlistSortMode = .custom
        UserDefaults.standard.set(watchlistSymbols, forKey: "spike.desktop.watchlist")
        UserDefaults.standard.set(Array(removedWatchlistSymbols), forKey: "spike.desktop.watchlistRemoved")
    }

    func moveWatchlistSymbol(_ symbol: String, by offset: Int) {
        let norm = symbol.uppercased()
        if let cid = activeCustomListId, let cidx = customWatchlists.firstIndex(where: { $0.id == cid }) {
            guard let idx = customWatchlists[cidx].symbols.firstIndex(of: norm) else { return }
            let target = max(0, min(customWatchlists[cidx].symbols.count - 1, idx + offset))
            guard target != idx else { return }
            customWatchlists[cidx].symbols.remove(at: idx)
            customWatchlists[cidx].symbols.insert(norm, at: target)
            watchlistSortMode = .custom
            saveCustomWatchlists()
            return
        }
        if !watchlistSymbols.contains(norm) {
            watchlistSymbols.append(norm)
        }
        guard let idx = watchlistSymbols.firstIndex(of: norm) else { return }
        let target = max(0, min(watchlistSymbols.count - 1, idx + offset))
        guard target != idx else { return }
        watchlistSymbols.remove(at: idx)
        watchlistSymbols.insert(norm, at: target)
        watchlistSortMode = .custom
        UserDefaults.standard.set(watchlistSymbols, forKey: "spike.desktop.watchlist")
    }

    func moveWatchlistSymbol(_ source: String, before target: String) {
        let src = source.uppercased()
        let dst = target.uppercased()
        guard src != dst else { return }
        if let cid = activeCustomListId, let cidx = customWatchlists.firstIndex(where: { $0.id == cid }) {
            guard let fromIdx = customWatchlists[cidx].symbols.firstIndex(of: src),
                  let toIdx = customWatchlists[cidx].symbols.firstIndex(of: dst) else { return }
            customWatchlists[cidx].symbols.remove(at: fromIdx)
            let insertIdx = min(toIdx, customWatchlists[cidx].symbols.count)
            customWatchlists[cidx].symbols.insert(src, at: insertIdx)
            watchlistSortMode = .custom
            saveCustomWatchlists()
            return
        }
        if !watchlistSymbols.contains(src) { watchlistSymbols.append(src) }
        if !watchlistSymbols.contains(dst) { watchlistSymbols.append(dst) }
        guard let fromIdx = watchlistSymbols.firstIndex(of: src),
              let toIdx = watchlistSymbols.firstIndex(of: dst) else { return }
        watchlistSymbols.remove(at: fromIdx)
        let insertIdx = min(toIdx, watchlistSymbols.count)
        watchlistSymbols.insert(src, at: insertIdx)
        watchlistSortMode = .custom
        UserDefaults.standard.set(watchlistSymbols, forKey: "spike.desktop.watchlist")
    }

    // MARK: - Pine User Scripts Management

    var enabledPineCount: Int {
        pineScripts.filter(\.enabled).count
    }

    func openPineEditor(scriptId: String? = nil) {
        if let scriptId, pineScripts.contains(where: { $0.id == scriptId }) {
            selectedPineScriptId = scriptId
        } else if selectedPineScriptId.isEmpty {
            selectedPineScriptId = pineScripts.first?.id ?? ""
        }
        showPineEditor = true
    }

    @discardableResult
    func createBlankPineScript() -> PineUserScript {
        let num = pineScripts.count + 1
        let item = PineUserScript(
            id: "pine-\(UUID().uuidString.prefix(8))",
            name: "自定义指标 \(num)",
            code: """
            //@version=5
            indicator("自定义指标 \(num)", overlay=true)
            len = input.int(20, title="均线周期")
            ma = ta.ema(close, len)
            plot(ma, title="EMA", color=#F59E0B, linewidth=1.6)
            """,
            enabled: false,
            updatedAt: Date()
        )
        pineScripts.append(item)
        selectedPineScriptId = item.id
        PineScriptStore.shared.save(pineScripts)
        return item
    }

    @discardableResult
    func createPineScriptFromTemplate(_ tpl: PineUserScript) -> PineUserScript {
        let item = PineUserScript(
            id: "pine-\(UUID().uuidString.prefix(8))",
            name: tpl.name,
            code: tpl.code,
            enabled: false,
            updatedAt: Date()
        )
        pineScripts.append(item)
        selectedPineScriptId = item.id
        PineScriptStore.shared.save(pineScripts)
        return item
    }

    func updatePineScript(id: String, code: String, enabled: Bool) {
        guard let idx = pineScripts.firstIndex(where: { $0.id == id }) else { return }
        let extracted = PineScriptEngine.extractTitle(from: code, fallback: pineScripts[idx].name)
        pineScripts[idx].code = code
        pineScripts[idx].name = extracted
        pineScripts[idx].enabled = enabled
        pineScripts[idx].updatedAt = Date()
        PineScriptStore.shared.save(pineScripts)

        // Validate immediately against current tab candles so line errors appear even if disabled
        let check = PineScriptEngine.evaluate(script: pineScripts[idx], candles: activeTab.repo.candles)
        pineLastError = check.error
        recomputeAllTabsPine()
        if check.error == nil {
            showToast(enabled ? "已应用 Pine 指标：\(extracted)" : "已隐藏 Pine 指标：\(extracted)")
        }
    }

    func togglePineScript(id: String) {
        guard let idx = pineScripts.firstIndex(where: { $0.id == id }) else { return }
        pineScripts[idx].enabled.toggle()
        PineScriptStore.shared.save(pineScripts)
        recomputeAllTabsPine()
    }

    func deletePineScript(id: String) {
        guard pineScripts.count > 1 else { return }
        pineScripts.removeAll { $0.id == id }
        if selectedPineScriptId == id {
            selectedPineScriptId = pineScripts.first?.id ?? ""
        }
        pineLastError = nil
        PineScriptStore.shared.save(pineScripts)
        recomputeAllTabsPine()
    }

    func recomputeAllTabsPine() {
        for tab in tabs {
            tab.recomputePineScripts(pineScripts)
        }
    }

    // MARK: - Quick Period, Screenshot & Toast

    func openQuickPeriodPicker(initialDigit: String) {
        quickPeriodInitialDigit = initialDigit
        showQuickPeriodPicker = true
    }

    func showToast(_ message: String) {
        toastClearTask?.cancel()
        toastMessage = message
        toastClearTask = Task { [weak self] in
            try? await Task.sleep(for: .milliseconds(1900))
            guard !Task.isCancelled else { return }
            self?.toastMessage = nil
        }
    }

    func copyWindowSnapshotToClipboard() {
        guard let win = NSApp.keyWindow, let view = win.contentView else {
            showToast("未能捕获当前窗口")
            return
        }
        guard let rep = view.bitmapImageRepForCachingDisplay(in: view.bounds) else {
            showToast("未能生成截图")
            return
        }
        view.cacheDisplay(in: view.bounds, to: rep)
        let img = NSImage(size: view.bounds.size)
        img.addRepresentation(rep)
        let pb = NSPasteboard.general
        pb.clearContents()
        pb.writeObjects([img])
        showToast("已复制图表截图到剪贴板 (⌘V 粘贴)")
    }

    func recordPriceFlashes(old: [String: Double], new: [String: Double]) {
        let now = Date()
        var flashes: [String: Int] = [:]
        var diffs = priceTickDiffs
        // Prune stale digit highlights older than 12s so idle rows settle back to calm neutral
        diffs = diffs.filter { now.timeIntervalSince($0.value.updatedAt) < 12.0 }

        for (sym, np) in new where np > 0 {
            if let op = old[sym], op > 0, abs(np - op) > op * 1e-8 {
                let dir = np > op ? 1 : -1
                flashes[sym] = dir
                let oldText = PriceFormatter.format(op)
                let newText = PriceFormatter.format(np)
                if oldText != newText {
                    diffs[sym] = PriceTickDiff(previousText: oldText, direction: dir, updatedAt: now)
                }
            }
        }
        priceTickDiffs = diffs
        rawPriceTickDiffs = diffs
        guard !flashes.isEmpty else { return }
        priceFlashDirection = flashes
        flashClearTask?.cancel()
        flashClearTask = Task { [weak self] in
            try? await Task.sleep(for: .milliseconds(700))
            guard !Task.isCancelled else { return }
            self?.priceFlashDirection = [:]
        }
    }

    /// Real-time WebSocket live price tick updater so active symbol digits flash instantly in Watchlist/signal rows.
    func recordLiveQuoteTick(symbol: String, price: Double?) {
        guard let price, price.isFinite, price > 0 else { return }
        let norm = symbol.uppercased()
        let prev = rawQuotesSnapshot[norm] ?? okxTickers[norm]?.last
        rawQuotesSnapshot[norm] = price
        marketQuotes[norm] = price
        if let prev, prev > 0, abs(price - prev) > prev * 1e-8 {
            let oldText = PriceFormatter.format(prev)
            let newText = PriceFormatter.format(price)
            if oldText != newText {
                let tick = PriceTickDiff(
                    previousText: oldText,
                    direction: price > prev ? 1 : -1,
                    updatedAt: Date()
                )
                rawPriceTickDiffs[norm] = tick
                priceTickDiffs[norm] = tick
            }
        }
        onLiveQuoteTick?(norm)
        evaluateLocalPriceAlerts(symbol: norm, price: price)
    }

    // MARK: - Symbol Color Flags (TradingView Flagged List)

    func flagColor(for symbol: String) -> SymbolFlagColor? {
        symbolFlags[symbol.uppercased()]
    }

    func toggleFlag(for symbol: String) {
        let norm = symbol.uppercased()
        if symbolFlags[norm] != nil {
            setFlag(nil, for: norm)
        } else {
            setFlag(lastUsedFlagColor, for: norm)
        }
    }

    func setFlag(_ color: SymbolFlagColor?, for symbol: String) {
        let norm = symbol.uppercased()
        if let color {
            symbolFlags[norm] = color
            lastUsedFlagColor = color
            if !flaggedOrder.contains(norm) {
                flaggedOrder.insert(norm, at: 0)
            }
        } else {
            symbolFlags.removeValue(forKey: norm)
            flaggedOrder.removeAll { $0 == norm }
        }
        persistSymbolFlags()
    }

    func clearFlags(color: SymbolFlagColor? = nil) {
        if let color {
            let removed = Set(symbolFlags.filter { $0.value == color }.map(\.key))
            for k in removed { symbolFlags.removeValue(forKey: k) }
            flaggedOrder.removeAll { removed.contains($0) }
        } else {
            symbolFlags.removeAll()
            flaggedOrder.removeAll()
        }
        persistSymbolFlags()
    }

    func flagCount(for color: SymbolFlagColor? = nil) -> Int {
        guard let color else { return symbolFlags.count }
        return symbolFlags.values.filter { $0 == color }.count
    }

    func persistSymbolFlags() {
        var encoded: [String: String] = [:]
        for (k, v) in symbolFlags { encoded[k] = v.rawValue }
        UserDefaults.standard.set(encoded, forKey: "spike.desktop.symbolFlags")
        UserDefaults.standard.set(flaggedOrder, forKey: "spike.desktop.flaggedOrder")
        UserDefaults.standard.set(lastUsedFlagColor.rawValue, forKey: "spike.desktop.lastFlagColor")
    }

    func cycleWatchlistSort(column: WatchlistSortColumn) {
        switch column {
        case .change:
            switch watchlistSortMode {
            case .changeDesc: watchlistSortMode = .changeAsc
            case .changeAsc: watchlistSortMode = .custom
            default: watchlistSortMode = .changeDesc
            }
        case .price:
            switch watchlistSortMode {
            case .priceDesc: watchlistSortMode = .priceAsc
            case .priceAsc: watchlistSortMode = .custom
            default: watchlistSortMode = .priceDesc
            }
        case .symbol:
            switch watchlistSortMode {
            case .symbolAsc: watchlistSortMode = .symbolDesc
            case .symbolDesc: watchlistSortMode = .custom
            default: watchlistSortMode = .symbolAsc
            }
        }
    }

    func cycleSignalSort(column: WatchlistSortColumn) {
        switch column {
        case .change:
            switch sortMode {
            case .changeDesc: sortMode = .changeAsc
            case .changeAsc: sortMode = .timeDesc
            default: sortMode = .changeDesc
            }
        case .price:
            switch sortMode {
            case .priceDesc: sortMode = .priceAsc
            case .priceAsc: sortMode = .timeDesc
            default: sortMode = .priceDesc
            }
        case .symbol:
            switch sortMode {
            case .symbolAsc: sortMode = .symbolDesc
            case .symbolDesc: sortMode = .timeDesc
            default: sortMode = .symbolAsc
            }
        }
    }

    func applyWatchlistSort(_ base: [String]) -> [String] {
        switch watchlistSortMode {
        case .custom:
            return base
        case .changeDesc:
            return base.sorted { (okxTickers[$0]?.change24hPct ?? -9999) > (okxTickers[$1]?.change24hPct ?? -9999) }
        case .changeAsc:
            return base.sorted { (okxTickers[$0]?.change24hPct ?? 9999) < (okxTickers[$1]?.change24hPct ?? 9999) }
        case .priceDesc:
            return base.sorted { (okxTickers[$0]?.last ?? rawQuotesSnapshot[$0] ?? -1) > (okxTickers[$1]?.last ?? rawQuotesSnapshot[$1] ?? -1) }
        case .priceAsc:
            return base.sorted { (okxTickers[$0]?.last ?? rawQuotesSnapshot[$0] ?? Double.greatestFiniteMagnitude) < (okxTickers[$1]?.last ?? rawQuotesSnapshot[$1] ?? Double.greatestFiniteMagnitude) }
        case .symbolAsc:
            return base.sorted { PriceFormatter.shortSymbol($0) < PriceFormatter.shortSymbol($1) }
        case .symbolDesc:
            return base.sorted { PriceFormatter.shortSymbol($0) > PriceFormatter.shortSymbol($1) }
        case .turnoverDesc:
            return base.sorted { (okxTickers[$0]?.turnover24hUsdt ?? 0) > (okxTickers[$1]?.turnover24hUsdt ?? 0) }
        }
    }

    /// Full OKX USDT.P (`-USDT-SWAP`) universe: pinned/custom watchlist first, followed by every live OKX USDT-SWAP sorted by 24h turnover.
    var allWatchlistSymbols: [String] {
        var result: [String] = []
        var seen = Set<String>()
        let hasLiveTickers = !okxTickers.isEmpty

        for sym in watchlistSymbols {
            let norm = sym.uppercased()
            guard norm.hasSuffix("-USDT-SWAP"), !removedWatchlistSymbols.contains(norm) else { continue }
            // Drop delisted symbols with no live OKX ticker once tickers are loaded (unless still present in rawQuotesSnapshot)
            if hasLiveTickers && okxTickers[norm] == nil && rawQuotesSnapshot[norm] == nil {
                continue
            }
            if seen.insert(norm).inserted {
                result.append(norm)
            }
        }

        var extra: [String] = []
        for sym in okxTickers.keys {
            let norm = sym.uppercased()
            guard norm.hasSuffix("-USDT-SWAP"), !removedWatchlistSymbols.contains(norm) else { continue }
            if seen.insert(norm).inserted {
                extra.append(norm)
            }
        }
        for item in marketItems {
            let norm = item.symbol.uppercased()
            guard norm.hasSuffix("-USDT-SWAP"), !removedWatchlistSymbols.contains(norm) else { continue }
            if seen.insert(norm).inserted {
                extra.append(norm)
            }
        }

        if !extra.isEmpty {
            extra.sort { a, b in
                let va = okxTickers[a]?.turnover24hUsdt ?? 0
                let vb = okxTickers[b]?.turnover24hUsdt ?? 0
                if abs(va - vb) > 1 { return va > vb }
                return PriceFormatter.shortSymbol(a) < PriceFormatter.shortSymbol(b)
            }
            result.append(contentsOf: extra)
        }
        return result
    }

    var filteredFlaggedSymbols: [String] {
        var hasher = Hasher()
        hasher.combine(flagRevision)
        hasher.combine(selectedFlagColorFilter?.rawValue)
        hasher.combine(watchlistSortMode)
        hasher.combine(signalSearch)
        hasher.combine(marketBatchVersion)
        let key = hasher.finalize()
        if key == flaggedCacheKey && !flaggedCacheValue.isEmpty {
            return flaggedCacheValue
        }

        let q = signalSearch.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        let base = flaggedOrder.filter { sym in
            guard let c = symbolFlags[sym] else { return false }
            if let filter = selectedFlagColorFilter, c != filter { return false }
            if !q.isEmpty && !PriceFormatter.shortSymbol(sym).uppercased().contains(q) && !sym.uppercased().contains(q) {
                return false
            }
            return true
        }
        let sorted = applyWatchlistSort(base)
        flaggedCacheKey = key
        flaggedCacheValue = sorted
        return sorted
    }

    var filteredWatchlist: [String] {
        var hasher = Hasher()
        hasher.combine(activeCustomListId)
        if let custom = activeCustomWatchlist {
            hasher.combine(custom.symbols)
        } else {
            hasher.combine(watchlistSymbols)
            hasher.combine(removedWatchlistSymbols.count)
        }
        hasher.combine(watchlistSortMode)
        hasher.combine(signalSearch)
        hasher.combine(marketBatchVersion)
        let key = hasher.finalize()
        if key == watchlistCacheKey && !watchlistCacheValue.isEmpty {
            return watchlistCacheValue
        }

        let q = signalSearch.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        let universe = activeCustomWatchlist?.symbols ?? allWatchlistSymbols
        let base = q.isEmpty ? universe : universe.filter {
            PriceFormatter.shortSymbol($0).uppercased().contains(q)
                || PriceFormatter.tabSymbol($0).uppercased().contains(q)
                || $0.uppercased().contains(q)
        }
        let sorted = applyWatchlistSort(base)
        watchlistCacheKey = key
        watchlistCacheValue = sorted
        return sorted
    }


    // MARK: - Smart Volume-Ranked Symbol Search

    static let majorBaseOrder: [String: Int] = {
        let majors = [
            "BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "SUI", "HYPE",
            "PEPE", "ADA", "LINK", "AVAX", "LTC", "AAVE", "UNI", "TRUMP",
            "WIF", "TON", "ARB", "OP", "DOT", "NEAR", "APT", "BCH", "ENA", "FIL"
        ]
        var dict: [String: Int] = [:]
        for (idx, sym) in majors.enumerated() { dict[sym] = idx }
        return dict
    }()

    func rankedMarketItems(query rawQuery: String, limit: Int = 80) -> [MondayFibMarketItem] {
        let q = rawQuery.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        let baseList: [MondayFibMarketItem]
        if q.isEmpty {
            baseList = marketItems
        } else {
            baseList = marketItems.filter { item in
                let short = PriceFormatter.shortSymbol(item.symbol).uppercased()
                return short.contains(q) || item.symbol.uppercased().contains(q)
            }
        }

        let sorted = baseList.sorted { a, b in
            let sa = PriceFormatter.shortSymbol(a.symbol).uppercased()
            let sb = PriceFormatter.shortSymbol(b.symbol).uppercased()

            if !q.isEmpty {
                let exactA = (sa == q)
                let exactB = (sb == q)
                if exactA != exactB { return exactA }

                let prefA = sa.hasPrefix(q)
                let prefB = sb.hasPrefix(q)
                if prefA != prefB { return prefA }
            }

            let majA = Self.majorBaseOrder[sa]
            let majB = Self.majorBaseOrder[sb]
            if let ma = majA, let mb = majB { return ma < mb }
            if majA != nil { return true }
            if majB != nil { return false }

            let volA = okxTickers[a.symbol]?.turnover24hUsdt ?? 0
            let volB = okxTickers[b.symbol]?.turnover24hUsdt ?? 0
            if abs(volA - volB) > 1 { return volA > volB }

            let touchA = (a.touches?.isEmpty == false)
            let touchB = (b.touches?.isEmpty == false)
            if touchA != touchB { return touchA }

            return sa < sb
        }
        return Array(sorted.prefix(limit))
    }

    func loadBookletAndBacktest(track: String, appendOffset: Int = 0) async {
        selectedPaperTrack = track
        backtestLoading = true
        defer { backtestLoading = false }

        if researchBooklet == nil {
            if let res: ResearchBookletPayload = try? await MonitorAPI.shared.get("/static/strategy-booklet/research.json") {
                researchBooklet = res
            }
        }
        if bookletHistory[track] == nil {
            if let hist: BookletHistoryPayload = try? await MonitorAPI.shared.get("/static/strategy-booklet/\(track)-history.json") {
                bookletHistory[track] = hist
            }
        }
        let q = backtestSearch.trimmingCharacters(in: .whitespacesAndNewlines)
        var queryItems: [URLQueryItem] = [
            URLQueryItem(name: "track", value: track),
            URLQueryItem(name: "sort", value: "time"),
            URLQueryItem(name: "direction", value: "desc"),
            URLQueryItem(name: "include_paper", value: "1"),
            URLQueryItem(name: "offset", value: String(appendOffset)),
            URLQueryItem(name: "limit", value: "50"),
            URLQueryItem(name: "query", value: q),
        ]
        if !backtestOriginFilter.rawValue.isEmpty {
            queryItems.append(URLQueryItem(name: "origin", value: backtestOriginFilter.rawValue))
        }
        if let page: StrategyBacktestPage = try? await MonitorAPI.shared.get(
            "/api/strategy-backtest",
            query: queryItems
        ) {
            if appendOffset > 0, let prev = backtestPages[track] {
                var seen = Set(prev.rows.map(\.id))
                let extra = page.rows.filter { seen.insert($0.id).inserted }
                backtestPages[track] = StrategyBacktestPage(
                    track: page.track, total: page.total, offset: page.offset,
                    hasMore: page.hasMore, rows: prev.rows + extra,
                    paperSummary: page.paperSummary ?? prev.paperSummary
                )
            } else {
                backtestPages[track] = page
            }
        }
    }

    func mergedPaperClosed(for track: String, includeUnfunded: Bool) -> [PaperPositionItem] {
        guard let snap = paperTracks[track] else { return [] }
        let base = includeUnfunded ? snap.sortedAllClosed : snap.sortedFundedClosed
        let extra = paperExtraClosed[track] ?? []
        guard !extra.isEmpty else { return base }
        var byId: [Int: PaperPositionItem] = [:]
        for item in base { byId[item.id] = item }
        for item in extra where (includeUnfunded || item.isFunded) {
            if byId[item.id] == nil { byId[item.id] = item }
        }
        return byId.values.sorted { a, b in
            let ta = a.exitMs ?? a.fillMs ?? 0, tb = b.exitMs ?? b.fillMs ?? 0
            return ta == tb ? a.id > b.id : ta > tb
        }
    }

    func totalFundedClosedCount(for track: String) -> Int {
        let loaded = mergedPaperClosed(for: track, includeUnfunded: false).count
        let statsTotal = paperTracks[track]?.stats?.takenClosed ?? loaded
        return max(loaded, statsTotal)
    }

    func hasMorePaperClosed(for track: String, includeUnfunded: Bool) -> Bool {
        if track == "live-cloud-v17" || includeUnfunded { return false }
        if let explicit = paperHistoryHasMore[track] { return explicit }
        let loaded = mergedPaperClosed(for: track, includeUnfunded: false).count
        let total = paperTracks[track]?.stats?.takenClosed ?? loaded
        return total > loaded
    }

    func loadMorePaperClosed(track: String) async {
        guard !paperHistoryLoading, track != "live-cloud-v17" else { return }
        paperHistoryLoading = true
        defer { paperHistoryLoading = false }
        let baseLoaded = paperTracks[track]?.sortedFundedClosed.count ?? 0
        let offset = paperHistoryNextOffset[track] ?? max(0, baseLoaded - 20)
        if let page: PaperHistoryPagePayload = try? await MonitorAPI.shared.get(
            "/api/monday-reclaim-paper/history",
            query: [
                URLQueryItem(name: "track", value: track),
                URLQueryItem(name: "tab", value: "closed"),
                URLQueryItem(name: "scope", value: "funded"),
                URLQueryItem(name: "sort", value: "time_desc"),
                URLQueryItem(name: "offset", value: String(offset)),
                URLQueryItem(name: "limit", value: "100"),
            ]
        ) {
            var cur = paperExtraClosed[track] ?? []
            var seen = Set(cur.map(\.id))
            for item in page.rows where seen.insert(item.id).inserted {
                cur.append(item)
            }
            paperExtraClosed[track] = cur
            paperHistoryNextOffset[track] = offset + page.rows.count
            paperHistoryHasMore[track] = page.hasMore
        }
    }

    func paperOverlays(for symbol: String) -> [PaperOverlayTrade] {
        guard let track = paperTracks[selectedPaperTrack] else { return [] }
        let rows = track.sortedOpen + mergedPaperClosed(for: selectedPaperTrack, includeUnfunded: false)
        return rows.filter { $0.symbol == symbol && $0.isFunded && ($0.entry ?? 0) > 0 }.prefix(12).map { row in
            PaperOverlayTrade(
                id: row.id,
                symbol: row.symbol,
                side: row.side,
                entry: row.entry ?? 0,
                target: row.target,
                stop: row.bePrice ?? row.backstop,
                entryTime: (row.fillMs ?? 0) / 1000.0,
                exitTime: row.exitMs.map { $0 / 1000.0 },
                exitPrice: row.exitPrice,
                pnl: row.pnl,
                netBp: row.netBp,
                reason: row.reason,
                pnlText: row.pnl.map { String(format: "%+.2fU", $0) },
                isSelected: row.id == selectedPaperPositionId
            )
        }
    }

    // MARK: Filtered views

    var filteredMonthTouches: [TouchReclaimItem] { filterTouches(monthTouches, source: .monthTouch) }
    var filteredWeekTouches: [TouchReclaimItem] { filterTouches(weekTouches, source: .weekTouch) }

    func compareSignalCommon(symA: String, symB: String, timeA: Double, timeB: Double, fallbackChangeA: Double? = nil, fallbackChangeB: Double? = nil) -> Bool {
        switch sortMode {
        case .timeDesc:
            return timeA > timeB
        case .timeAsc:
            return timeA < timeB
        case .scoreDesc:
            return timeA > timeB
        case .changeDesc:
            let ca = fallbackChangeA ?? okxTickers[symA]?.change24hPct ?? -9999
            let cb = fallbackChangeB ?? okxTickers[symB]?.change24hPct ?? -9999
            return ca == cb ? timeA > timeB : ca > cb
        case .changeAsc:
            let ca = fallbackChangeA ?? okxTickers[symA]?.change24hPct ?? 9999
            let cb = fallbackChangeB ?? okxTickers[symB]?.change24hPct ?? 9999
            return ca == cb ? timeA > timeB : ca < cb
        case .priceDesc:
            let pa = marketQuotes[symA] ?? okxTickers[symA]?.last ?? -1
            let pb = marketQuotes[symB] ?? okxTickers[symB]?.last ?? -1
            return pa == pb ? timeA > timeB : pa > pb
        case .priceAsc:
            let pa = marketQuotes[symA] ?? okxTickers[symA]?.last ?? Double.greatestFiniteMagnitude
            let pb = marketQuotes[symB] ?? okxTickers[symB]?.last ?? Double.greatestFiniteMagnitude
            return pa == pb ? timeA > timeB : pa < pb
        case .symbolAsc:
            let sa = PriceFormatter.shortSymbol(symA), sb = PriceFormatter.shortSymbol(symB)
            return sa == sb ? timeA > timeB : sa < sb
        case .symbolDesc:
            let sa = PriceFormatter.shortSymbol(symA), sb = PriceFormatter.shortSymbol(symB)
            return sa == sb ? timeA > timeB : sa > sb
        }
    }

    func filterTouches(_ items: [TouchReclaimItem], source: SignalSource) -> [TouchReclaimItem] {
        let q = signalSearch.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        let cutoff24HMs = onlyRecent24H ? (Date().timeIntervalSince1970 * 1000.0 - 86_400_000.0) : 0
        let filtered = items.filter { row in
            if isSignalHidden(source: source, id: row.eventId) { return false }
            if onlyRecent24H && row.eventMs < cutoff24HMs { return false }
            if sideFilter == .upper && !row.isUpper { return false }
            if sideFilter == .lower && row.isUpper { return false }
            if !q.isEmpty && !row.symbol.uppercased().contains(q) { return false }
            return true
        }
        return filtered.sorted { a, b in
            if sortMode == .scoreDesc {
                let sa = a.score ?? -1, sb = b.score ?? -1
                return sa == sb ? a.eventMs > b.eventMs : sa > sb
            }
            return compareSignalCommon(symA: a.symbol, symB: b.symbol, timeA: a.eventMs, timeB: b.eventMs)
        }
    }

    var filteredCloudSignals: [CloudSignalItem] {
        let q = signalSearch.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        let cutoff24HMs = onlyRecent24H ? (Date().timeIntervalSince1970 * 1000.0 - 86_400_000.0) : 0
        let filtered = cloudSignals.filter { row in
            if isSignalHidden(source: .cloud12H, id: row.id) { return false }
            if onlyRecent24H && row.confirmedMs < cutoff24HMs { return false }
            if sideFilter == .upper && row.side > 0 { return false }
            if sideFilter == .lower && row.side < 0 { return false }
            if !q.isEmpty && !row.symbol.uppercased().contains(q) { return false }
            return true
        }
        return filtered.sorted { a, b in
            if sortMode == .scoreDesc {
                let ra = a.plannedRr ?? -1, rb = b.plannedRr ?? -1
                return ra == rb ? a.confirmedMs > b.confirmedMs : ra > rb
            }
            return compareSignalCommon(symA: a.symbol, symB: b.symbol, timeA: a.confirmedMs, timeB: b.confirmedMs)
        }
    }

    var filteredTrendlines: [TrendlineBreakItem] {
        let q = signalSearch.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        let cutoff24HMs = onlyRecent24H ? (Date().timeIntervalSince1970 * 1000.0 - 86_400_000.0) : 0
        let filtered = trendlineBreaks.filter { row in
            if isSignalHidden(source: .trendlineBreak, id: row.eventId) { return false }
            if onlyRecent24H && row.confirmedMs < cutoff24HMs { return false }
            if trendKindFilter == .breakOnly && row.kind == "touch" { return false }
            if trendKindFilter == .touchOnly && row.kind != "touch" { return false }
            return q.isEmpty || row.symbol.uppercased().contains(q)
        }
        return filtered.sorted { a, b in
            compareSignalCommon(
                symA: a.symbol, symB: b.symbol,
                timeA: a.confirmedMs, timeB: b.confirmedMs,
                fallbackChangeA: a.computedChangePct, fallbackChangeB: b.computedChangePct
            )
        }
    }

    /// Only count truly TRIGGERED (unread) price alerts + active market-wide spike alerts.
    /// Pending/monitoring price alerts that have NOT triggered must NEVER show a red badge!
    var unreadAlarmCount: Int {
        let activeSpikes = max(
            alertBatches.filter { $0.active == true }.count,
            globalSpikeAlarm.activeAlerts.count
        )
        let newlyTriggeredPrice = priceAlerts.filter { $0.status == "triggered" && ($0.triggeredMs ?? 0) > lastSeenTriggeredAlertMs }.count
        let newlyTriggeredRules = alertTriggerLogs.filter { $0.category == "fanshen" && $0.eventMs > lastSeenTriggeredAlertMs }.count
        return activeSpikes + newlyTriggeredPrice + newlyTriggeredRules
    }

    func markTriggeredAlertsSeen() {
        let maxPrice = priceAlerts.compactMap { $0.status == "triggered" ? $0.triggeredMs : nil }.max() ?? 0
        let maxLog = alertTriggerLogs.map(\.eventMs).max() ?? 0
        let maxTriggered = max(maxPrice, maxLog)
        if maxTriggered > lastSeenTriggeredAlertMs {
            lastSeenTriggeredAlertMs = maxTriggered
        }
    }

    // MARK: Adaptive Tiered Polling

    nonisolated static func nextFeedPollDelaySeconds(isAppActive: Bool) -> Double {
        isAppActive ? 10.0 : 30.0
    }

    nonisolated static func nextTickerPollDelaySeconds(
        isAppActive: Bool,
        rightSidebarVisible: Bool,
        activeDockTab: RightDockTab,
        hasActiveLocalPriceAlerts: Bool
    ) -> Double {
        if isAppActive {
            if (rightSidebarVisible && activeDockTab == .signals) || hasActiveLocalPriceAlerts {
                return 2.5
            }
            return 8.0
        } else {
            return hasActiveLocalPriceAlerts ? 5.0 : 25.0
        }
    }

    nonisolated static func visibleFeedChannels(
        rightSidebarVisible: Bool,
        activeDockTab: RightDockTab,
        selectedSource: SignalSource,
        anyCloudOverlayEnabled: Bool,
        anyPaperTradesOverlayEnabled: Bool
    ) -> Set<MonitorFeedChannel> {
        var visible: Set<MonitorFeedChannel> = []
        if rightSidebarVisible {
            switch activeDockTab {
            case .signals:
                switch selectedSource {
                case .monthTouch: visible.insert(.monthTouches)
                case .weekTouch: visible.insert(.weekTouches)
                case .cloud12H: visible.insert(.cloudSignals)
                case .trendlineBreak: visible.insert(.trendlineBreaks)
                case .marketAlarm: visible.insert(.spikeAlerts)
                case .watchlist, .flagged: break
                }
            case .alarms:
                visible.insert(.spikeAlerts)
                visible.insert(.serverAlerts)
            case .paper:
                visible.insert(.paperTracks)
            case .booklet:
                break
            }
        }
        if anyCloudOverlayEnabled { visible.insert(.cloudSignals) }
        if anyPaperTradesOverlayEnabled { visible.insert(.paperTracks) }
        return visible
    }

    nonisolated static func pollIntervalSeconds(
        for channel: MonitorFeedChannel,
        isAppActive: Bool,
        rightSidebarVisible: Bool,
        activeDockTab: RightDockTab,
        selectedSource: SignalSource,
        anyCloudOverlayEnabled: Bool,
        anyPaperTradesOverlayEnabled: Bool,
        anyFullHistorySyncingOrReplaying: Bool
    ) -> Double {
        let fast: Double = isAppActive ? 10.0 : 30.0
        let slow: Double = isAppActive ? 60.0 : 180.0
        switch channel {
        case .spikeAlerts, .serverAlerts, .paperTracks:
            return fast
        case .fullHistory:
            if anyFullHistorySyncingOrReplaying {
                return isAppActive ? 12.0 : 45.0
            }
            return slow
        case .mondayFib:
            return slow
        case .monthTouches, .weekTouches, .cloudSignals, .trendlineBreaks:
            let visible = visibleFeedChannels(
                rightSidebarVisible: rightSidebarVisible,
                activeDockTab: activeDockTab,
                selectedSource: selectedSource,
                anyCloudOverlayEnabled: anyCloudOverlayEnabled,
                anyPaperTradesOverlayEnabled: anyPaperTradesOverlayEnabled
            )
            return visible.contains(channel) ? fast : slow
        }
    }

    var hasActiveLocalPriceAlerts: Bool {
        usesLocalPriceAlerts && localPriceAlerts.contains(where: \.isActive)
    }

    var anyCloudOverlayEnabled: Bool {
        tabs.contains { $0.overlayConfig.showCloud }
    }

    var anyPaperTradesOverlayEnabled: Bool {
        tabs.contains { $0.overlayConfig.showPaperTrades }
    }

    var anyFullHistorySyncingOrReplaying: Bool {
        fullHistoryBySymbol.values.contains(where: \.isSyncing)
            || tabs.contains { $0.barReplayActive || $0.replayPayload != nil }
    }

    func currentTickerPollDelaySeconds() -> Double {
        Self.nextTickerPollDelaySeconds(
            isAppActive: isAppActive,
            rightSidebarVisible: rightSidebarVisible,
            activeDockTab: activeDockTab,
            hasActiveLocalPriceAlerts: hasActiveLocalPriceAlerts
        )
    }

    func dueFeedChannels(
        now: Date = Date(),
        forceChannels: Set<MonitorFeedChannel> = [],
        minStaleForForced: Double = 8.0,
        useServerAlerts: Bool,
        isLocalHost: Bool
    ) -> Set<MonitorFeedChannel> {
        let candidates: [MonitorFeedChannel] = forceChannels.isEmpty ? MonitorFeedChannel.allCases : Array(forceChannels)
        var due: Set<MonitorFeedChannel> = []
        let cloudOn = anyCloudOverlayEnabled
        let paperOn = anyPaperTradesOverlayEnabled
        let fhActive = anyFullHistorySyncingOrReplaying

        for ch in candidates {
            if ch == .serverAlerts && !useServerAlerts { continue }
            if ch == .fullHistory && !isLocalHost { continue }
            let last = feedLastFetchedAt[ch] ?? .distantPast
            let elapsed = now.timeIntervalSince(last)
            if !forceChannels.isEmpty {
                if elapsed >= minStaleForForced {
                    due.insert(ch)
                }
            } else {
                let interval = Self.pollIntervalSeconds(
                    for: ch,
                    isAppActive: isAppActive,
                    rightSidebarVisible: rightSidebarVisible,
                    activeDockTab: activeDockTab,
                    selectedSource: selectedSource,
                    anyCloudOverlayEnabled: cloudOn,
                    anyPaperTradesOverlayEnabled: paperOn,
                    anyFullHistorySyncingOrReplaying: fhActive
                )
                if elapsed + 0.5 >= interval {
                    due.insert(ch)
                }
            }
        }
        return due
    }

    func scheduleVisibleFeedRefreshIfStale(minStaleSeconds: Double = 8.0) {
        guard pollingTask != nil else { return }
        let visible = Self.visibleFeedChannels(
            rightSidebarVisible: rightSidebarVisible,
            activeDockTab: activeDockTab,
            selectedSource: selectedSource,
            anyCloudOverlayEnabled: anyCloudOverlayEnabled,
            anyPaperTradesOverlayEnabled: anyPaperTradesOverlayEnabled
        )
        guard !visible.isEmpty else { return }
        let useServer = connectionStatus.isLocal && !notificationProfile.hasAnyCustomChannel
        let due = dueFeedChannels(
            forceChannels: visible,
            minStaleForForced: minStaleSeconds,
            useServerAlerts: useServer,
            isLocalHost: connectionStatus.isLocal
        )
        guard !due.isEmpty else { return }
        Task { [weak self] in
            await self?.refreshAllFeeds(forceChannels: due, minStaleForForced: minStaleSeconds)
        }
    }

    /// Updates `cloudSignals` and recomputes chart indicators ONLY when the payload actually changed.
    @discardableResult
    func applyCloudSignalsIfChanged(_ next: [CloudSignalItem]) -> Bool {
        guard next != cloudSignals else { return false }
        cloudSignals = next
        for tab in tabs {
            tab.recomputeIndicators(cloudSignals: next)
        }
        return true
    }

    func refreshAllFeeds(forceChannels: Set<MonitorFeedChannel> = [], minStaleForForced: Double = 8.0) async {
        let now = Date()
        let cRes: ConnectionStatus
        if !forceChannels.isEmpty,
           connectionStatus.isHealthy,
           let synced = lastSyncAt,
           now.timeIntervalSince(synced) < 15.0 {
            cRes = connectionStatus
        } else {
            cRes = await MonitorAPI.shared.probe()
            connectionStatus = cRes
        }

        let useServerAlerts = cRes.isLocal && !notificationProfile.hasAnyCustomChannel
        let due = dueFeedChannels(
            now: now,
            forceChannels: forceChannels,
            minStaleForForced: minStaleForForced,
            useServerAlerts: useServerAlerts,
            isLocalHost: cRes.isLocal
        )
        let toFetch = due.subtracting(inFlightFeedChannels)
        guard !toFetch.isEmpty else {
            if !useServerAlerts {
                if priceAlerts != localPriceAlerts { priceAlerts = localPriceAlerts }
                if alertRules != localAlertRules { alertRules = localAlertRules }
                if customConditionAlerts != localCustomConditionAlerts { customConditionAlerts = localCustomConditionAlerts }
                if alertTriggerLogs != localAlertTriggerLogs { alertTriggerLogs = localAlertTriggerLogs }
            }
            feedError = cRes.isHealthy ? nil : cRes.label
            return
        }

        inFlightFeedChannels.formUnion(toFetch)
        defer { inFlightFeedChannels.subtract(toFetch) }

        async let mkt: MondayFibSnapshot? = toFetch.contains(.mondayFib)
            ? (try? await MonitorAPI.shared.get("/api/monday-fib", query: [URLQueryItem(name: "compact", value: "true")]))
            : nil
        async let mo: TouchReclaimsPayload? = toFetch.contains(.monthTouches)
            ? (try? await MonitorAPI.shared.get("/api/touch-reclaims", query: [URLQueryItem(name: "kind", value: "month_first_week"), URLQueryItem(name: "limit", value: "1000")]))
            : nil
        async let wk: TouchReclaimsPayload? = toFetch.contains(.weekTouches)
            ? (try? await MonitorAPI.shared.get("/api/touch-reclaims", query: [URLQueryItem(name: "kind", value: "monday"), URLQueryItem(name: "limit", value: "1000")]))
            : nil
        async let cl: CloudSignalsPayload? = toFetch.contains(.cloudSignals)
            ? (try? await MonitorAPI.shared.get("/api/cloud-signals", query: [URLQueryItem(name: "limit", value: "300")]))
            : nil
        async let tl: TrendlineBreaksPayload? = toFetch.contains(.trendlineBreaks)
            ? (try? await MonitorAPI.shared.get("/api/trendline-breaks", query: [URLQueryItem(name: "limit", value: "400")]))
            : nil
        async let al: SpikeAlertsPayload? = toFetch.contains(.spikeAlerts)
            ? (try? await MonitorAPI.shared.get("/api/spike-alerts"))
            : nil
        async let pa: PriceAlertsPayload? = (useServerAlerts && toFetch.contains(.serverAlerts))
            ? (try? await MonitorAPI.shared.get("/api/price-alerts"))
            : nil
        async let ar: AlertRulesSnapshot? = (useServerAlerts && toFetch.contains(.serverAlerts))
            ? (try? await MonitorAPI.shared.get("/api/alert-rules"))
            : nil
        async let pp: PaperLedgerSnapshot? = toFetch.contains(.paperTracks)
            ? (try? await MonitorAPI.shared.get("/api/monday-reclaim-paper", query: [URLQueryItem(name: "compact", value: "true")]))
            : nil
        async let cf: CloudForwardPayload? = toFetch.contains(.paperTracks)
            ? (try? await MonitorAPI.shared.get("/static/strategy-booklet/live-cloud-v17-forward.json"))
            : nil
        async let fh: FullHistoryStatusPayload? = (cRes.isLocal && toFetch.contains(.fullHistory))
            ? (try? await MonitorAPI.shared.get("/api/full-history/status", timeout: 4))
            : nil

        let (mktRes, moRes, wkRes, clRes, tlRes, alRes, paRes, arRes, ppRes, cfRes, fhRes) = await (mkt, mo, wk, cl, tl, al, pa, ar, pp, cf, fh)
        let doneAt = Date()

        if let mktRes {
            feedLastFetchedAt[.mondayFib] = doneAt
            if marketItems != mktRes.items {
                marketItems = mktRes.items
            }
            for item in mktRes.items {
                if let p = item.price, p > 0, okxTickers[item.symbol] == nil {
                    marketQuotes[item.symbol] = p
                    rawQuotesSnapshot[item.symbol] = p
                }
            }
        }
        if let moRes {
            feedLastFetchedAt[.monthTouches] = doneAt
            if monthTouches != moRes.items { monthTouches = moRes.items }
        }
        if let wkRes {
            feedLastFetchedAt[.weekTouches] = doneAt
            if weekTouches != wkRes.items { weekTouches = wkRes.items }
        }
        if let clRes {
            feedLastFetchedAt[.cloudSignals] = doneAt
            applyCloudSignalsIfChanged(clRes.items)
        }
        if let tlRes {
            feedLastFetchedAt[.trendlineBreaks] = doneAt
            if trendlineBreaks != tlRes.items { trendlineBreaks = tlRes.items }
        }
        if let alRes {
            feedLastFetchedAt[.spikeAlerts] = doneAt
            let sortedBatches = alRes.alerts.filter { $0.test != true }.sorted { $0.id > $1.id }
            if alertBatches != sortedBatches { alertBatches = sortedBatches }
        }
        if useServerAlerts {
            if paRes != nil || arRes != nil {
                feedLastFetchedAt[.serverAlerts] = doneAt
            }
            if let paRes, priceAlerts != paRes.items { priceAlerts = paRes.items }
            if let arRes { applyAlertRulesSnapshot(arRes) }
            if toFetch.contains(.serverAlerts) {
                await syncWatchlistToBackend()
            }
        } else {
            if priceAlerts != localPriceAlerts { priceAlerts = localPriceAlerts }
            if alertRules != localAlertRules { alertRules = localAlertRules }
            if customConditionAlerts != localCustomConditionAlerts { customConditionAlerts = localCustomConditionAlerts }
            if alertTriggerLogs != localAlertTriggerLogs { alertTriggerLogs = localAlertTriggerLogs }
        }
        if ppRes != nil || cfRes != nil {
            var merged = ppRes?.tracks ?? paperTracks
            if let cloudTrack = cfRes?.asPaperTrackSnapshot() {
                merged["live-cloud-v17"] = cloudTrack
            }
            feedLastFetchedAt[.paperTracks] = doneAt
            if paperTracks != merged { paperTracks = merged }
            globalSpikeAlarm.ingestPaperTracks(merged)
        }
        if let fhRes {
            feedLastFetchedAt[.fullHistory] = doneAt
            applyFullHistoryStatus(fhRes)
        }

        lastSyncAt = doneAt
        feedError = cRes.isHealthy ? nil : cRes.label
    }

    // MARK: Offline Full-History K-Lines

    func fullHistoryStatus(for symbol: String) -> FullHistorySymbolStatus? {
        fullHistoryBySymbol[symbol.uppercased()]
    }

    func applyFullHistoryStatus(_ payload: FullHistoryStatusPayload) {
        var next = fullHistoryBySymbol
        for item in payload.items { next[item.symbol.uppercased()] = item }
        if let sel = payload.selected { next[sel.symbol.uppercased()] = sel }
        if next != fullHistoryBySymbol {
            fullHistoryBySymbol = next
        }
        for item in next.values where item.isReady {
            guard let em = item.earliestMs, em > 0 else { continue }
            for tab in tabs where tab.symbol.uppercased() == item.symbol.uppercased() {
                let key = "\(item.symbol.uppercased())|ANY"
                if tab.earliestAvailableMsByKey[key] != em {
                    tab.earliestAvailableMsByKey[key] = em
                }
            }
        }
    }

    /// Queues a symbol for top-priority offline full-history download on the monitor host.
    func requestOfflineFullHistory(symbol: String) async {
        let norm = symbol.uppercased()
        do {
            let res: FullHistoryStatusPayload = try await MonitorAPI.shared.post(
                "/api/full-history/download",
                body: RequestFullHistoryBody(symbol: norm)
            )
            applyFullHistoryStatus(res)
            if fullHistoryBySymbol[norm]?.isReady == true {
                showToast("✓ \(PriceFormatter.tabSymbol(norm)) 全历史已离线，正在增量同步")
            } else {
                showToast("⬇️ 已加入优先离线下载：\(PriceFormatter.tabSymbol(norm))")
            }
            startFullHistoryPolling(symbol: norm)
        } catch {
            showToast("离线下载请求失败：需连接本机监控服务")
        }
    }

    func startFullHistoryPolling(symbol: String) {
        fullHistoryPollTask?.cancel()
        fullHistoryPollTask = Task { [weak self] in
            for _ in 0..<1200 {
                try? await Task.sleep(for: .seconds(3))
                guard !Task.isCancelled, let self else { return }
                guard let res: FullHistoryStatusPayload = try? await MonitorAPI.shared.get(
                    "/api/full-history/status",
                    query: [URLQueryItem(name: "symbol", value: symbol)],
                    timeout: 4
                ) else { continue }
                self.applyFullHistoryStatus(res)
                if self.fullHistoryBySymbol[symbol]?.isSyncing != true { return }
            }
        }
    }
}

import Foundation

/// Thread-safe candle store combining disk cache, local/remote HTTP snapshots,
/// on-demand historical pagination, and direct OKX WebSocket live bar updates.
@MainActor @Observable
final class CandleRepository {
    private(set) var candles: [Candle] = []
    private(set) var loading = false
    private(set) var loadingMore = false
    private(set) var error: String?
    private(set) var wsConnected = false
    private(set) var livePrice: Double?

    private var activeSymbol = ""
    private(set) var activePeriod: CandlePeriod = .h1
    private var lastCloseMs: Double = 0
    private(set) var hasMoreHistory = true
    private var nextBeforeMs: Int64?
    private var lastHistoryFailureAt: Date?
    private var loadTask: Task<Void, Never>?
    private var wsTask: Task<Void, Never>?
    private var refreshTask: Task<Void, Never>?

    private var closedBars: [Candle] = []
    private var liveMap: [Double: Candle] = [:]

    private let encoder = JSONEncoder()
    private let decoder = JSONDecoder()

    private var cacheDir: URL {
        let base = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        return base.appendingPathComponent("com.spike.desktop/candles", isDirectory: true)
    }

    func switchTo(symbol: String, period: CandlePeriod) {
        let normalized = symbol.isEmpty ? "ETH-USDT-SWAP" : symbol
        guard normalized != activeSymbol || period != activePeriod || candles.isEmpty else { return }
        activeSymbol = normalized
        activePeriod = period
        error = nil
        hasMoreHistory = true
        nextBeforeMs = nil
        lastHistoryFailureAt = nil
        lastCloseMs = 0
        liveMap.removeAll()
        livePrice = nil

        loadTask?.cancel()
        wsTask?.cancel()
        refreshTask?.cancel()

        // 1. Instant disk cache hydration (<1ms) so switching tabs/coins feels immediate.
        if let cached = readDiskCache(symbol: normalized, period: period) {
            closedBars = cached
            candles = cached
            livePrice = cached.last?.close
        } else {
            closedBars = []
            candles = []
        }

        loadTask = Task { [weak self] in
            await self?.fetchInitial(symbol: normalized, period: period)
        }
        startWebSocket(symbol: normalized, period: period)
        startLivePoll(symbol: normalized, period: period)
    }

    func forceRefresh() {
        guard !activeSymbol.isEmpty else { return }
        loadTask?.cancel()
        loadTask = Task { [weak self] in
            guard let self else { return }
            await self.fetchInitial(symbol: self.activeSymbol, period: self.activePeriod)
        }
    }

    func ensureCovers(timeSeconds: Double, maxPages: Int = 10) {
        guard timeSeconds.isFinite, timeSeconds > 0, !activeSymbol.isEmpty else { return }
        let sym = activeSymbol
        let per = activePeriod
        Task { [weak self] in
            guard let self else { return }
            for _ in 0..<25 where self.loading {
                try? await Task.sleep(for: .milliseconds(80))
            }
            for _ in 0..<maxPages {
                guard sym == self.activeSymbol, per == self.activePeriod, self.hasMoreHistory else { break }
                guard let earliest = self.closedBars.first?.time, earliest > timeSeconds - per.seconds * 20 else { break }
                if self.loadingMore {
                    try? await Task.sleep(for: .milliseconds(120))
                    continue
                }
                self.loadingMore = true
                let added = await self.fetchOlderPage(symbol: sym, period: per, beforeSeconds: earliest)
                self.loadingMore = false
                if !added { break }
            }
        }
    }

    func loadOlderIfNeeded() {
        guard !loadingMore, hasMoreHistory, let earliest = closedBars.first?.time, !activeSymbol.isEmpty else { return }
        if let failAt = lastHistoryFailureAt, Date().timeIntervalSince(failAt) < 2.0 { return }
        let sym = activeSymbol
        let per = activePeriod
        loadingMore = true
        Task { [weak self] in
            guard let self else { return }
            defer { self.loadingMore = false }
            _ = await self.fetchOlderPage(symbol: sym, period: per, beforeSeconds: earliest)
        }
    }

    @discardableResult
    private func fetchOlderPage(symbol: String, period: CandlePeriod, beforeSeconds: Double) async -> Bool {
        let earliestMs = Int64(beforeSeconds * 1000)
        let beforeMs = min(nextBeforeMs ?? earliestMs, earliestMs)

        // Fast-path: 1-2ms read from local SSD full-history SQLite when available
        if let localSnap: FullHistoryCandlesPayload = try? await MonitorAPI.shared.get(
            "/api/full-history/candles",
            query: [
                URLQueryItem(name: "symbol", value: symbol),
                URLQueryItem(name: "period", value: period.rawValue),
                URLQueryItem(name: "before_ms", value: String(beforeMs)),
                URLQueryItem(name: "limit", value: "600"),
            ],
            timeout: 3
        ), localSnap.source == "local_full_history" {
            guard symbol == activeSymbol, period == activePeriod else { return false }
            let older = localSnap.candles.filter(\.isValid)
            if localSnap.hasMoreOlder == false || older.isEmpty {
                hasMoreHistory = false
            }
            if !older.isEmpty {
                lastHistoryFailureAt = nil
                if let oldest = older.first {
                    nextBeforeMs = min(nextBeforeMs ?? Int64(oldest.time * 1000), Int64(oldest.time * 1000))
                }
                mergeClosed(older, preferIncoming: false)
                writeDiskCache(closedBars, symbol: symbol, period: period)
                return true
            }
            if localSnap.hasMoreOlder == false {
                return false
            }
        }

        do {
            let payload: HistoryCandlesPayload = try await MonitorAPI.shared.get(
                "/api/monday-fib/history",
                query: [
                    URLQueryItem(name: "symbol", value: symbol),
                    URLQueryItem(name: "period", value: period.rawValue),
                    URLQueryItem(name: "before_ms", value: String(beforeMs)),
                ],
                timeout: 12
            )
            guard symbol == activeSymbol, period == activePeriod else { return false }
            lastHistoryFailureAt = nil
            let older = (payload.candles ?? []).filter(\.isValid)
            if let nb = payload.nextBeforeMs, nb.isFinite, nb > 0 {
                nextBeforeMs = min(nextBeforeMs ?? Int64(nb), Int64(nb))
            } else if let oldest = older.min(by: { $0.time < $1.time }) {
                nextBeforeMs = min(nextBeforeMs ?? Int64(oldest.time * 1000), Int64(oldest.time * 1000))
            }
            if payload.hasMore == false || older.isEmpty {
                hasMoreHistory = false
            }
            if !older.isEmpty {
                mergeClosed(older, preferIncoming: false)
                writeDiskCache(closedBars, symbol: symbol, period: period)
                return true
            }
            // Fallback to direct OKX public history-candles when local monitor hasn't backfilled this cold symbol yet
            let okxOlder = await MonitorAPI.shared.fetchOkxHistoricalCandles(
                instId: symbol,
                period: period,
                startMs: max(0, beforeMs - Int64(period.seconds * 300_000)),
                endMs: beforeMs - 1,
                maxPages: 1
            )
            guard symbol == activeSymbol, period == activePeriod else { return false }
            if !okxOlder.isEmpty {
                hasMoreHistory = true
                if let oldest = okxOlder.first {
                    nextBeforeMs = min(nextBeforeMs ?? Int64(oldest.time * 1000), Int64(oldest.time * 1000))
                }
                mergeClosed(okxOlder, preferIncoming: false)
                writeDiskCache(closedBars, symbol: symbol, period: period)
                return true
            }
            return false
        } catch {
            // Direct OKX fallback on local timeout/error so cold symbols always paginate smoothly
            let okxOlder = await MonitorAPI.shared.fetchOkxHistoricalCandles(
                instId: symbol,
                period: period,
                startMs: max(0, beforeMs - Int64(period.seconds * 300_000)),
                endMs: beforeMs - 1,
                maxPages: 1
            )
            guard symbol == activeSymbol, period == activePeriod else { return false }
            if !okxOlder.isEmpty {
                lastHistoryFailureAt = nil
                if let oldest = okxOlder.first {
                    nextBeforeMs = min(nextBeforeMs ?? Int64(oldest.time * 1000), Int64(oldest.time * 1000))
                }
                mergeClosed(okxOlder, preferIncoming: false)
                writeDiskCache(closedBars, symbol: symbol, period: period)
                return true
            }
            lastHistoryFailureAt = Date()
            return false
        }
    }

    private func fetchInitial(symbol: String, period: CandlePeriod) async {
        loading = true
        defer { loading = false }

        // Race direct OKX public 300-bar fetch (~150ms) alongside local monitor cache so ANY cold symbol opens instantly!
        let directOkxTask = Task {
            await MonitorAPI.shared.fetchOkxDirectCandles(instId: symbol, period: period, limit: 300)
        }
        let localSnapTask = Task<MondayCandlesPayload?, Never> {
            try? await MonitorAPI.shared.get(
                "/api/monday-fib/candles",
                query: [
                    URLQueryItem(name: "symbol", value: symbol),
                    URLQueryItem(name: "period", value: period.rawValue),
                    URLQueryItem(name: "wait_ms", value: "900"),
                ],
                timeout: 6
            )
        }
        let liveReqTask = Task<LiveCandlesPayload?, Never> {
            try? await MonitorAPI.shared.get(
                "/api/monday-fib/live-candles",
                query: [
                    URLQueryItem(name: "symbol", value: symbol),
                    URLQueryItem(name: "period", value: period.rawValue),
                ],
                timeout: 4
            )
        }

        // 1. Apply direct OKX candles immediately (~150ms) so canvas fills with 300 full bars on the spot
        let okxBars = await directOkxTask.value
        guard !Task.isCancelled, symbol == activeSymbol, period == activePeriod else {
            localSnapTask.cancel(); liveReqTask.cancel(); return
        }
        if !okxBars.isEmpty {
            let closed = okxBars.filter(\.confirmed)
            if !closed.isEmpty {
                mergeClosed(closed, preferIncoming: true)
                writeDiskCache(closedBars, symbol: symbol, period: period)
            }
            if let forming = okxBars.last, !forming.confirmed {
                liveMap[forming.time] = forming
                livePrice = forming.close
            }
            rebuildMerged()
            error = nil
        }

        // 2. Merge authoritative local backend snapshot & live bars seamlessly when ready
        let snap = await localSnapTask.value
        let live = await liveReqTask.value
        guard !Task.isCancelled, symbol == activeSymbol, period == activePeriod else { return }

        if let snap {
            let validClosed = snap.candles.filter(\.isValid).sorted { $0.time < $1.time }
            if !validClosed.isEmpty {
                mergeClosed(validClosed, preferIncoming: true)
                lastCloseMs = snap.lastCloseMs ?? ((validClosed.last!.time + period.seconds) * 1000)
                writeDiskCache(closedBars, symbol: symbol, period: period)
            }
            if candles.isEmpty {
                error = snap.error
            }
        }
        if let live {
            ingestLivePayload(live)
        }
        rebuildMerged()

        // Pre-warm one extra page of older history if initial snapshot is shallow (< 350 bars)
        if closedBars.count < 350, hasMoreHistory, let earliest = closedBars.first?.time {
            _ = await fetchOlderPage(symbol: symbol, period: period, beforeSeconds: earliest)
        }
    }

    private func startLivePoll(symbol: String, period: CandlePeriod) {
        refreshTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(12))
                guard !Task.isCancelled, let self else { break }
                if let live: LiveCandlesPayload = try? await MonitorAPI.shared.get(
                    "/api/monday-fib/live-candles",
                    query: [
                        URLQueryItem(name: "symbol", value: symbol),
                        URLQueryItem(name: "period", value: period.rawValue),
                    ],
                    timeout: 6
                ), symbol == self.activeSymbol, period == self.activePeriod {
                    self.ingestLivePayload(live)
                    self.rebuildMerged()
                }
            }
        }
    }

    private func startWebSocket(symbol: String, period: CandlePeriod) {
        wsTask = Task { [weak self] in
            let endpoints = [
                URL(string: "wss://ws.okx.com:8443/ws/v5/business")!,
                URL(string: "wss://wsaws.okx.com:8443/ws/v5/business")!,
            ]
            let channel = "candle" + period.nativeBar
            var attempt = 0

            while !Task.isCancelled {
                let cfg = URLSessionConfiguration.ephemeral
                cfg.timeoutIntervalForRequest = 12
                cfg.waitsForConnectivity = false
                let session = URLSession(configuration: cfg)
                let url = endpoints[attempt % endpoints.count]
                let ws = session.webSocketTask(with: url)
                ws.resume()

                let sub = "{\"op\":\"subscribe\",\"args\":[{\"channel\":\"\(channel)\",\"instId\":\"\(symbol)\"}]}"
                do {
                    try await ws.send(.string(sub))
                } catch {
                    ws.cancel(with: .goingAway, reason: nil)
                    session.invalidateAndCancel()
                    await MainActor.run { self?.wsConnected = false }
                    attempt += 1
                    let backoff = min(6, max(1, attempt))
                    try? await Task.sleep(for: .seconds(backoff))
                    continue
                }

                let pingTask = Task {
                    while !Task.isCancelled {
                        try? await Task.sleep(for: .seconds(20))
                        guard !Task.isCancelled else { break }
                        do {
                            try await ws.send(.string("ping"))
                        } catch {
                            ws.cancel(with: .goingAway, reason: nil)
                            break
                        }
                    }
                }

                var receivedAny = false
                while !Task.isCancelled {
                    do {
                        let message = try await ws.receive()
                        if !receivedAny {
                            receivedAny = true
                            attempt = 0
                            await MainActor.run { self?.wsConnected = true }
                        }
                        if case .string(let text) = message, text != "pong" {
                            self?.handleWSMessage(text, expectedSymbol: symbol, expectedChannel: channel, period: period)
                        }
                    } catch {
                        break
                    }
                }
                pingTask.cancel()
                ws.cancel(with: .goingAway, reason: nil)
                session.invalidateAndCancel()
                await MainActor.run { self?.wsConnected = false }
                guard !Task.isCancelled else { break }
                attempt += 1
                let backoff = min(6, max(1, attempt))
                try? await Task.sleep(for: .seconds(backoff))
            }
        }
    }

    private func handleWSMessage(_ text: String, expectedSymbol: String, expectedChannel: String, period: CandlePeriod) {
        guard expectedSymbol == activeSymbol, period == activePeriod,
              let data = text.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let arg = obj["arg"] as? [String: Any],
              arg["instId"] as? String == expectedSymbol,
              arg["channel"] as? String == expectedChannel,
              let rows = obj["data"] as? [[Any]] else {
            return
        }

        var changed = false
        for r in rows where r.count >= 9 {
            guard let tMs = Double(String(describing: r[0])),
                  let o = Double(String(describing: r[1])),
                  let h = Double(String(describing: r[2])),
                  let l = Double(String(describing: r[3])),
                  let c = Double(String(describing: r[4])),
                  let v = Double(String(describing: r[5])) else { continue }
            let conf = String(describing: r[8]) == "1"
            let candle = Candle(time: tMs / 1000.0, open: o, high: h, low: l, close: c, volume: v, confirmed: conf)
            guard candle.isValid else { continue }
            if let existing = liveMap[candle.time], existing.confirmed && !candle.confirmed { continue }
            liveMap[candle.time] = candle
            changed = true
        }
        if changed {
            rebuildMerged()
        }
    }

    private func ingestLivePayload(_ live: LiveCandlesPayload) {
        for var c in live.closedCandles ?? [] where c.isValid {
            c.confirmed = true
            liveMap[c.time] = c
        }
        if var forming = live.formingCandle, forming.isValid {
            forming.confirmed = false
            if liveMap[forming.time]?.confirmed != true {
                liveMap[forming.time] = forming
            }
        }
    }

    private func mergeClosed(_ incoming: [Candle], preferIncoming: Bool = false) {
        var map: [Double: Candle] = [:]
        if preferIncoming {
            for c in closedBars { map[c.time] = c }
            for c in incoming { map[c.time] = c }
        } else {
            for c in incoming { map[c.time] = c }
            for c in closedBars { map[c.time] = c }
        }
        closedBars = map.values.sorted { $0.time < $1.time }
        rebuildMerged()
    }

    private func rebuildMerged() {
        var map: [Double: Candle] = [:]
        for c in closedBars { map[c.time] = c }
        for (t, c) in liveMap {
            if let old = map[t], old.confirmed && !c.confirmed { continue }
            map[t] = c
        }
        let sorted = map.values.sorted { $0.time < $1.time }
        candles = sorted
        if let last = sorted.last {
            livePrice = last.close
        }
    }

    private func cacheFile(symbol: String, period: CandlePeriod) -> URL {
        cacheDir.appendingPathComponent("\(symbol)_\(period.rawValue).json")
    }

    private func readDiskCache(symbol: String, period: CandlePeriod) -> [Candle]? {
        let url = cacheFile(symbol: symbol, period: period)
        guard let attrs = try? FileManager.default.attributesOfItem(atPath: url.path),
              let modified = attrs[.modificationDate] as? Date,
              Date().timeIntervalSince(modified) < 7 * 86_400,
              let data = try? Data(contentsOf: url),
              let rows = try? decoder.decode([Candle].self, from: data) else {
            return nil
        }
        return rows.filter(\.isValid).sorted { $0.time < $1.time }
    }

    private func writeDiskCache(_ rows: [Candle], symbol: String, period: CandlePeriod) {
        let trimmed = Array(rows.suffix(2400))
        try? FileManager.default.createDirectory(at: cacheDir, withIntermediateDirectories: true)
        if let data = try? encoder.encode(trimmed) {
            try? data.write(to: cacheFile(symbol: symbol, period: period), options: .atomic)
        }
    }
}
